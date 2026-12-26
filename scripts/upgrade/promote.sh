#!/bin/bash
# ============================================================================
# scripts/upgrade/promote.sh — atomic flip + health gate + commit/rollback
# (P2.1 T4/T5/T8 — ADR-005/009, architect rulings D-FA4.x)
# ============================================================================
# SEQUENCE (phase1-plan T4, exact):
#   1 preflight   lock acquire (D5) · integrity of CURRENT + TARGET releases
#                (D-FA4.4) · adopt-or-refuse stale in_flight · journal open
#                in_flight{kind:promote} · ENTRY-side cooldown/cap/quarantine
#                checks (D-FA4.2: entry only — the rollback itself never
#                refuses on cap/cooldown)
#   2 stop        scripts/stop-ensemble.sh (D6: SIGTERM-bounded, NEVER raw
#                kill)
#   3 launcher    swap INSTALL_DIR/launcher.sh from the release payload in the
#                stopped window (D-FA4.1 amendment — launcher travels with
#                the release)
#   4 flip        ln -sfn releases/<ver> current.new.$$ ; mv -f (rename(2))
#   5 journal     flipped:true
#   6 restart     launcher.sh (journal sweep runs before binary resolution —
#                T7, separate owner)
#   7 gate        /livez ≤180s → /readyz ≤120s → version verify (/livez
#                version == manifest binary_version, D2/ADR-027) →
#                ADAPTIVE soak (default 60s floor / 120s cap / 3
#                consecutive greens @ 15s cadence / fail-fast on red
#                per P3 decision (c); revert to 300s via
#                ENSEMBLE_SOAK_CONSERVATIVE=1; override via
#                ENSEMBLE_PROMOTE_SOAK_S) — all inside the 900s
#                (15 min) wall-clock ceiling (P3 decision (d))
#   8a commit     journal current/previous update · history 'commit' ·
#                retention (keep 3, previous pinned — T8) · lock release
#   8b rollback   T5 auto-rollback: manifest gate on previous FIRST (else
#                halt-for-human + journal halt, NO repoint) → repoint to
#                previous → restart → short re-gate → notify → quarantine →
#                cooldown 10min → count++ → cap 12/24h arms halt-for-human
#
# SOAK KNOB: ENSEMBLE_PROMOTE_SOAK_S (default 300) exists for sandbox drills
# only; production keeps the ADR-005 300s soak.
#
# USAGE:
#   VERSION=v0.10.6 bash scripts/upgrade/promote.sh demo
#   bash scripts/upgrade/promote.sh sandbox --version v1
#   (sandbox needs INSTALL_DIR=<dir> PORT=<port>)
#   TARGET=live ADDITIONALLY requires BOTH the ENSEMBLE_UPGRADE_LIVE=1
#   guard env AND exactly ONE explicit operator attestation flag
#   (MINOR-4b: a second factor, not a replacement — see the F2 gate):
#     --f2-verified-closed  the operator attests the F2 user-origin forge
#                           lane is verified CLOSED (NEVER fabricate).
#     --operator-attested   argv-only, operator-attested, F2 NOT claimed
#                           closed — it satisfies the live gate WITHOUT
#                           asserting that F2 is closed; the journal then
#                           records operator_attested:true /
#                           f2_verified_closed:false + a provenance block.
#   Passing BOTH is an ambiguous attestation and refuses (exit 78).
#   --allow-stale-plugins explicitly records the slice-⑥ override on
#   the install dir (audit-continuity back-compat — coincides with the
#   new default since the 2026-10-07 allow-stale flip; see lib.sh
#   _plugin_staleness_journal_override). argv-only, mirrors
#   --allow-stale-stage.
#   --block-on-stale opts BACK INTO the slice-⑥ refuse-on-stale
#   behavior (PROMOTE_STRICT_STALENESS=1). Without it, stale plugins
#   journal `plugin_staleness_observed` and the promote PROCEEDS
#   (ratified 2026-10-07 default — stale pins are the steady state,
#   not a promote-blocking anomaly). STRICT wins over OVERRIDE on
#   conflict (strict is the "loud failure" choice).
#
# EXIT CODES: 0 committed · 1 rolled back (env recovered, promote failed) ·
# 78 refusal (preflight/halt/cooldown/cap/quarantine/integrity/busy/live/
# plugin-staleness) ·
# 75 gate-unreachable class is handled internally by rollback.
#
# ABORT-LANE POLICY (B4): every post-stop abort (stop/swap/flip failure)
# leaves the journal txn OPEN — never closed — so the ADR-012 sweep self-
# recovers: `current` is untouched at the last-known-good release, the next
# launcher start boots it, and the sweep clears the stale txn then.
# ============================================================================

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOG_TAG="upgrade-promote"

VERSION="${VERSION:-}"
TARGET_ARG=""
F2_VERIFIED_CLOSED=0
OPERATOR_ATTESTED=0
args=("$@")
i=0
while [ $i -lt ${#args[@]} ]; do
    arg="${args[$i]}"
    case "$arg" in
        demo|live|sandbox) TARGET_ARG="$arg" ;;
        --version)
            # documented usage form (promote.sh sandbox --version v1) —
            # parsed like stage.sh; VERSION env still works (review m4)
            i=$((i + 1))
            VERSION="${args[$i]:-}"
            ;;
        --f2-verified-closed)
            # MINOR-4b (P2.3 review cycle 1): explicit operator flag —
            # TARGET=live additionally requires it (see the F2 gate).
            # No value; presence is the attestation.
            F2_VERIFIED_CLOSED=1
            ;;
        --operator-attested)
            # argv-only, operator-attested, F2 NOT claimed closed — the
            # operator attests the promote WITHOUT asserting that the F2
            # user-origin forge lane is verified closed. The F2 lane is
            # NEVER claimed closed by this flag: the journal records
            # operator_attested:true / operator_attested_at /
            # f2_verified_closed:false + the provenance block.
            # No value; presence is the attestation.
            OPERATOR_ATTESTED=1
            ;;
        --allow-stale-plugins)
            # Slice ⑥ (REC comp 13): argv-only override for the
            # plugin-staleness predicate. Since the 2026-10-07
            # allow-stale flip this coincides with the DEFAULT
            # (stale pins are the steady state; the predicate's
            # verdict is journaled and the promote PROCEEDS).
            # Keeping the flag as audit-continuity back-compat:
            # when an operator explicitly passes it, the journal
            # records the OLD `plugin_staleness_override` event
            # (operator_accepted=true) — distinct from the
            # unattended `plugin_staleness_observed` default.
            PROMOTE_STALENESS_OVERRIDE=1
            ;;
        --block-on-stale)
            # Allow-stale flip 2026-10-07 changed the default to
            # observe-and-proceed. This flag opts BACK INTO the
            # slice-⑥ refuse-on-stale behavior (stale ⇒ exit 78
            # refusal journaled). Opt-in only — strict wins over
            # override on conflict.
            PROMOTE_STRICT_STALENESS=1
            ;;
        -h|--help) sed -n '2,64p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "promote: unknown flag '$arg' — set VERSION=<ver> env or use --help" >&2; exit 78 ;;
    esac
    i=$((i + 1))
done

# shellcheck source=scripts/upgrade/lib.sh
. "$SCRIPT_DIR/lib.sh"

# M5: journal_fail_loud (lib.sh) is the fail-loud handler for every
# post-flip journal write below — see its comment there.

resolve_env "${TARGET_ARG:-${TARGET:-demo}}"
require_live_guard "$UP_TARGET"
require_demo_guard "$UP_TARGET" upgrade-promote

# MINOR-4b (P2.3 review cycle 1): live-target F2 gate. promote.sh live is
# a DEAD PATH until F2 (the unauthenticated loopback API user-origin forge
# lane) closes — but the gate is enforced NOW: TARGET=live ADDITIONALLY
# requires an explicit operator attestation. This is a SECOND factor on
# top of the ENSEMBLE_UPGRADE_LIVE=1 guard above (which stays) — not a
# replacement. Distinct D-FA2.2 reason token (f2-not-verified) so the
# journal refusal record + SSE alert are distinguishable from the
# live-guard refusal. When a flag IS present, the attestation is recorded
# on the live txn at open time (journal_mark_f2_verified /
# journal_mark_operator_attested, lib.sh) — auditable at the enforcement
# point.
#
# Outcome C (Emperor-pre-sanctioned, mechanical piece): --operator-attested
# is the ALTERNATIVE admissible operator attestation for the live lane.
# argv-only; it satisfies THIS gate WITHOUT claiming the F2 user-origin
# forge lane is closed — the journal records operator_attested:true /
# operator_attested_at / f2_verified_closed:false + a provenance block.
# EVERY other gate stays EXACTLY as it was (ENSEMBLE_UPGRADE_LIVE=1,
# promote_entry_check cap/cooldown/quarantine/in_flight/adopt, integrity,
# arm-time scripts floor, supervision, stop/swap/flip, livez/readyz/version,
# soak, auto-rollback, handback). The daemon's tool lane keeps passing
# --f2-verified-closed from the 3-factor arm and NEVER passes
# --operator-attested.
#
# Exactly ONE attestation flag: both ⇒ ambiguous attestation ⇒ refuse.
if [ "$UP_TARGET" = "live" ]; then
    if [ "$F2_VERIFIED_CLOSED" = "1" ] && [ "$OPERATOR_ATTESTED" = "1" ]; then
        _refuse f2-not-verified "promote refused (f2-not-verified): pass exactly ONE of --f2-verified-closed / --operator-attested (ambiguous attestation)"
    fi
    if [ "$F2_VERIFIED_CLOSED" != "1" ] && [ "$OPERATOR_ATTESTED" != "1" ]; then
        _refuse f2-not-verified "promote refused (f2-not-verified): TARGET=live requires --f2-verified-closed (F2 user-origin forge lane verified closed — NEVER fabricate) OR --operator-attested (operator-attested; F2 NOT claimed closed); runbook §9 hard block; ENSEMBLE_UPGRADE_LIVE=1 remains a separate, still-required factor"
    fi
fi

echo_env_triple

if [ -z "$VERSION" ]; then
    _warn "explicit VERSION required — e.g. VERSION=v0.10.6 bash scripts/upgrade/promote.sh demo"
    exit 78
fi

# ═══════════════ Executor SELF-DETACH (Fix #5, ENSEMBLE-32 Family-3) ══════
# Incident docs/incidents/2026-11-14-macos-launchd-handback-halt.md §7
# (defect #7): a promote driven from INSIDE the daemon's process tree (the
# agent-bash lane: daemon → bash tool → agent shell → this script) is
# SIGKILLed by its own stop phase — the launchd bootout of the daemon job
# (and the pid sweeps' escalation) tear down the whole job's tree INCLUDING
# the executor, which died mid-stop BEFORE the flip (v0.30.9, 00:50:53).
# On darwin, when this shell sits in the install's launcher/daemon lineage
# AND is not already the detached child, re-exec the ENTIRE promote inside
# a transient ONE-SHOT LaunchAgent (lib.sh _executor_detach_self:
# label-verbatim plist, RunAtLoad, log file, bounded wait, MANDATORY
# bootout + plist removal on every path — the RunAtLoad-at-login footgun,
# §7b) and propagate the detached exit code. Refuse-with-recipe alone is
# NOT acceptable for this path: the E2E demo promote is invoked from an
# agent bash INSIDE the daemon tree and MUST complete — the recipe hint
# below is printed IN ADDITION, never instead.
#
# AMENDMENT #1 UNTOUCHED: the no-nohup-fallback rule governs the DAEMON (the
# serving process must stay launchd-supervised). ONLY the executor detaches,
# via launchd itself — the darwin mirror of the VM's systemd-run scope
# guarantee (docs/incidents/2026-09-28-promote-cgroup-teardown.md).
# Placement: BEFORE any lock/txn/signal-trap mutation (the detached child
# re-runs the whole preflight itself; a lock held here would deadlock it),
# after the VERSION input check (the child needs a valid VERSION).
if [ "$(uname -s)" = "Darwin" ] \
   && [ "${ENSEMBLE_PROMOTE_SELF_DETACHED:-0}" != "1" ] \
   && _executor_detach_in_tree; then
    _log "executor self-detach: this shell sits INSIDE the daemon tree — re-execing the promote in a transient one-shot LaunchAgent (incident 2026-11-14 §7 defect #7; pattern proven §7b)"
    _exec_detach_rc=0
    _executor_detach_self "$SCRIPT_DIR/promote.sh" "$@" || _exec_detach_rc=$?
    if [ "$_exec_detach_rc" -ne 0 ]; then
        _warn "executor self-detach did not complete cleanly (rc=$_exec_detach_rc${_DETACH_LAST_ERROR:+ — ${_DETACH_LAST_ERROR}})"
        _warn "  recipe (in addition to the attempted detach, never instead): run the promote from a shell OUTSIDE the daemon tree (an operator terminal or a supervisor-owned lane) — launchctl bootstrap gui/\$(id -u) <label-verbatim-plist> with RunAtLoad, then ALWAYS bootout + rm the plist after the run"
    fi
    exit "$_exec_detach_rc"
fi

# D1 (reviewer ruling, P2.3 final batch): the direct exit-78s above and the
# SOAK_S case below are INPUT-VALIDATION refusals — journal-less BY DESIGN
# (nothing has been locked, opened, or mutated yet; the reviewed carve-out
# set is CLOSED — no conversion to _refuse journaling).

SOAK_S="${ENSEMBLE_PROMOTE_SOAK_S:-$SOAK_S_DEFAULT}"
case "$SOAK_S" in
    ''|*[!0-9]*) _warn "invalid ENSEMBLE_PROMOTE_SOAK_S='$SOAK_S' (digits only)"; exit 78 ;;
esac
[ "$SOAK_S" -gt 900 ] && SOAK_S=900

REL="$INSTALL_DIR/releases"
TARGET_REL="$REL/$VERSION"

