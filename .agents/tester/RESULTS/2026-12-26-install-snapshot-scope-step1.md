# Sonic Tester Results — install-snapshot-scope-step1

Verdict: TEST: PASS

Commission: install-snapshot-scope-step1 (Step 1 of the install-snapshot replacement — script scope change only, NO daemon work). Base f9552a29c, tip 217180e0e (origin/latest, v0.32.147). Independent gate, evidence reproduced (not rubber-stamped).

## Packs run

- test/packs/install_snapshot_scope_test.sh (thin wrapper) -> tests/test_install_snapshot_scope.sh (317 lines, hermetic bash pack).
- Invocation: cd $WT && timeout 600 bash test/packs/install_snapshot_scope_test.sh

## Per-pack counts

| Leg | Pack | Assertions | Result | Exit |
|---|---|---|---|---|
| L1 unmutated | install_snapshot_scope | 49 | PASS | 0 |
| L2 mutated (exclude line removed) | install_snapshot_scope | 34 pass / 15 fail | FAIL (expected) | 1 |
| L2 restored | install_snapshot_scope | 49 | PASS | 0 |

## L1 — positive control (unmutated)
Command: cd /home/nea/ensemble-src-wt-sonic-snap && timeout 600 bash test/packs/install_snapshot_scope_test.sh
Decisive output:
install-snapshot scope: PASS (49 assertions)
RESULT: PASS
Exit 0. 49 real assertions (not vacuous — section 7 mutation leg itself produced 4 RED-EVIDENCE lines).

## L2 — mutation sensitivity
Scratch mutation: removed the --exclude line from the shipped script (backup at /tmp/scratchpad/s.bak), re-ran the pack.
Decisive output (mutant):
install-snapshot scope: FAIL — 15 failed, 34 passed
RESULT: FAIL
Exit 1. 15 FAILs across section 1 (EXCLUDES shape: 3) + snap-1 (4) + snap-2 (4) + restore-copy (4). Payload dirs v0.32.100/147 present, releases/current target exists (not dangling), glob matches. Restoration: cp /tmp/scratchpad/s.bak; git diff empty; re-run green (49 assertions, exit 0).

## L3 — measurement reproduction
Commands + decisive output:
rsync -aHAXn --stats /home/nea/agents-ensemble/ <mktemp>/
  Number of files: 240,731 (reg: 202,264, dir: 38,463, link: 3, special: 1)
  Total file size: 6,297,154,960 bytes
  0:15.34 elapsed
rsync -aHAXn --stats --exclude '/releases/v0.32.*/' /home/nea/agents-ensemble/ <mktemp>/
  Number of files: 15,023 (reg: 13,570, dir: 1,449, link: 3, special: 1)
  Total file size: 331,492,731 bytes
  0:00.78 elapsed
find /home/nea/agents-ensemble -type f | wc -l            -> 202264
find /home/nea/agents-ensemble -path '*/releases/v0.32.*' -prune -o -type f -print | wc -l  -> 13570
Matches developer numbers (240,731 / 202,264 / 38,463 / 3 / 1 and 15,023 / 13,570 / 1,449 / 3 / 1; find 202,264 and 13,570). No RAM-guard kill; whole-tree walks completed. (Total file size drifts slightly vs handoff 6,295,358,270 B / 329,681,453 B due to live-tree changes; entry counts exact.)

## L4 — syntax + drift
- bash -n scripts/protection/ensemble-install-snapshot.sh -> OK (exit 0).
- Deployed-vs-repo diff: /usr/local/sbin/ensemble-install-snapshot.sh vs repo = the entire Step-1 behavioural delta (deployed is the PRE-Step-1 copy: RETAIN=96, no EXCLUDES, timer says 48h). NOT banner-only. /etc/systemd/system/ensemble-install-snapshot.service vs repo = banner-only (6 lines). /etc/systemd/system/ensemble-install-snapshot.timer vs repo = banner + Description delta. This is the documented pre-deploy state (host still runs the old script); deploy is operator-runbook only. See NOT-VERIFIABLES.

