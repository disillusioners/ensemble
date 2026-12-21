# Runbook — RAG Dependency Health Probe (periodic read-only probe + alert)

**What this is.** A periodic, READ-ONLY operator probe + alert for the RAG
(LightRAG) dependency — the SAME dependency the daemon's boot gate checks
(`RAG_IS_REQUIRED`). It tells you when the RAG host is down while the daemon is
still alive, or while it is crash-looping, instead of the system learning about
the outage at the first failed boot.

**What it is NOT (the one-line version).** It is not a change to the boot gate,
not a change to `RAG_IS_REQUIRED`, and not a change to any daemon start-up path.
The boot gate is UNCHANGED and stays STRICT (Emperor's ruling, 2026-12-21).
This instrument only removes the BLINDNESS.

**Who runs it.** A user-bus systemd timer (60 s cadence). Installing/enabling the
unit is an operator step — this module installs, enables and starts nothing.

**Quick reference.**

| Need | Lever |
|---|---|
| Stop the probe entirely | `systemctl --user disable --now ensemble-rag-health-probe.timer` |
| Silence the ari-seat (chat) leg only | `ENSEMBLE_NOTIFY_USER_ENABLED=false` (the ari-room leg continues; to silence both, stop the probe) |
| Dry run | `--capture-only` (or `RAG_HEALTH_CAPTURE_ONLY=1`) |
| State file | `$XDG_STATE_HOME/ensemble/rag-health-state.json` (else `~/.local/state/ensemble/rag-health-state.json`) |
| Full-outage detection bound | ~3–4 minutes |
| Fidelity-only break detection bound | ~9 minutes |

---

## 1. What it is

A periodic, read-only probe and alert for the RAG (LightRAG) dependency — the
**same** dependency the daemon's boot gate checks. The boot gate is **unchanged**
and stays **strict** (Emperor's ruling, 2026-12-21); this instrument only removes
the **blindness**.

- **Read-only.** Two probe shapes: `GET {base}/health` and `POST {base}/query/data`
  in the exact auto-test shape. No write ever reaches the RAG host.
- **Alert-only.** It pages the ari seat and posts once in the system ari room. It
  changes no daemon state.
- **Daemon-independent.** It runs from a user-bus systemd timer and keeps its
  counters in a state file on disk — not in the daemon process, not in the DB.

## 2. Paths

| Path | Role |
|---|---|
| `daemon/rag/health_probe.py` | Probe core: config load, the two probe shapes, streak counters, state file. |
| `daemon/services/rag_health_delivery.py` | Delivery: the ari-seat leg (house `notify_user`) and the ari-room leg (`RoomChatService.append_message`), plus the capture seam. |
| `scripts/maintenance/rag_health_probe.py` | Runner: thin CLI over the probe core (flags in §3). |
| `tests/manual/rag-health-probe/ensemble-rag-health-probe.service` | systemd user unit (one probe run) — NON-SHIPPING repo artifact. |
| `tests/manual/rag-health-probe/ensemble-rag-health-probe.timer` | systemd user timer (60 s cadence) — NON-SHIPPING repo artifact. |
| `docs/runbooks/rag-dependency-health-probe.md` | This runbook. |

The unit files are **NON-SHIPPING** repo artifacts at
`tests/manual/rag-health-probe/` — they are **NOT** part of the release
payload. Installing or enabling them on a host is an **operator action**, run
from the SOURCE CHECKOUT:

```bash
install -m 0644 tests/manual/rag-health-probe/ensemble-rag-health-probe.service \
    ~/.config/systemd/user/ensemble-rag-health-probe.service
install -m 0644 tests/manual/rag-health-probe/ensemble-rag-health-probe.timer \
    ~/.config/systemd/user/ensemble-rag-health-probe.timer
systemctl --user daemon-reload
systemctl --user enable --now ensemble-rag-health-probe.timer
```

The proof harness is dev-only at `tests/manual/rag-health-probe/rag_health_probe_proof.py` and runs via `test/packs/rag_health_probe_reverify.sh`.

## 3. Config

### Environment — read from the daemon `.env`

The probe reads the **same seam the boot gate uses**; the host is **never
hardcoded**.

| Var | Meaning |
|---|---|
| `LIGHTRAG_HOST` | Base URL of the RAG host. Observed live default: `https://rag.mtri.app`. |
| `LIGHTRAG_API_KEY` | API key for the fidelity POST. **The probe never prints the api key** — not on stdout, not in `--json` output, not in alerts or the capture file. |
| `LIGHTRAG_WORKSPACE` | Workspace id used by the fidelity POST body. |
| `LIGHTRAG_TIMEOUT` | Per-request timeout for the probes (default `120` s). |

### The env allowlist the runner applies

The runner does **not** hand the whole `.env` to the process. It copies an
explicit allowlist into the probe's environment:

| Var(s) | Applied for | What breaks if it is missing |
|---|---|---|
| `LIGHTRAG_HOST`, `LIGHTRAG_API_KEY`, `LIGHTRAG_WORKSPACE`, `LIGHTRAG_TIMEOUT` | the two probe shapes | No host ⇒ exit 3 (configuration error). No api key / workspace ⇒ the fidelity POST runs unauthenticated (a `401` on the auth-gated host) — the probe reports a fidelity failure it cannot distinguish from a real outage cause. |
| `SYSTEM_ENCRYPTION_KEY` | decrypting the chat source's stored credentials (the ari-seat leg) | The ari-seat leg cannot decrypt the live Fernet credentials of the `my-discord-bot` source row ⇒ it degrades to a typed "unavailable" outcome and the chat leg never sends. |
| the whole `ENSEMBLE_NOTIFY_USER_*` family (`_ENABLED`, `_MAX_PER_HOUR`, `_MIN_INTERVAL_SECONDS`, `_TIMEOUT_SECONDS`, `_MAX_CHARS`) | the house `notify_user` gates on the ari-seat leg | With none of them applied the kill-switch is **inert**: `ENSEMBLE_NOTIFY_USER_ENABLED=false` would have no effect, and the hourly budget / size cap would silently fall back to defaults instead of the configured ones. |

The systemd unit additionally declares `EnvironmentFile=` for the same file as
**defense in depth** — if the runner's allowlist ever loses a name, the unit's
environment still carries it. The allowlist is the primary path; the unit is the
belt.

### Which `.env` — live vs dev (measured against the live prod DB, `ensemble_prod` @ 10.44.0.2)

| File | Environment | Key values |
|---|---|---|
| `/home/nea/agents-ensemble/.env` | **LIVE daemon environment** | `POSTGRES_HOST=10.44.0.2`, `POSTGRES_DB=ensemble_prod`, `RAG_IS_REQUIRED=true`, `LIGHTRAG_HOST=https://rag.mtri.app` |
| `/home/nea/ensemble-src/.env` | **DEVELOPMENT environment** (the repo checkout's own) | `POSTGRES_HOST=127.0.0.1`, `POSTGRES_DB=ensemble_dev`, `RAG_IS_REQUIRED=false` |

The two files carry the **same `LIGHTRAG_HOST`**, so **detection is unaffected**
by which one the probe reads — but **delivery is not**: a delivery run against
the dev environment lands in the **DEV ari room** and the **DEV ledger**, and the
front door would never see the alert.

**The systemd unit therefore names the live env file EXPLICITLY:**
`--env-file /home/nea/agents-ensemble/.env`. An operator must point `--env-file`
at the **LIVE daemon environment**; pointing it at the dev checkout's `.env`
**silently alerts into the dev database**.

### Database connection (measured)

The live `.env` carries the **`POSTGRES_*` family, NOT `DATABASE_URL`**. The
runner's engine builder falls back to `POSTGRES_HOST` / `POSTGRES_DB` /
`POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_PORT`, so a `DATABASE_URL` is
**optional**.

### Runner flags

| Flag | Meaning |
|---|---|
| `--env-file` | Path to the daemon `.env` to read (default: the daemon's own `.env`). |
| `--state-file` | Override the durable state path (see §5). |
| `--host` | Override `LIGHTRAG_HOST` for a single run (diagnostics only). |
| `--interval` | Seconds between cycles (default `60`). |
| `--threshold` | Consecutive failures **per check** before the alert fires (default `3`). |
| `--fidelity-every` | Run the fidelity probe every Nth cycle (default `3`). |
| `--capture-only` | Dry run: evaluate and persist state, deliver into the capture seam instead of the real surfaces. |
| `--capture-file` | Capture output path (implies capture-only). |
| `--json` | Emit one JSON status line per cycle (machine-readable; scripts and evidence). |

## 4. Interval + threshold

- **Interval:** 60 s per cycle.
- **Threshold:** 3 consecutive failures **PER CHECK**. The health streak and the
  fidelity streak are **independent** counters — a fidelity break does not
  consume the health streak, and vice versa.
- **Fidelity cadence:** every 3rd cycle.

### Request rate

Per 3 cycles the probe issues **2 health GETs + 1 fidelity POST** — that is
**60 requests/hour**, of which **20 are the fidelity POST**.

### Detection bound

| Break | Bound | Why |
|---|---|---|
| Full outage (`/health` down) | **~3–4 minutes** | Three consecutive failed health checks at the 60 s cadence, plus alert delivery latency. |
| Fidelity-only break (an auth/workspace `401`, or a `/query/data` `500` while `/health` is `200`) | **~9 minutes** | Three consecutive failed fidelity checks at the 180 s cadence (3 × 180 s = 540 s), plus up to one fidelity period of cycle-alignment slack. |

### The two probe shapes

1. **`GET {base}/health`** — the cheap primary. No body, no auth material in the
   URL.
2. **`POST {base}/query/data`** — the fidelity check, in the **exact auto-test
   shape** the boot gate uses. This is the only shape that can see an
   auth/workspace break (a `401`) or a query-path `500` while `/health` still
   answers `200`.

### Recovery (edge-triggered — BOTH streaks must be healthy)

The alert is edge-triggered and so is the recovery: while an alert is active, a
recovery notice is emitted **only when BOTH streaks are healthy** (health and
fidelity). A **PARTIAL** outage therefore does **not** oscillate: if `/health`
answers `200` again while the fidelity POST is still failing, no recovery fires
(and no fresh alert has to re-arm afterwards). That matters because the ari room
is the house's ALWAYS surface and is **uncapped** per alert episode boundary — a
flapping alert → recovery → alert sequence would spam it. After a recovery both
streaks reset, so a NEW outage must re-arm from zero.

### Justification against the measured 2026-12-21 outage

The 2026-12-21 incident was an external RAG outage at `rag.mtri.app`. With
`RAG_IS_REQUIRED=true` the daemon refused **every** boot: **336 failed boots over
4h10m** (05:59:29Z → 10:10:13Z). That is a boot attempt roughly every 45 seconds,
each carrying its own auto-test against the same host — and the system still
learned about the outage only at the first failed restart.

Against that, the probe's 60 requests/hour (40 health GETs + 20 fidelity POSTs)
is noise — and it is the traffic that would have surfaced the outage in minutes
(§8).

## 5. State file

**Exact durable path:**

```
$XDG_STATE_HOME/ensemble/rag-health-state.json
```

If `XDG_STATE_HOME` is unset:

```
~/.local/state/ensemble/rag-health-state.json
```

- **Atomic write:** tmp file + `fsync` + `os.replace`. A crash mid-write never
  leaves a torn state file.
- **What survives a daemon restart:** the consecutive-failure counters (health
  and fidelity), the alert flag, and the first/last-failure timestamps. The probe
  is designed to survive the outage it reports.
- **Deliberately NOT a DB row.** The probe must work with the daemon dead; a DB
  row would make it depend on the very thing whose death it reports.
- A missing file is a fresh start: counters at zero, no alert armed.

## 6. Notification surfaces

Exactly **two**:

1. **The ari seat chat** — via the house `notify_user` pipeline
   (`daemon/tools/notify_user.py::_notify_user_impl`). The kill-switch
   `ENSEMBLE_NOTIFY_USER_ENABLED`, the per-destination hourly budget and the
   `notify_audit` ledger are the house's, unchanged. The probe carries no
   delivery stack of its own.
2. **ONE post in the system ari room** — via `RoomChatService.append_message`.
   One post per alert episode: the state file's alert flag suppresses repeats
   until the check recovers (or the state file is removed, §7). Recovery is
   edge-triggered on **BOTH** streaks being healthy (§4), so a partial outage
   cannot oscillate alert → recovery → alert against the uncapped room.

**What is verified, and what is not (read this before trusting the surfaces):**

- **(i) Resolution — verified (read-only).** Against the live database
  (`ensemble_prod` @ 10.44.0.2): the system ari room is active
  (`kind=ari_room`, room_id `70212319-32b5-4562-9ce4-de16f96805d7`), the chat
  source `my-discord-bot` is registered, and 14 chat-bound ari instances are
  present. The `notify_user` bounds resolve to `enabled=true`,
  `max_chars=2000`. This is a **DB-read** claim: both legs can RESOLVE their
  destination.
- **(ii) Credential decrypt — works when `SYSTEM_ENCRYPTION_KEY` is present.**
  The ari-seat leg decrypts the source row's stored credentials with the house
  Fernet path. The runner now applies `SYSTEM_ENCRYPTION_KEY` from the env file
  (§3), and the delivery module is covered by a production-shaped Fernet unit
  test. Without the key the leg cannot decrypt and degrades to a typed
  "unavailable" outcome.
- **(iii) The actual SEND is NOT exercised end-to-end by this lane.** Every run
  made here was **capture-only** (`--capture-only`, §6 capture seam): the
  payload was recorded, never delivered to Discord or appended to the room.
  Neither leg has been proven to deliver a message to a real destination.
  Treat the surfaces as **resolved and decrypt-capable, not send-proven**.


**Delivery caveat (the outage case):** the ari-**SEAT** leg is delivered by the
**probe process itself over Discord REST**, because the daemon — which owns the
Discord gateway — is down. The ari-**ROOM** leg is a **plain DB write** and is
unaffected by the daemon being down.

The `room_post` **TOOL's** membership gate and per-turn post budget are
**tool-level** and do **not** apply to a system alert: the room leg is a
service-level append, not a tool call — no tool authorization and no per-turn
budget is in play.

### Capture seam (dry run / proof)

`--capture-only`, `RAG_HEALTH_CAPTURE_ONLY=1`, or `RAG_HEALTH_CAPTURE_FILE=<path>`
route both legs into a capture file instead of the real surfaces. The mutation
proof uses this seam, so the **real user is never paged**.

## 7. How to disable / silence

Three levers, broadest first:

1. **Stop the timer** — stops the probe entirely:

   ```bash
   systemctl --user disable --now ensemble-rag-health-probe.timer
   ```

2. **The notify_user kill-switch** — silences the ari-seat (chat) leg only:

   ```bash
   ENSEMBLE_NOTIFY_USER_ENABLED=false
   ```

   The ari-seat leg stops. The **ari-room leg continues** — the room is the
   house's ALWAYS surface. To silence BOTH, stop the probe (§7 lever 1).

   This lever **genuinely reaches the probe** because the runner applies the
   whole `ENSEMBLE_NOTIFY_USER_*` family from the env file (§3). If the family
   were not applied the switch would be inert.

3. **`--capture-only`** — a dry run: the probe evaluates and persists state but
   delivers into the capture seam.

### Exit codes (the runner's)

| Code | Meaning |
|---|---|
| `0` | A cycle completed — **including** an alert or recovery transition (a detected outage is a SUCCESSFUL probe, not a tool failure). |
| `1` | Unexpected internal error (a sibling module missing, or a delivery error). |
| `2` | Usage error (argparse). |
| `3` | Configuration error — no `LIGHTRAG_HOST` in the env file and no `--host`. |
| `4` | A notice was due, capture is off, and **NO surface delivered it** — every surface refused or failed. |

**Re-arming, stated plainly:** removing the state file **re-arms the alert** —
the next failure starts a fresh streak. Deleting the state file is not a durable
silence; it forgets the current episode only.

## 8. Outage coverage (the honest statement)

The probe runs in a **user-bus systemd timer**, so it keeps running **while the
daemon is dead**. In the 2026-12-21 scenario the timer would have detected the
RAG outage **within minutes of 05:59Z**, instead of the system learning about it
at the first failed restart.

Both front-door surfaces resolve on the live database (§6): the system ari room
is active and the `my-discord-bot` chat source is registered, so the alert has
somewhere to land while the daemon is dead.

**The residual gap, stated plainly:**

- The **user bus dies with the user session** — a logged-out session means no
  timer. The **system bus** is the operator's alternative for a
  session-independent probe (not installed by this module).
- The **probe is only as live as its `--env-file`.** The unit names
  `/home/nea/agents-ensemble/.env` (the LIVE daemon environment) explicitly. An
  operator who points it at the dev checkout's `.env` still gets detection (same
  `LIGHTRAG_HOST`) but an alert that lands in the **DEV ari room and the DEV
  ledger** — the front door never sees it (§3).
- The **ari-seat leg is delivered by the probe process itself over Discord
  REST**, because the daemon — which owns the Discord gateway — is down.
- The **ari-room leg is a plain DB write** and is unaffected by the daemon being
  down.

## 9. The gate question (report-only — change nothing)

The boot gate is **strict** by the Emperor's ruling of 2026-12-21, and this
instrument **does not touch it**.

Open question recorded for the front door: with `RAG_IS_REQUIRED=true` a dead RAG
host refuses **every** boot (336 in 4h10m). The operator's only levers today are
to **fix the RAG host** or **flip `RAG_IS_REQUIRED`**. The probe only shortens
the **time to know**. No degrade path is proposed here.

## 10. What it is not

- Not a corpus check.
- Not a document query.
- Not a write to the RAG host.
- Not a change to `RAG_IS_REQUIRED`.
- Not a change to the boot gate.
- Not a change to any daemon start-up path.
- Not a release.