# ═══════════════════════════ 1. PREFLIGHT ══════════════════════════════════
# T6.4/D6-4 (phase 6): the per-run log's FIRST line is the pipeline-scripts
# identity stamp — the executor-start echo. CORROBORATING SIGNAL ONLY (B3:
# it proves running code == stamped code; it arrives AFTER the nonce burn so
# it gates nothing — the daemon-side guard reads <scripts_dir>/lib.sh at
# ARM time, before the burn).
_log "pipeline-scripts rev=${PIPELINE_SCRIPTS_REV:-<unstamped>} (executor-start echo; the arm-time guard reads the lib.sh stamp file)"
_log "preflight: lock · integrity · journal txn · entry checks"

# ── Stop-script sibling probe (W1/W2, D2a 2026-11-11; H1 tidier round 3) ────
# The ONE implementation lives in lib.sh (_upgrade_stop_script_sibling_usable,
# sourced above). It resolves the SIBLING one level up of the CALLING script's
# dir — the W4 single source of truth; the old $(pwd)/scripts fallback is
# DELETED. A missing/non-executable sibling refused rc 78 BEFORE any
# lock/txn/stop mutation (else the stop step aborts rc=127 mid-run — the
# v0.29.16 2026-11-11 halt class).
if ! _upgrade_stop_script_sibling_usable "${BASH_SOURCE[0]}"; then
    _warn "stop-script sibling not usable at ${_UPGRADE_STOP_SCRIPT_SIBLING:-<unresolved>} (must exist AND carry the exec bit — every consumer invokes 'bash stop-ensemble.sh') — refusing BEFORE any lock/txn/stop (the stop step would abort rc=127: bash: No such file or directory)"
    exit 78
fi


# D2-7 (phase-2 fold A4/R20): install the signal handlers BEFORE
# lock_acquire. The former order (lock first, traps second) left a window
# where the lock was held but no handler was installed -- a TERM there
# orphans the lock with NO halt row (exactly the D4(a) trap-bypass shape,
# reproduced inside our own fix). The handler is a no-op without a lock
# (lock_release returns 0 when the dir is absent; the halt append is
# best-effort). Pinned by the trap-order leg of
# tests/packs/preflight_watchdog_test.sh.
_trap_install_signal_handlers "promote:preflight"

# 1a. lock (D5/D-FA5.1) -- second invocation = structured pipeline-busy
if ! lock_acquire; then
    exit 78
fi

# lock held from here on -- heartbeat before every long wait
lock_heartbeat

# D2 (phase-2, T2.17/D2-9 fold A6/R17): refuse ENSEMBLE_PROMOTE_SOAK_S>300
# on the LIVE lane (a long soak pushes the derived RuntimeMaxSec outward
# AND stretches the post-flip dark window; the knob stays available for
# sandbox drills). Refused HERE -- after lock_acquire (the splice fence is
# satisfied for the halt row), before any staged-ness or journal work: a
# policy refusal on the ceremony's INPUTS. The row is best-effort (a
# journal absent on a virgin install loses the row; the exit-78 refusal
# itself is unconditional).
if [ "$UP_TARGET" = "live" ] && [ "$SOAK_S" -gt 300 ]; then
    journal_history_append halt "promote refused: ENSEMBLE_PROMOTE_SOAK_S=${SOAK_S} exceeds 300 on the live lane (long soaks widen the post-flip dark window and push the systemd RuntimeMaxSec backstop; run long soaks on a sandbox drill lane)" \
                          || true
    _warn "ENSEMBLE_PROMOTE_SOAK_S=${SOAK_S} > 300 refused on the live lane -- halt (exit 78); use a sandbox drill for long soaks"
    lock_release 2>/dev/null || true
    exit 78
fi

# T6.6/D6-5 (phase 6): the MIXED-GENERATION WATCHDOG TOKEN. The daemon
# sets ENSEMBLE_PROMOTE_WATCHDOG=1 in the promote executor's env; when the
# token is present the phase-2 preflight watchdog (the L1 `_enforce_deadline`
# checkpoints + the L2a `_run_bounded_step`/`_budget_breach` machinery in
# lib.sh) MUST be armed in THIS scripts tree. A token present + machinery
# absent means a new daemon was paired with half-synced/stale scripts — the
# exact deployment the floor check cannot see (a synced dir at a rev that
# nonetheless lacks the watchdog). The check is structural (the machinery's
# function definitions must resolve), so a future refactor that removes the
# watchdog trips it automatically. Belt, not mechanism (D6-5): the floor
# check is the mechanism; old scripts that predate the token ignore it and
# are caught by the floor. Row needs the lock (D-14 placement); the append
# is best-effort (virgin-install journal absent loses the row; the
# exit-78 refusal itself is unconditional).
if [ "${ENSEMBLE_PROMOTE_WATCHDOG:-}" = "1" ]; then
    if ! declare -F _budget_breach >/dev/null 2>&1 \
       || ! declare -F _run_bounded_step >/dev/null 2>&1 \
       || ! declare -F _enforce_deadline >/dev/null 2>&1; then
        journal_history_append refusal "promote refused: ENSEMBLE_PROMOTE_WATCHDOG=1 (the daemon expects the phase-2 preflight watchdog) but the watchdog machinery is NOT ARMED in this scripts dir (mixed-generation deployment: new daemon + half-synced scripts, D6-5) — sync the pinned scripts dir (git -C <dir> fetch origin && git -C <dir> checkout <floor-or-newer>; see runbook 'ceremony scripts provenance')" \
                              || true
        _warn "ENSEMBLE_PROMOTE_WATCHDOG=1 but the preflight watchdog is NOT armed in this scripts tree — refusing (mixed-generation defense, exit 78)"
        lock_release 2>/dev/null || true
        exit 78
    fi
    _log "watchdog token honored: ENSEMBLE_PROMOTE_WATCHDOG=1 and the preflight watchdog is armed (L1/L2a machinery resolved)"
fi

# D2 (phase-2, T2.5): the preflight phase budget -- its OWN deadline,
# independent of the 900 s ceremony deadline armed below. Default 300 s
# is ~4.4x the measured healthy preflight (68 s wall; evidence/
# CODE-PATHS.md sec 12) and deliberately BELOW the daemon's 660 s
# benign-detach observation, so the shell's loud failure always beats
# the daemon's silent one. Env-overridable; the value in force is named
# in the L1 breach row (AC1). Checkpoints at each step boundary below
# are the L1 belt; the per-step `_run_bounded_step` wraps are the L2a
# primary (a breach inside ONE step fires at <=PREFLIGHT_STEP_BUDGET_S
# with the step named).
preflight_deadline=$(( $(_now_epoch) + PREFLIGHT_PHASE_BUDGET_S ))
_PREFLIGHT_T0="$(_now_epoch)"

# P3 / decision (d) / D-P3.3 — initialize the top-level wall-clock
# ceiling. Every phase boundary in this script calls
# `_enforce_deadline promote_deadline <phase>` which journals
# `deadline-breach-<phase> ... daemon-state=<...>` (C-10c + C-10b) +
# releases the lock + exits 78 on breach. The breach routes to the
# EXISTING halt machinery at promote.sh:459-496 — it does NOT
# trigger auto-rollback (the existing auto-rollback is for gate-
# fail halts, not for ceremony timing halts). The 900s ceiling is a
# STOP-LOSS, not a budgets-fit guarantee.
# C-10a BOUND TABLE (corrected 2026-11-02, promote-handback-halt
# Phase 1 / D-P1-8 — the previous "handback 90 … = 870s" line was
# fiction: it mixed measured values with budget ceilings and never
# described the code): the 900s ceiling is a STOP-LOSS, not a
# budgets-fit guarantee. Worst-case budget knobs in force:
#   preflight 300 (PREFLIGHT_PHASE_BUDGET_S) / stop ~225 (derived) /
#   launcher swap ~0 / atomic flip ~0 /
#   hand-back verify 300 + one 60s progress-gated grace
#     (HANDBACK_VERIFY_BUDGET_S — ceremony-clamped:
#     clamp(remaining−HANDBACK_TAIL_RESERVE_S, FLOOR=180, 300); a
#     SUB-BUDGET of the ceremony, not an addition to it) /
#   livez 180 / readyz 120 / version ~5 / soak ≤120 (adaptive,
#   ceremony-coupled) / commit ~30 ⇒ all-worst ≈1340s > 900s (the
#   1400s all-budgets-max line above stands). Typical healthy run
#   ≈330s. Do NOT re-derive a "fits inside 900s" schedule from this
#   table — it is a bound table; a combined-slow ceremony halts at a
#   downstream boundary with the daemon up (disclosed, OQ-P1-1).
# This block is byte-identical to the copy in lib.sh (the "single
# source of truth" holds only while BOTH carry the same table).
promote_deadline=$(( $(_now_epoch) + PROMOTE_TOTAL_DEADLINE_S ))
# D-P1-3 (promote-handback-halt Phase 1) — thread the ceremony clock
# to the lib.sh hand-back verifier through the JOURNAL_READ_STRICT
# channel: a PLAIN (non-exported) shell variable read by lib.sh with
# an empty default (empty = no ceremony clock known ⇒ the verifier
# uses its ceiling). NEVER exported — the child scripts this run
# launches (stop-ensemble.sh, ...) must not inherit it and mis-derive
# their own budgets.
PROMOTE_CEREMONY_DEADLINE_EPOCH="$promote_deadline"

# 1a-pre. python3 ≥ 3.7 floor probe (P2 / C-7 / T2.0a) — gate ANY
# destructive step on a working stdlib interpreter BEFORE the splice
# helper's first call. Stdlib-only (helpers don't pull deps); bare
# `python3` from PATH (NOT `PLUGIN_STALENESS_PYTHON` — that chain
# exists for PyYAML and is unrelated). Floor 3.7 is sufficient:
# `pathlib.samefile` + dict-order guarantees + 3.7 features the
# helper leans on. Missing / below-floor → exit 78 (the same refusal
# code the helper itself returns). Probe-OK event journaled with
# the interpreter path included so the audit trail tells future
# operators what interpreter signed off on the splice.
if ! _splice_python_floor_probe; then
    _warn "python3 ≥ 3.7 unavailable on PATH — refusing promote (journal splice helper requires it; install python3 ≥ 3.7 or set PLUGIN_STALENESS_PYTHON chain is unrelated)"
    lock_release 2>/dev/null || true
    exit 78
fi
# D1 (promote-preflight-hang) — the journal read-path SIZE GUARD refuses on
# the PROMOTE path only (leader ruling Q3): if the O(N) read helper is
# unavailable AND the journal is at/above JOURNAL_SIZE_GUARD_BYTES, a promote
# must not spend minutes (or hours) in the legacy per-character bash walk.
# Set as a PLAIN shell variable — NOT exported: the child scripts this run
# launches (stop-ensemble.sh, ...) keep their own warn-and-continue recovery
# semantics and must never inherit a promote-only refusal.
JOURNAL_READ_STRICT=1

# P3 / decision (d) — first phase boundary (preflight). The probe
# above is the gate's first long operation; we check the deadline
# AFTER the probe succeeds (a missing python3 is a refusal, not a
# deadline breach).
_enforce_deadline "$promote_deadline" preflight

# 1b. staged mode sanity
if [ ! -d "$TARGET_REL" ]; then
    # The "does not exist — stage it first" PREFIX is kept VERBATIM: an
    # existing pin (tests/test_release_journal.sh, the F2-gate legs) asserts
    # that exact substring. The enrichment below ADDS the retention
    # possibility, the journal rows to read, the surviving tag + re-stage
    # path, and the explicit no-fallback — it never REMOVES the old wording.
    _refuse not-staged "target release $TARGET_REL does not exist — stage it first (stage.sh $UP_TARGET --version $VERSION): either it was NEVER staged on this install, OR it was removed by release retention (keep=$RETENTION_KEEP: the oldest non-pinned release dirs under releases/ are evicted). REFUSING the flip; NO other version is promoted instead — promote resolves no descendant/alternative version by design (it never substitutes a different release for the requested one). Diagnose: read the 'retention_evict' / 'retention_refuse' rows in the upgrade journal ($INSTALL_DIR/releases/state.json) to see whether retention removed it. The git tag for $VERSION survives an eviction (only the release DIR is deleted), so re-stage with: stage.sh $UP_TARGET --version $VERSION"
fi
journal_init || { _warn "cannot initialize journal"; exit 1; }
# T6.4 (phase 6): the executor-start journal row carries the stamp (the
# corroborating echo — the gating input is the arm-time FILE read, B3).
journal_history_append promote-start "pipeline-scripts rev=${PIPELINE_SCRIPTS_REV:-<unstamped>} pid=$$ scripts=$SCRIPT_DIR" \
                      || true
J="$(_run_bounded_step journal-read journal_read)"; J_READ_RC=$?
if [ "$J_READ_RC" -ne 0 ]; then
    # A-4 (verifier 2026-10-30): this step runs inside a COMMAND SUBSTITUTION,
    # so a step-budget breach exits only the substitution's subshell — the
    # breach handler's row/WARN/lock-release already happened and the caller
    # sees ITS rc (BUDGET_BREACH_RC), never the wrapper's 124. Propagate the
    # halt WITHOUT a second row here: the old `|| {` arm appended
    # "journal read REFUSED (size guard …)", which both mislabelled a budget
    # breach as a read-path refusal and double-recorded one event.
    if [ "$J_READ_RC" -eq "$BUDGET_BREACH_RC" ]; then
        _warn "promote preflight: journal read halted by the step-budget breach (the breach row is already journaled) — halting"
        exit "$BUDGET_BREACH_RC"
    fi
    _warn "journal unreadable/TORN at $(journal_path) — halt-for-human (repair the journal before any pipeline mutation)"
    # R1 (leader ruling, wave-2): the promote-path size-guard refusal is an
    # exit 78 + a HALT ROW. Best-effort at the CALLER site (never inside
    # journal_read — the read path stays write-pure; status.sh's census row
    # pins "never a journal write", and the size-guard pack pins the journal
    # byte-unchanged at the lib-level refusal). A torn journal refuses the
    # append too; `|| true` keeps the exit-78 refusal itself unconditional.
    journal_history_append halt "promote preflight: journal read REFUSED (size guard ${JOURNAL_SIZE_GUARD_BYTES}B x legacy class, or unreadable/torn) — halt-for-human" >/dev/null 2>&1 || true
    exit 78
