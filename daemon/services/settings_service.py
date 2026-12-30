"""DB-backed daemon runtime settings — managed-key registry, the ONE
shared tier resolver, override CRUD, and the boot apply hook.

Module-size rationale (band 1000–3000): single owner of the settings
registry + resolution ladder + boot apply; cohesive, not split.

(db-backed-settings commission, Phase 1; plan set:
``.agents/shared/planning/db-backed-settings/`` — BINDING.)

Resolution ladder (architecture-recommendation.md Ruling on blind
spot (b) + decisions.md ruling (c) — one code path, no second
resolution surface may exist)::

    DB override  >  os.environ[env_var]  >  yaml literal  >  registry default

Critical implementation note — the env tier is computed EXPLICITLY
from ``os.environ`` and parsed/validated DIRECTLY, NEVER via
pydantic's env tier: ``load_config`` passes the yaml sections as
pydantic init kwargs (``Config(**config_dict)``), and init kwargs
beat env vars in pydantic-settings — so while a yaml literal exists,
``LIMITS_LLM_CONCURRENCY`` is silently dead today. The boot apply
below is what makes the env tier (and the DB tier) effective for
managed keys.

ONE TIER ABOVE THIS LADDER — the metrics kill-switch (DOCUMENTED, NOT REWIRED)
------------------------------------------------------------------------------

``limits.metrics_enabled`` has ONE consumer tier that is NOT part of
the ladder above and sits ABOVE it: the metrics gate
(``daemon/services/metrics_gate.py``) consults ``ENSEMBLE_METRICS_ENABLED``
FIRST, PER REQUEST, and when that variable is EXPLICITLY set the
managed chain is irrelevant ('the env tier wins — NO DB touch at
all'). That name therefore OUTRANKS DB override > env var
LIMITS_METRICS_ENABLED > config.yaml literal > default.

TWO DIFFERENT NAMES, TWO DIFFERENT OWNERS:

* ``ENSEMBLE_METRICS_ENABLED`` — the name the GATE consults, per
  request (the gate's own module constant ``metrics_gate.ENV_VAR``).
* ``LIMITS_METRICS_ENABLED`` — the name the REGISTRY consults and
  reports (this registry's ``spec.env_var`` for the key).

WHAT THE SWITCH GATES (applied sites — exactly TWO, both in
``daemon/services/``): the metrics LISTENER's response body
(``metrics_listener.py`` — OFF ⇒ HTTP 200 with a valid EMPTY body, no
series at all; the socket still binds and the registry keeps
accumulating) and the metrics CENSUS sampler's DB work
(``metrics_census.py`` — OFF ⇒ the census tick performs NO database
work; the census goes dark). NOT gated by it: the served metrics
surface (``daemon/routers/metrics.py`` renders ``render_metrics()``
and never reads the switch) and the host-gauge collection (no gate
read in the samplers).

THE TWO TIERS ALSO DISAGREE ON VALUE VOCABULARY: the gate's truthy set
is {1, true, yes} (case-insensitive; every OTHER explicit value is
OFF), while the registry's bool parser accepts only 'true'/'false'
(and int 0/1) — so a raw '1' is SKIPPED by the registry's env tier
(an invalid tier never wins) yet is ON for the gate. Recorded so the
two names are never read as interchangeable; behaviour unchanged.

THE CAPABILITY GAP IS STRUCTURAL — the reported shape CANNOT EXPRESS
THE GATE'S TIER: the reported ``source`` vocabulary is fixed to
{"db","env","yaml","default"} and the reported ``env_value`` is read
from ``spec.env_var`` (``LIMITS_METRICS_ENABLED``) — neither can name
'the per-request env tier won'. WHATEVER the live environment holds, a
reader of the settings response cannot learn from this surface which
tier actually won: the registry's report and the gate's behaviour may
disagree. The ladder's SEMANTICS, the ``source`` vocabulary, the
resolver's behaviour and the reporting shape are all UNCHANGED by this
note — the gap is DOCUMENTED, not rewired. (Dated reading 2026-12-12,
read-only: BOTH names were UNSET in the live daemon's environment and
in the live ``.env``, so both tiers abstained and there was NO live
mismatch THAT DAY — a capability gap, not a falsehood at that
reading.)

HOUSE PRECEDENT (the same failure shape, another key — see the
critical implementation note above): 'init kwargs beat env vars in
pydantic-settings — so while a yaml literal exists,
``LIMITS_LLM_CONCURRENCY`` is silently dead today'. A documented knob
that is silently dead is a known class here, not a one-off.

NAMED OPEN ITEM (NOT this lane's): making the DOCUMENTED name the
CONSULTED name — i.e. changing the gate's env tier to
``LIMITS_METRICS_ENABLED`` — is a BEHAVIOUR change; it is deliberately
OUT of scope here and is carried by the integrator.

MANAGED-KEY REGISTRY CAVEATS (binding registry docstring, decisions.md
ruling (c)):

* The **yaml tier is a BOOT-TIME snapshot** — there is no config.yaml
  hot-reload path today. The snapshot's ``yaml_value`` is the RAW
  file literal (when literally present in the file, ABSENT
  otherwise), sourced from the ``daemon/config.py`` raw-limits module
  accessor (``raw_yaml_limits()`` — module-global captured inside
  ``load_config`` from the processed limits-section dict BEFORE the
  pydantic merge; precedent ``_install_service_tool_enabled``). It is
  NEVER derived from the pydantic-merged Config field, which cannot
  distinguish a yaml literal from a field default.
* **Single-process invariant** — uvicorn runs with the default
  ``workers=1`` (``daemon/__main__.py:421-430``). If ``workers>1`` is
  ever set: the semaphore becomes per-process, boot apply runs
  per-process, and a PUT in worker A is invisible to worker B until
  both restart. Any future multi-process v2 needs a cross-process
  coordination lane — out of scope.
* **``sensitive=True` tripwire** — any future managed key carrying
  secret material in its value or tier values MUST set
  ``sensitive=True`` (GET/PUT responses omit the tier detail fields
  for sensitive keys; the PUT audit-log line in
  ``daemon/routers/settings.py`` logs ``value='<redacted>'`` instead
  of the raw value for sensitive keys; omission is a review blocker
  if missing).

v1 registry content: exactly ONE key — ``limits.llm_concurrency``.
Adding a key = one registry entry + nothing else (the ladder, CRUD,
API and FE render generically off the registry).

v1.1 union (2026-10-19): the union merged SIX managed keys (the
bulleted list below — the census at that date). All ride the SAME
ladder (DB > env > yaml > registry default) via the GENERIC resolver:

* ``limits.llm_concurrency`` (db-backed-settings v1; existing).
* ``limits.worker_pool_size`` (settings-worker-slots lane, 2026-10-18;
  default-pool worker threads).
* ``limits.chat_worker_pool_size`` (settings-worker-slots lane,
  2026-10-18; chat-lane worker threads).
* ``limits.instance_cache_ttl_hours`` (resource-cost-control O3,
  2026-10-18; instance-graph cache post-terminal TTL).
* ``limits.instance_cache_max_entries`` (resource-cost-control O3,
  2026-10-18; instance-graph cache LRU max-entries cap).
* ``limits.chart_render_concurrency`` (resource-cost-control O2,
  2026-10-18; chromium render gate).

The add-a-key rule stands: registry default mirrors the pydantic
Field default — chain ``daemon.constants`` → ``LimitsConfig`` Field
→ this registry default (ONE truth). ``effective_max`` is REMOVED
(D3, settings-worker-slots) — no entry carries it.

v1.2 (2026-10-28): adds ``limits.manager_pool_size`` (devops
incident fix item #7 — manager-engine pool_size). CENSUS CORRECTION:
the prose counts here had gone stale in the parent (said SIX while
the checkpoint A4 pair had already landed → 8); with this key the
registry carries NINE managed keys. ``len(MANAGED_KEYS)`` is the
authoritative census; this prose is history, not truth.

v1.3 (2026-10-29, metrics-collection P0): adds the SEVEN metrics
knobs (``limits.metrics_enabled`` / ``limits.metrics_listener_port`` /
``limits.metrics_scrape_interval_hint_s`` /
``limits.metrics_census_interval_s`` / ``limits.metrics_sampler_interval_s``
/ ``limits.metrics_textfile_dir`` / ``limits.metrics_cardinality_cap``);
v1.4 (2026-11-09, decision-module P1) adds the THREE decision switches
(``decision_global_enabled`` / ``decision_seam_snapshot_l3_selection_enabled``
/ ``decision_seam_snapshot_l3_selection_stage``) — the registry now
carries EIGHTEEN entries (rogue-containment rider (d) retired limits.metrics_listener_port). v1.5 (2026-12-13, system-disk-metric-alert DATA lane)
adds the FIVE disk-watchdog knobs (``limits.disk_watchdog_mount`` /
``limits.disk_watchdog_cap_ratio`` / ``limits.disk_watchdog_caution_bytes`` /
``limits.disk_watchdog_relay_ratio`` /
``limits.disk_watchdog_sample_interval_s``) — the registry now carries
THIRTY-TWO entries. v1.6 (2026-12-13, disk-watchdog CORE-SERVICE lane)
adds the SIXTH disk-watchdog knob ``limits.disk_watchdog_sustain_s``
(the evaluator's two-sample sustain window). Later lanes added further
keys (the supersession and background-admission knobs among them), so
the registry now carries THIRTY-FIVE entries. v1.7 (2026-12-17,
disk-cleanup-v2) adds the SEVEN trigger-matrix disk-watchdog knobs
(``limits.disk_watchdog_critical_sustain_s`` /
``limits.disk_watchdog_min_spacing_s`` /
``limits.disk_watchdog_backoff_base_s`` /
``limits.disk_watchdog_backoff_cap_s`` /
``limits.disk_watchdog_noop_threshold_bytes`` /
``limits.disk_watchdog_owner_notice_enabled`` /
``limits.disk_watchdog_owner_size_floor_bytes``) — the registry now
carries FORTY-TWO entries. ``len(MANAGED_KEYS)`` is the authoritative
census; this prose is history, not truth.
"""

from __future__ import annotations

import json
import logging
import math
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

from sqlalchemy import Engine
from sqlmodel import Session, select

from daemon import constants
from daemon.models.app_settings import AppSetting

logger = logging.getLogger(__name__)


# =============================================================================
# Errors (typed rejections — the router maps these onto HTTP statuses)
# =============================================================================


class UnknownManagedKeyError(KeyError):
    """Raised when a key is not in the managed-key registry.

    The registry is the gate: unregistered keys are refused on EVERY
    read/write path (ruling (d) — no generic KV surface).
    """


class SettingsValidationError(ValueError):
    """Raised when a value fails parse or range validation for a
    registered key (write-time belt-and-braces rejection; the boot
    read uses the same validator but fails OPEN, per Ruling 3)."""


# =============================================================================
# Managed-key registry — the single source of managed-key truth
# =============================================================================


@dataclass(frozen=True)
class ManagedKeySpec:
    """Declarative spec for one managed setting key.

    ``value_type`` + ``ge`` together ARE the validator — they mirror
    the backing pydantic Field constraint EXACTLY (Ruling 1: no
    second, drifting truth of validation; no extra ``le`` in v1).
    """

    key: str
    env_var: str
    value_type: str  # "int" | "float" | "bool" | "str"
    default: Any
    ge: int | None = None
    # ``le`` is OPTIONAL and additive (soak-gate-mcp-warmup, A4): the
    # v1 registry carried no upper bound because no v1 key had one. A
    # backing pydantic Field with an upper bound (``Field(le=20)``)
    # MUST have its bound mirrored here, otherwise the registry
    # validator would ACCEPT a value the Field would REJECT — a
    # second, drifting truth of validation (Ruling 1). ``None`` (the
    # default) means "no upper bound" and preserves every pre-existing
    # key's behavior byte-for-byte.
    le: int | None = None
    # ``gt`` is OPTIONAL and additive (soak-gate-mcp-warmup, A4/F6): the
    # EXCLUSIVE lower bound — the mirror of ``ge``. A backing pydantic
    # Field with an EXCLUSIVE floor (``Field(gt=0)``) MUST be mirrored
    # here as ``gt`` and NOT as ``ge``: ``ge=0`` would ACCEPT the value
    # 0 that the Field REJECTS — a second, drifting truth of validation
    # (Ruling 1). ``None`` (the default) means "no exclusive lower
    # bound" and preserves every pre-existing key's behavior
    # byte-for-byte.
    gt: float | None = None
    # ``allowed_values`` is OPTIONAL and additive (decision-module P1):
    # for string-valued keys with a closed vocabulary (e.g. stage: shadow|deciding).
    # ``None`` (the default) means "any valid value_type value".
    allowed_values: (
        tuple[Any, ...] | list[Any] | set[Any] | frozenset[Any] | None
    ) = None
    requires_restart: bool = True
    sensitive: bool = False
    description: str = ""
    # (f) council round 3 — the PER-KEY raw-leaf accessor. When set,
    # the key's RAW yaml SECTION is read THROUGH this zero-arg callable
    # instead of the boot-time limits dict: the decision keys live in
    # the ``decision:`` section, which the limits accessor never
    # captured. ``None`` (the default) means "use the passed-in limits
    # dict" — every pre-existing key behaves byte-for-byte as before.
    # The accessor may RAISE; :func:`_raw_yaml_leaf` fails soft (an
    # unreadable section means the yaml tier is ABSENT for that key,
    # never a boot/wire failure — the settings service must never break
    # because the decision module changed).
    raw_yaml_section: Callable[[], Any] | None = None
    # config_path is None => DB/ENV-ONLY key (no backing Config field):
    # skips the yaml tier + boot-time Config mutation. Opt-out is
    # EXPLICIT via None - never implicit by accident.
    config_path: str | None = None

    def constraint_desc(self) -> str:
        """Human-readable constraint for log lines / 422 details
        (Ruling 3 log wording: ``failed validation (gt=0)`` /
        ``failed validation (ge=5,le=20)`` — multi-part when several
        bounds apply)."""
        parts: list[str] = []
        if self.allowed_values is not None:
            if isinstance(self.allowed_values, (set, frozenset, list, tuple)):
                vals: Any = sorted(self.allowed_values)
            else:
                vals = self.allowed_values
            parts.append(f"allowed_values={vals}")
        if self.gt is not None:
            parts.append(f"gt={self.gt}")
        if self.ge is not None:
            parts.append(f"ge={self.ge}")
        if self.le is not None:
            parts.append(f"le={self.le}")
        return ",".join(parts) if parts else "none"


