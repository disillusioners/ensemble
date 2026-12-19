# Deliverable 4 — PROVE `satellite-exec` env assembly

**Commission:** PHASE 0 (part B), SATELLITES build, project agents-ensemble.
**Owner:** coder (this lane). **Status:** PROVEN (fenced rig).

## Scope & fences

- Worktree: `/home/nea/ensemble-src-wt-satellites-build` (branch `feature/satellites-build`).
- Sidecar bind: `127.0.0.1:19872` (fenced). NEVER `9850/9851/9852`; never contacted the live sidecar (`192.168.1.151:9850` left untouched — verified still listening, untouched).
- Pins applied: `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`, `ENSEMBLE_RAM_GUARD=0`.
- No git commit, no promote, no daemon restart, no systemctl on ensemble-* units, no writes to `/home/nea/ensemble-src`.

## Chosen paths (design did not pin a source path)

- Package: `daemon/satellites/`
  - `daemon/satellites/__init__.py`
  - `daemon/satellites/manifest.py` — manifest/data layer: 19 allow-list NAMES + unit-owned VALUES.
  - `daemon/satellites/env_assembly.py` — house `.env` loader + `assemble_child_env()` + W6 self-assertion.
  - `daemon/satellites/satellite_exec.py` — prototype entry (`python -m daemon.satellites.satellite_exec`).
- Unit test: `tests/unit/test_satellites_env_assembly.py` (16 tests, all pass).
- Proof script: `test/packs/satellites_phase0_env_proof.sh`.
- Findings: this file.

## Manifest/data layer

- Allow-list (19 names) copied verbatim from `scripts/systemd/ensemble-views` `ALLOWED_ENV_NAMES` (lines 137–157).
- Unit-owned names (6) from `UNIT_OWNED_ENV_NAMES` (lines 178–186): `ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE`, `ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST`, `ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT`, `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES`, `ENSEMBLE_RAM_GUARD`, `ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL`.
- Manifest additions (per D3): `MALLOC_ARENA_MAX=2`, the sweep/guard pins (`"0"`), `ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL`, `FORWARDED_ALLOW_IPS` — treated as unit-owned with values.

### Fenced rig values (NOT the live values)

The live manifest row stays `9850` per the design (D3/E11) — documented in prose only, never as machine-usable data in this prototype (so the prototype cannot bind or contact the live sidecar):

| key | fenced value | live value (design, not used) |
|---|---|---|
| `ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST` | `127.0.0.1` | `192.168.1.151` |
| `ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT` | `19872` | `9850` |
| `ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL` | `http://127.0.0.1:19872` | `https://view.ensem.dev` |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | (five proxy IPs) |

Any deployment name other than the fenced rig row (`dev-fenced-rig`) is REFUSED (`resolve_deployment` raises `ValueError`).

## Env-assembly function

`assemble_child_env(install_dir, ...)`:
1. Inherited ambient values for allow-listed names (non-empty).
2. House `.env` load (port of `launcher.sh` `load_env_file` + `_env_strip_value`: KEY=VALUE, last-wins, `export ` prefix, comment/blank skip, invalid-key skip, `PATH` supervisor-owned → ignored, one layer of quotes, unquoted inline comments, empty == absent).
3. Unit-owned precedence: ambient (unit-stated) wins, then manifest defaults — outright override.
4. `MALLOC_ARENA_MAX` default-only (`"2"` if absent).
5. Filter to allow-list only, drop empties.
6. W6 self-assertion: built set ⊆ `env_allow ∪ env_unit_owned`, else raise `SatellitesEnvAssemblyError`.

Precedence verified: unit-owned > `.env` (allow-listed) > absent (inherited fallback). Empty value == absent.

## satellite-exec prototype

`python -m daemon.satellites.satellite_exec [--install-dir DIR] [--deployment NAME]`:
- Resolves `INSTALL_DIR` (CLI → `ENSEMBLE_INSTALL_DIR` → cwd).
- `.env`-beside-binary refusal (wrapper F-1): refuses if `.env` exists in `dirname(realpath(sys.executable))`.
- Builds child env via `assemble_child_env` (never mutates `os.environ`).
- Role guard: refuses unless `ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE == "public-surface"`.
- `chdir(INSTALL_DIR)`, then `os.execve(sys.executable, [sys.executable, "-m", "daemon"], child_env)` — spawns the satellite ONCE, env built solely from the allow-list (no inheritance). No supervisor loop.