## L5 — no release / no stage
- git tag --points-at 217180e0e -> empty (no local tag).
- git ls-remote --tags origin | grep 217180e0e -> empty (no remote tag).
- Live install: releases/current -> v0.32.147 unchanged; 35 releases/v0.32.* dirs (unchanged, no new release dir).

## L6 — net-new reds 0 / hermetic residue
- Pack left ZERO scratch residue inside the tree: git status --short clean in the worktree after runs.
- Adjacent shipped tests touching scripts/protection/: only tests/test_install_snapshot_scope.sh (the new pack) touches ensemble-install-snapshot.sh. tests/test_prompt_artifact_baseline_stage.sh / .py reference scripts/protection/generate_prompt_artifact_baseline.py, an unrelated script. No other adjacent shipped test covers the install-snapshot script — stated explicitly.

## L7 — runbook executability (text only, no sudo/systemctl/live-path executed)
scripts/protection/README.md operator runbook: deploy (sudo install paths/modes 755/644, daemon-reload, timer restart, enable --now), verify live==repo (empty diff), verify effect (journalctl consumed, find count, du), restore re-test to SCRATCH destination only (never live tree), real restore path + release payload re-stage from git tag, rollback. All present and copy-paste runnable in form. No command executed.

## NOT-VERIFIABLES (volunteered)
- Real restore against the live tree was NOT run (fence) — pack proves scope of a snapshot and a restore COPY only.
- Live systemd deploy NOT done: host runs the PRE-Step-1 script (RETAIN=96, whole-tree). Drift is NOT banner-only (contrary to a naive banner-only expectation) — this is the documented pre-deploy state, not a code defect. Only the .service file is banner-only.
- Live prune 96->7 (approx 18 GB) NOT executed; /home/nea/agents-ensemble/.install-snapshots untouched (path: /home/nea/.install-snapshots).
- Host CPU accounting / real snapshot disk size NOT measured (rsync dry-run is a proxy).
- Release payload re-staged from a real git tag NOT exercised (synthetic tree only).
- .timer Description cosmetic change NOT observed to parse (no reload).
- Header/README wording and drift record NOT asserted by the pack (a false header claim would not turn it red).
- Live==repo byte-parity NOT verified on host (operator sudo install only).

## Evidence commit
Docs-only commit of .agents/tester/RESULTS/2026-12-26-install-snapshot-scope-step1.md and the new PACKS.md row, pushed to origin/latest. See commit sha below.

## Worktree close receipt
Worktree /home/nea/ensemble-src-wt-sonic-snap removed after report; git worktree prune run. Scratch dirs under /tmp/scratchpad cleaned.


---

# RE-VERIFY (FIX ROUND 1) — sonic tester, fresh instance

Verdict: **TEST: PASS** — the fix round did not break the green, and the ONE
added-code artifact (the F6 RETAIN guard) is load-bearing and correctly placed.

Commission: `install-snapshot-scope-step1`, FIX ROUND 1. Re-verified on the NEW tip.
- tip under test: `c522879feb9d7cf65ee030cec6f892ebbdeaa1de` (= `origin/latest`)
- fix-round base: `b7f40f6cac24f68c31e481fd5f05fd8d3830e550`
- pre-commission base: `f9552a29c5d8300e8818a69663c2f7e68883867b`
- fix-round commit under test: `eaf084823` (the nine review findings) + `c522879fe` (HANDOFF v2)
- surface: detached worktree `/home/nea/ensemble-src-wt-sonic-instscope-reverify` (never the shared checkout `/home/nea/ensemble-src`)
- prior tester: PASS @ `217180e0e` (49 assertions); prior reviewer: NEEDS-REVISION; this is the independent re-verify on the fix-round tip.

Merged diff measured (`git diff --stat f9552a29c..c522879fe`, 8 files):
`.agents/shared/planning/sonic-team/install-snapshot-scope-step1/HANDOFF.md`,
`.agents/tester/PACKS.md`,
`.agents/tester/RESULTS/2026-12-26-install-snapshot-scope-step1.md`,
`scripts/protection/README.md`,
`scripts/protection/ensemble-install-snapshot.sh`,
`scripts/protection/ensemble-install-snapshot.timer`,
`test/packs/install_snapshot_scope_test.sh`,
`tests/test_install_snapshot_scope.sh`.
**Zero `agents/` and zero `frontend/` paths** — the commission touches no daemon file and no agent-prompt file.

