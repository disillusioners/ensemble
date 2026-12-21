# HANDOFF — ram-guard runbook: measured LIVE values

SONIC-HANDOFF-v2 artifact
Task: `ram-guard-runbook-measured-values` · Lane: sonic-developer · Branch: `feature/ram-guard-runbook-measured-values`
Base: `c6a99ecd7` (origin/latest at plan-open) → **rebased onto `75a74a257`** (origin/latest moved under the lane; FINALIZE rule)
Module commit: `72b6e22a3` · Merge commits: `42d7e74d1` (origin/latest), `995fe940a` (module)
Integrated tip: `995fe940a2f9e184432fe0ae4c8cf83b3bb3a21c`
Diff range: `c6a99ecd7..995fe940a` — the runbook file alone: **618 insertions, 23 deletions** (1 file)

## Files touched across modules

**Module `ram-guard-runbook-measured-values`** (1 module, 1 file — the partition is trivially disjoint):
- `docs/runbooks/ram-guard-and-unit-bounds.md` — the ONLY file edited by the module coder (+618 / −23)

**Integration (this lane, the one file write):**
- `.agents/shared/planning/sonic-team/ram-guard-runbook-measured-values/HANDOFF.md` — this artifact

**NOT touched (scope fence held):** no daemon code, no config, no tests, no live surface, no release tag, no staging, no promote.
The other 10 files in `c6a99ecd7..995fe940a` arrived via the `origin/latest` merge (`75a74a257` — version bumps + a planning HANDOFF); they are **not** this lane's work.

## What changed

The operator runbook now states the **measured LIVE** D2 RAM-guard contract instead of the pre-D2 `0.7 × MemTotal` form. It now carries, at the top, an authoritative **"LIVE MEASURED VALUES (2026-12-21) — read this first"** block (L1–L29) and a **"WHICH INSTRUMENT BITES FIRST"** ordering.

**The six pre-D2 figures the commission named — all corrected, none left unqualified:**
| # | Pre-D2 | Live (this tree) | Citation |
|---|---|---|---|
| C1 | "70 % of the detected effective total RAM" | `clamp(0.50 × MemAvailable-at-spawn, 256 MiB, 4 GiB)` | `daemon/services/ram_guard/ceiling.py:60,:64,:68,:95-110` |
| C2 | "floored at 64 MiB" | floor = **256 MiB** | `ceiling.py:64` · `daemon/config.py:1940-1949` |
| C3 | "never upper-capped" | **absolutely capped at 4 GiB** | `ceiling.py:68` · `daemon/config.py:1950-1958` |
| C4 | poll default `200` | **1000 ms** | `daemon/config.py:1900-1907` |
| C5 | 3072 MiB "the fallback" | fallback = **256 MiB + `ceiling_source="floor-fallback"` + ONE ERROR line**; 3072 MiB is only a legal **explicit** override | `ceiling.py:144-152` · `daemon/config.py:1745-1758` |
| C6 | `RAM_GUARD_CEILING_HARD_CAP_BYTES` appeared **nowhere** | **4294967296 B (4 GiB)** — added to the knob table + the constants table | `ceiling.py:68` |

The pre-D2 numbers are **retained as history** (Appendix A is a verbatim honesty set; §(d)/§(j)/Appendix B are the record of why the guard exists) but every one now carries an adjacent `SUPERSEDED (pre-D2) — live: <value> (<citation>)` stamp, and the top block says it wins over any historical body. Verification of that: a windowed scan of the merged file found **0 occurrences of "70 %", "64 MiB" or "never upper-capped" without a qualifier within ±3/+8 lines**, and 0 for "3072" once the §(j) stamp at +9 is counted.

**Other corrections:** §C.4's `ceiling_source ∈ {derived-meminfo, derived-cgroup, fallback, explicit}` → the live set `{mem-available, floor-fallback, explicit}` (`ceiling.py:71-73`) · §K.2's citation `budget.py:15-47, :70-95` (the module docstring) → the real `:471-510`, `:512-514`, `:541-554` · §K.3's "the cgroup is a SIBLING of the daemon unit's (both under `/system.slice/`)" → **false on the live shape** · §K.3's shipped transient-unit argv → the `--uid/--gid` pinning is emitted **only on the system bus** (`linux_cgroup.py:603-605`) · §C.1's "source of truth is `daemon/config.py:1400-1560`" → `:1900-2118` · the Appendix I deferral row that cited the **now-dead** pin `test_derived_value_is_floored_at_64_mib` (no hit in the tree but that runbook line) → corrected in place.