def _raw_services_section() -> Any:
    """The SERVICES yaml section accessor (SEC-N6).

    Returns whatever ``daemon.config.raw_yaml_services()`` captured for
    the ``services:`` section (or ``None``). Lazy import; may raise —
    :func:`_raw_yaml_leaf` fails soft around it.
    """
    from daemon.config import raw_yaml_services

    return raw_yaml_services()


def _raw_decision_section() -> Any:
    """The DECISION yaml section accessor — the per-key hook (f).

    Returns whatever ``daemon.config.raw_yaml_decision()`` captured for
    the ``decision:`` section (or ``None`` when nothing was captured).
    The import is lazy (``daemon.config`` imports this module's
    siblings late in boot) and MAY raise — :func:`_raw_yaml_leaf`
    fails soft around it.
    """
    from daemon.config import raw_yaml_decision

    return raw_yaml_decision()


# rogue-containment rider (d): the managed key "limits.metrics_listener_port"
# is RETIRED (registry entry removed above). An orphaned app_settings row,
# if present, is ignored by construction. Operator cleanup (dev/fenced DBs
# only, NEVER live):
#   DELETE FROM app_settings WHERE key = 'limits.metrics_listener_port';
# (idempotent, no migration, no schema change).
#: The managed-key registry. v1.1 union (2026-10-19) carried SIX
#: entries — ``limits.llm_concurrency`` (db-backed-settings v1) plus
#: the two worker-pool sizes (settings-worker-slots, 2026-10-18) plus
#: the two instance-graph cache bounding keys (resource-cost-control
#: O3, 2026-10-18) plus ``limits.chart_render_concurrency`` (resource-
#: cost-control O2, 2026-10-18). Landed since, without a prose census
#: bump: the checkpoint A4 pair (soak-gate-mcp-warmup),
#: ``limits.manager_pool_size`` (devops incident fix item #7), the
#: SEVEN metrics-collection knobs (metrics-collection P0, 2026-10-29)
#: and the THREE decision-module switches (decision-module P1,
#: 2026-11-09) — the registry now carries TWENTY-SEVEN entries (rogue-containment rider (d) retired limits.metrics_listener_port; the wedge-notice emission kill-switch (wake-path S4) is the 19th and is DB/ENV-ONLY — config_path is None, no backing Config field; the background-admission bound (bg-claim-gate-parity, 2026-12-08) is the 27th and is DB/ENV-ONLY too). Adding keys
#: later is a registry entry + nothing else (the ladder, CRUD, API and
#: FE render generically off the registry); ``len(MANAGED_KEYS)`` is
#: the authoritative census.
#: The registry default MUST mirror the backing pydantic Field default —
#: chain: ``daemon.constants`` → ``LimitsConfig`` Field → this registry
#: default (ONE truth).
MANAGED_KEYS: dict[str, ManagedKeySpec] = {
    # ── v1 (db-backed-settings, 2026-10-15) — the original semaphore knob ──
    "limits.llm_concurrency": ManagedKeySpec(
        key="limits.llm_concurrency",
        config_path="limits.llm_concurrency",
        env_var="LIMITS_LLM_CONCURRENCY",
        value_type="int",
        # Mirrors LimitsConfig.llm_concurrency Field(default=10, ge=1)
        # (daemon/config.py) — the default tier of the ladder. The two
        # must move together; the registry is the resolver's truth.
        default=10,
        ge=1,
        requires_restart=True,
        sensitive=False,
        description=(
            "Maximum concurrent LLM calls across all instances "
            "(daemon-wide semaphore). Real parallelism is also capped "
            "by the worker thread pools — managed keys "
            "``limits.worker_pool_size`` + ``limits.chat_worker_pool_size`` "
            "on this page (effective concurrent graphs = "
            "min(llm_concurrency, worker_pool_size + chat_worker_pool_size), "
            "all boot-applied). Effective precedence: DB override > env var "
            "LIMITS_LLM_CONCURRENCY > config.yaml literal > default; "
            "changes require a daemon restart."
        ),
    ),
    # ── settings-worker-slots (D1) — the two worker-pool sizes ──────────
    # Default-pool worker threads. Mirrors LimitsConfig.worker_pool_size
    # Field(default=WORKER_POOL_SIZE, ge=1). Boot-applied by the SAME
    # generic machinery as llm_concurrency: PoolOrchestrator.setup reads
    # ``manager.config.limits.worker_pool_size`` once at boot.
    "limits.worker_pool_size": ManagedKeySpec(
        key="limits.worker_pool_size",
        config_path="limits.worker_pool_size",
        env_var="LIMITS_WORKER_POOL_SIZE",
        value_type="int",
        default=constants.WORKER_POOL_SIZE,
        ge=1,
        requires_restart=True,
        sensitive=False,
        description=(
            "Default-pool worker threads. Running value is boot-applied; "
            "changes apply at next daemon restart. Real LLM parallelism = "
            "min(limits.llm_concurrency, this pool + the other pool's "
            "boot-applied size). Precedence: DB override > env var "
            "LIMITS_WORKER_POOL_SIZE > config.yaml literal > default."
        ),
    ),
    # Chat-lane worker threads. Mirrors LimitsConfig.chat_worker_pool_size
    # Field(default=CHAT_WORKER_POOL_SIZE, ge=1). Read once at boot by
    # PoolOrchestrator.setup for the chat lane.
    "limits.chat_worker_pool_size": ManagedKeySpec(
        key="limits.chat_worker_pool_size",
        config_path="limits.chat_worker_pool_size",
        env_var="LIMITS_CHAT_WORKER_POOL_SIZE",
        value_type="int",
        default=constants.CHAT_WORKER_POOL_SIZE,
        ge=1,
        requires_restart=True,
        sensitive=False,
        description=(
            "Chat-lane worker threads. Running value is boot-applied; "
            "changes apply at next daemon restart. Real LLM parallelism = "
            "min(limits.llm_concurrency, this pool + the other pool's "
            "boot-applied size). Precedence: DB override > env var "
            "LIMITS_CHAT_WORKER_POOL_SIZE > config.yaml literal > default."
        ),
    ),
    # ── records-capacity (2026-11-30) — the POK active-entry cap ────────
    # Per-project refuse-never-evict admission cap for ACTIVE POK rows.
    # Mirrors LimitsConfig.pok_active_cap_per_project
    # Field(default=2048, ge=1) (daemon/config.py), which in turn mirrors
    # pok_service.POK_ACTIVE_CAP_PER_PROJECT (the pack-pinned single
    # definition site — test/packs/pok_cap_read_budget_independence_test.sh
    # pins ``POK_ACTIVE_CAP_PER_PROJECT = `` to exactly one occurrence in
    # pok_service.py, so the constant cannot move to daemon/constants).
    # The three defaults MUST move together; the lockstep pin lives in
    # tests/test_settings_resolution.py. Consumers read the value ONCE at
    # construction (create_pok_tools / POKLibrarianJob), so a change
    # requires a daemon restart.
    "limits.pok_active_cap_per_project": ManagedKeySpec(
        key="limits.pok_active_cap_per_project",
        config_path="limits.pok_active_cap_per_project",
        env_var="LIMITS_POK_ACTIVE_CAP_PER_PROJECT",
        value_type="int",
        default=2048,
        ge=1,
        requires_restart=True,
        sensitive=False,
        description=(
            "Per-project ACTIVE-entry admission cap for the POK store "
            "(refuse-never-evict: at the cap the write path refuses and "
            "names the oldest/least-verified ACTIVE row to archive via "
            "pok_curate — it never evicts). Boot-applied onto "
            "limits.pok_active_cap_per_project; changes require a daemon "
            "restart. Precedence: DB override > env var "
            "LIMITS_POK_ACTIVE_CAP_PER_PROJECT > config.yaml literal > "
            "default."
        ),
    ),
    # ── pok-store-tooling (2026-12-19) — the POK family admission bound ──
    # Per-project FAMILY admission cap for the POK store (the (N+1)th
    # member of one family refuses rather than evicts). Mirrors
    # LimitsConfig.pok_family_max Field(default=6, ge=1) (daemon/config.py),
    # which in turn mirrors pok_service.POK_FAMILY_MAX (the constructor
    # fallback). The three defaults MUST move together; the lockstep pin
    # lives in tests/test_settings_resolution.py. Raised 4 → 6 on
    # 2026-12-19 (front-door ruling, ADJ 1) — one lockstep act, no
    # precedence/type/restart change. Consumers read the value
    # ONCE at construction (create_pok_tools / pok_context / pok_ari_seam),
    # so a change requires a daemon restart.
    "limits.pok_family_max": ManagedKeySpec(
        key="limits.pok_family_max",
        config_path="limits.pok_family_max",
        env_var="LIMITS_POK_FAMILY_MAX",
        value_type="int",
        default=6,
        ge=1,
        requires_restart=True,
        sensitive=False,
        description=(
            "Per-project FAMILY admission cap for the POK store (the "
            "Nth active member of one slug family refuses with "
            "pok_family_full rather than evicting). Boot-applied onto "
            "limits.pok_family_max; read once at construction, changes "
            "require a daemon restart. Precedence: DB override > env var "
            "LIMITS_POK_FAMILY_MAX > config.yaml literal > default."
        ),
    ),
    # ── checkpoint saver pool sizing (soak-gate-mcp-warmup, A4) ───────────
    # psycopg checkpoint-saver pool max connections. Mirrors
    # LimitsConfig.checkpoint_pool_max_size
    # Field(default=CHECKPOINT_POOL_MAX_SIZE_DEFAULT, ge=5, le=20). The
    # pool is constructed once at boot (daemon/persistence.py), so a change
    # requires a daemon restart.
    #
    # Sizing arithmetic + the honesty note: see daemon/constants.py
    # (CHECKPOINT_POOL_MAX_SIZE_DEFAULT) — the single canonical home.
    # Precedence: DB override > env var
    # LIMITS_CHECKPOINT_POOL_MAX_SIZE > config.yaml literal > default.
    "limits.checkpoint_pool_max_size": ManagedKeySpec(
        key="limits.checkpoint_pool_max_size",
        config_path="limits.checkpoint_pool_max_size",
        env_var="LIMITS_CHECKPOINT_POOL_MAX_SIZE",
        value_type="int",
        default=constants.CHECKPOINT_POOL_MAX_SIZE_DEFAULT,
        ge=5,
        le=20,
        requires_restart=True,
        sensitive=False,
        description=(
            "psycopg checkpoint-saver pool max connections. Sizing "
            "arithmetic: min(llm_concurrency, worker_pool_size + "
            "chat_worker_pool_size) = 7 concurrent checkpoint writers, "
            "+1 readiness-probe slot, +2 headroom, clamped to [5, 20]. "
            "Boot-applied (the pool is constructed once at boot). "
            "Precedence: DB override > env var "
            "LIMITS_CHECKPOINT_POOL_MAX_SIZE > config.yaml literal > "
            "default. NOTE: sizing does NOT cure the SQLAlchemy-side "
            "pool leak (separate defect, follow-up commission)."
        ),
    ),
    # psycopg checkpoint-saver pool ACQUISITION deadline. Mirrors
    # LimitsConfig.checkpoint_pool_timeout_s
    # Field(default=CHECKPOINT_POOL_TIMEOUT_S_DEFAULT, gt=0). The library
    # default is 30.0s; an abandoned readiness probe leaves a queued
    # (ghost) waiter in the pool until that deadline, so an explicit
    # bounded deadline caps the ghost lifetime.
    "limits.checkpoint_pool_timeout_s": ManagedKeySpec(
        key="limits.checkpoint_pool_timeout_s",
        config_path="limits.checkpoint_pool_timeout_s",
        env_var="LIMITS_CHECKPOINT_POOL_TIMEOUT_S",
        value_type="float",
        default=constants.CHECKPOINT_POOL_TIMEOUT_S_DEFAULT,
        # Mirrors the Field's EXCLUSIVE ``gt=0`` floor exactly — ``gt=0``,
        # NOT ``ge=0``: the Field REJECTS 0, so the registry validator must
        # REJECT it too (Ruling 1 — one validation truth; a ``ge=0`` here
        # would ACCEPT a value the Field refuses).
        gt=0,
        requires_restart=True,
        sensitive=False,
        description=(
            "psycopg checkpoint-saver pool acquisition timeout in "
            "seconds. Replaces the library's 30.0s default so an "
            "abandoned readiness probe cannot leave a ghost waiter in "
            "the pool's waiting queue beyond this bound. Boot-applied. "
            "Precedence: DB override > env var "
            "LIMITS_CHECKPOINT_POOL_TIMEOUT_S > config.yaml literal > "
            "default."
        ),
    ),
    # ── manager engine pool sizing (devops incident fix item #7) ─────────
    # SQLAlchemy MANAGER-engine pool_size — the PG engine every
    # repository shares. The engine factory CANNOT read this key off the
    # ensemble.json EnsembleConfig it receives (that config has no
    # .limits): the production manager path threads the boot-applied
    # value EXPLICITLY into create_postgres_engine (daemon/manager.py,
    # pool_orchestrator read shape); the registry default doubles as the
    # factory kwarg default for callers with no boot-applied Config.
    # Mirrors LimitsConfig.manager_pool_size
    # Field(default=MANAGER_POOL_SIZE_DEFAULT, ge=15, le=30). The engine
    # is constructed once at boot, so a change requires a daemon restart.
    #
    # Bounds + budget rationale: see daemon/constants.py
    # (MANAGER_POOL_SIZE_DEFAULT) — the single canonical home.
    # Precedence: DB override > env var LIMITS_MANAGER_POOL_SIZE >
    # config.yaml literal > default.
    "limits.manager_pool_size": ManagedKeySpec(
        key="limits.manager_pool_size",
        config_path="limits.manager_pool_size",
        env_var="LIMITS_MANAGER_POOL_SIZE",
        value_type="int",
        default=constants.MANAGER_POOL_SIZE_DEFAULT,
        # FAIL-LOUD bounds [15, 30] — mirror the Field EXACTLY (Ruling 1
        # — one validation truth). Floor = the default; a below-15 value
        # is REJECTED (settings API → 422; pydantic env tier unshadowed →
        # ValidationError crash at load; boot resolver → WARNING + tier
        # skipped per its uniform fail-open) — never clamped to 15.
        ge=15,
        le=30,
        requires_restart=True,
        sensitive=False,
        description=(
            "SQLAlchemy manager-engine pool_size (the PG engine every "
            "repository shares; replaces the unconfigured library "
            "default 5 + max_overflow=10 — the confirmed leaking "
            "pool). Boot-applied (the engine is constructed once at "
            "boot). Fail-loud bounds [15, 30]: floor 15 = the default, "
            "ceiling 30 = the connection budget (30+10 manager + 2×20 "
            "checkpoint = 80 ≤ max_connections 100). Out-of-range "
            "values are REJECTED (422 / ValidationError), never "
            "clamped. Precedence: DB override > env var "
            "LIMITS_MANAGER_POOL_SIZE > config.yaml literal > default."
        ),
    ),
    # ── O3 instance-graph cache bounding (resource-cost-control, 2026-10-18) ──
    # Two keys driving the in-memory instance-graph cache
    # (``InstanceManager.instances``). Both live under the ``limits``
    # section so the yaml tier rides the existing ``raw_yaml_limits``
    # accessor untouched (the resolver's section model is
    # ``limits``-only today). ``env_var`` mirrors the pydantic
    # ``LimitsConfig`` env_prefix (``LIMITS_``) exactly — the same
    # pairing as ``limits.llm_concurrency`` / ``LIMITS_LLM_CONCURRENCY``.
    # Defaults mirror ``daemon.manager.INSTANCE_CACHE_TTL_HOURS`` (6) /
    # ``INSTANCE_CACHE_MAX_ENTRIES`` (64) — the two must move together
    # (the registry is the resolver's truth).
    "limits.instance_cache_ttl_hours": ManagedKeySpec(
        key="limits.instance_cache_ttl_hours",
        config_path="limits.instance_cache_ttl_hours",
        env_var="LIMITS_INSTANCE_CACHE_TTL_HOURS",
        value_type="int",
        # Mirrors LimitsConfig.instance_cache_ttl_hours Field(default=6,
        # ge=0). Default NARROWED 24h → 6h by resource-cost-control O3.
        default=6,
        ge=0,
        requires_restart=True,
        sensitive=False,
        description=(
            "Post-terminal TTL (hours) for the in-memory instance-graph "
            "cache. Non-active cached graphs whose last DB timestamp is "
            "older than this are released by the periodic cache sweep. "
            "Ordering default is 6h (was 24h). Effective precedence: DB "
            "override > env var LIMITS_INSTANCE_CACHE_TTL_HOURS > "
            "config.yaml literal > default; changes require a daemon "
            "restart."
        ),
    ),
    "limits.instance_cache_max_entries": ManagedKeySpec(
        key="limits.instance_cache_max_entries",
        config_path="limits.instance_cache_max_entries",
        env_var="LIMITS_INSTANCE_CACHE_MAX_ENTRIES",
        value_type="int",
        # Mirrors LimitsConfig.instance_cache_max_entries
        # Field(default=64, ge=1).
        default=64,
        ge=1,
        requires_restart=True,
        sensitive=False,
        description=(
            "LRU max-entries cap for the in-memory instance-graph cache. "
            "Beyond the cap the least-recently-used NON-ACTIVE "
            "(terminal/paused) entries are evicted on the periodic sweep; "
            "active (non-terminal) entries are NEVER evicted and recency "
            "is last graph ACCESS/reuse, not creation. Effective "
            "precedence: DB override > env var "
            "LIMITS_INSTANCE_CACHE_MAX_ENTRIES > config.yaml literal > "
            "default; changes require a daemon restart."
        ),
    ),
    # ── O2 chromium render concurrency (resource-cost-control, 2026-10-18) ──
    # One key driving the process-wide chromium render gate
    # (``daemon/tools/chart_tools.py``). Lives under ``limits`` so the
    # yaml tier rides the existing ``raw_yaml_limits`` accessor (the
    # resolver's section model is ``limits``-only today); env_var mirrors
    # the pydantic ``LimitsConfig`` env_prefix exactly. Default mirrors
    # ``LimitsConfig.chart_render_concurrency`` Field(default=2) — the
    # two must move together (the registry is the resolver's truth).
    # CEREMONY-GATED: default ships in the resource-cost-control branch;
    # live effect only at the next promote ceremony.
    "limits.chart_render_concurrency": ManagedKeySpec(
        key="limits.chart_render_concurrency",
        config_path="limits.chart_render_concurrency",
        env_var="LIMITS_CHART_RENDER_CONCURRENCY",
        value_type="int",
        # Mirrors LimitsConfig.chart_render_concurrency
        # Field(default=2, ge=1). The consumer CLAMPS the resolved value
        # into [1, 4] with a WARN (registry v1 constraint model is
        # ge-only — Ruling 1; the gate must stay sane regardless).
        default=2,
        ge=1,
        requires_restart=True,
        sensitive=False,
        description=(
            "Max concurrent chromium renders daemon-wide (resource-cost-"
            "control O2). Each concurrent render spawns a 150-400MB "
            "chromium child; this gate bounds them. The consumer clamps "
            "the resolved value to [1, 4]. Effective precedence: DB "
            "override > env var LIMITS_CHART_RENDER_CONCURRENCY > "
            "config.yaml literal > default; changes require a daemon "
            "restart."
        ),
    ),
    # ── metrics collection (metrics-collection P0 — plan §5) ────────────
    # SEVEN knobs. Each registry default MIRRORS the backing pydantic
    # Field default EXACTLY (ONE truth — the A4-knob lesson) and each
    # bound mirrors the Field's ge/le.
    "limits.metrics_enabled": ManagedKeySpec(
        key="limits.metrics_enabled",
        config_path="limits.metrics_enabled",
        env_var="LIMITS_METRICS_ENABLED",
        value_type="bool",
        # Mirrors LimitsConfig.metrics_enabled Field(default=False).
        default=False,
        requires_restart=False,
        sensitive=False,
        description=(
            "Metrics kill-switch (the managed tier). Takes effect "
            "WITHOUT a restart. The switch gates exactly TWO applied "
            "sites: the metrics LISTENER's response body (OFF ⇒ HTTP "
            "200 with a valid EMPTY body — no series at all; the socket "
            "still binds and the registry keeps accumulating) and the "
            "metrics CENSUS sampler's DB work (OFF ⇒ the census tick "
            "performs no database work — the census goes dark). NOT "
            "gated by this switch: the served metrics surface "
            "(daemon/routers/metrics.py renders the registry regardless "
            "of the switch) and the host-gauge collection (no gate read "
            "in the samplers). "
            "OUTRANKED BY THE GATE: the metrics gate "
            "(daemon/services/metrics_gate.py) consults "
            "ENSEMBLE_METRICS_ENABLED FIRST, PER REQUEST — when that "
            "variable is explicitly set the managed chain is irrelevant "
            "(no DB touch at all), so ENSEMBLE_METRICS_ENABLED "
            "OUTRANKS the whole registry ladder below (a DIFFERENT name "
            "from the registry's own env var). "
            "Effective precedence: DB override > env var "
            "LIMITS_METRICS_ENABLED > config.yaml literal > default. "
            "The reported source/env_value CANNOT express the gate's "
            "tier (source is fixed to db|env|yaml|default; env_value is "
            "read from LIMITS_METRICS_ENABLED), so this entry cannot "
            "show which tier actually won."
        ),
    ),
    # ── tool-usage P1 (D17 + review fix U3): THREE managed keys ──────────
    # All three land in THIS phase's edit so phases 2 and 3 keep their
    # zero-edit stance on this file. (1) collection kill-switch — dotted
    # config_path backed by LimitsConfig.tool_usage_collection_enabled
    # (A-7 option (a)). (2) F24 family key — config_path=None (DB/ENV-only).
    # (3) D-5 seeder opt-out — config_path=None (DB/ENV-only).
    "limits.tool_usage_collection_enabled": ManagedKeySpec(
        key="limits.tool_usage_collection_enabled",
        config_path="limits.tool_usage_collection_enabled",  # backed by LimitsConfig field (A-7)
        env_var="LIMITS_TOOL_USAGE_COLLECTION_ENABLED",
        value_type="bool",
        default=True,  # this phase IS the measurement slice
        requires_restart=False,
        sensitive=False,
        description=(
            "Tool-usage collection kill-switch (opt-OUT; default ON). "
            "Absent ⇒ code default ON (never crash — v0.31.8 absent-config "
            "class); present-but-unparseable ⇒ FAIL-CLOSED OFF. DB override "
            "> env LIMITS_TOOL_USAGE_COLLECTION_ENABLED > config.yaml > "
            "default. Takes effect WITHOUT a restart."
        ),
    ),
    "limits.metrics_tool_usage_enabled": ManagedKeySpec(
        key="limits.metrics_tool_usage_enabled",
        config_path=None,  # DB/ENV-ONLY (wedge_notice shape)
        env_var="ENSEMBLE_METRICS_TOOL_USAGE_ENABLED",
        value_type="bool",
        default=True,
        requires_restart=False,
        sensitive=False,
        description=(
            "Tool-usage metrics family kill-switch (Phase 2 stacks under "
            "the global metrics gates; mirrors the authoritative "
            "per-request env var ENSEMBLE_METRICS_TOOL_USAGE_ENABLED "
            "— fail-closed off-switch; this managed key is the "
            "operator-writable tier). DB/ENV-only."
        ),
    ),
    "limits.tool_usage_digest_seeding_enabled": ManagedKeySpec(
        key="limits.tool_usage_digest_seeding_enabled",
        config_path=None,  # DB/ENV-ONLY (D-5 opt-out; survives re-seed)
        env_var="LIMITS_TOOL_USAGE_DIGEST_SEEDING_ENABLED",
        value_type="bool",
        default=True,  # seeder enabled by default; OFF ⇒ no-op
        requires_restart=False,
        sensitive=False,
        description=(
            "Tool-usage digest seeder opt-out (Phase 3 consumes; no-op "
            "when OFF — survives GC + re-seed). DB/ENV-only."
        ),
    ),
    # (limits.metrics_listener_port retired by rogue-containment rider (d):
    #  metrics port is now derived = resolved main port + 1, with
    #  LIMITS_METRICS_LISTENER_PORT as the env escape hatch. The DB
    #  managed key is inert-by-construction; its registry entry is
    #  removed. An orphaned app_settings row, if present, is ignored.)
    "limits.metrics_scrape_interval_hint_s": ManagedKeySpec(
        key="limits.metrics_scrape_interval_hint_s",
        config_path="limits.metrics_scrape_interval_hint_s",
        env_var="LIMITS_METRICS_SCRAPE_INTERVAL_HINT_S",
        value_type="int",
        # Mirrors LimitsConfig.metrics_scrape_interval_hint_s
        # Field(default=15, ge=5, le=300).
        default=15,
        ge=5,
        le=300,
        requires_restart=False,
        sensitive=False,
        description=(
            "Advisory scrape-interval hint (seconds) — the registry's "
            "publisher cadence (the bounded staleness of a published "
            "snapshot). Prometheus' own scrape_interval wins. Effective "
            "precedence: DB override > env var "
            "LIMITS_METRICS_SCRAPE_INTERVAL_HINT_S > config.yaml literal "
            "> default."
        ),
    ),
    "limits.metrics_census_interval_s": ManagedKeySpec(
        key="limits.metrics_census_interval_s",
        config_path="limits.metrics_census_interval_s",
        env_var="LIMITS_METRICS_CENSUS_INTERVAL_S",
        value_type="int",
        # Mirrors LimitsConfig.metrics_census_interval_s
        # Field(default=15, ge=15, le=300).
        default=15,
        ge=15,
        le=300,
        requires_restart=True,
        sensitive=False,
        description=(
            "PostgreSQL census cadence (seconds) on its own dedicated "
            "NON-POOLED connection. Floor 15 s (never faster than the "
            "resource monitor). Boot-applied. Effective precedence: DB "
            "override > env var LIMITS_METRICS_CENSUS_INTERVAL_S > "
            "config.yaml literal > default."
        ),
    ),
    "limits.metrics_sampler_interval_s": ManagedKeySpec(
        key="limits.metrics_sampler_interval_s",
        config_path="limits.metrics_sampler_interval_s",
        env_var="LIMITS_METRICS_SAMPLER_INTERVAL_S",
        value_type="int",
        # Mirrors LimitsConfig.metrics_sampler_interval_s
        # Field(default=10, ge=1, le=60).
        default=10,
        ge=1,
        le=60,
        requires_restart=True,
        sensitive=False,
        description=(
            "Host-side sampler cadence (seconds) for the /proc-style "
            "samplers. Boot-applied. Effective precedence: DB override > "
            "env var LIMITS_METRICS_SAMPLER_INTERVAL_S > config.yaml "
            "literal > default."
        ),
    ),
    "limits.metrics_textfile_dir": ManagedKeySpec(
        key="limits.metrics_textfile_dir",
        config_path="limits.metrics_textfile_dir",
        env_var="LIMITS_METRICS_TEXTFILE_DIR",
        value_type="str",
        # Mirrors LimitsConfig.metrics_textfile_dir
        # Field(default="$INSTALL_DIR/data/metrics").
        default="$INSTALL_DIR/data/metrics",
        requires_restart=True,
        sensitive=False,
        description=(
            "Textfile collector directory for the out-of-process "
            "sampler's *.prom files. The literal $INSTALL_DIR token is "
            "resolved by the exporter that writes the files. Boot-"
            "applied. Effective precedence: DB override > env var "
            "LIMITS_METRICS_TEXTFILE_DIR > config.yaml literal > default."
        ),
    ),
    "limits.metrics_cardinality_cap": ManagedKeySpec(
        key="limits.metrics_cardinality_cap",
        config_path="limits.metrics_cardinality_cap",
        env_var="LIMITS_METRICS_CARDINALITY_CAP",
        value_type="int",
        # Mirrors LimitsConfig.metrics_cardinality_cap
        # Field(default=2000, ge=100, le=10000).
        default=2000,
        ge=100,
        le=10000,
        requires_restart=False,
        sensitive=False,
        description=(
            "HARD cardinality cap on the metric registry: observations "
            "beyond the cap are REJECTED (not warned) and counted. Read "
            "per observation — takes effect WITHOUT a restart. Effective "
            "precedence: DB override > env var "
            "LIMITS_METRICS_CARDINALITY_CAP > config.yaml literal > "
            "default."
        ),
    ),
    # ── Decision Module (P1, shadow-only) ─────────────────────────────
    "decision_global_enabled": ManagedKeySpec(
        key="decision_global_enabled",
        config_path="decision.global_enabled",
        raw_yaml_section=_raw_decision_section,
        env_var="DECISION_ENABLED",
        value_type="int",
        default=0,
        ge=0,
        le=1,
        requires_restart=False,
        sensitive=False,
        description=(
            "Decision Module global master switch (P1). 0=disabled, 1=enabled. "
            "Takes effect on the next consult without restart. Effective precedence: "
            "DB override > env DECISION_ENABLED > config.yaml decision.global_enabled > 0."
        ),
    ),
    "decision_seam_snapshot_l3_selection_enabled": ManagedKeySpec(
        key="decision_seam_snapshot_l3_selection_enabled",
        config_path="decision.seams.snapshot_l3_selection_enabled",
        raw_yaml_section=_raw_decision_section,
        env_var="DECISION_SEAM_SNAPSHOT_L3_SELECTION",
        value_type="int",
        default=0,
        ge=0,
        le=1,
        requires_restart=False,
        sensitive=False,
        description=(
            "Decision Module per-seam switch for snapshot L3 candidate selection (S1). "
            "0=disabled, 1=enabled. Takes effect on the next consult without restart. "
            "Effective precedence: DB override > env DECISION_SEAM_SNAPSHOT_L3_SELECTION > "
            "config.yaml decision.seams.snapshot_l3_selection_enabled > 0."
        ),
    ),
    "decision_seam_snapshot_l3_selection_stage": ManagedKeySpec(
        key="decision_seam_snapshot_l3_selection_stage",
        config_path="decision.seams.snapshot_l3_selection_stage",
        raw_yaml_section=_raw_decision_section,
        env_var="DECISION_SEAM_SNAPSHOT_L3_SELECTION_STAGE",
        value_type="str",
        default="shadow",
        allowed_values={"shadow", "deciding"},
        requires_restart=False,
        sensitive=False,
        description=(
            "Decision Module per-seam stage for snapshot L3 selection (S1). "
            "Allowed values: shadow, deciding. P1 is shadow-only. Takes effect "
            "on the next consult without restart. Effective precedence: "
            "DB override > env DECISION_SEAM_SNAPSHOT_L3_SELECTION_STAGE > "
            "config.yaml decision.seams.snapshot_l3_selection_stage > shadow."
        ),
    ),
    # ── wedge-notice emission kill-switch (S4 — wake-path-carrier-fix) ──
    # The SEVENTH requires_restart=False key.
    #
    # SCOPE: EMISSION ONLY. The switch gates the wedge-NOTICE ENQUEUE
    # and NOTHING else — never the watchdog's detection, never the
    # reason-code classification, never the S1 fire, the S2 arm, the
    # S3 park predicate, the mission-strand healer, or the report
    # lane. A switch wired into any of those would SILENCE THE FIX
    # (and the live defect) instead of the notice.
    #
    # DEFAULT: NOTICES ON. The absence of the key means ON (the
    # watchdog's per-tick read treats "no override row" as "on"), so
    # an operator must EXPLICITLY turn it off.
    #
    # PER-TICK READ: the registry key alone is VOID — the watchdog's
    # own ``_enabled`` flag is a BOOT-time read, so the switch is read
    # from the settings service on EVERY tick (the value is memoised
    # per tick: ONE DB read per tick). A mid-run flip therefore takes
    # effect with NO restart.
    # ── POK write gate (pok-write-gate Wave 2 Phase 8, T8.11) ──────────
    #
    # TWO SIBLING enforcement switches, both default OFF at build:
    # ``pok_gate.semantic_enforcement`` (the SEMANTIC judge gates
    # writes) and ``pok_gate.softmax_tightening`` (the librarian's
    # near-soft-max tightening changes admission outcomes — it rides
    # the same switch family). A THIRD key of the same family,
    # ``pok_gate.merge_policy``, carries the F2 merge dial (the
    # architecture places it "on the same switch family as
    # enforcement" so the P1 ceremony moves the dial instead of a
    # rebuild).
    #
    # DB-ONLY: ``env_var=""`` means the env tier is INERT for these
    # keys (an env flip is a live config change at deploy + restart —
    # design-amendments-v2 §13.3 item 5). The value is read per write
    # through ``SettingsService.get_overrides()``; a missing row reads
    # as the registry default (OFF).
    "pok_gate.semantic_enforcement": ManagedKeySpec(
        key="pok_gate.semantic_enforcement",
        config_path=None,  # DB-ONLY — no backing Config field
        env_var="",  # NO env tier (the env tier is skipped for an empty env_var)
        value_type="bool",
        default=False,
        requires_restart=False,
        sensitive=False,
        description=(
            "POK write-gate SEMANTIC enforcement switch (pok-write-gate "
            "Phase 8). OFF (the build default) = SHADOW: the judge "
            "logs its verdict to the ledger and refuses NO write. ON = "
            "the semantic verdict gates the write (ACCEPT writes, "
            "REJECT refuses, ASK asks, MERGE executes or asks). "
            "DB-backed only — there is no env tier (an env flip is a "
            "live config change at deploy + restart). Read per write; "
            "takes effect without a daemon restart."
        ),
    ),
    "pok_gate.softmax_tightening": ManagedKeySpec(
        key="pok_gate.softmax_tightening",
        config_path=None,  # DB-ONLY — no backing Config field
        env_var="",  # NO env tier
        value_type="bool",
        default=False,
        requires_restart=False,
        sensitive=False,
        description=(
            "POK librarian SOFT-MAX TIGHTENING switch (pok-write-gate "
            "Phase 8/10). OFF (the build default) = the librarian never "
            "tightens admission. ON = near the soft max the librarian "
            "asks more rounds and prefers MERGE over new rows. "
            "DB-backed only (no env tier). Read by the librarian pass; "
            "takes effect without a daemon restart."
        ),
    ),
    "pok_gate.merge_policy": ManagedKeySpec(
        key="pok_gate.merge_policy",
        config_path=None,  # DB-ONLY — no backing Config field
        env_var="",  # NO env tier
        value_type="str",
        default="ASK_WITH_PROPOSAL",
        allowed_values=("ASK_WITH_PROPOSAL", "AUTO", "ASK_NO_PROPOSAL"),
        requires_restart=False,
        sensitive=False,
        description=(
            "POK write-gate MERGE policy (F2 — the same switch family as "
            "the enforcement switches, so the P1 ceremony moves the dial "
            "instead of a rebuild). ASK_WITH_PROPOSAL (the default) = a "
            "delta merge is a caller-confirmed round-trip carrying the "
            "judge's merged-body proposal; AUTO = the tool executes the "
            "judge's proposal as a count-preserving supersede; "
            "ASK_NO_PROPOSAL = the round-trip carries no proposal. "
            "DB-backed only (no env tier)."
        ),
    ),
    "wedge_notice_emission_enabled": ManagedKeySpec(
        key="wedge_notice_emission_enabled",
        config_path=None,  # DB/ENV-ONLY — no backing Config field (consumed per-tick via get_overrides())
        env_var="WEDGE_NOTICE_EMISSION_ENABLED",
        value_type="bool",
        default=True,
        requires_restart=False,
        sensitive=False,
        description=(
            "Wedge-notice EMISSION kill-switch (S4). OFF suppresses the "
            "wedge-notice ENQUEUE only — detection, classification, the "
            "S1 fire, the S2 arm, the S3 park predicate, the healer and "
            "the report lane are untouched. DEFAULT ON: the absence of "
            "the key means notices are emitted. Takes effect on the next "
            "watchdog tick WITHOUT a restart (the watchdog reads it per "
            "tick — the registry key alone is void)."
        ),
    ),
    # ── chat-bound instance lifecycle (Phase 2) — the act switch + the
    # read-error lever (plan §7.1 / §7.6; both DB/ENV-ONLY, config_path=None,
    # so no daemon/config.py field and no yaml tier — the registry default is
    # the source of truth). Both are read PER ACT via get_overrides() (the
    # wedge precedent), never at boot; the registry key alone is void. ──
    "instance_supersession_enabled": ManagedKeySpec(
        key="instance_supersession_enabled",
        config_path=None,  # DB/ENV-ONLY — no backing Config field (consumed per-act via get_overrides())
        env_var="INSTANCE_SUPERSESSION_ENABLED",
        value_type="bool",
        # D14 ships default-ON: the absence of the key means supersession
        # is performed (the Emperor's cost defect stays closed).
        default=True,
        requires_restart=False,
        sensitive=False,
        description=(
            "Supersession kill-switch (chat-bound instance lifecycle). OFF "
            "selects the LEGACY `/new` path WHOLESALE — the supersession "
            "machinery is bypassed entirely: the binding is deleted, the "
            "predecessor is terminated, the successor is minted — with NO "
            "supersession record and NO fence (B9 ruling; stated ONCE in "
            "§2.3 and here; §13.5 agrees). OFF NEVER mints an orphan S. The "
            "switch is read at S0, BEFORE the successor's mint (§2.3's S0). "
            "Detection and the fence's READ path are untouched: an "
            "already-written supersession record keeps fencing its target. "
            "DEFAULT ON: the absence of the key means supersession is "
            "performed. Takes effect on the next `/new` WITHOUT a restart "
            "(the read happens per act — the registry key alone is void)."
        ),
    ),
    "instance_supersession_read_error_mode": ManagedKeySpec(
        key="instance_supersession_read_error_mode",
        config_path=None,  # DB/ENV-ONLY — no backing Config field (consumed per-act via get_overrides())
        env_var="INSTANCE_SUPERSESSION_READ_ERROR_MODE",
        value_type="str",
        # §7.6: ABSENT resolves NEUTRAL = fail_open (today's behaviour — a
        # DB read failure must not start refusing turns that used to run).
        # fail_closed is the audited operator OPT-IN (D-52/O-1).
        default="fail_open",
        requires_restart=False,
        sensitive=False,
        description=(
            "Supersession fence READ-ERROR lever (chat-bound instance "
            "lifecycle). Governs ONLY what the fence does when the "
            "supersession-record read itself FAILS — never the act switch "
            "(§7.6). `fail_open` (DEFAULT, NEUTRAL = today's behaviour): a "
            "database read failure must not start refusing turns that used "
            "to run — the read error is logged, counted "
            "(`supersession-read-failed`) and audited, and the turn "
            "proceeds. `fail_closed`: the AUDITED OPERATOR OPT-IN (D-52/O-1) "
            "— the same read failure refuses the turn with the typed reason "
            "`supersession-read-failed`, knowingly trading availability for "
            "the invariant; PROTECTIVE, bounded to the superseded check "
            "only. DEFAULT fail_open: the absence of the key means the "
            "fence fails open. DB/ENV-ONLY (no backing Config field); takes "
            "effect on the next read WITHOUT a restart (the registry key "
            "alone is void)."
        ),
    ),
    # ── empress-lovely-care (2026-12-26) — the Emperor's arming flag ─────
    # DB/ENV-ONLY (config_path=None): there is NO backing Config field and
    # NO yaml tier, so the boot Step-3 Config mutation is skipped. The env
    # tier is the EXACT mixed-case name ``Empress_Lovely_Care`` — the resolver
    # reads os.environ VERBATIM, so there is NO upper-snake alias and NO
    # case folding (EMPRESS_LOVELY_CARE=true is simply an absent variable ⇒ the
    # default tier ⇒ OFF).
    # DEFAULT OFF: the absence of the key means NONE of the Empress
    # authorizations apply. Read PER CONSULT through the L5 cache in
    # daemon/services/empress_lovely_care.py (never boot-cached): a DB-override
    # write invalidates the cache and the next consult re-resolves, so a
    # flip needs NO daemon restart.
    # OPERATOR-ONLY (the trust boundary): the DB settings tier is
    # agent-writable, so the agent settings TOOLS refuse this key
    # (EMPRESS_LOVELY_CARE_OPERATOR_ONLY) and, with auth OFF, the DB-ARM route is
    # refused (EMPRESS_LOVELY_CARE_AUTH_OFF_REFUSED) — under auth-off the env
    # file is the only arm path.
    "empress_lovely_care.enabled": ManagedKeySpec(
        key="empress_lovely_care.enabled",
        config_path=None,  # DB/ENV-ONLY — no backing Config field (read per consult)
        env_var="Empress_Lovely_Care",
        value_type="bool",
        default=False,
        requires_restart=False,
        sensitive=False,
        description=(
            "The Empress_Lovely_Care arming flag (the Emperor's switch). DEFAULT "
            "OFF: the absence of the key means none of the Empress "
            "authorizations apply. The env tier is the EXACT mixed-case "
            "name Empress_Lovely_Care (no upper-snake alias); a DB override wins "
            "over the env tier. Read per consult (the L5 cache is "
            "invalidated by the DB-override write path) — a flip needs no "
            "daemon restart. OPERATOR-ONLY: the agent settings tools never "
            "write this key, and with auth OFF the DB arm route is refused "
            "(arm via the env file: Empress_Lovely_Care=true)."
        ),
    ),
    # ── Background admission THRESHOLD (bg-claim-gate-parity, 2026-12-08) ──
    # The BACKGROUND lane's admission bound ``B``. The atomic claim path
    # admits a background candidate when the FLEET-WIDE count of live
    # non-background tasks (the shared task-side idle-witness set) is AT
    # OR BELOW ``B``. ``B = 0`` restores the pre-threshold gate exactly
    # (``count <= 0`` is ``NOT EXISTS`` over the same witness set).
    #
    # ``config_path=None`` ⇒ DB/ENV-ONLY (no backing Config field): the
    # key skips the yaml tier AND the boot-apply, so it is LIVE —
    # ``requires_restart`` is DECLARATIVE ONLY; the effective live-apply
    # is the write-invalidated cache in
    # ``daemon/services/background_admission.py`` (the settings WRITE
    # path drops the cached value, so the next claim observes the new
    # bound WITHOUT a daemon restart).
    "limits.background_admission_bound": ManagedKeySpec(
        key="limits.background_admission_bound",
        config_path=None,  # DB/ENV-ONLY — no backing Config field (consumed per-claim via get_overrides())
        env_var="LIMITS_BACKGROUND_ADMISSION_BOUND",
        value_type="int",
        # DEFAULT 0 IS DELIBERATE: ``count <= 0`` is exactly the
        # pre-threshold gate (``NOT EXISTS`` over the same shared
        # witness set), so the deploy is INERT until an operator sets a
        # bound — and the pinned global-scope test plus commit 1's
        # parity assertions stay green UNCHANGED. The RECOMMENDED
        # OPERATOR VALUE is 8 — CALIBRATED IN TASK UNITS (the
        # measurement, queueing onset at a total live count of 11
        # non-background TASKS, is a TASK count; 8 leaves 2 of the 10
        # default-pool slots free) — but defaulting to 8 would flip ~90
        # existing blocking assertions, so 8 is an operator decision,
        # not the default.
        default=0,
        ge=0,
        le=1000,
        requires_restart=False,
        sensitive=False,
        description=(
            "Background-lane admission THRESHOLD (B): a background task "
            "is admitted when the FLEET-WIDE count of live non-background "
            "TASKS is at or below B. THE POPULATION, precisely: a task "
            "whose lane flag is is_background=false (defer work counts), "
            "that joins an instances row, whose linked JobItem is not "
            "terminal (done/dead, not soft-deleted), and whose status is "
            "running/paused — OR pending with a linked JobItem that is "
            "not still queued. A task with NO linked JobItem counts. It "
            "is NOT all live work: job-only witnesses (a queued/active "
            "non-background JOB row with no task; a settled-done mirror) "
            "are deliberately NOT counted, because the queue-admission "
            "gate and the claim gate must count the SAME population "
            "(the claim gate re-checks the same count when an admitted "
            "build's task is claimed). The count is fleet-wide — NOT "
            "project-scoped. DEFAULT 0 = the pre-threshold gate exactly "
            "(admit only when the fleet is fully idle); RECOMMENDED "
            "OPERATOR VALUE 8, CALIBRATED IN TASK UNITS (measurement: "
            "queueing onset at a total live count of 11 non-background "
            "TASKS — 8 leaves 2 of the 10 default-pool slots free). Read "
            "per claim through a write-invalidated cache — takes effect "
            "WITHOUT a daemon restart. Precedence: DB override > env var "
            "LIMITS_BACKGROUND_ADMISSION_BOUND > default (DB/ENV-ONLY — "
            "there is no yaml tier). A bound that is unsafe for the "
            "fleet's claim-slot pool (pool size = worker_pool_size + "
            "chat_worker_pool_size — 7 by default, 12 on the live host) "
            "is still HONOURED, but every admission receipt "
            "(event=background_admission_decided) shows the pool the "
            "bound was measured against."
        ),
    ),
    # ── Disk watchdog (system-disk-metric-alert, DATA lane) ─────────────────
    # The FIVE entries below complete the ONE-truth chain:
    # daemon.constants (canonical default) → LimitsConfig Field
    # (daemon/config.py, same env name + bounds) → this registry.
    # Boot-applied (requires_restart=True), mirroring the sibling
    # interval knob ``limits.metrics_sampler_interval_s``.
    "limits.disk_watchdog_mount": ManagedKeySpec(
        key="limits.disk_watchdog_mount",
        config_path="limits.disk_watchdog_mount",
        env_var="LIMITS_DISK_WATCHDOG_MOUNT",
        value_type="str",
        # Mirrors LimitsConfig.disk_watchdog_mount
        # Field(default=DISK_WATCHDOG_MOUNT, '/') — daemon/constants.py.
        default=constants.DISK_WATCHDOG_MOUNT,
        requires_restart=True,
        sensitive=False,
        description=(
            "Filesystem mount point the disk watchdog samples "
            "(default '/'). Boot-applied. Effective precedence: DB "
            "override > env var LIMITS_DISK_WATCHDOG_MOUNT > "
            "config.yaml literal > default."
        ),
    ),
    "limits.disk_watchdog_cap_ratio": ManagedKeySpec(
        key="limits.disk_watchdog_cap_ratio",
        config_path="limits.disk_watchdog_cap_ratio",
        env_var="LIMITS_DISK_WATCHDOG_CAP_RATIO",
        value_type="float",
        # Mirrors LimitsConfig.disk_watchdog_cap_ratio
        # Field(default=DISK_WATCHDOG_CAP_RATIO, gt=0, le=1) —
        # daemon/constants.py. ``gt`` (NOT ge=0) mirrors the exclusive
        # floor so the registry never accepts a value the Field rejects
        # (Ruling 1 — no second truth of validation).
        default=constants.DISK_WATCHDOG_CAP_RATIO,
        gt=0,
        le=1,
        requires_restart=True,
        sensitive=False,
        description=(
            "Alert threshold as a used-ratio (used/size, 0.0..1.0, "
            "exclusive floor 0). Boot-applied. Effective precedence: "
            "DB override > env var LIMITS_DISK_WATCHDOG_CAP_RATIO > "
            "config.yaml literal > default."
        ),
    ),
    "limits.disk_watchdog_caution_bytes": ManagedKeySpec(
        key="limits.disk_watchdog_caution_bytes",
        config_path="limits.disk_watchdog_caution_bytes",
        env_var="LIMITS_DISK_WATCHDOG_CAUTION_BYTES",
        value_type="int",
        # Mirrors LimitsConfig.disk_watchdog_caution_bytes
        # Field(default=DISK_WATCHDOG_CAUTION_BYTES, ge=0) —
        # daemon/constants.py (12 GiB default).
        default=constants.DISK_WATCHDOG_CAUTION_BYTES,
        ge=0,
        requires_restart=True,
        sensitive=False,
        description=(
            "Caution-band floor in available BYTES (12 GiB default; "
            "0 disables the band). Boot-applied. Effective precedence: "
            "DB override > env var LIMITS_DISK_WATCHDOG_CAUTION_BYTES > "
            "config.yaml literal > default."
        ),
    ),
    "limits.disk_watchdog_relay_ratio": ManagedKeySpec(
        key="limits.disk_watchdog_relay_ratio",
        config_path="limits.disk_watchdog_relay_ratio",
        env_var="LIMITS_DISK_WATCHDOG_RELAY_RATIO",
        value_type="float",
        # Mirrors LimitsConfig.disk_watchdog_relay_ratio
        # Field(default=DISK_WATCHDOG_RELAY_RATIO, gt=0, le=1) —
        # daemon/constants.py. ``gt`` mirrors the exclusive floor.
        default=constants.DISK_WATCHDOG_RELAY_RATIO,
        gt=0,
        le=1,
        requires_restart=True,
        sensitive=False,
        description=(
            "Relay/escalation threshold as a used-ratio (0.0..1.0, "
            "exclusive floor 0). Boot-applied. Effective precedence: "
            "DB override > env var LIMITS_DISK_WATCHDOG_RELAY_RATIO > "
            "config.yaml literal > default."
        ),
    ),
    "limits.disk_watchdog_sample_interval_s": ManagedKeySpec(
        key="limits.disk_watchdog_sample_interval_s",
        config_path="limits.disk_watchdog_sample_interval_s",
        env_var="LIMITS_DISK_WATCHDOG_SAMPLE_INTERVAL_S",
        value_type="int",
        # Mirrors LimitsConfig.disk_watchdog_sample_interval_s
        # Field(default=DISK_WATCHDOG_SAMPLE_INTERVAL_S, ge=10, le=300)
        # — daemon/constants.py. Sibling interval knob:
        # limits.metrics_sampler_interval_s.
        default=constants.DISK_WATCHDOG_SAMPLE_INTERVAL_S,
        ge=10,
        le=300,
        requires_restart=True,
        sensitive=False,
        description=(
            "Disk sampler cadence (seconds) for the watchdog — floor "
            "10 s, ceiling 300 s. Boot-applied. Effective precedence: "
            "DB override > env var LIMITS_DISK_WATCHDOG_SAMPLE_INTERVAL_S "
            "> config.yaml literal > default."
        ),
    ),
    "limits.disk_watchdog_sustain_s": ManagedKeySpec(
        key="limits.disk_watchdog_sustain_s",
        config_path="limits.disk_watchdog_sustain_s",
        env_var="LIMITS_DISK_WATCHDOG_SUSTAIN_S",
        value_type="int",
        # Mirrors LimitsConfig.disk_watchdog_sustain_s
        # Field(default=DISK_WATCHDOG_SUSTAIN_S, ge=10, le=86400) —
        # daemon/constants.py. The two-sample anti-spike window.
        default=constants.DISK_WATCHDOG_SUSTAIN_S,
        ge=10,
        le=86400,
        requires_restart=True,
        sensitive=False,
        description=(
            "Two-sample sustain window (seconds) for the watchdog "
            "evaluator — a sustained breach requires >= 2 samples ALL "
            ">= threshold spanning >= this many seconds. Boot-applied. "
            "Effective precedence: DB override > env var "
            "LIMITS_DISK_WATCHDOG_SUSTAIN_S > config.yaml literal > "
            "default."
        ),
    ),
    "limits.disk_watchdog_critical_sustain_s": ManagedKeySpec(
        key="limits.disk_watchdog_critical_sustain_s",
        config_path="limits.disk_watchdog_critical_sustain_s",
        env_var="LIMITS_DISK_WATCHDOG_CRITICAL_SUSTAIN_S",
        value_type="int",
        # Mirrors LimitsConfig.disk_watchdog_critical_sustain_s
        # Field(default=DISK_WATCHDOG_CRITICAL_SUSTAIN_S, ge=10, le=3600)
        # — daemon/constants.py. The critical-leg confirmation window.
        default=constants.DISK_WATCHDOG_CRITICAL_SUSTAIN_S,
        ge=10,
        le=3600,
        requires_restart=True,
        sensitive=False,
        description=(
            "Critical-leg confirmation window (seconds) for the "
            "watchdog evaluator — the relay threshold requires >= 2 "
            "samples spanning >= this many seconds (120 s at the 60 s "
            "cadence = three contiguous samples). Boot-applied. "
            "Effective precedence: DB override > env var "
            "LIMITS_DISK_WATCHDOG_CRITICAL_SUSTAIN_S > config.yaml "
            "literal > default."
        ),
    ),
    "limits.disk_watchdog_min_spacing_s": ManagedKeySpec(
        key="limits.disk_watchdog_min_spacing_s",
        config_path="limits.disk_watchdog_min_spacing_s",
        env_var="LIMITS_DISK_WATCHDOG_MIN_SPACING_S",
        value_type="int",
        # Mirrors LimitsConfig.disk_watchdog_min_spacing_s
        # Field(default=DISK_WATCHDOG_MIN_SPACING_S, ge=60, le=86400).
        default=constants.DISK_WATCHDOG_MIN_SPACING_S,
        ge=60,
        le=86400,
        requires_restart=True,
        sensitive=False,
        description=(
            "Minimum spacing (seconds) between a productive lane's "
            "settle and the next automatic dispatch. Boot-applied. "
            "Effective precedence: DB override > env var "
            "LIMITS_DISK_WATCHDOG_MIN_SPACING_S > config.yaml literal "
            "> default."
        ),
    ),
    "limits.disk_watchdog_backoff_base_s": ManagedKeySpec(
        key="limits.disk_watchdog_backoff_base_s",
        config_path="limits.disk_watchdog_backoff_base_s",
        env_var="LIMITS_DISK_WATCHDOG_BACKOFF_BASE_S",
        value_type="int",
        # Mirrors LimitsConfig.disk_watchdog_backoff_base_s
        # Field(default=DISK_WATCHDOG_BACKOFF_BASE_S, ge=60, le=86400).
        default=constants.DISK_WATCHDOG_BACKOFF_BASE_S,
        ge=60,
        le=86400,
        requires_restart=True,
        sensitive=False,
        description=(
            "Anti-runaway backoff base (seconds) after a no-op lane; "
            "doubles per consecutive no-op lane up to the cap. "
            "Boot-applied. Effective precedence: DB override > env var "
            "LIMITS_DISK_WATCHDOG_BACKOFF_BASE_S > config.yaml literal "
            "> default."
        ),
    ),
    "limits.disk_watchdog_backoff_cap_s": ManagedKeySpec(
        key="limits.disk_watchdog_backoff_cap_s",
        config_path="limits.disk_watchdog_backoff_cap_s",
        env_var="LIMITS_DISK_WATCHDOG_BACKOFF_CAP_S",
        value_type="int",
        # Mirrors LimitsConfig.disk_watchdog_backoff_cap_s
        # Field(default=DISK_WATCHDOG_BACKOFF_CAP_S, ge=900, le=86400).
        default=constants.DISK_WATCHDOG_BACKOFF_CAP_S,
        ge=900,
        le=86400,
        requires_restart=True,
        sensitive=False,
        description=(
            "Anti-runaway backoff cap (seconds) — the doubling "
            "ceiling. Boot-applied. Effective precedence: DB override "
            "> env var LIMITS_DISK_WATCHDOG_BACKOFF_CAP_S > config.yaml "
            "literal > default."
        ),
    ),
    "limits.disk_watchdog_noop_threshold_bytes": ManagedKeySpec(
        key="limits.disk_watchdog_noop_threshold_bytes",
        config_path="limits.disk_watchdog_noop_threshold_bytes",
        env_var="LIMITS_DISK_WATCHDOG_NOOP_THRESHOLD_BYTES",
        value_type="int",
        # Mirrors LimitsConfig.disk_watchdog_noop_threshold_bytes
        # Field(default=DISK_WATCHDOG_NOOP_THRESHOLD_BYTES, ge=0).
        default=constants.DISK_WATCHDOG_NOOP_THRESHOLD_BYTES,
        ge=0,
        requires_restart=True,
        sensitive=False,
        description=(
            "A lane is productive when its reclaimed bytes reach this "
            "floor AND it took a non-empty action. Boot-applied. "
            "Effective precedence: DB override > env var "
            "LIMITS_DISK_WATCHDOG_NOOP_THRESHOLD_BYTES > config.yaml "
            "literal > default."
        ),
    ),
    "limits.disk_watchdog_owner_notice_enabled": ManagedKeySpec(
        key="limits.disk_watchdog_owner_notice_enabled",
        config_path="limits.disk_watchdog_owner_notice_enabled",
        env_var="LIMITS_DISK_WATCHDOG_OWNER_NOTICE_ENABLED",
        value_type="bool",
        # Mirrors LimitsConfig.disk_watchdog_owner_notice_enabled
        # Field(default=DISK_WATCHDOG_OWNER_NOTICE_ENABLED).
        default=constants.DISK_WATCHDOG_OWNER_NOTICE_ENABLED,
        requires_restart=True,
        sensitive=False,
        description=(
            "Owner-tap enable: notice a live instance holding a large "
            "/tmp entry (never deletes anything). Boot-applied. "
            "Effective precedence: DB override > env var "
            "LIMITS_DISK_WATCHDOG_OWNER_NOTICE_ENABLED > config.yaml "
            "literal > default."
        ),
    ),
    "limits.disk_watchdog_owner_size_floor_bytes": ManagedKeySpec(
        key="limits.disk_watchdog_owner_size_floor_bytes",
        config_path="limits.disk_watchdog_owner_size_floor_bytes",
        env_var="LIMITS_DISK_WATCHDOG_OWNER_SIZE_FLOOR_BYTES",
        value_type="int",
        # Mirrors LimitsConfig.disk_watchdog_owner_size_floor_bytes
        # Field(default=DISK_WATCHDOG_OWNER_SIZE_FLOOR_BYTES, ge=0).
        default=constants.DISK_WATCHDOG_OWNER_SIZE_FLOOR_BYTES,
        ge=0,
        requires_restart=True,
        sensitive=False,
        description=(
            "Owner-tap size floor in BYTES (300 MiB default; 0 = every "
            "/tmp entry qualifies). Boot-applied. Effective precedence: "
            "DB override > env var "
            "LIMITS_DISK_WATCHDOG_OWNER_SIZE_FLOOR_BYTES > config.yaml "
            "literal > default."
        ),
    ),
    "limits.disk_watchdog_deleted_open_alert_bytes": ManagedKeySpec(
        key="limits.disk_watchdog_deleted_open_alert_bytes",
        config_path="limits.disk_watchdog_deleted_open_alert_bytes",
        env_var="LIMITS_DISK_WATCHDOG_DELETED_OPEN_ALERT_BYTES",
        value_type="int",
        # Mirrors LimitsConfig.disk_watchdog_deleted_open_alert_bytes
        # Field(default=DISK_WATCHDOG_DELETED_OPEN_ALERT_BYTES, ge=0).
        default=constants.DISK_WATCHDOG_DELETED_OPEN_ALERT_BYTES,
        ge=0,
        requires_restart=True,
        sensitive=False,
        description=(
            "Deleted-but-open alert threshold in BYTES (2 GiB default): "
            "when the estimated bytes held by deleted files still open in "
            "processes exceeds it, the alert carries one explicit "
            "threshold line. Boot-applied. Effective precedence: DB "
            "override > env var "
            "LIMITS_DISK_WATCHDOG_DELETED_OPEN_ALERT_BYTES > config.yaml "
            "literal > default."
        ),
    ),
    "limits.disk_watchdog_stage_tree_repo": ManagedKeySpec(
        key="limits.disk_watchdog_stage_tree_repo",
        config_path="limits.disk_watchdog_stage_tree_repo",
        env_var="LIMITS_DISK_WATCHDOG_STAGE_TREE_REPO",
        value_type="str",
        default=constants.DISK_WATCHDOG_STAGE_TREE_REPO,
        requires_restart=True,
        sensitive=False,
        description=(
            "Stage-tree census repo root (empty = unset). Boot-applied. "
            "Effective precedence: DB override > env var "
            "LIMITS_DISK_WATCHDOG_STAGE_TREE_REPO > config.yaml literal > "
            "default."
        ),
    ),
    "services.legacy_qa_template_conversion_enabled": ManagedKeySpec(
        key="services.legacy_qa_template_conversion_enabled",
        config_path="services.legacy_qa_template_conversion_enabled",
        raw_yaml_section=_raw_services_section,
        env_var="SERVICES_LEGACY_QA_TEMPLATE_CONVERSION_ENABLED",
        value_type="bool",
        default=True,
        requires_restart=True,
        sensitive=False,
        description=(
            "Legacy Q&A template conversion kill-switch (S2). When False "
            "every stored-template view on the public lane serves the typed "
            "notice `legacy_view_unconvertible` (reason "
            "`conversion_disabled`) — never raw template bytes, never a "
            "crash. F1/F1' (shell pages) are unaffected. Boot-applied; "
            "requires_restart is a REPORTED flag (the PUT persists the DB "
            "override immediately, but the running seam keeps the BOOT "
            "value until restart — the settings router reports it as "
            "the entry's own `requires_restart` flag). "
            "Effective precedence: DB override > env var "
            "SERVICES_LEGACY_QA_TEMPLATE_CONVERSION_ENABLED > config.yaml "
            "literal > default."
        ),
    ),
}


