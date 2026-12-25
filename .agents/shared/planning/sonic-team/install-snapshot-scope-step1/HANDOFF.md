# HANDOFF — install-snapshot-scope-step1

Commission: install-snapshot-scope-step1 (agents-ensemble 83da04de). Step 1 of
the snapshot replacement — script scope change, NO daemon work. HANDOFF §7 of
/home/nea/snapshot-replacement-handoff-20261225/HANDOFF.md implemented EXACTLY.
Option (B) (daemon-side schedule, §5) was NOT started — it is Step 2, out of scope.

- Branch: feature/install-snapshot-scope-step1
- Base: f9552a29c5d8300e8818a69663c2f7e68883867b (= origin/latest, tag v0.32.147)
- Commits: A fc3753306 (docs only) · B 5c9d154fd (the change) · C 59e1e3cb3 (docs truth fix)
- Merged + pushed to origin/latest; NO release cut, NO tag, NO stage, NO promote (forbidden by the commission).

## Files touched across modules

Single module (install-snapshot-step1) — one coder, one branch, three commits in order.

- scripts/protection/README.md — module M-A (commit A: deployed-copy/drift record + operator runbook skeleton), M-B (commit B: step-1 numbers, RULING 2/3 statements), M-C (commit C: stale deployed-retention bullet corrected)
- scripts/protection/ensemble-install-snapshot.sh — module M-B (commit B)
- scripts/protection/ensemble-install-snapshot.timer — module M-B (commit B: Description fix)
- tests/test_install_snapshot_scope.sh — module M-B (commit B, NEW — the hermetic test)
- test/packs/install_snapshot_scope_test.sh — module M-B (commit B, NEW — the thin wrapper pack)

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
   - Header TRUTH fixed: the false "NOTHING is excluded: .env (secrets), releases/state.json, data/ — a restore reconstructs the full tree" claim and the stale "96 x 30 min = 48 h" retention paragraph are replaced by an accurate SCOPE note (kept set, excluded set, re-stage-from-tag restore, dangling releases/current) and a retention paragraph carrying the 3.5 h consequence + the Environment=RETAIN=48 knob.
2. scripts/protection/ensemble-install-snapshot.timer — Description no longer claims "48h retention held by the script"; it now reads "retention = RETAIN snapshots, held by the script".
3. tests/test_install_snapshot_scope.sh + test/packs/install_snapshot_scope_test.sh — NEW hermetic house pack. It reads the SHIPPED script by line-anchored sed (the EXCLUDES array, the RETAIN default, and the if/fi rsync block), re-runs the EXTRACTED rsync contract against a synthetic install tree in a mktemp dir, and asserts an EMPTY extraction fails loudly. Covers both branches (first-snapshot and --link-dest, the latter proven to hardlink), a restore copy, and an in-pack mutation leg.
4. scripts/protection/README.md — the operator runbook (deploy / verify live==repo / verify the effect / restore re-test / real restore path / rollback), the measured before/after numbers, the deployed-vs-repo drift record with both sha256 values, and the RULING 1/2/3 statements.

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

## What is UNTESTED

