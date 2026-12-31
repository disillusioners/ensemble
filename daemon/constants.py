"""Named constants for the agents-ensemble daemon.

All magic numbers in the codebase are consolidated here for discoverability
and maintainability. Constants are organized by category.

Leaf-module invariant: this module imports NOTHING. Constants are raw
Python literals (strings, ints, floats, frozensets, dicts) so consumers
can ``from daemon.constants import …`` without pulling in a dependency
chain. If you find yourself reaching for an import here, hoist the value
into a non-constants module and reference it from there.
"""

# ── Projects ────────────────────────────────────────────────────────────────────

# ── API Limits ──────────────────────────────────────────────────────────────────
DEFAULT_PAGE_LIMIT: int = 10  # Default pagination limit for instance/message listing
DEFAULT_JOB_LIST_LIMIT: int = 50  # Default limit for job listing
DEFAULT_SCHEDULE_EXECUTIONS_LIMIT: int = 100  # Default limit for schedule execution history
MAX_PAGE_LIMIT: int = 100  # Maximum allowed pagination limit
MAX_JOB_LIST_LIMIT: int = 100  # Maximum job list limit
MAX_SCHEDULE_EXECUTION_LIMIT: int = 1000  # Maximum schedule execution history limit
MAX_CREDENTIALS_SIZE: int = 4096  # Max bytes for credentials JSON
MAX_ERROR_LEN: int = 500  # Max length for error messages (prevents HTML flooding)
MAX_CHAT_LOCKS: int = 1000  # LRU eviction limit for per-chat locks in Telegram adapter

# Phase B: chart-image delivery platform limits (chart-image-delivery phaseB-plan §4 / §9).
# Verified at impl per architecture-recommendation.md §7 doc-verification:
#   - Discord bot upload limit: 8 MB for non-boosted tier; 25 MB with level 2+ boost.
#     Plan asserts the 8 MB conservative bound (50–300 KB payload typical — well within).
#   - Telegram sendPhoto: 10 MB, image/png+jpeg; sendDocument: 50 MB, all MIME.
#   - Slack files.uploadV2: 1 GB per file (workspace-scoped, generous ceiling).
#   - Slack initial_comment: 4000-char soft limit (verified via Slack API docs).
DISCORD_FILE_MAX_BYTES: int = 8 * 1024 * 1024   # 8 MB (Discord bot upload, conservative)
TELEGRAM_PHOTO_MAX_BYTES: int = 10 * 1024 * 1024  # 10 MB (Telegram sendPhoto)
TELEGRAM_DOCUMENT_MAX_BYTES: int = 50 * 1024 * 1024  # 50 MB (Telegram sendDocument)
SLACK_FILE_MAX_BYTES: int = 1024 * 1024 * 1024  # 1 GB (Slack file upload ceiling)
INITIAL_COMMENT_MAX: int = 4000  # Slack initial_comment soft limit (chat.postMessage text max)
CHART_IMAGE_MIME_WHITELIST: frozenset[str] = frozenset({
    "image/png", "image/jpeg", "image/gif", "image/webp",
})

# ── SSE & Streaming ───────────────────────────────────────────────────────────────
SSE_TIMEOUT_S: int = 30  # SSE event timeout (seconds)
SSE_PING_INTERVAL: int = 30  # SSE keepalive ping interval (seconds)
SSE_QUEUE_MAXSIZE: int = 50  # Max size for SSE event queue
EVENT_STREAM_POLL_INTERVAL: int = 2  # Job SSE poll interval (seconds)

# ── Mid-flight QA channel (2026-09-21, feature/midflight-qa-channel) ─────────────
# Single source of truth for the wedge-guard one-shot chain timing.
# Each link of the chain is a single future-dated Task row
# (``next_retry_at``) — NOT a periodic sweep. The chain is finite
# (3 emissions): #1 at pause time (t=0), #2 at t=+1800s, #3 at
# t=+3600s; at emission_index=3 the processor escalates (terminate +
# NotificationBroadcaster fan-out) and mints NO successor. Total
# wedge-detection window: ~60 minutes.
STUCK_HEARTBEAT_AFTER_SECONDS: int = 1800

# Wedge-guard escalation threshold: the processor terminates the asker
# and fans out to NotificationBroadcaster when the derived
# ``emission_index`` reaches this value. No successor one-shot is
# minted at or above this index.
STUCK_HEARTBEAT_ESCALATION_INDEX: int = 3

# ── Timeouts (seconds) ───────────────────────────────────────────────────────────
REQUEST_TIMEOUT_S: int = 610  # LLM request timeout (11 minutes)
INSTANCE_TIMEOUT_S: int = 60  # Instance timeout (minutes converted to seconds)
GRAPH_TIMEOUT_S: int = 300  # MainLoopBridge default timeout (5 minutes)
TASK_TIMEOUT_S: int = 300  # Default task timeout (5 minutes)
SHUTDOWN_TIMEOUT_S: int = 300  # Graceful shutdown internal ceiling (superseded by DaemonConfig.graceful_shutdown_timeout_seconds, which uvicorn enforces)
BOOT_DB_TIMEOUT_S: int = 10  # Boot preflight budget for the PostgreSQL SELECT 1 connectivity probe (exit-75 path)
CIRCUIT_BREAKER_RECOVERY_S: int = 60  # Circuit breaker recovery timeout
SSE_LOCK_RELEASE_TIMEOUT: int = 5  # Timeout for releasing locks from sync context
GIT_TIMEOUT_S: int = 10  # Git operation timeout (seconds) — used by workspace git diff tracking

# ── Retry & Backoff ─────────────────────────────────────────────────────────────
DEFAULT_RETRY_COUNT: int = 3  # Default max retry attempts
MAX_RETRY_COUNT: int = 3  # Max task retries (from config)
LLM_TRANSIENT_RETRIES: int = 10  # LLM transient error retry attempts
LLM_TIMEOUT_RETRIES: int = 3  # LLM timeout error retry attempts
BACKOFF_BASE_S: int = 60  # Exponential backoff base (seconds)
BACKOFF_MAX_S: int = 3600  # Exponential backoff max (seconds)
BACKOFF_MULTIPLIER: float = 2.0  # Exponential backoff multiplier
CIRCUIT_BREAKER_THRESHOLD: int = 5  # Failure threshold before circuit opens

# ── Worker Pool ──────────────────────────────────────────────────────────────────
# WORKER_POOL_SIZE is the DEFAULT tier ONLY (settings-worker-slots, D1/D8):
# the runtime value resolves DB > env > yaml > this default at boot via the
# managed key ``limits.worker_pool_size`` (env ``LIMITS_WORKER_POOL_SIZE``);
# activation = daemon restart. It feeds the ``LimitsConfig.worker_pool_size``
# Field default (daemon/config.py), which ``PoolOrchestrator.setup`` reads.
WORKER_POOL_SIZE: int = 5  # Default-pool worker threads (default tier)
WORKER_WAIT_TIMEOUT: float = 3.0  # Worker wait timeout (seconds)
WORKER_STALE_CHECK_INTERVAL: int = 60  # Stale task recovery check interval (seconds)
STALE_TASK_CANCEL_GRACE_S: int = 10  # Grace period before cancelling stale tasks
ACTIVITY_UPDATE_INTERVAL: float = 5.0  # Activity callback update interval (seconds)

# Chat-source worker lane — CHAT_WORKER_POOL_SIZE is likewise the DEFAULT tier
# ONLY (settings-worker-slots, D1/D8): the runtime value resolves
# DB > env > yaml > this default at boot via the managed key
# ``limits.chat_worker_pool_size`` (env ``LIMITS_CHAT_WORKER_POOL_SIZE``);
# activation = daemon restart. It feeds the
# ``LimitsConfig.chat_worker_pool_size`` Field default (daemon/config.py).
CHAT_WORKER_POOL_SIZE: int = 2  # Dedicated chat-lane worker threads (default tier)

# ── LCA unverified-completion surface (7d4a3bd9 fix, Fix 1) ─────────────────
#
# DISTINCT user-facing status string rendered INSTEAD of plain
# ``completed`` on every read surface (job events, job_get, get_mission,
# FE label) when the linked instance carries
# ``completion_gate_escalated=True`` — i.e. the attestation gate ended
# the mission via ``terminal_after_bound`` WITHOUT an attested
# completion. Incident 7d4a3bd9 Episode B: the escalated completion was
# INVISIBLE at the user surface (plain ``completed``); this string makes
# the unverified shape loud. Single source of truth — the FE derives its
# badge from the same literal shape via suffix match.
COMPLETION_GATE_ESCALATED_DISPLAY: str = "completed (gate escalated — unverified)"

# Interactive-chat source prefixes (chat-source-worker-lane, D1/D10.1).
#
# Provenance (Pin 1 of the D10.1 5-pin pattern): the LEGITIMATE mint
# site for every value starting with one of these prefixes is
# ``daemon/sources/registry.py:857`` —
# ``source = f"{source_id}:{msg.external_user_id}"`` — which formats
# the adapter's registered ``source_id`` (from ``SourceCreate``) plus
# the external user id. Minting a ``telegram:`` / ``slack:`` /
# ``discord:``-prefixed source via ANY other path is a bug.
#
# Match semantics: PREFIX match (``startswith``), NOT exact-match —
# mirrors the mint shape ``telegram:<user>`` so concrete rows
# (e.g. ``telegram:alice:1``) are caught. Case-SENSITIVE — see the
# ``is_chat_source`` docstring below.
#
# Interactive-chat prefixes ONLY. ``webhook:`` / ``whatsapp:`` are
# explicitly EXCLUDED from this lane (deliberate scope decision:
# webhook ≈ CI/automation, not interactive chat) — see
# ``USER_ORIGIN_CHAT_SOURCE_TYPES`` in ``daemon/tools/upgrade_journal.py``
# for the broader FOUR-member (registry source_type) user-origin gate set;
# this tuple is the THREE-member interactive-chat lane subset (prefix-matched
# ids, a different mechanism from the registry classification). The
# asymmetry is pinned by
# ``tests/unit/routers/test_source_reservation.py::
# TestChatSourcePrefixesConstant`` and the ``is_chat_source`` helper
# pins (``webhook:gh-hook`` / ``whatsapp:1234`` → False).
CHAT_SOURCE_PREFIXES: tuple[str, ...] = ("telegram:", "slack:", "discord:")

# ── Source config listing bounds (wi-b97ec302) ────────────────────────────
# ``list_source_configs`` pages with ``ORDER BY created_at DESC LIMIT n``
# and its historical default was ``limit=100``. That cap is a page size,
# NOT a completeness contract: once inert one-shot scheduler rows (each
# re-arm writes a fresh row with a newer ``created_at`` and the row is
# never deleted) grew past 100, the oldest chat rows were evicted from
# page 1 — boot auto-start and both list surfaces silently stopped seeing
# them. Data-growth-triggered latent defect (present since the 2026-03
# default-limit wiring; NOT a release regression — the release window was
# proven exonerated by same-data repro on the prior build).
SOURCE_CONFIG_PAGE_SIZE: int = 500   # fixed page size for "read every row" scans
SOURCE_LIST_HARD_MAX: int = 1000     # safety ceiling for any single LIST page
SOURCE_CONFIG_SCAN_MAX_ROWS: int = 100_000  # anti-wedge ceiling for "read every row" page-through scans

# ── Rate Limits (messages_per_second, burst_size) ─────────────────────────────────
TELEGRAM_RATE_LIMIT: tuple[int, int] = (30, 30)  # Telegram: 30 msg/sec
WEBHOOK_RATE_LIMIT: tuple[int, int] = (100, 100)  # Webhook: 100 req/sec
WHATSAPP_RATE_LIMIT: tuple[int, int] = (10, 20)  # WhatsApp: 10 msg/sec burst 20

# ── Database ─────────────────────────────────────────────────────────────────────
DB_POOL_SIZE: int = 5  # Database connection pool size
DB_MAX_OVERFLOW: int = 10  # Database connection pool max overflow
DB_BUSY_TIMEOUT_S: int = 30  # SQLite busy timeout
CHECKPOINT_INTERVAL: int = 1  # Checkpoint interval (messages)
CHECKPOINT_TTL_HOURS: int = 168  # Checkpoint TTL (7 days)
CHECKPOINT_CLEANUP_INTERVAL_HOURS: int = 24  # Checkpoint cleanup interval

# ── Readiness grace window + leak signature (soak-gate-mcp-warmup, A1) ──
# READINESS_GRACE_HORIZON_S is the daemon's mirror of the normative
# GRACE_HORIZON_S (requirements.md §4.3 P3): ONE clock, OBSERVATION-RELATIVE
# (``grace_expires_at = first_grace_eligible_observation +
# READINESS_GRACE_HORIZON_S``). The grace is NEVER extended; there is NO
# boot-relative ceiling (the valueless ``grace_abs_ceiling_s`` is deleted).
READINESS_GRACE_HORIZON_S: float = 120.0
# The leak-signature tick threshold (requirements.md §4.4 P4). It is the
# number of consecutive ticks for the ORACLE pool's "sustained" signals:
# ``requests_waiting > 0`` sustained, and ``pool_available`` strictly
# decreasing. It is ALSO the streak-arm threshold — but the streak arm
# fires ONLY when the pool objects are UNAVAILABLE (S9), so a sustained
# busy-but-healthy burst is never classified as a leak. FIRST CUT: a
# starting proposal, not a measured value (decisions §9 Q2) — the
# predicate is deliberately fail-closed (a false leak ⇒ no grace), so an
# over-eager threshold costs grace availability, never safety.
READINESS_LEAK_TICK_THRESHOLD: int = 3

# ── Readiness boot-warm window (checkpoint-saver transient tolerance) ──
# READINESS_BOOT_WARM_WINDOW_S is the BOOT-WARM window: the span after
# the daemon boot epoch during which a GRACE-ELIGIBLE checkpoint-saver
# failure class (``pool_busy`` / ``read_timeout``) is TOLERATED instead
# of degrading /readyz. The tolerance is published, never silent
# (``detail.checkpoint_saver_boot_warm`` + a readiness warning log).
#
# MEASURED JUSTIFICATION (live evidence, ensemble-main journal, v0.31.33
# boot 2026-11-22 22:22:48Z): at 22:24:40Z — ~112s into the boot, with
# readyz already GREEN since ~22:23:53 — ONE refresh tick logged
#   "[Readiness] degraded: checkpoint_saver: sentinel checkpoint read
#    failed (checkpoint path cannot serve reads — see readiness logs)"
# with queue_max_age=1.266607s; the NEXT tick was green again (3/3 ticks
# green at 5-9ms). A green→503→green flap INSIDE the boot window is an
# auto-rollback risk at a flip ceremony: the Emperor's boot SLO
# (2026-11-21) is boot_epoch→readyz-green ≤ 120s, and a 503 inside that
# window reads as "never went green".
#
# ROOT CAUSE (measured at base 5f0eafa83): the sentinel probe RIDES the
# hot path BY DESIGN — the sentinel ``aget_tuple`` takes the saver's ONE
# asyncio.Lock, which every production checkpoint op also takes. During
# the boot-restore storm that lock is held for >0.9s, so the probe's
# inner budget expires and it returns a GRACE-ELIGIBLE class — yet the
# composite degraded anyway (the grace tracker deliberately never changes
# ready/reasons; the flip gate does not consume the grace).
#
# THE TOLERANCE IS NARROW BY CONSTRUCTION: it applies ONLY to the
# grace-eligible classes, ONLY inside the window, and it NEVER widens a
# timeout into masking a real checkpoint-path failure — an EXCEPTION
# (``hard_component_red``) and the OUTER probe timeout (``probe_timeout``)
# still degrade INSIDE the window, and after the window EVERY class
# degrades exactly as before. The probe budget is UNCHANGED (0.9s inner
# / 1.0s outer) and the sentinel keeps riding the hot path: this is a
# VERDICT-TRUTH fix, not a desensitisation of the probe.
#
# The 120.0s default mirrors the Emperor boot SLO, so the tolerance can
# never outlive the boot window the ceremony measures.
READINESS_BOOT_WARM_WINDOW_S: float = 120.0