# =============================================================================
# Value parse + validate — the ONE validation truth
# =============================================================================


class _ParseError(ValueError):
    """Internal: raw value could not be parsed into value_type."""


def _coerce_value(value_type: str, raw: Any) -> Any:
    """Parse a raw tier value into the registry-declared type.

    Strict by design: bool never parses as int (JSON ``true`` must not
    smuggle past as 1), non-integral floats never parse as int,
    underscore digit separators are rejected (``"1_0"`` is not the
    canonical spelling of 10), non-finite floats are rejected, and
    strings must be cleanly int-parsable (``int("7.5")`` raises).
    """
    if value_type == "int":
        if isinstance(raw, bool):
            raise _ParseError(f"bool is not int: {raw!r}")
        if isinstance(raw, int):
            return raw
        if isinstance(raw, str):
            text = raw.strip()
            if "_" in text:
                raise _ParseError(f"underscore separator not allowed in int: {raw!r}")
            return int(text)
        raise _ParseError(f"cannot parse {type(raw).__name__} as int: {raw!r}")
    if value_type == "float":
        if isinstance(raw, bool):
            raise _ParseError(f"bool is not float: {raw!r}")
        if isinstance(raw, (int, float)):
            parsed = float(raw)
        elif isinstance(raw, str):
            parsed = float(raw.strip())
        else:
            raise _ParseError(f"cannot parse {type(raw).__name__} as float: {raw!r}")
        if not math.isfinite(parsed):
            raise _ParseError(f"non-finite float not allowed: {raw!r}")
        return parsed
    if value_type == "bool":
        if isinstance(raw, bool):
            return raw
        if isinstance(raw, str) and raw.strip().lower() in ("true", "false"):
            return raw.strip().lower() == "true"
        if isinstance(raw, int) and raw in (0, 1):
            return bool(raw)
        raise _ParseError(f"cannot parse {raw!r} as bool")
    if value_type == "str":
        if isinstance(raw, str):
            return raw
        raise _ParseError(f"cannot parse {type(raw).__name__} as str: {raw!r}")
    raise _ParseError(f"unknown value_type {value_type!r}")


