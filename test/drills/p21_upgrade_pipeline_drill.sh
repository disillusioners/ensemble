#!/bin/bash
# ============================================================================
# test/drills/p21_upgrade_pipeline_drill.sh — P2.1 sandbox acceptance drills
# ============================================================================
# End-to-end acceptance drills for scripts/upgrade/ (phase1-plan T1-T8
# acceptance rows), entirely inside throwaway sandbox install dirs with stub
# "ensemble-prod" test doubles (test/drills/p21_stub_daemon.py) — NO real
# PyInstaller build, NO DB, NO live contact (drill ports 184xx; the live
# port is never a literal in scripts/upgrade/ and sandboxes refuse it).
#
# Phases:
#   0  guards: TARGET=live w/o guard → 78; sandbox no-PORT → 78; status OK
#   A  clean promote ×2 (T4): commit, previous updated, version verify, lock
#      free; T9 make-vs-direct byte identity
#   B  unsafe-previous halt (T5): rollback_safe=false PREVIOUS → halt, NO
#      repoint (the manifest gate checks the journal's previous, not current)
#   C  auto-rollback (T5): wrongver stub → rollback + quarantine + cooldown
#      + count; quarantined re-promote refused
#   D  cap 12/24h (T5): a pre-seeded count=11 + one manual rollback → 12th
#      arms halt → promotes 78; D2 forward flip via the vehicle → promote
#      row, count unchanged
#   E  quarantine --force (T6): refused without --force; warned + re-gate
#      verdict with it
#   F  retention (T8, sandbox 2): stage 5 + promote through → exactly 3
#   G  mid-flip SIGKILL (T4, sandbox 3): journal in_flight + flipped:true
#   H  cross-writer sweep (T7 × review i2, sandbox 4): SIGKILL a REAL
#      promote after flipped:true (journal 100% lib.sh-written), age the
#      txn past the 600s sweep gate, then start the REAL launcher.sh
#      against the sandbox → its sweep rollbacks the REAL orphan:
#      repoint + sweep_rollback + counter + cooldown + quarantine, and
#      boots the rolled-back release
#
# Drill knobs (sandbox-only conveniences; production defaults unchanged):
#   ENSEMBLE_PROMOTE_SOAK_S=60  LIVEZ_BUDGET_S=6  READYZ_BUDGET_S=6
# Cooldown timing is unit-proven (release_journal pack); phases clear the
# stamp to sequence drills without 10-min waits (each clearing is logged).
#
# THE SOAK KNOB — why 60 and not 4 (2026-12-26, promote-rollback-accounting):
#   The adaptive soak (lib.sh gate_soak) is: FLOOR ADAPTIVE_SOAK_FLOOR_S=60,
#   CAP ADAPTIVE_SOAK_CAP_S=120, CONSECUTIVE ADAPTIVE_SOAK_CONSECUTIVE=3,
#   CADENCE ADAPTIVE_SOAK_CADENCE_S=15. ENSEMBLE_PROMOTE_SOAK_S is a hard
#   CEILING on the effective cap (W2), and the floor is CLAMPED DOWN to the
#   effective cap ("floor 60s > effective cap 4s — clamping floor to the
#   cap"). With the old knob 4 the whole soak window was 4s: the probe
#   ticks at 0/15/30 never fit inside it, so the gate reached the cap with
#   consecutive_green < 3 and returned rc 1 -> the auto-rollback route
#   ("soak FAILURE: cap-reach at 15s with consecutive_green=2 < 3") — every
#   drill promote FAILED at the soak gate and the drill measured the gate
#   instead of its subject. ARITHMETIC with the knob at 60: effective cap =
#   min(120, ceremony cap (900-deadline minus 60 tail ≈ 770), 60) = 60; the
#   floor stays 60 (the REAL approved floor — it is a constant, not
#   env-tunable, and a soak shorter than it is not a soak production can
#   ever run); the probe ticks at 0/15/30/45/60 give 5 consecutive greens,
#   and the early exit fires at elapsed=60s >= floor 60s with
#   consecutive_green=5 >= 3 -> SUCCESS. (A knob BELOW 60 would clamp the
#   floor below the approved 60s and buy a shorter drill at the price of
#   measuring a gate that cannot occur in production.)
#
# STAGE-PATH FIXES (2026-12-26) — all three are NO-OPS in the integration
# tree (where the real tag / the real tip identity / the real build are
# present); they exist so the drill can measure its subject from a LANE
# worktree (a lane branch is by definition neither at the tip nor a
# release-tagged commit):
#   1. the drill's stage token is AN ANNOTATED tag (`git tag -a`) — a
#      lightweight token loses `git describe --tags --exact-match HEAD` to
#      the RELEASE tag that sits on the same commit (the tie is broken by
#      NAME: "v0.32.147" sorts before "v9.9.1") → every stage refused with
#      exit 78. In the integration tree the same annotated token still wins
#      (its tagger date is newer) — the fix is a no-op there.
#   2. `--allow-stale-stage` on the stage call — the stage FRESHNESS guard
#      refuses a tree that is not at the integration tip (HEAD != the tip
#      ref). In the integration tree HEAD == the tip → the guard passes on
#      its own and the flag is a no-op (it is journaled on the install dir:
#      here a THROWAWAY sandbox install dir, never a real rung).
#   3. the BE/FE build-provenance receipts are written by the PRODUCTION
#      writer (`_provenance_write` in scripts/upgrade/lib.sh) for the
#      drill's stub binary and for the FE entry point. In the integration
#      tree the real build already carries its own sidecars → the drill's
#      stamp is a no-op there (it re-stamps the same artifact with the
#      production writer).
#   4. the drill's version tokens are VERSION-SHAPED (v9.9.1 … v9.9.16).
#      The captured_previous stamp gate (lib.sh
#      journal_mark_captured_previous) accepts only `v<digits>(.<digits>)+`
#      — the old drill tokens ("vA1", "vD2", …) were REFUSED ("captured_
#      previous value is NOT version-shaped … refusing to stamp (journal
#      untouched)"), so the promote halted BEFORE the stop/flip and LEFT
#      THE TXN OPEN → every later promote was then refused "pipeline-busy
#      (in_flight promote txn … is FRESH)". The new tokens are a drill-only
#      range (9.9.x — it cannot collide with a release tag: the repo's
#      releases are 0.x) and they stay MONOTONE across the phases, so the
#      "target NEWER than the current" comparison (Phase D2's forward flip)
#      is unambiguous under ANY version comparator. In the integration tree
#      this is a no-op as well (the token shape was all the gate read).
#
# PREREQUISITE — the FRONTEND BUILD must exist in the tree the drill runs
# from: stage.sh refuses without frontend/dist/frontend/browser (+ the
# qa-app bundle: qa-app/index.html, entry.js, entry.css). The integration
# tree carries the real build; a LANE worktree usually does NOT (the
# frontend dist is a gitignored build artifact) — build it
# (`bash scripts/upgrade/_build_frontend.sh`) or seed a stub before running
# the drill there.
#
# Usage:  bash test/drills/p21_upgrade_pipeline_drill.sh [run-dir]
# Output: transcript + per-phase PASS/FAIL; exit 0 iff all phases pass.
# ============================================================================