## Packs run (blast-radius scoped)

| Leg | Pack / surface | Result | Exit |
|---|---|---|---|
| L1 | `install_snapshot_scope` (positive control, unmutated) | **PASS — 54 assertions** | 0 |
| L2 | `install_snapshot_scope` (mutant: `--exclude` line removed) | **FAIL as expected — 15 FAILs** | 1 |
| L2 | `install_snapshot_scope` (restored, re-prove green) | **PASS — 54 assertions** | 0 |
| L3 | guard value-domain (scratch harness, guard extracted from the SHIPPED script) | **PASS — rejected 5/5, accepted 4/4** | — |
| L3 | `install_snapshot_scope` (mutant: guard code lines stripped) | **FAIL as expected — 5 FAILs** | 1 |
| L4 | live-tree measurement (rsync `-n --stats` ×2 + `find` ×2) | **PASS — 202,264 / 13,570** | 0 |
| L6 | nearest-neighbour sweep (`tests/unit/test_frontend_lane_agents_fence.py`, `tests/test_prompt_artifact_baseline.py`, `tests/test_prompt_artifact_baseline_stage.sh`) | 1 PRE-EXISTING red (proven), net-new reds **0** | — |

Command form (dual-layer `timeout` 5-min convention, never a bare unbounded run):
`cd $WT && timeout 600 bash test/packs/install_snapshot_scope_test.sh`

## L1 — POSITIVE CONTROL on the new tip (unmutated)

Command: `cd /home/nea/ensemble-src-wt-sonic-instscope-reverify && timeout 600 bash test/packs/install_snapshot_scope_test.sh`

Decisive output:
```
RED-EVIDENCE: FAIL: MUTATED-snap-1: releases/current DANGLING (target payload absent)
RED-EVIDENCE: FAIL: MUTATED-snap-1: payload dir releases/v0.32.100 ABSENT
RED-EVIDENCE: FAIL: MUTATED-snap-1: payload dir releases/v0.32.147 ABSENT
RED-EVIDENCE: FAIL: MUTATED-snap-1: NO releases/v0.32.* payload in snapshot
install-snapshot scope: PASS (54 assertions)
RESULT: PASS
```
Exit 0, stderr empty. **54 assertions confirmed** (was 49 at `217180e0e`; the +5 are the
F6 guard pins in §1b). NOT vacuous: the pack's own §7 mutation leg emitted 4 RED-EVIDENCE
lines on the unmutated run — the green is earned against a live mutant, not a no-op.
Counted by hand from the shipped body: §1 ×7 + §1b ×5 + §3 ×1 + §4 ×11 + §5 ×11 + §5b ×2 +
§6 ×11 + §7 ×6 = **54**.

## L2 — MUTATION SENSITIVITY (must go RED)

Scratch-safe (the shipped script was NEVER mutated): the script + wrapper + body were
copied to `/tmp/isnap-mut-reverify/`, the `--exclude '/releases/v0.32.*/'` line was
removed from the COPY, and the pack was run from the copy's tree.

Diff of the mutant vs the shipped script: `129d128 <   --exclude '/releases/v0.32.*/'`

Decisive output (mutant):
```
install-snapshot scope: FAIL — 15 failed, 39 passed
RESULT: FAIL
```
Exit 1, **15 FAILs** — identical to the prior tester's measurement and to the
developer's claim: 3 in §1 (array shape) + 4 each in §4 (snap-1) / §5 (snap-2) /
§6 (restore-copy). The failing nodes were:
`EXCLUDES is the flag+pattern pair` (expected 2, actual 0), `EXCLUDES[0] is the --exclude flag`,
`EXCLUDES[1] is the commissioned release-payload glob`, and per-scope
`releases/current DANGLING`, `payload dir releases/v0.32.100 ABSENT`,
`payload dir releases/v0.32.147 ABSENT`, `NO releases/v0.32.* payload in snapshot`
(for snap-1, snap-2, restore-copy — 12 nodes).

Restored: the shipped script in the tree was never touched (`git status --short` empty,
`git diff --stat` empty), and the re-run is green again — `PASS (54 assertions)`, exit 0.