def parse_and_validate(spec: ManagedKeySpec, raw: Any) -> tuple[bool, Any, str | None, str | None]:
    """Parse + range-validate one raw tier value.

    Returns ``(ok, value, failure_class, detail)`` where
    ``failure_class`` is ``"parse"`` or ``"validation"`` (Ruling 3's
    two classes — the log wording keys off exactly these strings) and
    is ``None`` on success. Used by the resolver (tier skipping), the
    boot read (row skipping + ERROR logs), and the write path (422
    rejection) — one validation truth, three call sites.
    """
    try:
        value = _coerce_value(spec.value_type, raw)
    except (ValueError, TypeError) as exc:
        return False, None, "parse", str(exc)
    if spec.allowed_values is not None and value not in spec.allowed_values:
        return (
            False,
            value,
            "validation",
            f"value {value!r} fails constraint {spec.constraint_desc()}",
        )
    if spec.gt is not None and value <= spec.gt:
        return (
            False,
            value,
            "validation",
            f"value {value!r} fails constraint {spec.constraint_desc()}",
        )
    if spec.ge is not None and value < spec.ge:
        return (
            False,
            value,
            "validation",
            f"value {value!r} fails constraint {spec.constraint_desc()}",
        )
    if spec.le is not None and value > spec.le:
        return (
            False,
            value,
            "validation",
            f"value {value!r} fails constraint {spec.constraint_desc()}",
        )
    return True, value, None, None