# ── Checkpoint saver pool sizing (soak-gate-mcp-warmup, A4) ─────────────
# These are the DEFAULT tiers ONLY (house 4-tier ladder, same shape as
# WORKER_POOL_SIZE / CHAT_WORKER_POOL_SIZE above): the runtime value
# resolves DB > env > yaml > this default at boot via the managed keys
# ``limits.checkpoint_pool_max_size`` (env ``LIMITS_CHECKPOINT_POOL_MAX_SIZE``)
# and ``limits.checkpoint_pool_timeout_s`` (env
# ``LIMITS_CHECKPOINT_POOL_TIMEOUT_S``). They feed the
# ``LimitsConfig.checkpoint_pool_max_size`` / ``.checkpoint_pool_timeout_s``
# Field defaults (daemon/config.py). The boot-applied YAML Config is the
# ONLY carrier of the resolved value: the checkpointer factory receives
# the ensemble.json ``EnsembleConfig`` (NO ``.limits``), so
# ``InstanceManager.initialize`` THREADS the resolved fields explicitly
# into ``daemon/persistence.get_checkpointer`` — severed-knob repair D5
# (plan Track-1 item 5), mirroring the manager engine pool threading
# below. (Prior to the repair, ``persistence.py`` read
# ``getattr(config, "limits", None)`` off ``EnsembleConfig`` and every
# tier silently degraded to these defaults.)
#
# SIZING ARITHMETIC (decisions §3d D2 — the formula, re-derivable):
#   concurrent_checkpoint_writers = min(limits.llm_concurrency,
#                                       limits.worker_pool_size +
#                                       limits.chat_worker_pool_size)
#                                  = min(10, 5 + 2) = 7
#   checkpoint_pool_max_size = clamp(7 writers + 1 readiness-probe slot
#                                    + 2 headroom, min=5, max=20) = 10
# The old hard-coded ``max_size=5`` was BELOW the 7-writer ceiling before
# the probe was even counted.
CHECKPOINT_POOL_MAX_SIZE_DEFAULT: int = 10
# The psycopg pool's ACQUISITION deadline. The library default is 30.0s,
# which is what a ghost waiter inherits today: the readiness sentinel probe
# abandons at 0.9s (inner) / 1.0s (outer) but the pool RETAINS its queued
# waiter until the pool deadline — at the 10s refresh cadence every
# timed-out probe leaves a ghost waiter that consumes a slot when granted
# (a self-amplifying drain). An explicit, bounded deadline caps the ghost
# lifetime.
CHECKPOINT_POOL_TIMEOUT_S_DEFAULT: float = 5.0
#
# HONESTY (decisions §3d D4 — the CANONICAL wording for the whole A4
# knob set; every other home carries only a pointer here): sizing does
# NOT cure the pool problem. The P2 checkpoint saver's own pool is
# sized with headroom against the concurrent-writer arithmetic and a
# bounded acquisition deadline, and neither change repairs a pool that
# is being starved underneath it. As of the db-pool-idle-txn lane
# (fix/db-pool-idle-txn, 2026-10-28) the manager engine's
# idle-in-transaction RETENTION / TRANSACTION-HYGIENE class is
# REPAIRED (F8/F3/F6/F5); its DWELL / OCCUPANCY class is NOT
# REPAIRED and the engine-level backstop
# MANAGER_ENGINE_IDLE_IN_TXN_TIMEOUT_MS ships DEFINED BUT NOT
# APPLIED (DISABLED) — full wording, disclosed limits and the
# enablement mechanism: see the "Manager-engine pool hardening"
# section below. The readiness detail publishes BOTH pools' state
# (detail.pool_state) so the starvation is VISIBLE rather than
# inferred from timeouts.

# ── Manager engine pool sizing (devops incident fix item #7) ────────────
# The SQLAlchemy MANAGER engine (daemon/repositories/factory.py::
# ``create_postgres_engine`` — the PG engine carrying
# ``PG_SESSION_CONNECT_ARGS``) previously ran on SQLAlchemy's
# unconfigured library default (pool_size=5 + max_overflow=10) — the
# ONLY pool with no env knob, and the confirmed leaking pool (the P1
# named in the HONESTY note above).
#
# DEFAULT TIER ONLY (house 4-tier ladder, same shape as
# CHECKPOINT_POOL_MAX_SIZE_DEFAULT above): the runtime value resolves
# DB > env > yaml > this default at boot via the managed key
# ``limits.manager_pool_size`` (env ``LIMITS_MANAGER_POOL_SIZE``). It
# feeds the ``LimitsConfig.manager_pool_size`` Field default
# (daemon/config.py). The boot-applied YAML Config is the ONLY carrier
# of the resolved value: the engine factory receives the ensemble.json
# ``EnsembleConfig`` (NO ``.limits``), so the manager THREADS the
# resolved field explicitly into ``create_postgres_engine`` — reading
# it defensively off the factory's ``config`` argument does NOT work
# (first-cut defect: every ladder tier silently degraded to this
# constant).
#
# FLOOR = 15 = the default, and it is a FAIL-LOUD validation-reject —
# NOT a graceful clamp or tier-skip. A below-15 value is REJECTED
# wherever it enters: the settings API PUT answers 422; the pydantic
# Field (``ge=15``) raises ValidationError and CRASHES load whenever
# the env tier reaches it unshadowed (i.e. when no yaml literal is
# present to shadow it). On the production boot path the shipped
# config.yaml literal shadows the pydantic env tier and the house
# resolver rejects the below-floor tier itself — one WARNING, that
# tier skipped, the lower tier active (the resolver's uniform
# fail-open, Ruling 3). Nothing anywhere clamps a smaller value up to
# 15: the knob REPLACES the library default on the daemon-wide shared
# engine, so a smaller value is a capacity regression and is refused,
# never silently coerced.
#
# CEILING = 30 (Field ``le=30`` + mirrored registry bound): connection
# budget — 30+10 manager (pool+overflow) + 2×20 checkpoint
# (max_size+headroom) = 80 ≤ max_connections=100, leaving headroom for
# ad-hoc/superuser connections. pool_size ONLY: no
# overflow/recycle/ping knobs.
MANAGER_POOL_SIZE_DEFAULT: int = 15

# ── Disk watchdog knobs (system-disk-metric-alert, DATA lane) ────────────
# These are the DEFAULT tiers ONLY (house 4-tier ladder, same shape as
# WORKER_POOL_SIZE / MANAGER_POOL_SIZE_DEFAULT above): the runtime value
# resolves DB > env > yaml > this default at boot via the managed keys
# OPERATOR-ONLY KNOBS (N2): the six ``limits.disk_watchdog_*`` keys are
# operator settings — agents may read them (settings_get), but a change is
# an OPERATOR action (every key is boot-applied; the watchdog re-arms on
# restart). No agent write path may mutate them silently.
# ``limits.disk_watchdog_mount`` (env ``LIMITS_DISK_WATCHDOG_MOUNT``),
# ``limits.disk_watchdog_cap_ratio`` (env ``LIMITS_DISK_WATCHDOG_CAP_RATIO``),
# ``limits.disk_watchdog_caution_bytes`` (env
# ``LIMITS_DISK_WATCHDOG_CAUTION_BYTES``),
# ``limits.disk_watchdog_relay_ratio`` (env
# ``LIMITS_DISK_WATCHDOG_RELAY_RATIO``),
# ``limits.disk_watchdog_sample_interval_s`` (env
# ``LIMITS_DISK_WATCHDOG_SAMPLE_INTERVAL_S``) and
# ``limits.disk_watchdog_sustain_s`` (env
# ``LIMITS_DISK_WATCHDOG_SUSTAIN_S``). They feed the
# ``LimitsConfig.disk_watchdog_*`` Field defaults (daemon/config.py) and
# the ``MANAGED_KEYS`` specs (daemon/services/settings_service.py) — the
# constant is the single canonical default; the Field and the registry
# mirror it, neither restates it.
DISK_WATCHDOG_MOUNT: str = "/"
# The alert threshold as a used-RATIO (used/size, 0.0..1.0, exclusive
# floor 0, ceiling 1 — a ratio of exactly 0 means an empty disk and is
# not an alert). The service crosses it when the sampled
# ``used_ratio`` reaches this value.
DISK_WATCHDOG_CAP_RATIO: float = 0.90
# The caution band floor in BYTES of available space (12 GiB default).
# Byte counters exceed PG INTEGER on any real volume — the BigInteger
# precedent (maintenance_runs, incident 2026-09-28). Floor 0 = the
# caution band can be disabled by setting it to 0.
DISK_WATCHDOG_CAUTION_BYTES: int = 12884901888
# The relay (escalation) threshold as a used-RATIO — the band the
# service relays upward at. Must sit ABOVE ``DISK_WATCHDOG_CAP_RATIO``
# for a meaningful ladder (the service validates the ordering; the
# schema cannot).
DISK_WATCHDOG_RELAY_RATIO: float = 0.95
# Sampler cadence (seconds). Floor 10 (never hammer statvfs), ceiling
# 300 (never staler than 5 minutes) — the interval-knob shape of the
# metrics knobs (``limits.metrics_sampler_interval_s`` sibling).
DISK_WATCHDOG_SAMPLE_INTERVAL_S: int = 60
# Two-sample sustain window (seconds): a sustained breach requires >= 2
# samples ALL >= threshold, SPANNING >= this many seconds — the
# anti-spike rule of the evaluator. Floor 10 (a sub-10s window cannot
# meaningfully span two default-cadence samples), ceiling 86400 (a
# day; beyond that the two-sample rule degenerates into a daily sweep
# instead of a watchdog). Bounds mirror the Field + registry below.
DISK_WATCHDOG_SUSTAIN_S: int = 300
# Critical-leg confirmation window (seconds): the relay (critical)
# threshold requires >= 2 samples ALL >= relay_ratio SPANNING >= this
# many seconds. 120 s at the 60 s cadence = three contiguous samples
# (0/60/120) — a single one-minute spike never starts a lane. Floor 10,
# ceiling 3600 (an hour; a longer confirmation window is no longer a
# watchdog). Bounds mirror the Field + registry below.
DISK_WATCHDOG_CRITICAL_SUSTAIN_S: int = 120
# Minimum spacing (seconds) between a PRODUCTIVE lane's settle and the
# next AUTOMATIC dispatch (anti-runaway). Floor 60, ceiling 86400 (a
# day). Bounds mirror the Field + registry below.
DISK_WATCHDOG_MIN_SPACING_S: int = 900
# Anti-runaway backoff BASE (seconds) after a no-op/failed/unknown lane:
# the deadline doubles per consecutive no-op lane,
# min(base * 2**(n-1), cap). Floor 60, ceiling 86400 (a day). Bounds
# mirror the Field + registry below.
DISK_WATCHDOG_BACKOFF_BASE_S: int = 3600
# Anti-runaway backoff CAP (seconds): the doubling ceiling (6 h). Floor
# 900 (never below the base's meaningful range), ceiling 86400 (a day).
# Bounds mirror the Field + registry below.
DISK_WATCHDOG_BACKOFF_CAP_S: int = 21600
# A lane is PRODUCTIVE when its parsed reclaimed bytes reach this floor
# AND it took a non-empty action. 0 = every parsed result is productive.
# Byte counter (BigInteger in the Field). Bounds mirror the Field +
# registry below.
DISK_WATCHDOG_NOOP_THRESHOLD_BYTES: int = 1073741824
# Owner-tap enable (bool): when True the watchdog may notice a live
# instance holding a large /tmp entry. Never deletes anything.
DISK_WATCHDOG_OWNER_NOTICE_ENABLED: bool = True
# Owner-tap size floor (bytes): a /tmp entry at or above this total
# size (300 MiB default) is a candidate for attribution. 0 = every
# entry qualifies. Bounds mirror the Field + registry below.
DISK_WATCHDOG_OWNER_SIZE_FLOOR_BYTES: int = 314572800
# Deleted-but-open alert threshold (bytes): when the /proc estimate of
# files unlinked while a process still holds them open EXCEEDS this
# value (2 GiB default), the alert carries one explicit threshold line.
# Below it the estimate is still reported (the alert line always names
# the estimate); only the extra "exceeds" line is gated. Floor 0 (every
# non-zero estimate exceeds it). Bounds mirror the Field + registry.
DISK_WATCHDOG_DELETED_OPEN_ALERT_BYTES: int = 2147483648

# Stage-tree census repo root (str): empty = unset. The service path
# honours an EXPLICIT ENSEMBLE_STAGE_TREE_REPO env tier when this is
# unset, but the .git cwd walk-up is NOT reachable from the service
# path (it stays confined to the census module's own resolver).
DISK_WATCHDOG_STAGE_TREE_REPO: str = ""

# ── Checkpoint readiness sentinel (incident 2026-10-10, W1) ─────────────
# Fixed, discoverable namespace for the checkpoint-saver readiness
# probe's sentinel write+read. The sentinel goes through the REAL saver
# path (retry proxy → AsyncPostgresSaver) so the probe exercises the
# hot path, and its thread_id is synthetic (leading/trailing
# underscores, never minted by pregel) so no instance lifecycle /
# pause-resume / prune tool ever touches it. See
# daemon/services/readiness.py::make_checkpoint_saver_probe.
CHECKPOINT_SENTINEL_THREAD_ID: str = "__ensemble_readiness_probe__"
CHECKPOINT_SENTINEL_CHECKPOINT_ID: str = "__ensemble_readiness_probe__"
CHECKPOINT_SENTINEL_TASK_ID: str = "__ensemble_readiness_probe__"
CHECKPOINT_SENTINEL_CHANNEL: str = "__ensemble_readiness_probe__"
CHECKPOINT_SENTINEL_VALUE: str = "readiness-probe"

