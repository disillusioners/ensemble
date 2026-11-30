# restart.sh command-substitution sweep (READ-ONLY)

Inventory of same-SHAPE command-substitution sites in `scripts/upgrade/restart.sh`.
No edits were made to `restart.sh` or any other existing file; this document is the
only new artifact.

## Classification (exact, per leader correction)

`scripts/upgrade/restart.sh` sets ONLY `set -u` (line 63). There is NO `set -e` and
NO `pipefail` anywhere in the file (`grep set -e / errexit / pipefail` -> 0 hits),
and `scripts/upgrade/lib.sh` (sourced at restart.sh:88) does not set them either
(lib.sh:6011 and :6014 are positional-parameter assignments `set --`; the
"these scripts run with `set -e`" text at lib.sh:5188 is a COMMENT about the
bounded-wait family, not about restart.sh).

Consequence: under `set -u` only, `V="$(helper)"` where the helper returns 1
CONTINUES with V empty and the assignment's rc is 0 at the script level (no abort).
So every site below is a candidate for EMPTY-VALUE PROPAGATION, NOT a silent
abort. These are the same SHAPE only, with a DIFFERENT consequence than the
`rfc3339_epoch` abort in precondition.sh/scan-offline.sh.

Separate failure mode (not empty propagation): an UNSET variable reference aborts
under `set -u`. Noted per site where it actually applies (INSTALL_DIR, PORT).

## Scope

- 21 direct assignment sites of form `VAR="$(...)"` (including condition-wrapped
  `if VAR="$(helper)"; then`), enumerated below.
- Embedded inline substitutions (inside strings/arguments) are listed separately
  and are NOT counted in the 21.

## Primary inventory (direct assignments)

| # | file:line | expression | helper can return non-zero? (why) | guarded downstream? |
|---|-----------|------------|-----------------------------------|---------------------|
| 1 | scripts/upgrade/restart.sh:65 | `SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"` | YES — compound `cd ... && pwd`: `cd` fails if dirname invalid/unreadable (short-circuits, empty result); nested `$(dirname ...)` can fail if dirname missing | NOT GUARDED — SCRIPT_DIR used at :88 `. "$SCRIPT_DIR/lib.sh"`; empty -> source fails at runtime |
| 2 | scripts/upgrade/restart.sh:147 | `if ! J="$(journal_read)"; then` | YES — journal_read returns 1 if file missing / torn / unreadable / helper unusable | GUARDED — `if ! ...; then ... exit 78` at :147-149 |
| 3 | scripts/upgrade/restart.sh:153 | `POP="$(_json_sub "$J" pending_op)"` | YES — _json_sub returns 1 if key absent or value not object/array | GUARDED — :154 `[ -z "$POP" ] \|\| [ "$POP" = "null" ]` -> exit 78 |
| 4 | scripts/upgrade/restart.sh:158 | `POP_KIND="$(_json_field "$POP" kind)"` | YES — _json_field returns 1 if "kind" not found in POP | GUARDED — :160 `[ "$POP_KIND" != "restart" ]` -> exit 78 (empty != "restart") |
| 5 | scripts/upgrade/restart.sh:159 | `POP_RUN="$(_json_field "$POP" run_id)"` | YES — _json_field returns 1 if "run_id" not found | GUARDED — :164 `[ "$POP_RUN" != "$RUN_ID" ]` -> exit 78 |
| 6 | scripts/upgrade/restart.sh:170 | `INF="$(_json_sub "$J" in_flight)"` | YES — _json_sub returns 1 if key absent | GUARDED (indirect) — :172 `[ "$INF_KIND" != "restart" ]` -> exit 78; INF empty makes _json_field fail -> INF_KIND empty |
| 7 | scripts/upgrade/restart.sh:171 | `INF_KIND="$(_json_field "$INF" kind)"` | YES — _json_field returns 1 if "kind" not found | GUARDED — :172 `[ "$INF_KIND" != "restart" ]` -> exit 78 |
| 8 | scripts/upgrade/restart.sh:178 | `LOCK="$(lock_dir_path)"` | NO — lock_dir_path is `printf` (returns 0); but INSTALL_DIR must be set or `set -u` aborts (separate mode) | GUARDED — :179 `[ ! -d "$LOCK" ]` -> exit 78 |
| 9 | scripts/upgrade/restart.sh:184 | `LOCK_RUN="$(cat "$LOCK/run_id" 2>/dev/null)"` | YES — cat returns 1 if file missing (stderr suppressed) | GUARDED — :185 `[ "$LOCK_RUN" != "$RUN_ID" ]` -> exit 78 (empty != RUN_ID) |
| 10 | scripts/upgrade/restart.sh:216 | `INF_TARGET="$(_json_field "$INF" target)"` | YES — _json_field returns 1 if "target" not found | GUARDED — :217 `case "$INF_TARGET" in ""\|null) INF_TARGET_JSON="null"` explicitly handles empty -> null |
| 11 | scripts/upgrade/restart.sh:239 | `_RESTART_CUR_NAME="$(readlink "$INSTALL_DIR/current")"` | YES — readlink returns 1 if not a symlink/missing (but enclosed in `if [ -L ... ]`) | GUARDED (indirect) — :242 `[ -n "$_RESTART_WANT_VER" ]`; readlink failure -> empty CUR_NAME -> manifest_field "" -> empty -> else :246-247 sets PROMOTE_EXPECTED_VERSION="" |
| 12 | scripts/upgrade/restart.sh:241 | `_RESTART_WANT_VER="$(manifest_field "$_RESTART_CUR_NAME" binary_version 2>/dev/null)"` | YES — manifest_field returns 1 if manifest missing or key absent (stderr suppressed) | GUARDED — :242 `if [ -n "$_RESTART_WANT_VER" ]` |
| 13 | scripts/upgrade/restart.sh:285 | `HB_ERR="$(_handback_last_error_text)"` | NO — helper ALWAYS returns 0 (explicit `return 0`; printf success); may yield empty (nothing captured) | GUARDED — :299 `HB_ERR="${HB_ERR:-$HB_VERIFY_REASON}"` and :300 `${HB_ERR:-none captured}` |
| 14 | scripts/upgrade/restart.sh:290 | `HB_VERIFY_REASON="$(_handback_verify_reason_text)"` | NO — helper ALWAYS returns 0 (explicit `return 0`) | GUARDED — :299 fallback + :300 `${HB_ERR:-none captured}` |
| 15 | scripts/upgrade/restart.sh:322 | `LZ_T0="$(_now_epoch)"` | YES (conditional) — `_now_epoch` is `date +%s`; returns date's rc (0 normally; 127 if date binary missing) | NOT GUARDED — LZ_T0 flows into :324/327 `$(_gate_latency "$LZ_T0" "$(_now_epoch)")`; _gate_latency's `|| printf 'n/a'` catches awk *failure*, not empty input (awk converts "" to 0 -> bogus latency). Also INSTALL_DIR? no; no var dependency |
| 16 | scripts/upgrade/restart.sh:323 | `if LIVEZ_JSON="$(gate_livez)"; then` | YES — gate_livez returns 1 (probe definite failure) or 2 (transient) | GUARDED — `if ...; then ... else ...` at :323/326 |
| 17 | scripts/upgrade/restart.sh:332 | `RZ_T0="$(_now_epoch)"` | YES (conditional) — same as site 15 | NOT GUARDED — same as site 15 (flows into :334/337) |
| 18 | scripts/upgrade/restart.sh:333 | `if READYZ_JSON="$(gate_readyz)"; then` | YES — gate_readyz returns 1/2 | GUARDED — `if ...; then ... else ...` at :333/336 |
| 19 | scripts/upgrade/restart.sh:348 | `if READYZ_ONCE="$(_probe_once "/readyz" "$PORT" >/dev/null)"; then` | YES — _probe_once returns 1 on non-green status | GUARDED — `if ...; then ... else ...` at :348/350; PORT must be set or `set -u` aborts (separate mode) |
| 20 | scripts/upgrade/restart.sh:361 | `CUR_NAME="$(readlink "$INSTALL_DIR/current")"` | YES — readlink returns 1 if not a symlink/missing (enclosed in `if [ -L ... ]`) | GUARDED (indirect) — :364 `[ -n "$WANT_VER" ]`; readlink failure -> empty CUR_NAME -> manifest_field "" -> empty -> else :372 warn + skip |
| 21 | scripts/upgrade/restart.sh:363 | `WANT_VER="$(manifest_field "$CUR_NAME" binary_version 2>/dev/null)"` | YES — manifest_field returns 1 if manifest missing or key absent (stderr suppressed) | GUARDED — :364 `if [ -n "$WANT_VER" ]` |

