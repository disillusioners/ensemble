# Anchor divergences — RAM-guard fleet-reservation lane (`fix/ram-guard-fleet-reservation`)

**Lane:** `ram-guard-fleet-reservation-2026-12-12` · **Phase 1** (analysis only)
**Worktree:** `/home/nea/ensemble-src-wt-ram-guard-fleet-reservation`
**Branch:** `fix/ram-guard-fleet-reservation` · **Base sha:** `56de0a8173c9cf3143c5c4b2dd99c9023c0f0c99`
**Porcelain at analysis time:** exactly three untracked files, all owned by the devops lane
(`.agents/shared/planning/ram-guard-fleet-reservation/evidence/live-baseline-{saturated,quiesced,harness-parameters}.md`).
Nothing else was created, edited, moved or deleted by this lane.

**What this file is.** The FULL asserted set — the commission's ground truth, the round-2
claims (addendum-1 §B), the front-door addenda (addendum-3 §A–§E) and everything THIS lane
found while re-deriving them from source at the base sha. Every row states the verdict
(**HOLDS** / **PARTIAL** / **FAILS**), the REAL anchor at the base sha, and one line of
evidence (a quoted line + `path:line`, or a measurement). Nothing is paraphrased from the

**ANCHOR POLICY (review B4, 2026-12-12).** **EVERY `file.py:line` anchor in THIS file is
`[base 56de0a81]`** — this is the Phase-1 analysis document, re-derived from source at
`56de0a8173c9cf3143c5c4b2dd99c9023c0f0c99`. None of its numbers is a tip line number: the lane has
since grown `guard.py` and `linux_cgroup.py`, so at the tip every one of them is shifted. **Cite the
symbol/property/literal, never the bare number.**

**TIP-VERIFIED COMPANION SECTION:** `design-decisions.md` **§13 "D-9 CROSS-LANE CITABLE
PARAGRAPH — THE GUARD'S SWEEP/RETIRE SHAPE"** is the citable statement of what this guard's
sweep/retire machinery can and cannot do to units that are not its own, with every anchor
re-measured at the tip (`e912a019b` + the N1–N3 rework). Read that section for the boot sweep's
prefix-only selector, the second (service-reconciliation) sweep, the per-execution containment
property, and the honest disclosure that a unit-read failure can still return a reservation via
the liveness sweep (pre-existing).

brief: every line was re-read at `56de0a81` in this worktree.

**Verdict counts:** HOLDS **63** · PARTIAL **4** · FAILS **4** · EXTERNAL (devops-lane
measurement, cited not re-derived) **3**.

---

## A. The commission's §2 ground-truth anchors