# ── Manager-engine pool hardening (db-pool-idle-txn, F2 / D-14/D-47/D-49) ─────
# Answers the 2026-10-26 incident (pool poisoned by leaked
# idle-in-transaction connections; see
# ``.agents/shared/incident-20261026-db-pool-idle-in-transaction.md``
# and the lane's planning set under
# ``.agents/shared/planning/db-pool-idle-txn/``). Canonical home for
# the manager engine's knob VALUES (D-18); the options-string assembly
# stays in ``daemon/repositories/factory.py``.
MANAGER_ENGINE_APPLICATION_NAME: str = "ensemble-manager"
# Attribution rides the CONNINFO channel (D-49): the value goes into
# the engine's OWN ``URL.create(...)`` query dict in ``factory.py`` —
# NEVER into the shared ``-c options`` string. Measured
# (``BASELINE.md`` T3): the conninfo parameter BEATS ``options=-c``,
# and within one options string the LAST ``-c`` wins — the shared UTC
# constant is interpolated LAST into the repair engine's options
# string, so a name placed there would be overridden AND the repair
# engine would report the manager's name.
MANAGER_ENGINE_POOL_RECYCLE_S: int = 3_600
# Precedent: ``REPAIR_POOL_RECYCLE_S`` (``daemon/tools/ens_db_tools.py``)
# — the only in-repo pool_recycle before this lane. Bounds exposure to
# server-side/credential churn; ~15 reconnects/hour is negligible.
MANAGER_ENGINE_POOL_TIMEOUT_S: int = 30
# The SQLAlchemy library default, pinned EXPLICITLY so it cannot drift
# (D-15): deliberately NOT lowered — lowering it converts ordinary
# manager-pool contention into TimeoutError for every daemon caller
# (500s under exactly the incident's conditions). F4-A's admission
# pre-check (``daemon/services/readiness.py``) is the probe-side bound.
MANAGER_ENGINE_IDLE_IN_TXN_TIMEOUT_MS: int = 60_000
# ⚠ DEFINED BUT NOT APPLIED — the engine-level idle-in-txn backstop
# ships DISABLED (D-47). The rendered manager options string OMITS the
# ``idle_in_transaction_session_timeout`` clause while this backstop
# is disabled, and the daemon logs at boot:
# ``MANAGER_ENGINE_IDLE_IN_TXN_TIMEOUT_MS DISABLED — no trustworthy
# Phase-0 measurement``.
# WHY NOT APPLIED (measured, ``BASELINE.md``): the bound's own rule
# (≥ 4 × measured max legitimate hold, floor 30 s) cannot be sized
# safely — the max legit hold is model-injected (1059.877 ms,
# ``raw/t1_mr3_hold.py``) so 4× = 4.24 s and the 30 s floor dominates,
# coinciding EXACTLY with the legitimate ``pool_timeout`` wait; and
# the server TERMINATES the backend on this timeout
# (``raw/t2_stat_activity.out:137-140``) — a behavioural change with
# no measured safety margin.
# ENABLEMENT (one edit): applied iff ``BASELINE.md`` (or a successor
# measurement) records a TRUSTWORTHY measurement of the manager
# engine's legitimate hold on the REAL fetch path (a booted daemon +
# a real checkpoint store — not modelled, not a single-sample failure
# shape). The post-F8 re-measurement (F8-b's BASE-vs-HEAD comparison)
# is the candidate figure (DR-11). Enablement = FLIP THE FLAG in
# ``daemon/repositories/factory.py``
# (``MANAGER_ENGINE_IDLE_IN_TXN_BACKSTOP_ENABLED = True``) — the
# operative one-edit site (the factory's template renders the clause
# from THIS constant, UTC first, idle-in-txn second, iff the flag is
# True; the boot log line follows the same flag). Editing the template
# alone is NOT enablement: with the flag left False the boot log still
# says DISABLED while an unconditional clause would misreport the
# ship state — never edit one without the other. If the backstop is EVER enabled, a
# ``SET LOCAL statement_timeout = 0`` carve-out inside
# ``daemon/manager.py::_ensure_postgres_columns`` becomes MANDATORY
# (leader OQ-3: that path runs FULL TABLE REWRITEs under ACCESS
# EXCLUSIVE locks in ONE transaction). NO engine-level
# ``statement_timeout`` exists or may be added (D-31/C-3) — a 30 s
# cap on the boot DDL path means the daemon does not boot on a
# steady-state no-op path.

# HONESTY (db-pool-idle-txn, F2.7/D-21/A9-v/D-47 — supersedes the
# former unfixed-defect wording above, which named a follow-up
# commission as the owner of a class this lane repaired): the lane ``fix/db-pool-idle-txn`` (2026-10-28) REPAIRED the
# RETENTION / TRANSACTION-HYGIENE class of the manager-engine
# idle-in-transaction problem — F8 removed the borrow-then-await
# hold, F3 dropped the repair-tool dry-run BEGIN, F6 made the boot
# mint idempotent, F5 fixed the wedge-capture table name. The
# DWELL / OCCUPANCY class is NOT REPAIRED: the recurrence
# precondition — SYNC DB WORK ON THE EVENT LOOP
# (``daemon/routers/instances.py``, ``daemon/routers/queues.py``) and
# the BFS depth-loop transaction span
# (``daemon/repositories/instance/repository.py``) — is NOT removed
# by that lane, and the daemon can still hold 15/15 manager slots
# under the same load. The engine-level backstop
# ``MANAGER_ENGINE_IDLE_IN_TXN_TIMEOUT_MS`` ships DEFINED BUT NOT
# APPLIED (DISABLED — see its block above): the manager engine has
# NO server-side idle-in-txn reap. Disclosed limits (never read as
# measured facts): the real ``_fetch_subshape_a_content_async``
# latency and the real ``_get_last_assistant_message`` python-side
# cost were NOT measured (modelled stand-ins); the incident-window
# mint overlap is INFERRED; the Phase-0 ``pool_timeout`` stall was
# measured at 3 s (a harness override), not the 30 s default; and
# F4-A's admission pre-check leaves a residual — a checkout that
# loses the pre-check race may still strand a probe thread for up to
# ``MANAGER_ENGINE_POOL_TIMEOUT_S`` (30 s).

# ── DB-pool residence budgets (db-pool-idle-txn, F7 / Δ3 / D-48/DR-35) ─────
# The F7 regression guard's residence invariant compares each
# backend's ``xact_age_s = now() - xact_start`` against **the hold
# budget of the operation that opened it** — never a pool-wide
# literal, never the WITHDRAWN 2.0 s placeholder (DR-35: 2.0 s would
# false-red a healthy daemon — the sync twin's legitimate dwell is
# unconditionally >= 8 s, measured 8011.119 ms in BASELINE.md T1).
# The one call-site -> budget-constant declaration table lives in
# the F7 pack header
# (``tests/integration/test_db_pool_idle_in_transaction_guard.py``);
# ``tests/unit/tools/test_dbpool_residence_static.py`` (F7-a-static)
# asserts every row of that table resolves to a constant that exists
# HERE (reachability).
DBPOOL_IDLE_IN_TXN_RESIDENCE_BUDGET_S: float = 0.05
# The DEFAULT per-call-site hold budget, for sites that declare no
# tighter budget. DERIVED post-F8 at pin-writing by the TESTER (Δ3
# measure-then-set, discharged 2026-10-29 — derivation + provenance
# in the block below the constant). Supersedes the pre-measurement
# placeholder derivation "62.5x the Phase-0 guard-cycle max healthy
# residence (0.0008 s)" — that derivation belongs to
# DBPOOL_IDLE_IN_TXN_RESIDENCE_BUDGET_S (F7 pack header row 1). A
# re-derivation (with raw evidence) must update the value, this
# comment and the F7 pack header row in the SAME change — never
# silently edit the number.
MANAGER_ENGINE_LEGITIMATE_HOLD_BUDGET_S: float = 0.25
# DERIVED — the Δ3(i)/D-47/DR-11 NOT-DERIVABLE sentinel is resolved:
# worst measured post-F8 legitimate manager-engine hold × 10, rounded
# up. Anchors: worst 0.021607 s / p95 0.019867 s — deferred-report
# reconcile P2 sub-shape (a), the heaviest write scope, n=20/leg over
# 7 legs, holds INVARIANT to fetch duration 0.05→2.0 s post-F8.
# Provenance: measured post-F8 at pin-writing (NOT Phase-0); scratch
# PG16 127.0.0.1:5444, lane HEAD 4cc63574a, 2026-10-29; raw evidence
# in .agents/tester/RESULTS/raw/2026-10-29-dbpool-delta3/. Margins:
# 12.6× above the worst measured p95, 7.6× above the worst warm-up
# outlier (0.0329 s), 4× below the guard's shortest deliberate-leak
# dwell (1.0 s), 8–32× below the F8-b-class mutation dwell (2.0 s) —
# a re-introduced borrow-then-await REDs immediately. This is the
# PER-OPERATION hold budget F7's residence invariant compares against
# — NOT a pool-wide reap threshold (the engine-level backstop above
# stays DISABLED).

MAX_INSTANCE_HISTORY: int = 500  # Max terminal instances to keep checkpoint data for
MAINTENANCE_CHECK_INTERVAL_MINUTES: int = 15  # Maintenance service check interval
IDEMPOTENCY_KEY_TTL_HOURS: int = 24  # Idempotency key deduplication TTL

# ── Section 1 Maintenance Console (Section 1) ──────────────────────────────────
# Single source of truth for the maintenance-runs audit table (AM-15)
# + the operator-facing config + service gates (AM-1, AM-13).
# MAINTENANCE_ENDPOINTS_ENABLED and MAINTENANCE_DRY_RUN_FRESH_SECONDS
# are BOOT-READ: evaluated once at import (daemon boot) — flipping
# either requires a restart (the PlaneSyncWatchdog no-key precedent;
# plan T7 / AM-13 boot-read semantics).
def _boot_read_bool_env(name: str, default: str) -> bool:
    import os

    return os.environ.get(name, default).strip().lower() in {"1", "true", "yes", "on"}


def _boot_read_int_env(name: str, default: int) -> int:
    import os

    raw = os.environ.get(name, "")
    try:
        return int(raw) if raw.strip() else default
    except ValueError:
        return default


MAINTENANCE_ENDPOINTS_ENABLED: bool = _boot_read_bool_env(
    "MAINTENANCE_ENDPOINTS_ENABLED", "1"
)  # [AM-13] default ON; endpoints 2–5 → 503 maintenance_disabled, /availability → 200 kill_switched
MAINTENANCE_DRY_RUN_FRESH_SECONDS: int = _boot_read_int_env(
    "MAINTENANCE_DRY_RUN_FRESH_SECONDS", 300
)  # [§6.4 CONFIRMED] 5-min dry-run freshness window (env-tunable)
MAINTENANCE_TRUSTED_ORIGINS: str = ""  # [AM-1] CSV of origin URLs; default empty; localhost-family auto-trust
# Split-read pointer (tidier 2026-09-27): this constant is the
# DOCUMENTATION anchor only — ``daemon/routers/maintenance_origin_guard.py``
# reads ``os.environ["MAINTENANCE_TRUSTED_ORIGINS"]`` directly (lazily,
# cached on first use; restart the daemon to apply edits, same
# boot-read lifecycle as the kill-switch above).
MAINTENANCE_ALLOWED_HOSTS: str = ""  # [C1 fix pass 2026-09-27] CSV of bare HOSTNAMES allowed to vouch
# same-origin in the Origin guard's rule 2 (DNS-rebinding hardening).
# Always-allowed regardless: the loopback family + hosts parsed from
# MAINTENANCE_TRUSTED_ORIGINS. Split-read like TRUSTED_ORIGINS: the
# guard reads the env directly (constants value = documentation
# anchor); restart to apply.

# Floor for ``PersistenceConfig.checkpoint_max_per_thread`` (T7). The
# ``ge=1`` pydantic constraint is bound to this constant so the
# ``/status`` ``config.checkpoint_max_per_thread_floor`` field cannot
# drift from the pydantic constraint (single source for the floor).
CHECKPOINT_MAX_PER_THREAD_FLOOR: int = 1

# ── Checkpoint Blob Prune (Phase 1 C3 — reference-aware checkpoint_blobs prune) ───
# Destructive-by-default. The maintenance blob prune's anti-join DELETE
# (checkpoints → checkpoint_blobs) is the unconditional destructive path; no
# env-var, config-flag, or on/off switch disables it. The auto cycle and the
# manual execute path invoke it without an opt-in; only the manual preview
# (POST /api/maintenance/checkpoint-cleanup/dry-run) opts out via the
# ``destructive=False`` kwarg and stays SELECT-only.
#
# Operational guardrails (still load-bearing — the dual-arm gate is gone but the
# safety invariants it expressed live on):
#  1. Per-pair row cap — pairs whose (channel, version) ref-count exceeds
#     ``CHECKPOINT_BLOB_PRUNE_MAX_REFS_PER_THREAD`` are SKIPPED with the
#     ``MAX_REFS_EXCEEDED`` log (schema-drift / unexpected shape).
#  2. Zero-refs fail-safe — a pair whose checkpoints have zero extracted refs
#     is SKIPPED with the ``ZERO_REFS_FAIL_SAFE`` ERROR log (the anti-join
#     would nuke every blob of the pair; do not delete on that signal).
#  3. Per-pair SERIALIZABLE wrap + bounded retry (SQLSTATE 40001 / 40P01) —
#     converts SSI-detectable conflicts into abort-and-retry on a fresh
#     snapshot; never-raises into the maintenance loop.
#  4. **LIMIT-batching within a pair** — the destructive DELETE per pair is
#     broken into chunks of at most ``CHECKPOINT_BLOB_PRUNE_DELETE_BATCH_SIZE``
#     rows, each chunk its own SERIALIZABLE transaction with the retry wrap
#     above. The pool-hazard class (unbounded per-pair DELETE) is closed by
#     construction: no single statement touches more than
#     ``CHECKPOINT_BLOB_PRUNE_DELETE_BATCH_SIZE`` rows.
CHECKPOINT_BLOB_PRUNE_MAX_REFS_PER_THREAD: int = 100_000  # safety cap — skip pairs with more refs than this
# Max RETRY attempts for the destructive anti-join DELETE after a PostgreSQL
# serialization failure (SQLSTATE 40001) or deadlock (SQLSTATE 40P01); total
# attempts = 1 + this. Exhaustion logs ERROR and skips the pair with zero rows
# deleted (never raises into the maintenance loop). Per-chunk retry budget (the
# chunk loop calls the DELETE repeatedly under the same retry budget per
# chunk). See daemon/checkpoint_adapter.py::PostgresCheckpointerAdapter.
# delete_blobs_anti_join.
CHECKPOINT_BLOB_PRUNE_DELETE_RETRIES: int = 3
# Max rows touched by a single DELETE statement on the destructive anti-join
# path. The pruning loop within each (thread_id, checkpoint_ns) pair is bound
# to chunks of this size; the next chunk is a separate SERIALIZABLE
# transaction. Sized to bound the worst-case per-statement footprint of the
# pool (× row-size × per-row byte-slice cost in asyncpg RETURNING) while
# amortizing the per-pair round-trip count across the chunked per-pair
# delete, which runs whenever the checkpoint-cleanup job is due (default
# 24h via ``CHECKPOINT_CLEANUP_INTERVAL_HOURS`` / env knob
# ``PERSISTENCE_CHECKPOINT_CLEANUP_INTERVAL``) — the 15-min
# ``MAINTENANCE_CHECK_INTERVAL_MINUTES`` is only the maintenance tick
# that evaluates due-ness, not the prune cadence. See commit message
# rationale in ``feature/blob-prune-default-on``.
CHECKPOINT_BLOB_PRUNE_DELETE_BATCH_SIZE: int = 1000