## L3 — NEW GUARD (F6): value-domain proof

The guard sits in the shipped script at lines 91–92, BEFORE the flock (line 101) and
BEFORE the retention prune (line 141) — the pack's own comment-filtered pins confirm
guard(91,92) < lock(101) < prune(141).

The real script cannot be executed (it needs root and the live `SNAP_ROOT`), so the guard
block AND the prune block were extracted **verbatim from the SHIPPED script** by
line-anchored sed into a scratch harness (`/tmp/guard_harness.sh`, /tmp only) and exercised
in the shipped order — guard first, prune only if the guard did not exit — against a FAKE
snapshot root holding 3 fake `snap-*` dirs.

Rejected domain (expect non-zero exit AND nothing deleted):
```
RETAIN='0'      rc=1   snaps_before=3 snaps_after=3  msg=… RETAIN must be >= 1 (got 0) — refusing to prune every snapshot
RETAIN='abc'    rc=1   snaps_before=3 snaps_after=3  msg=… RETAIN must be an integer >= 1 (got 'abc')
RETAIN=''       rc=1   snaps_before=3 snaps_after=3  msg=… RETAIN must be an integer >= 1 (got '')
RETAIN='-3'     rc=1   snaps_before=3 snaps_after=3  msg=… RETAIN must be an integer >= 1 (got '-3')
RETAIN='3x'     rc=1   snaps_before=3 snaps_after=3  msg=… RETAIN must be an integer >= 1 (got '3x')
```
Accepted domain:
```
RETAIN='1'      rc=0   snaps_before=3 snaps_after=1
RETAIN='7'      rc=0   snaps_before=3 snaps_after=3
RETAIN='48'     rc=0   snaps_before=3 snaps_after=3
RETAIN='007'    rc=0   snaps_before=3 snaps_after=3
```
**Harness positive control:** `RETAIN=1` with 3 fake snapshots ends at `snaps_after=1`
— 2 deleted. The prune IS live in the harness, so `snaps_after=3` on every rejected row
means the GUARD stopped the destructive step, not that the prune is inert. The
`head -n -N` semantics were probed independently (`3 lines → head -n -0` prints 3,
`-1` prints 2, `-3`/`-7` print 0), so the prune keeps everything when the snapshot count
is ≤ RETAIN — the ONLY catastrophic case is `head -n -0` (prints all), which is exactly
what the new guard refuses.

**Guard-stripped copy ⇒ the pack goes RED.** The two guard CODE lines were removed from a
copy in `/tmp` (the explanatory comments left in place) and the pack was run against it:
```
install-snapshot scope: FAIL — 5 failed, 49 passed
RESULT: FAIL
```
Exit 1, exactly the 5 new §1b pins: `guard present: non-integer RETAIN refusal`,
`guard present: RETAIN<1 refusal names the every-snapshot hazard`,
`guard pattern rejects non-digits (case *[!0-9]* present)`,
`guard runs BEFORE the flock (removal or move-below-lock = RED)`,
`guard runs BEFORE the retention prune (destructive action is guarded)`.

**One honest nuance (NOT a defect, stated for the record):** the shipped script evaluates
`RETAIN="${RETAIN:-7}"` (line 83) BEFORE the guard, and `:-` substitutes on the NULL
value as well as the unset one. So an environment variable `RETAIN=""` becomes `7` and the
guard's `''` branch is unreachable through the environment path — the isolated guard does
refuse `''` (rc=1, measured above), but the script's own expansion maps it to `7` first.
The outcome is SAFE (keep 7), and the `''` branch is defence-in-depth only.

## L4 — MEASUREMENT (unchanged by the fix round — confirmed)

Read-only dry-runs against the live tree; **no RAM-guard kill, no narrowing** — both
whole-tree walks completed.

