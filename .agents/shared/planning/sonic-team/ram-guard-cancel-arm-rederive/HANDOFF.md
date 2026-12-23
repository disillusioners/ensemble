# HANDOFF — ram-guard-cancel-arm-rederive (PHASE 1: branch-first, gate-before-merge)

Task slug: `ram-guard-cancel-arm-rederive` · Board: `wi-ce8a05ad` · Anomaly: `94205b1f`
Lane: sonic-developer · Requested by: the front door (Ari) under the Emperor's standing ruling
("broken instruments get fixed, not reported upward") · Front-door rulings: Ari c0bf0f34
(job bb53b90e), 2026-12-23 ~09:5xZ (sequencing) · ~10:2xZ / ~10:3xZ (scope, CONDITION 1, CONDITION 2) ·
~11:5xZ (the VALUE CAP — `ROOT_SCAN_MAX_DEPTH`).

| fact | value |
|---|---|
| Feature branch | `fix/ram-guard-cancel-arm-rederive` |
| Branch base (origin/latest at branch time) | `2e45d516bdc88265c8db96a4d95e6b4f8572abf5` (v0.32.139) |
| Latest re-base | `origin/latest` MOVED **TWICE** while the gate was pending, and **both re-bases were made with ZERO file overlap** (`comm` over both changed-file sets each time): (1) `2e45d516b` → `bf88faad8` ⇒ merged `--no-ff` as `036919d6f` — `git diff --stat 2e45d516b bf88faad8` = `daemon/manager.py` (+4/−2), `tests/unit/services/test_rag_health_delivery.py` (+29/−2), the other lane's HANDOFF; (2) `bf88faad8` → `64b91eb5e` ⇒ merged `--no-ff` as `5672d02b2` — `git diff --stat bf88faad8 64b91eb5e` = `tests/test_chart_tools_reuse_integration.py` (+424/−…), `tests/unit/test_worktree_retire.py` (+636/−…), the suite-hardening lane's HANDOFF. **Nothing of this branch's, either time** |
| Module A branch | `sonic/ram-guard-rederive-a` @ `7b1f4e90d` (port) + `73f07e5cca` (CONDITION-1 narrowing) + `6686a63c3` (the VALUE CAP) — merged `ef851e908` + `2ce4f02fc` + `e319ac60a` |
| Module B branch | `sonic/ram-guard-rederive-b` @ `26c65bd6b` — merged `ff2a2d1d8` |
| Merge order | A (slot 1, foundational) → B (slot 2), both `git merge --no-ff` into the feature branch |
| This tip's change set vs `64b91eb5e` | 14 files (13 source/test + this HANDOFF) — **no foreign file** |
| Merged to origin/latest? | **NO** — the branch carries its own gate first (front-door sequencing correction) |
| Tag / stage / promote | **NONE** (Phase 2 only, after an explicit "GATE PASSED") |
| Task worktree | `/home/nea/ensemble-src-wt-ram-guard-cancel-arm-rederive` (OPEN, census rows intact) |

**SOURCE for the gate wave (both premises are re-derivable from here).** The content is ported BY CONTENT
from `origin/feature/ram-guard-cancel-unit-stop` @ `7b50b5f98`, merge-base with latest `502e7eac6`;
**9 content commits**: `76ccd400c` → `b64478829` → `b293a084a` → `34b017f03` → `ccb7c9f57` →
`88212b187` → `1ccb2d2a7` → `1998e5be2` → `8c269154f` (the `merge(latest)` re-sync `62fdfc2d6` and the
release bump `7b50b5f98` are NOT ported). The branch's 9 content commits + this lane's CONDITION-1
narrowing + the VALUE CAP are the whole derivation. `git diff 64b91eb5e HEAD` on this branch is the
complete change set.

## Files touched across modules

Module A — `sonic/ram-guard-rederive-a` (ram_guard/ side: (e) + spawn-point cancel + CONDITION 1 + the cap)
- `daemon/services/ram_guard/reasons.py`
- `daemon/services/ram_guard/errors.py`
- `daemon/services/ram_guard/spawn.py`
- `docs/runbooks/ram-guard-and-unit-bounds.md`
- `tests/unit/services/test_ram_guard_root_scan.py` (NEW)
- `tests/unit/services/test_ram_guard_platform_gate.py`
- `tests/unit/services/test_ram_guard_fake_cgroup_release.py` (NEW)
- `tests/unit/services/test_ram_guard_spawn_point_cancel.py` (NEW)
- `tests/unit/services/test_ram_guard_ladder.py`

Module B — `sonic/ram-guard-rederive-b` (tools/ side: (a) + (a1))
- `daemon/tools/bash.py`
- `daemon/tools/proc_tools.py`
- `tests/tools/test_bash_ram_guard.py`
- `tests/tools/test_bash_ram_guard_cancel_confirmation.py` (NEW)

The two file sets are DISJOINT (0 overlaps) — verified at integration.

## What changed

The RAM guard's CANCEL ARM — previously existing only on side-branch commits — is re-derived onto the
current main line by CONTENT (never `git merge` / `git cherry-pick` of the source branch).