# ── PG-only VACUUM maintenance (commissions: backend-db-space-reclamation + maintenance-tabs-vacuum) ──
#
# **Scheduled lane** (VacuumMaintenanceJob + CheckpointCleanupJob.execute()):
#   plain VACUUM (ANALYZE) only — NEVER VACUUM FULL. The scheduled path is
#   structurally locked by AST pins:
#     - tests/integration/test_checkpoint_cleanup_job_wiring_pin.py (INV-1/INV-9 +
#       the "auto execute never calls _run_vacuum_full_after_cleanup" pin)
#     - tests/integration/test_vacuum_maintenance_job_no_full.py (the
#       "VacuumMaintenanceJob SQL template never contains FULL" pin)
#   The scheduled cycle is cadence-driven (24h) and operator-blind;
#   VACUUM FULL is intentionally not in scope.
#
# **Interactive lane** (MaintenanceApiService.execute + CheckpointCleanupJob.run_checkpoint_prunes(vacuum_full=True)):
#   MAY escalate to VACUUM FULL on the three checkpoint tables
#   (checkpoints, checkpoint_writes, checkpoint_blobs) when the operator
#   explicitly opts in via the FE checkbox (default-ticked for interactive
#   runs; operator can untick). The interactive lane uses a SEPARATE
#   constants block (VACUUM_FULL_*) with longer timeouts:
#     - VACUUM_FULL_STATEMENT_TIMEOUT_MS = 60min
#     - VACUUM_FULL_LOCK_TIMEOUT_MS = 5min
#     - VACUUM_FULL_IDLE_IN_TXN_TIMEOUT_MS = 2min
#   The interactive escalation runs on a dedicated autocommit NullPool engine,
#   per-cycle (disposed in finally). The dry-run path IGNORES vacuum_full
#   (the dry-run is destructive-preview only; FULL is an execute-time
#   decision).
#
# Kill-switch for the scheduled lane: PERSISTENCE_VACUUM_ENABLED=0
# (VACUUM_ENABLED = False). The interactive lane has no env kill-switch;
# the operator untick is the off-switch (decisions.md §D-7.6 — the
# structural guard is the AST pin, not configuration).
#
# amendment_history:
#   - 2026-10-12: maintenance-tabs-vacuum commission — split the policy into
#     the scheduled lane (UNCHANGED: plain VACUUM only) and the interactive
#     lane (NEW: VACUUM FULL allowed on the checkpoint tables with explicit
#     operator consent + the structural guard). Added the VACUUM_FULL_*
#     constants and the _run_vacuum_full_after_cleanup method
#     (CheckpointCleanupJob only).
VACUUM_ENABLED: bool = True  # default ON; plain VACUUM is safe + non-blocking; env kill-switch via PERSISTENCE_VACUUM_ENABLED=0
VACUUM_INTERVAL_HOURS: int = 24  # maintenance cycle; matches the 24h checkpoint_cleanup cadence
# Threshold for vacuum candidacy. A table qualifies when
# ``n_dead_tup >= max(VACUUM_DEAD_TUP_MIN, ceil(VACUUM_DEAD_TUP_SCALE_FRACTION * n_live_tup))``
# The floor ``VACUUM_DEAD_TUP_MIN`` keeps the sweep proportional on tiny
# tables (50 rows churned per day can still qualify on small tables,
# but not on a 100M-row fact table where 50 is statistical noise).
VACUUM_DEAD_TUP_MIN: int = 1000
VACUUM_DEAD_TUP_SCALE_FRACTION: float = 0.05  # 5% of n_live_tup
# Lock + idle timeouts for the dedicated vacuum engine. Vacuum cannot
# wedge production — statement_timeout caps the worst-case footprint of
# a single VACUUM (10min), lock_timeout caps how long VACUUM waits for
# a contending lock (45s), idle_in_transaction_session_timeout caps how
# long the connection sits idle between cycles.
VACUUM_STATEMENT_TIMEOUT_MS: int = 10 * 60 * 1000  # 10min per VACUUM (ANALYZE)
VACUUM_LOCK_TIMEOUT_MS: int = 45 * 1000  # 45s — release contended tables fast
VACUUM_IDLE_IN_TXN_TIMEOUT_MS: int = 60 * 1000  # 60s
# Lock + idle timeouts for the INTERACTIVE VACUUM FULL engine (NEW for
# maintenance-tabs-vacuum). These are LONGER than the scheduled-lane values
# because VACUUM FULL rewrites the heap and can take many minutes on a large
# table. The dedicated engine is per-cycle (NullPool, disposed in finally).
VACUUM_FULL_STATEMENT_TIMEOUT_MS: int = 60 * 60 * 1000  # 60min per VACUUM FULL
VACUUM_FULL_LOCK_TIMEOUT_MS: int = 5 * 60 * 1000  # 5min — release contended tables
VACUUM_FULL_IDLE_IN_TXN_TIMEOUT_MS: int = 2 * 60 * 1000  # 2min

# ── Graph & LLM ──────────────────────────────────────────────────────────────────
GRAPH_RECURSION_LIMIT: int = 100  # LangGraph recursion limit
RECENT_WINDOW_SIZE: int = 10  # Recent message window for compaction
MIN_RECENT_WINDOW: int = 3  # Minimum recent window size

# ── Compaction ───────────────────────────────────────────────────────────────────
COMPACTION_THRESHOLD: float = 0.80  # Trigger compaction at 80% context
COMPACTION_TARGET_RATIO: float = 0.40  # Target 40% context after compaction
MIN_MESSAGES_BEFORE_COMPACTION: int = 10  # Minimum messages before compaction
SUMMARIZATION_CHUNK_THRESHOLD: float = 0.60  # Chunk threshold for summarization

# ── Compact-note lane (prompt_reload(compact, compact_note)) ────────────────────
# The deliberate-compact rate limit (architect §H gate (iii) / ES-6).
#
# A HARDCODED module constant — deliberately NOT a config knob. The lane
# introduced exactly ONE knob (``CompactionConfig.compact_note_max_chars``);
# this rate limit is the second relevant number and it is NOT configurable.
# Enforced at ARM time as the typed
# refusal ``prompt_reload_compact_rate_limited``; the clock is the
# instance's ``compact_note_last_applied_at`` (deliberate/note-guided
# compactions ONLY). 900s = 15 min: 15x the automatic 60s dedup window, so
# the two trigger classes stay numerically distinct by an order of magnitude.
DELIBERATE_COMPACT_RATE_LIMIT_S: int = 900  # 15 min between deliberate (note-guided) compactions

# ── Health & Monitoring ───────────────────────────────────────────────────────────
OBSERVER_HEALTH_CHECK_INTERVAL_S: int = 300  # Observer health check interval (5 min)

# ── System Default Project ───────────────────────────────────────────────────────
SYSTEM_DEFAULT_PROJECT_NAME = "__system_default__"
SYSTEM_DEFAULT_PROJECT_ID: str | None = None  # Set at startup by ensure_system_default_project()

# ── Per-Project Blueprint Opt-In ────────────────────────────────────────────────
# Two-tier model: ``auto_rebuild_enabled`` (config.yaml) gates the system-wide
# feature; ``BLUEPRINT_ACTIVE_METADATA_KEY`` (``project_metadata_records``) is
# the per-project opt-in defaulting to False — a project must explicitly enable
# the blueprint system. Both gates must be true for any automated activity.
BLUEPRINT_ACTIVE_METADATA_KEY = "blueprint_active"

# ── User Timezone Preference ─────────────────────────────────────────────────────
# Global user-preference singleton (mirrors the "user language" preference shape):
# one row in ``project_metadata_records`` keyed (SYSTEM_DEFAULT_PROJECT_ID, key).
# Stores the raw IANA timezone name (e.g. "Asia/Bangkok"); an absent row means
# "unset — fall through the tz resolution chain" (no default baked in).
USER_TIMEZONE_METADATA_KEY = "user_timezone"

# ============================================================
# Scheduler
# ============================================================
# Tradeoff: wider window for skipped triggers when max_concurrent is reached.
# Monitor "skipped" callbacks to tune this value.
SCHEDULER_SEMAPHORE_TIMEOUT_S = 1.0        # Raised from 0.1s for reliability.
SCHEDULER_MANUAL_SEMAPHORE_TIMEOUT_S = 10.0  # Manual trigger semaphore timeout
SCHEDULER_GRACE_PERIOD_S = 30.0             # Grace period for running executions on stop
SCHEDULER_ERROR_RETRY_S = 5.0               # Brief pause before retry on errors
SCHEDULER_DRAIN_CHECK_S = 0.5               # Polling interval for drain check
SCHEDULER_DEFAULT_MAX_CONCURRENT = 1         # Default max concurrent executions
SCHEDULER_DEFAULT_PRIORITY = 5              # Default execution priority

# ---------------------------------------------------------------------------
# VS Code Server
# ---------------------------------------------------------------------------
VSCODE_STARTUP_TIMEOUT_S: int = 30            # Max seconds to wait for code-server port detection
VSCODE_HEALTH_CHECK_INTERVAL_S: int = 2       # How often to poll health endpoint
VSCODE_LOG_BUFFER_LIMIT: int = 4 * 1024 * 1024  # 4 MB in-memory log buffer (mirror proc_tools.py)
VSCODE_STOP_GRACE_S: int = 5                  # SIGTERM grace period before SIGKILL escalation
VSCODE_DEFAULT_USER_DATA_DIR: str = "vscode-user-data"  # Subdir under data/ if not configured
VSCODE_PID_FILENAME: str = "vscode-server.pid"  # PID file for crash recovery
VSCODE_PORT_DETECTION_POLL_S: float = 0.2       # How often to poll stdout for port line
VSCODE_HEALTH_TIMEOUT_S: int = 10            # Max seconds for a single health check HTTP request

# ---------------------------------------------------------------------------
# Editor Preference (VS Code Server)
# ---------------------------------------------------------------------------
EDITOR_METADATA_KEY = "editor_preference"     # metadata key in project_metadata_records
EDITOR_DEFAULT = "builtin"                     # default when no preference set
EDITOR_OPTIONS = ["builtin", "vscode"]         # valid editor values

# ---------------------------------------------------------------------------
# Agent Snapshot — R15 settings toggle (write side ONLY)
# ---------------------------------------------------------------------------
# Stored under the SYSTEM_DEFAULT_PROJECT metadata record (mirrors the
# EDITOR_METADATA_KEY shape). The ``is_snapshot_create_enabled`` seam in
# ``daemon/tools/snapshot_tools.py`` reads it; absent/missing → OFF
# (fail-closed opt-in rollout). The toggle gates ONLY ``snapshot_create``;
# ``snapshot_search`` (read) and the warm-start consumption path inside
# ``spawn_instance`` (consumption; per-agent ``snapshot_enabled`` gate)
# are always-on w.r.t. R15 (rider (i) isolation). vsss (2026-11-12):
# consumption additionally resolves to the TARGET VERSION's own snapshot
# space (``snapshots.agent_space_key`` — registry composite identity);
# NULL rows match no version's automatic warm-start (fail-closed).
SNAPSHOT_CREATE_METADATA_KEY = "snapshot_create_enabled"
# Tracked string values stored in the metadata record. Anything not in this
# set is treated as OFF (defense-in-depth — corrupt or legacy values fail
# closed).
SNAPSHOT_CREATE_ENABLED_VALUES = frozenset({"on", "true", "1", "yes"})

# ---------------------------------------------------------------------------
# Default Agent Versions
# ---------------------------------------------------------------------------
DEFAULT_AGENT_VERSIONS_METADATA_KEY = "default_agent_versions"  # metadata key in project_metadata_records

# ---------------------------------------------------------------------------
# Mission-commission reconciliation sweep (Proposal B PR3)
# ---------------------------------------------------------------------------
# The TTL horizon for an UNPROVABLE outstanding commission (the sweep's
# time-bounded fail-MISS backstop — the design's R2 / P3). Past this
# horizon AND with no positive liveness evidence the commission resolves
# to ``abandoned`` LOUDLY; a liveness-probe ERROR still HOLDS at any age
# (P1 — a probe that cannot prove its predicate must never authorize the
# destructive transition).
#
# DEFAULT 21600s (6h) — the SAME horizon family as
# ``MISSION_LIVE_ORPHAN_TIMEOUT_SECONDS`` (6h,
# ``daemon/services/mission_live_guard.py``) BY DEFAULT (both default
# to 6 h): a hold can never last forever, and the two hold-hosts START
# on the same clock. The horizon family is a DEFAULT, NOT an invariant
# — this TTL is INDEPENDENTLY env-tunable and MAY DIVERGE from the
# guard's fixed constant as soon as an operator sets a TTL != 21600. It
# is an ENV KNOB (restart-read), never a hard-coded decision.
MISSION_COMMISSION_TTL_ENV: str = "ENSEMBLE_MISSION_COMMISSION_TTL_SECONDS"
DEFAULT_MISSION_COMMISSION_TTL_SECONDS: int = 6 * 60 * 60  # 21600s = 6h

# The FROZEN abandon-reason vocabulary (the design's R9 / OQ-4). The
# log lines and the endpoint payloads depend on these stable tokens.
# ``superseded`` is RESERVED to the mint lanes (job_continue
# parent-supersede) and is NEVER written by the sweep.
MISSION_COMMISSION_ABANDON_REASONS: tuple[str, ...] = (
    "worker_terminal_no_report",
    "ttl_expired_not_live",
    "worker_row_missing",
)

# ---------------------------------------------------------------------------
# Plane Project Sync
# ---------------------------------------------------------------------------
# Metadata keys for the Plane project sync subsystem. Each Ensemble project
# that has been mirrored to Plane stores:
#   - plane_project_id: Plane's internal UUID — the primary mapping handle
#   - plane_sync_state: "linked" | "syncing" | "drift" | "error"
#                       ("synced" kept as a back-compat alias for "linked"
#                        — pre-Phase-3 writers wrote "synced"; new code
#                        writes "linked". See PLANE_SYNC_STATES below.)
#   - plane_synced_at:   ISO8601 timestamp of the most recent SUCCESSFUL sync
#   - plane_last_attempt: ISO8601 timestamp of the most recent attempt
#                         (success OR failure) — backing the watchdog's
#                         "next eligible retry" math.
#   - plane_attempt_count: int — consecutive-failure counter that backs
#                               the per-project exponential backoff and
#                               the watchdog's max-attempts circuit.
#   - plane_last_error: short string — last error reason (advisory; used
#                       by the drift-classifier for diagnostics).
PLANE_PROJECT_ID_METADATA_KEY = "plane_project_id"
PLANE_SYNC_STATE_METADATA_KEY = "plane_sync_state"
PLANE_SYNCED_AT_METADATA_KEY = "plane_synced_at"
PLANE_LAST_ATTEMPT_METADATA_KEY = "plane_last_attempt"
PLANE_ATTEMPT_COUNT_METADATA_KEY = "plane_attempt_count"
PLANE_LAST_ERROR_METADATA_KEY = "plane_last_error"

