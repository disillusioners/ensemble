# HANDOFF — install-snapshot-scope-step1

Commission: install-snapshot-scope-step1 (agents-ensemble 83da04de). Step 1 of
the snapshot replacement — script scope change, NO daemon work. HANDOFF §7 of
/home/nea/snapshot-replacement-handoff-20261225/HANDOFF.md implemented EXACTLY.
Option (B) (daemon-side schedule, §5) was NOT started — it is Step 2, out of scope.

- Branch: feature/install-snapshot-scope-step1
- Base: f9552a29c (origin/latest at commission open) → fix round on b7f40f6ca
- Commits: A fc3753306 (docs only) · B 5c9d154fd (the change) · C 59e1e3cb3 (docs truth fix)
           · 217180e0e (HANDOFF v1) · eaf084823 (fix round 1 — the nine review findings)
           · <this commit> (HANDOFF v2, fix round)
- Merged + pushed to origin/latest; NO release cut, NO tag, NO stage, NO promote (forbidden by the commission).

## Files touched across modules

Single module (install-snapshot-step1) — one coder, one branch, in order.

- scripts/protection/README.md — M-A (commit A: deployed-copy/drift record + operator runbook skeleton), M-B (commit B: step-1 numbers, RULING 2/3), M-C (commit C: stale deployed-retention bullet), M-FIX (commit eaf084823: F1 dated drift record + current sha, F2 live-env restore path, F3 snapshot-scope verification, F4 §7.5 reconciliation, F5 operative symlink + full KEPT set, F7 irreversible-prune rollback)
- scripts/protection/ensemble-install-snapshot.sh — M-B (commit B), M-FIX (F5 header: both `current` symlinks + exhaustive KEPT set; F6 RETAIN>=1 guard)
- scripts/protection/ensemble-install-snapshot.timer — M-B (commit B: Description fix)
- tests/test_install_snapshot_scope.sh — M-B (NEW), M-FIX (F6: 5 new structural pins for the guard)
- test/packs/install_snapshot_scope_test.sh — M-B (NEW thin wrapper)
- .agents/shared/planning/sonic-team/install-snapshot-scope-step1/HANDOFF.md — developer (v1 + this v2)

Not touched: scripts/protection/ensemble-install-snapshot.service (its Description names no retention), every daemon file, every host systemd unit, every live install path.

## What changed

The install-snapshot root unit stat-ed the WHOLE live install tree every 30 min to
record ~10 MB of change — 35.9% of a core, 24/7 — because 188,694 of its 202,264
traversed files are release payloads (35 dirs releases/v0.32.*) that retention cannot
prune. Step 1 excludes them and shrinks retention; the repo is source of truth, the
host is a mirror that NOTHING deploys.

1. scripts/protection/ensemble-install-snapshot.sh
   - New EXCLUDES array (--exclude '/releases/v0.32.*/') referenced as "${EXCLUDES[@]}" in BOTH rsync call sites — the --link-dest branch AND the first-snapshot branch. Patching only one is the classic bug; both are covered.
   - RETAIN default 96 -> 7.
   - **RETAIN guard (fix round, F6):** `case "$RETAIN" in (*[!0-9]*|') ... exit 1` then `[ "$RETAIN" -ge 1 ] || ... exit 1`, placed BEFORE the root check, the lock, the rsync and the prune. RETAIN=0 previously deleted EVERY snapshot (`head -n -0` prints all lines => rm -rf of every snap-*); the guard is load-bearing now that `Environment=RETAIN=` is a documented knob.
   - Header TRUTH fixed: the false "NOTHING is excluded: .env (secrets), releases/state.json, data/ — a restore reconstructs the full tree" claim and the stale "96 x 30 min = 48 h" retention paragraph are replaced by an accurate SCOPE note and a retention paragraph carrying the 3.5 h consequence + the Environment=RETAIN=48 knob.
   - **F5 header fix:** the exclude is the ONLY exclusion — everything else is KEPT (config.yaml, launcher.sh, held.txt, .launcher-state, .env + .env.bak-*, archives/, data/, docs/, scripts/, .agents/, releases/state.json). BOTH `current` symlinks are kept and BOTH dangle after a restore; the TOP-LEVEL /home/nea/agents-ensemble/current is the OPERATIVE one (launcher.sh resolve_binary expects $INSTALL_DIR/current/ensemble-prod).