set -u
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
UP="$REPO_ROOT/scripts/upgrade"
STUB_TPL="$REPO_ROOT/test/drills/p21_stub_daemon.py"

RUN_DIR="${1:-/tmp/p21-drills/$(date -u +%Y%m%dT%H%M%S)}"
mkdir -p "$RUN_DIR"
TRANS="$RUN_DIR/transcript.txt"

PASS=0; FAIL=0; FAILED=""
ok()   { PASS=$((PASS+1)); printf 'PASS: %s\n' "$1"; }
bad()  { FAIL=$((FAIL+1)); FAILED="$FAILED\n  ✗ $1"; printf 'FAIL: %s\n' "$1"; }
chk()  { if [ "$2" = "$3" ]; then ok "$1"; else bad "$1 (want=$2 got=$3)"; fi }
chk_contains() { # <name> <needle> <file> — FIXED-STRING match (needles are literals)
    if grep -qF "$2" "$3" 2>/dev/null; then ok "$1"; else bad "$1 (missing '$2' in $3)"; fi
}

# Drill knobs + env sanitation (shed the host's ambient daemon env — the
# live install's PORT/POSTGRES_DB must never leak into a sandbox).
dk() { # dk [env-prefixes...] -- <cmd...>
    env -u PORT -u POSTGRES_DB -u INSTALL_DIR \
        ENSEMBLE_PROMOTE_SOAK_S=60 LIVEZ_BUDGET_S=6 READYZ_BUDGET_S=6 "$@"
}

tag_with() { # <tag> — tag HEAD for the stage guard (retry on index.lock
# races with the parallel coder on this branch; deleted right after use)
    # ANNOTATED tag (-a), NOT a lightweight one: the stage guard runs
    # `git describe --tags --exact-match HEAD` (stage.sh:205, ADR-009 D3)
    # and the drill's HEAD ALSO carries the RELEASE tag of the tree it
    # runs on (e.g. v0.32.147). `git describe` breaks a tie between two
    # tags on the SAME commit by the tagger date - and a LIGHTWEIGHT tag
    # carries the COMMIT's date, so the drill token ties with the release
    # tag and the tie is broken by NAME: "v0.32.147" sorts before "v9.9.1",
    # so the release tag won and EVERY stage in the drill refused with
    # "VERSION 'v9.9.1' does not match the exact tag at HEAD (git describe:
    # 'v0.32.147')" - the whole drill measured the stage guard instead of
    # its own subject. An ANNOTATED tag carries its own tagger date (now)
    # and therefore wins the describe.
    local t="$1" n=0
    git -C "$REPO_ROOT" tag -d "$t" > /dev/null 2>&1
    while [ $n -lt 5 ]; do
        if git -C "$REPO_ROOT" tag -a "$t" -m "p21 drill token $t" > /dev/null 2>&1; then return 0; fi
        sleep 5; n=$((n+1))
    done
    printf 'DRILL: cannot tag %s (lock contention)\n' "$t"; return 1
}
untag() { git -C "$REPO_ROOT" tag -d "$1" > /dev/null 2>&1 || true; }

make_stub() { # <out> <version> <mode>
    sed -e "s/0\.0\.0-stub/$2/" -e "s/STUB_MODE = \"serve\"/STUB_MODE = \"$3\"/" \
        "$STUB_TPL" > "$1"
    chmod +x "$1"
    stamp_stub_provenance "$1"
}

# stamp_stub_provenance <artifact> — the BE build-provenance sidecar the
# stage gate DEMANDS (stage.sh:1240, "missing build-provenance sidecar for
# BE"): stage.sh verifies the receipt of the binary it stages, and the
# drill's stub binary (a python test double) carries no sidecar — so every
# stage in the drill refused with exit 78 and the drill measured the
# receipt gate instead of its own subject. The sidecar is written by the
# PRODUCTION writer (`_provenance_write` in scripts/upgrade/lib.sh — the
# same call the release lane's build wrapper makes), never hand-rolled
# JSON. The receipt gate has NO override flag; this is the sanctioned
# way to satisfy it for a fixture artifact.
stamp_stub_provenance() { # <artifact>
    local head dirty
    head="$(git -C "$REPO_ROOT" rev-parse HEAD 2>/dev/null)" || return 0
    dirty="$(REPO_ROOT="$REPO_ROOT" bash -c '
        . "'"$REPO_ROOT"'/scripts/upgrade/lib.sh"
        _git_dirty_porcelain
    ' 2>/dev/null)"
    [ -n "$dirty" ] || dirty=false
    REPO_ROOT="$REPO_ROOT" bash -c '
        . "'"$REPO_ROOT"'/scripts/upgrade/lib.sh"
        _provenance_write "$1" "$2" "$3" "stub:test/drills/p21_upgrade_pipeline_drill.sh"
    ' _stamp "$1" "$head" "$dirty" >/dev/null 2>&1
}