# Canonical sync state vocabulary (Phase 3 expansion).
#
# - "linked"  — Plane project is paired with the Ensemble project and the
#               identity fields agree. Steady-state success.
# - "syncing" — a sync is in flight right now. Used as a re-entrancy guard
#               for the manual endpoint and the watchdog sweep.
# - "drift"   — the most recent sync SUCCEEDED at the API level, but
#               identity-field comparison flagged divergence between the
#               Ensemble side (name/description/status) and the Plane
#               side. Next successful corrective sync flips to "linked".
# - "error"   — the most recent attempt failed (API error, auth, network,
#               circuit-open, etc.). Watchdog re-drives with exponential
#               backoff.
#
# "synced" is retained as a back-compat alias that pre-Phase-3 writes
# may carry (the v1 vocabulary). Reads treat "synced" as equivalent to
# "linked"; new writes always use the canonical "linked"/"syncing"/
# "drift"/"error" form. Pre-existing rows do NOT need migration.
PLANE_SYNC_STATE_LINKED = "linked"
PLANE_SYNC_STATE_SYNCING = "syncing"
PLANE_SYNC_STATE_DRIFT = "drift"
PLANE_SYNC_STATE_ERROR = "error"
PLANE_SYNC_STATE_SYNCED_ALIAS = "synced"  # legacy v1 success marker

PLANE_SYNC_STATES: frozenset[str] = frozenset({
    PLANE_SYNC_STATE_LINKED,
    PLANE_SYNC_STATE_SYNCING,
    PLANE_SYNC_STATE_DRIFT,
    PLANE_SYNC_STATE_ERROR,
    PLANE_SYNC_STATE_SYNCED_ALIAS,  # accepted but never written
})

# States eligible for the periodic watchdog to re-drive. "linked" is the
# steady-state success marker and excluded — there is nothing to retry.
# "syncing" is also excluded because a sweep must NEVER overlap an
# in-flight sync (the manual endpoint's 409 idempotent return enforces
# the same rule at the HTTP layer).
PLANE_SYNC_STATES_RETRYABLE: frozenset[str] = frozenset({
    PLANE_SYNC_STATE_ERROR,
    PLANE_SYNC_STATE_DRIFT,
})

# Per-project cooldown (seconds) for the ``plane_sync_project`` agent tool.
# Prevents a tight LLM loop from hammering the Plane API. ``force=True``
# bypasses this gate.
PLANE_SYNC_COOLDOWN_S: float = 30.0

# Phase 3 retry machinery — default knobs. Tuned to be sane for an
# external SaaS API: not so tight that a flap hammers the server, not
# so loose that 21 stuck projects stay stuck for hours. All overrides
# live on ``ServicesConfig`` (see ``daemon/config.py``) and FAIL FAST
# when out-of-range.
#
# PLANE_SYNC_WATCHDOG_INTERVAL_SECONDS:
#   Steady-state cadence of the periodic sweep. 300s = 5min — Plane is
#   a SaaS API, hammering every minute is wasteful. Bounded by
#   ``ServicesConfig.plane_sync_watchdog_interval_seconds`` (ge=5).
PLANE_SYNC_WATCHDOG_INTERVAL_SECONDS: int = 300

# PLANE_SYNC_WATCHDOG_BACKOFF_BASE_SECONDS:
#   Base of the per-project exponential backoff. attempt_count=0/1 → no
#   extra wait; attempt_count=2 → 60s; attempt_count=3 → 120s; ...
#   Formula: min(MAX, BASE * 2 ** (attempt_count - 2)) — capped by
#   PLANE_SYNC_WATCHDOG_BACKOFF_MAX_SECONDS so a long-running outage
#   does not push retry delay into "hours" territory.
PLANE_SYNC_WATCHDOG_BACKOFF_BASE_SECONDS: int = 60
PLANE_SYNC_WATCHDOG_BACKOFF_MAX_SECONDS: int = 1800  # 30min ceiling

# PLANE_SYNC_WATCHDOG_MAX_ATTEMPTS:
#   Consecutive-failure threshold above which the watchdog STOPS
#   re-driving a project (writes a terminal "dead" hint to the logs and
#   to ``plane_last_error`` but does NOT touch ``plane_sync_state`` —
#   that field keeps the operator-visible "error" marker so the manual
#   endpoint can still be used to force a re-sync after the operator
#   has investigated). 5 attempts × 5min cadence ≈ 25min before
#   quarantine; the operator can call POST /api/plane/sync/{id} to
#   reset attempt_count and re-drive.
PLANE_SYNC_WATCHDOG_MAX_ATTEMPTS: int = 5

# Mapping from Ensemble ``ProjectStatus`` → Plane project state. Best-effort
# — Plane's state vocabulary differs from ours and we default to "active"
# for unknown values.
PLANE_STATUS_MAP: dict[str, str] = {
    "active": "active",
    "paused": "hold",
    "archived": "cancelled",
    "completed": "completed",
}

# ── Pause-report-recovery Phase 1 (DEFERRED marker reasons) ────────────────────
# Storage-layer contract (C1): the literal values below MUST match the
# storage enum / DDL predicate literals verbatim (UPPERCASE). The
# ``report_injections`` partial unique index
# (``uq_report_injections_oblig_triple``) uses the
# ``state IN ('PENDING','DEFERRED')`` predicate — the
# ``DEFERRED_REASON_*`` values below are the only values written to
# ``report_injections.deferred_reason`` by the pause drop-site writers
# (Site 1 — message_processing_pipeline.py:472-, Variant B live site —
# child_reports.py:2106-, Variant B idempotency guard —
# child_reports.py:1626-). Any new reason value is added to BOTH this
# list AND any DDL / docs in the same change.
DEFERRED_REASON_PAUSE_TOCTOU: str = "PAUSE_TOCTOU"
DEFERRED_REASON_PENDING_MESSAGES: str = "PENDING_MESSAGES"
DEFERRED_REASON_IDEMPOTENCY_SKIP: str = "IDEMPOTENCY_SKIP"
DEFERRED_REASON_RESUME_ROUTER: str = "RESUME_ROUTER"
# ── wi-1fbee2ec (report-obligation visibility, 2026-11-01) ──────────
# PROVENANCE value stamped by the SYNCHRONOUS terminalization mint
# (``child_reports._process_child_completion_db_sync``, the natural
# ReportInjection INSERT inside the ``begin_nested()`` SAVEPOINT).
# The row itself is state=PENDING (it carries the full artifact —
# ``report_message_id`` + content); the ``deferred_reason`` value
# distinguishes the SYNC outbox mint from the RDRS BACKFILL mints
# (``RESUME_ROUTER`` / ``PAUSE_TOCTOU`` / …) per the transactional
# -outbox provenance ruling (plan §8 part-1 invariant iii / DEC-3).
# This stretches the column's original "rationale for a DEFERRED
# marker" doc into a general row-provenance vocabulary — documented
# at the model (``report_injection/models.py``); zero DDL (TEXT,
# open-ended by design).
DEFERRED_REASON_SYNC_MINT: str = "SYNC_MINT"

# ── Injection routing (agent-instance-tools Phase 1) ────────────────────────────
# Phase 1 (agent-instance-tools) hoists the eligibility set that governs
# ``set_injection`` routing to ONE named constant. Previously the value
# was forked in two places with subtly different forms:
#   * ``daemon/routers/messages.py:39-42`` — a local frozenset (named).
#   * ``daemon/tools/job_queue.py:1787-1790`` — an INLINE TUPLE in
#     ``job_inject``'s status gate (NOT a named constant).
# The fork was a delta-fix target: any new caller (the agent-tool layer,
# or a future ``graph.py`` injection source) would have risked minting a
# THIRD copy. The hoist to ``daemon.constants`` (LOCKED choice — no
# Manager-attr alternative per delta-fix #4) eliminates the hazard.
#
# Semantics:
#   * ``RUNNING`` — the agent is in an active LLM turn; ``set_injection``
#     will be drained by the next ``agent_node`` pass.
#   * ``WAITING_CHILDREN`` — the parent is parked waiting for child
#     completion reports; the injection sits in the FIFO until the next
#     dispatch (typically a child report waking the instance). The drain
#     at ``daemon/graph.py:2871`` runs BEFORE the report injection at
#     ``:3021``, so user/agent FIFO entries land BEFORE child reports
#     in the same wake-up turn (W5 ordering — documented in
#     ``send_message``'s docstring + ``_full_doc_``).
#
# Consumers (must all import from here; do NOT introduce a third fork):
#   1. ``daemon/routers/messages.py`` (HTTP ``POST /messages``)
#   2. ``daemon/tools/job_queue.py`` (``job_inject`` tool)
#   3. ``daemon/tools/instance.py`` (agent-tool ``send_message``)
#   4. ``daemon/sources/registry.py`` (chat-source ``_handle_message``
#      — ``feature/chat-source-live-injection``, 2026-09-19; live-turn
#      injection for ``telegram:/slack:/discord:`` ingest mirroring
#      the web branch's status + graph-task guards).
#
# Test invariant (tests/unit/tools/test_instance_tools.py::test_k_…):
#   ``grep -n "_INJECTION_ELIGIBLE_STATUSES\s*=\s*{" daemon/`` must
#   return exactly ONE hit — this module. The router's local frozenset
#   and ``job_inject``'s inline tuple are GONE.
#
# wc-wake-report-integrity (T2, 2026-08-30): ``\"waiting_children\"`` was
# REMOVED from this set. A parked ``WAITING_CHILDREN`` parent has no
# live turn to absorb a mid-turn injection — only ``enqueue_message``
# (durable wake, first-class turn) can wake it. The legacy FIFO
# injection route is preserved behind the ``ENSEMBLE_WC_WAKE_ENQUEUE``
# kill-switch (C1-Q2 RESOLVED 2026-08-30; see
# ``daemon/services/instance_messaging.py::_resolve_wc_wake_enqueue_enabled``)
# via an EXPLICIT ``status == \"waiting_children\" and not <flag>``
# branch at each of the three call sites — the constant stays
# config-free per single-home convention. The transient flag-off
# window accepts the legacy semantics as the documented revert path.
INJECTION_ELIGIBLE_STATUSES: frozenset[str] = frozenset({
    "running",
})

# ── Chat-source routing-envelope allowlist ─────────────────────────────
# Per-provider allowlist of top-level ``IncomingMessage.metadata`` keys
# that a chat adapter is contractually required to populate. Used by
# the chat-source live-injection gate at
# ``daemon/sources/registry.py:_is_text_only_payload_for_chat_injection``
# to decide whether a message can safely take the RAM-FIFO injection
# lane (``manager.set_injection``) or must fall through to the durable
# ``enqueue_message_job`` path.
#
# Iteration 2 (2026-09-19, ``feature/chat-source-live-injection`` fix
# cycle): the prior blocklist (``not msg.metadata``) was dead-code in
# production — every chat adapter always populates non-empty provider
# metadata. A narrow allowlist degrades to durable fallthrough, which
# is the SAFE direction (an unknown key never strands an injection).
#
# Per-provider reply-path verdicts (verified that the agent's outbound
# send path does NOT depend on per-message metadata that only the
# durable path carries):
#
#   * ``slack``  — slack/adapter.py:813-825 (mint); reply path at
#     slack/adapter.py:380-449 routes via ``external_user_id`` format
#     ``{workspace}:{channel_or_user_id}[:{thread_ts}]`` (:401) +
#     mapping-side ``mapping.mapping_metadata.get("slack_thread_ts")``
#     fallback (:439-440). Per-message metadata is NOT required for
#     reply routing. ✓
#   * ``telegram`` — telegram.py:558-573 (mint); reply path at
#     telegram.py:262-326 reads ``message.metadata.get("reply_chat_id")``
#     with ``external_user_id`` fallback (:280) — and ``external_user_id``
#     is always a valid Telegram chat_id (``user_id`` for private chats,
#     ``chat_id`` for groups), so the fallback always routes correctly.
#     Per-message metadata is NOT required. ✓
#   * ``discord`` — discord/adapter.py:1024-1038 / :1170-1196 (mint); reply
#     path at discord/adapter.py:1589-1627 routes via ``_resolve_send_target``
#     (:1363-1437) which reads mapping.metadata (Discord does NOT
#     populate ``reply_chat_id`` in message metadata — channel/thread
#     routing lives on the mapping, set at first-message time via
#     ``extra_mapping_metadata`` in registry.py:820-824). Per-message
#     metadata is NOT required. ✓
#
# Sources (each entry cited from the adapter's metadata construction
# site):
#   * slack      — slack/adapter.py:813-825 (+ /new at :829-830)
#   * discord    — discord/adapter.py:1092-1099 (text) and :1204-1209 (slash)
#   * telegram   — telegram.py:558-573 (+ /new at :579-580)
ROUTING_ENVELOPE_KEYS: dict[str, frozenset[str]] = {
    "slack": frozenset({
        "slack",
        "agent",
        "reply_chat_id",
        "force_new_instance",
        "command",
    }),
    "discord": frozenset({
        "discord",
        "agent",
        "force_new_instance",
        "command",
    }),
    "telegram": frozenset({
        "telegram",
        "agent",
        "reply_chat_id",
        "force_new_instance",
        "command",
    }),
}

# DEFECT A (dispatch-lane stranding fix, feature/fix-question-resume-stuck,
# 2026-09-14): membership in this set is NECESSARY but NOT SUFFICIENT for
# the RAM-FIFO injection lane. Every consumer MUST additionally verify a
# live graph consumer exists (``InstanceManager.has_live_graph_task``)
# before calling ``set_injection`` — a spawn-created child that was
# cascade-paused and cascade-resumed WITHOUT ever being dispatched reads
# ``running`` while having no graph (zero task/message/checkpoint rows),
# and an injection into it is stranded in memory forever (the graph that
# would drain ``_pending_injections`` never runs). Graphless ``running``
# targets route through the durable enqueue pipeline instead. The
# constant itself stays a pure status set (single-home, config-free).

# Terminal instance statuses — companion to ``INJECTION_ELIGIBLE_STATUSES``
# above. The four instance statuses that ``send_message``'s routing helper
# (``daemon/tools/instance.py::_route_send_message``) maps to the
# terminal-revive branch: ``enqueue_message`` dispatches via the shared
# ``_prepare_enqueued_message`` path, which reactivates the instance.
# Previously this set lived as a module-local ``_TERMINAL_STATUSES``
# frozenset in ``daemon/tools/instance.py``; it is hoisted here for the
# same fork-prevention reason as ``INJECTION_ELIGIBLE_STATUSES`` — one
# canonical home for routing-relevant status sets, so future consumers
# (routers, tools, lifecycle) import instead of re-declaring.
#
# Values mirror ``InstanceStatus`` (daemon/repositories/instance/models.py):
# COMPLETED, TERMINATED, ERROR, FAILED. Naming convention: inline docstrings
# above status-set constants list the enum NAMES in UPPERCASE for readability
# (matching the enum definition), while the constant VALUES are lowercase
# strings — the runtime vocabulary ``send_message``'s routing helper
# compares against. Kept as raw strings so ``daemon.constants`` stays
# dependency-free.
TERMINAL_INSTANCE_STATUSES: frozenset[str] = frozenset({
    "completed",
    "terminated",
    "error",
    "failed",
})