2. scripts/protection/ensemble-install-snapshot.timer — Description no longer claims "48h retention held by the script".
3. tests/test_install_snapshot_scope.sh + test/packs/install_snapshot_scope_test.sh — NEW hermetic house pack. Reads the SHIPPED script by line-anchored sed (EXCLUDES array, RETAIN default, the if/fi rsync block, and — fix round — the RETAIN guard and its ordering before the lock/prune), re-runs the EXTRACTED rsync contract against a synthetic tree in a mktemp dir, and asserts an EMPTY extraction fails loudly. Covers both branches (first-snapshot and --link-dest, the latter proven to hardlink), a restore copy, and an in-pack mutation leg.
4. scripts/protection/README.md — the operator runbook (deploy / verify live==repo / verify the effect / restore re-test / real restore path / rollback), the measured before/after numbers, the drift record, and the RULING 1/2/3 statements. Fix round: F1 dated pre-Step-1 drift record + current sha; F2 `stage.sh live --version <v>`; F3 snapshot-scope verification; F4 §7.5 reconciliation; F5 operative symlink + exhaustive KEPT set; F7 irreversible-prune rollback + up-front RETAIN=48 choice.

Measured effect (read-only dry-runs on the live tree, 2026-12-25):

| | BEFORE | AFTER |
|---|---|---|
| rsync -aHAXn --stats regular files transferred | 202,264 | 13,570 |
| Total file size | 6,295,358,270 B | 329,681,453 B |
| wall clock | 9.98 s | 0.67 s |
| max RSS | 21,096 KB | 8,112 KB |

find cross-check (exact match): find . -type f | wc -l = 202,264 before;
find . -path "./releases/v0.32.*" -prune -o -type f -print | wc -l = 13,570 after.
188,694 files excluded (35 dirs releases/v0.32.*) = 93.3% cut, ~15x faster traversal.

**§7.5 target reconciliation (fix round, F4).** HANDOFF §7.5 targets "~3,300 files
traversed per run"; the delivered figure is 13,570 — a 4.1x gap that is NOT a
miss. It is exactly the RULING-3 residual this change deliberately keeps:
4,720 (releases/journal-history) + 5,527 (releases/.staging.v0.32.53.2708416) =
10,247, and 13,570 - 10,247 = 3,323 ~= the ~3,300 target. All four counts
verified on the live tree. So the delivered scope meets §7.5 the moment the
operator decides the residual; presenting 13,570 as "AFTER" without this
arithmetic would overstate the cost and understate the achievement.

## What is UNTESTED

