# Satellites roll-repair — cycle 2 (C1 + Tier 1) — WORK IN PROGRESS, RUN PENDING

**Lane:** `feature/satellites-roll-repair` in `/home/nea/ensemble-src-wt-satellites-roll-repair`
**Base of this round:** `b31737328` (cycle-1 review set)
**State:** the cycle-2 changes are **in the worktree, UNCOMMITTED** — the bash lane was
refused with `ram_limit_exceeded` / `budget-exhausted` before the run and before the commit.

## The cycle-2 changes (landed in the worktree, not yet executed)

### Tier 1
- **C1 (critical)** — the async main-up gate is dead in production:
  `monitor.py::_main_up` is now `async` and returns `bool(await _maybe_await(self._main_up_fn()))`
  with the await INSIDE the try; guard 1 is `if not await self._main_up():`; the annotation is
  `Optional[Callable[[], Any]]`. The gate body moved out of the api lifespan closure into the
  importable `probe.satellites_main_up` (a coroutine function), and the dead sync wrapper
  `_sat_main_listener_live` was deleted from `api.py`. M8's pack anchor was re-anchored in the
  same change set.
- **C2** — `UnicodeDecodeError` no longer escapes the journal fence:
  `journal_splice.py` (the `run_id` and `owner` reads) and `upgrade_journal.py::_lock_read_file`
  now catch `(OSError, ValueError)`.
- **C3** — the ctime veto is reachable when the claimed-mtime leg is unavailable:
  `start_epoch` is computed unconditionally and the veto is hoisted out of the `proven` branch.
- **M1** — both dir-mtime pins now carry the live incident's own discriminating timeline
  (`file < start < dir`) plus a mutation leg (the file-mtime read swapped for the dir-mtime read).
- **M2** — the ctime veto has a behavioural pin (a REAL file, the REAL stat) and a mutation leg.
- **M3** — `ENSEMBLE_PROC_ROOT` is honoured only with `ENSEMBLE_SATELLITES_HANDBACK_TESTMODE=1`
  (default `/proc`), with a LOUD warn either way; the `release-unresolved` text no longer
  hard-codes `/proc`.
- **M4** — `promoted` is validated (whitespace stripped, `v[0-9]*` required); a non-conforming
  value yields `UNDETERMINED release-unknown`, never a false `FAILED stale-release`.
- **N-k** — the (c2) mutation leg landed in `test_monitor.py` (a `cls` seam was added to `_build`).

### Pins added this round
`test_roll_repair_2026_12_22.py`: +7 (the importable-gate coroutine pin; the async gate
stand-down + LOUD terminal; the raising async gate; the async listener probe pair; the ctime
veto pin; the C3 seam pin; the M1 mutation leg; the M2 ctime mutation leg).
`test_monitor.py`: +1 (the N-k mutation leg). `test_version.py`: the M1 timeline.

## The run — BLOCKED (refusal verbatim)

```
{"ok": false, "code": "ram_limit_exceeded", "surface": "bash.exec", "reason": "budget-exhausted",
 "admission_floor_bytes": 268435456, "fleet_remaining_bytes": 148273561,
 "message": "The execution was REFUSED before it started (reason budget-exhausted). Nothing was armed (containment=none)."}
```
A second attempt (the `git add`) was refused identically (`fleet_remaining_bytes: 256644710`
against the same 268435456 floor). No retry-loop was performed.

**The last GREEN run is from the cycle-1 tree (`b31737328`), NOT this one:**
`tests/unit/satellites/` 502 passed / 0 failed; the three packs RESULT: PASS; `bash -n` OK;
`py_compile` OK. **The C1 fix and the rest of cycle 2 are therefore NOT yet verified by
execution** — they are written and pinned but unrun.

## To complete (in order)

```bash
cd /home/nea/ensemble-src-wt-satellites-roll-repair
/home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/satellites/ -q -p no:cacheprovider
bash -n scripts/upgrade/lib.sh && bash -n scripts/upgrade/promote.sh
bash test/packs/satellites_promote_handback_test.sh
bash test/packs/satellites_promote_handback_mutation_test.sh
bash test/packs/satellites_monitor_pins_test.sh
/home/nea/ensemble-src/.venv/bin/python -m py_compile daemon/api.py daemon/satellites/version.py \
  daemon/satellites/monitor.py daemon/satellites/probe.py daemon/tools/upgrade_journal.py \
  scripts/upgrade/journal_splice.py
git add <the cycle-2 files> && git commit   # the lane requires add and commit in SEPARATE calls
```

## Tier 2 (craftsmanship sweep) — NOT STARTED
The reviewer's Tier-2 list (the module split, the RESULTS-file move, the 13 lane/date stamps,
`mkdir -m 700`, the shell/Python/doc sweep) is untouched this round: the budget went to Tier 1.
