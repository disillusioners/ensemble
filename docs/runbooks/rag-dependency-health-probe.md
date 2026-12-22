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
| State file | `$XDG_STATE_HOME/ensemble/rag-health-state.json` (else `~/.local/state/ensemble/rag-health-state.json`) — **override it with `RAG_HEALTH_STATE_FILE`, identically for BOTH legs (§11)** |
| Silence the IN-DAEMON leg only | `ENSEMBLE_RAG_HEALTH_PROBE_ENABLED=0` (the transitional kill switch — deployment step 1; removed as step 5, §12) |
| Degraded-lock WARNING cadence | `RAG_HEALTH_LOCK_DEGRADED_WARN_SECONDS=<seconds>` (default `300`) — **`0` means NO LIMIT / ALWAYS WARN, never silent**; a large value (e.g. `86400`) warns once a day || Check that an alert would actually land | `--check-surfaces` — read-only, sends nothing; exit 0 = every surface resolves, exit 5 = at least one does not (§13) |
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
| `daemon/rag/health_probe_ownership.py` | The SHARED ownership protocol: the lease reader, the cross-process lock, the state-path resolution and the pending/deferred-clear helpers. **Both legs import it — neither re-implements it.** |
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
| `RAG_HEALTH_STATE_FILE` | **MANDATORY** — the shared latch file (both legs). See §11. |
| `RAG_HEALTH_PENDING_GRACE_SECONDS` | The pending-notice grace window (default `300` s). See §11. |
| `RAG_HEALTH_LOCK_DEGRADED_WARN_SECONDS` | Rate limit for the **degraded-lock** WARNING (default `300` s). **`0` ⇒ NO LIMIT / ALWAYS WARN — never silent** (a behavioural change: `0` used to mean silence, so an operator who set it will now see a warning on every degraded cycle). The limiter rate-limits the WARNING LINE only — the `lock_degraded` reason rides **every** degraded receipt, and the clear stays **refused** under a degraded lock. To go quiet, set an explicit period (e.g. `86400`). || `RAG_HEALTH_CAPTURE_ONLY` | `1` ⇒ every notice is CAPTURED, never sent. A **silent dead alert** — the runner warns on stderr when it is set. |
| `RAG_HEALTH_CAPTURE_FILE` | Where the capture seam writes (the runner's `--capture-file` sets it). |
| `RAG_HEALTH_TEST_ROOM_ID` | Post to THIS room instead of the active system ari room — the **test-room override** for the real-send proof. Never production. |
| `ENSEMBLE_RAG_HEALTH_PROBE_ENABLED` | `0` ⇒ the IN-DAEMON leg does not register itself (the transitional kill switch, deployment step 1). It is **not** read by the out-of-daemon runner. |
| `ENSEMBLE_NOTIFY_USER_*` | The house notify knobs (the whole family is applied — see the allowlist below). |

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
| `--env-file` | Path to the daemon `.env` to read (default: the repo checkout's own `.env`). |
| `--state-file` | Override the durable state path (see §5 and §11). The unit passes it EXPLICITLY. |
| `--host` | Override `LIGHTRAG_HOST` for a single run (diagnostics only). |
| `--interval` | Seconds between cycles (default `60`). |
| `--threshold` | Consecutive failures **per check** before the alert fires (default `3`). |
| `--fidelity-every` | Run the fidelity probe every Nth cycle (default `3`). |
| `--capture-only` | Dry run: evaluate and persist state, deliver into the capture seam instead of the real surfaces. |
| `--capture-file` | Capture output path (implies capture-only). |
| `--check-surfaces` | Resolve the delivery surfaces WITHOUT sending anything (the operator precheck, §13). Exit `0` = every surface resolves, `5` = at least one does not. |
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

4. **The in-daemon leg's kill switch** — `ENSEMBLE_RAG_HEALTH_PROBE_ENABLED=0`
   unregisters the IN-DAEMON leg only (the out-of-daemon runner keeps
   probing). It exists for the deployment order (§12): it is the control
   that prevents the transitional DOUBLE ALERT while the checkout is still
   stale. **It is transitional**: it is REMOVED as deployment step 5, and
   that removal is a TRACKED operator action — see §12.

### Exit codes (the runner's)

| Code | Meaning |
|---|---|
| `0` | A cycle completed — **including** an alert or recovery transition (a detected outage is a SUCCESSFUL probe, not a tool failure). It is also the code for a skipped cycle (the lease stood the runner down, the lock was busy, or the min-gap guard fired). |
| `1` | Unexpected internal error (a sibling module missing, or a delivery error). |
| `2` | Usage error (argparse). |
| `3` | Configuration error — no `LIGHTRAG_HOST` in the env file and no `--host`. |
| `4` | A notice was due, capture is off, and **NO surface delivered it** — every surface refused or failed. |
| `5` | `--check-surfaces` only: at least one delivery surface did **not** resolve. Nothing was sent either way. |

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

---

## 11. The ownership protocol (both legs, ONE latch)

There are **two** probes for the same dependency:

| Leg | Where it runs | When it runs |
|---|---|---|
| **Leg A** — the in-daemon maintenance job | inside the daemon | every 60 s, while the daemon is alive |
| **Leg B** — the out-of-daemon runner | a systemd timer | every 60 s, **including while the daemon is dead** |

They share **ONE** latch file (one `alert_active`), so a transition latched
by one leg suppresses the other. Two separate latch files would re-alert
the same outage after a takeover. The shared protocol lives in
`daemon/rag/health_probe_ownership.py` and **both legs import it** —
neither re-implements it.

### 11.1 `RAG_HEALTH_STATE_FILE` is MANDATORY

Both legs resolve the latch file through ONE point: the env
`RAG_HEALTH_STATE_FILE` → else the core's default path. The unit passes it
EXPLICITLY (`--state-file "${RAG_HEALTH_STATE_FILE}"`).

> **The #1 damage mode.** If the daemon's env and the timer's env resolve
> **different** paths, the lease never stands Leg B down (≈120 requests/hour
> against a host with two outages today) and the latch **splits** — a
> **DOUBLE ALERT on every new outage**. Set the SAME value in the daemon's
> env AND in the unit's `EnvironmentFile` (the same live env file), so both
> legs read the same path by construction.

### 11.2 The lease (FAIL-OPEN) and the receipt reasons

Leg A writes an owner heartbeat (a sidecar next to the state file) after
each state save. Leg B reads it and stands down **only** for a healthy,
fresh owner; **any doubt means no owner ⇒ Leg B probes**. A dead pid, a
corrupt sidecar or a heartbeat beyond the hard-stale bound (300 s) all
mean "probe".

The receipt's `reason` carries the regime:

| Reason | Meaning | Leg B's action |
|---|---|---|
| `owner_lease` | a healthy daemon owner stands this leg down | **skipped** — no request, no state write, exit 0 |
| `lease_unreadable` | the sidecar is missing/corrupt/unparseable | probes (fail-open) |
| `lease_stale` | the heartbeat is older than the lease but the pid is alive | probes |
| `owner_dead` | the owning pid is not alive (takeover) | probes |
| `busy` | the peer holds the cross-process lock | **skipped** — exit 0 |
| `pending_clear_deferred` | the delivery succeeded but the pending could **not** be cleared under the lock (the bounded re-lock wait was exhausted) — the durable stamp was **skipped**, no unlocked write was made | the pending survives; the next process re-delivers it once after the grace |
| *(the probe's own reason)* | a normal cycle | the probe's classification, with the lease regime in brackets: `HTTP 500: ... [lease_unreadable]` |

The regime in the receipt is what tells you whether the net runs in the
healthy regime (≈60 requests/hour) or the degraded one (≤≈120 requests/hour).

**Takeover timing (D11).** A daemon death is NOT announced within a single
tick: the soft lease is 180 s, so a dead owner is still trusted until that
lease elapses — takeover takes **≈180–240 s** (the 180 s soft lease plus up
to one 60 s runner tick). The earlier "≤60 s" wording was wrong; the code's
soft-lease behaviour is the authority.

**Lease knobs (D12).** `OWNER_LEASE_SECONDS` (180) and
`RAG_HEALTH_OWNER_HARD_STALE_SECONDS` (300) are **named as env vars but
hard-coded** in `daemon/rag/health_probe_ownership.py` — they are NOT
operator-facing env vars today; changing them requires a code edit. The
owner heartbeat sidecar is a separate file named
`<state-file>.owner.json` (suffix `.owner.json`) written next to the
shared state file; it carries its own schema and its own (float) epoch
timestamp and never travels through the shared state loader.

### 11.3 The cross-process lock

Both legs take an exclusive, **non-blocking** `fcntl.flock` on
`rag-health-state.lock` (next to the state file) around
**load → probe → evaluate → save**. The loser skips the cycle
(`reason="busy"`, exit 0). The lock is **released for the delivery window**
— delivery can take seconds, and holding the lock would stall the peer.

### 11.4 The pending notice, the clearing write and the grace window

- The transition edge sets `pending_notice` (`"alert"`/`"recovery"`) and
  `pending_since` (a **whole-second epoch int**) **in the same save** that
  records the edge.
- **The clearing write:** after a successful delivery the writer **re-takes
  the lock, re-loads the state** and clears the pending **ONLY IF the
  re-loaded pending still matches the payload it just delivered** (the N1a
  predicate). The clear predicate is `delivered=True` **OR**
  `captured=True` — capture is the evidence sink. A **failed** delivery
  leaves the pending set (the retry is intended behaviour, not a storm).
- **The grace window** (`RAG_HEALTH_PENDING_GRACE_SECONDS`, default 300 s):
  an INHERITED pending (one this leg did not create) is re-delivered only
  OUTSIDE the window — the writer's delivery window is protected and
  duplicates are bounded.
- **The deferred-clear marker:** if the post-delivery re-lock cannot be
  taken, the pending is **not** cleared; the delivered payload is stamped
  as `pending_clear_deferred = "<kind>:<pending_since>"` and the **next**
  cycle clears it **without re-delivering** it. The gate **compares** the
  marker with the file's pending, and a marker that does not match is
  cleared as stale — so a dangling marker can never permanently suppress
  the alert channel.
  **The stamp is attempted UNDER THE LOCK, with a bounded retry** (the peer
  holds the flock across its own probe request, so the re-lock is polled:
  0.2 s interval, 10 s total budget). **If the lock cannot be taken
  within that budget the stamp is SKIPPED — there is NO unlocked write:**
  the pending survives without a marker and the next process re-delivers
  it **once** after the grace (a bounded duplicate — the room-post cap
  and the seat ledger bound it). An unlocked write could instead clobber
  the peer's concurrent update, and that update is a fresh alert edge: a
  **lost alert**. A bounded duplicate is the acceptable trade; a lost
  alert is not.
- **AT-LEAST-ONCE, not exactly-once.** One alert **edge** per outage (one
  `alert_fired_at`); a *delivery* may repeat when it failed, bounded by the
  grace window, the lease and the room-post cap. The guarantee is
  never-zero.

### 11.5 The kill switches

`ENSEMBLE_RAG_HEALTH_PROBE_ENABLED=0` unregisters **Leg A only** (no
heartbeat ⇒ Leg B probes). `ENSEMBLE_NOTIFY_USER_ENABLED=false` gates the
chat leg on **both** legs. The room leg is the always surface.

---

## 12. The deployment order (five steps, no ambiguity)

The deployed unit executes a **checkout** — and that checkout is a
separate tree from the one the merge lands in. Landing on `origin/latest`
does **not** put the lease/flock/pending-clearing code where the timer
executes.

> **0. INSTALL + ENABLE + START the timer.** The unit was **never
> installed** on 2026-12-21 ⇒ **zero instrument coverage**. The deployment
> is not complete until the timer is installed, enabled and running
> (`systemctl list-timers` shows a NEXT elapse).
>
> **1.** Set `ENSEMBLE_RAG_HEALTH_PROBE_ENABLED=0` on the daemon (Leg A does
> not exist yet).
>
> **2. [OPERATOR]** Advance the checkout the unit executes to ≥ the merge
> commit — **or** repoint the unit's `ExecStart` to the release tree.
>
> **3.** Verify **from the unit's own `ExecStart` path** that the lease
> **and** the deferred-clear marker are present and working:
> `grep -c owner_lease <ExecStart script>` ≥ 1 and
> `grep -c pending_awaits_clear <ExecStart script>` ≥ 1 (a Leg B shipping
> without the marker would pass an owner-lease-only check and then re-post
> every cycle), and a stand-down run from that path returns
> `reason=owner_lease` against a synthetic heartbeat.
>
> **4. [OPERATOR]** Promote — Leg A is staged (NOT yet armed; arming
>    happens at step 5 via the kill-switch removal).
>
> **5. [OPERATOR]** Remove the kill switch. **This removal is a TRACKED
> operator action**, and it is **evidenced by the state file's `cycles`
> advancing** — that is what proves Leg A is live. If step 5 is skipped,
> the goal is silently unmet, and the removal must stay on the open-actions
> list until it is evidenced.

**The transitional damage, stated plainly:** if Leg A goes live while the
runner is still stale (the kill switch removed before steps 2/3), the stale
runner **ignores the lease and the lock** ⇒ both legs probe (≤≈120
requests/hour) **and the boot-window race is open ⇒ a DOUBLE ALERT is
possible** — not merely a rate overrun. Removing the kill switch before
step 3 is the one ordering mistake that converts a rate overrun into a
double alert.

### 12.1 Repointing rules (the script path MUST move)

- The **interpreter** path (`/home/nea/ensemble-src/.venv/bin/python`) may
  stay while the dependencies are unchanged.
- The **script path MUST move** to the tree that carries the merge, and the
  moved runner **must import the core, the ownership module and the
  delivery module from that SAME tree** — the runner puts its own repo root
  first on `sys.path`, so a moved script with a stale `daemon` package
  earlier on the path would import the OLD core and split the latch. The
  runner refuses to run when the shared ownership module resolves outside
  its own tree.
- **Verify** from the unit's environment:

  ```bash
  python -c "import daemon.rag.health_probe as m, \
             daemon.rag.health_probe_ownership as o, \
             daemon.services.rag_health_delivery as d; \
             print(m.__file__, o.__file__, d.__file__)"
  ```

  The paths must be **inside the intended tree**.

### 12.2 The SYSTEM-bus recommendation (and the user-bus hole)

The user bus **dies with the user session**: a logged-out session means no
timer, no probe. On 2026-12-21 the daemon was crash-looping **and** the net
was blind — exactly the window this instrument exists for. The **SYSTEM bus
is the RECOMMENDED deployment** for a net that must survive a logout (a
user-bus unit dies at logout, leaving a crash-looping daemon with a blind
net — the 2026-12-21 zero-coverage window).

A SYSTEM-bus unit runs as **root** by default, so the service MUST carry
the daemon identity:

```ini
[Service]
User=<daemon uid>
Environment=HOME=/home/<daemon user>
Environment=XDG_STATE_HOME=/home/<daemon user>/.local/state
```

> **A SYSTEM-bus deployment without `User=` + `HOME` + `XDG_STATE_HOME` is
> NOT an acceptable deployment of this lane.** Without them the latch files
> are created **root-owned** and the shared latch **splits** — the daemon leg
> and the timer leg then write two different state files ⇒ a double alert on
> every new outage.

The same `RAG_HEALTH_STATE_FILE` must be set for the daemon env and the
unit (§11.1).

---

## 13. The operator precheck, and what the surfaces really do

### 13.1 `--check-surfaces` (read-only)

```bash
scripts/maintenance/rag_health_probe.py --check-surfaces --env-file <env> [--state-file <path>]
```

It resolves the surfaces and **sends nothing**: no Discord message, no room
post, no `notify_audit` ledger row, no state-file write. Exit `0` = every
surface resolves; exit `5` = at least one does not (the receipt's `reason`
carries the per-surface summary).

If it exits `5`, the alert would be **undelivered**: for Leg B that is
exit-4-in-the-journal (a visible dead surface), for Leg A an unread ring
entry. Run it **before** the daemon is down and the alert has nowhere to go.

### 13.2 The surfaces, precisely

- **The ari-seat leg — Discord REST ONLY.** The leg talks to the Discord
  REST API directly; it does **not** use the daemon's Discord gateway (the
  daemon owns the gateway, and the gateway is exactly what is down during
  the outage this instrument exists for).
- **`agent_id="ari"`.** The notify tool is authorised for the `ari` agent
  (`NOTIFY_AUTHORIZED_AGENT`); the room post carries the house's
  system-author identity.
- **No >2000 split.** The payload body is capped at 2000 chars
  (`MAX_PAYLOAD_CHARS`), and the notify size gate **refuses** an
  over-length body — the alert is **never split** into several messages.
  One notice = one message.
- **The room-post cap** (`MAX_ROOM_POSTS_PER_HOUR`, default 4) binds **Leg A
  only** — the long-lived process. Leg B is one process per cycle and is
  **not** cap-bounded: it posts at most one room message per cycle. The
  duplicate-preventers for Leg B are the lease, the pending-clearing write
  and the grace window.
- **The test-room override** (`RAG_HEALTH_TEST_ROOM_ID`) posts to THAT room
  instead of the active system ari room — the real-send proof uses it so a
  proof never touches production.

### 13.3 `last_success_ts` — what it means

The metric family's `last_success_ts` is the timestamp of the **last
SUCCESSFUL probe**, not the last run and not the last failure. A gap in it
means "no successful probe since" — which, on a RAG outage, is the signal.
It is deliberately NOT a "last attempt" timestamp: an attempt that failed
must never make a broken dependency look alive.