# =============================================================================
# Resolution snapshot (module-global, blind spot (b))
# =============================================================================


_resolution_snapshot: dict[str, dict[str, Any]] | None = None


def set_settings_resolution_snapshot(snapshot: Mapping[str, Mapping[str, Any]]) -> None:
    """Store the pristine pre-override tier snapshot (module-global).

    Called once from the api lifespan, right after the runtime
    ``SettingsService`` wiring (decisions.md ruling (b) RESOLVED). The
    snapshot is the SSOT input for the yaml tier of every later
    ``resolve`` — the live Config field is NEVER re-read for tier
    reporting (boot apply mutates it in place; reading it back would
    mis-report the DB value as the yaml literal).
    """
    global _resolution_snapshot
    _resolution_snapshot = {k: dict(v) for k, v in snapshot.items()} if snapshot else {}


def get_settings_resolution_snapshot() -> dict[str, dict[str, Any]] | None:
    """Return the stored snapshot, or ``None`` when never set
    (the router-layer getter turns ``None`` into a 503)."""
    return _resolution_snapshot


# =============================================================================
# Last boot-apply resolution record (cheap read for boot-log consumers)
# =============================================================================

_last_applied_resolution: dict[str, dict[str, Any]] | None = None


def get_last_applied_resolution() -> dict[str, dict[str, Any]] | None:
    """Return the per-key resolution record from the most recent
    :func:`apply_db_settings_overrides` boot-apply in this process —
    ``{key: {value, source, default, env_value, yaml_value,
    db_override}}`` — or ``None`` when the boot-apply has not run.

    Cheap, side-effect-free read for boot-log consumers that need the
    winning TIER of a managed key but are constructed BEFORE the
    lifespan wires :func:`set_settings_resolution_snapshot` onto the
    router (e.g. ``InstanceManager.__init__`` reporting the effective
    cache knobs). The record is the SAME :func:`resolve` output the
    boot apply used to mutate Config — never a second resolution
    surface.
    """
    return _last_applied_resolution


