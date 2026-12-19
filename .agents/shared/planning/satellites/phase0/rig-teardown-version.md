# SATELLITES Phase 0 — rig, teardown, version-resolution findings

**Date:** 2026-12-19 · **Worktree:** `/home/nea/ensemble-src-wt-satellites-build` (`feature/satellites-build`) · **Slice owner:** coder (rig + measurement + prototype = deliverables 2, 3, 4b)
**Status:** ALL THREE DELIVERABLES RUN. Stage only (no commit, no promote, no daemon restart, no systemctl).

## Ports chosen / used

| Port | Use | Notes |
|---|---|---|
| **19861** | fenced sidecar bind (127.0.0.1) | this slice's port; 19872 belongs to the other coder |
| 8079 | main smoke bind | pinned via `PORT=8079` (see finding F3) |
| 9850/9851/9852 | **never configured, never touched** | 9850 holds the LIVE satellite pid 941855; read-only `/proc` inspection only (and it was never signalled) |

## Exact entry invocation

Sidecar (the standalone entry): `python -m daemon` from the worktree cwd with
`ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE=public-surface` → role dispatch in `daemon/__main__.py:1055-1057`
→ `_serve_public_surface` (`:796`) → uvicorn on `ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST/PORT` (127.0.0.1:19861).
Interpreter: `/home/nea/ensemble-src/.venv/bin/python` (the sanctioned READ-ONLY main venv; the worktree
`.venv` was created at setup but lacks uvicorn). `PYTHONDONTWRITEBYTECODE=1` is set so no bytecode is
written into the main checkout (verified: `daemon/__pycache__` in the worktree only).
Main smoke: same command WITHOUT the public-surface pins, `PORT=8079` pinned.

Pinned in every launch: `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`, `ENSEMBLE_RAM_GUARD=0`.
Ambient env is scrubbed per variable (`env -u K1 -u K2 …`), never `env -u PREFIX_*`.

## Deliverable A — the rig

`test/packs/satellites_phase0_rig.sh` (self-contained per invocation: start → observe → SIGTERM → measure).
Subcommands: `cycle`, `measure-teardown N`, `prototype`, `drain-probe`, `smoke-main S`, `clean`.
`test/packs/satellites_phase0_version_proto.sh` = the E13 version-resolution prototype (deliverable C).

Fences in code: FORBIDDEN_PORTS refuses 9850/9851/9852 in any rig configuration; no systemctl verbs;
refuses to run when the worktree root is live-shaped (`/home/nea/agents-ensemble`, `/home/nea/ensemble-src`,
`/releases/`); FAKE_HOME is a `mktemp -d` under `/tmp/satellites_phase0` and cleanup only removes a
literal `fakehome-*` path (escape guard); runtime state lives only in `/tmp/satellites_phase0`.
The fence for identity is the worktree `.env` (`ENSEMBLE_SELF_ENV=dev`, `ensemble_dev`, `DAEMON_PORT=8079`).

### PHYSICAL IDENTITY GATE (C1) statement