stage_version() { # <sbx> <port> <ver> <mode> <rollback_safe 0|1>
    local sbx="$1" port="$2" ver="$3" mode="$4" rbs="$5"
    local stub="$RUN_DIR/stub-$ver"
    make_stub "$stub" "$ver" "$mode"
    # the stage guard requires tag == VERSION exactly (ADR-009 D3), so the
    # drill tags HEAD with the version token itself (deleted right after;
    # drill-only tokens vXx never collide with real release tags)
    tag_with "$ver" || return 1
    # The FE receipt gate (stage.sh:1230) demands the FE ENTRY POINT's
    # build-provenance sidecar next to it — same shape as the BE receipt
    # (both are hard gates with NO override flag). The FE build is a
    # gitignored artifact of the tree (the integration tree carries the
    # real build), so the drill stamps the sidecar for whatever FE entry
    # point is present, with the PRODUCTION writer.
    stamp_stub_provenance "$REPO_ROOT/frontend/dist/frontend/browser/index.html"
    # --allow-stale-stage: the stage FRESHNESS guard (stage.sh:101,
    # lib.sh:_verify_tip_identity) refuses a tree that is NOT at the
    # integration tip (HEAD != refs/remotes/origin/latest) — the v0.16.13
    # payload trap. A LANE worktree is by definition not at the tip, so
    # every stage in the drill refused and the whole drill measured the
    # freshness gate instead of its own subject. The override is the
    # documented operator remedy #2 (argv-only, JOURNALED on the install
    # dir — here: a THROWAWAY sandbox install dir, never a real rung) and
    # it is a no-op in the integration tree, where HEAD == the tip.
    dk ENSEMBLE_ROLLBACK_SAFE="$rbs" ENSEMBLE_BINARY_VERSION="$ver" \
       ENSEMBLE_STAGE_MIN_AVAIL_BYTES=1 \
       VERSION="$ver" TARGET=sandbox INSTALL_DIR="$sbx" PORT="$port" \
       bash "$UP/stage.sh" sandbox --skip-build "$stub" --allow-stale-stage > "$RUN_DIR/stage-$ver.log" 2>&1
    local rc=$?
    untag "$ver"
    return $rc
}

promote() { # <sbx> <port> <ver> <logfile>
    dk VERSION="$3" TARGET=sandbox INSTALL_DIR="$1" PORT="$2" \
       bash "$UP/promote.sh" sandbox > "$4" 2>&1
}
rollback_run() { # <sbx> <port> <logfile> [extra-args...]
    local sbx="$1" port="$2" log="$3"; shift 3
    dk TARGET=sandbox INSTALL_DIR="$sbx" PORT="$port" \
       bash "$UP/rollback.sh" sandbox "$@" > "$log" 2>&1
}
jsnap() { # jsnap <sbx> <name> — dump journal to a file
    ( export INSTALL_DIR="$1"; . "$UP/lib.sh"; journal_read ) 2>/dev/null > "$RUN_DIR/j-$2.json"
}
jget() { # jget <sbx> <snippet>
    ( export INSTALL_DIR="$1"; . "$UP/lib.sh"; eval "$2" ) 2>/dev/null
}
livez_version() { # <port>
    curl -fsS --max-time 3 "http://localhost:$1/livez" 2>/dev/null \
        | sed 's/.*"version" *: *"\([^"]*\)".*/\1/'
}

# drill_scoped_cleanup — kill ONLY processes whose cmdline references this
# drill namespace (p21-drills/...). Never port-based, never path-ambiguous:
# demo/live install paths cannot match this prefix.
drill_cleanup() {
    local d
    for d in "$RUN_DIR"/sbx1 "$RUN_DIR"/sbx2 "$RUN_DIR"/sbx3 "$RUN_DIR"/sbx4; do
        [ -d "$d" ] && bash "$REPO_ROOT/scripts/stop-ensemble.sh" "$d" > /dev/null 2>&1
    done
    # belt-and-braces: anything still referencing the run dir namespace
    pkill -f "p21-drills/.*/current/ensemble-prod" 2>/dev/null
    pkill -f "p21-drills/.*/launcher.sh" 2>/dev/null
    return 0
}