`rsync -aHAXn --stats /home/nea/agents-ensemble/ <mktemp -d>/`:
```
Number of files: 240,731 (reg: 202,264, dir: 38,463, link: 3, special: 1)
Number of created files: 240,730 (reg: 202,264, dir: 38,462, link: 3, special: 1)
Number of deleted files: 0
Number of regular files transferred: 202,264
Total file size: 6,298,396,924 bytes
Total transferred file size: 6,298,396,855 bytes
Literal data: 0 bytes
Matched data: 0 bytes
File list size: 196,582
File list generation time: 0.002 seconds
File list transfer time: 0.000 seconds
Total bytes sent: 7,870,841
Total bytes received: 762,511

sent 7,870,841 bytes  received 762,511 bytes  367,376.68 bytes/sec
total size is 6,298,396,924  speedup is 729.54 (DRY RUN)
```
`rsync -aHAXn --stats --exclude '/releases/v0.32.*/' /home/nea/agents-ensemble/ <mktemp -d>/`:
```
Number of files: 15,023 (reg: 13,570, dir: 1,449, link: 3, special: 1)
Number of created files: 15,022 (reg: 13,570, dir: 1,448, link: 3, special: 1)
Number of deleted files: 0
Number of regular files transferred: 13,570
Total file size: 332,723,313 bytes
Total transferred file size: 332,723,244 bytes
Literal data: 0 bytes
Matched data: 0 bytes
File list size: 196,579
File list generation time: 0.001 seconds
File list transfer time: 0.000 seconds
Total bytes sent: 585,464
Total bytes received: 46,625

sent 585,464 bytes  received 46,625 bytes  1,264,178.00 bytes/sec
total size is 332,723,313  speedup is 526.39 (DRY RUN)
```
`find /home/nea/agents-ensemble -type f | wc -l` → **202264**
`find /home/nea/agents-ensemble -path '*/releases/v0.32.*' -prune -o -type f -print | wc -l` → **13570**

ENTRY COUNTS match the developer's and the prior tester's figures exactly
(240,731 / 202,264 / 38,463 / 3 / 1 and 15,023 / 13,570 / 1,449 / 3 / 1; find 202,264 and 13,570).
The two TOTAL-SIZE figures drift from the handoff's dated 2026-12-25 numbers
(6,295,358,270 B / 329,681,453 B) because the live tree has grown since — the README labels
its table "measured 2026-12-25", so the byte totals are a dated measurement, not a stale claim.

## L5 — SYNTAX + DRIFT + NO RELEASE

- `bash -n scripts/protection/ensemble-install-snapshot.sh` → OK (exit 0);
  `bash -n tests/test_install_snapshot_scope.sh` → OK; `bash -n test/packs/install_snapshot_scope_test.sh` → OK.
- `sha256sum scripts/protection/ensemble-install-snapshot.sh` →
  `6bcf75a59b8ed057392b48098c64eca0b8516c15f5475c489d2d61c865b1245c`
  — **EXACT match** with the developer/README claim and with `scripts/protection/README.md:165`
  ("repo `scripts/protection/ensemble-install-snapshot.sh` at this commit").
  The README's DEPLOYED row (`f309acb7f57781dd99776f20edf07883aff86c52db54a4fdda075a0b1e3a934f`)
  also matches the deployed file byte-for-byte — the F1 dated drift record is TRUE today.
- Deployed-vs-repo drift (read-only `diff`, no writes, no systemctl):
  - `/usr/local/sbin/ensemble-install-snapshot.sh` — **the deployed copy is PRE-Step-1**
    (`RETAIN="${RETAIN:-96}"`, NO `EXCLUDES`, no `--exclude`); the diff (87 lines) is the
    WHOLE Step-1 change: the banner, the SCOPE/retention header rewrite, `RETAIN 96→7`,
    the `EXCLUDES` array and both rsync branches, the F5 header, the F6 guard. This is the
    **documented pre-deploy state — a host that NOTHING deploys to — not a defect.**
  - `/etc/systemd/system/ensemble-install-snapshot.service` vs repo → banner-only (6 lines).
  - `/etc/systemd/system/ensemble-install-snapshot.timer` vs repo → banner + the
    `Description` line ("retention = RETAIN snapshots, held by the script").
- No release: `git tag --points-at c522879fe` → **0**; `git ls-remote --tags origin | grep c522879fe` → **0**.
- Live release state unchanged: `releases/current` → `v0.32.147`;
  top-level `/home/nea/agents-ensemble/current` → `releases/v0.32.147`;
  35 `releases/v0.32.*` dirs, version-sorted newest = `v0.32.147` — **no new release dir**.
  Both symlink targets match the F5 header text EXACTLY.