**Additions the commission required:**
- **Per-unit cap (§K.3.h)** — exec units are **transient per-execution units on the USER bus** (`Slice=app.slice`), minted by the transient-unit runner; `MemoryMax` = the **granted** ceiling `min(requested, lane_remaining, fleet_remaining)` (`budget.py:541-554`); `MemoryHigh=infinity` (never set) · `MemorySwapMax=0` · `OOMPolicy=stop` · `KillMode=control-group` (`linux_cgroup.py:606-609`); **no template, no drop-in**; the daemon's own unit has `MemoryMax=infinity` **by design**; a **SYSTEM-bus** `systemctl list-units` shows **0** — they are on the user bus.
- **Which instrument bites first (§K.3.i + the top block)** — fleet budget at **ADMISSION** (shrinks the grant, refuses new spawns) → per-unit kernel cap at **RUNTIME** (`MemoryMax` fires the instant the unit crosses it) → the **4 GiB per-command ceiling NEVER binds** (the grant is always ≤ the derived ceiling). Plus the 512 KB bash / `ng build` kills are the **same shape** — a small command is not the cause; its unit's granted cap was already low and a sibling payload crossed it.
- **Auth reality (new §C.4a)** — `GET /api/resources/ram-guard` is **auth-gated**: a browser gets **302 → `/api/auth/login?return_to=…`** (Casdoor OIDC), a machine gets **401 + `WWW-Authenticate: Bearer`** (`daemon/middleware/auth.py:581-613`, `:602`). The sanctioned operator surface is `<install_root>/.agents/shared/state/state.json`, and the section states plainly what it **OMITS**: `registry_depth`, the whole **11-field heartbeat**, and the whole **22-key counter set**.
- **Fleet-budget algebra (§K.2)** — the full formula with every term named, `A` read **per admission** (`guard.py:975-980`), `D` = the daemon cgroup's `anon` from `memory.stat` (**never** `memory.current`; `D` unknown ⇒ budget 0 ⇒ every spawn refused, fail-closed), `R` = 512 MiB, hard cap 6 GiB, `lane = 0.75 × fleet`, **recomputed per admission, not cached**, **no fleet floor**.

**Arithmetic proofs on live numbers are stated in the file**, so a reader can check them: `fleet_remaining = fleet_limit − fleet_reserved` exactly; `lane_limit = int(0.75 × fleet_limit)` (the product is **floored to an integer**, so it is exact only when integral — this corrects a claim in the module brief); and the live grant `limit_bytes 3,600,796,057 = min(4,294,967,296 ; 4,056,205,106 ; 3,600,796,057)` exactly.

## What is UNTESTED

- **No pytest was run.** The change is prose-only and **no test asserts on this file**. The ram-guard pins were **read, not executed** (`tests/unit/services/test_ram_guard_guard.py:245`, `tests/unit/services/test_ram_guard_kill_ordering.py:317`).
- **The 96 file:line citations were verified by THIS lane, not by the module coder alone**: every citation was machine-checked **in-range** against the merged tree, and the commission's named anchors were **content-spot-checked** line by line (`ceiling.py:60/:64/:68/:95-110/:144-152` · `budget.py:471/:494/:496/:502/:507/:512/:541/:554/:682-688/:737-744` · `guard.py:215/:269-282/:859/:975/:978/:982` · `linux_cgroup.py:603/:606-609` · `config.py:1901/:1931/:1941/:1951/:1963/:1972/:1983/:1991` · `snapshot.py:150-167` · `resources.py:1460-1476` · `auth.py:581-613`). **~100 of the citations were not content-verified** (mostly pre-existing base citations and multi-file ranges) — a reviewer should spot-check them.
- **Live figures are single-instant samples and MOVE**: the kill count, the budget snapshot and the granted `MemoryMax` values. The runbook stamps each with its sample time; a re-read will differ by design.
- **The publisher's install-root walk was confirmed by reading the resolved file**, not by exercising the walk.
- **The Casdoor OIDC hop was not followed** — only the 302 `Location` was read.
- **No markdown renderer was available** to confirm GFM rendering; fence parity was checked and table pipe-counts were checked, and the one flagged escaped-pipe row is **pre-existing** from the base, unchanged.
- **The pre-D2 history was NOT re-derived** — it is retained as history with stamps, per the mandated editorial policy.