main() {
trap 'drill_cleanup' EXIT
exec > >(tee "$TRANS") 2>&1
printf 'P2.1 sandbox acceptance drills — %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
printf 'run dir: %s\n' "$RUN_DIR"

# leftovers from earlier drill runs (killed tool timeouts etc.) would hold
# the drill ports and poison every gate — sweep the whole p21-drills
# namespace first (scoped by cmdline path; demo/live can never match)
pkill -f "p21-drills/.*/current/ensemble-prod" 2>/dev/null
pkill -f "p21-drills/.*/launcher.sh" 2>/dev/null
sleep 1

# live-isolation baseline (Batch C: print→assert conversion). Every drill
# phase runs inside throwaway sandboxes; the live install's listener pids
# (resolved from the live .env — never a literal port) must be IDENTICAL at
# the end of the drill run. Empty-vs-empty (no live install staged on this
# host) passes trivially — there is nothing to protect.
live_pids_snapshot() {
    lsof -ti:"$(sed -n 's/^[[:space:]]*PORT=//p' "$HOME/agents-ensemble/.env" 2>/dev/null | head -1)" 2>/dev/null | sort | tr '\n' ' '
}
LIVE_PIDS_BASE="$(live_pids_snapshot)"
printf 'live pid checkpoint (baseline): %s\n' "${LIVE_PIDS_BASE:-<none>}"

# ═══ Phase 0: guards ══════════════════════════════════════════════════════
printf '\n━━━ Phase 0: guards ━━━\n'
dk TARGET=live bash "$UP/status.sh" live > "$RUN_DIR/g-live.log" 2>&1
chk "live without guard exits 78" 78 $?
SBX1="$RUN_DIR/sbx1"; SBX1_PORT=18401; mkdir -p "$SBX1"
dk TARGET=sandbox INSTALL_DIR="$SBX1" bash "$UP/status.sh" > "$RUN_DIR/g-noport.log" 2>&1
chk "sandbox without PORT exits 78" 78 $?
dk TARGET=sandbox INSTALL_DIR="$SBX1" PORT=$SBX1_PORT bash "$UP/status.sh" > "$RUN_DIR/g-ok.log" 2>&1
chk "sandbox status exits 0" 0 $?
chk_contains "sandbox status prints resolved env" "resolved env: target=sandbox" "$RUN_DIR/g-ok.log"

# ═══ Phase A: clean promotes (T4) + T9 byte identity ══════════════════════
printf '\n━━━ Phase A: clean promote ×2 (T4) + T9 ━━━\n'
stage_version "$SBX1" $SBX1_PORT v9.9.1 serve 1 && ok "stage v9.9.1" || bad "stage v9.9.1"
stage_version "$SBX1" $SBX1_PORT v9.9.2 serve 1 && ok "stage v9.9.2" || bad "stage v9.9.2"
promote "$SBX1" $SBX1_PORT v9.9.1 "$RUN_DIR/promote-v9.9.1.log"
chk "promote v9.9.1 exits 0" 0 $?
jsnap "$SBX1" afterA1
chk_contains "journal commit recorded" '"commit"' "$RUN_DIR/j-afterA1.json"
chk "livez version == v9.9.1 manifest binary_version" "v9.9.1" "$(livez_version $SBX1_PORT)"
promote "$SBX1" $SBX1_PORT v9.9.2 "$RUN_DIR/promote-v9.9.2.log"
chk "promote v9.9.2 exits 0" 0 $?
jsnap "$SBX1" afterA2
chk_contains "current is v9.9.2" '"current":"v9.9.2"' "$RUN_DIR/j-afterA2.json"
chk_contains "previous updated to v9.9.1" '"previous":"v9.9.1"' "$RUN_DIR/j-afterA2.json"
chk "livez version == v9.9.2 manifest" "v9.9.2" "$(livez_version $SBX1_PORT)"
if [ -d "$SBX1/releases/rollback.lock.d" ]; then bad "lock released after commit"; else ok "lock released after commit"; fi
# T9: make wrapper output byte-identical to direct invocation
dk TARGET=sandbox INSTALL_DIR="$SBX1" PORT=$SBX1_PORT bash "$UP/status.sh" sandbox > "$RUN_DIR/t9-direct.txt" 2>&1
dk TARGET=sandbox INSTALL_DIR="$SBX1" PORT=$SBX1_PORT make --no-print-directory -C "$REPO_ROOT" upgrade-status TARGET=sandbox INSTALL_DIR="$SBX1" PORT=$SBX1_PORT > "$RUN_DIR/t9-make.txt" 2>&1
if cmp -s "$RUN_DIR/t9-direct.txt" "$RUN_DIR/t9-make.txt"; then ok "T9: make upgrade-status byte-identical"; else bad "T9 byte identity (see t9-direct/t9-make)"; fi

# ═══ Phase B: unsafe-PREVIOUS halt (T5) ═══════════════════════════════════
printf '\n━━━ Phase B: rollback_safe=false PREVIOUS → halt-for-human, NO repoint (T5) ━━━\n'
# make the JOURNAL PREVIOUS (v9.9.1) unsafe by re-staging it rollback_safe=0
stage_version "$SBX1" $SBX1_PORT v9.9.1 serve 0 && ok "re-stage v9.9.1 as rollback_safe=false (previous)" || bad "re-stage v9.9.1 unsafe"
stage_version "$SBX1" $SBX1_PORT v9.9.3 exit78 1 && ok "stage v9.9.3 (exit78 stub)" || bad "stage v9.9.3"
promote "$SBX1" $SBX1_PORT v9.9.3 "$RUN_DIR/promote-v9.9.3.log"
chk "promote v9.9.3 halts with 78" 78 $?
chk_contains "halt: previous not rollback_safe" "NOT rollback_safe" "$RUN_DIR/promote-v9.9.3.log"
chk "NO repoint — current still flipped to v9.9.3" "releases/v9.9.3" "$(readlink "$SBX1/current")"
jsnap "$SBX1" afterB1
chk_contains "journal halt event" '"halt"' "$RUN_DIR/j-afterB1.json"
# recovery: v9.9.1 re-staged SAFE; manual rollback to v9.9.1; then re-promote v9.9.2
# to re-establish a good (current,previous) pairing
stage_version "$SBX1" $SBX1_PORT v9.9.1 serve 1 && ok "re-stage v9.9.1 safe (recovery)" || bad "re-stage v9.9.1 safe"
rollback_run "$SBX1" $SBX1_PORT "$RUN_DIR/rollback-rec1.log"
chk "manual recovery rollback to v9.9.1 exits 0" 0 $?
chk "recovered livez serves v9.9.1" "v9.9.1" "$(livez_version $SBX1_PORT)"
promote "$SBX1" $SBX1_PORT v9.9.2 "$RUN_DIR/promote-v9.9.2b.log"
chk "re-promote v9.9.2 exits 0" 0 $?

# ═══ Phase C: auto-rollback on version-verify failure (T5) ════════════════
printf '\n━━━ Phase C: gate failure → auto-rollback + quarantine + cooldown (T5) ━━━\n'
stage_version "$SBX1" $SBX1_PORT v9.9.4 wrongver 1 && ok "stage v9.9.4 (wrongver stub)" || bad "stage v9.9.4"
promote "$SBX1" $SBX1_PORT v9.9.4 "$RUN_DIR/promote-v9.9.4.log"
chk "promote v9.9.4 exits 1 (rolled back)" 1 $?
chk_contains "version verify mismatch logged" "version verify MISMATCH" "$RUN_DIR/promote-v9.9.4.log"
chk_contains "rollback complete" "ROLLBACK COMPLETE" "$RUN_DIR/promote-v9.9.4.log"
jsnap "$SBX1" afterC1
chk_contains "journal rollback event" '"event":"rollback"' "$RUN_DIR/j-afterC1.json"
chk_contains "journal quarantine array holds v9.9.4" '"quarantined":["v9.9.4"' "$RUN_DIR/j-afterC1.json"
chk_contains "cooldown armed" '"cooldown_until":"2' "$RUN_DIR/j-afterC1.json"
chk "rollback restored v9.9.1 serving" "v9.9.1" "$(livez_version $SBX1_PORT)"
# clear the cooldown stamp so the re-promote refusal we observe is the
# QUARANTINE one (entry checks would otherwise refuse on cooldown first)
jget "$SBX1" 'journal_update cooldown_until "null"' > /dev/null
printf 'DRILL: cleared cooldown stamp (fixture manipulation — isolating the quarantine refusal)\n'
promote "$SBX1" $SBX1_PORT v9.9.4 "$RUN_DIR/promote-v9.9.4-retry.log"
chk "re-promote of quarantined v9.9.4 refused (78)" 78 $?
chk_contains "quarantine refusal message" "QUARANTINED" "$RUN_DIR/promote-v9.9.4-retry.log"

# ═══ Phase D: cap 12/24h (T5) ═════════════════════════════════════════════
printf '\n━━━ Phase D: cap 12/24h → halt-for-human (T5) ━━━\n'
# Phase C armed cooldown + count=1. Cooldown timing is unit-proven; clear
# the stamp to sequence drills (logged fixture manipulation).
jget "$SBX1" 'journal_update cooldown_until "null"' > /dev/null
printf 'DRILL: cleared cooldown stamp (fixture manipulation for sequencing)\n'
# The cap is 12 per 24h window (ADR-005 D2, retuned 2026-12-25). The drill
# does NOT roll back twelve times: it PRE-SEEDS the window count to 11 with
# a FRESH window_start (the same logged fixture-manipulation class as the
# cooldown clearings above) and lets ONE manual rollback take it to 12.
D_NOW="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
D_SEED="journal_update rollback_window_count '{\"24h\":11,\"window_start\":\"$D_NOW\"}'"
jget "$SBX1" "$D_SEED" > /dev/null
printf 'DRILL: pre-seeded the rollback window count to 11 with a fresh window_start (fixture manipulation — the next rollback is the 12th and arms the halt)\n'
chk "count after the pre-seed = 11 (one below the cap)" 11 "$(jget "$SBX1" journal_rollback_count_24h)"
stage_version "$SBX1" $SBX1_PORT v9.9.5 serve 1 && ok "stage v9.9.5" || bad "stage v9.9.5"
promote "$SBX1" $SBX1_PORT v9.9.5 "$RUN_DIR/promote-v9.9.5.log"
chk "promote v9.9.5 exits 0" 0 $?
# the version this promote DISPLACED (the journal's previous) — the Phase D
# rollback target is that OLDER version (a TRUE rollback, counted).
D_DISPLACED="$(jget "$SBX1" '_json_field "$(journal_read)" previous')"
printf 'DRILL: the promote displaced %s (the Phase D rollback target — an OLDER version)\n' "$D_DISPLACED"
rollback_run "$SBX1" $SBX1_PORT "$RUN_DIR/rollback-d1.log" --to "$D_DISPLACED"
chk "manual rollback to the displaced (older) version exits 0 (arms halt)" 0 $?
jsnap "$SBX1" after-cap
chk_contains "journal rollback event (a true rollback is counted)" '"event":"rollback"' "$RUN_DIR/j-after-cap.json"
chk_contains "journal halt at cap" '"halt"' "$RUN_DIR/j-after-cap.json"
chk "count = 12 (halt armed)" 12 "$(jget "$SBX1" journal_rollback_count_24h)"
promote "$SBX1" $SBX1_PORT v9.9.5 "$RUN_DIR/promote-capped.log"
chk "promote under cap-halt refused (78)" 78 $?
chk_contains "halt message" "HALT-FOR-HUMAN" "$RUN_DIR/promote-capped.log"

# ═══ Phase D2: the rollback VEHICLE's forward flip (cap 12 accounting) ════
# The vehicle (rollback.sh --to <ver>) classifies the DIRECTION of the flip
# against the ON-DISK current. A FORWARD flip (a target NEWER than what is
# serving) is a PROMOTE, not a rollback: it journals the `promote` history
# row (with the provenance detail) and does NOT consume the 24h rollback
# budget. A true rollback keeps the `rollback` row and IS counted.
printf '\n━━━ Phase D2: forward flip via the rollback vehicle → promote row, count unchanged ━━━\n'
# clear the halt the Phase D rollback armed: re-seed the window count with a
# FRESH window_start (logged fixture manipulation, same class as above).
D2_NOW="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
D2_SEED="journal_update rollback_window_count '{\"24h\":2,\"window_start\":\"$D2_NOW\"}'"
jget "$SBX1" "$D2_SEED" > /dev/null
printf 'DRILL: re-seeded the rollback window count to 2 with a fresh window_start (fixture manipulation — clearing the Phase D halt)\n'
chk "count after the re-seed = 2" 2 "$(jget "$SBX1" journal_rollback_count_24h)"
# the version the vehicle is about to displace (the on-disk current)
D2_DISPLACED="$(jget "$SBX1" '_json_field "$(journal_read)" current')"
printf 'DRILL: the vehicle will flip forward from %s to v9.9.6\n' "$D2_DISPLACED"
stage_version "$SBX1" $SBX1_PORT v9.9.6 serve 1 && ok "stage v9.9.6" || bad "stage v9.9.6"
# the journal rows BEFORE the flip (the discriminating controls)
D2_ROLLBACK_ROWS_BEFORE="$(grep -o '"event":"rollback"' "$SBX1/releases/state.json" 2>/dev/null | wc -l | tr -d ' ')"
D2_HALT_ROWS_BEFORE="$(grep -o '"event":"halt"' "$SBX1/releases/state.json" 2>/dev/null | wc -l | tr -d ' ')"
rollback_run "$SBX1" $SBX1_PORT "$RUN_DIR/rollback-d2.log" --to v9.9.6
chk "forward flip via the vehicle exits 0" 0 $?
jsnap "$SBX1" after-forward
chk_contains "the forward flip journals a promote row" '"event":"promote"' "$RUN_DIR/j-after-forward.json"
chk_contains "the promote row carries the forward-flip provenance detail" "forward flip via rollback vehicle → v9.9.6" "$RUN_DIR/j-after-forward.json"
D2_ROLLBACK_ROWS_AFTER="$(grep -o '"event":"rollback"' "$RUN_DIR/j-after-forward.json" 2>/dev/null | wc -l | tr -d ' ')"
chk "the forward flip added NO rollback row" "$D2_ROLLBACK_ROWS_BEFORE" "$D2_ROLLBACK_ROWS_AFTER"
chk "the forward flip did NOT consume the rollback budget (count still 2)" 2 "$(jget "$SBX1" journal_rollback_count_24h)"
D2_HALT_ROWS_AFTER="$(grep -o '"event":"halt"' "$RUN_DIR/j-after-forward.json" 2>/dev/null | wc -l | tr -d ' ')"
chk "the forward flip armed no new halt" "$D2_HALT_ROWS_BEFORE" "$D2_HALT_ROWS_AFTER"
chk "current is v9.9.6 after the forward flip" "v9.9.6" "$(jget "$SBX1" '_json_field "$(journal_read)" current')"
chk "previous is the displaced version after the forward flip" "$D2_DISPLACED" "$(jget "$SBX1" '_json_field "$(journal_read)" previous')"
chk "the on-disk pointer moved to v9.9.6" "releases/v9.9.6" "$(readlink "$SBX1/current")"
# the cap is NOT armed any more (count 2 < 12): the next promote is not
# refused on cap. Its outcome (staged? quarantined? cooldown?) is reported.
promote "$SBX1" $SBX1_PORT v9.9.5 "$RUN_DIR/promote-after-forward.log"
D2_PROMOTE_RC=$?
printf 'DRILL: promote v9.9.5 after the forward flip exited %s (NOT refused on cap — the count stayed 2)\n' "$D2_PROMOTE_RC"
printf 'DRILL: the promote-after-forward log tail: %s\n' "$(tail -3 "$RUN_DIR/promote-after-forward.log" 2>/dev/null | tr '\n' ' | ')"
# the cap refusal is DENIED-INDEPENDENT of the denominator (the text is
# "rollback cap N/24h reached" — the N is 3 at the base, 12 after the
# sibling modules land), so the pin greps the FAMILY, not one spelling.
if grep -q "rollback cap" "$RUN_DIR/promote-after-forward.log" 2>/dev/null; then
    bad "promote after the forward flip is NOT refused on cap"
else
    ok "promote after the forward flip is NOT refused on cap"
fi

# ═══ Phase E: quarantined rollback needs --force (T6) ═════════════════════
printf '\n━━━ Phase E: quarantined target requires --force (T6) ━━━\n'
rollback_run "$SBX1" $SBX1_PORT "$RUN_DIR/rollback-v9.9.4-noforce.log" --to v9.9.4
chk "rollback onto quarantined refused (78)" 78 $?
chk_contains "quarantine warning without --force" "QUARANTINED" "$RUN_DIR/rollback-v9.9.4-noforce.log"
rollback_run "$SBX1" $SBX1_PORT "$RUN_DIR/rollback-v9.9.4-force.log" --to v9.9.4 --force
chk "rollback --force reaches re-gate (halt 78 on wrongver stub)" 78 $?
chk_contains "--force warning printed" "FORCING rollback onto QUARANTINED" "$RUN_DIR/rollback-v9.9.4-force.log"

# ═══ Phase F: retention (T8) — fresh sandbox ══════════════════════════════
printf '\n━━━ Phase F: retention — 5 versions → exactly 3 (T8) ━━━\n'
SBX2="$RUN_DIR/sbx2"; SBX2_PORT=18402; mkdir -p "$SBX2"
# interleaved stage→promote (real upgrade cadence): staging all five UP
# FRONT would let retention evict the not-yet-promoted oldest right after
# the first commit — correct behavior, wrong drill shape
for v in v9.9.7 v9.9.8 v9.9.9 v9.9.10 v9.9.11; do
    stage_version "$SBX2" $SBX2_PORT "$v" serve 1 && ok "stage $v" || bad "stage $v"
    promote "$SBX2" $SBX2_PORT "$v" "$RUN_DIR/promote-$v.log"
    chk "promote $v exits 0" 0 $?
done
N_RELS="$(find "$SBX2/releases" -maxdepth 1 -type d -not -name releases -not -name '.*' | wc -l | tr -d ' ')"
chk "exactly 3 releases remain" 3 "$N_RELS"
chk "current v9.9.11 survives" "yes" "$([ -d "$SBX2/releases/v9.9.11" ] && echo yes || echo no)"
chk "previous v9.9.10 survives (pinned)" "yes" "$([ -d "$SBX2/releases/v9.9.10" ] && echo yes || echo no)"
chk "oldest v9.9.7 evicted" "yes" "$([ ! -d "$SBX2/releases/v9.9.7" ] && echo yes || echo no)"
chk "v9.9.8 evicted" "yes" "$([ ! -d "$SBX2/releases/v9.9.8" ] && echo yes || echo no)"
chk "livez serves v9.9.11" "v9.9.11" "$(livez_version $SBX2_PORT)"
printf 'retention survivors: %s\n' "$(ls "$SBX2/releases" | tr '\n' ' ')"

# ═══ Phase G: mid-flip SIGKILL (T4) — fresh sandbox ═══════════════════════
printf '\n━━━ Phase G: SIGKILL promote mid-flip → in_flight + flipped:true (T4) ━━━\n'
SBX3="$RUN_DIR/sbx3"; SBX3_PORT=18403; mkdir -p "$SBX3"
stage_version "$SBX3" $SBX3_PORT v9.9.12 serve 1 && ok "stage v9.9.12" || bad "stage v9.9.12"
stage_version "$SBX3" $SBX3_PORT v9.9.13 serve 1 && ok "stage v9.9.13" || bad "stage v9.9.13"
promote "$SBX3" $SBX3_PORT v9.9.12 "$RUN_DIR/promote-v9.9.12.log"
chk "promote v9.9.12 exits 0" 0 $?
# launch via DIRECT env (env execs bash: $! IS the promote pid — the dk()
# wrapper runs in a subshell and kill -9 would only kill the wrapper,
# letting the promote survive and race the drill)
env -u PORT -u POSTGRES_DB -u INSTALL_DIR \
    ENSEMBLE_PROMOTE_SOAK_S=60 LIVEZ_BUDGET_S=6 READYZ_BUDGET_S=6 \
    VERSION=v9.9.13 TARGET=sandbox INSTALL_DIR="$SBX3" PORT=$SBX3_PORT \
    bash "$UP/promote.sh" sandbox > "$RUN_DIR/promote-v9.9.13-killed.log" 2>&1 &
PRO_PID=$!
KILLED=0
i=0
while [ $i -lt 150 ]; do
    FLIP="$(jget "$SBX3" '_json_field "$(_json_sub "$(journal_read)" in_flight)" flipped')"
    if [ "$FLIP" = "true" ]; then
        kill -9 $PRO_PID 2>/dev/null
        KILLED=1
        break
    fi
    sleep 0.2
    i=$((i+1))
done
if [ "$KILLED" = "1" ]; then ok "promote SIGKILLed right after flipped:true"; else bad "never observed flipped:true"; fi
wait $PRO_PID 2>/dev/null
jsnap "$SBX3" after-kill
chk_contains "journal has in_flight promote txn" '"kind":"promote"' "$RUN_DIR/j-after-kill.json"
chk_contains "txn target v9.9.13" '"target":"v9.9.13"' "$RUN_DIR/j-after-kill.json"
chk_contains "flipped stays true" '"flipped":true' "$RUN_DIR/j-after-kill.json"
chk "current moved to v9.9.13 (flip happened)" "releases/v9.9.13" "$(readlink "$SBX3/current")"
if [ -d "$SBX3/releases/rollback.lock.d" ]; then ok "lock left held by dead owner (T7 sweep input; stale-breakable)"; else bad "lock unexpectedly absent after kill"; fi
# drill cleanup (T7 owns the real sweep): resolve the orphan manually and
# re-promote v9.9.13 cleanly so the sandbox ends green
bash "$REPO_ROOT/scripts/stop-ensemble.sh" "$SBX3" $SBX3_PORT > /dev/null 2>&1
rm -rf "$SBX3/releases/rollback.lock.d"
jget "$SBX3" 'journal_close_txn; journal_set_current v9.9.13; journal_set_previous v9.9.12' > /dev/null
promote "$SBX3" $SBX3_PORT v9.9.13 "$RUN_DIR/promote-v9.9.13-recovery.log"
chk "post-orphan re-promote v9.9.13 exits 0 (drill recovery)" 0 $?

# ═══ Phase H: cross-writer sweep (T7 × review i2) ═════════════════════════
# The wave-1 gap this closes: nothing ever proved the LAUNCHER's sweep
# against a journal written by the REAL lib.sh writers (promote's
# open_txn/mark_flipped). Here a real promote is SIGKILLed right after
# flipped:true; the on-disk journal is 100% pipeline-written (NOT
# drill-seeded). The launcher.sh started next must rollback that REAL
# orphan: repoint + sweep_rollback + counter + cooldown + quarantine.
printf '\n━━━ Phase H: cross-writer — REAL promote kill → REAL launcher sweep rollback ━━━\n'
SBX4="$RUN_DIR/sbx4"; SBX4_PORT=18404; mkdir -p "$SBX4"
# THREE versions: v9.9.14 → v9.9.15 promoted cleanly first, so the journal carries
# a REAL previous (v9.9.14) for the orphaned v9.9.16 flip to roll back to (a
# first-ever promote would leave previous=null and the sweep would
# correctly halt instead of rolling back)
stage_version "$SBX4" $SBX4_PORT v9.9.14 serve 1 && ok "stage v9.9.14" || bad "stage v9.9.14"
stage_version "$SBX4" $SBX4_PORT v9.9.15 serve 1 && ok "stage v9.9.15" || bad "stage v9.9.15"
stage_version "$SBX4" $SBX4_PORT v9.9.16 serve 1 && ok "stage v9.9.16" || bad "stage v9.9.16"
promote "$SBX4" $SBX4_PORT v9.9.14 "$RUN_DIR/promote-v9.9.14.log"
chk "promote v9.9.14 exits 0" 0 $?
promote "$SBX4" $SBX4_PORT v9.9.15 "$RUN_DIR/promote-v9.9.15.log"
chk "promote v9.9.15 exits 0" 0 $?
chk "journal carries a real previous (v9.9.14)" "v9.9.14" "$(jget "$SBX4" '_json_field "$(journal_read)" previous')"
# launch via DIRECT env (env execs bash: $! IS the promote pid — the dk()
# wrapper runs in a subshell and kill -9 would only kill the wrapper)
env -u PORT -u POSTGRES_DB -u INSTALL_DIR \
    ENSEMBLE_PROMOTE_SOAK_S=60 LIVEZ_BUDGET_S=6 READYZ_BUDGET_S=6 \
    VERSION=v9.9.16 TARGET=sandbox INSTALL_DIR="$SBX4" PORT=$SBX4_PORT \
    bash "$UP/promote.sh" sandbox > "$RUN_DIR/promote-v9.9.16-killed.log" 2>&1 &
PRO_PID=$!
KILLED=0
i=0
while [ $i -lt 150 ]; do
    FLIP="$(jget "$SBX4" '_json_field "$(_json_sub "$(journal_read)" in_flight)" flipped')"
    if [ "$FLIP" = "true" ]; then
        kill -9 $PRO_PID 2>/dev/null
        KILLED=1
        break
    fi
    sleep 0.2
    i=$((i+1))
done
if [ "$KILLED" = "1" ]; then ok "promote v9.9.16 SIGKILLed right after flipped:true (REAL lib.sh journal)"; else bad "never observed flipped:true (v9.9.16)"; fi
wait $PRO_PID 2>/dev/null
# the kill races restart_via_launcher: if the orphaned promote got its
# nohup'd launcher + stub out before dying, that stub holds the port —
# stop it so the drill's own launcher start below is deterministic
# (identical sweep input either way: journal + symlink + lock)
bash "$REPO_ROOT/scripts/stop-ensemble.sh" "$SBX4" $SBX4_PORT > /dev/null 2>&1
chk "pre-sweep: current orphaned on v9.9.16" "releases/v9.9.16" "$(readlink "$SBX4/current")"
jsnap "$SBX4" pre-sweep
chk_contains "pre-sweep: real promote txn on disk" '"kind":"promote"' "$RUN_DIR/j-pre-sweep.json"
chk_contains "pre-sweep: flipped:true on disk" '"flipped":true' "$RUN_DIR/j-pre-sweep.json"
if [ -d "$SBX4/releases/rollback.lock.d" ]; then ok "pre-sweep: lock held by dead promote (sweep must dead-owner break)"; else bad "lock unexpectedly absent pre-sweep"; fi
# age the REAL txn past the 600s sweep gate (knobs stay script constants
# per T7 — the only way to cross the gate in drill time is rewriting
# started_at via journal_update itself; logged fixture manipulation, same
# class as the cooldown clears above)
jget "$SBX4" 'ts="$(date -u -d "700 seconds ago" +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || date -ju -v-700S +%Y-%m-%dT%H:%M:%SZ)"; inf="$(_json_sub "$(journal_read)" in_flight)"; k="$(_json_field "$inf" kind)"; t="$(_json_field "$inf" target)"; o="$(_json_field "$inf" owner_pid)"; journal_update in_flight "{\"kind\":\"$k\",\"target\":\"$t\",\"started_at\":\"$ts\",\"flipped\":true,\"owner_pid\":$o}"' > /dev/null
printf 'DRILL: aged the REAL txn started_at to -700s (fixture manipulation to cross the 600s sweep gate in drill time)\n'
# start the REAL launcher (promote's launcher_swap staged it at the sandbox
# root in the stopped window; resolve_install_dir picks the sandbox up from
# its own location): sweep runs BEFORE binary resolution (T7)
( cd "$SBX4" && nohup bash ./launcher.sh >> "$SBX4/data/launcher.log" 2>&1 & )
sleep 2
chk "cross-writer: sweep repointed current to v9.9.14 (previous)" "releases/v9.9.14" "$(readlink "$SBX4/current")"
jsnap "$SBX4" post-sweep
chk_contains "cross-writer: sweep_rollback event in the REAL journal" '"event":"sweep_rollback"' "$RUN_DIR/j-post-sweep.json"
# semantic reads (the launcher's splice writes "key": value with a space —
# lib.sh writes "key":value; never assert raw spacing across writers)
chk "cross-writer: txn cleared" "null" "$(jget "$SBX4" '_json_field "$(journal_read)" in_flight')"
chk "cross-writer: journal current = v9.9.14" "v9.9.14" "$(jget "$SBX4" '_json_field "$(journal_read)" current')"
chk_contains "cross-writer: v9.9.16 quarantined" '"v9.9.16"' "$RUN_DIR/j-post-sweep.json"
chk "cross-writer: rollback counter incremented to 1" 1 "$(jget "$SBX4" journal_rollback_count_24h)"
CD_H="$(jget "$SBX4" '_json_field "$(journal_read)" cooldown_until')"
case "$CD_H" in null|"") bad "cross-writer: cooldown armed by the sweep (ADR-024)" ;; *) ok "cross-writer: cooldown armed by the sweep (ADR-024)" ;; esac
i=0; V=""
while [ $i -lt 20 ]; do
    V="$(livez_version $SBX4_PORT)"
    [ -n "$V" ] && break
    sleep 0.5; i=$((i+1))
