# Satellites roll-repair — cycle 2 (C1 + Tier 1 + Tier 2) — EXECUTED RECEIPT

**Lane:** `feature/satellites-roll-repair` in `/home/nea/ensemble-src-wt-satellites-roll-repair`
**Commits (on top of the cycle-1 `b31737328`):**
- `d2a0e5aff` — Tier 1: C1 (the async main-up gate awaited), C2, C3, M1, M2, M3, M4, N-k
- `35469a899` — Tier 2: the craftsmanship sweep

**Final tree sha (the tree this receipt verifies): `35469a89912c00fed3a7507eb50a133dde68a591`**

## The run (canonical interpreter `/home/nea/ensemble-src/.venv/bin/python`)

| Check | Result |
|---|---|
| `pytest tests/unit/satellites/ -q -p no:cacheprovider` | **511 passed, 0 failed** (19.34 s) |
| `bash -n scripts/upgrade/lib.sh` + `promote.sh` + the three packs | **OK** |
| `py_compile` on the seven touched python files | **OK** |
| `test/packs/satellites_promote_handback_test.sh` | **RESULT: PASS** (rc 0) |
| `test/packs/satellites_promote_handback_mutation_test.sh` | **RESULT: PASS** (rc 0; **6/6** mutation legs — M-A re-anchored on the `detail=` assignment) |
| `test/packs/satellites_monitor_pins_test.sh` | **RESULT: PASS** (rc 0; M6 disambiguated to the act-ladder cap, M8 to `if not await self._main_up():`) |

## Admission refusals this round (a PAPER budget, not RAM exhaustion — quoted verbatim)

Four refusals preceded the admitted run (the sibling sonic lane's whole-tree gate held the
reservation); the authorized bounded retry (≤8, ~90 s apart) admitted on **attempt 4**:

```
{"ok": false, "code": "ram_limit_exceeded", "surface": "bash.exec", "reason": "budget-exhausted",
 "admission_floor_bytes": 268435456, "fleet_remaining_bytes": 148273561, ...}   # 01:45:16Z
{"ok": false, "code": "ram_limit_exceeded", "surface": "bash.exec", "reason": "budget-exhausted",
 "admission_floor_bytes": 268435456, "fleet_remaining_bytes": 256644710, ...}   # 01:45:35Z
{"ok": false, "code": "ram_limit_exceeded", "surface": "bash.exec", "reason": "budget-exhausted",
 "fleet_remaining_bytes": -86943334, ...}                                       # 02:15:09Z
{"ok": false, "code": "ram_limit_exceeded", "surface": "bash.exec", "reason": "budget-exhausted",
 "fleet_remaining_bytes": -71497318, ...}                                       # 02:16:16Z
{"ok": false, "code": "ram_limit_exceeded", "surface": "bash.exec", "reason": "budget-exhausted",
 "fleet_remaining_bytes": -81231872, ...}                                       # 02:17:04Z
```
No fence was worked around; no retry past the authorized bound. Anomalies `29b6f802` (the
cycle-2 block) and `3ad97c4c` (the cycle-1 block) are on file.

## What landed

### Tier 1 (commit `d2a0e5aff`)
- **C1 (critical)** — `monitor.py::_main_up` is async (`bool(await _maybe_await(...))`, the await
  inside the try); guard 1 awaits it; the gate body is the importable `probe.satellites_main_up`;
  the dead sync wrapper `_sat_main_listener_live` is deleted; M8 re-anchored in the same set.
- **C2** — `(OSError, ValueError)` at the three lock-file read sites.
- **C3** — `start_epoch` unconditional; the ctime veto hoisted out of the `proven` branch.
- **M1** — the dir-mtime pins carry the incident's own discriminating timeline + a mutation leg.
- **M2** — the ctime veto pin (real file, real stat) + a mutation leg.
- **M3** — `ENSEMBLE_PROC_ROOT` gated on `ENSEMBLE_SATELLITES_HANDBACK_TESTMODE=1`.
- **M4** — `promoted` validated; non-conforming ⇒ `UNDETERMINED release-unknown`.
- **N-k** — the (c2) mutation leg (a `cls` seam on the monitor test builder).

### Tier 2 (commit `35469a899`)
`mkdir -m 700` at the lock acquire (+ a loud chmod failure, the same-uid invariant commented);
`run_id` in the release trace; the `journal_splice` docstring states the waiver's actual behaviour;
`ENSEMBLE_PROC_ROOT` labelled TEST-ONLY in the runbook (and the pack sets the marker);
`running_release` in the local list; the header verdict list extended; `absent` vs
`unreadable:<errno>` in the provenance read; the new monitor attributes annotated; the live-views
`_probe_host` wildcard divergence documented as ACCEPTED (its code untouched).

## Still open
- **Tier 2 not done:** the module split (the date-stamped test file → `test_version.py` /
  `test_probe.py` / `test_monitor.py`), the shell-source text pins → the hand-back pack, the
  13 lane/date stamps, the named constants for `5`/`600`/`0.25`, `import socket` at module level,
  `probe.__all__`, the M14-T terminal-state mirror, the `api.py:5` size count, and the cutover
  runbook's §11.0 TEST-ONLY cross-reference (the label itself landed in the hand-back runbook).
- **Deferred per the ruling:** N10, the content-sha corroboration rule, MF-6's random token, the
  `monitor.py` split, any live-views code.
- **The cut:** the slot re-derives to ≥ `.136` (`.135` is the sonic lane's vehicle).