fi
# D3-8/D3-9 (phase 3): the RUN-IDENTITY row — one per run, naming the
# per-run NARRATIVE file the shell writes directly and the PAYLOAD file
# systemd's append: capture owns (D3-12's two-file sink). Only emitted
# when the daemon threaded ENSEMBLE_UPGRADE_LOG_FILE (daemon-spawned
# runs); a manual run has no per-run files to name. This is the row the
# operator (and the daemon's executor_still_running) reads to correlate
# run_id -> file WITHOUT the mtime-dating anti-pattern.
if [ -n "${ENSEMBLE_UPGRADE_LOG_FILE:-}" ]; then
    _run_log_dir="$(dirname "$ENSEMBLE_UPGRADE_LOG_FILE")"
    journal_history_append run_log \
        "run_id=${lock_run_id:-?} narrative=$ENSEMBLE_UPGRADE_LOG_FILE payload=${_run_log_dir}/${lock_run_id:-?}.payload.log" \
        || _warn "run-identity journal row FAILED (best-effort — the per-run file still survives)"
fi

# Probe-OK event (T2.0a / C-7) — journals the interpreter path that
# signed off on the splice. This is a SHELL → journal write using the
# legacy `journal_history_append` (small fixture, runs ONCE on the
# promote path, not on the 30s heartbeat loop). The splice helper
# itself only enters the picture AFTER this journaled evidence is
# down on disk.
_splice_journal append-history python_floor_probe \
    "interpreter=$(command -v python3 2>/dev/null || echo MISSING) version=$(python3 -c 'import sys;print("%d.%d" % sys.version_info[:2])' 2>/dev/null || echo MISSING)" \
    || { _warn "could not journal probe-OK event — refusing"; lock_release 2>/dev/null || true; exit 78; }

# 1c-bis. RESUME-FROM-STATE (design F2-i / AC-CER-1 — self-service-promote
# Wave 4): a re-arm on a PARTIALLY-FLIPPED system must RESUME from the
# journal's state, never re-flip. The decision is taken BEFORE the adopt
# step on purpose: the adopt path would CLEAR a stale pre-flip txn and
# SWEEP-ROLL-BACK a stale flipped txn — both are the WRONG outcome for a
# re-arm onto the same target (the first would throw the flip-prep away,
# the second would undo the flip).
#
# The decision vocabulary is exactly {gates-only, flip-prep, busy, fresh} —
# there is NO restart-from-arm path (the design forbids it: a re-arm never
# re-runs the stop/start pair on a flipped system).
PROMOTE_RESUME_MODE="$(_promote_resume_decision "$VERSION")"
case "$PROMOTE_RESUME_MODE" in
    busy)
        _warn "promote refused: an open promote txn for $VERSION has a LIVE owner — another executor owns the journal (pipeline-busy; the resume path never tramples a live executor)"
        journal_history_append refusal "promote refused: an open promote txn for $VERSION has a live owner (pipeline-busy) — the resume-from-state path refuses to trample a live executor" || true
        exit 78
        ;;
    gates-only)
        _log "resume: the open txn for $VERSION is already FLIPPED — gates/commit ONLY (no stop, no swap, no flip — a second atomic_flip would be a double-flip)"
        journal_history_append resume_from_state "resume-from-state: the open txn for $VERSION is flipped=true — the ceremony runs the gates/commit ONLY (no stop, no swap, no flip; no restart-from-arm path; F2-i)" || true
        ;;
    flip-prep)
        _log "resume: the open txn for $VERSION is NOT flipped — continuing the flip-prep with idempotency guards (no second capture, no second flip)"
        journal_history_append resume_from_state "resume-from-state: the open txn for $VERSION is flipped=false — the ceremony continues the flip-prep with idempotency guards (the recorded capture is re-read, never re-captured; F2-i)" || true
        ;;
    *)
        PROMOTE_RESUME_MODE="fresh"
        ;;
esac

# 1c. adopt-or-refuse an existing in_flight (sweep-mirroring, D-FA4.3)
_log_phase_marker "journal-read"
lock_heartbeat
# W1 (code council 2026-10-30): `adopt_stale_txn` REFUSES by `exit 78` from
# inside the wrapper's forked subshell, so the wrapper hands that rc back
# WITHOUT the step having reached this shell. Propagate it: `_refuse
# txn-busy` must NOT append a second, contradicting row over the adopt
# diagnostics' own halt row (quarantined-previous / not-rollback_safe /
# previous-missing / cap-reached) — and it must not invent a `txn-busy`
# token for the warn-only classes either (kind=restart / unparseable
# started_at / FRESH txn write no row of their own by design). A genuine
# non-78 failure (the wrapper's own no-return class) still refuses here.
# RESUME (F2-i): in a resume mode the open txn is MINE to continue — the
# adopt path is SKIPPED (it would clear the pre-flip txn or sweep-roll-back
# the flipped one). The adopt path is untouched in the fresh mode.
if [ "$PROMOTE_RESUME_MODE" = "fresh" ]; then
    _run_bounded_step adopt-txn adopt_stale_txn || { _arc=$?; [ "$_arc" -eq 78 ] && exit 78; _refuse txn-busy "promote refused: unresolved in_flight txn (see the adopt diagnostics above — pipeline-busy)"; }
else
    _log "resume: the adopt step is SKIPPED (the open txn for $VERSION is resumed, not adopted — the adopt path would clear it or sweep-roll-back the flip)"
fi

# D2 L1 checkpoint (phase budget belt) + T2.6 heartbeat cadence: the
# checkpoints bound the phase BETWEEN steps (the per-step wraps bound
# each step INSIDE); the heartbeat keeps the lock's age under
# LOCK_STALE_S across the whole preflight (the 2026-10-28 run froze the
# heartbeat for 37 min -- stale-by-age yet correctly unbreakable).
_enforce_deadline "$preflight_deadline" preflight "budget=PREFLIGHT_PHASE_BUDGET_S value=${PREFLIGHT_PHASE_BUDGET_S}"

# 1d. ENTRY-side checks (D-FA4.2): cap/halt · cooldown · quarantine.
# L11 (tidier): promote_entry_check only ever returns 0 — every refusal
# path inside it exits 78 itself (_refuse) — so no caller-side exit arm.
# D2: the whole check rides the per-step bound; an internal exit-78
# surfaces as rc 78 through the wrapper (mirrored below), a 124 breach
# never returns (the handler exits).
lock_heartbeat
_log_phase_marker "adopt-txn"
_run_bounded_step entry-check promote_entry_check "$VERSION" || exit 78
_enforce_deadline "$preflight_deadline" preflight "budget=PREFLIGHT_PHASE_BUDGET_S value=${PREFLIGHT_PHASE_BUDGET_S}"

# 1d-sup. Supervision classification (ownership-mode P1, 2026-09-29):
# classify + ONE machine-readable ENSEMBLE_SUPERVISION_RESULT line +
# explicit-unit exit-78 refusal + the §6 DUAL_FIGHT fault check — PRE-TXN
# (before 1f opens the journal txn; before any stop/flip mutation).
supervision_preflight

# 1d-sup2. WATCHDOG PROBE — P0 of the D2 ordering (design §2.3 "Host-probe
# contract — probe, don't assume"). The probe runs HERE (in the preflight,
# charged to the 300s preflight budget; ≤20s total) because it must know
# the CLASSIFIED daemon unit (supervision_preflight just resolved it) and
# because its verdict gates everything downstream.
#
# FAIL-CLOSED: on a systemd host an UNUSABLE probe ⇒ HALT BEFORE ANY STOP
# (the new reason `watchdog_probe_unreadable`, inside the existing halt +
# exit-78 class). A host WITHOUT systemd ⇒ not-applicable (no halt — the
# launchd lane is unaffected).
#
# The probe row is the POSITIVE artifact (AC-D2-8): the ceremony READS the
# watchdog's state at runtime and journals it. The repo's comment about
# scripts/watchdog-watcher.sh (true of THAT artifact) is left intact — the
# probe, not a rewritten comment, is what this wave asserts.
lock_heartbeat
_log_phase_marker "watchdog-probe"
if ! _watchdog_probe; then
    _warn "watchdog probe UNREADABLE on this systemd host — halting BEFORE any stop (reason=watchdog_probe_unreadable; the ceremony never stops a daemon while a watchdog timer might still be armed)"
    journal_history_append halt "promote refused: watchdog_probe_unreadable — the host watchdog probe could not be read (${WATCHDOG_PROBE_DETAIL:-no detail}); no stop, no flip — the ceremony refuses to run a window it cannot make safe" || true
    lock_release 2>/dev/null || true
    exit 78
fi
journal_history_append watchdog_probe "watchdog probe: status=${WATCHDOG_PROBE_STATUS} detail=[${WATCHDOG_PROBE_DETAIL:-none}] verdicts=[${WATCHDOG_PROBE_VERDICTS:-none}] candidates=[${WATCHDOG_CANDIDATES:-none}]" \
    || _warn "watchdog_probe journal append FAILED (best-effort)"
_log "watchdog probe: status=${WATCHDOG_PROBE_STATUS} candidates=[${WATCHDOG_CANDIDATES:-none}]"

# 1d-ter. Plugin-staleness predicate (REC comp 13, slice ⑥ — default
# FLIPPED 2026-10-07 to observe-and-proceed). Predicate output:
#   - fresh  ⇒ proceed (rc=0).
#   - stale  ⇒ DEFAULT (no strict, no override): journal
#     plugin_staleness_observed + PROCEED.
#   - stale  + PROMOTE_STRICT_STALENESS=1 (env) / --block-on-stale
#     (argv, opt-in): refuse exit 78 (slice-⑥ blocking restored;
#     journaled as a `refusal` event with the predicate's code).
#   - stale  + PROMOTE_STALENESS_OVERRIDE=1 (env) / --allow-stale-plugins
#     (argv, audit-continuity back-compat): journal
#     plugin_staleness_override + PROCEED.
#   - STRICT wins OVER OVERRIDE on conflict (strict = "loud failure").
#   - predicate unevaluable (no python, no module, predicate crash) ⇒
#     refuse exit 78 unless overridden (fail-closed — unknown tooling
#     is LOUD; stale pins are the steady state).
# A repo with no plugins/ passes trivially (no spurious blocks on
# plugin-less promotes). Runs BEFORE integrity so staleness is
# visible at the earliest refusal point, and BEFORE any stop/flip
# mutation.
lock_heartbeat
_log_phase_marker "entry-check"
_run_bounded_step plugin-staleness promote_plugin_staleness_check || exit 78

# 1d-quater. Config-compat ENTRY check (D-2, E2E round 1): the TARGET
# release must accept the install's config.yaml key-shape BEFORE any
# stop/flip — the demo rollback crash-looped on a refreshed config
# (pydantic extra_forbidden) AFTER the flip and halted-for-human. Same
# bounded-step wrapper + exit-78 refusal family as the staleness check;
# FAIL-CLOSED when unrunnable (D-2 mandate).
_run_bounded_step config-compat _config_compat_check "$VERSION" || exit 78
_enforce_deadline "$preflight_deadline" preflight "budget=PREFLIGHT_PHASE_BUDGET_S value=${PREFLIGHT_PHASE_BUDGET_S}"

# 1e. integrity (D-FA4.4): CURRENT (drift detection) + TARGET + manifest
# fields + no-.env invariant. Same-version re-promote verifies once.
lock_heartbeat
_log_phase_marker "plugin-staleness"
CUR_JSON="$(_run_bounded_step journal-read-current journal_read)"; CUR_READ_RC=$?
# A-4 (verifier 2026-10-30): command substitution ⇒ a step-budget breach ends
# only the subshell; the handler's row/WARN/release already happened. Without
# this arm the run continued with an EMPTY CUR_JSON (silently treating the
# journal as having no `current`) after the breach had halting semantics.
if [ "$CUR_READ_RC" -eq "$BUDGET_BREACH_RC" ]; then
    _warn "promote preflight: CURRENT-journal read halted by the step-budget breach (the breach row is already journaled) — halting"
    exit "$BUDGET_BREACH_RC"
fi
# Anchored on the QUOTED-key form (`"current":`) via _json_field_quoted
# (lib.sh:1355-1364 precedent) — defends against a future key-naming
# collision where a top-level field named e.g. "current_previous_candidate"
# would otherwise substring-match ahead of the real `"current":` field.
CUR="$(_json_field_quoted "$CUR_JSON" '"current":' 2>/dev/null)" || CUR=""
[ "$CUR" = "null" ] && CUR=""
if [ -n "$CUR" ] && [ "$CUR" != "$VERSION" ]; then
    if [ ! -L "$INSTALL_DIR/current" ]; then
        _warn "journal current='$CUR' but the current SYMLINK is missing (layout divergence — D-FA5.3 freezes mutations)"
        journal_history_append halt "promote refused: layout divergence (journal current $CUR, no symlink)"
        exit 78
    fi
    _log "integrity: verifying CURRENT release $CUR (drift detection)"
    _log_phase_marker "integrity-current"
    lock_heartbeat
    _run_bounded_step integrity-current integrity_verify "$CUR"
    iv_rc=$?
    if [ "$iv_rc" -ne 0 ]; then
        # rc 124 is unreachable here (the breach handler exits), the belt
        # arm documents that; every other non-zero is the integrity refusal.
        _warn "preflight ABORT (exit 78): CURRENT release $CUR failed integrity — the running baseline is corrupted/tampered; promote refuses to build on it"
        exit 78
    fi
fi
_log "integrity: verifying TARGET release $VERSION"
_log_phase_marker "integrity-target"
lock_heartbeat
_run_bounded_step integrity-target integrity_verify "$VERSION"
iv_rc=$?
if [ "$iv_rc" -ne 0 ]; then
    _warn "preflight ABORT (exit 78): TARGET release $VERSION failed integrity"
    exit 78
fi
_enforce_deadline "$preflight_deadline" preflight "budget=PREFLIGHT_PHASE_BUDGET_S value=${PREFLIGHT_PHASE_BUDGET_S}"
BIN_VERSION="$(manifest_field "$VERSION" binary_version)"
if [ -z "$BIN_VERSION" ]; then
    _warn "target manifest missing binary_version — refusing"
    exit 78
