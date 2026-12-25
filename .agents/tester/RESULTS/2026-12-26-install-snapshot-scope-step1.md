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