- The REAL restore against the live tree — never run (fence). The pack proves the SCOPE of a produced snapshot and of a restore COPY; it does not restore into /home/nea/agents-ensemble and never will from this lane.
- The live systemd deploy — no sudo, no unit written, no daemon-reload, no timer restart, no systemctl call of any kind. The deployed copies still carry the PRE-Step-1 script (RETAIN=96, whole-tree traversal), so the 35.9%-of-a-core cost is UNCHANGED on the host until the operator runs the runbook.
- The live prune dropping 96 -> 7 (≈18 GB freed) — inferred from RETAIN semantics, never executed; /home/nea/.install-snapshots was never touched.
- The host CPU accounting and the real snapshot disk size — the rsync dry-run numbers are a PROXY, not the unit's own accounting. The real evidence is `journalctl -u ensemble-install-snapshot.service -n 20 --no-pager | grep -i consumed` (expect single-digit seconds, not 10min) and `du -sh /home/nea/.install-snapshots`, both post-deploy only.
- The release payload re-staged from a real git tag (scripts/upgrade/stage.sh --version <v>) as part of a restore — the pack exercises the DANGLING-SYMLINK consequence against a synthetic tree only.
- The .timer Description change is cosmetic; no unit was reloaded, so no unit was observed to parse it.
- The pack asserts the EXCLUDES array SHAPE and the scope outcomes. It does NOT assert the script HEADER text, the README wording, or the drift record — a false header claim would not turn the pack red.
- The live==repo byte-parity claim is by construction only (the operator's `sudo install`); it was never verified on the host.

## Known risks

- RULING 2 (implemented exactly as commissioned, consequence stated): RETAIN=7 at the UNCHANGED 30-min cadence is 3.5 h of history, NOT 7 days, and BREAKS the plan floor of 24 h (= 48 snapshots) named in the script's own header. Knob for the operator: `Environment=RETAIN=48` in the .service (the script already reads RETAIN from the env). This change does NOT add the line — it documents the knob.
- RULING 3 (scope deliberately NOT broadened): two releases/ subtrees still fall outside the glove and stay in every snapshot — releases/.staging.v0.32.53.2708416 (5,527 files, leftover staging payload) and releases/journal-history (4,720 files, the upgrade journal's rotated history, the SAME class as releases/state.json that §10 forbids dropping). Excluding journal-history needs the same decision as excluding state.json; both are the operator's call, not taken here.
- Dangling releases/current: the snapshot keeps the SYMLINK but not the payload it points at, so after a restore the link dangles until the payload is re-staged from its git tag.
- The exclude pattern is VERSION-PINNED to /releases/v0.32.*/. A future release series (e.g. v0.33.*) would NOT be excluded and would silently re-inflate the traversal — the sharpest residual risk of the change, and it is invisible until the next release lands.
- The deploy reality: editing this repo changes NOTHING on the host. The installed script + units are a hand-placed snowflake deployed by NOTHING; repo -> host is one-way via the operator's `sudo install`. Until that runs, the old behaviour is what executes.
- The disk saving is GRADUAL, not immediate: the newest snapshot is payload-free, but the older kept snapshots still carry payloads until they age out of the 7-snapshot window.
- Pre-existing and unchanged: the disk-floor guard (MIN_FREE_MB=5120) SKIPS the snapshot when free space < 5 GB — the backstop stays blind exactly when the disk is full.
- The pack pins the EXCLUDES array as a flag+glob PAIR (two elements). A future refactor to a single joined element would break that shape assertion — loudly, which is the intended failure mode, but it is a coupling between the script and its test.
- Merge/integration: single module, zero conflicts, no re-basing. origin/latest was re-fetched at push time and had NOT moved from f9552a29c, so the push was a clean fast-forward with no merge commit and no gate re-run required.

## How to verify

    # 1. the shipped scope pack (hermetic; exits 0 on PASS, prints RESULT: PASS)
    cd <worktree> && timeout 600 bash test/packs/install_snapshot_scope_test.sh
    # expect: install-snapshot scope: PASS (49 assertions) / RESULT: PASS

    # 2. mutation sensitivity (the pack MUST go RED without the exclude)
    cd <worktree> && cp scripts/protection/ensemble-install-snapshot.sh /tmp/s.bak \
      && grep -vF -- "--exclude '/releases/v0.32.*/'" scripts/protection/ensemble-install-snapshot.sh > /tmp/s.mut \
      && cp /tmp/s.mut scripts/protection/ensemble-install-snapshot.sh \
      && timeout 600 bash test/packs/install_snapshot_scope_test.sh; echo "expect NON-zero" \
      && cp /tmp/s.bak scripts/protection/ensemble-install-snapshot.sh   # restore
    # measured: exit 1, 14 FAILs across both branches + the restore copy

    # 3. the change itself (read-only, no deploy)
    grep -n "EXCLUDES\|--exclude" scripts/protection/ensemble-install-snapshot.sh
    grep -n "^RETAIN=" scripts/protection/ensemble-install-snapshot.sh        # expect RETAIN="${RETAIN:-7}"
    diff /etc/systemd/system/ensemble-install-snapshot.timer scripts/protection/ensemble-install-snapshot.timer

    # 4. the effect, AFTER the operator deploys (runbook in scripts/protection/README.md)
    journalctl -u ensemble-install-snapshot.service -n 20 --no-pager | grep -i consumed
    find /home/nea/agents-ensemble -type f | wc -l      # ~13,570 after the prune
    du -sh /home/nea/.install-snapshots                # hundreds of MB, not 20 GB
    diff /usr/local/sbin/ensemble-install-snapshot.sh scripts/protection/ensemble-install-snapshot.sh   # EMPTY after deploy

## Bash-raises used

none. Every command ran inside the frozen default (<=600 s per command). The two
whole-tree rsync dry-runs (202,264-file traversals) were run as BACKGROUND processes
with their own 900 s auto-kill timeout rather than as blocking calls; neither was
killed and neither was narrowed per top-level dir.

## Complexity self-assessment

MEDIUM — the band assessed BEFORE dispatch, per the commission's own depth. The
script edit is small but the whole commission carries a mutation-sensitive hermetic
pack (a new test surface that must read the shipped artifact by line-anchored sed),
an operator runbook with a live-deploy contract, and two ruled retention/scope
caveats that must be stated plainly rather than implemented away. No architectural
risk and no daemon surface, hence not HIGH. No handover was raised, so no override
applies; the single module reported its own slice as "low", which the integration
view does not adopt — the MEDIUM band above stands as the commission's verdict.