# Alive-instance status literal — companion to ``TERMINAL_INSTANCE_STATUSES``
# above. Used by the long-tool-nudge parent-status gate (``deliver_long_tool_nudge``
# in ``daemon/services/long_tool_nudge.py``) and any other caller that needs
# to branch on the PAUSED state without depending on the ``InstanceStatus``
# enum (which would create a ``daemon.constants → daemon.repositories``
# cycle). Mirrors ``InstanceStatus.PAUSED.value`` exactly. Adding a new
# "pause-equivalent" status means adding the literal here AND updating the
# ``InstanceStatus`` enum in the same change.
INSTANCE_STATUS_PAUSED: str = "paused"

# Alive instance statuses — companion to ``TERMINAL_INSTANCE_STATUSES``
# above. The five instance statuses that gate liveness checks across the
# reconciler/drift-cancel code path:
#   * ``daemon/manager.py::_is_parent_alive`` (parent-status guard for
#     cascade resume + sub-shape (c) carrier-revival).
#   * ``daemon/services/job_recovery_service.py::_is_instance_alive``
#     (used by drift sweep + ``reconcile_drift_states`` Pattern d Fix 2
#     — the alive-instance guard that prevents the wedge-fix class from
#     re-opening).
#
# Previously this set had TWO homes (fork hazard — review minor (a) from
# the wedge-fix batch):
#   * ``daemon/services/job_recovery_service.py:52-58`` — local
#     ``_ALIVE_INSTANCE_STATUSES`` set (``InstanceStatus`` enum refs).
#   * ``daemon/manager.py:_is_parent_alive`` — inline literal set
#     (same five members, hard-coded).
# Two copies on a set that gates drift-cancels is a silent-divergence
# risk: if a future status is added to one copy and not the other, the
# safety net silently de-syncs and the wedge class re-opens. This
# constant is the single definition; both consumers import it.
#
# Values mirror ``InstanceStatus`` (daemon/repositories/instance/models.py):
# IDLE, RUNNING, PAUSED, QUEUED, WAITING_CHILDREN. Naming convention:
# inline docstrings above status-set constants list the enum NAMES in
# UPPERCASE for readability (matching the enum definition), while the
# constant VALUES are lowercase strings — the runtime vocabulary both
# consumers compare against. Kept as raw strings so ``daemon.constants``
# stays dependency-free.
#
# Test invariant (``tests/unit/test_reconciler_wedge_fix.py::
# TestAliveInstanceStatusesMembership.test_alive_instance_statuses_membership``
# — the membership pinning test added during the wedge-fix
# post-merge cleanup): the five members above are byte-identical
# to the pre-hoist local definition at
# ``daemon/services/job_recovery_service.py:52-58``. Companion
# behavioral test (T2b) lives at
# ``tests/job_queue/test_seam_invariants.py:3413``
# (``test_reconciler_pattern_d_skips_alive_instance_with_terminal_job``)
# — it pins the behavior; this test pins the membership. Any new
# member must be added here AND in any DDL / docs in the same
# change.
ALIVE_INSTANCE_STATUSES: frozenset[str] = frozenset({
    "idle",
    "running",
    "paused",
    "queued",
    "waiting_children",
})


# ── Non-terminal TASK statuses (running-zombie cycle 3, 2026-10-21) ────────────
#
# A ``task`` row whose status is in this set means "a turn is IN
# FLIGHT on this instance". The canonical home for the set — the same
# fork-prevention shape as the instance-status sets above (a duplicated
# status set is a silent-divergence risk; the codebase's own comment on
# ``ALIVE_INSTANCE_STATUSES`` says so).
#
# Consumers:
#   * ``daemon/services/mission_live_guard.py`` — the MEMBER-ALIVE
#     companion leg: a non-terminal member that owns a LIVE task row
#     that is YOUNGER than the guard's staleness horizon counts as
#     ALIVE (not stale), so the zombie backstop does not break a tree
#     whose member is mid-turn (fail-MISS over a false completion).
#   * ``daemon/services/mission_strand_healer.py`` — the
#     running-zombie strand's root-level leg (a live task row on the
#     ROOT means a turn is still in flight).
#
# Values mirror ``TaskStatus`` (``daemon/repositories/task/models.py``):
# PENDING, RUNNING, PAUSED. ``processing`` is LEGACY task vocabulary —
# it is NOT a ``TaskStatus`` member (the enum carries PENDING /
# RUNNING / PAUSED / COMPLETED / FAILED / CANCELLED) — and the set
# keeps it DELIBERATELY for legacy rows, so a legacy in-flight turn
# still counts as live work. Kept as raw strings so
# ``daemon.constants`` stays dependency-free.
#
# NOTE (2026-10-21, cycle 4): the INSTANCE repository's own live-task
# list (behind ``has_live_work`` —
# ``daemon/repositories/instance/repository.py``) carries only
# ``pending``/``running``/``paused`` — it answers a DIFFERENT
# question ("does this instance have live work for the zombie scan").
# The guard's leg therefore decides on THIS set (the canonical one, the
# SSOT), so the legacy ``processing`` shape stays protected; the
# repository's probe answer never vetoes it.
NON_TERMINAL_TASK_STATUSES: frozenset[str] = frozenset({
    "pending",
    "running",
    "paused",
    "processing",
})


# ── Source-Validation Boundary (stability-backlog item 7, F2 pre-close) ────────

# Reserved source values for the ``source`` field of ``JobItem`` /
# ``MessageQueue``. These originate inside the daemon and are NOT
# forgeable by user-supplied HTTP bodies. Internal callers stamp them
# directly via ``manager.enqueue_message(source=...)`` /
# ``service.enqueue(source=...)``; the HTTP boundary rejects them with
# 422 so a frontend bug or hostile body cannot impersonate an internal
# dispatch lane (which would subvert the dispatch-source guard at
# ``daemon/services/instance_messaging.py:2280-2339`` — e.g. forging
# ``internal_report:<child>`` would route a user message through the
# original-source lookup path used for completion reports).
#
# Match semantics (see :func:`is_reserved_source` below):
#   * Colon-terminated members are matched by ``str.startswith`` so
#     ``internal_report:abc:msg`` is caught by ``"internal_report:"``.
#   * Non-colon members (``cascade_resume``, ``api_resume_fallback``)
#     are matched by exact equality — a custom user source
#     ``"cascade_resume_v2"`` must NOT be collateral-blocked because
#     it merely starts with the reserved string.
#
# Membership pinned by
# ``tests/unit/routers/test_source_reservation.py::
# TestReservedSourcePrefixesConstant`` — same fork-prevention shape as
# ``INJECTION_ELIGIBLE_STATUSES`` above. Single-home check:
# ``grep -rn --include="*.py" "RESERVED_SOURCE_PREFIXES" daemon/``
# MUST show exactly ONE assignment — the annotated declaration below
# (the ``: frozenset[str]`` annotation sits between the name and
# ``=``, so ``name\s*=\s*{`` patterns cannot match it). No
# per-consumer fork allowed.
#
# Provenance (where each value is stamped):
#   * ``"system:"``                       — infrastructure notices,
#                                          e.g. ``system:watchdog``
#                                          hang-notice (instance
#                                          messaging dispatch-source
#                                          guard:2284-2308).
#   * ``"internal_agent:"``               — agent-to-agent message lane
#                                          (``daemon/graph.py:2942``,
#                                          ``daemon/services/work_notifier.py:293``
#                                          job-event ping,
#                                          ``daemon/services/message_processing_pipeline.py:706``
#                                          for the special job-event
#                                          prefix).
#   * ``"internal_report:"``              — completion-report drain
#                                          (``daemon/graph.py:3169``,
#                                          ``daemon/services/child_reports.py:2744``,
#                                          ``daemon/repositories/report_injection/repository.py:633``).
#   * ``"internal_error_report:"``        — error-report drain
#                                          (``daemon/services/error_reporting.py:745``,
#                                          dedup key at :419).
#   * ``"internal_invoke_and_wait:"``     — invoke_agent_and_wait tool
#                                          (``daemon/utils.py:645``,
#                                          documented as non-user
#                                          origin in
#                                          ``daemon/tools/upgrade_journal.py:1070``).
#   * ``"internal_chart_reuse:"``         — generate_chart charter-reuse
#                                          enqueue (``daemon/tools/chart_tools.py``).
#   * ``"instance_ops:"``                  — the audited ``instance_nudge``
#                                          tool lane
#                                          (``daemon/tools/instance_ops.py:966``,
#                                          ``:1112``, ``:1117`` — the
#                                          enqueue lane and the live
#                                          injection lane). Added by the
#                                          completion-subsystem D4(i)
#                                          stamp widening: the nudge is
#                                          daemon-authored traffic, never
#                                          a user message.
#   * ``"cascade_resume"``                — answer-gate cascade resume
#                                          (``daemon/manager.py:9285``,
#                                          ``daemon/services/watchover_service.py:676,722``).
#   * ``"api_resume_fallback"``           — messages router fallback
#                                          enqueue
#                                          (``daemon/routers/messages.py:282``).
#   * ``"explore:"``                      — kb-importer hand-off from the
#                                          explore tool
#                                          (``daemon/tools/knowledge_tools.py:323``).
#   * ``"experience:"``                   — kb-writer hand-off from the
#                                          experience tool
#                                          (``daemon/tools/knowledge_tools.py:389``).
#   * ``"blueprint-sidecar:"``            — blueprinter drift-signal
#                                          sidecar enqueue
#                                          (``daemon/tools/knowledge_tools.py:470``).
#   * ``"agent:"``                        — server-derived agent-caller
#                                          origin on the job tools
#                                          (``daemon/tools/job_queue.py:550``
#                                          and ``:1062``; the
#                                          empty-caller fallback is
#                                          ``internal_agent:unknown``,
#                                          itself covered above).
#   * ``"watchover_next_command"``        — terminal-activation
#                                          follow-up enqueue
#                                          (``daemon/services/watchover_service.py:1382``).
#   * ``"skill_metric_scan"``             — periodic skill-evolution
#                                          scan direct enqueue
#                                          (``daemon/manager.py:4024``).
#   * ``"skill_evolution"``               — skill_job_dispatcher stamp
#                                          (``SOURCE_TAG`` at
#                                          ``daemon/services/skill_job_dispatcher.py:76``,
#                                          stamped at ``:257``).
#   * ``"admin-endpoint"``                — blueprinter REST trigger
#                                          (helper default at
#                                          ``daemon/services/blueprint_job_helper.py:42``,
#                                          stamped by
#                                          ``daemon/routers/blueprints.py:300``).
#   * ``"auto-scan"``                     — blueprinter scan-service
#                                          trigger
#                                          (``daemon/services/blueprint_scan_service.py:316``).
#   * ``"scheduler"``                     — scheduler adapter trigger
#                                          enqueue — userless pure-daemon
#                                          identity, same trust class as
#                                          ``admin-endpoint`` /
#                                          ``auto-scan``
#                                          (``daemon/sources/adapters/scheduler.py:765``).
#
# Deliberately NOT in the set (legitimate user origins — an end-user
# identity rides the request; userless pure-daemon identities such as
# ``admin-endpoint`` / ``auto-scan`` / ``scheduler`` mint no user
# identity, are daemon-minted trust anchors, and are reserved above):
#   * ``"api"``                           — default + bare-api origin;
#                                          the full F2 P2.3 user-origin
#                                          question stays gated/out of
#                                          scope per the stability
#                                          backlog (item 7 preamble).
#   * ``"telegram:"`` / ``"webhook:"`` /
#     ``"whatsapp:"`` / ``"discord:"`` /
#     ``"slack:"``                        — channel adapters, all
#                                          stamped on the inbound
#                                          adapter side and reflected
#                                          back into ``JobItem.source``
#                                          by the source dispatcher.
#   * ``"dependency_bus"``                — FollowUp.source field default
#                                          (``daemon/services/dependency_bus.py:159``),
#                                          kept only as the legacy-payload
#                                          deserialization fallback
#                                          (``from_payload`` :210) — no active
#                                          mint site today; the only mint
#                                          (``daemon/tools/instance.py:538``)
#                                          stamps ``internal_agent:``, which IS
#                                          reserved above.
#   * Arbitrary custom strings from
#     integrated frontends / hooks. A user source value is a
#     free-form identifier — pinning the F2 user-origin whitelist is
#     a separate, deferred decision; this constant only pins the
#     reserved INTERNAL half so the boundary is enforceable today.
RESERVED_SOURCE_PREFIXES: frozenset[str] = frozenset({
    # Colon-terminated families (matched by ``startswith``).
    "system:",
    "internal_agent:",
    "internal_report:",
    "internal_error_report:",
    "internal_invoke_and_wait:",
    "internal_chart_reuse:",
    "explore:",
    "experience:",
    "agent:",
    "blueprint-sidecar:",
    "instance_ops:",
    # Non-colon exact values (matched by exact equality).
    "cascade_resume",
    "api_resume_fallback",
    "watchover_next_command",
    "skill_metric_scan",
    "skill_evolution",
    "admin-endpoint",
    "auto-scan",
    "scheduler",
    # agent-restart §2.5 row (h) (T0a′): the R18 auto-dispatch
    # first-turn fallback previously minted a bare ``"api"`` source when
    # no caller id resolved — an AGENT-path dispatch stamped with the
    # HTTP-chat-lane literal, which is inside the provenance arm set
    # (``classify_user_origin`` exact-``"api"``). The fallback now mints
    # this reserved literal (never user-origin — fail-closed), removing
    # an agent-path-minted direct-window input from BOTH the upgrade
    # factor-2 classifier surface (strictly-strengthening, N4) and the
    # restart provenance gate.
    "auto_dispatch_fallback",
})


def is_reserved_source(source: str | None) -> bool:
    """Return True if ``source`` matches a reserved internal origin.

    Match semantics:
      * Colon-terminated members of :data:`RESERVED_SOURCE_PREFIXES`
        are matched by ``str.startswith``.
      * Non-colon members are matched by exact equality.

    ``None`` and the empty string return False — the HTTP-boundary
    caller treats them as "no user-supplied value" and lets the
    underlying Pydantic default (``"api"``) fill in. Internal
    callers that pass ``None`` directly to
    ``manager.enqueue_message`` are unaffected (the helper is a
    boundary check, not a guard on the enqueue path itself).
    """
    if not isinstance(source, str) or not source:
        return False
    # Colon-terminated families — prefix-match.
    for reserved in RESERVED_SOURCE_PREFIXES:
        if reserved.endswith(":") and source.startswith(reserved):
            return True
    # Non-colon exact values — exact-match.
    if source in RESERVED_SOURCE_PREFIXES:
        return True
    return False