**(a) The cancel arm stops the UNIT before the client** (`daemon/tools/bash.py`, `except asyncio.CancelledError:`).
After `task.uncancel()` and BEFORE `_kill_process(proc, pgid=pgid)`: `_terminate_armed(_armed, force=True)`
then `_release_armed(_armed)`. ORDER MATTERS — stopping the unit while the client is alive avoids the
"not loaded" race; killing the client first lets the unit's cgroup persist and strands the reservation.
The stop CONFIRMATION is derived from the RELEASE ALONE (`_release_armed`'s return): the kill REQUEST
(`systemctl kill` ⇒ rc 0) must never stand in for a stop CONFIRMATION (`systemctl stop` ⇒ the cgroup is
empty ⇒ the payload is dead) — the old `or _stopped` shape is GONE (the reviewer's C-1; pinned by the
C-6 AST pin + two behavioural legs). The stop/release guards are `except BaseException` (CancelledError
derives from BaseException — it must never skip the release). On a confirmed stop the lane sets
`ram_unit_stopped=True` / `ram_stopped_unit=<unit>` so the T8 finally-shaped release sees the stop. The
cancellation is ALWAYS re-propagated (bare `raise`).

**(a1) The registry carries the armed handle** (`daemon/tools/bash.py`). `BashProcessEntry.armed:
Optional["ArmedExecution"] = None` (TYPE_CHECKING-only import — the runtime import never leaks), the
`register(...)` call passes `armed=_armed`, and `cleanup_instance` stops the unit THROUGH the enforcer
(`_terminate_armed(armed, force=True)`, guarded) BEFORE the existing pgid kill, then RELEASES it
(`_release_armed(armed)`, guarded) after the counted killpg and OUTSIDE the killpg try/except. Without
the release the paper does not come back on that path (the record survives to the 25-tick sweep). An
unarmed entry never reaches the enforcer.

**(e) The root-fs recursive-scan REFUSAL** (`daemon/services/ram_guard/`). `REASON_ROOT_FS_SCAN_REFUSED =
"root-fs-scan-refused"` joins `REASON_SET` (now 23) / `__all__` / `PRE_SPAWN_REFUSAL_REASONS`. The
detector (`command_is_root_fs_scan` — the ONE public name; no alias cluster) refuses a recursive scan
whose ROOT OPERAND is `/`. The refusal fires in `prepare_spawn` right AFTER the unit-spawn tripwire and
BEFORE the admission (a guard whose admit raises is never reached); operator ruling: REFUSE, never
scope-down. The refusal is NAMEABLE: the log names the reason + the tool + the scoped alternative, and
`PreparedSpawn.refusal_hint` carries the alternative into the agent-visible envelope (the `hint` kwarg
rides the envelope's MESSAGE tail — the 38-key envelope shape and its ORDER are untouched).

**THE EXACT PREDICATE (named, checkable by reading — CONDITION 1 + the VALUE CAP applied).** A command is
refused iff BOTH hold:
1. **"root-fs"** — one of its path operands normalises to EXACTLY `/` (`os.path.normpath`: `//`, `/./`,
   a trailing slash → `/`). `/proc`, `/sys`, `/home/...` are NOT root-fs (the port_holder's own
   `/proc/*/fd` walk must stay legal — POK `ram-guard-root-scan-refuse-root-only`).
2. **"recursive"** — the tool descends the tree with NO **small** EXPLICIT DEPTH BOUND:
   - `grep` needs an explicit recursion flag (`-r` / `-R` / `--recursive`, walked letter by letter:
     `-er` is `-e r`, `-drecurse` is recursion); without it, grep is never an offence.
   - `rg` / `ag` / `find` traverse BY DEFAULT — the root operand alone is the offence (the depth-bound
     discharge is `du`-scoped; see the named asymmetry residual below).
   - `du` traverses BY DEFAULT **but an EXPLICIT DEPTH BOUND discharges it — provided the bound is
     SMALL**: `ROOT_SCAN_MAX_DEPTH = 3` (a NAMED CONSTANT in `spawn.py`, never a literal in a predicate —
     a later change is ONE edit there plus ONE test edit). The bound is parsed from all four forms
     (`-d N`, `-dN`, `--max-depth N`, `--max-depth=N`) in the SAME operand walk as the operands (one
     walk, one truth). **A bound above the cap is NO bound** — `du -d 1000 /` is an unbounded scan
     wearing a depth bound as a disguise. **THE MAX RULE:** the effective bound is the MAXIMUM of every
     depth specification the invocation carries (`du -d 1000 -d 1 /` is REFUSED — a later small `-d` can
     never launder an earlier huge one). **A bound the guard cannot read is NEVER a bound** (the safe
     direction): a NEGATIVE value (`--max-depth=-1`), a NON-INTEGER value (`-d abc`) and a MISSING value
     (`-d` as the last token) are all NO bound, and one unusable specification POISONS the invocation.
   - **`-x` / `--one-file-system` is NOT a depth bound** — it bounds the FILESYSTEM, not the DEPTH, so
     `du -x /` still walks the whole root filesystem and STAYS REFUSED. The house's disk census
     (`du -x -d1 /`, board `wi-5d91c60d` — the census whose timeout once read as an empty population)
     is allowed because of the `-d1`, NOT because of the `-x`.
3. The scope is the ROOT SET `/` only; widening it is a one-line change and was NOT done.

   **KNOWN TEXTUAL LIMIT — F1 (a named residual, see Known risks 13):** the `--` end-of-options token is
   NOT modelled. `du -- -d1 /` is **ALLOWED** — the `-d1` after `--` reads as a depth bound while GNU `du`
   treats every token after `--` as a PATH operand (`-d1` is a path, `/` is the only operand) ⇒ an
   unbounded root scan is discharged. Contrived, non-blocking, same family as the symlink residual. The
   one-line fix (after `--`, every token is a path — no bound is recognised) rides the NEXT round.

Measured on this tip (`command_is_root_fs_scan`, `ROOT_SCAN_MAX_DEPTH = 3`):

| command | verdict | why |
|---|---|---|
| `du -x -d1 /` | allowed | the depth bound discharges it (the disk census) |
| `du -d0 /`, `du -d 3 /`, `du --max-depth=3 /` | allowed | depth-bounded at or below the cap |
| `du -d 4 /`, `du --max-depth=4 /` | REFUSED | the bound exceeds `ROOT_SCAN_MAX_DEPTH` ⇒ NO bound |
| `du -d 1000 /` | REFUSED | an unbounded scan wearing a depth bound as a disguise |
| `du --max-depth=-1 /` | REFUSED | an unreadable bound is never a bound (poisons the invocation) |
| `du -d 1000 -d 1 /` | REFUSED | the MAX rule — a later small `-d` cannot launder an earlier huge one |
| `du -sh /`, `du /` | REFUSED | depth-unbounded, root operand |
| `du -x /` | REFUSED | `-x` bounds the filesystem, not the depth |
| `du --time /` | REFUSED | depth-unbounded, root operand |
| `du -shx /home/nea/x` | allowed | targeted path (not the root) — the named-subtree alternative |
| `du -sh /proc/1234/fd` | allowed | `/proc` is not in the root set |
| `grep -r pattern /` | REFUSED | explicit recursion + root operand |
| `rg pattern /`, `find /` | REFUSED | recurse by default + root operand |
| `find / -maxdepth 1`, `rg --max-depth 1 /` | REFUSED | the discharge is `du`-scoped — the NAMED asymmetry residual |

**The spawn-point cancel** (`daemon/services/ram_guard/spawn.py`, `arm_prepared`). A cancellation landing
INSIDE `enforcer.arm()` used to strand the unit the enforcer had already minted (CancelledError derives
from BaseException, so `arm_prepared`'s `except Exception` never saw it; the lane's cancel arm skips its
cleanup because `proc` was never bound; the lane's finally returned the ledger grant — paper back, payload
alive, unaccounted). `_abandon_arm` now builds a UNIT-ONLY handle from the unit NAME already in hand
(`prepared.unit`), stops it, releases it and returns the ledger grant — and the paper is returned ONLY on
a CONFIRMED stop (an unconfirmed stop HOLDS the paper and is logged at ERROR with the unit named). A
tracked-shaped preparation (no unit) takes the no-unit path.

**Preserved from latest (not duplicated)**: `terminate_armed(armed, *, force=True)` at
`daemon/services/ram_guard/spawn.py:1876` ("kill THROUGH the enforcer — never a raw signal") and its three
call sites — **the anchors at THIS tip (F3-corrected: the earlier `spawn.py:1051` / `bash.py:2030` /
`:2078` / `:2070` / `:2315` were the line numbers at the ORIGINAL base `2e45d516b` and are STALE here)**:
the timeout arms' `_terminate_armed(_armed, force=True)` at `bash.py:2085` and `bash.py:2133`, the
containment verdict's `_release_armed(_armed)` at `bash.py:2125`, and the T8 finally-shaped release's
`_ram_lane_release(tracking_id, reservation_id, ram_unit_stopped, ram_stopped_unit)` at
`bash.py:2428`–`:2429` (the generic-exception arm's own call sits at `bash.py:2412`).

**Provenance / fidelity.** The ported files are byte-identical to the reviewed source content
(`origin/feature/ram-guard-cancel-unit-stop` @ `7b50b5f98`): all 9 Module-A files, `proc_tools.py`,
`tests/tools/test_bash_ram_guard.py` and `tests/tools/test_bash_ram_guard_cancel_confirmation.py` compare
`cmp`-identical; `daemon/tools/bash.py` is byte-identical to (latest's `bash.py` + the source branch's
patch applied with a +48-line offset), i.e. latest's newer `_ephemeral_post_call_reconcile_offloop` block
is PRESERVED and the reviewed hunks sit on top of it. The source branch's release-bump artifacts
(`CHANGELOG.md`, `daemon/__init__.py`, `pyproject.toml`, `uv.lock`, `tests/test_api.py`) are EXCLUDED.
The ONLY departures from the source content are this lane's two front-door-ruled amendments to
`spawn.py` (Module A's `73f07e5cca` narrowing + `6686a63c3` cap) and their tests/runbook.

**RELEASE-NOTE DRAFT (for the staged release notes — Phase 2).**

> RAM guard: the CANCEL ARM lands — (a) the cancel arm stops the UNIT before the client (terminate
> through the enforcer, then release; the stop CONFIRMATION comes from the release alone — a kill
> request is never a stop confirmation), (a1) the bash process registry carries the armed handle, so
> `cleanup_instance` stops and RELEASES the unit (the paper comes back on that path instead of
> surviving to the 25-tick sweep), (e) the root-fs recursive-scan REFUSAL (`root-fs-scan-refused`, the
> offending tool named, the scoped alternative in the envelope). The refusal's predicate, named:
> "root-fs" = a path operand that normalises to exactly `/`; "recursive" = descent with NO small
> explicit depth bound — grep needs its explicit recursion flag; rg/ag/find traverse by default; du
> traverses by default UNLESS it carries an explicit depth bound of at most `ROOT_SCAN_MAX_DEPTH` (3)
> (`-d N` / `-dN` / `--max-depth N` / `--max-depth=N`; the effective bound is the MAX of every spec; an
> unreadable bound is no bound), so the disk lanes' census `du -x -d1 /` stays legal (wi-5d91c60d) while
> `du -sh /`, `du -x /` (the `-x` bounds the filesystem, not the depth) and `du -d 1000 /` (an unbounded
> scan in disguise) stay refused. Also in this landing: the spawn-point cancel (a cancellation inside
> the enforcer's arm no longer strands the minted unit; the ledger grant is returned only on a
> confirmed stop).
>
> LANDING SHAPE — ATOMIC: (a)+(a1)+(e) land TOGETHER in ONE merge. The refusal-path envelope's `hint`
> kwarg is added by the ram_guard/ half and consumed by the tools/ half; the tools/ half alone raises
> `TypeError: unexpected keyword argument 'hint'` on the refusal path. There is NO partial landing.
>
> NAMED RESIDUALS — the post-promote first-live-run list (NOT a pre-promote gate): no live systemd unit
> was exercised (the cancel arm's real-unit path is proven against a fake cgroup tree; the opt-in
> real-scope pack `test/packs/ram_guard_scope_real_test.sh` was not run); no live agent-command refusal
> was exercised (the refusal is proven at the `prepare_spawn` seam); no live `cleanup_instance`
> exercise (the three external call sites were read, not run); the INHERITED ENV-STAMP RED
> (`test_bash_ram_guard.py::TestNoFalseAttribution::test_the_ram_arm_adds_no_child_env_stamp` — red
> under gate load, green in isolation and in the full-file run on branch AND base; an inherited
> test-isolation race, not this lane's — anomaly `4ed1df22`, with its owner).
> F1 — THE `--` END-OF-OPTIONS BYPASS (a textual bypass; contrived; non-blocking): `du -- -d1 /` is
> ALLOWED because the walker skips `--` instead of treating it as end-of-options, so `-d1` reads as a
> depth bound while GNU du treats it as a path operand ⇒ an unbounded root scan is discharged. Fix (one
> line): after `--`, every token is a path — no bound is recognised. The `--` test + the fix ride the
> NEXT round.
> THE ASYMMETRY RESIDUAL (named, kept, not fixed): the depth-bound discharge is `du`-scoped; find/rg
> depth-bounded root reads stay refused; the next round decides whether ANY depth-bounded root read is
> discharged, under the same value cap.
> CARRIED-OVER LIMITS: the spawn-point stop confirmation has two known limits — the D-Bus in-flight
> window (`StartTransientUnit` still in flight ⇒ the unit can start after the stop attempt) and
> `_stop_ok` counting rc=5 "not loaded" as a successful stop; and the detector is TEXTUAL — a symlink to
> `/` is NOT resolved and NOT refused, so the refusal is BYPASSABLE BY SYMLINK.
> FOREIGN GUARD REDS — ATTRIBUTED, not this lane's: this branch carries ZERO delta on the foreign
> structural guards. At the branch base `2e45d516b` the set was 5 failed / 2 errors / 205 passed; the
> current `origin/latest` `bf88faad8` carries ANOTHER lane's fix-forward for four of them (`fd63bb71d`
> aliases the IdlePolicy import to satisfy the canonical no-idle predicate; `465683a9e` arms the
> prod-room fence flag in the rag-health ari-room tests) — and this branch's re-base onto `bf88faad8`
> was made with ZERO file overlap, so those four went green because the TIP MOVED, not because of this
> change. On THIS tip the set is 1 failed / 2 errors / 210 passed; the remaining uuid6 ordering failure
> and the 2 DB-dependent errors are IDENTICAL on a detached tree at `bf88faad8` (attributed; zero delta
> from this branch). They remain on the record for the Emperor's A/B/C fix-forward; they are NOT this
> lane's to fix.

## What is UNTESTED

- **No whole-tree / full-suite run** (deliberate: the fleet RAM budget — a 2 GiB baseline is what ate the
  fleet budget at 2026-12-23 03:21Z). Only the targeted sets below were run.
- **No LIVE systemd unit.** The cancel arm's real-unit path (a live transient unit stopped through
  `systemctl stop`) was NOT exercised: the ported legs use a fake-cgroup-dir double and the REAL
  `LinuxCgroupEnforcer` against a fake cgroup tree under `tmp_path`. The opt-in pack
  `test/packs/ram_guard_scope_real_test.sh` (the one leg that mints a transient unit on the SYSTEM bus)
  was NOT run — it runs once, in a quiet window, on the tester's schedule.
- **No live agent-command surface.** The root-scan refusal was exercised at the `prepare_spawn` seam only;
  no live `bash` call was actually refused.
- **No live `cleanup_instance` / `instance_lifecycle` / `job_feedback_observer` exercise.** Those three
  call sites (`daemon/services/instance_lifecycle.py:2940`, `daemon/services/job_feedback_observer.py:3553`
  and `:3581`) were READ and confirmed compatible (they pass only the instance id; the signature is
  unchanged) but were not run.
- **No live proc-lane refusal.** `proc_tools.py`'s `hint=` passthrough was unit-tested only.
- **Partial-merge configurations are UNTESTED.** The A↔B seam was proven green only in the MERGED tree.
  A branch cut with Module B alone would raise `TypeError: unexpected keyword argument 'hint'` on the
  refusal path; Module A alone is harmless (the cancel arm would simply be absent). **The merge to
  `origin/latest` is therefore ATOMIC — one `--no-ff` merge of the whole feature branch.**
- **The staged-release / promote path** — nothing staged, no tag, no promote (Phase 2 only).

## Known risks

1. **FOREIGN GUARD REDS — ATTRIBUTED, NOT THIS LANE'S, WITH ZERO DELTA FROM THIS BRANCH (restated at the
   gated tip's own base `64b91eb5e`, with the GATE's numbers — F4).** The gate's scope C (instance
   `185edb9d-0eef-4a20-ab3a-642e9032f6c1`) ran the seven foreign-guard files on BOTH the branch tip and a
   DETACHED BASE of `64b91eb5e`: **210 passed / 1 failed / 2 errors on BOTH trees, node-level diff 0/0 ⇒
   ZERO DELTA at the gated tip's own base.** Attribution: the one failure is the uuid6 ordering
   expectation; the two errors are the DB-dependent `PG_TEST_PASSWORD` blob-anti-join legs. **The four
   earlier reds went GREEN because the TIP MOVED** — lanes `05f789c1` / `bd22c29d` (git objects
   `fd63bb71d` / `465683a9e`), NOT because of this change — and both re-bases were made with ZERO file
   overlap (`comm` over both changed-file sets each time). The lane's own earlier runs agree with the
   gate: at the branch base `2e45d516b` the set was 5 failed / 2 errors / 205 passed (the four now-green
   reds were the no-idle-trigger AST guard and the three RAG-delivery contract breaks); on this tip
   1 failed / 2 errors / 210 passed. The REDS remaining on this tip:
   - `tests/unit/services/test_checkpoint_retention_lane_pins.py::TestUuid6OrderingDependency::test_the_uuid6_layout_puts_the_timestamp_in_the_high_bits`
     — a Python-3.13 `uuid.UUID.time` layout expectation.
   - The two `ERROR`s in `test_checkpoint_retention_lane_pins.py` (blob anti-join) — DB-dependent under
     the per-variable POSTGRES scrub.
   The four reds that WERE on the base and are now green on latest were: the no-idle-trigger AST guard
   (`aa3679c43`'s IdlePolicy re-introduction — `daemon/manager.py` carried
   `idle_policy=IdlePolicy.UN_GATED`) and the three RAG-delivery contract breaks — both owned by the
   other lane's fix-forward (`fd63bb71d`, `465683a9e`). They remain on the record for the Emperor's
   A/B/C fix-forward; **not this lane's to fix, and a gate must not re-litigate them as this lane's
   regression.**
2. **THE ASYMMETRY RESIDUAL (named, kept, NOT fixed):** the depth-bound discharge is `du`-scoped;
   `find / -maxdepth 1` and `rg --max-depth 1 /` stay REFUSED while `du -d N /` (N ≤ 3) is allowed. The
   condition protected the census instrument (`du`), and the refusal direction is the SAFE one for a
   guard that exists because a scan once went wrong. The next round decides whether ANY depth-bounded
   root read is discharged, under the same value cap.
3. **The cap bounds the TRIPWIRE's reach, not the process's I/O.** GNU `du` still traverses to compute
   totals within the bound; `ROOT_SCAN_MAX_DEPTH = 3` keeps that read bounded (root plus three levels),
   it does not make a root-fs read free. A lane needing a deeper census must measure a NAMED SUBTREE
   (not root-fs, and therefore not refused at all).
4. **SCOPE NOTE — the derivation ports MORE than the two source commits named in the first brief.** The
   9 content commits of the source head were ported (FINAL state) so the lane's own reviewed precision
   fixes are not re-regressed. Two refinements widen the first brief's literal wording: `du` joining the
   root-scan tool set, and the spawn-point cancel. Both are reviewer/approver-accepted on the source
   branch, and the `du` widening was itself narrowed + capped by the front door's CONDITION 1.
5. **The cross-module seam must land as ONE unit** (see "What is UNTESTED"): the tools/ half alone
   breaks the refusal path.
6. **`register(..., armed=...)` is optional and only `bash.py` calls it** — a registry entry created by
   any other caller would carry `armed=None`, and `cleanup_instance` would NOT stop a unit for it. No such
   caller exists today (verified: the only `register` call is in `bash.py`).
7. **Two known limits of the spawn-point stop confirmation** (stated in the source branch's docstring, NOT
   fixed here): the D-Bus in-flight window (`StartTransientUnit` still in flight ⇒ the unit can start after
   the stop attempt) and `_stop_ok` counting rc=5 "not loaded" as a successful stop.
   **THE T8 FACT (F3 disclosure):** the lane's T8 finally-shaped release returns the LEDGER GRANT
   **UNCONDITIONALLY** — the pre-existing v0.32.49 LEDGER-FIRST contract (by `reservation_id`); only the
   RECORD side stays gated. **"The paper is returned ONLY on a CONFIRMED stop" is true of `_abandon_arm`
   (the spawn-point cancel), NOT of the lane's T8 finally-shaped release**, which is the general backstop
   for all six exit paths.
8. **The root-scan detector's contract is TEXTUAL** — it refuses a command that NAMES the root (`/`); a
   symlink to `/` is NOT resolved and NOT refused ⇒ **the refusal is bypassable by symlink** (runbook
   §K.3.d.1).
9. **RAM COST OF THE PROOF LEGS.** The 8-worker (`-n 8`) foreign-guard comparison peaked at 2.69 GiB of
   this exec unit's 3.86 GiB cap — the single heaviest leg of the lane. MemAvailable never fell below
   ~7.7 GB during the lane. Do not repeat the 8-worker pattern on a heavy file set.
10. **The killed-module hazard that caused the original incidents** (the RAM wall refusing every
    execution three times) is NOT touched by this branch: it stops a stranded UNIT on cancel, it does not
    change the RAM budget algebra. The root-scan refusal IS new behaviour for the agent surface — an
    agent that legitimately needed `/`-rooted recursion now gets a typed refusal with a targeted-path
    alternative instead of an OOM.
11. **`origin/latest` MOVED TWICE under this gate, both times with ZERO overlap.** (1) `2e45d516b` →
    `bf88faad8` ⇒ merged `--no-ff` as `036919d6f`; `git diff --stat 2e45d516b bf88faad8` =
    `daemon/manager.py` (+4/−2), `tests/unit/services/test_rag_health_delivery.py` (+29/−2) and the other
    lane's HANDOFF. (2) `bf88faad8` → `64b91eb5e` ⇒ merged `--no-ff` as `5672d02b2`;
    `git diff --stat bf88faad8 64b91eb5e` = `tests/test_chart_tools_reuse_integration.py`,
    `tests/unit/test_worktree_retire.py` and the suite-hardening lane's HANDOFF. **Both moves carried
    ONLY other lanes' files** (verified by `comm` over the two changed-file sets each time); the gates
    were re-run on the merged tip after each move. **A reader must be able to see that the four foreign
    reds went green because the TIP MOVED, not because of this change.**
12. **The runbook was edited twice in the cap round with overlapping line ops and needed one
    restore+redo from HEAD** (Module A's own disclosure). The committed diff is clean (+24 lines, one
    hunk pair) and was read at integration; worth a reviewer's glance.
13. **F1 — THE `--` END-OF-OPTIONS BYPASS (a textual bypass; contrived; non-blocking; same family as the
    symlink residual).** `du -- -d1 /` is **ALLOWED**: `_root_scan_du_paths` (`spawn.py` ~:1141-1144)
    skips the `--` token instead of treating it as END-OF-OPTIONS, so the `-d1` after it is read as a
    depth bound — while GNU `du` treats every token after `--` as a PATH operand (`-d1` is a path, `/` is
    the only operand) ⇒ an unbounded root scan is discharged. Measured on this tip: `du -- -d1 /` →
    allowed; `du -- /` → REFUSED (correct); `du -d1 -- /` → allowed (the `/` after `--` is the operand
    and the bound is real). **The one-line fix: after `--`, every token is a path — no bound is
    recognised.** **The `--` test + the fix ride the NEXT round** — the same round that decides whether
    ANY depth-bounded root read is discharged (the `du`-scoped asymmetry residual, item 2). NOT fixed in
    this landing (the gate passed it as a named residual).
14. **THE INHERITED ENV-STAMP RED (not this lane's — an inherited test-isolation race).**
    `tests/tools/test_bash_ram_guard.py::TestNoFalseAttribution::test_the_ram_arm_adds_no_child_env_stamp`
    — RED 5/5 on repeated in-session runs under gate load; GREEN in isolation on branch AND base; GREEN
    in the branch's full-file run (93 passed). Mechanism: the reaper's stamp stays in the parent
    `os.environ`, `scrub_spawn_env` does not strip it, and the test's expected set is derived AFTER the
    spawn ⇒ an inherited test-isolation race. The node exists on the base VERBATIM and this branch's diff
    touches NO env-handling line. NOT this lane's to fix — anomaly `4ed1df22` (major) is with its owner;
    it joins the post-promote first-live-run list.

## How to verify

Run from the worktree root (so `daemon` resolves to the tree under test). Python: the canonical venv
(`/home/nea/ensemble-src/.venv/bin/python`) — the worktree has no `.venv`. Fence prefix (PER-VARIABLE —
`env -u POSTGRES_*` is a SILENT NO-OP; never put a `#` inside a backslash-continued command; never a bare
`env`):

```
cd <worktree> && rm -rf daemon/services/ram_guard/__pycache__ && \
env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT \
    -u DATABASE_URL -u DATABASE_URL_POSTGRES -u PG_TEST_USER -u PG_TEST_PASSWORD \
    PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONPATH="$PWD" \
    <the commands below>
```

1. Ported + leader-named test files (expected: **239 passed**):
   `/home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/services/test_ram_guard_root_scan.py tests/unit/services/test_ram_guard_ladder.py tests/unit/services/test_ram_guard_platform_gate.py tests/unit/services/test_ram_guard_fake_cgroup_release.py tests/unit/services/test_ram_guard_spawn_point_cancel.py tests/tools/test_bash_ram_guard_cancel_confirmation.py -q -p no:randomly --tb=short --timeout=120`
2. The real-ballooning bash file (expected: **93 passed**) — MiB-scale injected ceilings only, ONE
   ballooning run at a time:
   `... -m pytest tests/tools/test_bash_ram_guard.py -q -p no:randomly --tb=short --timeout=150`
3. Registered packs (expected: `RESULT: PASS` each):
   `bash test/packs/ram_guard_kill_ordering_unit_test.sh` (fences in-script) ·
   `bash test/packs/ram_guard_fix_cycle_unit_test.sh` (fences NOT carried — run under the prefix) ·
   `bash test/packs/ram_guard_platform_gate_unit_test.sh` (fences NOT carried — run under the prefix)
4. Foreign structural guards (expected: **1 failed + 2 errors + 210 passed** on the current tip — the
   same set as a detached tree at `bf88faad8`; ATTRIBUTED foreign reds, see Known risks 1):
   `... -m pytest tests/unit/test_maintenance_no_idle_trigger.py tests/unit/services/test_rag_health_delivery.py tests/unit/test_maintenance_idle_starvation.py tests/unit/services/test_maintenance_fast_tick.py tests/unit/services/test_checkpoint_retention_lane_pins.py tests/job_queue/test_idle_gate_recency.py tests/unit/services/test_pok_librarian_unit.py -q -p no:randomly --tb=no --timeout=120`
   (the same set with `-n 8` gives the IDENTICAL failure set — order-independent, not asserted)
5. The predicate + the cap, measured (the table in "What changed"):
   `PYTHONPATH="$PWD" /home/nea/ensemble-src/.venv/bin/python -c "from daemon.services.ram_guard.spawn import command_is_root_fs_scan as f, ROOT_SCAN_MAX_DEPTH as C; print(C); print([(c, bool(f(c))) for c in ['du -x -d1 /','du -d 3 /','du -d 4 /','du -d 1000 /','du -sh /','du -x /','du -d 1000 -d 1 /','du -- -d1 /']])"`

**THE MUTANTS THAT MUST GO RED** (plant, run, restore EXACTLY — `git checkout -- <file>`; sha256
before/after must match; the unmutated tree is the POSITIVE CONTROL and must be GREEN):

| # | mutation | file / site | expected RED | observed on this tip (`5672d02b2`; code-identical to the docs-only tip — see the tree-hash proof in the receipt) |
|---|---|---|---|---|
| 1 | remove the unit-stop in the CancelledError handler | `daemon/tools/bash.py` — the `_terminate_armed(_armed, force=True)` inside `except asyncio.CancelledError:` | the cancel tests | **4 RED / 93 passed** — `TestSixExitPaths::test_the_cancellation_arm_requests_the_release`, `TestTheCancelPathStopsTheUnit::test_cancel_stops_the_unit_and_the_existing_leg_releases`, `TestTheCancelArmsPaperDisposition::test_leg_1_a_withheld_stop_confirmation_holds_the_paper`, `…::test_leg_2_a_confirmed_stop_returns_the_paper_in_the_same_call` |
| 2 | drop `armed` from the registry entry | `daemon/tools/bash.py` — `BashProcessEntry(pid=pid, pgid=pgid, armed=armed)` → `BashProcessEntry(pid=pid, pgid=pgid)` | the cleanup-releases-handle test | **1 RED / 1 passed (control green) / 91 deselected** — `TestCleanupInstanceStopsTheUnit::test_the_ram_tier_terminates_the_armed_unit_before_kill_group` |
| 3 | disable the root-scan refusal | `daemon/services/ram_guard/spawn.py` — `if _root_scan:` → `if False and _root_scan:` | the root-scan refusal legs | **2 RED / 150 passed** — `TestTheRefusalIsWiredIntoPrepareSpawn::test_a_root_scan_is_refused_before_the_admission`, `TestTheDuOperandWalker::test_the_refusal_is_nameable_and_carries_the_scoped_alternative` |
| 4 | remove the `du` DEPTH-BOUND discharge (CONDITION 1) | `daemon/services/ram_guard/spawn.py` — `if depth_bound is not None and depth_bound <= ROOT_SCAN_MAX_DEPTH:` → `if False and …` | the depth-bounded-`du` ALLOWED legs | **10 RED / 142 passed** — `TestTheDepthBoundDuIsAllowed::…` (the at-cap legs incl. `du --max-depth 3 /`, `du -d 3 /`) |
| 5 | RAISE the cap 3 → 1000 | `daemon/services/ram_guard/spawn.py` — `ROOT_SCAN_MAX_DEPTH = 3` → `= 1000` | the above-cap REFUSED legs | **8 RED / 144 passed** — the `-d 4 /` and `-d 1000 /` REFUSED legs + siblings + `test_the_cap_is_the_named_constant` |
| 6 | LOWER the cap 3 → 0 | `daemon/services/ram_guard/spawn.py` — `ROOT_SCAN_MAX_DEPTH = 3` → `= 0` | the at-cap ALLOWED legs | **10 RED / 142 passed** — the `-d 3 /` ALLOWED leg + siblings + `test_the_cap_is_the_named_constant` |

POSITIVE CONTROL (the unmutated tree on this tip): **239 + 93 + 12 + 181 + 27 passed** — every leg above
GREEN. All six mutants were restored with a sha256 before/after match and `git status --porcelain` empty.
**THE SELECTION PER MUTANT (the gate's precision note — the table states no selection, so it is stated
here):** mutant 1 runs `tests/tools/test_bash_ram_guard.py` **+**
`tests/tools/test_bash_ram_guard_cancel_confirmation.py` (97 nodes = 93 + 4; **two of its four REDs live
in the 4-node cancel_confirmation file** — leg 2's `-k` selection alone would yield only 2 REDs). Mutant 2
runs `tests/tools/test_bash_ram_guard.py -k CleanupInstance` (2 of 93 nodes). Mutants 3–6 run
`tests/unit/services/test_ram_guard_root_scan.py` **ALONE** (152 nodes) — their pass counts carry a benign
+4-node offset against the ported-set count (239 = root_scan's 152 + 87 others, incl. the 4-node
cancel_confirmation file); the RED sets are IDENTICAL.

**RAM COST (measured; each leg's peak = the exec unit's `memory.peak`, read in the SAME shell call as the
run; MemAvailable before/after from `/proc/meminfo`)** — on THIS tip:

| leg | peak | MemAvailable before → after |
|---|---|---|
| ported files + bash file + the three packs (239 + 93 + 12 + 181 + 27) | 404 MiB | 9 253 948 kB → 9 123 052 kB |
| foreign guards, serial (210 passed, 1 failed, 2 errors) | 987 MiB | 9 233 996 kB → 8 675 520 kB |

Earlier legs on the same code paths (pre-cap tip): 359 MiB (ported+bash+packs), 980 MiB (foreign guards,
serial), 311 MiB (the detached-`bf88faad8` baseline for the remaining foreign reds). Per-leg split on the
pre-amendment tip: 288 MiB (ported files), 363 MiB (the real-ballooning bash file), ≤ 363 MiB (the three
packs), 1051 MiB (foreign guards, serial), 2749 MiB (the earlier `-n 8` order-dependence proof — the
heaviest leg of the lane), 1070 MiB (the detached-base baseline at `2e45d516b`). No 2 GiB baseline and no
whole-tree run was performed — the house's budget rule for this commission.

## Bash-raises used

none — every command ran inside the default limit (the heaviest single command was the 7-file foreign-guard
serial run at 146 s and the `-n 8` proof at 57 s).

## Complexity self-assessment

**medium** — the verdict assessed at plan-open (§2.5) and UNCHANGED at integration, after the
CONDITION-1 amendment, after the VALUE-CAP round and after the base move. No handover was raised and no
override was sought. The reasons from the plan: two modules with DISJOINT file sets (0 overlaps); the
source content is pre-reviewed and mutation-proven on its own branch; every in-scope per-file diff was
verified to apply cleanly onto the base by `git apply --check` (latest had not touched `spawn.py`,
`errors.py`, `reasons.py`, `proc_tools.py` or the ram-guard tests since merge-base `502e7eac6`; `bash.py`
moved +51/−3 in non-overlapping regions); the integration risk is confined to ONE cross-module kwarg seam
(`hint=`), which was proven green only after the merge and is disclosed above. It did NOT reach
high/extremely-high: no new design, no architectural change, no migration, no daemon/live surface, and
every behaviour is pinned by mutation-sensitive tests. The two amendment rounds were each ONE scoped
re-brief to Module A's owner (the `spawn.py` owner) — not a re-split, not a new module.