Unguarded downstream count: 3 (sites 1, 15, 17).

## Embedded inline substitutions (NOT counted above)

These are command substitutions embedded inside double-quoted strings/arguments
rather than direct `VAR="$(helper)"` assignments. Listed for completeness.

- scripts/upgrade/restart.sh:144 — `$(journal_path)` inside `_warn "cannot initialize journal at $(journal_path)"` — journal_path is printf (returns 0; INSTALL_DIR must be set or set -u aborts). Not guarded (but only on the failure path).
- scripts/upgrade/restart.sh:173 — `$(journal_path)` inside `_warn "journal in_flight kind=... inspect $(journal_path)"`. Same as above.
- scripts/upgrade/restart.sh:219 — `"$(_json_field "$INF" started_at)"` embedded in the JSON string passed to `journal_update` at :218-220. _json_field can return 1 -> empty -> `"started_at":""`. Not guarded; journal_update still runs.
- scripts/upgrade/restart.sh:324, :327 — `$(_gate_latency "$LZ_T0" "$(_now_epoch)")` embedded in GATE_DETAIL string. _gate_latency internally guards awk via `|| printf 'n/a'`; _now_epoch unguarded (see site 15). Empty _now_epoch -> bogus latency (awk converts "" to 0).
- scripts/upgrade/restart.sh:334, :337 — same as above with RZ_T0.
- scripts/upgrade/restart.sh:65 — nested `$(dirname "${BASH_SOURCE[0]}")` inside site 1's compound. dirname can fail (unlikely); short-circuits the `cd && pwd`.

## Notes

- No `local`/`declare`/`readonly`/`typeset` assignments exist in restart.sh.
- No `read` command or `[[ ]]` tests exist in restart.sh.
- No `printf` with command substitution exists in restart.sh (the only printf at :190 writes `$$`; :319 is inside _gate_latency and uses `|| printf 'n/a'` as a fallback, not a substitution).
- Only one function is defined in restart.sh: `_gate_latency` (:316), whose body is `awk ... 2>/dev/null || printf 'n/a'` (no command substitution; always returns 0).
- Helpers that ALWAYS return 0 despite possibly empty output: `_handback_last_error_text`, `_handback_verify_reason_text`, `lock_dir_path`, `journal_path`, `manifest_path`. Empty output is the real risk there, handled per-site above.