fi
# D-P1-9 (promote-handback-halt Phase 1) — thread the expected release
# to the lib.sh hand-back verifier through the same PLAIN-variable
# channel as PROMOTE_CEREMONY_DEADLINE_EPOCH above (never exported;
# the child scripts must not inherit it). The value is the manifest's
# binary_version — the SAME value gate_version compares post-gate
# (promote.sh:670-era site below) — and the /livez version field is the
# daemon's bare __version__ (same shape, AM-P1-4: bare == bare, NO
# v-strip needed here). Unset contexts (restart.sh / rollback.sh) read
# an empty default in lib.sh ⇒ the serving check degrades to "2xx,
# no version comparison".
PROMOTE_EXPECTED_VERSION="$BIN_VERSION"

# 2.2c (upgrade-resilience 2026-10-07) — emit the `intent_flip` journal
# event. This is the EVIDENCE the boot-sweep commit-and-continue path
# (launcher.sh:925+ flipped=true → boot_sweep_commit_and_continue branch)
# uses to prove the operator passed BOTH integrity verifications (CURRENT
# drift detection + TARGET manifest match) BEFORE any mutation. The
# event is written HERE on purpose:
#   - PRE-stop, PRE-flip (state still intact, no kernel state moved)
#   - POST-integrity (the preflight refused above on any failure)
# So the event's PRESENCE in history is the positive proof the promote
# was intentional + verified — a journal hand-edit cannot fake it
# because the operator's intentionality is the sole producer.
# The event kind `intent_flip` is the contract with the boot-sweep
# consumer (also a NEW shell kind, additive — the Python
# ALERT_KIND_BY_EVENT map is dev1's file; additive shell events
# degrade as unknown-kind observability on the Python side, which is
# safe).
# RESUME (F2-i): the intent_flip row is the boot-sweep's positive proof of
# an intentional flip. In a resume mode the FIRST run already wrote it (the
# intent_flip row precedes the txn-open by construction) — a second row
# would be a duplicate of that proof, so it is skipped.
if [ "$PROMOTE_RESUME_MODE" = "fresh" ]; then
    journal_history_append intent_flip \
        "preflight: intentional promote target $VERSION — integrity verified (CURRENT drift-check + TARGET manifest match); operator-initiated" \
        || _warn "intent_flip journal event append FAILED (best-effort; boot-sweep commit-and-continue path will see no evidence and fall to the conservative halt gates)"
else
    _log "resume: the intent_flip row is NOT re-written (the first run already recorded the intentional flip — the boot-sweep's positive proof stands)"
fi

# 1f. open the transaction (D4)
_log_phase_marker "txn-open"
lock_heartbeat
if [ "$PROMOTE_RESUME_MODE" = "fresh" ]; then
    if ! journal_open_txn "promote" "$VERSION"; then
        _warn "cannot open journal txn (an in_flight survived adoption?) — pipeline-busy"
        exit 78
    fi
else
    # RESUME (F2-i): re-stake the EXISTING txn — the owner + the heartbeat
    # move to THIS shell; every other field (including the Wave-3 capture)
    # is preserved byte-for-byte. A re-stake failure is a hard stop: a
    # resumed ceremony MUST own the txn it resumes (otherwise the sweep
    # could reclaim it under the resumed ceremony's feet).
    if ! journal_resume_txn; then
        _warn "cannot re-stake the open txn for the resume — halting (the resumed ceremony must own the txn it resumes)"
        journal_history_append halt "promote refused: the resume could not re-stake the open txn for $VERSION (journal_resume_txn failed) — no stop, no flip" || true
        lock_release 2>/dev/null || true
        exit 78
    fi
    _log "resume: the open txn for $VERSION is re-staked by this executor (owner + heartbeat refreshed; the recorded capture is preserved)"
fi
# MINOR-4b: on the live lane, stamp the operator's F2 attestation ON the
# open txn (f2_verified_closed:true + timestamp + optional operator note
# from F2_VERIFIED_NOTE) — auditable at the enforcement point; the field
# rides the txn's window into the journal record. Additive fields only —
# existing readers parse named fields and ignore extras (D4 splice
# discipline). Demo/sandbox lanes stamp nothing (the flag is live-only).
#
# Outcome C: --operator-attested is the ALTERNATIVE attestation. Its stamp
# carries operator_attested:true / operator_attested_at /
# f2_verified_closed:false + the provenance block (the SIBLING contract's
# journal_mark_operator_attested) — the F2 lane is NEVER claimed closed by
# this branch. PROVENANCE_JSON is the compact provenance object the helper
# records; it ALSO rides the 8a commit row (3rd arg) so the operator's
# provenance survives the txn close. It is "" on every non-operator lane
# (the commit row stays byte-identical there).
PROVENANCE_JSON=""
PROVENANCE_ROW_JSON=""
if [ "$UP_TARGET" = "live" ] && [ "$F2_VERIFIED_CLOSED" = "1" ]; then
    journal_mark_f2_verified || journal_fail_loud "preflight: journal_mark_f2_verified (F2 attestation record)"
elif [ "$UP_TARGET" = "live" ] && [ "$OPERATOR_ATTESTED" = "1" ]; then
    # The displaced version = the PRE-TXN journal current (promote.sh's
    # CURRENT-journal read, taken before journal_open_txn). OLD_CUR /
    # CAPTURED_PREVIOUS are read LATER (flip-prep), so they are NOT
    # available at this site; an empty CUR (virgin install) is passed as ""
    # and the helper marks the field unavailable.
    # FAIL-CLOSED BEFORE THE STOP: a provenance capture that cannot produce
    # the required fields (uid/argv/ts) aborts the ceremony — no stop, no
    # flip, and the txn is closed by journal_fail_loud's exit discipline.
    # argv form = the slot-1 contract's exact shape (${args[@]+"${args[@]}"}
    # — set -u robust even for an empty argv slice).
    PROVENANCE_JSON="$(_provenance_build "$0" "$VERSION" "${CUR:-}" "forward" -- ${args[@]+"${args[@]}"})" \
        || journal_fail_loud "preflight: provenance capture (required field unavailable — uid/argv/ts) — no stop, no flip"
    # TWO forms of the SAME block (slot-1 contract, mirrors rollback.sh):
    #   - the TXN stamp takes the RAW object — journal_mark_operator_attested
    #     nests it itself ("provenance":{…});
    #   - the 8a HISTORY row takes the block NESTED under `provenance`:
    #     journal_splice.py's append-history REFUSES extra-fields that set the
    #     reserved keys ts/event/detail/tag/version/release, and
    #     _provenance_build emits a TOP-LEVEL `ts` — a raw object there is
    #     refused, i.e. a loud journal_fail_loud AFTER the flip.
    PROVENANCE_ROW_JSON="{\"provenance\":$PROVENANCE_JSON}"
    journal_mark_operator_attested "$PROVENANCE_JSON" || journal_fail_loud "preflight: journal_mark_operator_attested (operator attestation record)"
fi
# P1 §5: stamp supervision=<state> / unit=<name|null> ADDITIVELY on the
# open txn (D4 splice discipline — additive-only textual splice; existing
# readers parse named fields and ignore extras). Advisory: a stamp failure
# never aborts the promote.
journal_mark_supervision || _warn "supervision txn stamp failed (advisory — continuing)"
PROMOTE_START="$(_now_epoch)"
_log "txn open: promote target=$VERSION pid=$$ (outer window $((SWEEP_STALE_S))s from txn start)"

# RESUME (F2-i / AC-CER-1): the capture is taken ONCE per txn. In the
# gates-only resume the flip ALREADY happened — re-capturing would read
# the symlink's NEW target and corrupt the rollback chain's R0 rung (the
# capture would equal the txn target ⇒ capture_invalid downstream). The
# RECORDED capture is re-read instead; in the flip-prep resume the capture
# is re-taken (the symlink still points at the pre-flip release ⇒ the value
# is identical ⇒ the write is idempotent).
PROMOTE_CAPTURE_MODE="take"
if [ "$PROMOTE_RESUME_MODE" = "gates-only" ]; then
    PROMOTE_CAPTURE_MODE="skip"
    _RESUME_INF="$(_json_sub "$(journal_read 2>/dev/null || printf '{}')" in_flight 2>/dev/null)" || _RESUME_INF=""
    CAPTURED_PREVIOUS="$(_json_field "$_RESUME_INF" captured_previous 2>/dev/null)" || CAPTURED_PREVIOUS=""
    [ "$CAPTURED_PREVIOUS" = "null" ] && CAPTURED_PREVIOUS=""
    _log "resume (gates-only): the RECORDED capture is re-read (captured_previous='${CAPTURED_PREVIOUS:-none}') — the symlink is NOT re-captured (the flip already happened)"