def set_last_applied_resolution(
    resolution: Mapping[str, Mapping[str, Any]] | None,
) -> None:
    """Store the boot-apply per-key resolution record (module-global).

    Called once at the tail of :func:`apply_db_settings_overrides`;
    tests may reset it to ``None`` to simulate a pre-boot process.
    """
    global _last_applied_resolution
    # Robust to a None VALUE (a failed per-key resolve publishes an empty
    # record; a defensive ``dict(v or {})`` keeps this tail call from ever
    # raising — the boot-apply must not abort on bookkeeping).
    _last_applied_resolution = (
        {k: dict(v or {}) for k, v in resolution.items()} if resolution else None
    )


# =============================================================================
# THE ONE shared resolver — used by BOTH boot-apply and GET
# =============================================================================


def resolve(
    key: str,
    snapshot: Mapping[str, Mapping[str, Any]] | None,
    db_overrides: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Resolve one managed key over the 4-tier ladder — the SSOT.

    Ladder (highest wins; invalid tiers are SKIPPED and do not win)::

        live DB row  >  os.environ[env_var]  >  snapshot yaml  >  registry default

    ONE TIER SITS ABOVE THIS LADDER (NOT PART OF IT) — the metrics
    kill-switch. The gate (``daemon/services/metrics_gate.py``)
    consults ``ENSEMBLE_METRICS_ENABLED`` FIRST, PER REQUEST, and when
    that variable is EXPLICITLY set the managed chain is irrelevant (no
    DB touch at all) — so that name OUTRANKS the whole ladder above
    for ``limits.metrics_enabled``. The registry's env tier for that
    key is a DIFFERENT name (``LIMITS_METRICS_ENABLED``).

    This resolver does NOT consult the gate's variable, and MUST NOT:
    the reported ``source`` vocabulary is fixed to
    {"db","env","yaml","default"} and the reported ``env_value`` is
    read from ``spec.env_var`` — so NEITHER can express the gate's
    per-request tier, and a reader of the settings response cannot
    learn from it which tier actually won. (Documented capability gap;
    the gate's behaviour is unchanged by this note.)

    * ``snapshot`` — the PRISTINE pre-override tier snapshot (from
      :func:`apply_db_settings_overrides`); its ``yaml_value`` is the
      RAW file literal (absent when not literally in the file).
    * ``db_overrides`` — the live DB tier input, supplied by the
      caller's engine context: the boot read passes its freshly-read
      throwaway-engine rows; GET passes
      ``SettingsService.get_overrides()`` from the manager's shared
      engine (Ruling 2's two-engine reality — the LADDER is the one
      shared path, the row read is necessarily context-supplied).
      ``None`` skips the DB tier (no caller context).
    * The env tier is read from ``os.environ`` DIRECTLY and parsed +
      validated here — NEVER via pydantic's env tier (the
      shadowing-bug fix, decisions.md ruling (c)).

    Returns ``{key, value, source, default, env_value, yaml_value,
    db_override}`` with ``source`` in ``{"db","env","yaml","default"}``.
    Tier detail fields carry each tier's PARSED, VALIDATED value (or
    ``None`` when the tier is absent or its raw value failed
    parse/validation — an invalid tier never wins and never renders).
    """
    spec = MANAGED_KEYS.get(key)
    if spec is None:
        raise UnknownManagedKeyError(key)

    snap: Mapping[str, Any] = (snapshot or {}).get(key, {}) or {}
    result: dict[str, Any] = {
        "key": key,
        "value": spec.default,
        "source": "default",
        "default": snap.get("default", spec.default),
        "env_value": None,
        "yaml_value": None,
        "db_override": None,
    }

    # Tier 3 — yaml literal (RAW literal from the pristine snapshot).
    raw_yaml = snap.get("yaml_value")
    if raw_yaml is not None:
        ok, value, failure_class, detail = parse_and_validate(spec, raw_yaml)
        if ok:
            result["yaml_value"] = value
            result["value"] = value
            result["source"] = "yaml"
        else:
            logger.warning(
                "[Settings] %s: invalid yaml tier value skipped — "
                "failed %s: %s (lower tier active)",
                key,
                failure_class,
                detail,
            )

    # Tier 2 — os.environ, read DIRECTLY (never pydantic's env tier).
    # An EMPTY ``env_var`` means the key has NO env tier at all (the
    # DB-ONLY pok_gate.* switches: an env flip is a live config change
    # at deploy + restart — design-amendments-v2 §13.3 item 5).
    raw_env = os.environ.get(spec.env_var) if spec.env_var else None
    if raw_env is not None:
        ok, value, failure_class, detail = parse_and_validate(spec, raw_env)
        if ok:
            result["env_value"] = value
            result["value"] = value
            result["source"] = "env"
        else:
            logger.warning(
                "[Settings] %s: invalid env tier value skipped (env_var=%s) — "
                "failed %s: %s (lower tier active)",
                key,
                spec.env_var,
                failure_class,
                detail,
            )

    # Tier 1 — live DB row (caller-supplied context).
    if db_overrides is not None:
        raw_db = db_overrides.get(key)
        if raw_db is not None:
            ok, value, _cls, _detail = parse_and_validate(spec, raw_db)
            if ok:
                result["db_override"] = value
                result["value"] = value
                result["source"] = "db"

    return result


# =============================================================================
# Row reading (shared by the boot read and the runtime service)
# =============================================================================


def _is_missing_table_error(exc: BaseException) -> bool:
    """Best-effort missing-table detection across both drivers.

    Load-bearing on EVERY first boot: the settings boot read runs
    BEFORE ``create_all`` (PG) / the SQLite migration runner, so a
    missing ``app_settings`` table is the NORMAL first-boot state and
    must read as "no overrides", not as an error.

    Detection order: driver-native FIRST (SQLSTATE ``42P01`` —
    undefined_table — via the DBAPI exception wrapped in ``exc.orig``;
    PostgreSQL-only), then an ANCHORED string-marker fallback for
    drivers without ``pgcode`` (SQLite). The markers name the relation
    explicitly — a bare "does not exist" (e.g. a missing COLUMN or
    enum-type error text) must NOT read as a missing table.
    """
    orig = getattr(exc, "orig", exc)
    if getattr(orig, "pgcode", None) == "42P01":
        return True
    message = str(orig).lower()
    return (
        'relation "app_settings" does not exist' in message
        or "no such table: app_settings" in message
    )


def _read_managed_rows(session: Session) -> dict[str, Any]:
    """Read + decode all ``app_settings`` rows for REGISTERED keys.

    Failure posture (Ruling 3 — fail-open, class-specific logging):

    * missing table → ``{}`` with a one-line INFO (first-boot normal).
    * unregistered row → WARNING + skip (cannot exist via the API;
      guards direct-DB tampering only).
    * ``value_type`` mismatch vs the registry → ERROR
      (``failed validation``) + skip.
    * undecodable ``value_json`` → ERROR (``failed parse``) + skip.
    * range failure → ERROR (``failed validation (ge=N)``) + skip.

    In every skip case the lower tier wins for that key (the resolver
    never sees the bad row).
    """
    try:
        rows = session.exec(select(AppSetting)).all()
    except Exception as exc:
        if _is_missing_table_error(exc):
            logger.info(
                "[Settings] app_settings table absent (first boot or "
                "pre-migration) — no db overrides; lower tiers active"
            )
            return {}
        raise

    overrides: dict[str, Any] = {}
    for row in rows:
        spec = MANAGED_KEYS.get(row.key)
        if spec is None:
            logger.warning(
                "[Settings] ignoring unregistered app_settings row key=%r — "
                "registry is the write gate; lower tiers stay active",
                row.key,
            )
            continue
        if row.value_type != spec.value_type:
            logger.error(
                "[Settings] app_settings row key=%r skipped: failed validation "
                "(value_type %r != registry %r) — lower tier wins",
                row.key,
                row.value_type,
                spec.value_type,
            )
            continue
        try:
            decoded = json.loads(row.value_json)
        except (json.JSONDecodeError, TypeError) as exc:
            logger.error(
                "[Settings] app_settings row key=%r skipped: failed parse: %s "
                "— lower tier wins",
                row.key,
                exc,
            )
            continue
        ok, value, failure_class, detail = parse_and_validate(spec, decoded)
        if not ok:
            if failure_class == "parse":
                # Ruling 3 wording: "failed parse: <exc>"
                logger.error(
                    "[Settings] app_settings row key=%r skipped: failed parse: %s "
                    "— lower tier wins",
                    row.key,
                    detail,
                )
            else:
                # Ruling 3 wording: "failed validation (ge=1)"
                logger.error(
                    "[Settings] app_settings row key=%r skipped: failed validation "
                    "(%s): %s — lower tier wins",
                    row.key,
                    spec.constraint_desc(),
                    detail,
                )
            continue
        overrides[row.key] = value
    return overrides


# =============================================================================
# SettingsService — runtime CRUD on the manager's shared engine
# =============================================================================


def _now_iso() -> str:
    """ISO-8601 UTC timestamp (application-stamped; the secrets
    ``_now_iso`` convention of this table lineage)."""
    return datetime.now(timezone.utc).isoformat()


class SettingsService:
    """Registry-gated CRUD over ``app_settings`` (runtime lane).

    Engine-bound to the manager's SINGLE shared engine (Ruling 2 —
    wired ``SettingsService(engine=manager.engine)`` in the api
    lifespan; the throwaway bootstrap engine exists ONLY inside
    :func:`apply_db_settings_overrides`). All key-argued methods
    refuse unregistered keys with :class:`UnknownManagedKeyError`.
    """

    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        self._override_changed_callbacks: list[Callable[[str], None]] = []

    def register_override_changed_callback(self, callback: Callable[[str], None]) -> None:
        """Register a callback invoked when an override is set or cleared.

        Callback signature: ``callback(key: str) -> None``.
        Invoked synchronously after DB commit.
        """
        self._override_changed_callbacks.append(callback)

    def _notify_override_changed(self, key: str) -> None:
        for cb in self._override_changed_callbacks:
            try:
                cb(key)
            except Exception as exc:
                logger.warning(
                    "[Settings] override changed callback failed for %s: %s",
                    key,
                    exc,
                )

    def get_overrides(self) -> dict[str, Any]:
        """Return ``{key: decoded value}`` for every VALID registered
        row (the resolver's DB-tier input). Fail-open per-row posture
        mirrors the boot read."""
        with Session(self._engine) as session:
            return _read_managed_rows(session)

    def set_override(self, key: str, value: Any, updated_by: str | None = None) -> None:
        """Upsert the DB override row for a registered key.

        Validates (parse + range) BEFORE writing — write-time
        belt-and-braces rejection (Ruling 3); invalid values raise
        :class:`SettingsValidationError` (the router maps to 422).
        ``updated_by`` is the actor subject, ``None`` when auth is off
        (never the empty string — the empty string is normalized to
        ``None`` here).

        SYSTEM-LOCKED keys (the daemon-owned ``limits.disk_watchdog_*``
        thresholds) refuse the write with the TYPED
        :class:`SystemSettingReadOnlyError` (code
        ``SYSTEM_SETTING_READ_ONLY``) — "can't disable" also means "can't
        neuter".  Imported LAZILY: this module sits UNDER the lock module,
        so a top-level import would close the cycle.
        """
        from daemon.services.system_locked_settings import assert_setting_writable

        spec = MANAGED_KEYS.get(key)
        if spec is None:
            raise UnknownManagedKeyError(key)
        assert_setting_writable(key, verb="set")
        ok, parsed, failure_class, detail = parse_and_validate(spec, value)
        if not ok:
            raise SettingsValidationError(
                f"{key}: {failure_class} failure ({detail}); "
                f"value must be {spec.value_type} with constraint {spec.constraint_desc()}"
            )
        row = AppSetting(
            key=spec.key,
            value_json=json.dumps(parsed),
            value_type=spec.value_type,
            updated_by=updated_by or None,
            updated_at=_now_iso(),
        )
        with Session(self._engine) as session:
            session.merge(row)
            session.commit()
        self._notify_override_changed(spec.key)

    def clear_override(self, key: str) -> bool:
        """Delete the override row for a registered key (idempotent —
        ``False`` when no row existed). Returns whether a row was
        removed.

        SYSTEM-LOCKED keys refuse the CLEAR too — a clear is a write
        (it drops the DB override back to the env/yaml/default tier).
        Same typed :class:`SystemSettingReadOnlyError`.
        """
        from daemon.services.system_locked_settings import assert_setting_writable

        spec = MANAGED_KEYS.get(key)
        if spec is None:
            raise UnknownManagedKeyError(key)
        assert_setting_writable(key, verb="clear")
        with Session(self._engine) as session:
            row = session.get(AppSetting, spec.key)
            if row is None:
                return False
            session.delete(row)
            session.commit()
        self._notify_override_changed(spec.key)
        return True


# =============================================================================
# Boot apply — lifespan hook between load_config() and InstanceManager
# =============================================================================


def _build_bootstrap_engine(ensemble_config: Any, config: Any) -> Engine:
    """Build the THROWAWAY engine for the boot read (Ruling 2).

    Mirrors the manager's own engine selection exactly
    (``daemon/manager.py`` — PG via ``create_postgres_engine`` on
    ``ensemble_config.is_postgres``; SQLite via
    ``DatabaseConfig.sqlite(db_path=config.persistence.db_path)``).
    The manager's shared engine does not exist yet at the call site.
    Serves the BOOT READ ONLY and is disposed by the caller.
    """
    from daemon.repositories.factory import (
        DatabaseConfig,
        create_engine_from_config,
        create_postgres_engine,
    )

    if ensemble_config is not None and ensemble_config.is_postgres:
        return create_postgres_engine(ensemble_config)
    db_path = getattr(getattr(config, "persistence", None), "db_path", None) or "data.db"
    return create_engine_from_config(DatabaseConfig.sqlite(db_path=str(db_path)))


def _raw_yaml_leaf(raw_yaml_limits: Any, spec: ManagedKeySpec) -> Any:
    """Return the RAW yaml literal for a managed key, or ``None``.

    ``raw_yaml_limits`` is the SECTION dict captured by the
    ``daemon/config.py`` accessor (the section named by the FIRST
    component of ``config_path`` — ``limits`` for the limits keys);
    the remaining components walk to the leaf. ABSENT means "not
    literally present in config.yaml" — the pydantic-merged field is
    NEVER consulted (it cannot distinguish a yaml literal from the
    field default; deriving from it would mis-attribute
    ``source="yaml"`` on a default-only install and fail the
    default-tier test).

    THE PER-KEY SECTION ACCESSOR (f, council round 3). A key whose
    spec carries ``raw_yaml_section`` reads its section THROUGH that
    accessor (the decision keys' ``decision:`` section is captured by
    ``daemon.config.raw_yaml_decision``, not by the limits accessor);
    the remaining components walk exactly as for every other key.
    There is NO name-based special-case: the spec declares its own
    section source.

    FAIL-SOFT (f). The WHOLE body is guarded: an accessor that raises
    (a broken decision config path, an import failure) or a walk that
    faults means the yaml tier is ABSENT for that key — the lower
    tiers stay active and the caller resolves on them. The settings
    service must never break because the decision module changed; the
    log carries the failure CLASS only.
    """
    try:
        if not spec.config_path:
            return None
        if spec.raw_yaml_section is not None:
            node: Any = spec.raw_yaml_section()
        else:
            node = raw_yaml_limits
        if not isinstance(node, dict):
            return None
        for part in spec.config_path.split(".")[1:]:
            if not isinstance(node, dict) or part not in node:
                return None
            node = node[part]
        return node
    except Exception as exc:  # noqa: BLE001 — fail-soft: ABSENT, never a raise
        logger.warning(
            "[Settings] raw yaml leaf read failed for %s (%s) — treating "
            "the yaml tier as ABSENT for this key",
            spec.key,
            type(exc).__name__,
        )
        return None


def _get_config_value(config: Any, config_path: str | None) -> Any:
    if not config_path:
        return None
    obj = config
    for part in config_path.split("."):
        obj = getattr(obj, part)
    return obj


def _set_config_value(config: Any, config_path: str | None, value: Any) -> None:
    if not config_path:
        return
    parts = config_path.split(".")
    obj = config
    for part in parts[:-1]:
        obj = getattr(obj, part)
    setattr(obj, parts[-1], value)


def apply_db_settings_overrides(
    config: Any,
    ensemble_config: Any,
    raw_yaml_limits: Any = None,
) -> tuple[Any, dict[str, dict[str, Any]]]:
    """Apply DB-backed overrides onto the live Config at boot.

    Called ONCE from the api lifespan, between ``load_config()`` and
    ``InstanceManager(...)`` — the manager then constructs the
    daemon-wide LLM semaphore from the patched
    ``config.limits.llm_concurrency`` with ZERO downstream changes
    (restart-required semantics by construction).

    Steps (decisions.md ruling (b)):

    1. Capture the PRISTINE pre-override tier snapshot
       ``{key: {default, env_value, yaml_value}}`` — default from the
       registry, env straight from ``os.environ`` at this moment
       (raw string, evidence-grade), yaml from the RAW file literal
       via ``raw_yaml_limits`` (ABSENT when not literally present).
    2. Read all rows through a THROWAWAY engine (boot read ONLY;
       disposed in ``finally`` on BOTH success and failure). Missing
       table → no overrides (fail-open — load-bearing on every first
       boot, both backends: this read runs BEFORE ``create_all`` and
       the SQLite migration runner).
    3. Resolve each managed key through the ONE shared
       :func:`resolve` and mutate the Config field IN PLACE with the
       WINNING value — this is also what makes the env tier effective
       despite the yaml literal (the shadowing fix). ``Config`` is a
       plain mutable BaseSettings (no ``frozen``, no
       ``validate_assignment``) so direct assignment works;
       re-validation happened in the resolver. The per-key
       ``resolve`` records are also published via
       :func:`set_last_applied_resolution` for late-constructing
       boot-log consumers.
    4. Capture ``applied_value`` (post-apply, just before return)
       completing the per-key snapshot
       ``{default, env_value, yaml_value, applied_value}``.

    FAIL-OPEN EVERYWHERE (Ruling 3): any read error (dead DB, corrupt
    row, parse/range failure) logs ERROR with the failure class and
    continues boot on the lower tiers — worst case is "the feature is
    inert", never "the daemon does not start". The Step-3/4 PER-KEY
    apply (missing Config attribute, wrong type, non-scalar section root,
    conversion failure) logs a WARNING (not ERROR) and leaves the key
    UNAPPLIED (lower tier / existing Config intact) - never aborts boot.
    The resolution record carries applied=False for an unapplied key so
    downstream restart-audit consumers never render a failed apply as
    'applied'.

    Returns ``(config, snapshot)`` — the same Config object, mutated
    in place, plus the completed snapshot.
    """
    snapshot: dict[str, dict[str, Any]] = {}

    # Step 1 — pristine tiers, BEFORE any mutation (blind spot (b)).
    for key, spec in MANAGED_KEYS.items():
        snapshot[key] = {
            "default": spec.default,
            "env_value": os.environ.get(spec.env_var),
            "yaml_value": _raw_yaml_leaf(raw_yaml_limits, spec),
        }

    # Step 2 — boot read via the throwaway engine, disposed on BOTH
    # success and failure (adopted note 8b).
    db_overrides: dict[str, Any] = {}
    engine: Engine | None = None
    try:
        engine = _build_bootstrap_engine(ensemble_config, config)
        with Session(engine) as session:
            db_overrides = _read_managed_rows(session)
    except Exception as exc:
        db_overrides = {}
        logger.error(
            "[Settings] boot read failed (%s): %s — fail-open, lower tiers "
            "active; [Settings] applied 0 db override(s)",
            type(exc).__name__,
            exc,
        )
    finally:
        if engine is not None:
            try:
                engine.dispose()
            except Exception:
                logger.warning(
                    "[Settings] bootstrap engine dispose failed", exc_info=True
                )

    # Step 3+4 — resolve, mutate in place, capture applied_value.
    # PER-KEY FAIL-SOFT: one bad/unknown/missing-path/wrong-type key or
    # row logs a clear WARNING and continues (lower tier / existing
    # Config intact, never marked applied) — NEVER aborts boot. The
    # targeted catches cover the known failure classes (missing attr,
    # type mismatch, missing dict key, non-scalar section root); the
    # broad safety catch is the last resort so a single misbehaving key
    # can never take down lifespan.
    applied_count = 0
    resolutions: dict[str, dict[str, Any]] = {}
    for key, spec in MANAGED_KEYS.items():
        resolution = None
        db_won = False
        try:
            resolution = resolve(key, snapshot, db_overrides=db_overrides)
            resolutions[key] = resolution
            db_won = resolution["source"] == "db"

            if spec.config_path:
                current = _get_config_value(config, spec.config_path)
                # A config_path that resolves to a non-scalar (a section
                # root / BaseModel / dict) is a misconfigured entry, NOT
                # a leaf — refuse to mutate it and fail-soft.
                if not isinstance(
                    current, (int, float, bool, str, type(None))
                ):
                    raise ValueError(
                        f"config_path {spec.config_path!r} resolves to a "
                        f"non-scalar section root ({type(current).__name__}), "
                        f"not a managed leaf"
                    )
                if resolution["value"] != current:
                    # Sensitive-key tripwire: BOTH %r args redacted (same
                    # posture as the router PUT audit line) — a future
                    # secret-bearing key must never leak through this line.
                    logged_current = "<redacted>" if spec.sensitive else current
                    logged_value = "<redacted>" if spec.sensitive else resolution["value"]
                    logger.info(
                        "[Settings] %s: %s tier wins — config field %r -> %r "
                        "(applies on this boot; restart-required semantics)",
                        key,
                        resolution["source"],
                        logged_current,
                        logged_value,
                    )
                    _set_config_value(config, spec.config_path, resolution["value"])
                applied_value = _get_config_value(config, spec.config_path)
                # G1: post-apply confirmation (DB-tier wins only).
                if resolution["source"] == "db":
                    logger.info(
                        "[Settings] %s: applied to config - field now %r (post-apply)",
                        key,
                        applied_value,
                    )
            else:
                # DB/ENV-ONLY key (config_path is None): no Config field to
                # mutate — the resolved winner is the applied value. The
                # consumer reads it via get_overrides() / env, not Config.
                # G2: this path was previously silent - emit an INFO so the
                # exact knob this fix repairs is auditable at runtime.
                logger.info(
                    "[Settings] %s: %s tier wins - DB/env-only key (no Config "
                    "field) - resolved value %r (applies on this boot; "
                    "restart-required semantics: %s)",
                    key,
                    resolution["source"],
                    resolution["value"],
                    "restart-required" if spec.requires_restart else "takes effect per tick",
                )
                applied_value = resolution["value"]
            # F10: publish an explicit applied flag so the restart-audit
            # sweep cannot render a failed apply as 'applied'.
            if isinstance(resolution, dict):
                resolution["applied"] = True
            if db_won:
                applied_count += 1
        except (AttributeError, TypeError, KeyError, ValueError) as exc:
            # NEVER store None here: the tail call set_last_applied_resolution
            # does ``dict(v)`` per entry — a None value would raise
            # TypeError and ABORT boot (the very crash class this boundary
            # exists to prevent). A failed resolve publishes an empty record.
            _rec = resolution if isinstance(resolution, dict) else {}
            _rec["applied"] = False
            resolutions[key] = _rec
            logger.warning(
                "[Settings] %s: boot apply skipped — %s: %s — lower tiers "
                "stay active; key not marked applied (config_path=%r)",
                key,
                type(exc).__name__,
                exc,
                spec.config_path,
            )
            applied_value = None
        except Exception as exc:  # noqa: BLE001 — per-key fail-soft (last resort)
            # Same rule as the targeted arm above — never a None value.
            _rec = resolution if isinstance(resolution, dict) else {}
            _rec["applied"] = False
            resolutions[key] = _rec
            logger.warning(
                "[Settings] %s: boot apply skipped — %s: %s — lower tiers "
                "stay active; key not marked applied (config_path=%r)",
                key,
                type(exc).__name__,
                exc,
                spec.config_path,
            )
            applied_value = None
        snapshot[key]["applied_value"] = applied_value

    # ONE summary INFO per invocation on ALL exit paths (council
    # follow-up) — every apply_db_settings_overrides exit is uniformly
    # grep-able. On a read-failure path applied_count is 0 by
    # construction (db_overrides is reset to {} in the except above),
    # so N always reflects reality.
    logger.info("[Settings] applied %d db override(s)", applied_count)

    # Publish the per-key resolution record for late-constructing
    # boot-log consumers (e.g. InstanceManager.__init__).
    set_last_applied_resolution(resolutions)

    return config, snapshot
