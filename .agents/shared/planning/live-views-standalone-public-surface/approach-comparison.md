# live-views standalone public surface — Approach Comparison (5 axes)

**Plan item:** ENSEMBLE-53 · **Base:** origin/latest @ `56de0a81` · **Worktree:** `/home/nea/ensemble-src-wt-live-views-standalone-public`
**Companion:** `architecture-recommendation.md` (same directory) — the decision of record.

**Question.** How does the public live-views surface move to its own port and its own process without a version-skew window, a silent base-URL mismatch, a second boot sweep, or an untested fence?

**Method.** Competitive fan-out on one dimension (process mechanism), same skill for both approaches (`system-decomposition`), plus an independent resilience pass (`resilience-design`) on the deployment lifecycle and a security pass (`security-design`) on the fence and blast radius. Axis scoring is the architect's, from the workers' evidence.

---

## 1. The three real options

| | Mechanism | Process model | Packaging | Promoted artifacts |
|---|---|---|---|---|
| **A** | Same frozen binary, **standalone public role** (role marker + role-scoped lifespan + slim app factory) | 2 processes (main + public) | none — one artifact | 1 |
| **A2** | Same binary, **second in-process listener** (the `metrics_listener` pattern) | 1 process, 2 listeners | none | 1 |
| **B** | **Separate minimal service** (own app importing only the public closure) | 2 processes, 2 binaries | new PyInstaller spec, own provenance sidecar, own unit, own config schema | 2 |

**Out of scope, and why:** "no split, privatize the port now" is not an option — it is the sequencing trap the Emperor named: while the public surface rides the main port, privatizing that port takes the public surface down with it.

---

## 2. The matrix

| Approach | Complexity | Scalability | Maintainability | Risk | Cost | Recommendation |
|---|---|---|---|---|---|---|
| **A — same binary, role-scoped lifespan** | **Med** — new role marker (`run_app.py:57-60` has no argv role today; `daemon/__main__.py:664` takes no argv), a slim app factory, a config overlay, a fence, a unit | **Med** — one public process; the lane is low-traffic, so no horizontal story is needed; the rate limiter is per-process (`daemon/services/view_passcode_service.py:1802`, LRU cap 50 k) | **High** — one artifact, one version, one promote (`scripts/upgrade/lib.sh:9464` restarts exactly one unit by name), one rollback | **Med** — the public process holds the main's DB credential + `SYSTEM_ENCRYPTION_KEY` and loads the whole binary; mitigated by the env allow-list (no LLM key needed at boot: `daemon/config.py:240`/`:271`), the role-scoped lifespan (no job claimer) and the minimal route set | **Med** — one unit, one port, two guard-table rows (`daemon/tools/_systemctl_guard.py:202-215`); RSS estimate 0.7–0.85 GiB, to be measured | **RECOMMENDED** |
| **A2 — in-process second listener** | **Low** — reuse `daemon/services/metrics_listener.py:79-150` | **Low** — one process, one failure domain; a public-surface exhaustion hits the main | **High** — no second artifact, no skew | **High** — **no isolation**: an RCE or memory exhaustion in the public handler reaches the main's in-memory agent state, credentials, engine pool and job queue; it also cannot deliver the Emperor's "own process" | **Low** — no second unit | **REJECTED** — it does not deliver the requirement, and it buys no isolation |
| **B — separate minimal service** | **High** — new spec, new unit, own config schema, an enqueue bridge, own provenance + rollback legs, own guard rows | **Med** — same posture as A for the lane's traffic | **Low** — two artifacts to promote and roll back together; a permanent skew window (the pipeline restarts one unit by name) | **Med-High** — the job-enqueue bridge is a new inter-process failure mode; the credential advantage is real only after `daemon.config` is split (it is an 11,234-line monolith whose unconditional `daemon/llm_error_classifier.py:10-15` import pulls openai + langchain_core + httpx), so "minimal import" still pays the LLM dependency cost | **High** — a second 85 MB PyInstaller **onefile** (`ensemble.spec:132`/`:139`, no `COLLECT`) with its own first-boot unpack, plus second pipeline legs | **NOT NOW** — revisit after a config split and a job-enqueue seam exist |

---

## 3. The failure modes each option buys or accepts