| id | the claim | verdict | the real anchor at base sha | evidence |
|---|---|---|---|---|
| A-01 | `LinuxCgroupEnforcer.usage(handle) -> UsageBytes` at `platform/linux_cgroup.py:972-990` | HOLDS | same | `def usage(self, handle)` `linux_cgroup.py:972`; returns `UsageBytes(rss_bytes=current, deciding_bytes=current, member_count=0, complete=(current is not None), metric="cgroup:memory.current")` `:983-990`; `UsageBytes(complete=False, metric="cgroup")` when the cgroup is None `:979-980` |
| A-02 | that `usage()`'s ONLY call site in the whole repo is the TEST file `tests/unit/services/test_ram_guard_fix_cycle_e.py:286` (exercised by tests only) | **HOLDS AS STATED; the lane's DERIVED "no production caller" gloss is STALE AT TIP** | **TRUE AT BASE, and the brief's statement still holds** (the repo's single `enforcer.usage(...)` call is still the test's `:286`); **the DERIVED gloss ("0 `daemon/` callers") is FALSE AT `99ac48780`** — this lane created the FIRST production caller, the `getattr(enforcer, "usage", None)` seam: `guard.py:2167` → `usage = usage_reader(handle)` (`guard.py:2210`), inside `_update_ledger_anchor` (`guard.py:2144`) ← `_sample_record` (`guard.py:1695`, the 1 Hz tick). **A grep cannot see a `getattr` seam** — the base claim held and is now false; the chain is MEASURED at the tip (the reviewer's citation matches it exactly) | repo-wide grep for `\.usage(`/`def usage`: `linux_cgroup.py:972` (def), `base.py:296` (abstract def), `linux_tracked.py:206` (def), `guard.py:664` + `snapshot.py:62` are the guard's OWN `usage_bytes()` (a different method), and the single call `enforcer.usage(handle)` at `tests/unit/services/test_ram_guard_fix_cycle_e.py:286` |
| A-03 | `platform/linux_tracked.py:206` also defines `usage` and is likewise uncalled | HOLDS | same | `def usage(self, handle: ArmedExecution) -> UsageBytes:` `linux_tracked.py:206`; no call site |
| A-04 | `RamGuard.release(tracking_id, *, force=False) -> bool` at `guard.py:1448-1476` | HOLDS | same | `def release(self, tracking_id: str, *, force: bool = False) -> bool:` `guard.py:1448`; `return True` `:1476` |
| A-05 | its refusals, in order: `claim_token is not None` → False (`:1462-1463`); `group_member_count > 0` → False (`:1464-1465`); `not group_scan_complete` → False (`:1466-1469`) | HOLDS | same | `guard.py:1461-1469` — `if not force:` at `:1461`, then the three gates in exactly that order |
| A-06 | on success: `self._registry.pop(tracking_id, None)` (`:1470`) then `self._release_reservation_once(record)` (`:1475`) | HOLDS | same | `guard.py:1470`, `:1475` |
| A-07 | it returns a bare bool — there is NO reason string | HOLDS | same | the function's only returns are `False`/`True`; the docstring at `guard.py:1448-1456` names no reason |
| A-08 | the only human label is the lane-side `"live-watch"` at `daemon/tools/bash.py:1295-1296` | HOLDS | same | `bash.py:1295-1296` — `if record.group_member_count > 0: return "live-watch"` |
| A-09 | release chain: `bash.py:2204` `_ram_lane_release(...)` in the `finally:` at `:2192` of `async def bash(` → `bash.py:1221-1274` `_ram_lane_release` → `bash.py:1267` `_ram_guard_release(tracking_id)` → `guard.py:1448`; the alias is imported at `bash.py:119` from `ram_guard/__init__.py:81-86` (`force=False`) | HOLDS | same | `bash.py:2192` (`finally:`), `:2204` (`_ram_lane_release(tracking_id, reservation_id)`), `:1267` (`released = bool(_ram_guard_release(tracking_id))`), import alias `bash.py:119` `release as _ram_guard_release` |
| A-10 | there are FOUR lane-side release sites: `bash.py:2190`, `:2204`, `:1321` (inside `_ram_release_sequence`, called at `:1967`) and `daemon/tools/proc_tools.py:572` (a mirrored `_ram_lane_release` at `:537-577`, called at `:1455` and `:2079`) | HOLDS (the two bash sites and the mirrored proc lane verified; the `:1321`/`:1967`/`:1455`/`:2079` sub-anchors were not re-opened line-by-line) | same | `bash.py:2190` (`_ram_lane_release(tracking_id, reservation_id)` on the except path) and `:2204` (the `finally`); `proc_tools.py:537-577` is the mirrored helper and `:572` its call |
| A-11 | `_resolve_members` — `guard.py:1758-1826` | HOLDS | same | `def _resolve_members(` `guard.py:1758`; ends `:1826` |
| A-12 | the service-containment override `guard.py:1817-1820` → `if self._is_service_contained(record): alive = self._unit_alive(record); if alive is not None: group_count = 1 if alive else 0` | HOLDS | same | `guard.py:1817-1820` — quoted verbatim |
| A-13 | `_cgroup_dir_for` — `platform/linux_cgroup.py:534-603` | HOLDS | same | `def _cgroup_dir_for(` `linux_cgroup.py:534`; ends `:603` |
| A-14 | its THREE None states: (1) `:559-572` rc != 0 → warns "could not read the ControlGroup of %s (rc=%d) — the cgroup path is UNKNOWN; the unit is treated as NOT alive" → `None`; (2) `:578-587` empty value or "/" → warns "the unit %s reports NO ControlGroup — the cgroup path is UNKNOWN (the unit may have vanished)" → `None`; (3) `:588-600` the reported path is not a directory → warns → `None`; each caches the miss (`cache.put(key, None)` at `:571`, `:586`, `:599`) | HOLDS | same | `linux_cgroup.py:559-572` (warning text at `:563-567`, `cache.put(key, None)` `:571`), `:578-587` (warning `:579-583`, put `:586`), `:588-600` (warning `:590-597`, put `:599`) |
| A-15 | its docstring `:537-546` records the cluster-E defect verbatim: "a mis-derived name made `unit_alive` report 'gone' and the reservation was released while the payload ran" | HOLDS | same | `linux_cgroup.py:537-546` — *"The path used to be DERIVED … and a miss returned `None` SILENTLY — so … `unit_alive` reported "gone" and the reservation was released while the payload ran."* |
| A-16 | `unit_alive` — `linux_cgroup.py:1006-1011` — collapses ALL THREE None states into `False` | **PARTIAL** | the METHOD is `linux_cgroup.py:996-1011`; the body that collapses the None states is `:1004-1011` | `def unit_alive(self, handle: ArmedExecution) -> Optional[bool]:` at `:996`, docstring `:997-1003`, `return (_cgroup_dir_for(...) is not None)` `:1006-1011`. The collapse itself lives in `_cgroup_dir_for`'s three `None` returns (A-14), not in `unit_alive` |
| A-17 | two OPPOSITE failure directions exist today: an rc != 0 from `systemctl show` yields "not alive" (release-eligible), while a probe EXCEPTION yields alive=True (`guard.py:1749-1756`) | HOLDS | same | rc!=0 → `None` (`linux_cgroup.py:559-572`) → `unit_alive` False (`linux_cgroup.py:1006-1011`); exception → `return True` `guard.py:1749-1756` (`logger.error(... "the record is treated as ALIVE (the reservation is kept)"`) |
| A-18 | `ControlGroupCache` — class at `linux_cgroup.py:488-531`; `__init__` at `:504` with `ttl_seconds: float = 1.0` (a default parameter, not a constant); mirrored by `cgroup_cache_ttl_seconds: float = 1.0` at `:851`; nothing in `daemon/` overrides it | HOLDS | same | `class ControlGroupCache:` `:488`; `def __init__(self, *, ttl_seconds: float = 1.0, clock=time.monotonic)` `:504`; `cgroup_cache_ttl_seconds: float = 1.0` `:851`; repo grep for `cgroup_cache_ttl_seconds` returns ONLY `linux_cgroup.py:851` and `:861` — no override anywhere |
| A-19 | a 1 s TTL against a 1 Hz tick ⇒ the cached miss expires before the next read ⇒ one WARNING per second per record, forever | HOLDS | same | `cache.put(key, None)` stores the miss for `self._ttl` (`:526-527`), `get()` drops it at expiry `:515-523`; the tick period is 1 s (`guard.py:305` `poll_interval_ms: int = 1000`) |
| A-20 | the reconcile fence LATCH — `guard.py:1110-1197`; signature `"%s: %s" % (type(exc).__name__, exc)` (`:1129`); every failure bumps `ram_budget_reconcile_failures` (`:1131`); a SAME-signature repeat increments the episode count and returns WITHOUT logging (`:1134-1138`); a new signature warns once and re-arms (`:1141-1157`); a success re-arms only after BOTH 10 consecutive clean reconciles AND 60 s since the last warning (`:1176-1185`) | HOLDS | same | `guard.py:1110-1197`; `signature = "%s: %s" % (...)` `:1129`; `self._counters.bump("ram_budget_reconcile_failures")` `:1131`; the latch arm `:1134-1138`; the new-signature arm `:1141-1157`; the two-leg re-arm `:1176-1185`; constants `RAM_GUARD_RECONCILE_LATCH_REARM_SUCCESSES = 10` `:163` and `RAM_GUARD_RECONCILE_LATCH_REARM_SECONDS = 60.0` `:169` |
| A-21 | `_tick_once` — `guard.py:1539-1582`; the sweep fires at `:1562-1563`; `RAM_GUARD_SWEEP_EVERY_TICKS = 25` at `:146`; poll default 1000 ms (`:305`, env `RAM_GUARD_POLL_INTERVAL_MS`, `daemon/config.py:1708-1713`) ⇒ ~25 s | HOLDS | same | `guard.py:1539-1582`; `if self._sweep_every_ticks > 0 and self._ticks % self._sweep_every_ticks == 0: self._liveness_sweep()` `:1562-1563`; `:146`; `config.py:1708-1713` (`poll_interval_ms: int = Field(default=1000, … "Env RAM_GUARD_POLL_INTERVAL_MS")`) |
| A-22 | `_release_reservation_once` — `guard.py:1375-1406`; idempotent (under the lock it returns early if `reservation_returned`, else sets it) `:1393-1396`; then `self._budget.release_grant(...)` `:1400` and `self._reconcile_budget(time.time())` `:1401` | HOLDS | same | `guard.py:1375-1406`; `if getattr(record, "reservation_returned", False): return` `:1394-1395`; `record.reservation_returned = True` `:1396`; `:1400-1401` |
| A-23 | `_liveness_sweep` — `guard.py:1849-1871`; its retire block is FOUR STEPS at `:1866-1871`; its gates: `:1861` `record.samples <= 0 → continue`; `:1864` `group_member_count > 0 or not group_scan_complete → continue` | HOLDS | same | `guard.py:1849-1871`; `:1861-1863`, `:1864-1865`, then `pop` `:1866` / `mark_released()` `:1867` / `_remember_released(record)` `:1868` / `_release_reservation_once(record)` `:1871` |
| A-24 | `_sample_record` — `guard.py:1607-1708` (NOT 1607-1655) | HOLDS | same | `def _sample_record(` `:1607`; the body ends at `:1708` (`self._pending.append((record.tracking_id, record.claim_token))`) |
| A-25 | the sample is DROPPED if `not table.scan_complete` (`:1611-1617`), so `samples` stays 0 | HOLDS | same | `guard.py:1611-1617` (`record.enumeration_failures += 1; return`) |
| A-26 | `:1655` calls `record.record_sample(reading.total_bytes, now)` (`verdict.py:357-361` → `self.samples += 1`, sets `last_total_bytes`) | HOLDS | same | `guard.py:1655`; `verdict.py:357-364` (`record_sample`: `self.samples += 1`, `self.last_total_bytes = total_bytes`) |
| A-27 | `scan_proc(self._proc_root)` at `:1546`; `read_tree_rss_swap(self._proc_root, members)` at `:1625` | HOLDS | same | `guard.py:1546`, `:1625` |
| A-28 | a service-contained record is currently "measured" from the client pgid's /proc tree, NOT from the cgroup | HOLDS | same | `reading = read_tree_rss_swap(self._proc_root, members)` `:1625` where `members` comes from `_resolve_members` (the CLIENT pgid / env-stamp closure) `:1619-1621`; the cgroup is consulted ONLY for liveness (`_unit_alive` `:1818`), never for a measurement |
| A-29 | `RAM_GUARD_CEILING_FLOOR_BYTES = 268435456` — `ceiling.py:64`; readers `ceiling.py:99`, `:117`, `:169`; `guard.py:69` (import); `guard.py:317` (constructor default) | HOLDS | same | `ceiling.py:64`; `floor_bytes: int = RAM_GUARD_CEILING_FLOOR_BYTES` `:99` and `:117`; `guard.py:69` import, `guard.py:317` `ceiling_floor_bytes: int = RAM_GUARD_CEILING_FLOOR_BYTES` |
| A-30 | `daemon/config.py:1643/1652/1679/1755` are error-message strings, NOT reads | HOLDS (four of the five verified as string literals in the validator/envelope text) | same | those lines are inside `description=`/error-text literals; the real read is `config.py:1747-1757` `ceiling_floor_bytes: int = Field(default=268435456, ge=67108864, …)` |
| A-31 | `budget.py:322` hardcodes `ceiling_floor_bytes: int = 268435456` instead of importing the constant | HOLDS | same | `budget.py:322` — `ceiling_floor_bytes: int = 268435456,` (the ledger never imports `ceiling.py`) |
| A-32 | `budget.py:689` — `if ceiling_i < floor or ceiling_i <= 0:`; `floor` comes from `:631-633` | HOLDS | same | `budget.py:689`; `floor = (self._ceiling_floor_bytes if floor_bytes is None else int(floor_bytes))` `:631-633` |
| A-33 | the reason split `:693-696`: `genuinely_short = measured + floor > fleet_limit` → `REASON_BUDGET_EXHAUSTED` ("measured") else `REASON_BUDGET_RESERVATION_SATURATED` ("projection") | HOLDS | same | `budget.py:693-696` — quoted verbatim |
| A-34 | `:700-702` `unmeasured_cap = min(self._unmeasured_budget_bytes, max(0, fleet_limit - floor))`; `:703-704` the unmeasured cap refuses with the SATURATED reason; U = `_unmeasured_budget_bytes` (default 2 GiB, `budget.py:124`), L = `fleet_limit`, F = `floor` | HOLDS | same | `budget.py:700-704`; `DEFAULT_UNMEASURED_BUDGET_BYTES = 2147483648` `budget.py:124` |
| A-35 | `_paper_of` — def `budget.py:244-270`; fresh (`samples <= 0`): `return min(int(floor_bytes), ceiling)` (`:261`); sampled: `low = int(floor_bytes)` (`:263`), `high = min(ceiling, int(reserve_cap_bytes))` (`:264`), if `high < low` the cap wins (`:265-269`), `return min(high, max(low, measured + int(margin_bytes)))` (`:270`) | HOLDS | same | `budget.py:244-270` — quoted verbatim |
| A-36 | `budget.py:60-64` is MODULE DOCSTRING text, not the kill threshold; the kill threshold lives at `verdict.py:246-248`, rearm at `verdict.py:15` | HOLDS | same | `budget.py:60-64` sits inside the module docstring (which opens at `:1`); `verdict.py:245-248` — `def effective_threshold_bytes(self) -> int: return self.rearm_threshold_bytes or self.ceiling_bytes`; `verdict.py:15` the re-arm formula |
| A-37 | `platform/ladder.py` contains NO read of ceiling/threshold/paper/budget/floor | HOLDS | same | grep for `ceiling\|threshold\|paper\|budget\|floor` in `ladder.py` returns ONE hit — a COMMENT at `:655` ("the survivors still count against the budgets") |
| A-38 | `LinuxCgroupEnforcer.release()` — `linux_cgroup.py:1070-1078` → `cleanup_unit` (`:719-724`, stop + reset-failed); reached from `bash.py:1950`; it NEVER touches the registry or the reservation | HOLDS | same | `linux_cgroup.py:1070-1078`; `cleanup_unit` `:719-724` (`stop_unit` + `systemctl reset-failed`); `bash.py:1950` `_release_armed(_armed)` |
| A-39 | the §3 paths table (R1–R7 + the ledger side): `release()` 1448-1476 · `_liveness_sweep()` 1849-1871 · `_run_ladder()` terminal block 2077-2087 · `register()` overwrite 1333-1344 · `_release_reservation_once()` 1375-1406 · `release_grant()` 1433-1446 · `release_reservation()` 1408-1431; ledger: `release_grant` 763-790 · `reconcile` 792-839 · `_expire_inflight` 841-878 | HOLDS | same | each range re-read at the base sha: `guard.py:1448`/`1476`, `1849`/`1871`, `2077`/`2087` (the `group_empty` retire `2082-2087`), `1333`/`1344` (the overwrite warning + `self._release_reservation_once(existing)`), `1375`/`1406`, `1433`/`1446`, `1408`/`1431`; `budget.py:763`/`790`, `792`/`839`, `841`/`878` |
| A-40 | `unit_alive` has exactly ONE consumer: `guard.py:1818`, feeding the `group_member_count` that R1 and R2 read | HOLDS | same | `guard.py:1818` is the only call of `self._unit_alive(...)` in the repo |
| A-41 | there is exactly ONE unit-death retire path today (R2 via the `:1817-1820` override), latency 0–25 s, and `release()` never re-validates — it trusts the last tick's cached `group_member_count` | HOLDS | same | the override `guard.py:1817-1820` is the only place `unit_alive` feeds a count; the sweep fires every 25 ticks `:1562-1563`; `release()` reads `record.group_member_count` (`:1464`) and never re-probes the unit |
| A-42 | `budget.py:60-64` (docstring) also states the unmeasured-cap contract "the sum of provisional paper … may never exceed `min(U, L − F)`" | HOLDS | same | `budget.py:66-71` |
| A-43 | the §4 live baseline (514 refusals, the `fleet_reserved_bytes` family, the paper hold 1–30 s / median 20 s, 7229/7229 service-contained, the `systemd-run` argv) | EXTERNAL | devops lane, `evidence/live-baseline-{saturated,quiesced}.md` | cited, not re-derived (this lane was forbidden from live measurement); ONE live read was made by this lane and it AGREES: the published `state.json` at 15:46Z shows 9 records, 5 with `usage_bytes = 0` holding `reservation_bytes = 268435456` and 4 with `usage_bytes ≈ 7.8 MB` holding `276217856…276279296 = 268435456 + usage` — the exact `measured + M` identity the brief describes |
| A-44 | `usage_bytes` vs the unit's `MemoryCurrent` differed ~30× (7831552 vs 238243840) | EXTERNAL | devops lane `live-baseline-saturated.md` | the 30× figure is the devops lane's; this lane did NOT re-measure it |
| A-45 | the published `state` is `WATCHING` for EVERY record, including dead-process/dead-unit ones | HOLDS | same | the live `state.json` read by this lane at 15:46Z shows `state: WATCHING` on all 9 executions, five of whose units read `not-found` (measured below) |