## L6 — NET-NEW REDS 0 + RESIDUE

- The pack left ZERO scratch residue inside the tree: `git status --short` empty after every
  run (including after the L2/L3 mutant runs), no `instsnap-scope.*` / `.incoming-*` left in
  the tree, and no `/tmp/instsnap-scope.*` left behind.
- **Adjacent shipped tests that touch `scripts/protection/` — stated explicitly:**
  `test/packs/ba_agent_unit_test.sh`, `test/packs/sonic_agent_defs_checks.py`,
  `tests/test_prompt_artifact_baseline.py`, `tests/test_prompt_artifact_baseline_stage.sh`,
  `tests/unit/test_frontend_lane_agents_fence.py` — and every one of them references
  `scripts/protection/generate_prompt_artifact_baseline.py`, a DIFFERENT script. **No shipped
  test other than the new pack exercises `ensemble-install-snapshot.sh`, `.timer` or `.service`**,
  and none reads `scripts/protection/README.md` (the only match is a benchmark fixture text capture).
- Nearest-neighbour sweep results:
  - `tests/test_prompt_artifact_baseline_stage.sh` → **20 passed, 0 failed** (rc 0).
  - `tests/test_prompt_artifact_baseline.py` + `tests/unit/test_frontend_lane_agents_fence.py`
    → **30 passed, 1 failed**. The single failure is
    `TestLeg2LanePinNoAgentsPath::test_lane_diff_touches_no_agents_path`
    ("LANE FENCE BREACH — the lane diff 4bf02c12..HEAD touches agents/…").
  - **Attribution — PROVEN PRE-EXISTING, NOT a net-new red:** the same node fails IDENTICALLY
    at the pre-commission base `f9552a29c`, at the fix-round base `b7f40f6ca` AND at the tip
    `c522879fe` (1 failed at each). It is a LANE-scoped fence that diffs a FIXED
    `LANE_BASE..HEAD` over the whole accumulated trunk, so it is red whenever HEAD is evaluated
    outside its own frontend lane's worktree. The commission touches **zero** `agents/` and
    **zero** `frontend/` paths, so it cannot have caused it. **NET-NEW REDS = 0.**

## L7 — RUNBOOK (copy-paste runnable in FORM — nothing executed)

`scripts/protection/README.md` operator runbook, checked in FORM only (no sudo, no systemctl,
no live-path command was executed):
- **F2 — the restore re-stage path.** README:239
  `cd /home/nea/ensemble-src && scripts/upgrade/stage.sh live --version <v>` with the positional
  `live` FIRST, and README:243–251 names the failure mode (with NO positional env,
  `resolve_env` resolves the target to **demo** → `INSTALL_DIR=agents-ensemble-demo`, PORT 7979,
  `POSTGRES_DB=ensemble_demo`; the bare `--version <v>` form staged into DEMO and then
  `systemctl start ensemble-main` booted the live unit against a MISSING payload).
  FORM VERIFIED against the real script: `scripts/upgrade/stage.sh:191`
  `resolve_env "${TARGET_ARG:-${TARGET:-demo}}"` — the demo default is REAL, and
  `:143`/`:160` accept `demo|live|sandbox` as the FIRST positional. The README also states
  stage.sh's own preconditions (exact-tag HEAD else exit **78**, 12 GiB disk headroom,
  freshness guard with the argv-only `--allow-stale-stage`).
- **F3 — the effect verification.** README:204–207 count files in the NEWEST snapshot dir:
  `NEWEST="$(sudo ls -1d /home/nea/.install-snapshots/snap-* | sort | tail -1)"` then
  `sudo find "$NEWEST" -type f | wc -l` → expect ~13,570 — with the `sort | tail -1`-not-`ls -1t`
  rationale (snapshot mtimes are rsync-preserved). The live-tree count is explicitly RELABELLED:
  README:215–219 "`find /home/nea/agents-ensemble -type f | wc -l` = **202,264** — that is the
  PRE-DEPLOY BASELINE … this commission does not change the live tree … Do not verify against it;
  verify against the SNAPSHOT count (~13,570)." The alternative dry-run form
  `rsync -aHAXn --stats --exclude '/releases/v0.32.*/' …` → ~13,570 is present (README:222).