### A — same binary, standalone public role
| Failure mode | Accepted? | Mitigation | Residual |
|---|---|---|---|
| The public process claims an agent job and runs it with the daemon's LLM credential | **not accepted** | role-scoped lifespan: no `setup_worker_pool` (`daemon/api.py:1331`), no `JobQueueMgmtService` (`:986`), no `JobProcessor` (`:3651`); **enqueue-only** `JobQueueService` on `app.state` so the main's pool claims | none if the lifespan stays role-scoped |
| A second process reclaims a live promote txn (`daemon/services/upgrade_journal_sweep.py:3591`) | not accepted | the public role starts no upgrade-journal sweep (`daemon/api.py:4114`) and no `supervision_boot` advisory (`:418-462`) | none |
| The main's boot sweep reaps the standalone (or the reverse) | **structurally impossible** | the sweep is cgroup-scoped (`daemon/services/boot_subprocess_sweep.py:31-49`, `:469`): a separate unit = a separate cgroup; plus the unit pin `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` | a hand-started standalone from a daemon-child shell inherits the main's cgroup and becomes reapable → the unit is the only supported start path |
| A promote leaves the public surface on the old binary | not accepted | `PartOf=` + `After=` + `[Install] WantedBy=ensemble-main.service` ⇒ restart-together; plus the stale-check (version probe vs the main's `/livez`, `daemon/api.py:8014-8028`) and the inode-vs-pointer check (`daemon/__main__.py:733-739`) | the existing hand-back verifier probes `localhost` (`lib.sh:6343`) and cannot see a LAN-bound unit ⇒ a second leg is required |
| The promote-stop script TERMs the standalone (`scripts/stop-ensemble.sh:480-481`, `:521`) | **accepted until resolved** | distinct binary path / argv[0] (PyInstaller-safe? UNVERIFIED), or an explicit stop leg | a promote can take the public surface down |
| The public process holds the LLM proxy key | not accepted | the exec wrapper builds the child env from an **explicit allow-list**; the key is not needed at boot | `/proc/<pid>/environ` is same-user readable — the DB credential and `SYSTEM_ENCRYPTION_KEY` remain in the public process |
| The public process holds the **main's** DB credential | **accepted (standing residual)** | a reduced DB role is not reachable under this shape (the same process runs migrations and touches agent tables) | close it later with the minimal-service follow-on |
| An env var in the unit is silently ignored | not accepted | the yaml tier beats env (`daemon/config.py:10713-10725`, `:10734-10737`) ⇒ the role uses a documented **post-merge env tier**, and the effective values are logged with their source tier | — |

### A2 — in-process second listener
| Failure mode | Consequence |
|---|---|
| Public-surface RCE / memory exhaustion | reaches the main's agent state, credentials, engine pool, job queue — the isolation the Emperor asked for does not exist |
| Main crash | the public surface dies with it |
| Port binding | the public listener lives in the main's memory budget (717.6 MiB RSS today) with no independent limit |

### B — separate minimal service
| Failure mode | Consequence |
|---|---|
| Two artifacts, one restart path | the second binary keeps the old inode across a promote (the pipeline restarts one unit by name) ⇒ a permanent skew window unless the pipeline grows a second leg |
| Rollback | two artifacts to re-point and restart ⇒ two rollback actions, two skew exposures |
| Job-enqueue coupling | `/commit` and `/notify` need `app.state.job_queue_service` (`daemon/routers/live_view_interactive.py:618-660`); the standalone must provide an enqueue-only surface or the creator-notify fan-out is dropped (`:628-633`) ⇒ the Q&A channel becomes write-only |
| Config monolith | "minimal import" still loads openai + langchain_core + httpx through `daemon.config` ⇒ the claimed attack-surface and RSS advantage is mostly theoretical until config is split |
| Credential isolation | a reduced DB role **is** achievable here — the only thing the flip really buys |

---

## 4. What changes if the mechanism flips to B (from the security pass)

- **Unchanged in shape:** the main-process fence and its refusal token (§2 of the recommendation); the base flip and the tripwire; every auth-chain element; the client-IP derivation and the XFF topology; the truthful health semantics; the reachable sets and the ufw operator act; the edge-route requirements (only the backend port may differ).
- **Mostly eliminated:** the public route set, the SPA, `/api/**`, the metrics listener and the private lane are absent **by construction** — the minimal route set becomes structural rather than a discipline.
- **Not eliminated:** the job-enqueue reach. The enqueue-only seam and a role-scoped lifespan remain mandatory under either mechanism.
- **Genuinely gained:** the reduced DB role.

---

## 5. Decision

**A — same frozen binary, standalone public role.** It wins on **Maintainability** (one artifact, one version, one promote, one rollback — B's two-artifact promote/rollback is the axis that decides it) and on **Cost**, and its **Risk** gap versus B is closable at the mechanism level (env allow-list, role-scoped lifespan, minimal route set) for a fraction of B's operational surface. **A2 is rejected**: it delivers none of the isolation the Emperor's directive is about.

**The conditions that would reopen B:** a split of `daemon.config` into a minimal core, **and** a shared job-enqueue seam. Both are follow-on work, not cut blockers.

**Confidence: High** on the mechanism and the fence placement. **Medium** on the memory figures and on the promote-pipeline additions (both measured/verified in the implementation lane, not by the architect). **The assumption that, if wrong, would flip the recommendation:** if the role-scoped lifespan cannot be built without constructing `InstanceManager` — e.g. if the board page's `app.state.manager.board_service` (`daemon/routers/live_views.py:2171-2174`) cannot be satisfied by an engine-only shim (`daemon/manager.py:2199` constructs `BoardService(engine)`) — then A's RSS and attack-surface advantages erode and B becomes materially more attractive.