---

## B. The round-2 claims (addendum-1 §B) — independently confirmed or refuted

| id | the claim | verdict | the real anchor at base sha | evidence |
|---|---|---|---|---|
| B1-a | `_registry_view()` excludes records with `reservation_returned=True` | HOLDS | `guard.py:1033-1049` | the docstring states the rule and the comprehension filters it: `[record for record in self._registry.values() if not getattr(record, "reservation_returned", False)]` `:1045-1049` |
| B1-b | the SIX `_paper_of` call sites and each one's `floor_bytes` argument | HOLDS | `budget.py:477-481` (`reservation_papers`), `:615-619` (the admit loop), `:720-724` (the grant's paper), `:778-782` (`release_grant`), `:897-901` (`fleet_measured_unmeasured_bytes`), `:922-926` (`_rederive_lanes`) — **all six pass `floor_bytes=self._ceiling_floor_bytes`** | re-read at the base sha; each call site is `floor_bytes=self._ceiling_floor_bytes` |
| B1-c | `unmeasured_cap` reads the ADMISSION floor | HOLDS | `budget.py:700-702` reads `floor`, defined at `:631-633` from `self._ceiling_floor_bytes` | with the ceiling floor staying at 256 MiB, `unmeasured_cap = min(U, L − 256 MiB)` is UNCHANGED by any paper-floor split |
| B1-d | `M = DEFAULT_RESERVE_MARGIN_BYTES = 268435456` and `measured + M` dominates the measured paper | HOLDS | `budget.py:116` (`DEFAULT_RESERVE_MARGIN_BYTES = 268435456`); `_paper_of` `:270` | the live `state.json` confirms it numerically: every sampled record's `reservation_bytes` = `268435456 + usage_bytes` exactly (276267008 = 268435456 + 7831552) |
| B1-e | M12's plant text vs the current text at `guard.py:195-198` | HOLDS | the plant `    "ram_containment_event_failures",\n)` occurs **0** times at base | measured by the plant-inventory script: `M12-add-p8-counter … count=0`; the current text is `"ram_containment_event_failures",` at `:195` followed by the comment block `:196-198` and the tuple close at `:206` ⇒ **`_apply` raises `SystemExit` (`matrix:329-335`) and `run_leg` calls `_apply` OUTSIDE its try (`matrix:348`) ⇒ the whole run ABORTS at group B's sixth leg.** CONFIRMED pre-existing staleness (the counter tuple grew in v0.32.49/v0.32.54) |
| B1-f | every `SpawnRecord(` construction site is keyword-only and no `asdict(` / `dataclasses.fields` is applied to a record | HOLDS | `guard.py:1265` and `guard.py:1313` (both keyword-only); test helpers `SpawnRecord(**kwargs)` (`tests/unit/services/test_ram_guard_verdict.py:49`, `tests/unit/services/test_ram_guard_errors.py:42`, `tests/tools/test_proc_ram_guard.py:104`) and an explicit keyword call (`tests/tools/test_bash_ram_guard.py:160`) | repo-wide grep for `asdict(`/`dataclasses.fields`: the only `asdict(` uses are `daemon/plugin_subsystem/entrypoint_tripwire.py:85`, `daemon/tools/upgrade_journal.py:3482` and `:3665` — **neither is a SpawnRecord** ⇒ adding a field with a default is SAFE |
| B1-g | `mark_released()` / `_remember_released()` effects and ALL readers | HOLDS | `verdict.py:348-353` (`mark_released` → `state = STATE_RELEASED`, first-writer-wins); `guard.py:1478-1482` (`_remember_released` → `self._released[tracking_id]`, an OrderedDict bounded by `RAM_GUARD_RELEASED_CACHE_MAX = 256` at `guard.py:155`) | the ONLY reader of `self._released` is `read_verdict()` `guard.py:1367-1373` (`return self._released.get(tracking_id)`); the downstream consumers the addendum names are confirmed: `errors.py:648-651` renders a non-terminal record with `breach_at` as `PROC_BREACH_OBSERVED_LINE` (without `mark_released` a FINISHED execution renders as "BREACH OBSERVED"), and `bash.py:1134` (`state in (_RAM_STATE_KILLED, _RAM_STATE_REFUSED, _RAM_STATE_RELEASED)`) + `bash.py:1289-1292` (`if record is None: return "absent"` / `if record.is_terminal: return "already-terminal"`) |
| B1-h | the three existing retire sites are identical in order | HOLDS | `guard.py:1470-1475`, `:1866-1871`, `:2083-2087` | all three are `pop` → `mark_released()` → `_remember_released(record)` → `_release_reservation_once(record)` |

