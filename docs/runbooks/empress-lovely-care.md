# Empress_Lovely_Care — Operator Runbook

**Audience:** operator (Emperor / daemon host). **Scope:** the Empress_Lovely_Care flag, its
managed key, the bounded promote/restart/env-write authorizations it grants Ari, and the
every-two-hours futurer sweep row. **No code edits in this runbook.** Companion: the daemon-side
journal (`journal_history_append` events) is the home of record for the Empress audit
trail — the shell journal cannot name the basis.

## 1. What Empress_Lovely_Care is

`Empress_Lovely_Care` is a managed key `empress_lovely_care.enabled` (DB tier > env tier > default OFF,
`requires_restart=False`, `config_path=None` — DB/ENV-ONLY). When ON, Ari gains three
bounded, audited authorizations that are otherwise reserved for the Emperor:

- promote the newest staged-not-current release without the nonce echo (ceremony gates
  unchanged; auto-rollback on a failed gate);
- change one allow-listed operational env key (`ENSEMBLE_STAGE_TREE_REPO`) and restart the
  daemon, under a sub-cap;
- read the every-two-hours futurer sweep's advice and act/defer/decline with a recorded reason.

Arming is the Emperor's act (2026-12-23 spec). Ari never arms it itself.

## 2. ARM

### 2.1 Managed key (preferred) — DB tier

```bash
curl -sS -X PUT "http://127.0.0.1:${DAEMON_PORT}/api/settings/daemon/empress_lovely_care.enabled" \
  -H "Authorization: Bearer ${TOKEN}" \
  -H 'Content-Type: application/json' \
  -d '{"value": true}'
```

- Requires `settings:write`. The key is agent-refused (`EMPRESS_LOVELY_CARE_OPERATOR_ONLY`) from
  every agent seat, so only the operator route can set it.
- **Auth OFF:** the ARM (`value: true`) is refused with `403 EMPRESS_LOVELY_CARE_AUTH_OFF_REFUSED`.
  DISARM (`value: false`) and DELETE stay allowed in both modes. With auth OFF, use the
  env-file route (2.2) instead. (The Emperor may relax this refusal — §9 of the plan.)
- The flag is `requires_restart=False`: no restart is needed for the flag itself. The
  per-consult cache invalidates on the write path.

### 2.2 Env file (alternative) — requires one restart

Add the line **exactly**:

```
Empress_Lovely_Care=true
```

to the daemon's env file (the file systemd loads, e.g. `~/.config/.../env` or the
`.env` the daemon reads). **EXACTLY `true`** — the strict bool coercion accepts only
`"true"`/`"false"` (case-insensitive) or int `0`/`1`; a value of `"1"` or `"yes"` is
SKIPPED WITH A WARNING and the flag stays silently OFF. Then one restart (§6) so the
env tier is read. A DB override, if present, wins over the env tier.

> **PRE-RENAME `.env` WARNING — the most dangerous consequence of the rename.**
> If the env file still holds `Empress_Love=true`, that line now arms NOTHING. The
> resolver reads the env tier VERBATIM, so the old name is simply an ABSENT variable:
> the flag comes back up **SILENTLY OFF** — no warning, no error, no refusal at the old
> name. Rename that line to `Empress_Lovely_Care=true` BEFORE restarting, or the flag
> will not come back armed.

### 2.3 Verify it armed

```bash
curl -sS "http://127.0.0.1:${DAEMON_PORT}/api/settings/ari-managing-empyrea" \
  -H "Authorization: Bearer ${TOKEN}"
```

Expect `empress_lovely_care: { "enabled": true, "source": "db" | "env" }`. Also confirm the
sweep row (§5) and the published gauge (§4).

## 3. DISARM

```bash
curl -sS -X DELETE "http://127.0.0.1:${DAEMON_PORT}/api/settings/daemon/empress_lovely_care.enabled" \
  -H "Authorization: Bearer ${TOKEN}"
```

DB tier cleared — allowed even with auth OFF (the safe direction). If armed via env,
also remove the `Empress_Lovely_Care=true` line and restart once. On the next Ari consult the
one-line OFF supersede is injected exactly once (only if a prior ON block exists). The
arm path, `settings_env_set`, and the Empress restart branch refuse while OFF; the sweep
row is disabled by the reconcile.

## 4. Readiness check — `ensemble_workers_busy` is PUBLISHED

The sweep fires only when `ensemble_workers_busy < 1` with `on_no_data="closed"`. A
never-published gauge plus `on_no_data="closed"` is a **silent never-fire** — the row
looks healthy but nothing ever runs. Verify before relying on the sweep:

```bash
curl -sS "http://127.0.0.1:${DAEMON_PORT}/api/metrics" \
  -H "Authorization: Bearer ${TOKEN}" | grep '^ensemble_workers_busy'
```