fi
if [ "$PROMOTE_CAPTURE_MODE" = "take" ]; then
# ═══════════ 2.1d FILESYSTEM CAPTURE (D5 — self-service-promote Wave 3) ════
# The HARD PRECONDITION for every rollback-target resolution downstream
# (§2.5 write-ordering): `readlink "$INSTALL_DIR/current"` HERE — after
# txn-open, BEFORE the stop/flip — persisted as in_flight.captured_previous
# (the additive field; LD-5's transactional source of truth, rung R0).
# This closes the C-4 wrong-rollback class: journal.current lags the
# symlink across the whole open-txn window (the 13-writer census — none
# at flip time), so OLD_CUR/PREV/8b derived from journal fields are the
# STALE class; the capture is the filesystem truth.
#
# FLIP-PREP-FRAME NOTE (disclosed divergence, Wave 3): the published R0
# predicate's conjuncts `≠ txn target` and `≠ the live symlink target`
# are RESOLUTION-time predicates — evaluated by _rollback_target_resolve
# at 8b/sweep/adopt time where the symlink points at the flipped target.
# At flip-prep the capture IS the live symlink target BY CONSTRUCTION
# (and the F6 re-read below REQUIRES that identity), so evaluating them
# here would halt every promote. Flip-prep validates the STRUCTURAL
# conjuncts (non-empty when a symlink exists ∧ releases/<v> exists) and
# re-runs the M4/M5 guards on the captured target (MINOR-7).
CAPTURED_PREVIOUS="$(readlink "$INSTALL_DIR/current" 2>/dev/null)" || CAPTURED_PREVIOUS=""
case "$CAPTURED_PREVIOUS" in releases/*) CAPTURED_PREVIOUS="${CAPTURED_PREVIOUS#releases/}" ;; esac
if [ -n "$CAPTURED_PREVIOUS" ]; then
    # structural validation — each conjunct failing LOUD (halt, NO flip,
    # exit 78, txn OPEN: the sweep clears the stale pre-flip txn)
    if [ ! -d "$REL/$CAPTURED_PREVIOUS" ]; then
        _warn "capture_invalid: readlink current -> '$CAPTURED_PREVIOUS' but releases/$CAPTURED_PREVIOUS does not exist — halting BEFORE any stop/flip (txn left open for the sweep's pre-flip clear)"
        journal_history_append halt "promote refused pre-flip: captured_previous '$CAPTURED_PREVIOUS' has no releases/ dir (capture_invalid — structural) — no stop, no flip, txn left open" || true
        lock_release
        exit 78
    fi
    # MINOR-7 — the in-ceremony twin of the arm-time rollback-target
    # invariant (LD-3): re-run the M4 quarantine + ADR-005 M5
    # rollback_safe guards ON THE CAPTURED TARGET, in the family order
    # (M4 quarantine → dir exists (above) → M5 rollback_safe).
    if journal_is_quarantined "$CAPTURED_PREVIOUS"; then
        _warn "capture_invalid: captured_previous '$CAPTURED_PREVIOUS' is QUARANTINED (known-bad — M4) — a ceremony that could only roll back onto a known-bad release never starts; halting BEFORE any stop/flip (txn left open)"
        journal_history_append halt "promote refused pre-flip: captured_previous '$CAPTURED_PREVIOUS' is QUARANTINED (M4) — no stop, no flip, txn left open" || true
        lock_release
        exit 78
    fi
    CAPTURED_SAFE="$(manifest_field "$CAPTURED_PREVIOUS" rollback_safe 2>/dev/null)"
    if [ "$CAPTURED_SAFE" != "true" ]; then
        _warn "capture_invalid: captured_previous '$CAPTURED_PREVIOUS' is NOT rollback_safe (${CAPTURED_SAFE:-missing manifest}) — the would-be rollback target fails ADR-005 M5 (LD-3: a ceremony that could not roll back safely never starts); halting BEFORE any stop/flip (txn left open)"
        journal_history_append halt "promote refused pre-flip: captured_previous '$CAPTURED_PREVIOUS' rollback_safe=${CAPTURED_SAFE:-missing} (D-FA4.5/LD-3) — no stop, no flip, txn left open" || true
        lock_release
        exit 78
    fi
    # cross-check vs journal.current (adjudicated §2.5: divergence is the
    # NORMAL post-halt state — JOURNALED, CONTINUE; the symlink is truth,
    # the capture is validated strictly; a valid capture RESOLVES over the
    # stale-field disagreement downstream)
    if [ -n "$CUR" ] && [ "$CUR" != "$CAPTURED_PREVIOUS" ]; then
        journal_history_append capture_divergence "flip-prep: journal.current='$CUR' ≠ filesystem capture='$CAPTURED_PREVIOUS' (journal lags the symlink — the normal post-halt state); the symlink is truth, continuing" || true
        _log "capture divergence: journal.current='$CUR' ≠ capture='$CAPTURED_PREVIOUS' (journaled; the symlink is truth)"
    fi
fi
# persist (CHECKED — failure ⇒ halt, NO flip, exit 78, txn OPEN). '' (no
# current symlink — fresh install) persists JSON null = the documented
# ABSENT capture (old-format-equivalent fall-through downstream).
if ! journal_mark_captured_previous "$CAPTURED_PREVIOUS"; then
    _warn "cannot persist in_flight.captured_previous — halting BEFORE any stop/flip (txn left open for the sweep's pre-flip clear)"
    journal_history_append halt "promote refused pre-flip: captured_previous persist FAILED (checked write) — no stop, no flip, txn left open" || true
    lock_release
    exit 78
fi
# F6 integrity — re-read the symlink: it must not have moved between the
# capture and the persist (the pipeline lock makes this near-impossible;
# the re-read makes it IMPOSSIBLE to miss).
CAPTURED_RECHECK="$(readlink "$INSTALL_DIR/current" 2>/dev/null)" || CAPTURED_RECHECK=""
case "$CAPTURED_RECHECK" in releases/*) CAPTURED_RECHECK="${CAPTURED_RECHECK#releases/}" ;; esac
if [ "$CAPTURED_RECHECK" != "$CAPTURED_PREVIOUS" ]; then
    _warn "capture_invalid: the current symlink MOVED between capture ('$CAPTURED_PREVIOUS') and persist ('$CAPTURED_RECHECK') — halting BEFORE any stop/flip (txn left open)"
    journal_history_append halt "promote refused pre-flip: the current symlink moved between capture ('$CAPTURED_PREVIOUS') and persist ('$CAPTURED_RECHECK') (F6 integrity) — no stop, no flip, txn left open" || true
    lock_release
    exit 78
fi
_log "flip-prep capture: captured_previous='${CAPTURED_PREVIOUS:-<none>}' (journal.current='${CUR:-<none>}'; OLD_CUR='${OLD_CUR:-<unset>}')"
fi   # end PROMOTE_CAPTURE_MODE=take (the gates-only resume skips the capture)

# ═══════════ 1.9d WATCHDOG HOLD — P0.5 + P1 (D2, design §2.3) ════════════
# P0.5: mint the RESTORE TRANSIENT FIRST (a hold without a restore path is
# the "watchdog permanently disabled" failure class — a mint failure means
# NO hold, never a hold-without-a-way-back).
# P1: HOLD the candidate timer(s) — `systemctl stop`, NEVER `disable` (an
# ENABLED timer is re-armed by systemd at boot ⇒ the reboot path stays
# covered). The hold is taken AFTER the dual-fight check (the preflight's
# supervision_preflight + the stop site's own re-check) and BEFORE the
# stop: the window the watchdog must not fire into is exactly the
# stop→verified window.
#
# The restore path cannot be armed ⇒ NO HOLD + a LOUD `watchdog_hold_unavailable`
# (the ceremony degrades to containment (c) — the version fast-fail + the
# bounded repair — disclosed, never silent).
lock_heartbeat
_log_phase_marker "watchdog-hold"
if [ "$PROMOTE_RESUME_MODE" = "gates-only" ]; then
    _log "resume (gates-only): NO watchdog hold — the ceremony stops nothing (the daemon is already up; there is no stop→verified window to protect)"
elif [ "${WATCHDOG_HOLD_ENABLED:-1}" != "1" ]; then
    _warn "watchdog hold DISABLED (WATCHDOG_HOLD_ENABLED=0) — the ceremony runs WITHOUT the watchdog prevention; containment (c) is the only defence (disclosed, never silent)"
    journal_history_append watchdog_hold_unavailable "watchdog hold unavailable: the hold is disabled by configuration (WATCHDOG_HOLD_ENABLED=0) — no timer is held; containment (c) is the only defence" || true
elif [ -z "${WATCHDOG_CANDIDATES:-}" ]; then
    _log "watchdog hold: no candidate timer — nothing to hold"
elif ! _watchdog_rt_arm "${lock_run_id:-run-$$}"; then
    _warn "watchdog hold UNAVAILABLE — the restore transient could not be armed, so NO timer is held (degrading to containment (c): the version fast-fail + the bounded repair)"
    journal_history_append watchdog_hold_unavailable "watchdog hold unavailable: the restore transient could not be armed — NO timer is held (a hold without a restore path is the permanently-disabled-watchdog class); containment (c) is the only defence" || true
elif ! _watchdog_hold_apply "${lock_run_id:-run-$$}"; then
    _warn "watchdog hold could not be applied — the ceremony continues without the prevention (containment (c) is the only defence)"
else
    _log "watchdog hold: [${WATCHDOG_HELD_TIMERS}] held for the stop→verified window (the restore transient ${WATCHDOG_RT_UNIT} is armed)"
fi

# ═══════════════════════════ 2. STOP (D6) ══════════════════════════════════
# P2 (ownership-mode commission 2026-09-29): stop_via_stop_script now
# re-runs the DUAL_FIGHT check pre-stop (refuses exit 78 before any stop
# action) and, when the P1 classification says UNIT_MANAGED with a
# resolvable unit, routes the stop through `systemctl stop <unit>` +
# UNIT-STATE polling (b″ fix) — see stop_via_stop_script in lib.sh.
# Script/scope-survivor shapes keep the SIGTERM-bounded path unchanged.
# RESUME (F2-i / AC-CER-1): the gates-only resume NEVER stops the daemon
# (no stop, no swap, no flip — and NO restart-from-arm path).
lock_heartbeat
if _promote_resume_mutation_ok; then
if ! stop_via_stop_script; then
    # B4 policy (leave-txn-open, applied at all four abort sites): the txn
    # stays OPEN so the sweep self-recovers. `current` still points at the
    # last-known-good release, so the next launcher start boots LKG, and
    # the sweep clears the stale pre-flip txn at that same start. The dark
    # window is bounded, not instant: watchdog-watcher is NOTIFY-ONLY
    # (launchd hands off after its exit-0; it never restarts anything), so
    # recovery rides the watcher notify (~600-900s) and then the next
    # operator/launchd start of the launcher. Closing the txn here would
    # tell the sweep "nothing happened" while the env may be dark. We do
    # NOT restart via launcher either: a FAILED stop leaves daemon liveness
    # unknown — a blind boot could double-boot onto a still-running daemon.
    _warn "stop-ensemble.sh FAILED — daemon state UNKNOWN (may be down); aborting promote BEFORE any flip (current untouched at last-known-good; txn left open for sweep recovery)"
    journal_history_append halt "promote aborted pre-flip: stop failed for $VERSION — txn left open for sweep recovery (current untouched at LKG)"
    exit 1
fi
else
    _log "resume (gates-only): the daemon stop is SKIPPED (the flip already happened; the gates run against the running daemon)"
fi
# P3 / decision (d) — phase boundary (post-stop, pre-launcher-swap)
_enforce_deadline "$promote_deadline" stop

# ═══════════════════ 3. LAUNCHER SWAP (stopped window) ═════════════════════
# RESUME (F2-i / AC-CER-1): the gates-only resume never swaps the launcher
# (the swap is part of the flip-prep, which the resume does NOT re-run).
if _promote_resume_mutation_ok; then
launcher_swap "$VERSION" || {
    # B4 leave-txn-open: env is DARK here (stop succeeded) and current is
    # untouched at LKG — the next launcher start boots LKG; the sweep then
    # clears this stale pre-flip txn. Never close the txn on a post-stop
    # abort: in_flight:null makes the sweep a no-op → env stays dark until
    # a human intervenes.
    _warn "launcher swap failed — aborting promote BEFORE any flip (current untouched at last-known-good; txn left open for sweep recovery)"
    journal_history_append halt "promote aborted pre-flip: launcher swap failed for $VERSION — txn left open for sweep recovery"
    exit 1
}
else
    _log "resume (gates-only): the launcher swap is SKIPPED (the flip already happened)"
fi
# P3 / decision (d) — phase boundary (post-launcher-swap, pre-flip)
_enforce_deadline "$promote_deadline" launcher_swap

# C3 (council 2026-10-12): OLD_CUR — the version THIS run is about to
# displace — is captured here at flip-prep, UNCONDITIONALLY, before
# ANY branch that can read it. The prior shape assigned OLD_CUR only
# inside the 8a commit-success block, so the 8b gate-failure path read
# it under set -u → EVERY gate failure crashed "unbound variable"
# (exit 1) BEFORE halt/quarantine/repoint — in-ceremony auto-rollback
# was dead and the daemon served the unverified version until the
# next-boot sweep. Live-confirmed (12a/12b/12d exit 1 ≠ 78).
OLD_CUR="$CUR"

# ═══════════════════════════ 4. ATOMIC FLIP ════════════════════════════════
# RESUME (F2-i / AC-CER-1): the gates-only resume NEVER flips again — a
# second atomic_flip would be the double-flip the design forbids.
if _promote_resume_mutation_ok; then
if ! atomic_flip "$VERSION"; then
    # B4 leave-txn-open (same policy): current untouched at LKG; the next
    # launcher start boots it and the sweep DISPOSITIONS this stale
    # pre-flip txn (promote-handback-halt Phase 2: the sweep's disposition
    # for a stale PRE-FLIP txn is still the clear — the flip never
    # happened — but the owner-liveness conjunct applies, so a txn whose
    # owner is still alive is LEFT OPEN rather than cleared).
    _warn "ATOMIC FLIP FAILED — current untouched; aborting (txn left open — the sweep dispositions it at the next launcher start, which boots the untouched current = LKG)"
    journal_history_append halt "promote aborted: flip failed for $VERSION (current untouched) — txn left open for sweep disposition"
    exit 1
fi
else
    _log "resume (gates-only): the atomic flip is SKIPPED (the txn is already flipped — a second flip would be a double-flip)"
fi
# P3 / decision (d) — phase boundary (post-flip, pre-restart). Daemon is
# now DOWN; breach here leaves daemon-state=stopped (C-10b).
_enforce_deadline "$promote_deadline" flip

# ═══════════════════════════ 5. FLIPPED MARKER ═════════════════════════════
# RESUME (F2-i / AC-CER-1): the gates-only resume does NOT re-mark the flip
# (the txn is already flipped=true) and does NOT re-write the pending
# verdict row (the first run wrote it — the disposition is still pending
# until the gates pass, and the ceremony is about to decide it).
if _promote_resume_mutation_ok; then
    journal_mark_flipped || { _warn "cannot mark flipped — halting for human (sweep will find the txn)"; exit 1; }
    lock_heartbeat

    # ── D5/G (self-service-promote Wave 3): the LD-1 PENDING-VERDICT row ───
    # VERDICT semantics (§7.1(a), BINDING): the flip itself NEVER fires the 8a
    # bookkeeping — no journal_set_current / set_previous / close_txn before a
    # GREEN disposition. The row states the disposition is PENDING and the
    # async window's BOUND (launcher-restart cadence + SWEEP_DEFER_CEILING);
    # the async rollback trigger stays the closer's bar (version + readyz
    # composite + soak — AC-D6-12's bar, never weaker); a slow-but-green boot
    # consumes NO credit; a post-8a rollback is MANUAL (rollback.sh --to).
    # §7.1(f): the Emperor-facing verdict NEVER reads "committed" before
    # green — this row reads "flipped — disposition pending", never
    # "committed". §7.1(e) kill-switch: the async disposition's switch is the
    # EXISTING SWEEP_SERVING_GREEN_ENABLED family (add-only, untouched).
    journal_history_append flip_pending_verdict \
        "flipped — disposition pending (target $VERSION; captured_previous=${CAPTURED_PREVIOUS:-none}; async window bounded by launcher-restart cadence + SWEEP_DEFER_CEILING=${SWEEP_DEFER_CEILING:-3}; disposition = in-ceremony gates first, then the closer's bar: version + readyz composite + soak; credits: slow-green = none, async-discovered bad flip = tierB, post-8a rollback = MANUAL)" \
        || _warn "flip_pending_verdict journal append FAILED (best-effort; the closer path remains reachable via the open flipped txn)"
else
    _log "resume (gates-only): the flipped marker + the pending-verdict row are NOT re-written (the first run owns them)"
fi

# ═════════════ 6. RESTART — supervision-aware hand-back (P3) ═════════════════
# The executor's P1 classification — consumed from the stop-site globals
# (SUPERVISION_* set while the daemon still ran; never re-derived here,
# the daemon is down) — selects the hand-back mode: UNIT_MANAGED → unit
# hand-back (NO nohup fallback — Amendment #1: a fallback re-creates the
# survivor lineage; systemd brings up the flipped release); SCOPE_SURVIVOR
# + unit → same unit hand-back + the scope→unit self-heal journal event;
# script shapes → today's nohup / comp7 paths. A unit hand-back failure
# is NEVER a false success: halt journal event + B4 leave-txn-open (the
# txn is flipped:true here — the next launcher start sweep-ROLLS-BACK to
# previous; the halt event alerts the human).
# RESUME (F2-i / AC-CER-1): the gates-only resume performs NO hand-back —
# there is NO restart-from-arm path (the daemon is already up; the gates
# run against it).
if _promote_resume_mutation_ok; then
if ! restart_via_launcher; then
    _warn "unit hand-back FAILED — halting promote (txn left open for sweep recovery; NO nohup fallback, never a false success)"
    # Fix #4 (ENSEMBLE-32 repair lane; incident §5.2): the halt detail
    # carries the CAPTURED hand-back error — read through
    # _handback_last_error_text (MAJOR #1, review round 2: the resolver
    # branch's diagnosis lives in the $$-keyed HANDBACK_ERROR_FILE because
    # the resolver runs inside the caller's $() — a bare variable read
    # degraded to "none captured" on the exact incident path).
    HB_ERR="$(_handback_last_error_text)"
    # D6-(iv) / AC-D6-6 (2026-11-19): the VERIFIER-PATH reason — the
    # attribution refusal detail, the observed /livez version, or the
    # house-classifier class — rides its OWN channel. HB_ERR stays the
    # LAUNCHD RESOLVER's diagnosis and is left byte-unchanged (the
    # systemd path never writes it — C-9: its "none captured" is an
    # UNWRITTEN channel, not a missing capture). The verifier reason is
    # the SAME information the launchd channel would have carried on
    # Darwin; the halt row below takes it when the launchd channel is
    # empty ⇒ on the systemd path the row NEVER reads "none captured".
    HB_VERIFY_REASON="$(_handback_verify_reason_text)"
    # Warning #1 (review round 3): consume-then-clear — the diagnosis is
    # now in HB_ERR; the $$-keyed side channel must not outlive this
    # halt (rm-after-read, never a cross-pid delete; the name embeds
    # this process id by construction).
    rm -f "${HANDBACK_ERROR_FILE:-}" 2>/dev/null || true
    rm -f "${HANDBACK_VERIFY_REASON_FILE:-}" 2>/dev/null || true
    # hbk-err inode-churn fix (2026-11-22): the ELAPSED channel was cleaned
    # by NOBODY here — it is the one side-channel with no rm in any ceremony
    # script — so a ceremony that did not reach the hand-back leaked it.
    # Same consume-then-clear discipline (the name embeds this process id).
    rm -f "${HANDBACK_VERIFY_ELAPSED_FILE:-}" 2>/dev/null || true
    HB_ERR="${HB_ERR:-$HB_VERIFY_REASON}"
    journal_history_append halt "promote aborted post-flip: unit hand-back failed for $VERSION — halt-for-human, txn left open for sweep recovery (declared=${SUPERVISION_MODE:-?} verified=${SUPERVISION_STATE:-?} unit=${SUPERVISION_UNIT:-?}; no nohup fallback — Amendment #1; hand-back error: ${HB_ERR:-none captured})" \
                              || true   # history is advisory; the open txn IS the B4 contract
    exit 1
fi
else
    _log "resume (gates-only): the unit hand-back is SKIPPED (no restart-from-arm path — the daemon stays up and the gates run against it)"
fi
# P3 / decision (d) — phase boundary (post-restart, pre-gate). Daemon is
# now up (per restart_via_launcher success); breach here leaves
# daemon-state=handed-back (C-10b). The boot-grace window is ACTIVE
# (started inside restart_via_launcher, D-P3.7) — the livez/readyz probes
# in the gate below ride it.
_enforce_deadline "$promote_deadline" restart

# ── D2a supervised FLIP verification (launchd; provenance → pid → version) ──
# Order pin: the supervisor's fresh job must be IDENTIFIED before its version
# is trusted. (1) PROVENANCE: the port holder must be INSTALL_DIR-anchored (the
# _supervision_owned_pids ownership ladder IS the identity check — there is no
# separate "provenance" mechanism). (2) pid ≠ pre-stop pid: the launchd job
# must have produced a NEW daemon, never the pre-stop one. Bounded wait (the
# supervisor-boot path has no _boot_grace_start window — that helper runs only
# on the nohup hand-back). Any failure sets gate_fail_reason (routes to 8b).
# F1 (review round 1): the initializer lives HERE, ABOVE the verify writers —
# the verify verdict (provenance / pid==pre-stop) must SURVIVE into the health
# gate and the 8b readers. The old unconditional `gate_fail_reason=""` sat at
# the HEALTH-GATE banner three lines below the writers (an
# insert-above-stale-initializer inherited from base 83cd98a11) and silently
# made this verify block LOG-ONLY; the livez arm is now empty-guarded like its
# readyz/version/soak siblings, so a verify failure is never overwritten by a
# later green probe either.
gate_fail_reason=""
if [ "${SUPERVISION_STATE:-}" = "LAUNCHD_MANAGED" ]; then
    _post_pid="" _post_deadline=$(( $(_now_epoch) + LIVEZ_BUDGET_S ))
    while [ "$(_now_epoch)" -lt "$_post_deadline" ]; do
        _post_pid="$(_supervision_owned_pids 2>/dev/null | head -1)"
        [ -n "$_post_pid" ] && break
        sleep 1
    done
    if [ -z "$_post_pid" ]; then
        gate_fail_reason="launchd verify: no INSTALL_DIR-anchored daemon pid after bootstrap (provenance failed — the job did not start an owned process)"
        _warn "$gate_fail_reason"
    elif [ -n "${SUPERVISION_PRESTOP_MAINPID:-}" ] && [ "$_post_pid" = "$SUPERVISION_PRESTOP_MAINPID" ]; then
        gate_fail_reason="launchd verify: post-bootstrap pid $_post_pid EQUALS the pre-stop pid ${SUPERVISION_PRESTOP_MAINPID} — the supervisor did not start a NEW daemon"
        _warn "$gate_fail_reason"
    # Fix #2-ii (ENSEMBLE-32 repair lane; incident 2026-11-14 §3.1): an
    # owned pid that is NEW is still not proof of SERVICE — a
    # crash-looping launcher satisfies "any new pid ≠ prestop mainpid"
    # while NOTHING serves the port. The flip-verify therefore requires
    # the port-holder census: at least one LISTEN holder on $PORT, and
    # every holder inside the owned-pid set (the serving pid must be
    # THIS install's process — the flip is verified on the SERVING
    # process, not on a respawn). Fail-closed: any miss routes to 8b
    # (auto-rollback) via gate_fail_reason, never warn-and-pass.
    else
        # D-1 (E2E round 1 🔴; demo promote 2026-11-15): the census moved
        # into _flip_verify_port_attribution (lib.sh) — BOUNDED
        # LISTEN-GRACE polling instead of the single unbuffered census
        # that false-fired on a healthy migration-heavy boot (~15-20s
        # boot-to-listen) and killed the daemon mid-flight. Grace covers
        # ONLY the no-listener-yet condition: a foreign holder fails
        # IMMEDIATELY, budget exhaustion still issues the crash-shape
        # verdict, and a census-tool failure takes the degraded
        # pid-provenance arm (rc 2 — no grace can heal a broken lsof).
        _flip_verify_port_attribution "$_post_pid"
        _fv_rc=$?   # captured AT the call — `if !` would erase the rc distinctions
        if [ "$_fv_rc" -eq 1 ]; then
            gate_fail_reason="$_FLIP_VERIFY_REASON"
            _warn "$gate_fail_reason"
        elif [ "$_fv_rc" -eq 2 ]; then
            _warn "launchd verify: port-holder census unavailable (no lsof / lsof errored) — serving attribution SKIPPED for the flip-verify (pid provenance only; NOT a pass evidence)"
            _log "launchd verify: provenance OK (owned pid $_post_pid${SUPERVISION_PRESTOP_MAINPID:+, pre-stop was $SUPERVISION_PRESTOP_MAINPID}) — proceeding to version gate"
        else
            _log "launchd verify: provenance OK (owned pid $_post_pid${SUPERVISION_PRESTOP_MAINPID:+, pre-stop was $SUPERVISION_PRESTOP_MAINPID}; port ${PORT} holder(s) owned) — proceeding to version gate"
        fi
    fi
fi

# ═══════════════════════════ 7. HEALTH GATE (D2) ═══════════════════════════
# (F1: the gate_fail_reason initializer moved ABOVE the launchd verify block
# — a verify failure now flows into these probes as a pre-set reason and the
# empty guards below skip every subsequent probe for it.)

# P3 / decision (d) — phase boundary (pre-livez). The boot-grace
# window is ACTIVE; the livez probe rides it. The deadline check
# here is the per-phase-decomposition entry to the gate section.
_enforce_deadline "$promote_deadline" livez

# F1: the livez arm is empty-guarded exactly like its readyz/version/soak
# siblings — it was the only unguarded writer, so a verify-set reason could
# be overwritten by a green livez probe (and the wipe above made the whole
# verify block log-only). The OUTER [ -z ] wrap skips the whole arm — probe
# AND failure branch — when a reason is already set (a bare
# `[ -z ] && probe` guard would still fall into the else and OVERWRITE the
# preserved verify reason with '/livez unreachable').
if [ -z "$gate_fail_reason" ]; then
    if LIVEZ_JSON="$(gate_livez)"; then
        _log "livez OK:"; _logv "$LIVEZ_JSON"
    else
        gate_fail_reason="/livez unreachable >${LIVEZ_BUDGET_S}s"
    fi
fi

# P3 / decision (d) — phase boundary (pre-readyz)
_enforce_deadline "$promote_deadline" readyz
if [ -z "$gate_fail_reason" ] && READYZ_JSON="$(gate_readyz)"; then
    _log "readyz OK:"; _logv "$READYZ_JSON"
    # M7 (commission v0.16.6 component 2, interface contract): /readyz MAY
    # carry an optional advisory field `detail.inflight_turns` (int,
    # RUNNING tasks with fresh heartbeats — NESTED under `detail`, NOT
    # top-level; the producer emits it inside the `detail` object, see
    # daemon/services/readiness.py:225-230). When present and > 0,
    # print a non-blocking INFO note — busy-daemon promote is LEGAL
    # under the new amnesty (operator awareness only; this is a
    # deliberate departure from the pre-v0.16 era where a busy gate
    # was a fail).
    #
    # POSITION-INDEPENDENT EXTRACTION: scope by the `detail` key first
    # (via _json_sub — a depth-counting balanced-brace parser that finds
    # the FIRST occurrence of `"detail"` and extracts the `{...}` body),
    # THEN extract `inflight_turns` from that body. A top-level regex
    # would silently match by accident of position (e.g. the JSON
    # already has a top-level `"reasons"` key; future fields could
    # collide). The nested-only path is the producer's contract; the
    # flat-top-level path was rejected in Dev A's review and would
    # also break against the `reasons` alias duplicate at both levels.
    #
    # TOLERATE all of:
    #   - field absent (older daemon / base build; `detail` key missing)
    #   - field present but null (Python twin emits None → JSON null)
    #   - field present but non-integer (defensive parse — the producer
    #     is a Python int but a future proxy or stub might write garbage)
    #   - field = 0 (silent — no note; promote is a normal exit)
    #   - /readyz unreachable (READY gate fails FIRST, rc 1 → no note)
    # Degrade gracefully via _json_sub + _json_field; no jq dependency
    # (the repo's shell toolchain has none). The note is informational;
    # the gate result above is the only thing that matters for promotion.
    if [ -n "$READYZ_JSON" ]; then
        DETAIL_JSON="$(_json_sub "$READYZ_JSON" detail 2>/dev/null)" || DETAIL_JSON=""
        if [ -n "$DETAIL_JSON" ]; then
            INFLIGHT="$(_json_field "$DETAIL_JSON" inflight_turns 2>/dev/null)" \
                || INFLIGHT=""
            case "$INFLIGHT" in
                ""|null) ;;   # absent or null — older daemon, silent
                *[!0-9]*) _logv "readyz advisory: detail.inflight_turns present but non-numeric ($INFLIGHT) — ignored (defensive)";;
                0) ;;         # present but no in-flight turns, silent
                *)
                    _log "readyz advisory: detail.inflight_turns=$INFLIGHT (busy daemon — promote is legal under v0.16.6 amnesty; operator awareness only)"
                    ;;
            esac
        fi
    fi
elif [ -z "$gate_fail_reason" ]; then
    gate_fail_reason="/readyz unreachable >${READYZ_BUDGET_S}s"
fi

# P3 / decision (d) — phase boundary (pre-version)
_enforce_deadline "$promote_deadline" version
if [ -z "$gate_fail_reason" ]; then
    gate_version "$BIN_VERSION" || gate_fail_reason="version verify mismatch"
fi

# P3 / decision (d) / D-P3.5 — thread ceremony_remaining_s to
# gate_soak so the adaptive cap shrinks against the remaining
# budget (the "-60" preserves a 60s audit tail for commit bookkeeping
# + retention_evict + lock_release).
_enforce_deadline "$promote_deadline" soak
if [ -z "$gate_fail_reason" ]; then
    lock_heartbeat
    ceremony_remaining_s="$(_effective_ceremony_remaining_s "$promote_deadline")"
    gate_soak "$SOAK_S" "$BIN_VERSION" "$ceremony_remaining_s" || gate_fail_reason="soak failure"
fi

# ═════════════════ 8a. COMMIT — or 8b. AUTO-ROLLBACK (T5) ══════════════════
# P3 / decision (d) — phase boundary (pre-commit). Breach here
# leaves daemon-state=handed-back (C-10b); the txn is flipped:true
# so a halt routes to the sweep-rollback path on the next launcher
# start (the existing B4 leave-txn-open contract).
_enforce_deadline "$promote_deadline" commit
# ── D5/MINOR-10 (self-service-promote Wave 3): the closer-vs-executor
# commit-race guard — a second commit arriving on an ALREADY-CLOSED txn
# is a journaled `already_closed` no-op, never a second bookkeeping
# pass. Reachable when the daemon-side closer commit-closed a halted
# txn (B4 left it OPEN; the closer is the ONLY mechanism that has ever
# completed a real flip rescue — C-2) and this shell was later revived.
COMMIT_JSON="$(journal_read 2>/dev/null)" || COMMIT_JSON=""
COMMIT_INF="$(_json_sub "$COMMIT_JSON" in_flight 2>/dev/null)" || COMMIT_INF=""
case "$COMMIT_INF" in
    ''|null)
        journal_history_append already_closed "commit fork: in_flight is already null (the daemon-side closer completed the bookkeeping) — executor no-op, no second bookkeeping pass" || true
        _log "COMMIT FORK: txn already closed (closer won the race) — no-op, exiting clean"
        lock_release
        exit 0
        ;;
esac
COMMIT_INF_TARGET="$(_json_field "$COMMIT_INF" target 2>/dev/null)" || COMMIT_INF_TARGET=""
if [ -n "$COMMIT_INF_TARGET" ] && [ "$COMMIT_INF_TARGET" != "$VERSION" ]; then
    journal_history_append already_closed "commit fork: in_flight.target='$COMMIT_INF_TARGET' ≠ this run's '$VERSION' (a foreign txn owns the journal) — executor no-op" || true
    _warn "COMMIT FORK: a foreign txn (target=$COMMIT_INF_TARGET) owns the journal — no-op"
    lock_release
    exit 78
fi
if [ -z "$gate_fail_reason" ]; then
    # commit — M5: every journal write is checked; a failed write must
    # never let the promote exit 0 with the symlink/journal diverged (see
    # journal_fail_loud in lib.sh).
    # OLD_CUR is the version THIS run displaced (captured at the flip-prep
    # moment above; decision (g) A — single source of truth for the
    # auto-rollback target below). The journal's `previous` field is
    # deliberately NOT consulted here because it can be stale whenever
    # the previous run halted AFTER the flip and BEFORE commit (the Oct 9
    # arc — N-2 walk bug). The set-previous write below carries OLD_CUR
    # so the journal's `previous` matches THIS run's displaced version
    # (FORWARD semantic).
    # (OLD_CUR capture moved to flip-prep above — C3: the 8b gate-failure
    # path reads it, so it MUST exist before any branch that can fail.)
    # Immediacy assertion (decision (g) D-P1.2): if journal.current does
    # NOT equal $VERSION at the commit-set-previous moment, the journal
    journal_set_current "$VERSION"        || journal_fail_loud "commit: journal_set_current $VERSION"
    # Immediacy assertion (decision (g) D-P1.2, per decisions.md:532 — the
    # check lands AFTER set_current, guarding the previous-write): journal
    # current must equal $VERSION at the set-previous moment. If it does
    # NOT, the journal has drifted out of sync with the symlink /
    # preflight invariant — refuse with exit 78 rather than write a
    # misleading `previous`. (R1 round-2, council: the shipped order ran
    # the check BEFORE set_current — journal.current still held the
    # pre-commit value at that point, so the check breached on EVERY
    # commit and made the M5 commit-write-failure path unreachable.)
    # The anchor is the QUOTED-key form (`"current":`) via
    # _json_field_quoted (lib.sh:1355-1364 precedent) — defeats the
    # bare-substring first-occurrence hazard.
    PREV_JSON="$(journal_read)" || journal_fail_loud "commit: journal_read"
    current_now="$(_json_field_quoted "$PREV_JSON" '"current":' 2>/dev/null)" || current_now=""
    if [ "$current_now" != "$VERSION" ]; then
        journal_history_append halt "immediacy breach at commit: journal current=$current_now ≠ $VERSION — refusing to set previous" \
                                              || true
        _warn "immediacy breach at commit: journal current=$current_now ≠ $VERSION — halting (exit 78); txn left open for sweep recovery"
        exit 78
    fi
    # relcur-m1 pointer-alias invariant (COMMIT site): the journal's `current`
    # IS now the promoted version (proven by the immediacy assertion above),
    # so the releases/current alias MUST name the SAME release — the equality
    # genuinely HOLDS here on a healthy ceremony, so a RED means a REAL
    # strand/mis-point, not a ceremony-window artifact. LOUD (warn + journal
    # row) but NEVER fatal: the commit has already landed.
    pointer_alias_assert_commit "$VERSION" "$current_now" || true
    journal_set_previous "${CAPTURED_PREVIOUS:-null}" || journal_fail_loud "commit: journal_set_previous ${CAPTURED_PREVIOUS:-null}"
    journal_close_txn                     || journal_fail_loud "commit: journal_close_txn"
    # D6-v (self-service-promote Wave 2): stamp the measured boot-to-green
    # verify elapsed as an additive token on the executor's own commit row —
    # the journal sample the hand-back's measured-ceiling reader consumes
    # (lib.sh _handback_measured_verify_ceiling_s; mechanism only, no
    # inflation — a missing token simply leaves the default 300s ceiling).
    _COMMIT_DETAIL="promote $VERSION committed (gate+soak green; previous=${CAPTURED_PREVIOUS:-none}"
    if [ -n "${HANDBACK_VERIFY_ELAPSED_S:-}" ]; then
        _COMMIT_DETAIL="${_COMMIT_DETAIL}; verify_elapsed_s=${HANDBACK_VERIFY_ELAPSED_S}s"
    fi
    _COMMIT_DETAIL="${_COMMIT_DETAIL})"
    # Outcome C: the operator-attested lane carries the provenance block on
    # the commit row too (the 3rd arg = the journal's extra-fields JSON) —
    # the operator's provenance outlives the txn close. The block rides
    # NESTED under `provenance` (PROVENANCE_ROW_JSON): journal_splice.py's
    # append-history refuses extra-fields that set the reserved keys
    # ts/event/detail/tag/version/release and _provenance_build emits a
    # top-level `ts` — a RAW object would fail the 8a append AFTER the flip.
    # EVERY other lane is byte-identical (the 2-arg call).
    if [ "$OPERATOR_ATTESTED" = "1" ] && [ -n "$PROVENANCE_ROW_JSON" ]; then
        journal_history_append commit "$_COMMIT_DETAIL" "$PROVENANCE_ROW_JSON" \
                                              || journal_fail_loud "commit: history append"
    else
        journal_history_append commit "$_COMMIT_DETAIL" \
                                              || journal_fail_loud "commit: history append"
    fi
    _log "COMMITTED: current=$VERSION previous=${CAPTURED_PREVIOUS:-<none>}"
    retention_evict
    # D3-10/T3.11 (R8): per-run log retention — owner = THIS shell, still
    # UNDER the pipeline lock (this seat). <=20 kept + 14 d age cap, five
    # fences (its own narrative, an in_flight run's files, the last
    # pointer's files, <6 h mtime, foreign-live-owner hand-off).
    _run_log_retention
    # ── G7 / DD10 (roll-silent-exit fix plan): satellites promote hand-back
    # check — runs AFTER the main is readyz-green and committed (the only
    # site that proves the promote succeeded) and BEFORE the final
    # "promote complete" line, so the promote journal the next operator
    # reads carries the satellites verdict (`satellite rolled: ok` /
    # `satellite rolled: FAILED <reason>` — incl. the release-aware
    # `stale-release` verdict / `satellite handback: skipped
    # (<why>)` — lib.sh satellite_handback_check).
    # PLACEMENT: BEFORE lock_release (the lock is released AFTER this check)
    # — 2026-12-22 roll-repair. The C4 fence
    # (scripts/upgrade/journal_splice.py:_pipeline_lock_held) waives the
    # live-install journal refusal ONLY while the pipeline lock for the
    # journal's OWN install is HELD. Releasing the lock first made EVERY
    # satellite_rolled / satellite_handback row REFUSED (exit 78) and left
    # the promote journal with NO satellites verdict at all (the live .131
    # incident). The check is NON-FATAL (always rc 0) and its wait is
    # bounded (ENSEMBLE_SATELLITES_HANDBACK_WAIT_S, default 90s), so the
    # promote's exit code (0 committed · 1 rolled back · 78 refusal) is
    # UNCHANGED. The livez probe targets the deployment's BIND HOST
    # (derived from the unit Environment / manifest default), never
    # loopback.
    # The PROMOTED release is passed EXPLICITLY: the verdict is release-aware
    # (a satellite still serving an older release is a NAMED FAILED verdict,
    # never a release-blind "ok"). This ceremony's run id is exported too, so
    # the journal splice's C4 waiver can match THIS ceremony's lock even if
    # the owning pid has already exited.
    # The ceremony identity for the journal splice's C4 waiver: the caller's
    # exported run id wins; otherwise it is ADOPTED from the lock dir (the
    # promote's own lock). An empty read is WARNED, never silent — the
    # residual (a stale env + an orphaned lock dir grants the append; the
    # bound is journal appends) is documented in
    # scripts/upgrade/journal_splice.py:_pipeline_lock_held.
    _handback_run_id="${ENSEMBLE_PIPELINE_RUN_ID:-$(cat "$(lock_dir_path)/run_id" 2>/dev/null || true)}"
    if [ -z "$_handback_run_id" ]; then
        _warn "satellite handback: the pipeline run id could not be read (no exported ENSEMBLE_PIPELINE_RUN_ID and no lock dir run_id) — the C4 waiver falls back to the live-owner-pid rule"
    fi
    ENSEMBLE_PIPELINE_RUN_ID="$_handback_run_id"
    export ENSEMBLE_PIPELINE_RUN_ID
    ENSEMBLE_SATELLITES_HANDBACK_PROMOTED="${VERSION:-}"
    export ENSEMBLE_SATELLITES_HANDBACK_PROMOTED
    satellite_handback_check || true
    lock_release
    _log "promote complete — $UP_TARGET serves $BIN_VERSION on :$PORT"
    exit 0
fi

# ── 8b. AUTO-ROLLBACK (T5) — the recovery NEVER refuses on cap/cooldown ────
_log "GATE FAILED: $gate_fail_reason — auto-rollback initiating (ADR-005)"

# Decision (g) D-P1.1 / D-P1.3 — auto-rollback target = $OLD_CUR, NOT the
# journal's `previous` field. The bug class is "reading the wrong
# field" — `journal.previous` is stale whenever the previous run halted
# AFTER the flip and BEFORE commit (N-2 walk). $OLD_CUR was captured at
# the flip-prep moment above and is THIS run's displaced version. The
# PREV_JSON read below is kept for the immediacy-correctness check
# (the gate below still consults `journal.previous` as a defense-in-
# depth sanity read; the real target remains $OLD_CUR).
# D5 (self-service-promote Wave 3) — SUPERSEDED SELECTION: the target is
# resolved by _rollback_target_resolve, the 5-rung chain (R0
# captured_previous > R1 to= > R2 current > R3 displaced > R4 previous).
# $OLD_CUR (the journal-derived pre-flip current) remains only as the
# cross-check narrative; the CAPTURE is the source of truth (C-4: every
# journal-derived selector is the stale class).
# §3.5.1 / §3.5.2 C-5 — the UNCHECKED read DEGRADES: on failure the
# in-memory CAPTURED_PREVIOUS (R0) still carries the in-ceremony rollback
# (the journal's own fields are simply unavailable).  The read is a RECORD
# gate, not a TARGET gate.
#
# INVARIANT (plan §3.5.1c-1 — VERBATIM):
#   NO OPEN TXN MAY DEPEND ON A JOURNAL THAT CANNOT BE PARSED.
PREV_JSON="$(journal_read 2>/dev/null)" || { PREV_JSON=""; journal_warn_loud "promote 8b: the journal read FAILED — DEGRADED MODE (the in-ceremony rollback continues on the in-memory CAPTURED_PREVIOUS; the journal's intent is unavailable)" || true; }
PREV_INF="$(_json_sub "$PREV_JSON" in_flight 2>/dev/null)" || PREV_INF=""
PREV_LIVE="$(readlink "$INSTALL_DIR/current" 2>/dev/null)" || PREV_LIVE=""
case "$PREV_LIVE" in releases/*) PREV_LIVE="${PREV_LIVE#releases/}" ;; esac
PREV_R2="$(_json_field_quoted "$PREV_JSON" '"current":' 2>/dev/null)" || PREV_R2=""
[ "$PREV_R2" = "null" ] && PREV_R2=""
PREV_R3="$(_json_field "$PREV_INF" displaced_version 2>/dev/null)" || PREV_R3=""
[ "$PREV_R3" = "null" ] && PREV_R3=""
PREV_R4="$(_json_field_quoted "$PREV_JSON" '"previous":' 2>/dev/null)" || PREV_R4=""
[ "$PREV_R4" = "null" ] && PREV_R4=""
PREV_R1=""
if _rollback_request_to "$VERSION" "$(_journal_txn_identity "$PREV_INF" "$VERSION")" >/dev/null 2>&1; then
    PREV_R1="$(_rollback_request_to "$VERSION" "$(_journal_txn_identity "$PREV_INF" "$VERSION")")"
fi
PREV_LINE="$(_rollback_target_resolve "$REL" "$VERSION" "$PREV_LIVE" "${CAPTURED_PREVIOUS:-}" "$PREV_R1" "$PREV_R2" "$PREV_R3" "$PREV_R4")"
if [ "$?" -ne 0 ]; then
    case "$PREV_LINE" in
        'halt no_previous_release')
            PREV=""   # the EXISTING no-previous halt arm below fires (verbatim)
            ;;
        'halt capture_invalid')
            # a present-but-INVALID capture is evidence of a corrupted txn
            # (F3) — never fall through, never flip onto a guess. The txn
            # is left OPEN (evidence preserved; the sweep re-evaluates and
            # re-halts — halt rows are bounded by launcher boots).
            _warn "HALT-FOR-HUMAN: capture_invalid — captured_previous='${CAPTURED_PREVIOUS:-}' fails VALID at 8b (corrupted txn evidence, F3) — NO repoint; txn left open; daemon rests on $VERSION"
            journal_history_append halt "8b capture_invalid: captured_previous='${CAPTURED_PREVIOUS:-}' fails VALID (string ∧ non-empty ∧ ≠ target ∧ ≠ live symlink ∧ releases/<v> exists) — no repoint, txn left in place (F3: never fall through)" || true
            _promote_disarm_launchd "supervisor-disarmed-capture-invalid" || true
            lock_release
            exit 78
            ;;
        'halt rollback_target_ambiguous')
            _warn "HALT-FOR-HUMAN: rollback_target_ambiguous — two VALID candidates disagree (chain: capture='${CAPTURED_PREVIOUS:-}' to='${PREV_R1:-}' current='$PREV_R2' displaced='$PREV_R3' previous='$PREV_R4') — never a wrong rollback; NO repoint; txn left open; daemon rests on $VERSION"
            journal_history_append halt "8b rollback_target_ambiguous: capture='${CAPTURED_PREVIOUS:-}' to='${PREV_R1:-}' current='$PREV_R2' displaced='$PREV_R3' previous='$PREV_R4' — two VALID candidates disagree; no repoint, txn left in place" || true
            _promote_disarm_launchd "supervisor-disarmed-target-ambiguous" || true
            lock_release
            exit 78
            ;;
        *)
            _warn "HALT-FOR-HUMAN: rollback-target resolver returned an unrecognized verdict ('$PREV_LINE') — fail-closed; NO repoint; txn left open"
            journal_history_append halt "8b rollback-target resolution unrecognized ('$PREV_LINE') — fail-closed, no repoint, txn left in place" || true
            lock_release
            exit 78
            ;;
    esac
else
    PREV="${PREV_LINE#resolve }"
    PREV_SRC="${PREV##* }"
    PREV="${PREV% *}"
    _log "8b rollback target resolved -> $PREV (source=$PREV_SRC; chain: capture='${CAPTURED_PREVIOUS:-}' to='${PREV_R1:-}' current='$PREV_R2' displaced='$PREV_R3' previous='$PREV_R4')"
fi

# ── D2a 8b DISARM helper (2026-11-11) ──────────────────────────────────────
# The 8b manifest gate runs BEFORE the rollback stop, so on a launchd-managed
# host a gate-halt would otherwise leave the supervisor LOADED + ARMED on the
# BROKEN $VERSION (it would re-arm on the next KeepAlive). FAIL-SAFE: bootout
# ⇒ DARK + DISARMED + a NAMED journal state + a loud operator message. On a
# non-launchd host this is a no-op (existing behavior unchanged). Returns 0
# when disarmed (or not applicable); 1 when a bootout could not be confirmed.
_promote_disarm_launchd() {
    local state="$1"
    [ "${SUPERVISION_STATE:-}" = "LAUNCHD_MANAGED" ] || return 0
    _supervision_host_allows_launchd || return 0
    # F8 (review round 1): an EMPTY label would make
    # _supervision_launchd_bootout target the BARE gui/<uid> DOMAIN — a
    # whole-domain teardown of every user LaunchAgent. Refuse fail-loud
    # instead: the supervisor stays (possibly) LOADED+ARMED on the broken
    # $VERSION, which is the honest degradation, never collateral.
    if [ -z "${SUPERVISION_UNIT:-}" ]; then
        journal_history_append halt "8b gate halt: launchd disarm REFUSED ($state) — SUPERVISION_UNIT is empty; WHOLE-DOMAIN bootout refused (supervisor possibly LOADED+ARMED on the broken $VERSION; operator MUST identify the job label and 'launchctl bootout gui/$(id -u)/<label>' manually)" \
                                  || true
        _warn "DISARM REFUSED ($state): SUPERVISION_UNIT is empty — refusing the whole-domain bootout; identify the job label and 'launchctl bootout gui/$(id -u)/<label>' manually"
        return 1
    fi
    if _supervision_launchd_bootout "$SUPERVISION_UNIT"; then
        journal_history_append halt "8b gate halt: launchd supervisor DISARMED ($state) — bootout $SUPERVISION_UNIT ⇒ DARK+DISARMED on the broken $VERSION (no self-revival; operator-driven recovery: launchctl bootstrap gui/\$(id -u) <plist> or promote a healthy version)" \
                                  || true
        _warn "DISARMED launchd supervisor ($state): bootout $SUPERVISION_UNIT ⇒ DARK + DISARMED — will NOT re-arm on the broken $VERSION. Recovery: launchctl bootstrap gui/$(id -u) $(  _supervision_launchd_plist_path "$SUPERVISION_UNIT" 2>/dev/null || echo '<plist>' )"
        return 0
    fi
    journal_history_append halt "8b gate halt: launchd supervisor DISARM FAILED ($state) — bootout $SUPERVISION_UNIT unconfirmed; supervisor possibly LOADED+ARMED on the broken $VERSION (operator MUST bootout manually)" \
                              || true
    _warn "DISARM FAILED ($state): launchctl bootout $SUPERVISION_UNIT did not confirm — the supervisor may be LOADED + ARMED on the broken $VERSION; operator must 'launchctl bootout gui/$(id -u)/$SUPERVISION_UNIT' manually"
    return 1
}

# T5 manifest gate FIRST (D-FA4.5): previous must EXIST, be rollback_safe,
# and NOT be quarantined (M4 — a quarantined previous is a known-bad release;
# flipping onto it is what quarantine exists to prevent).
if [ -z "$PREV" ]; then
    journal_close_txn                       || journal_fail_loud "halt(no-previous): close_txn" 78
    journal_set_current "$VERSION"          || journal_fail_loud "halt(no-previous): set_current" 78
    journal_set_previous "null"             || journal_fail_loud "halt(no-previous): set_previous" 78
    _promote_disarm_launchd "supervisor-disarmed-no-previous" || true
    journal_history_append halt "gate fail ($gate_fail_reason) with NO previous release — halt-for-human, daemon rests on $VERSION (degraded, alerted)" \
                                            || true   # history is advisory; state writes above are the contract
    _warn "HALT-FOR-HUMAN: no previous release to roll back to — daemon stays on $VERSION (degraded). Notify + human recovery per ADR-028."
    lock_release
    exit 78
fi
if journal_is_quarantined "$PREV"; then
    journal_close_txn                       || journal_fail_loud "halt(quarantined-previous): close_txn" 78
    journal_set_current "$VERSION"          || journal_fail_loud "halt(quarantined-previous): set_current" 78
    _promote_disarm_launchd "supervisor-disarmed-prev-quarantined" || true
    journal_history_append halt "gate fail ($gate_fail_reason) but previous $PREV is QUARANTINED (known-bad) — halt-for-human, NO repoint (M4: never auto-flip onto a quarantined release)" \
                                            || true
    _warn "HALT-FOR-HUMAN: previous release $PREV is QUARANTINED — daemon stays on $VERSION (degraded). NO repoint (M4). Human picks the next version (ADR-028)."
    lock_release
    exit 78
fi
if [ ! -d "$REL/$PREV" ]; then
    journal_close_txn                       || journal_fail_loud "halt(missing-previous): close_txn" 78
    journal_set_current "$VERSION"          || journal_fail_loud "halt(missing-previous): set_current" 78
    _promote_disarm_launchd "supervisor-disarmed-prev-missing" || true
    journal_history_append halt "gate fail ($gate_fail_reason) but previous $PREV is MISSING (evicted/manually deleted) — halt-for-human, NO repoint" \
                                            || true
    _warn "HALT-FOR-HUMAN: previous release $PREV missing — daemon stays on $VERSION (degraded). NO repoint (ADR-005 M5)."
    lock_release
    exit 78
fi
PREV_SAFE="$(manifest_field "$PREV" rollback_safe 2>/dev/null)"
if [ "$PREV_SAFE" != "true" ]; then
    journal_close_txn                       || journal_fail_loud "halt(unsafe-previous): close_txn" 78
    journal_set_current "$VERSION"          || journal_fail_loud "halt(unsafe-previous): set_current" 78
    _promote_disarm_launchd "supervisor-disarmed-prev-unsafe" || true
    journal_history_append halt "gate fail ($gate_fail_reason) but previous $PREV has rollback_safe=$PREV_SAFE — halt-for-human, NO repoint (schema-drift guard D-FA4.5)" \
                                            || true
    _warn "HALT-FOR-HUMAN: previous $PREV is NOT rollback_safe — daemon stays on $VERSION (degraded) rather than flipping into schema drift. NO repoint."
    lock_release
    exit 78
fi
PREV_BIN_VERSION="$(manifest_field "$PREV" binary_version 2>/dev/null)"

# rollback: stop → launcher from PREV → repoint → restart → short re-gate
# (B4 note: these abort sites already follow the leave-txn-open policy —
# the txn is flipped:true here, so an open txn makes the next launcher
# start sweep-ROLLBACK to previous; closing it would strand the env.)
lock_heartbeat
if ! stop_via_stop_script; then
    _warn "rollback: stop of the failed release FAILED — halting for human (txn left open — the next launcher start sweep-rolls-back to previous)"
    journal_history_append halt "rollback stop failed for $VERSION — halt-for-human; txn left open for sweep recovery"
    # F2-arm1 (review round 1): this arm was the ONLY 8b exit with no disarm —
    # on Darwin the stop IS the disarm mechanism, so a FAILED stop leaves the
    # supervisor LOADED+ARMED on the broken $VERSION (KeepAlive re-arms it).
    # ARM-LOCAL disarm with the named end state, mirroring the four manifest
    # branches; deliberately NOT hoisted to the 8b entry (the success path's
    # forward rollback RE-ARMS via restart_via_launcher :933 — a hoist would
    # disarm that too). Best-effort: on a failed bootout the disarm journals
    # its own DISARM FAILED halt row + prints the manual bootout command.
    _promote_disarm_launchd "supervisor-disarmed-rollback-stop-failed" || true
    exit 1
fi
launcher_swap "$PREV"
if ! atomic_flip "$PREV"; then
    _warn "rollback: repoint to $PREV FAILED — halting for human (txn left open — the next launcher start sweep-rolls-back to previous)"
    journal_history_append halt "rollback repoint to $PREV failed — halt-for-human; txn left open for sweep recovery"
    exit 1
fi
# P3: the rollback hand-back obeys the SAME supervision selection — on a
# unit-managed host the rollback target is handed back to the unit (no
# nohup fallback). Failure = halt journal event + B4 leave-txn-open (the
# open flipped txn makes the next launcher start sweep-ROLL-BACK again).
if ! restart_via_launcher; then
    _warn "rollback: unit hand-back of $PREV FAILED — halting for human (txn left open — the next launcher start sweep-rolls-back to previous; NO nohup fallback)"
    journal_history_append halt "rollback hand-back of $PREV failed — halt-for-human; txn left open for sweep recovery (no nohup fallback — Amendment #1)" \
                              || true   # history is advisory; the open txn IS the B4 contract
    exit 1
fi

# short re-gate: livez + readyz + version (no soak)
REGATE_FAIL=""
if RG_LIVEZ="$(gate_livez)"; then
    _log "rollback livez OK"; _logv "$RG_LIVEZ"
else
    REGATE_FAIL="/livez unreachable"
fi
if [ -z "$REGATE_FAIL" ] && RG_READY="$(gate_readyz)"; then
    _log "rollback readyz OK"; _logv "$RG_READY"
elif [ -z "$REGATE_FAIL" ]; then
    REGATE_FAIL="/readyz unreachable"
fi
if [ -z "$REGATE_FAIL" ] && [ -n "$PREV_BIN_VERSION" ]; then
    gate_version "$PREV_BIN_VERSION" > /dev/null || REGATE_FAIL="version mismatch on previous"
fi

# journal: rollback bookkeeping (counts toward cap — ADR-005; cooldown armed).
# D5 (self-service-promote Wave 3) — the §2.5 rollback ordering: quarantine
# the failed target → set current=PREV → NORMALIZE previous (leave
# unchanged iff VALID for the new current — non-null ∧ ≠ the new current ∧
# the release dir exists — else null + a `previous_invalidated` history
# row) → credit → history → clear. The OLD "restore the pre-promote
# pairing" write (previous=$CUR) was the C-4 stale-field class (CUR is the
# journal's lagging current, not the filesystem truth); the capture- aware
# chain resolved $PREV, and the journal's existing `previous` is the G1
# record for the new current when it is still VALID.
# §3.5.2 C-5 — the quarantine write is a RECORD gate: it stays LOUD but it
# must NOT abort a rollback that has already landed (the repoint happened).
journal_quarantine "$VERSION"              || journal_warn_loud "rollback bookkeeping: quarantine $VERSION (it stays promotable — operator must quarantine manually or re-stage)" || true
journal_set_current "$PREV"                || journal_fail_loud "rollback bookkeeping: set_current $PREV"
RB_JSON="$(journal_read 2>/dev/null)" || RB_JSON=""
RB_CUR_NOW="$(_json_field_quoted "$RB_JSON" '"current":' 2>/dev/null)" || RB_CUR_NOW=""
# relcur-m1 pointer-alias invariant (rollback parity): the auto-rollback
# repoint went through atomic_flip (which mirrors the alias), so the alias
# MUST name $PREV — the same invariant the commit path asserts. LOUD, never
# fatal (the rollback bookkeeping already landed).
pointer_alias_assert_commit "$PREV" "$RB_CUR_NOW" || true
RB_PREV_NOW="$(_json_field_quoted "$RB_JSON" '"previous":' 2>/dev/null)" || RB_PREV_NOW=""
[ "$RB_PREV_NOW" = "null" ] && RB_PREV_NOW=""
if [ -n "$RB_PREV_NOW" ] && [ "$RB_PREV_NOW" != "$PREV" ] && [ -d "$REL/$RB_PREV_NOW" ] \
   && ! journal_is_quarantined "$RB_PREV_NOW"; then
    : # VALID for the new current — left unchanged (the G1 record)
else
    journal_set_previous "null"            || journal_fail_loud "rollback bookkeeping: previous normalization (null)"
    journal_history_append previous_invalidated "rollback bookkeeping: journal previous='${RB_PREV_NOW:-none}' was not VALID for the new current=$PREV — set null (the old pairing no longer describes the release order)" || true
fi
NEW_COUNT="$(journal_count_rollback 1)" || journal_fail_loud "rollback bookkeeping: counter/cooldown (cooldown NOT armed — treat as active until verified)"
journal_history_append rollback "auto-rollback $VERSION → $PREV (source=${PREV_SRC:-chain}; gate fail: $gate_fail_reason; re-gate ${REGATE_FAIL:-green})" \
                                            || true
journal_history_append quarantine "$VERSION quarantined after gate failure (skipped by future promotes)"

if [ -n "$REGATE_FAIL" ]; then
    # ADR-028: the rollback target failing its gate is halt-for-human; the
    # rollback-class event already counted above.
    journal_close_txn                     || journal_fail_loud "re-gate halt: close_txn" 78
    journal_history_append halt "previous $PREV failed re-gate ($REGATE_FAIL) — halt-for-human with release list; recovery = user-chosen version via promote" \
                                          || true
    _warn "HALT-FOR-HUMAN: rollback landed on $PREV but re-gate FAILED ($REGATE_FAIL). Human picks the next version (ADR-028)."
    lock_release
    exit 78
fi

if [ "$NEW_COUNT" -ge "$ROLLBACK_CAP_24H" ]; then
    journal_close_txn                     || journal_fail_loud "cap halt: close_txn" 1
    journal_history_append halt "rollback cap $ROLLBACK_CAP_24H/24h reached (count=$NEW_COUNT) — halt-for-human; promotes refused until the window resets" \
                                          || true
    _warn "HALT-FOR-HUMAN: rollback cap reached ($NEW_COUNT/$ROLLBACK_CAP_24H in 24h) — environment restored to $PREV; further promotes refused until window reset (ADR-005 D2)"
    lock_release
    exit 1
fi

journal_close_txn                         || journal_fail_loud "rollback complete: close_txn"
journal_history_append rollback "rollback complete: serving $PREV_BIN_VERSION on :$PORT; cooldown armed (${COOLDOWN_S}s); window count $NEW_COUNT/$ROLLBACK_CAP_24H" \
                                          || true
_log "ROLLBACK COMPLETE: current=$PREV serving ${PREV_BIN_VERSION:-?}; quarantine=$VERSION; cooldown ${COOLDOWN_S}s; count $NEW_COUNT/$ROLLBACK_CAP_24H"
retention_evict
lock_release
exit 1   # the PROMOTE failed — environment recovered, human attention wanted