# ════════════════════════════════════════════════════════════════════════════════
# INTERNAL STAMP SET — completion-subsystem D4(i)
# ════════════════════════════════════════════════════════════════════════════════
#
# Source-prefix namespaces whose enqueue-lane delivery is INTERNAL
# traffic (never user-authored). The enqueue lane stamps every
# HumanMessage built from one of these sources with
# ``additional_kwargs={"injected_message": True, "source": <source>}``
# so the attestation scanner's exclusion ladder classifies it as
# internal and the SOURCE U anchor (the "last real user message")
# never moves onto it.
#
# This constant is the CANONICAL home of the set. Two consumers import
# it:
#
#   * ``daemon/services/instance_messaging.py``
#     (``_INTERNAL_STAMPED_SOURCE_PREFIXES`` — the writer that stamps
#     the HumanMessage).
#   * ``daemon/services/attestation_scanner.py``
#     (``_INTERNAL_STAMPED_SOURCE_PREFIXES`` — the reader that
#     recognizes the stamped shape in the exclusion ladder, branch 4b).
#
# The writer and the reader MUST agree exactly: branch 4b is a
# fail-closed defense-in-depth check that requires the source to be in
# the same set the writer stamps from. Keeping ONE canonical tuple
# here makes the divergence impossible (the pre-D4(i) state had two
# hand-maintained copies of a 4-tuple).
#
# D4(i) widened the set from 4 to 16 members. The four original
# members (``internal_report:`` / ``internal_error_report:`` /
# ``internal_agent:`` / ``system:``) are unchanged.
#
# WHY the widening matters (completion-subsystem defect D4(i)):
# every member below is a daemon-minted lane that lands on the
# LEADER'S OWN stream. While such a message stayed BARE, the
# attestation scanner classified it as a REAL USER message, which
# MOVED the SOURCE U anchor and ERASED the delegation window — the
# leader's own ``send_message`` delegation fell out of the window and
# ``attestation_required`` collapsed to False. The highest-traffic
# bare re-anchorer was ``agent:{caller}`` (the job_continue
# self-continuation lane, x111 in the all-time job-source census).
#
# Match semantics mirror :func:`is_reserved_source`: colon-terminated
# members match by ``str.startswith``; non-colon members match by
# EXACT equality (so ``auto-scan`` does not swallow a hypothetical
# ``auto-scan-2``). The helper
# :func:`daemon.services.instance_messaging._stamped_additional_kwargs`
# implements that split.
#
# NEVER add a genuine user lane here. ``api`` / the chat source types
# (``telegram:`` / ``slack:`` / ``discord:`` / ``whatsapp:``) /
# ``api_resume_fallback`` are pinned OUT by
# ``tests/unit/test_source_stamp_never_stamped_guards.py``.
#
# ``scheduler`` is DELIBERATELY absent (product ruling): the scheduler
# is the de-facto requestor of a scheduled mission, so its message
# anchors by design — stamping it would push the anchor to a prior
# real user or to the scanner's -1 whole-list fallback (noisy).
INTERNAL_STAMPED_SOURCE_PREFIXES: tuple[str, ...] = (
    # ── Colon-terminated families (prefix-matched) ──────────────────
    "internal_report:",
    "internal_error_report:",
    "internal_agent:",
    "system:",
    "instance_ops:",
    "agent:",
    "explore:",
    "experience:",
    "blueprint-sidecar:",
    # ── Non-colon exact values (exact-matched) ──────────────────────
    "cascade_resume",
    "auto_dispatch_fallback",
    "watchover_next_command",
    "skill_metric_scan",
    "skill_evolution",
    "admin-endpoint",
    "auto-scan",
)


def is_internal_stamped_source(source: str | None) -> bool:
    """Return True when ``source`` is an internal (non-user) source.

    The single source of truth for "is this enqueue-lane delivery
    daemon-authored traffic?". Consumers:

      * ``daemon/services/instance_messaging.py`` — decides whether to
        stamp ``injected_message=True`` onto the constructed
        HumanMessage.
      * ``daemon/services/attestation_scanner.py`` — the exclusion
        ladder's branch 4b (fail-closed defense in depth).
      * ``daemon/services/instance_messaging.py`` — the ``msg_type``
        derivation (AGENT / SYSTEM vs HUMAN).

    Match semantics mirror :func:`is_reserved_source`: colon-terminated
    members match by ``str.startswith``; non-colon members match by
    exact equality.

    ``None`` and the empty string return False — an absent source is
    the plain user lane (the HTTP boundary fills in ``"api"`` before
    the enqueue).
    """
    if not isinstance(source, str) or not source:
        return False
    for prefix in INTERNAL_STAMPED_SOURCE_PREFIXES:
        if prefix.endswith(":"):
            if source.startswith(prefix):
                return True
        elif source == prefix:
            return True
    return False


# ════════════════════════════════════════════════════════════════════════════════
# INTERNAL msg_type CLASSIFICATION — completion-subsystem D4(i)
# ════════════════════════════════════════════════════════════════════════════════
#
# The enqueue lane derives the persisted ``MessageQueue.type`` from the
# message source. Before D4(i) only three families existed
# (``internal_report:`` → COMPLETION_REPORT, ``internal_error_report:``
# → ERROR_REPORT, ``internal_agent:`` → AGENT); everything else fell
# into the HUMAN default — INCLUDING the daemon-minted lanes. Two
# consequences were load-bearing defects:
#
#   * ``system:`` on a TERMINAL instance derived HUMAN, so the
#     fresh-episode discriminator (``priority == 1 AND msg_type ==
#     HUMAN``) fired the attestation-ledger reset for a system
#     notice — an internal message wiping the leader's deny memory
#     (acknowledged defect, ``instance_messaging.py`` :2411-2426).
#   * ``agent:{caller}`` (the job_continue self-continuation lane,
#     x111 in the all-time job-source census) derived HUMAN while the
#     ANONYMOUS fallback (``internal_agent:unknown``) derived AGENT —
#     a named≡anonymous INVERSION.
#
# D4(i) adds the missing arms. The groups below are the single source
# of truth for the classification; the union of the four groups is
# exactly :data:`INTERNAL_STAMPED_SOURCE_PREFIXES` (pinned by
# ``tests/unit/test_source_stamp_matrix_d4i.py``).

#: Colon-terminated internal families that derive ``MessageType.AGENT``.
INTERNAL_AGENT_TYPED_SOURCE_PREFIXES: tuple[str, ...] = (
    "internal_agent:",
    "instance_ops:",
    "agent:",
    "explore:",
    "experience:",
    "blueprint-sidecar:",
)

#: Colon-terminated internal families that derive ``MessageType.SYSTEM``.
INTERNAL_SYSTEM_TYPED_SOURCE_PREFIXES: tuple[str, ...] = ("system:",)

#: Exact-match internal sources that derive ``MessageType.AGENT``.
INTERNAL_AGENT_TYPED_EXACT_SOURCES: frozenset[str] = frozenset({
    "cascade_resume",
    "auto_dispatch_fallback",
    "watchover_next_command",
    "skill_metric_scan",
    "skill_evolution",
    "admin-endpoint",
    "auto-scan",
})

#: The completion-report family prefix (``internal_report:{child}``) —
#: it derives ``MessageType.COMPLETION_REPORT``.
INTERNAL_REPORT_SOURCE_PREFIX: str = "internal_report:"

#: The error-report family prefix (``internal_error_report:{child}``) —
#: it derives ``MessageType.ERROR_REPORT``.
INTERNAL_ERROR_REPORT_SOURCE_PREFIX: str = "internal_error_report:"

#: Colon-terminated internal families that derive the REPORT msg types
#: (``internal_report:`` → COMPLETION_REPORT, ``internal_error_report:``
#: → ERROR_REPORT). The canonical SET of report-family prefixes, built
#: from the two canonical literals above — the enqueue lane imports
#: this tuple (and the members it needs to disambiguate) so no report
#: prefix is hardcoded outside this module.
INTERNAL_REPORT_TYPED_SOURCE_PREFIXES: tuple[str, ...] = (
    INTERNAL_REPORT_SOURCE_PREFIX,
    INTERNAL_ERROR_REPORT_SOURCE_PREFIX,
)


# Case-sensitivity invariant (deliberate — do NOT casefold this helper).
#   * Every stamp site mints the exact lowercase literals in
#     ``RESERVED_SOURCE_PREFIXES`` — no daemon path ever produces a
#     case-variant.
#   * The internal dispatch sinks match case-SENSITIVELY (bare
#     ``startswith`` / exact equality at
#     ``daemon/services/instance_messaging.py:2290-2299`` and
#     ``daemon/services/message_processing_pipeline.py:702-708``), so a
#     case-variant body value (e.g. ``"SYSTEM:watchdog"``) would NOT be
#     system-recognized as internal even if it reached a queue — it
#     flows as an inert free-form external source. Casefolding here
#     would claim a contract the sinks do not honor AND over-block
#     free-form user identifiers (e.g. ``"Agent:my-app"``) that are
#     harmless today.
#   * If any sink is ever changed to casefolded matching, update the
#     sink AND this helper together — they must agree exactly. The
#     case-sensitive behavior is pinned by
#     ``tests/unit/routers/test_source_reservation.py::
#     TestReservedSourcePrefixesConstant::
#     test_helper_is_deliberately_case_sensitive``.


def is_chat_source(source: str | None) -> bool:
    """Return True if ``source`` matches an interactive-chat origin.

    Match semantics: PREFIX match against
    :data:`CHAT_SOURCE_PREFIXES` (``"telegram:"``, ``"slack:"``,
    ``"discord:"``) — NOT exact-match. The mint site
    (``daemon/sources/registry.py:857``) always appends
    ``:<external_user_id>``, so concrete rows look like
    ``telegram:alice:1``; prefix semantics catch every concrete row.
    This mirrors the ``is_reserved_source`` colon-family shape and
    differs from it in one way: ``CHAT_SOURCE_PREFIXES`` carries NO
    non-colon exact members, so there is no exact-equality arm here.

    ``None`` and the empty string return False — same boundary
    contract as :func:`is_reserved_source` (the HTTP-boundary caller
    treats them as "no user-supplied value").

    Case-SENSITIVE (deliberate — do NOT casefold). Every mint site
    stamps the exact lowercase literals in
    :data:`CHAT_SOURCE_PREFIXES`; a case-variant body value (e.g.
    ``"TELEGRAM:foo"``) is NOT system-recognized as a chat origin —
    it flows as an inert free-form external source, same contract as
    the reserved-source helper (pinned by
    ``tests/unit/routers/test_source_reservation.py::
    TestChatSourcePrefixesConstant::
    test_helper_is_chat_source_deliberately_case_sensitive``).

    Asymmetry pin: ``webhook:`` / ``whatsapp:`` are deliberately
    EXCLUDED from the chat lane (CI/automation vs interactive chat) —
    ``is_chat_source("webhook:gh-hook")`` and
    ``is_chat_source("whatsapp:1234")`` return False. See the
    :data:`CHAT_SOURCE_PREFIXES` provenance comment above and
    ``USER_ORIGIN_CHAT_SOURCE_TYPES`` (``daemon/tools/upgrade_journal.py``,
    the registry-backed live-upgrade gate set) for the broader
    user-origin classification.
    """
    if not isinstance(source, str) or not source:
        return False
    return any(source.startswith(prefix) for prefix in CHAT_SOURCE_PREFIXES)


# Exhaustion-severity marker (monitoring-followups). Stamped as an
# exception attribute by the agent_node loud-ERROR handler
# (daemon/graph.py) on validation-family exceptions the moment they
# reach that handler — which for this family can only happen after the
# retry budget is burned (both classes are unconditional
# TRANSIENT_EXCEPTIONS members, the sole raise site
# (``validate_llm_response``) lives INSIDE the retry scope, and the
# ``Retrying(reraise=True)`` wrapper hands the original exception over
# only when the predicate refuses further attempts). Read by
# ``_classify_error_type`` (daemon/services/message_processing_errors.py)
# to mint the ``validation_error_exhausted`` lane, which
# ``CRITICAL_ERROR_TYPES`` (daemon/services/error_reporting.py)
# severity-maps to critical. Plain validation errors keep the legacy
# ``validation_error`` lane (severity warning).
RETRY_BUDGET_EXHAUSTED_MARKER: str = "retry_budget_exhausted"

# ── Report Integrity (wc-wake-report-integrity Wave 1) ────────────────────────
#
# S3 scoping note (council follow-up, 2026-08-30): the Wave-1
# observability instruments below — ``REPORT_SANITY_MARKER`` (the (c)
# passive marker), ``REPORT_INTEGRITY_JUNK_REPORT_TOTAL`` (the NR-3 junk
# counter), and the marker-append gate ``SANITY_FLAG_VERSION`` — are
# ALWAYS-ON observability. Their rollback seam is ``SANITY_FLAG_VERSION``
# alone; they are NOT gated by the Wave-2 B-guard kill-switch
# (``WC_REPORT_INTEGRITY_B_TERMINAL_WAITING_GUARD_ENABLED``, defined in
# the next section). The B-guard flag controls ONLY (b) declared-waiting
# ENFORCEMENT (notice injection, B.S.1-iii / B.S.2). Operators reading
# the env table should not assume the B-guard flag suppresses (c)
# emission or NR-3 counting — it does not. Pinned by the
# TestMarkerCitationGateS1 class + the registry-completeness tests.

# (c) Passive report-sanity marker (C2-D2.9 LOCKED, DESCRIPTIVE-ONLY).
# Appended to TERMINAL completion reports whose source history shows zero
# tool-call evidence in a short history (see
# ``ChildReportsService._is_zero_tool_short_history``). Byte-for-byte
# pinned by ``tests/unit/services/test_child_reports.py::
# TestSanityConstantsRegistry`` — the directive half ("treat as interim,
# not completion") deliberately lives in (d) prompt guidance, NEVER here.
REPORT_SANITY_MARKER: str = "[REPORT SANITY: zero tool-call evidence in source history]"

# Separately-versioned rollback seam for the (c) marker (ruling S8; mirror
# ``LIMITS_GOVERNOR_RECURSION_GUARD_ENABLED`` precedent). The marker appends
# only while this equals 1: bumping to 0 (or any future value, e.g. 2)
# SUPPRESSES the marker while leaving the code paths live — no revert
# needed if the marker ever breaks downstream consumers. Bump rationale
# belongs in CHANGELOG.md next to the code change.
SANITY_FLAG_VERSION: int = 1

# NR-3 junk-rate metric name (Prometheus-style). Counter is observability
# only — it never changes report content. Increment site:
# ``ChildReportsService._get_last_assistant_message_raw`` (BEFORE the
# skip_repair and report_repair.enabled short-circuits so ALL terminal
# completions count); sink seam: ``daemon/services/report_integrity_metrics``.
REPORT_INTEGRITY_JUNK_REPORT_TOTAL: str = "report_integrity_junk_report_total"

# NR-2 (C2-D2.15 LOCKED): the ONE source of truth for agent IDs whose
# completion reports are exempt from report repair AND from the (c) sanity
# marker. ``ReportRepairConfig.repair_excluded_agents`` derives its default
# from this frozenset; the documented env override
# (``REPORT_REPAIR_EXCLUDED_AGENTS``, comma-separated — REPLACES the set)
# remains the per-deployment escape hatch.
#
# Members are text-only-by-design agents whose short, zero-tool-call
# reports are legitimate work products, NOT silent-death evidence:
#   * ``wanderer`` / ``explorer`` — exploration agents; naturally concise
#     final reports (original 2026-08-11 spec).
#   * ``watcher`` — included at NR-2 landing (evidence-based call):
#     ``agents/watcher/meta.json`` has ``tools.allow: []`` — it STRUCTURALLY
#     cannot emit tool_calls, so the zero-evidence predicate would match
#     100% of its reports; its verdict output is text-only by design.
#     (Today no daemon code path spawns watcher instances — the watchover
#     flow invokes it as an inline single-call LLM evaluator — so this
#     entry is defensive; it becomes load-bearing the moment a watcher
#     instance rides the report path.) Third text-only-by-design member ⇒
#     D2.15/OQ-1 re-open trigger (generic per-agent opt-out) is now MET —
#     flagged to the component owner, NOT built here.
REPORT_REPAIR_EXCLUDED_AGENTS: frozenset[str] = frozenset(
    {"wanderer", "explorer", "watcher"}
)