Expect a line like `ensemble_workers_busy{pool="..."} <n>`. If absent, the wiring
package is degraded — inspect `daemon/services/metrics_query/wiring/w2.py` and the daemon
logs. (Under auth-OFF posture the text route returns 503; in that case run the
in-process proof `tests/unit/metrics/test_workers_busy_published_at_boot.py` against the
installed tree, or check the daemon logs for the F11 adapter's publish.)

## 5. The sweep row

System schedule `empress_lovely_care_sweep_v1` (member #2), cron `0 */2 * * *` UTC, condition
`{"type":"metric","metric":"ensemble_workers_busy","op":"lt","threshold":1,"on_no_data":"closed"}`.

Verify via `GET /api/schedules` (or `/api/sources`): look for `system_key:
empress_lovely_care_sweep_v1`, `enabled`, and `status`. When the flag is ON and the row enabled,
the adapter is RUNNING; when OFF, the row is disabled by the reconcile (never re-enabled
by the next boot's drift repair).

The fired Ari instance calls `futurer_sweep_tick` once. The futurer consult profile is a
narrowed read-only profile used by the sweep; it is never dispatched directly.

## 6. What a restart activates

`empress_lovely_care.enabled` is `requires_restart=False` — it never appears in the pending
overrides list and never needs a restart.

Every OTHER managed-key override with `requires_restart=True` whose DB tier wins and
diverges from the live value is activated by a restart: rendered as
`overrides_pending: <key>: <live>→<db>` by `system_restart` before arming, applied onto
`Config` by `apply_db_settings_overrides` at the next boot, bounded by the LIVE-only
anti-flap rails (min uptime 600 s, 3 per 24 h, `/readyz` required) which stay UNCHANGED.

`ENSEMBLE_STAGE_TREE_REPO` (the env-write target) is read from `os.environ` at use time,
so it DOES require the restart — that is the "one restart" in the pending operator item,
and under Part 3c the Empress may perform it under the flag (bounded ≤1/6 h and ≤2/24 h,
global 3/24 h rail still outer).

## 7. The audit trail

Log lines to grep:

- `[Empress_Lovely_Care] boot resolve source=<tier> enabled=<bool>`
- `[Empress_Lovely_Care] ARMED|DISARMED source=<db|env> subject=<…>`
- `[Empress_Lovely_Care] switch_unreadable <type>`
- `[EnvWrite] key=… before=… after=… agent=… instance=… reason=…`

Journal history events: `empress_lovely_care_arm`, `empress_lovely_care_restart`, `empress_lovely_care_env_write`.
PRE-RENAME journal rows keep the OLD event names (`empress_love_arm`, `empress_love_restart`,
`empress_love_env_write`) — grep for BOTH spellings, or historical arms silently vanish from
the audit.

The shell journal (`scripts/upgrade/promote.sh` → `lib.sh`) records only
`operator_attested:true / f2_verified_closed:false` plus provenance — it CANNOT name the
basis. Operators read the **DAEMON-side journal** (`pending_op.authorization_basis` +
the `empress_lovely_care_arm` history event — and `empress_love_arm` for pre-rename rows) for
auto-promotes.

## 8. Fidelity loss (verbatim)

"live-but-idle instances do NOT count as busy; 1 = one concurrently-held task across
the worker+chat pools, not one live agent."

The sweep's busy gate counts concurrently-held tasks, not live agents. No
active-agent-count metric exists and the condition language has no label selector, so
"less than 1 job" is read this way and only this way.

## 9. Who can arm (honest)

`settings_set`/`settings_clear` refuse the key from every agent seat (ari and leader
included) and `Empress_Lovely_Care` is outside the env allow-list — but that is a CONVENTION +
an AUDIT, not a structural barrier: `agents/ari/meta.json` carries `bash` and
`filesystem`, and `agents/maintenancer/meta.json` carries `system_restart`; under auth OFF
the operator PUT is refused (the new guard), yet the raw `.env` file and any
bash/filesystem seat remain reachable by construction. The house protection is the
2026-12-23 spec (arming is the Emperor's act) plus the audit lines, not a capability
fence. A network-level guard is out of this lane's scope.

## 10. Pending ratifications

- §9.1 of the plan: the `--operator-attested` deviation (the Emperor ratifies that the
  Empress basis may pass `--operator-attested` to the unmodified `promote.sh`). Until
  ratified, the Empress promote path MUST NOT be armed (the flag stays OFF).
- §9.2: the fidelity acknowledgement (§8 above).
- §9.3: the auth-off DB-ARM refusal (the Emperor may relax it; if not given, the
  refusal stands as shipped).
- **Arming hold (front door, 2026-12-27):** until the Ari Room rebuild ships (v0.33.1), an ARMED flag makes the every-two-hours sweep post into TODAY's room — member cap + a failing seat re-assert, `@` to a completed seat bounces — so arming before v0.33.1 is NOT recommended; the sweep's board note remains the home of record either way.

## 11. Room-side dependencies (inputs to the room-improvement lane)

The sweep's room post degrades to a typed status when the room is unavailable; the board
note remains the home of record. Known room-side constraints that the room-improvement
lane owns:

- member cap + seat re-assert failing;
- a live Ari root that lost its seat (wi-e7a904a6);
- nudge unread-count including the author's own posts.