## Proof results

### 1. Spawned fenced sidecar; /views/livez answered

Launched via `satellite_exec` (port 19872). `/views/livez` returned:
```
{"status":"degraded","role":"public-surface","enabled":true,"stale":false,"serving":false}
```
HTTP 503 (degraded because `SYSTEM_ENCRYPTION_KEY` unset → passcode substrate unavailable; still "LIVING" per D4). Bound `127.0.0.1:19872` on attempt 1.

Satellite daemon PID: `1899788` (`/home/nea/ensemble-src/.venv/bin/python -m daemon`).

### 2. /proc/<pid>/environ names ⊆ allow ∪ unit-owned

Names observed (16 of 19; 3 absent because not in `.env`/ambient: `SYSTEM_ENCRYPTION_KEY`, `ENSEMBLE_POSTGRES_ENV_OVERRIDE`, `ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT`):

```
ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES
ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL
ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST
ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT
ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE
ENSEMBLE_RAM_GUARD
FORWARDED_ALLOW_IPS
HOME
LANG
MALLOC_ARENA_MAX
PATH
POSTGRES_DB
POSTGRES_HOST
POSTGRES_PASSWORD
POSTGRES_PORT
POSTGRES_USER
```

Assertion (python): `names.issubset(allow | unit_owned)` → **PASS**. Names only — no values/secrets printed.

### 3. Main process env gains nothing

Harness (in-process): captured `/proc/self/environ` bytes + `os.environ` keys before `assemble_child_env()` and after:
- `/proc/self/environ` sha256: `13b846f6fc888093aff25cf100f43607d6d84a5babb4f2d8232a4da496295307` (before == after) → **byte-identical**.
- `os.environ` keys: unchanged.
- `assemble_child_env` returns a NEW dict; never mutates `os.environ`.

### 4. No secret material on argv

Satellite cmdline: `/home/nea/ensemble-src/.venv/bin/python -m daemon` (no env, no `--setenv`, no secrets). Launcher/parent shell cmdlines contain the launch env vars but NOT the `POSTGRES_PASSWORD` value (verified by `grep -qF` of the actual secret value against every cmdline). **PASS** (method: `tr '\0' '\n' < /proc/<pid>/cmdline | grep -qF "$SECRET"` for the satellite + launcher + parent shell; result: no leak).

### 5. Unit test

`tests/unit/test_satellites_env_assembly.py` — **16 passed** in 0.54s (venv python). Covers: 19-name allow-list, unit-owned subset, allow-list-only output, dotenv override, unit-owned wins over dotenv, ambient wins over manifest, empty==absent, PATH ignored, precedence chain, MALLOC_ARENA_MAX default-only, W6 self-assertion refusal, assembly does not mutate os.environ, empty dotenv yields only defaults, house loader quotes/comments, resolve_deployment refuses non-fenced.

## Anything unverified and why

- `SYSTEM_ENCRYPTION_KEY` is absent from the fenced rig's `.env`, so the sidecar ran `degraded` (passcode substrate unavailable). This is expected for the fenced rig and does not affect the env-assembly proof; the allow-list still carries the name. A full `serving` health would require a `SYSTEM_ENCRYPTION_KEY` in the `.env` (not done here to avoid handling key material).
- `ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT` absent (not in worktree `.env`) → trusted-front defaults; harmless.
- The live manifest row (9850 / `https://view.ensem.dev` / five proxy IPs) is documented in prose only, never machine-usable, per the fence. Phase 1 will embed the full manifest with the live row.
- `data/ensemble.json` was created as a tier-1 DB-resolution prerequisite (gitignored) so the fenced daemon could boot without `ENSEMBLE_DB_AMBIENT_ALLOW`; it is a runtime artifact, not a deliverable.
- The other coder's files (`test/packs/satellites_phase0_rig.sh`, port 19861) were NOT touched.

## Cleanup

Sidecar process (PID 1899788) terminated; port 19872 free (verified `curl` → 000). All processes started by this lane were stopped.