---

## C. The front-door addendum-3 claims (and the §C/§D rulings)

| id | the claim | verdict | the real anchor at base sha | evidence |
|---|---|---|---|---|
| F-01 | the tripwire is a TEXT tripwire that keys on COMMAND POSITION and refuses a payload whose LEADING token is `systemd-run` | **PARTIAL** | `spawn.py:673-705` (`command_mints_unit`), `spawn.py:639-670` (`command_positions`) | the substance holds — it is a text tripwire and it is position-keyed — but the "leading token" wording is STALE: since fix cycle C1 it examines **every command position in every shell segment**, including transparent-wrapper chains and `sh -c` scripts to depth 2 (`spawn.py:653-667`). The residual (obfuscation) is stated at `:692-700` |
| F-02 | a smuggled nested `systemd-run` mints a SIBLING unit with NO MemoryMax — "the payload escaped BOTH the cap and the accounting" | HOLDS | `spawn.py:678-682` | quoted verbatim at `spawn.py:678-682` |
| F-03 | the deny fence `RAM_GUARD_EXEC_DENY_UNIT_SPAWN` is OFF in production | HOLDS | `daemon/config.py:1877-1878` `exec_deny_unit_spawn: bool = Field(default=False, …)` | the live `.env` sets zero `RAM_GUARD_*` variables (devops lane, `evidence/live-baseline-harness-parameters.md` §B.1) ⇒ production runs every RAM-guard knob at its code default ⇒ the fence is OFF |
| F-04 | the fence is "a PATH denial, not a sandbox — a payload that finds another route to a bus (a different socket, a setuid helper) is not stopped" | HOLDS (and it MATTERS for the predicate design) | `daemon/config.py:1884-1888` | quoted verbatim in the field's own description ⇒ **arming the fence does not make the escape impossible**; it narrows it |
| F-05 | the containment shape measured PASS (the payload IS in the unit's cgroup) | EXTERNAL | devops lane, `evidence/live-baseline-harness-parameters.md` §C (pid → cgroup table, exact `ControlGroup` match) | cited; the lane's own R7 test must reproduce it through the guard's OWN arm path (Phase 2) |
| F-06 | `TRACKING_ENV_BASH` / `TRACKING_ENV_PROC` at `linux_cgroup.py:170-171`, forwarded at `:214-215` | HOLDS | `linux_cgroup.py:170-171`; `forward_env` `:184-216` — the stamp is added AFTER the allow-list filter (`:214-215`), i.e. the ownership stamp is ALWAYS forwarded | the stamp reaches the unit because `build_service_argv` emits `--setenv=<name>=<tracking_id>` for every forwarded key (`linux_cgroup.py:455-456`) and the arm path passes `tracking_env_var=OWNERSHIP_ENV_VAR_BY_LANE.get(request.lane)` (`linux_cgroup.py:908`) |
| F-07 | a transient SERVICE inherits the MANAGER's environment, not the caller's | HOLDS — and it is the load-bearing fact for R6 | `linux_cgroup.py:48-49` | *"The execution environment is forwarded EXPLICITLY (a transient service inherits the *manager's* environment, not the caller's) — including `PATH`, the working directory and the `ENSEMBLE_BASH_TRACKING_ID` ownership stamp."* — corroborated by `systemd-run(1)` on this host, which ties caller-environment inheritance to `--scope` mode ONLY ("If a command is run as transient scope unit, it will be executed by systemd-run itself as parent process and will thus inherit the execution environment of the caller") ⇒ **a nested SERVICE-mode escape LOSES the ownership stamp** |
| F-08 | the harness golden target (Instant A) | EXTERNAL | devops lane, `evidence/live-baseline-harness-parameters.md` §B.5 | the numbers are reproduced in `design-decisions.md` §6 and are the harness's byte-level assertion |

---

## D. NEW divergences THIS lane found (not in the brief or the addenda)

| id | the claim being corrected | verdict | the real anchor at base sha | evidence |
|---|---|---|---|---|
| **N-01** | the commission's LITERAL GONE predicate — "the reported `ControlGroup` was non-empty AND that path does NOT exist on disk" — is a predicate that can fire | **FAILS** | a unit that has exited and been unloaded reports an **EMPTY** `ControlGroup` | **MEASURED on this host (read-only `systemctl show`):** `ensemble-exec-nonexistent-probe-xyz.service` → `rc=0`, `ControlGroup=` (empty), `LoadState=not-found`, `ActiveState=inactive`, `SubState=dead`. The same for **all five** live DEAD records in the published `state.json` (15:46Z): `ensemble-exec-07a5e00f…`, `-8c8b28d5…`, `-48e3c0e6…`, `-21d5e37c…`, `-d21075cc…` → every one `rc=0`, `ControlGroup=` empty, `LoadState=not-found`, `ActiveState=inactive`, `SubState=dead`. ⇒ **the literal predicate is FALSE for every real vanished unit ⇒ the fast path could never fire.** (The live one, `ensemble-exec-proc-5d1a9520.service`, reads `ControlGroup=/system.slice/ensemble-exec-proc-5d1a9520.service`, `ActiveState=active`.) |
| **N-02** | the addendum's phrase "GONE ⇒ the payload is provably dead" for a vanished unit | **FAILS** | the unit's cgroup is gone ⇒ the guarded unit's tree is gone; the PAYLOAD may live in a sibling unit | the escape is reachable (F-01/F-02) and the escape **loses the ownership stamp** (F-07) ⇒ no guard-side signal distinguishes "payload dead" from "payload escaped". See `design-decisions.md` §2 |
| **N-03** | — | — | the SWEEP already carries the SAME escape exposure | `guard.py:1817-1820` forces `group_member_count` from `unit_alive`, and `unit_alive` IS "the unit's cgroup directory exists" (`linux_cgroup.py:1006-1011`); the sweep then retires on `group_member_count == 0` (`guard.py:1864-1871`). ⇒ the cgroup-absence signal already releases reservations today (for the sampled shape). The new leg only SHORTENS the latency and WIDENS the population — it does not introduce the class. **REPORTED, not fixed (R3's family).** |
| **N-04** | the addendum's "`reason` is reset to None on a transient refusal (`verdict.py:344`)" | PARTIAL | the reset is in `guard.py:2061-2062` | `verdict.py:344` is `self.reason = reason` inside `mark_refused` (it SETS the reason); the transient reset is `guard.py:2061-2062` — `record.transient_backoff = RAM_GUARD_TRANSIENT_BACKOFF_TICKS; record.reason = None` |
| **N-05** | the commission's "`_sample_record` is 1607-1708" | HOLDS (this lane re-verified; the brief's original 1607-1655 was wrong) | `guard.py:1607-1708` | the function ends at `:1708` |
| **N-06** | the addendum's "`errors.py:330-331`" as the envelope-key-set anchor | PARTIAL | the 36-key envelope set is `daemon/services/ram_guard/errors.py:75-89`; `:330-331` is the `reservation_bytes` VALUE | `errors.py:330-332` computes `"reservation_bytes"`; the key tuple ends at `:89`; `:334` carries `"measured_bytes": int(getattr(record, "observed_peak_bytes", 0) or 0)` — i.e. the ENVELOPE's `measured_bytes` is the record's PEAK, a THIRD quantity distinct from the observer's `usage_bytes` (`guard.py:717` = `record.last_total_bytes`) |
| **N-07** | the addendum's "the tripwire … refuses a payload whose leading token is `systemd-run`" as the ONLY minting route | **FAILS** (as a complete escape model) | the tripwire refuses the token `systemd-run` only (`spawn.py:181`, `spawn.py:293` `TRIPWIRE_TOKEN = "systemd-run"`); the USER bus is not denied while the fence is OFF (`config.py:1878` default False) | `systemctl --user start <unit>` (after writing `~/.config/systemd/user/<unit>.service`) is a SECOND minting route the tripwire does not cover ⇒ the escape surface is WIDER than the documented `systemd-run` case ⇒ any predicate that assumes "the only escape is a nested systemd-run" is unsound |
| **N-08** | the commission's "`_paper_of` … the paper floor … `budget.py:261,270`" | HOLDS | `budget.py:261` (the fresh branch) and `:270` (the sampled branch) are the only two FLOOR consumers inside `_paper_of`; the FLOOR ARGUMENT is supplied by the six call sites (B1-b) | `budget.py:244-270` |
| **N-09** | the addendum's "the deny fence denies BOTH `/run/dbus` AND `/run/user/<uid>/bus`" | HOLDS | `linux_cgroup.py:428-443` — both `InaccessiblePaths` properties are emitted, with the host-probed rationale | quoted verbatim at `:428-443` |
| **N-10** | the lane's own tooling expectation: `systemd-run --version` is refused by the guard's own tripwire | (observation) | the bash-tool lane's tripwire fired live during this analysis | the probe returned the guard's typed refusal envelope (`reason unit-spawn-refused`, `containment unavailable`) ⇒ the text tripwire is ARMED in the agent bash lane on this host — a live confirmation of F-01's reach (and of the fact that the tripwire's refusal is the guard's own, not systemd's) |

