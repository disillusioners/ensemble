# HANDOFF — close-gate-occupancy-unknown-refuse

HANDOFF_PATH = .agents/shared/planning/sonic-team/close-gate-occupancy-unknown-refuse/HANDOFF.md

Commission: make the stage-tree Close Gate's PER-REMOVAL OCCUPANCY LEG uid-scoped and
fail-closed on UNKNOWN, then (three binding addenda) the cgroup ruling, the privileged lsof
completeness lever + the per-removal gate, and the process-domain normaliser split.
Base (origin/latest at plan-open): f7149382f813725f63fcd339fa36940b70b636d9
Integration branch: feature/close-gate-occupancy-unknown-refuse
Integration tip: **157294168** — **NOT landed** (origin/latest is still f7149382f). Per the
re-dispatch order: NO LANDING until a FRESH reviewer and a FRESH tester pass the new tip.
No tag cut, no releases/ write, no stage, no bump, no promote, no registry/DB contact.

Merge order (dependency order, each `merge --no-ff`):
  slot 1  …-m1-core          7f18f1a30 -> b26c83261   (core + executor + runbook)
  slot 2  …-m2-tests         53c64b6d7 -> 650ba028e   (22 tests + the ruling re-pin)
  slot 3  …-m3-fix           d4f0066e4 -> 00faa4a6a   (cgroup ruling + F1/F2/F3 + runbook)
  slot 4  …-m4-fix-tests     d0bc78c85 -> 20cf47d14   (ruling/F1/F2/F3 tests + N9 re-pin)
  slot 5  …-m5-fix           0904009fd -> 65cc1de03   (space-free F2 token + pack capture hygiene)
  slot 6  …-m6-addendum      db4efabd0 -> 285559ddd   (per-removal gate + privileged lsof leg)
  slot 7  …-m7-domain-split  bf55c987c -> 151e1849b   (process-domain normaliser split)
  slot 8  …-m8-tests-pack    5be1d13a0 -> 157294168   (domain-split tests + FACT-2 re-points + N9)
  plus: 38aa0112b (handoff v1), 6c5b9b5fb (tester evidence, Carried B — committed deliberately).

## Files touched across modules

### Source (m1, m3, m5, m6, m7)
- scripts/maintenance/disk_reclaim_eligibility.py — the occupancy vocabulary + collector +
  `evaluate_occupancy`; the cgroup ruling; the lsof leg (`LsofScan`, `parse_lsof_fpn`,
  `evaluate_lsof_occupancy`, `merge_occupancy_legs`); and (m7) `normalise_process_path` +
  `path_is_within_process`, with `normalise_path` BYTE-IDENTICAL (verified: both bodies 1251
  chars, equal).
- scripts/maintenance/retire_stage_trees.sh — the executor: cached scans, `occupancy=` /
  detail-on-stderr / `--json` fields, the PER-REMOVAL GATE (`REFUSE(now-occupancy-unknown)`,
  rc=4), the lsof capture (cwd + ONE global, no `+D`), the F2 stand-ins + `_spacefree`.
- docs/runbooks/stage-tree-lifecycle.md — §S4b: the leg, the ruling, the two legs + strict
  merge + the gate, the +D ban, the rc=1 distinction, the hidepid latent trigger, the domain
  split, the measured paragraphs.

### Tests (m2, m4, m8) + the pack
- tests/unit/test_retire_stage_trees.py (registered pack `retire_stage_trees`)
- tests/unit/test_disk_reclaim_eligibility.py (registered pack `disk_reclaim_eligibility`)
- test/packs/disk_auto_mgmt_seam_probes.sh (N9 ONLY — re-pinned twice; N2/N6 untouched)

### Evidence (committed deliberately — Carried B)
- .agents/tester/RESULTS/sonic-close-gate-occupancy-unknown-refuse-results.md (the round-1
  TEST: PASS record for tip 38aa0112b; a FRESH gate must produce a new one for 157294168)

## What changed

The removal decision is now made by a **per-removal occupancy gate** over **two merged legs**:

1. **LEGS.** (i) The privileged **lsof** leg — PRIMARY, ALL-UID: cwd via
   `sudo -n lsof -a -d cwd -Fpn`, open files via ONE global `sudo -n lsof -Fpn` parsed in
   Python (**never `+D`** — it times out), ONE cached capture per decision pass, rc=1 + EMPTY
   stderr = complete/no holders vs rc=1 + stderr / rc>=2 / timeout = ERROR ⇒ UNKNOWN.
   (ii) The **uid-scoped /proc** leg — FALLBACK, owner-uid only, five legs (cwd, exe, every
   fd/*, maps, cmdline), under the **cgroup ruling** (an unreadable same-uid pid is OUT OF
   SCOPE only when EVERY hierarchy line resolves under
   `user.slice/user-<uid>.slice/user@<uid>.service/init.scope`; anything else ⇒ UNKNOWN with
   pid + comm + cgroup).
2. **MERGE IS STRICT.** HELD if either leg finds a holder; UNKNOWN if either leg is
   unknown/incomplete; NOT_HELD only when both are COMPLETE and holder-free. The lsof success
   never masks a /proc error and vice-versa.
3. **NORMALISER IS SPLIT BY DOMAIN.** `normalise_path` (registry) is byte-identical and still
   refuses interior whitespace; `normalise_process_path` refuses ONLY NUL/CR/newline (no
   surrounding-whitespace strip, trailing slashes collapsed keeping `/`) and
   `path_is_within_process` is used for EVERY occupancy leg, the TREE side, and the
   ancestor-cwd clause. F1's fail-closed guard is preserved, narrowed to real refusals.
4. **THE GATE (FACT 2).** `evaluate_tree` records the occupancy verdict (text line
   `occupancy=<verdict>`, STDERR `occupancy-detail:`, `--json` fields) but **refuses nothing**
   — the process census is permanently partial on this host. The refusal lives in the
   --apply loop, between the fresh re-decision and `git worktree remove`:
   `REFUSE(now-occupancy-unknown) <path> reason=held:<detail>|unknown:<detail>` on STDERR,
   rc=4, tree NEVER removed — unless that tree's per-removal occupancy is COMPLETE and
   HOLDER-FREE. Nothing else in the apply loop changed (still `git worktree remove` only).
5. **NOTHING WEAKENED.** D7 `held=` leg, proc tri-state, every existing refusal, the
   pointer-copy guard, `git worktree remove`-only, the `--proc-root` seam, the cgroup ruling's
   component-wise/every-line/leaf-only narrowness, F2, F3 and stdout byte-identity all stand.

**FINAL DRY-RUN (tip 157294168, from /tmp, real repo, NEVER --apply, rc=0):**
`candidates=17 keep=2 refuse=15 retire=0` · occupancy **17 held / 0 unknown / 0 not-held** ·
lsof leg **complete** (`source=sudo pids=300 cwd-names=300 open-names=21735 excluded=3
elapsed_ms=1827`) · /proc leg `scanned=294 excluded=3 vanished=0` · per-pass ~17.5 s.
The 16-unknown case that the domain split targeted has COLLAPSED (0 `unparseable-path`).

## What is UNTESTED

- **The real-host apply path.** Never exercised (fence). The per-removal gate is proven only on
  synthetic fixtures and the `--lsof-fixture` seam.
- **The real-host all-UID lsof leg's hold detection beyond the ancestor-cwd class** — only
  synthetic captures are exercised by tests.
- **The maps leg's narrowed F1 guard is UNREACHABLE** (M8 anomaly `863e79f6`): a NUL in a maps
  pathname raises `ValueError` and CR/newline is truncated by `splitlines` before the guard
  sees it. Minor; reported to the owning coder.
- **The pack's N2/N6** — red at BASE and at the tip (7 passed / 2 failed): the pack's census
  fixture lacks the `scope: whole-table` marker. Pre-existing, out of scope, untouched.
- The full repo suite / other packs; the real-install copy of the core.

## Known risks

1. **THE RESIDUAL (headline) — the gate is still INERT, now by HELD not UNKNOWN.** Every
   candidate is HELD by **249 pids, every one via the `ancestor-cwd` leg**, and **no other
   leg**: `pid=1 systemd`, `pid=2 kthreadd`, and ~247 kernel workers
   (`kworker/R-rcu_g`, `rcu_tasks_kthread`, `ksoftirqd/0`, `migration/0`, `idle_inject/0`,
   `cpuhp/0`, …), **all with cwd `/`**. The clause never fired under the uid-scoped /proc leg
   (measured: **0** same-uid pids at `/` or `/home/nea`), but the **all-uid lsof leg turns
   `init`'s cwd into an ancestor of every tree**. `retire=0` in apply until ruled. Options:
   (a) scope the ancestor clause to the tree OWNER's uid (matching the /proc leg), (b) exclude
   `/` (or any cwd that is an ancestor of every candidate), (c) flip
   `OCCUPANCY_ANCESTOR_CWD_HOLDS`. **A RULING, not a code defect — not narrowed by this lane.**
2. **Residual UNKNOWN table: EMPTY** (the leader asked for pid/leg/cgroup per residual UNKNOWN
   — there are none). The transient `sudo` class (same-uid, non-dumpable, non-init cgroup)
   would still be a `/proc`-leg UNKNOWN under the strict merge, but it did not occur in the
   final measurement.
3. **`ownership=unavailable(vocabulary-import-failed:{VOCAB_ERR})`** (executor ~:794) still
   carries the space-bearing `VOCAB_ERR` into the whitespace-delimited receipt — the same
   defect family as F2, one site left (anomaly `e14e3f1c`, out of scope).
4. **Scan cost.** ~17.5 s per pass (the /proc scan dominates; the lsof capture is ~1.8 s). In
   --apply the fresh per-removal re-decision re-scans per candidate ⇒ O(candidates × scan).
5. **Determinism rule for tests.** Every executor test must pass `--proc-root` (the lsof leg
   abstains by design) or `--lsof-fixture`; a test running the executor against the real host
   would be host-dependent (init holds everything).
6. **The lsof leg's own-tree exclusion** is transitive over /proc only; under `--proc-root`
   seams the leg abstains by design.
7. **chmod-000 fixtures require a non-root runner** (root ignores the mode).
8. **No `wt.claim`/`wt.active` census row was written** — deliberate, per the registry/DB fence.
9. **Lane/tooling incidents:** the first m2-tests coder died at birth emitting raw tool-call
   markup (anomaly `ea50d6d8`); the fleet RAM guard saturated twice and blocked this lane's
   bash surface (anomaly `b57e8e15`).

## How to verify

On the merged tree (tip 157294168), from a cwd that is NOT an ancestor of any candidate tree:

```bash
# 1. both registered pytest modules (gate-verifiable packs)
cd /home/nea/ensemble-src-wt-close-gate-occupancy-unknown-refuse
/home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/test_retire_stage_trees.py tests/unit/test_disk_reclaim_eligibility.py \
  -q -p no:cacheprovider
#    expected: 254 passed (180 + 74)

# 2. the registered seam pack (sandbox-only, read-only against the real host)
bash test/packs/disk_auto_mgmt_seam_probes.sh
#    expected: 7 passed / 2 failed (N2, N6 — pre-existing at BASE), N9 GREEN

# 3. dry-run against the REAL repo — NEVER --apply — from /tmp
cd /tmp && bash /home/nea/ensemble-src-wt-close-gate-occupancy-unknown-refuse/scripts/maintenance/retire_stage_trees.sh \
  --repo /home/nea/ensemble-src
#    expected: candidates=17 keep=2 refuse=15 retire=0, occupancy=held x17,
#              stderr `lsof-census telemetry: state=complete(...)`

# 4. the residual: every holder is the ancestor-cwd leg on cwd=/
grep '^occupancy-detail:' <stderr> | grep -o '[0-9]*:[a-z-]*' | sed 's/^[0-9]*://' | sort | uniq -c

# 5. the domain split (registry normaliser strict, process normaliser permissive)
python3 -c "import sys; sys.path.insert(0,'scripts/maintenance'); import disk_reclaim_eligibility as d; \
print(d.normalise_path('/a b/c'), d.normalise_process_path('/a b/c'), d.path_is_within_process('/tmp/foobar','/tmp/foo'))"
#    expected: None /a b/c False
```

## Bash-raises used

none — no bash raise was consumed. For the record: the fleet RAM guard refused ~12 short
commands across two saturation windows (`budget-reservation-saturated`, one window with
`fleet_remaining_bytes` negative) — anomaly `b57e8e15`; the bash tool's own guard refused two
commands (an unexpanded `$WT` in a git path; a commit paired with an index-mutating verb) and
both were re-issued in the compliant form. Long runs went to `proc`, never to a raise.

## Complexity self-assessment

**medium** — as assessed at §2.5 (explore → plan → verdict → dispatch), unchanged. The
commission grew by three binding addenda (cgroup ruling, lsof lever + per-removal gate,
process-domain normaliser split) but each was a contract-pinned change in the same two
safety-critical files plus their tests; no DB/schema/release surface; every failure direction is
fail-closed. What kept it out of `high`: a pinned contract before every dispatch, a registered
test suite that mutation-proves each change, and the fact that the operational consequences
(inertness) are RULING questions the leader resolves — not complexity. The band is not softened
by the fact that the work is NOT landed: that is a gate decision, not a complexity verdict.