C1 requires `sys.frozen` AND `sys.executable.resolve()` under `<self_root>/releases/<ver>/ensemble-prod`.
In THIS rig `sys.frozen` is **False** (source mode, `python -m daemon`) → the gate **CANNOT pass**; in the
real ensure it would be `skipped-gate` (NC10) and nothing else would run. The rig does not fake it.
The closest fenced proof available without a frozen build is the read-only `/proc` comparison on the
LIVE frozen satellite (pid 941855): `readlink /proc/941855/exe` = `/home/nea/agents-ensemble/releases/v0.32.90/ensemble-prod`
(under the install's `releases/<ver>/`), while its `cmdline` says `.../current/ensemble-prod` and its
cwd is the install root. That demonstrates exactly the C1 shape (`exe` under `releases/`) versus the
source-mode shape (`exe` = the uv interpreter), with no build and no signal.

## Deliverable B — SIGTERM teardown measurement

Command: `test/packs/satellites_phase0_rig.sh measure-teardown 7` (= `kill -TERM <pid>`; wall time =
SIGTERM → `/proc/<pid>/stat` gone, 20 ms poll, starttime-guarded). Runs 2026-12-19 ~11:2x UTC.

| run | samples (ms) | min | median | max | mean |
|---|---|---|---|---|---|
| 1 (N=7, primary) | 252 230 223 218 239 265 224 | **218** | **230** | **265** | 235 |
| 2 (N=7) | 266 158 206 232 259 230 218 | 158 | 230 | 266 | 224 |
| 3 (N=5) | 211 169 221 222 224 | 169 | 221 | 224 | 209 |

All three sets agree: **teardown ≈ 0.16–0.27 s, median ≈ 0.22–0.23 s**. This is uvicorn's default
teardown (no explicit SIGTERM handler in `daemon/standalone_public_lifespan.py`; the lifespan shutdown
runs after uvicorn's drain). Boot to livez was ~6–8 s in every sample.
**Informs E13:** the plan's 10 s grace is > 30× the measured teardown; `TimeoutStopSec=90` is far away.
The measured number is the drain bound's basis.

**In-flight completion** (`drain-probe`): a keep-alive `/views/livez` loop with SIGTERM fired mid-loop
(after response 3): `responses_total=40..50`, `responses_completed_after_sigterm=38..48`, and the
process exited **134–135 ms** after SIGTERM. The standalone surface has no slow/streaming route
(static/board/file GETs + livez), so the keep-alive loop is the feasible shape; it shows in-flight
requests completing during the drain, but it cannot distinguish "drained" from "completed before the
loop noticed" at this granularity. A true slow-request drain test would need a sleep route, which the
standalone does not have.

## Deliverable C — version-resolution prototype

`test/packs/satellites_phase0_version_proto.sh [PID] [RELEASE_MTIME]`; pure core `verdict_for` with a
7-case self-test (ALL PASS): frozen same-release, frozen older-release, venv interpreter, " (deleted)"
suffix, foreign uid (EACCES), process-older-than-release, pid-reuse.

Live legs measured on this host:

| Case | exe leg (`readlink /proc/<pid>/exe`) | verdict |
|---|---|---|
| **source mode** (fenced sidecar, uv venv) | `/home/nea/.local/share/uv/python/cpython-3.13.15-linux-x86_64-gnu/bin/python3.13` | **unestablishable** (non-standard exe); starttime leg consistent |
| **frozen** (LIVE satellite 941855, read-only) | `/home/nea/agents-ensemble/releases/v0.32.90/ensemble-prod` | **release:v0.32.90** (start epoch 1797634582 vs release mtime 1797625696 → consistent) |

`/proc` facts Phase-1 code must handle (all reproduced by the self-test):
- **venv interpreter vs `.venv`:** a venv-launched interpreter's exe link shows the UNDERLYING interpreter (uv-managed python here), never the `.venv` path → the exe leg is unestablishable for source-mode processes; do not guess from argv (argv said `.venv/bin/python`, the exe said uv python).
- **` (deleted)` suffix:** appears after an upgrade replaces the binary; strip it before matching `releases/<ver>/`.
- **EACCES for a foreign uid:** `/proc/<pid>/{exe,stat,fd}` unreadable → unestablishable → REFUSE (fail safe), never a guess.
- **CLK_TCK / btime arithmetic:** field 22 is in clock ticks; absolute start = `btime + ticks/CLK_TCK`. CLK_TCK is 100 here but must be read (`getconf`), not hardcoded.
- **pid reuse:** starttime is the discriminator; a stale exe read for a reused pid must be rejected by the starttime leg.
- **non-frozen exe paths** (`python`, system python) → unestablishable, never a guess.

## Findings / surprises (evidence-backed)

- **F1** `readlink /proc/<pid>/exe` on a uv/venv process = the uv interpreter, NOT the venv path. The exe leg alone is unestablishable in source mode (this is the recorded 1d0ab4b6 weakness family, re-measured).
- **F2** The frozen case is clean: the live satellite's exe is `releases/v0.32.90/ensemble-prod`; argv (`current/ensemble-prod`) and cwd (`/home/nea/agents-ensemble`) both differ from the real exe → exe is the right primary leg.
- **F3** `config.yaml`'s daemon block is `port: ${PORT:-8088}` and the YAML tier BEATS the `DAEMON_PORT` env var → in source mode the main binds **8088**, not the `.env`'s 8079. The smoke pins `PORT=8079` to bind 8079. (Observed: without the pin, uvicorn ran on 0.0.0.0:8088.)
- **F4** A first boot on the ambient-POSTGRES tier without `data/ensemble.json` is refused (`DB RESOLUTION REFUSED (rogue-containment)`) unless `ENSEMBLE_DB_AMBIENT_ALLOW=1`; the rig pins it. The main smoke, which carries `data/`, does not strictly need it (harmless).
- **F5** The worktree `.venv` exists but lacks uvicorn → the main venv (read-only, sanctioned) is the only usable interpreter here.
- **F6** Main source-mode boot→readyz took **34.1 s** (median house figure ~13 s; this run booted against `ensemble_dev` and processed real queued work) and readyz→exit after SIGTERM was **828 ms**.

## Not verified, and why

- **C1 gate passing:** impossible in source mode (`sys.frozen` False) without a frozen build; not faked.
- **Satellite under a transient systemd unit / `User=` to itself / polkit:** needs systemd verbs, forbidden in this commission.
- **`sweep-main` against the live unit:** forbidden; only the fenced source-mode main was smoked.
- **A true slow-request drain:** no slow route exists on the standalone surface.
- **The 19861 sidecar with `SYSTEM_ENCRYPTION_KEY`:** the worktree `.env` does not carry it, so the passcode substrate degrades (WARN) and livez answers 503 `degraded`; that is a valid LIVING shape and is what was measured.
