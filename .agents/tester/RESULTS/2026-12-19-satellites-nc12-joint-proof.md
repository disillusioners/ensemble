# NC12 JOINT PROOF — staged v0.32.103 supervision carve-out vs the satellites manager unit naming (2026-12-19)

**Worktree:** `/home/nea/ensemble-src-wt-satellites-precutover` (branch `feature/satellites-precutover-pin`, base `49f9cf158` = latest WITH the satellites build).
**Staged lib (read-only):** `/home/nea/<install>/releases/v0.32.103/scripts/upgrade/lib.sh` — v0.32.103 STAGED, not promoted.
**Pack:** `test/packs/satellites_nc12_joint_test.sh` (new; `cd $WT && timeout 300 bash test/packs/satellites_nc12_joint_test.sh`; internal `timeout 240`; prints `LEAF:`, `LEAF-FULL:`, `CENSUS(i|ii|iii):`, `TOKEN:`, `CLEANUP:`, `RESULT:`). Evidence: `<WT>/.ephemeral/tester/EVIDENCE/2026-12-19-satellites-nc12/` (gitignored).

## Verdict: **FAIL** (fenced-token resolution mismatch — the carve-out is REAL at the census tier but INERT for the fenced token)

### What was done (load-bearing design, no vacuous pass)
- `uv sync` in the worktree only (lazy-venv rule; canonical venv never used). FAKE install root `$FAKE` with a **copied worktree interpreter** at `$FAKE/current/<prod>` (pyvenv.cfg + lib symlink at `$FAKE`), verified with `env -i` (exe == the `$FAKE` path, `daemon` from the worktree).
- Rig satellite started THROUGH that fake exe via the fenced ensure (`--once --fenced-rig --port 19872 --env-install-dir <WT> --main-port 18080`) → `started:ok`; satellite pid **S=255160**, `readlink /proc/S/exe` == `$FAKE/current/<prod>` ⇒ **Tier-1a path equality matches** (so only the cgroup leaf can exclude it) ; unit `ensemble-satellite-views@dev-fenced-rig.service` active.
- Stray **T=255247** (`$FAKE/current/<prod> -c 'time.sleep(900)'`, cwd `$FAKE` — matches Tier-1a AND Tier-1b; in the worker's exec cgroup, not a satellite unit).
- Census `_supervision_owned_pids` (sourced read-only in a subshell; INSTALL_DIR=$FAKE), three token settings:

| call | `ENSEMBLE_SELF_ENV` | returned pids | S (satellite) | T (stray) |
|---|---|---|---|---|
| (i) | `dev-fenced-rig` (manager's token) | `[255160, 255247]` | **flagged ✗ (expected carved)** | flagged ✓ |
| (ii) | unset (→ .env → auto-derive) | `[255160, 255247]` | flagged (control ✓) | flagged ✓ |
| (iii) | `dev` | `[255160, 255247]` | flagged (control ✓) | flagged ✓ |

Census stderr (all three): `supervision: satellite carve-out REFUSED pid 255160 (leaf ensemble-satellite-views@dev-fenced-rig.service): leaf-not-satellite — pid stays owned`.

### LEAF strings (verbatim)
```
LEAF:      ensemble-satellite-views@dev-fenced-rig.service
LEAF-FULL: 0::/user.slice/user-1000.slice/user@1000.service/app.slice/app-ensemble\x2dsatellite\x2dviews.slice/ensemble-satellite-views@dev-fenced-rig.service
```

### Token-resolution comparison
- **Manager:** names the unit `ensemble-satellite-views@<token>.service` from the resolved self-env — the fenced CLI stub injects `dev-fenced-rig`; production = the same explicit/.env/auto-derived marker (`_self_env_marker`).
- **Staged lib** (`lib.sh:10249 _supervision_self_env`): `ENSEMBLE_SELF_ENV=dev-fenced-rig` → **not** in the whitelist `dev|demo|live|sandbox` (~:10260) → falls to `_supervision_self_env_auto` (:10212) → `POSTGRES_DB=ensemble_dev` ⇒ **`dev`**. Unset: `.env` at `$INSTALL_DIR/.env` (absent in `$FAKE`) → auto-derive → `dev`. `dev` → whitelist → `dev`.
- **Agreement:** **NO for the fenced token** (`dev-fenced-rig` vs `dev`). For production markers (`dev`/`demo`/`live`/`sandbox`) both sides resolve identically (whitelisted on both) ⇒ the carve-out is expected to work there. Matcher diagnostic: a hypothetical leaf `…@dev.service` **matches** (rc 0); the actual `…@dev-fenced-rig.service` does **not** (rc 1). (End-to-end `@dev`-unit proof not run — the fence restricts systemctl to the fenced satellite unit.)

### Suggested fix direction (product — NOT applied)
Admit the manager's token: e.g. derive the expected token from the leaf's own `@token` and compare against the manager-resolved token, or pass through an explicitly-set `ENSEMBLE_SELF_ENV` (non-whitelisted) when it equals the leaf token; keep the fail-closed default for unknown/mismatched tokens. Add a pin with a non-whitelisted fenced token.

### Disclosures / rig notes
- The fenced rig's assembled env cannot carry `ENSEMBLE_DB_AMBIENT_ALLOW` (not allow-listed) → a fresh `<WT>/data` makes the standalone preflight refuse (`exit 78`, "DB RESOLUTION REFUSED (rogue-containment): tier=ambient"). The pack writes `{}` to the gitignored `<WT>/data/ensemble.json` (same shape as the live install's) and removes the dir it created in cleanup.
- This daemon-child shell carries neither `XDG_RUNTIME_DIR` nor `DBUS_SESSION_BUS_ADDRESS` → `systemctl --user` silently fails; the pack exports both explicitly (a leftover satellite once held 19872 during commissioning; fixed).
- `CLEANUP: CLEAN` (units 0, 19872 free, rig dirs removed); post-run census: unit `LoadState=not-found`, no listener, no `/tmp/satellites_nc12_*` leftovers.
- Worktree state: the tester's proof packs + gate RESULTS are present and reachable (`d07458c25` contained in `feature/satellites-precutover-pin`).