- **F5 — the operative `current` symlink.** README:265–269 and the "Consequences" section
  README:378–397 name the TOP-LEVEL `/home/nea/agents-ensemble/current` as the **OPERATIVE**
  symlink (the launcher resolves the binary from `$INSTALL_DIR/current/ensemble-prod`), with
  `releases/current` as the second one, plus the EXHAUSTIVE KEPT set (config.yaml + `.bak-*`,
  launcher.sh + `.bak`, held.txt, .launcher-state, .env + `.env.bak-*`/`.env.pre-*`, archives/,
  data/, docs/, scripts/, .agents/, releases/state.json, releases/current, RULING-3 residuals).
  Live values confirmed to match the text exactly.
- **F7 — the irreversible-prune warning.** Stated TWICE — at the deploy block
  (README:184–190: "That deletion is IRREVERSIBLE — rolling back the code does NOT restore the
  ~89 deleted snapshots. DECIDE UP FRONT, before running this deploy") and at rollback
  (README:280–292), each time with the `Environment=RETAIN=48` knob offered as the alternative
  to the deep prune.

## NOT-VERIFIABLES (volunteered)

- The REAL restore against the live tree was NOT run (fence). The pack proves the SCOPE of a
  produced snapshot and of a restore COPY only.
- The live systemd deploy was NOT done: no sudo, no unit written, no daemon-reload, no timer
  restart, no systemctl call of any kind. The host still runs the PRE-Step-1 script
  (RETAIN=96, whole-tree traversal) — the 35.9%-of-a-core cost is UNCHANGED on the host.
- The live prune 96→7 (≈18 GB) was NOT executed; `/home/nea/.install-snapshots` was never touched.
- The F6 guard was NOT run as root against live paths — its value domain was proven in a
  scratch harness over the VERBATIM guard+prune blocks extracted from the shipped script, and
  its placement relative to the real lock/prune is asserted structurally by the pack.
  The `RETAIN=""` nuance above (the `:-` expansion maps it to 7 before the guard) is a
  consequence of that substitution, not of the guard.
- Host CPU accounting and the real snapshot disk size were NOT measured (the rsync dry-run is
  a proxy). The real evidence is `journalctl -u ensemble-install-snapshot.service … | grep -i consumed`
  and `du -sh /home/nea/.install-snapshots` — both post-deploy only.
- The release payload was NOT re-staged from a real git tag; the exact-tag precondition
  (exit 78), the 12 GiB headroom gate and the freshness guard were never exercised.
- The `.timer` Description change is cosmetic; no unit was reloaded, so no unit was observed
  to parse it.
- The pack does NOT assert the script HEADER text, the README wording, the drift record, the
  SHA record, or the RETAIN GUARD'S BEHAVIOUR — it asserts the guard's PRESENCE and its
  ORDERING structurally (grep/line-number pins). The guard's VALUE DOMAIN is proven here in a
  scratch harness, but NO shipped pack asserts it: a guard that kept its text and its position
  while ceasing to REFUSE would stay green in the shipped suite. Stated as a coverage gap, not
  a defect.
- Live==repo byte-parity is by construction only (the operator's `sudo install`); it was never
  verified on the host.
- The `head -n -N` prune semantics were probed in isolation; the real prune was never executed.

## Evidence commit

Docs-only: this appended re-verify record plus the refreshed PACKS.md row for
`install_snapshot_scope`. See the sha reported with the gate result.

## Worktree close receipt

Detached worktree `/home/nea/ensemble-src-wt-sonic-instscope-reverify` removed after the
report and `git worktree prune` run. Scratch dirs under `/tmp` (`/tmp/isnap-mut-reverify`,
`/tmp/guardcase.*`, `/tmp/guard_harness.sh`, `/tmp/l4a.*`, `/tmp/l4b.*`) removed. The shared
checkout `/home/nea/ensemble-src` was never written to (it stays on
`maint/reattach-20261222T064816Z` at `bd0f0b158`).