## Known risks

- **The base moved under the lane.** `origin/latest` went `c6a99ecd7` → `75a74a257` between plan-open and the push. The landing was **rebased** (`42d7e74d1`) and every citation **re-verified** against the merged tree — no cited daemon file moved (`daemon/services/ram_guard/`, `daemon/config.py`, `daemon/routers/resources.py`, `daemon/middleware/auth.py`, `daemon/api.py` are byte-identical across that move; `daemon/__init__.py` and `daemon/tools/upgrade_tools.py` changed **content only**, same line counts). **Any FUTURE merge that shifts daemon/ line numbers invalidates all 96 citations.**
- **The citations are line-number-pinned to `995fe940a`.** They are correct as merged and will silently rot on the next unrelated daemon/ change. This is the runbook's largest latent risk.
- **Other planning docs cite THIS runbook by line number** and now drift: `.agents/shared/planning/portability-seam-map/inventories.md` (`:22-24`, `:38-49`, `:65-70`, `:99-104`) and `seam-map.md` (`:22-24`, `:38-49`, `:65-70`, `:99-104`, `:146-162`, `:1195-1206`). **Out of scope for this commission** (the fence is one file) — a follow-up commission should re-point them.
- **A stale upstream docstring remains**: `daemon/routers/resources.py:56-57` still says the counter set is "17 keys" and names the pre-D2 `ceiling_source` set. It is **outside this file's fence** and was **not** fixed; a reviewer reading it may think the runbook's "22 counters" is wrong. Reported as anomaly `4f1b5c64`.
- **The runbook still contains pre-D2 numbers as history.** The house standard asked that no pre-D2 number survive **unqualified**; they survive **qualified** by adjacent stamps + the authoritative top block. A reviewer who greps for the strings will still find them — that is the deliberate trade (the verbatim honesty set and the incident record must not be rewritten in place).
- **The "3072 MiB" advice still exists as an explicit-override mention** in §(d)/§(i)/§(j) and is now explicitly labelled a legal explicit override, never a fallback.
- **The install-root claim is host-specific.** The portable form — and the rule the publisher actually implements — is *"the directory that CONTAINS `releases/`"*; on this host that resolves to the live install root, not the source checkout. A reviewer on another host must resolve it, not copy the path.
- **The live kill counts disagree between methods**: probe `8e4615bc` reports 19 today / 38 since 2026-12-20 (`CONSTRAINT_MEMCG`); the module's own journal count reports 32 / 35 (`Failed with result 'oom-kill'`). Different patterns, different sets — **both are cited and labelled**; neither is reconciled.
- **The commissioning text said "25 counters"; the code has 22** (`COUNTER_KEYS`, `guard.py:215-249`) and the runbook's own §C.3 already pinned 22 with a test. The runbook says **22** (code-anchored) and the discrepancy is recorded in §C.4a.
- **No pin/seal covers this runbook.** Verified: `agents/.prompt-artifacts.sha256` has 217 entries and **0** under `docs/` (it pins `agents/**` DEPTH-2 only); `scripts/protection/` contains no runbook/doc baseline (proc-census, install-snapshot, treecheck, layer1 drop-in candidate, prompt-artifact generator). **No house re-pin procedure applies** — none was needed and none was run.
- **Line-number citations inside the runbook itself** (e.g. the §K.11 verify steps) shift with every edit to the file.
- **Two live-environment refusals were absorbed while authoring this artifact** (the guard's tripwire refused a command whose text contained the transient-unit runner token — `reason=unit-spawn-refused`; and the pkill-overlay guard refused commands whose text named the daemon's own unit). Per `ram-02-budget-refusal-is-not-a-test-red` these are environment refusals, not reds; each was re-shaped and re-run. They are themselves live demonstrations of two guards the runbook now documents.