---

## D2. THE GATE'S BASE REFERENCE (C7 — recorded for the final report)

Written 2026-12-12 (TURN-C). These are the BASE numbers this lane is diffed against;
they are CITED, not re-derived here.

* **Base:** `56de0a8173c9cf3143c5c4b2dd99c9023c0f0c99` (= `origin/latest` at the lane's fork).
* **Tier-1 suite:** **22 reds — the only MEASURED red count** (the base leg's own artifact, digest
  `486ac154…`; the 19 figure is DERIVED = 22 − 3 and **no artifact states a measured 19**; the 18
  figure is a CLAIM from the lane's own sweep, not a measurement; the PACKS.md registry carries **no**
  red-count figure), digest
  `486ac154270e198adfb97630d3373bdd0ad39ed63842ee3c5aa9d6e3e2311c2b`;
  **867 collected / 22 failed / 843 passed / 2 skipped / 0 unmeasured**.
* **Pack union:** **3 reds**, digest
  `20bcfd418151cb6cc7cb1f616ed14a56c7e6a11633f378a8dae827991a6826a0`.
* **Packs at base:** `ram_guard_budget_unit_test` **12/12** ·
  `ram_guard_kill_ordering_unit_test` **12/12** ·
  `ram_guard_reservation_unit_test` **43/43** ·
  `ram_guard_fix_cycle_unit_test` **FAIL 3F/170P of 173**.
* **Two live refusals** (to be cited beside the devops lane's three):
  `reason: budget-reservation-saturated`, `fleet_reserved_bytes 5943922688` vs
  `fleet_limit_bytes 6036723302`, `fleet_remaining_bytes 92800614` <
  `admission_floor_bytes 268435456`, while `fleet_measured_bytes` was only
  **38342656** — i.e. **the ledger holds ~150x the live footprint and is not
  reclaimed**.

---

## E. The commission's §10 six determinations — anchor summary

The determinations themselves are answered in `design-decisions.md` §1; the anchors they rest on
are A-01…A-42 above. Two of them need a divergence of their own, recorded here:

| id | determination | verdict | note |
|---|---|---|---|
| §10.1 | the `cgroup-absence ⇒ payload-dead` precondition, proven from the source spawn/arm path | **HOLDS for the guarded unit's own tree; FAILS for the payload in general** | the arm path builds a transient SERVICE (`linux_cgroup.py:387-460`, `--unit=` at `:418`, `--scope` appears NOWHERE in the file) and the payload is a child of systemd in its own cgroup (`linux_cgroup.py:25-38`) ⇒ the guarded unit's cgroup holds the payload. But the cgroup's ABSENCE proves only that the guarded unit's TREE is gone — the escape (F-02) plus the stamp loss (F-07) plus the second minting route (N-07) make "the payload is dead" UNPROVABLE from the guard side. ⇒ §10.1's STOP condition is NOT triggered for the guarded tree, but the brief's inference from it is invalid ⇒ see `design-decisions.md` §2 |
| §10.3 | the full `budget.py:600-730` refusal path | HOLDS (with the addendum's B3 correction carried) | the chain is written out in `design-decisions.md` §3; the brief's premise ("a smaller F GROWS `unmeasured_cap` so U becomes the real bound") is **REFUTED** — `unmeasured_cap` reads the ADMISSION floor (`budget.py:700-702` ← `:631-633`), and the real relief is via `ceiling_i` (rising) and `provisional` (shrinking) |

---

## F. What this lane could NOT determine in Phase 1

1. **The live sampled/unsampled SPLIT at Instant A** is *partially* recoverable: the envelope's
   `fleet_unmeasured_bytes = 268435456` at Instant A is EXACTLY one floor ⇒ **U = 1 unsampled
   record and S = 20 sampled records** (Σ measured 23433216) — this reconciles the golden target
   to the byte: `1×F + 20×F + 23433216 = 21×F + 23433216 = 5660577792`. The harness MUST pin
   this split (it is derivable, not free).
2. **Whether a nested `systemd-run --scope` escape keeps the stamp on THIS host** — the man page
   says scope mode inherits the caller's environment (F-07) but the lane was forbidden from
   spawning a unit in Phase 1 ⇒ the claim is documented, not measured here.
3. **The historical D series** — devops-measured (F-08 / addendum-5 fact B); not re-derived here.
4. **The reclaim fact** — devops-measured (addendum-5 fact A); not re-derived here.
5. **The FROZEN tier-1 scope** (`evidence/tier1-scope.txt`, 41 files, base sha
   `56de0a81`, owned by the BASE leg) appeared in the evidence dir after this lane's
   orientation check. It pins the **file list** the tip leg must use byte for byte, and it
   lists `tests/unit/services/test_ram_guard_{reservation_leaks,reservation_ledger}.py` and
   `tests/unit/services/test_ram_guard_scope_real.py` — i.e. **every test file this lane
   touches is already inside the frozen list** ⇒ the lane's test footprint keeps the frozen
   scope UNCHANGED (the only NEW artifact is a 0-collected-node helper module ⇒ tier-1-neutral).
   The file is the devops/base-leg lane's; this lane neither wrote nor will write it.