- The REAL restore against the live tree — never run (fence). The pack proves the SCOPE of a produced snapshot and of a restore COPY; it does not restore into /home/nea/agents-ensemble and never will from this lane.
- The live systemd deploy — no sudo, no unit written, no daemon-reload, no timer restart, no systemctl call of any kind. The deployed copies still carry the PRE-Step-1 script (RETAIN=96, whole-tree traversal), so the 35.9%-of-a-core cost is UNCHANGED on the host until the operator runs the runbook.
- The live prune dropping 96 -> 7 (≈18 GB freed) — inferred from RETAIN semantics, never executed; /home/nea/.install-snapshots was never touched.
- The host CPU accounting and the real snapshot disk size — the rsync dry-run numbers are a PROXY, not the unit's own accounting. The real evidence is `journalctl -u ensemble-install-snapshot.service -n 20 --no-pager | grep -i consumed` and `du -sh /home/nea/.install-snapshots`, both post-deploy only.
- The release payload re-staged from a real git tag (`scripts/upgrade/stage.sh live --version <v>`) as part of a restore — the pack exercises the DANGLING-SYMLINK consequence against a synthetic tree only; the real stage/build lane (exact-tag precondition, 12 GiB headroom, freshness guard) was never run.
- The RETAIN guard (fix round) was SANDBOX-TESTED over the value domain (0 / abc / "" / -3 / 3x -> rc=1; 1 / 7 / 48 / 007 -> pass) but the script was never executed as root against live paths, so the guard's placement relative to the real lock/prune is asserted structurally by the pack, not by a live run.
- The .timer Description change is cosmetic; no unit was reloaded, so no unit was observed to parse it.
- The pack asserts the EXCLUDES array SHAPE, the guard, its ordering, and the scope outcomes. It does NOT assert the script HEADER text, the README wording, or the drift record — a false header claim would not turn the pack red.
- The live==repo byte-parity claim is by construction only (the operator's `sudo install`); it was never verified on the host.

## Known risks

- RULING 2 (implemented exactly as commissioned, consequence stated): RETAIN=7 at the UNCHANGED 30-min cadence is 3.5 h of history, NOT 7 days, and BREAKS the plan floor of 24 h (= 48 snapshots) named in the script's own header. Knob for the operator: `Environment=RETAIN=48` in the .service (the script already reads RETAIN from the env). This change does NOT add the line — it documents the knob.
- RULING 3 (scope deliberately NOT broadened): releases/.staging.v0.32.53.2708416 (5,527 files) and releases/journal-history (4,720 files, the SAME class as releases/state.json that §10 forbids dropping) stay in every snapshot. Excluding journal-history needs the same decision as excluding state.json.
- **The prune is IRREVERSIBLE (fix round, F7).** A code rollback restores the script and the timer but NOT the ~89 snapshots the 96->7 prune deleted (≈18 GB). The operator must decide UP FRONT: deploy with `Environment=RETAIN=48` to keep the 24 h floor and avoid the deep prune, or accept the prune.
- **The restore path targets the wrong env if the positional env is omitted (fix round, F2).** `scripts/upgrade/stage.sh` takes demo|live|sandbox as a POSITIONAL arg and DEFAULTS TO DEMO when absent (INSTALL_DIR=/home/nea/agents-ensemble-demo, PORT 7979). The bare `stage.sh --version <v>` form staged a live restore's payload into demo, then `systemctl start ensemble-main` booted against a missing payload. The runbook now mandates `stage.sh live --version <v>` and names the failure mode.
- **The live-tree file count is NOT a post-deploy success signal (fix round, F3).** `find /home/nea/agents-ensemble -type f | wc -l` = 202,264 and is UNCHANGED by this commission. 13,570 is the SNAPSHOT-scope figure. Verify against the newest snap-* dir (needs sudo — root:root 0700), never against the live tree.
- **Dangling `current` symlinks (fix round, F5):** the snapshot keeps BOTH `current` symlinks but not the payload they point at. The TOP-LEVEL /home/nea/agents-ensemble/current is the OPERATIVE one — the launcher resolves the running binary from $INSTALL_DIR/current/ensemble-prod, so a restored tree will NOT START until the payload is re-staged. Naming only releases/current understates the breakage.
- The exclude pattern is VERSION-PINNED to /releases/v0.32.*/. A future release series (e.g. v0.33.*) would NOT be excluded and would silently re-inflate the traversal — the sharpest residual risk of the change, invisible until the next release lands.
- The deploy reality: editing this repo changes NOTHING on the host. The installed script + units are a hand-placed snowflake deployed by NOTHING; repo -> host is one-way via the operator's `sudo install`. Until that runs, the old behaviour is what executes.
- **The README-recorded repo sha256 is COMMIT-RELATIVE (fix round, F1).** It names the script blob at the fix commit; any further edit to the script must recompute it or the drift record goes stale by exactly the defect class it was written to remove.
- The disk saving is GRADUAL, not immediate: the newest snapshot is payload-free, but the older kept snapshots still carry payloads until they age out of the 7-snapshot window.
- Pre-existing and unchanged: the disk-floor guard (MIN_FREE_MB=5120) SKIPS the snapshot when free space < 5 GB — the backstop stays blind exactly when the disk is full.
- The pack pins the EXCLUDES array as a flag+glob PAIR and the guard by its message strings + ordering. A future refactor to a single joined element, or a reworded prune line, would break those pins — loudly, which is the intended failure mode, but it is a coupling between the script and its test.
- Merge/integration: single module, zero conflicts, no re-basing. origin/latest was re-fetched at each push and had not moved from the lane base, so both pushes were clean fast-forwards with no merge commit and no gate re-run required.

## How to verify

    # 1. the shipped scope pack (hermetic; exits 0 on PASS, prints RESULT: PASS)
    cd <worktree> && timeout 600 bash test/packs/install_snapshot_scope_test.sh
    # expect: install-snapshot scope: PASS (54 assertions) / RESULT: PASS

    # 2. mutation sensitivity — SCRATCH-SAFE (mutates a COPY, never the shipped script)
    #    The pack's own §7 leg already does this in mktemp; this reproduces it by hand.
    rm -rf /tmp/isnap-mut && mkdir -p /tmp/isnap-mut/scripts/protection /tmp/isnap-mut/test/packs /tmp/isnap-mut/tests
    cp scripts/protection/ensemble-install-snapshot.sh /tmp/isnap-mut/scripts/protection/
    cp test/packs/install_snapshot_scope_test.sh    /tmp/isnap-mut/test/packs/
    cp tests/test_install_snapshot_scope.sh         /tmp/isnap-mut/tests/
    grep -vF -- "--exclude '/releases/v0.32.*/'" /tmp/isnap-mut/scripts/protection/ensemble-install-snapshot.sh > /tmp/isnap-s.mut
    cp /tmp/isnap-s.mut /tmp/isnap-mut/scripts/protection/ensemble-install-snapshot.sh   # the COPY is mutated
    ( cd /tmp/isnap-mut && timeout 600 bash test/packs/install_snapshot_scope_test.sh ); rc=$?
    if [ "$rc" -ne 0 ]; then echo "EXPECTED RED (rc=$rc)"; else echo "!!! PACK STAYED GREEN — mutation NOT detected"; fi
    rm -rf /tmp/isnap-mut /tmp/isnap-s.mut
    # measured: rc=1, 15 FAILs (3 §1 array-shape + 4 each in §4/§5/§6); the shipped script is untouched
    # NOTE: never mutate scripts/protection/ensemble-install-snapshot.sh in the tree under test —
    #       the old recipe used `;` and left the SHIPPED script mutated on a timeout/Ctrl-C.

    # 3. the change itself (read-only, no deploy)
    grep -n "EXCLUDES\|--exclude" scripts/protection/ensemble-install-snapshot.sh
    grep -n "^RETAIN=" scripts/protection/ensemble-install-snapshot.sh        # expect RETAIN="${RETAIN:-7}"
    grep -n "refusing to prune every snapshot" scripts/protection/ensemble-install-snapshot.sh   # the F6 guard
    sha256sum scripts/protection/ensemble-install-snapshot.sh                 # must match the README-recorded value
    diff /etc/systemd/system/ensemble-install-snapshot.timer scripts/protection/ensemble-install-snapshot.timer

    # 4. the effect, AFTER the operator deploys (runbook in scripts/protection/README.md)
    #    Verify against the SNAPSHOT, never against the live tree.
    NEWEST="$(sudo ls -1d /home/nea/.install-snapshots/snap-* | sort | tail -1)"   # sort, NOT ls -t (mtimes are rsync-preserved)
    sudo find "$NEWEST" -type f | wc -l                 # expect ~13,570 (Step-1 snapshot scope)
    du -sh /home/nea/.install-snapshots                 # hundreds of MB, not 20 GB
    journalctl -u ensemble-install-snapshot.service -n 20 --no-pager | grep -i consumed   # single-digit seconds, not 10min
    diff /usr/local/sbin/ensemble-install-snapshot.sh scripts/protection/ensemble-install-snapshot.sh   # EMPTY after deploy
    # PRE-DEPLOY BASELINE, not a post-deploy expectation:
    find /home/nea/agents-ensemble -type f | wc -l      # 202,264 — UNCHANGED by this commission; do not "verify" against it

## Bash-raises used

none. Every command ran inside the frozen default (<=600 s per command). The two
whole-tree rsync dry-runs (202,264-file traversals) were run as BACKGROUND processes
with their own 900 s auto-kill timeout rather than as blocking calls; neither was
killed and neither was narrowed per top-level dir. Two TOOL-FENCE refusals occurred in
the fix round (an add+commit pairing refusal and a name-based unresolved-unit refusal on
a compound guard test) — both were restructured and retried; neither was a time raise.

## Complexity self-assessment

MEDIUM — the band assessed BEFORE dispatch, per the commission's own depth. The
script edit is small but the whole commission carries a mutation-sensitive hermetic
pack (a new test surface that must read the shipped artifact by line-anchored sed),
an operator runbook with a live-deploy contract, and two ruled retention/scope
caveats that must be stated plainly rather than implemented away. No architectural
risk and no daemon surface, hence not HIGH. The fix round did NOT raise the band: it
added one bounded guard and documentation truth, no new surface. No handover was
raised, so no override applies; the single module reported its own slice as
"medium", which matches this band.