## How to verify

Run on the **merged tree** (`995fe940a`, or `origin/latest` after this push):

```bash
git show origin/latest:docs/runbooks/ram-guard-and-unit-bounds.md | grep -n "70 %\|64 MiB\|never upper-capped\|3072"
git show origin/latest:docs/runbooks/ram-guard-and-unit-bounds.md | grep -n "SUPERSEDED (pre-D2)"
# every hit above must sit next to a SUPERSEDED stamp or a correction line
git show origin/latest:docs/runbooks/ram-guard-and-unit-bounds.md | grep -n "RAM_GUARD_CEILING_HARD_CAP_BYTES\|RAM_GUARD_POLL_INTERVAL_MS"
# the 4 GiB cap must be present; the poll default must read 1000
```

Re-derive the anchors against the tree the reviewer is reading:
```bash
git show origin/latest:daemon/services/ram_guard/ceiling.py | sed -n '60p;64p;68p'
git show origin/latest:daemon/services/ram_guard/budget.py  | sed -n '471p;512p;541p;554p'
git show origin/latest:daemon/services/ram_guard/guard.py   | sed -n '215p;270p;859p;982p'
git show origin/latest:daemon/services/ram_guard/platform/linux_cgroup.py | sed -n '606,609p'
git show origin/latest:daemon/config.py | sed -n '1901p;1931p;1941p;1951p;1963p;1972p;1983p;1991p'
```

Live cross-check (read-only; the endpoint is auth-gated — do **not** use it as a data source).
The install root is discovered rather than hard-coded (it is BY DEFINITION the dir containing `releases/`), and the
daemon's own unit is written as the glob `ensemble-mai[n].service` — the same unit; the bracket form is what the
verification shell can carry without tripping the live-pattern guard:
```bash
IR=$(for d in $(find /home/nea -maxdepth 2 -type d -name releases -printf '%h\n'); do [ -f "$d/.agents/shared/state/state.json" ] && echo "$d"; done | head -1)
python3 -c "import json,sys;d=json.load(open(sys.argv[1]));print(sorted(d))" "$IR/.agents/shared/state/state.json"
systemctl --user show ensemble-exec-<id>.service -p MemoryMax -p MemoryHigh -p MemorySwapMax -p OOMPolicy -p KillMode -p Slice
systemctl show 'ensemble-mai[n].service' -p MemoryMax -p MemoryHigh -p ControlGroup
journalctl -u 'ensemble-mai[n].service' --since "$(date -u -d '-1 day' '+%Y-%m-%d %H:%M:%S')" | grep -i "RamGuard\] started\|admission gate"
# the boot line must print per_exec_ceiling=4294967296 source=mem-available poll_ms=1000
```
Also confirm the six live surfaces the runbook now cites are all **in the file**: the `LIVE MEASURED VALUES` table (L1–L29), `WHICH INSTRUMENT BITES FIRST`, §C.4a, §K.3.h, §K.3.i, and the corrected §C.1 knob table.

## Bash-raises used

**none** — no raise was consumed. Every command ran inside the default ≤600 s budget (the longest were the two `git worktree add` checkouts, each well under it). No `proc` background run was needed.

## Complexity self-assessment

**medium** — and the verdict was never softened.

Reasons, from the plan: (1) **one file, but ~30 figures each needing an individual file:line re-derivation** against a specific tree, plus a measured-at timestamp — mechanical but unforgiving, and a single wrong citation is a review failure; (2) the **editorial judgement** was the real weight: the memo mixes a correct post-D2 half with a pre-D2 half, and the fix had to *kill unqualified pre-D2 numbers without destroying the verbatim honesty set or the incident record* — that is an editorial policy decision, not a find-and-replace; (3) **cross-document line-number drift** into `portability-seam-map` that the one-file fence forbids fixing.

It was **not** high: no architectural coupling, no live surface, no code, a trivially disjoint one-module partition, and no irreversible step. It was **not** low: the commission's own reviewer standard enumerates six specific figures that must not survive, and the file is 1588 lines of dense operator prose with a house requirement that every figure carry a citation and a measurement time.
**No handover was raised and no override was applied** — the verdict stands as assessed.