# ── wc-wake-report-integrity (Wave 2 — B.S.8 PARTIAL) ────────────────────────
#
# Kill-switch registry entries for the Wave-2 report-integrity gates.
# Both env names are RESERVED at this commit (B.S.1-i PREDICATE-FUNCTION-ONLY).
# The env bindings (config.py field + ``_resolve_*_enabled()`` helper,
# mirroring the ``LIMITS_GOVERNOR_RECURSION_GUARD_ENABLED`` precedent at
# ``daemon/repositories/instance/repository.py:65`` and the
# ``ENSEMBLE_WC_WAKE_ENQUEUE`` precedent for C1-Q2) land at stage iii
# (B.S.1-iii / B.S.8 registry test) — that commit also asserts the
# registry test for BOTH env names, including the reserved-unused (a).
#
# Decisions: C2-D2.5 (b) ships in this component; C2-D2.5-FLIP
# (leader-confirmed 2026-08-30) commits to the enforcement flip
# after ≤2-week soak or immediately on any silent-death incident;
# C2-D2.2 ((a) does NOT land initially; WITHDRAWN — subsumed by (c)).
#
# ────────────────────────────────────────────────────────────────────────────

# (b) Terminal-child-aware waiting guard (decisions.md C2-D2.5 LOCKED,
# C2-D2.6 LOCKED, C2-D2.7 LOCKED, C2-D2.8 LOCKED, C2-D2.18 LOCKED).
# Wave-2 stage-iii (B.S.1-iii) wires the config.py env binding. The
# pre-committed D2.5-FLIP default promotion LANDED 2026-10-31: unset
# now resolves ON (enforcement) and the explicit ``=0`` is the
# retained kill switch back to stage-ii log-only — the resolver
# caches once per process, so a flip (either direction) requires a
# restart. Token/blank semantics are single-homed in
# ``daemon/config.py::ReportIntegrityConfig`` (unset → ON;
# set-but-blank/unknown FAILS BOOT at config validation).
#
# S3 scoping note (council follow-up, 2026-08-30): this flag gates ONLY
# (b) ENFORCEMENT (notice injection via B.S.1-iii / B.S.2). It does NOT
# gate (c) marker emission, the NR-3 junk counter, or any other Wave-1
# observability instrument — their rollback seam is ``SANITY_FLAG_VERSION``
# (defined above), not this env. Operators flipping this flag should
# expect zero change in (c) marker / NR-3 counter behavior.
WC_REPORT_INTEGRITY_B_TERMINAL_WAITING_GUARD_ENABLED: str = (
    "WC_REPORT_INTEGRITY_B_TERMINAL_WAITING_GUARD_ENABLED"
)

# (a) Premature-first-turn guard — RESERVED-UNUSED (decisions.md C2-D2.2
# LOCKED — (a) does NOT land initially; (a2) WITHDRAWN — subsumed by (c);
# C2-D2.3 LOCKED — default OFF behind kill-switch; C2-D2.4 LOCKED —
# first-turn only if ever activated). The env name is reserved so
# future escalation has a single canonical home and the B.S.8 registry
# test at stage iii covers BOTH names. NO config binding lands at this
# commit — the name is a forward declaration only.
WC_REPORT_INTEGRITY_A_PREMATURE_TURN_GUARD_ENABLED: str = (
    "WC_REPORT_INTEGRITY_A_PREMATURE_TURN_GUARD_ENABLED"
)


# ── kv-ambient-awareness-fix (C0 prereq / C2 binding — B.S.8) ────────────────
#
# Kill-switch registry entries for the ambient shared_meta_kv fixes.
# Binding state per name:
#
#   * ``ENSEMBLE_KV_AMBIENT_SYSTEM_DEFAULT_ENABLED`` — BOUND at C2
#     (fix(D3): standalone KV host + system-default un-suppression).
#     Shape A binding (pydantic ``ContextMessagesConfig`` field +
#     ``_resolve_kv_ambient_from_sources`` in ``config.py`` +
#     resolved-once cache behind ``_resolve_kv_ambient_system_default_enabled``,
#     mirroring the ``ENSEMBLE_PROACTIVE_COMPACTION`` precedent); the
#     runtime gate consumes the name via this constant — no literal
#     env-name fork (B.S.8 registry discipline; the wiring pins live
#     beside the flag's tests). Default ON; ``=0`` + restart restores
#     the legacy suppression (decisions.md D8).
#   * ``ENSEMBLE_AMBIENT_KV_FRESH`` — BOUND at C3
#     fix(D1): split block + per-turn refresh). Shape B (service-module
#     cached resolver + boot INFO, mirroring the
#     ``ENSEMBLE_WC_WAKE_ENQUEUE`` precedent). The literal must not
#     appear anywhere else in ``daemon/`` until that commit lands.
#
# A third historical name, ``ENSEMBLE_CONTEXT_PERSISTENT_KV_TREE_ROOT``,
# is deliberately NOT reserved: its defect (spawned-child mispartition)
# is FIXED AT BASE by 80bb61dd and the flag-wrap was adjudicated
# negative-value (decisions.md D12) — a reserved-unused entry would
# contradict B.S.8's own rationale.
#
# ────────────────────────────────────────────────────────────────────────────

ENSEMBLE_KV_AMBIENT_SYSTEM_DEFAULT_ENABLED: str = (
    "ENSEMBLE_KV_AMBIENT_SYSTEM_DEFAULT_ENABLED"
)

# RESERVED at C2 — the C3 binding (Shape B, per-turn refresh resolver)
# lands with fix(D1). Until then this name is bound to nothing: no
# config field, no resolver, no read site outside this registry block.
ENSEMBLE_AMBIENT_KV_FRESH: str = "ENSEMBLE_AMBIENT_KV_FRESH"

# ENSEMBLE_VSCODE_WEBVIEW_CSP_FIX — BOUND at fix-vscode-image-preview
# (Step 1 of the two-step plan: make webview resources — image
# preview — load through the daemon's /vscode proxy). Shape A binding
# (config.py resolver + resolved-once cache behind
# ``_resolve_vscode_webview_csp_fix``, mirroring the
# ``ENSEMBLE_PROACTIVE_COMPACTION`` / ``ENSEMBLE_KV_AMBIENT_*`` family).
# Default ON; ``=0`` + restart restores the exact pre-fix blocking
# behavior (the meta-CSP stays strict, virtual-host assets are blocked
# at the browser level — useful as an incident-revert path).
# The literal must not appear anywhere else in ``daemon/`` until this
# binding lands — B.S.8 registry discipline, same as the KV-ambient
# names above.
ENSEMBLE_VSCODE_WEBVIEW_CSP_FIX: str = "ENSEMBLE_VSCODE_WEBVIEW_CSP_FIX"

# ── Auth (OAuth2) — Phase 1 constants (oauth2-auth phase1-plan T1.5) ─────────
# CONSTANTS ONLY — no runtime consumer ships in Phase 1. Per the leaf-module
# invariant above these are raw literals; P2 (token mint/verify) consumes the
# scope names and P3 (middleware construction) consumes the public-path
# derivation. Placement rationale: daemon/constants.py (the consolidated
# constants registry) instead of a daemon/auth/ package skeleton — the auth
# package materializes in P2/P3 and these values stay import-anything,
# grep-able, and consistent with every other named constant.
#
# (AUTH_DEFAULT_PUBLIC_PATHS DELETED — security-review code-minor #4,
# 2026-10-11: unreferenced since the D18 derivation replaced the
# hand-listed fallback with route-metadata tagging; its "/api/auth/"
# PREFIX entry was a future hazard — a consumer resurrecting the tuple
# would silently re-publicize the reserved /api/auth/admin/* family.
# The operative public/module-lane sets are derived at
# daemon/middleware/auth.py from the route tags only.)

# Scope-name taxonomy (§7.3 v1 minimum set; FR-18 groundwork). P2's
# token-mint CLI and the P3 route-level scope check consume these names —
# no scope string literal may appear outside this block once those phases
# wire (same registry discipline as the env-name block above).
AUTH_SCOPE_SYSTEM_READ: str = "system:read"
AUTH_SCOPE_MCP_READ: str = "mcp:read"
AUTH_SCOPE_INSTANCES_READ: str = "instances:read"
AUTH_SCOPE_INSTANCES_WRITE: str = "instances:write"
AUTH_SCOPE_JOBS_READ: str = "jobs:read"
AUTH_SCOPE_JOBS_WRITE: str = "jobs:write"
AUTH_SCOPE_MESSAGES_WRITE: str = "messages:write"
AUTH_SCOPE_SOURCES_WRITE: str = "sources:write"
AUTH_SCOPE_AUTH_ADMIN: str = "auth:admin"

# Aggregate of the per-consumer minimum scopes above (§7.3 table rows).
AUTH_KNOWN_SCOPES: tuple[str, ...] = (
    AUTH_SCOPE_SYSTEM_READ,
    AUTH_SCOPE_MCP_READ,
    AUTH_SCOPE_INSTANCES_READ,
    AUTH_SCOPE_INSTANCES_WRITE,
    AUTH_SCOPE_JOBS_READ,
    AUTH_SCOPE_JOBS_WRITE,
    AUTH_SCOPE_MESSAGES_WRITE,
    AUTH_SCOPE_SOURCES_WRITE,
    AUTH_SCOPE_AUTH_ADMIN,
)


# ── DB offload seam (wi-3f5bea95 / Phase 1) ───────────────────────────────────
# Dedicated executor that moves synchronous DB read paths off the event loop.
# Default tier only — the env-overridable knobs live in LimitsConfig
# (daemon/config.py) and are resolved at lifespan configure() time.
DB_OFFLOAD_MAX_WORKERS_DEFAULT: int = 6  # Binding sizing (D-21)
DB_OFFLOAD_DRAIN_BOUND_S: int = 10  # Bounded drain (D-53/D-74); <= 2s observed, >=80s margin vs TimeoutStopSec=90
# NOTE: currently has NO consumer anywhere (daemon or tests) — the
# db_offload seam imports only the two knobs above. Kept as a declared
# knob for a possible future queue-depth diagnostic; candidate for
# deletion by the lane owner if it stays unconsumed.
DB_OFFLOAD_QUEUE_WARN_DEPTH: int = 4

# ── Instance list include_descendants defaults (wi-3f5bea95 Phase 2) ──────────
INSTANCE_LIST_HTTP_INCLUDE_DESCENDANTS_DEFAULT: bool = True
INSTANCE_LIST_INTERNAL_INCLUDE_DESCENDANTS_DEFAULT: bool = False


# ── F10 drift-reconciler receipt semantics (fix/f10-receipt-semantics) ───────
# SINGLE SOURCE for the reconciler's reserved payload key, its actor
# marker, and the normalised block shape. The daemon modules AND the
# acceptance tests import these — a raw literal in either place is a
# drift bug (the reviewer counted 6 raw literals of each before this
# hoist).
#
# The reserved key lives INSIDE the ``task.result`` envelope (the
# PAYLOAD half of the receipt): the reconciler writes the block there
# beside ``content`` (the lane's real measurement). It is never a
# column and never a new ``terminal_reason`` / ``status`` /
# ``mission_liveness`` token.

#: Reserved key inside the ``task.result`` JSON envelope that carries
#: the reconciliation block.
RECONCILIATION_RESERVED_KEY: str = "_ensemble_reconciliation"

#: The actor marker the reconciler stamps into the payload. Presence
#: of this value (or of a top-level ``reconciled: true``) classifies a
#: payload as reconciler-settled — see the LEGACY-COMPAT note on the
#: marker detection in ``work_resolver._parse_task_result_summary``.
RECONCILER_ACTOR: str = "drift_reconciler_f10"

#: The normalised shape of the reconciliation block as surfaced on the
#: receipt (WorkRecord / JobResponse). Every key is always present.
RECONCILIATION_BLOCK_KEYS: tuple[str, ...] = (
    "reconciled",
    "completed_by",
    "live_task_id",
    "live_task_status_at_reconciliation",
    "live_task_status_now",
    "live_task_present_now",
    "owner_job_id",
    "owner_instance_id",
    "owner_resolvable",
    "reason",
    "measurement_recovered",
    "measurement_recovered_at_reconciliation",
    "measurement",
    "measurement_source",
)

#: Where the receipt's measurement came from — carried by
#: ``RECONCILIATION_BLOCK_KEYS["measurement_source"]``.
#:
#: * ``"preserved"`` — a pre-existing ``content`` SURVIVED the
#:   reconciler's write (the reconciler MERGES into the existing
#:   ``task.result`` envelope; it never replaces it wholesale, so a
#:   partial / streamed lane write is not destroyed).
#: * ``"none"`` — no measurement existed at reconciliation time (and
#:   none was recovered).
#: * ``"recovered_at_read"`` — the read-time enrichment seam
#:   recovered the lane's authoritative last-assistant-message.
MEASUREMENT_SOURCE_NONE: str = "none"
MEASUREMENT_SOURCE_PRESERVED: str = "preserved"
MEASUREMENT_SOURCE_RECOVERED_AT_READ: str = "recovered_at_read"

#: The read-time owner-resolution outcomes carried by
#: ``RECONCILIATION_BLOCK_KEYS["owner_resolvable"]``.
#:
#: * ``"resolved"`` — the owner job id resolved to a real JobItem.
#: * ``"not_found"`` — the owner job id resolved to NO JobItem (an
#:   unresolvable owner is DETECTABLE, never silently accepted).
#: * ``"lookup_error"`` — the lookup itself failed (DB error); the
#:   owner is UNKNOWN, which is distinct from "resolved to nothing".
OWNER_RESOLVABLE_RESOLVED: str = "resolved"
OWNER_RESOLVABLE_NOT_FOUND: str = "not_found"
OWNER_RESOLVABLE_LOOKUP_ERROR: str = "lookup_error"

#: The read-time live-task states carried by
#: ``RECONCILIATION_BLOCK_KEYS["live_task_status_now"]`` /
#: ``["live_task_present_now"]``.
#:
#: * a Task status string — the task row was observed.
#: * ``"gone"`` — the RECORDED task id no longer resolves to a task
#:   row. NOTE: the block itself lives in ``task.result``, so a
#:   DELETED task row means there is NO receipt to read at all;
#:   ``"gone"`` therefore means "the task id recorded in this block no
#:   longer resolves", not "the row vanished under us".
#: * ``"unknown"`` — the lookup FAILED (DB error). Distinct from
#:   ``"gone"`` — no state is produced without an observation.
LIVE_TASK_STATE_GONE: str = "gone"
LIVE_TASK_STATE_UNKNOWN: str = "unknown"