done
chk "cross-writer: launcher booted the rolled-back v9.9.14" "v9.9.14" "$V"
if [ -d "$SBX4/releases/rollback.lock.d" ]; then bad "cross-writer: sweep released the lock"; else ok "cross-writer: sweep released the lock"; fi

# ═══ static: no network fetch, no literal live port ═══════════════════════
printf '\n━━━ static: no git-pull / no literal live port in scripts/upgrade/ ━━━\n'
if grep -rn -e 'git pull' -e 'git fetch' -e 'git clone' "$UP" > "$RUN_DIR/static-fetch.txt" 2>&1; then
    bad "network-fetch pattern found (see static-fetch.txt)"
else
    ok "no git pull/fetch/clone anywhere in scripts/upgrade/"
fi
if grep -rn '9797' "$UP" > /dev/null 2>&1; then bad "literal live port in scripts/upgrade/"; else ok "no literal live port"; fi

# live-isolation ASSERTION (Batch C: print→assert conversion): fail the
# drill if the live install's listener pid set changed at any point during
# the phases. Sorted sets compare order-insensitively; empty==empty (no
# live install on this host) is a pass.
LIVE_PIDS_END="$(live_pids_snapshot)"
printf 'live pid checkpoint (end of drills): %s\n' "${LIVE_PIDS_END:-<none>}"
if [ "$LIVE_PIDS_BASE" = "$LIVE_PIDS_END" ]; then
    ok "live-isolation: live pid set unchanged across all drills (baseline == end)"
else
    bad "live-isolation: live pid set CHANGED across drills (baseline='${LIVE_PIDS_BASE:-<none>}' end='${LIVE_PIDS_END:-<none>}')"
fi

printf '\n═══ DRILLS COMPLETE: %d passed, %d failed ═══\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ] || printf 'failed:%b\n' "$FAILED"
printf 'transcript: %s\n' "$TRANS"
[ "$FAIL" -eq 0 ] && exit 0 || exit 1
}

main "$@"
