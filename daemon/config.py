"""Configuration loading with YAML, environment variable substitution, and Pydantic validation."""

# Why a single config module? LLM, job, instance, retry, blueprint, and
# skill-evolution settings all live here so operators have ONE surface to
# tune and ONE migration path (env override + YAML) per setting. Splitting
# by domain (e.g. ``llm_config.py`` / ``retry_config.py``) trades that
# clarity for marginal modularity; the file crossed 1000 lines in the HA
# fallback round and the trade-off still holds — keep centralized.
import json
import logging
import os
import re
from pathlib import Path
from typing import Annotated, Any, Callable, Dict, Literal, NamedTuple, Optional
from urllib.parse import urlparse

import yaml
from pydantic import (
    AliasChoices,
    BaseModel,
    Field,
    ConfigDict,
    HttpUrl,
    PrivateAttr,
    SecretStr,
    TypeAdapter,
    ValidationError,
    model_validator,
    field_validator,
)
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

#: THE PYDANTIC BOOL ORACLE — the model is what parses a bool, so the
#: config layer's bool resolution MUST use the model's own coercion (the
#: same parsing pydantic-settings applies to an env var). Used by
#: :func:`_parse_live_views_bool`; module-level so the adapter is built
#: once.
_BOOL_ADAPTER: TypeAdapter = TypeAdapter(bool)

# Single source of truth for the non-status transient-channel pattern
# defaults (no import cycle: llm_error_classifier only imports
# .response_validation / httpx / openai / langchain_core). QueueConfig
# field defaults DERIVE from this bundle — never a second copy.
from .llm_error_classifier import (
    DEFAULT_TRANSIENT_CHANNEL_PATTERNS,
    DEFAULT_USAGE_LIMIT_PATTERNS,
)

from .constants import (
    CHAT_WORKER_POOL_SIZE,
    CHECKPOINT_POOL_MAX_SIZE_DEFAULT,
    CHECKPOINT_POOL_TIMEOUT_S_DEFAULT,
    CHECKPOINT_TTL_HOURS,
    CHECKPOINT_CLEANUP_INTERVAL_HOURS,
    CHECKPOINT_MAX_PER_THREAD_FLOOR,
    DB_OFFLOAD_DRAIN_BOUND_S,
    DB_OFFLOAD_MAX_WORKERS_DEFAULT,
    DISK_WATCHDOG_BACKOFF_BASE_S,
    DISK_WATCHDOG_BACKOFF_CAP_S,
    DISK_WATCHDOG_CAUTION_BYTES,
    DISK_WATCHDOG_CAP_RATIO,
    DISK_WATCHDOG_CRITICAL_SUSTAIN_S,
    DISK_WATCHDOG_MIN_SPACING_S,
    DISK_WATCHDOG_MOUNT,
    DISK_WATCHDOG_NOOP_THRESHOLD_BYTES,
    DISK_WATCHDOG_OWNER_NOTICE_ENABLED,
    DISK_WATCHDOG_OWNER_SIZE_FLOOR_BYTES,
    DISK_WATCHDOG_DELETED_OPEN_ALERT_BYTES,
    DISK_WATCHDOG_STAGE_TREE_REPO,
    DISK_WATCHDOG_RELAY_RATIO,
    DISK_WATCHDOG_SAMPLE_INTERVAL_S,
    DISK_WATCHDOG_SUSTAIN_S,
    ENSEMBLE_KV_AMBIENT_SYSTEM_DEFAULT_ENABLED,
    ENSEMBLE_VSCODE_WEBVIEW_CSP_FIX,
    MAX_INSTANCE_HISTORY,
    MAINTENANCE_CHECK_INTERVAL_MINUTES,
    MANAGER_POOL_SIZE_DEFAULT,
    REPORT_REPAIR_EXCLUDED_AGENTS,
    VACUUM_DEAD_TUP_MIN,
    VACUUM_DEAD_TUP_SCALE_FRACTION,
    VACUUM_ENABLED,
    VACUUM_INTERVAL_HOURS,
    WORKER_POOL_SIZE,
)

logger = logging.getLogger(__name__)


def substitute_env_vars(value: Any) -> Any:
    """Recursively substitute environment variables in value using ${VAR:-default} syntax."""
    if isinstance(value, str):
        # Pattern matches ${VAR_NAME:-default_value} or ${VAR_NAME}
        pattern = r'\$\{([^}:]+)(?::-([^}]*))?\}'

        def replace_var(match: re.Match) -> str:
            var_name = match.group(1)
            default_value = match.group(2) if match.group(2) is not None else ""
            env_value = os.environ.get(var_name)
            return env_value if env_value is not None else default_value

        return re.sub(pattern, replace_var, value)
    elif isinstance(value, dict):
        return {k: substitute_env_vars(v) for k, v in value.items()}
    elif isinstance(value, list):
        return [substitute_env_vars(item) for item in value]
    return value


# ── the ephemeral-split kill-switch (Phase 2 T2.6 — design.md §9) ───────────
#
# ``ENSEMBLE_EPHEMERAL_REDIRECT`` — read ONCE at boot from the PROCESS env
# (the bash tool-call ``env`` overlay is NOT a channel; the
# ``ENSEMBLE_FENCED_TEST_CONTEXT`` ambient-only precedent).  Q1 NO-STRIP
# (leader ruling, review cycle 2): the RAW value is compared for EXACT
# equality with the two-character string ``"0"`` — no strip, no trim, no
# coercion, no prefix match, no truthiness, no numeric parsing.
#
#   absent | exactly "1"  ⇒ all arms ON, one INFO startup line
#   exactly "0"           ⇒ router OFF, reconciler OFF, tripwire
#                           TRIGGER-ONLY (2b), gate STILL ENFORCING and
#                           LOUDER; startup ERROR naming
#                           "redirect=off, operator acknowledgement,
#                           gate=enforcing"; health field "off"
#   EVERYTHING ELSE       ⇒ garbage ⇒ all arms ON + startup ERROR naming
#                           the literal (never silently parsed)
#
# No runtime break-glass exists (leader L2): the value is read once per
# process at startup and no settings surface exposes it.

EPHEMERAL_REDIRECT_ENV_VAR = "ENSEMBLE_EPHEMERAL_REDIRECT"
EPHEMERAL_REDIRECT_OFF_PHRASE = (
    "redirect=off, operator acknowledgement, gate=enforcing"
)


class EphemeralRedirectBootState(NamedTuple):
    """The boot-time kill-switch verdict (captured ONCE per process)."""

    raw: Optional[str]  # the RAW literal (None = absent)
    enabled: bool  # the router + reconciler arm (True unless exactly "0")
    garbage: bool  # True for a non-recognized literal (ON + ERROR)
    health: str  # "off" | "on" — the health-surface field value


def classify_ephemeral_redirect_value(raw: Optional[str]) -> EphemeralRedirectBootState:
    """The NO-STRIP parsing table (exact match, no coercion of any kind)."""
    if raw is None:
        return EphemeralRedirectBootState(
            raw=None, enabled=True, garbage=False, health="on"
        )
    if raw == "0":  # EXACT two-character match — " 0" is NOT "0"
        return EphemeralRedirectBootState(
            raw=raw, enabled=False, garbage=False, health="off"
        )
    if raw == "1":  # EXACT recognized-ON literal
        return EphemeralRedirectBootState(
            raw=raw, enabled=True, garbage=False, health="on"
        )
    # Garbage: " 0", "0.0", "false", "off", "", "00", "yes", ... ⇒ ON + ERROR
    return EphemeralRedirectBootState(raw=raw, enabled=True, garbage=True, health="on")


def _log_ephemeral_redirect_boot(state: EphemeralRedirectBootState) -> None:
    """The ONE startup line (INFO when clean; ERROR when off or garbage)."""
    if state.garbage:
        logger.error(
            "ephemeral redirect: UNRECOGNIZED %s=%r — garbage is treated as "
            "ON (all arms on); fix the value to absent, \"1\" or exactly "
            "\"0\"",
            EPHEMERAL_REDIRECT_ENV_VAR, state.raw,
        )
    elif not state.enabled:
        logger.error(
            "ephemeral redirect: %s=%r — %s",
            EPHEMERAL_REDIRECT_ENV_VAR, state.raw, EPHEMERAL_REDIRECT_OFF_PHRASE,
        )
    else:
        logger.info(
            "ephemeral redirect: ON (%s absent or \"1\") — router+reconciler "
            "armed, leak gate enforcing",
            EPHEMERAL_REDIRECT_ENV_VAR,
        )


_EPHEMERAL_REDIRECT_BOOT_STATE: Optional[EphemeralRedirectBootState] = None


def ephemeral_redirect_boot_state() -> EphemeralRedirectBootState:
    """Read-once accessor: the first call captures the PROCESS env value
    (this is the boot read; later env changes do NOT take effect)."""
    global _EPHEMERAL_REDIRECT_BOOT_STATE
    if _EPHEMERAL_REDIRECT_BOOT_STATE is None:
        _EPHEMERAL_REDIRECT_BOOT_STATE = classify_ephemeral_redirect_value(
            os.environ.get(EPHEMERAL_REDIRECT_ENV_VAR)
        )
        _log_ephemeral_redirect_boot(_EPHEMERAL_REDIRECT_BOOT_STATE)
    return _EPHEMERAL_REDIRECT_BOOT_STATE


def ephemeral_redirect_enabled() -> bool:
    """The router/reconciler arm: True unless the boot value was exactly "0"."""
    return ephemeral_redirect_boot_state().enabled


def ephemeral_redirect_health() -> str:
    """The health-surface field: ``ephemeral_redirect`` ∈ {"on", "off"}."""
    return ephemeral_redirect_boot_state().health


def _parse_csv_or_json_list(value: Any) -> Any:
    """Parse a comma-separated string or JSON-array string into a list[str].

    Accepts:
      - ``"gpt-4,gpt-4o"`` → ``["gpt-4", "gpt-4o"]`` (CSV)
      - ``'["gpt-4","gpt-4o"]'`` → ``["gpt-4", "gpt-4o"]`` (JSON array)
      - ``["gpt-4", " gpt-4o "]`` → ``["gpt-4", "gpt-4o"]`` (list — each
        entry stripped; falsy/whitespace-only entries filtered)
      - ``""`` or whitespace → ``[]``
      - ``"[oops"`` (malformed JSON) → falls through to CSV split

    Regression note: list inputs were previously returned unchanged, so a
    YAML entry like ``"gpt-4 "`` (trailing space) would be stored verbatim
    and never match a stripped candidate ``"gpt-4"`` — silently rejecting
    valid models. Fix 3 strips each list entry.
    """
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return []
        if stripped.startswith("[") and stripped.endswith("]"):
            try:
                parsed = json.loads(stripped)
                if isinstance(parsed, list):
                    return [str(i).strip() for i in parsed if str(i).strip()]
            except json.JSONDecodeError:
                pass
        return [i.strip() for i in stripped.split(",") if i.strip()]
    if isinstance(value, list):
        # List inputs come from YAML/JSON parsed structures — strip each
        # entry to align with the string-input path so trailing/leading
        # whitespace doesn't cause silent model-rejection mismatches.
        return [str(item).strip() for item in value if str(item).strip()]
    return value


# M5 — single source of truth for the documented default of
# ``llm.spawn_intelligence_tier_high_model``. Declared here (BEFORE
# ``LLMConfig``) so the ``Field(default=...)`` at :425 can reference
# it directly without a NameError at class-construction time.
# Consumed by:
#   (a) the Pydantic ``Field(default=...)`` at :425 (this module),
#   (b) ``_resolve_intelligence_tier_high_model`` at the ~:2340
#       zone (returns it as the empty=unset normalization target),
#   (c) the tool layer's
#       ``getattr(..., default=_SPAWN_INTELLIGENCE_TIER_HIGH_DEFAULT)``
#       fallback at ``daemon/tools/instance.py`` (Feature #1
#       resolver block — imports from this module). The "~:2340
#       zone" M5 cross-ref comment is retained below the second
#       occurrence; this early declaration is the load-bearing one.
_SPAWN_INTELLIGENCE_TIER_HIGH_DEFAULT: str = "agentic"


class LLMConfig(BaseSettings):
    """LLM configuration settings."""

    model_config = SettingsConfigDict(env_prefix="OPENAI_")

    base_url: str = Field(default="https://api.openai.com/v1")
    # Optional HA fallback endpoint — same proxy backend in another datacenter.
    # Same API key / model names / API surface, just a different physical
    # endpoint. When unset (None), the system uses ONLY ``base_url`` and the
    # retry classifier behaves exactly as before (no failover). When set,
    # transient / timeout / IndexError failures on the primary trigger a
    # one-shot swap to this URL within the same invoke cycle. The swap is
    # sticky-on-success: after a cycle fails over and succeeds on backup,
    # the client stays on backup (both endpoints serve the same backend, so
    # lingering is harmless); the controller returns to primary after the
    # NEXT invoke's first attempt completes, regardless of whether that
    # attempt succeeds or fails on backup (see ``FailoverController``
    # docstring — "Sticky-on-success" — for the rationale). Wired via
    # OPENAI_BASE_URL_BACKUP (env_prefix="OPENAI_").
    base_url_backup: str | None = Field(
        default=None,
        description=(
            "Optional HA fallback base URL. When set, transient / timeout / "
            "IndexError failures on the primary trigger a swap to this URL "
            "within the same invoke cycle. Sticky-on-success: the client "
            "remains on backup after a successful failover; the controller "
            "returns to primary after the next invoke's first attempt "
            "completes, regardless of outcome (success or failure on "
            "backup). None = primary-only (zero behavior change)."
        ),
    )
    api_key: str = Field(default="")
    model: str = Field(default="gpt-4")
    model_title: str | None = Field(default="title", description="Model for title generation (defaults to the 'title' alias; falls back to model if cleared)")
    model_keywords: str | None = Field(
        default=None,
        description=(
            "Model for keyword extraction from outgoing prompts "
            "(falls back to model). Set to 'quick' to mirror the explorer agent's "
            "llm_model for cost/speed."
        ),
    )
    # Agent group chat P2 (D-S3 tier 2): the purpose-bound QUICK model for
    # inline team-member name generation. Same pattern as ``model_title`` /
    # ``model_keywords``: a purpose-bound field that NEVER consults
    # ``allowed_models`` (config.py allowlist SCOPE note above — purpose-bound
    # consumers bypass it). Falls back to ``model`` (the global default) when
    # unset, exactly like the title lane's cleared-field fallback. The call
    # itself is sync-bounded (ROOM_NAME_MODEL_TIMEOUT_S = 3.0) and its FAILURE
    # never blocks spawn (tier-3 deterministic fallback) — see
    # ``daemon/services/room_naming.py``.
    model_quick: str | None = Field(
        default="quick",
        description=(
            "Model for quick inline generation lanes (group-chat member-name "
            "generation, D-S3 tier 2; defaults to the 'quick' alias; "
            "falls back to model if cleared). Purpose-bound: "
            "never consulted against allowed_models. Override via "
            "OPENAI_MODEL_QUICK."
        ),
    )
    model_vision: str | None = Field(default=None, description="Model for vision/image processing (e.g., gpt-4o)")
    temperature: float = Field(default=0.7)
    request_timeout: int = Field(default=610, description="Request timeout in seconds (default: 11 minutes)")

    # LLM stream-liveness watchdog threshold (llm-stream-stall-hardening
    # L2). When a streaming (SSE) LLM response delivers no bytes —
    # content OR heartbeat keep-alive — for longer than this many
    # wall-clock seconds, the watchdog force-aborts the blocked read
    # (transport shutdown) and the forced abort rides the existing
    # timeout retry budget via StreamStalledError (an
    # httpx.ReadTimeout subclass). Healthy streams always carry bytes
    # within ~one heartbeat interval (~5.0s on both prod proxies,
    # 2026-09-15 probe; max legit inter-batch gap ~3.9s), so
    # 45s (~9x cadence) discriminates a dead transport without
    # false-aborting long thinking pauses. ALWAYS-ON — this is a
    # tuning-only knob (repo fix/flag policy: no disable value; the
    # ge=10 floor keeps the value honest). Override via
    # OPENAI_STREAM_STALL_THRESHOLD_SECONDS.
    stream_stall_threshold_seconds: int = Field(
        default=45,
        ge=10,
        description=(
            "Seconds of SSE byte-silence (wall clock) before the stream "
            "watchdog force-aborts the stalled response. Floor 10s; "
            "default 45s. Probe-evidenced 2026-09-15 (round 2): both "
            "proxies heartbeat at ~5.0s cadence (max observed 5.8s), "
            "max legitimate inter-content gap 3.9s — 45s ≈ 9x the "
            "measured cadence, kept as default."
        ),
    )

    # Models for which reasoning_content echo is DISABLED: reasoning_content
    # from a previous turn is echoed back in subsequent assistant messages
    # for every model EXCEPT those whose name case-insensitively
    # substring-matches an entry here. Default: empty (all models echo).
    # Override via OPENAI_REASONING_ECHO_DISABLED_MODELS env var, e.g.
    #   OPENAI_REASONING_ECHO_DISABLED_MODELS="gpt-4o,claude"
    # The NoDecode annotation prevents pydantic-settings from auto-JSON-decoding
    # the env value, so our field_validator can handle comma-separated input.
    reasoning_echo_disabled_models: Annotated[list[str], NoDecode] = Field(
        default_factory=list,
        description=(
            "Model name patterns (case-insensitive substring match) for which "
            "reasoning_content echo is disabled. All other models echo "
            "reasoning_content back in multi-turn conversations. "
            "Default: [] (all models echo)."
        ),
    )

    # Stream the chat-completion response on the wire (Cloudflare 524 fix).
    # When True, every LangChain ``ChatOpenAI`` constructed through
    # ``daemon.graph.clean_llm_config`` sends ``stream: True`` to the
    # OpenAI-compatible backend, so chunked bytes flow back through the
    # Cloudflare proxy before its ~125s anycast read timeout can kill the
    # connection with zero response. LangChain's ``invoke()`` aggregates
    # the chunks back into the same ``AIMessage`` (content / tool_calls /
    # usage / reasoning_content all preserved), so callers see identical
    # final results. Default ON; operators can flip to False for debugging
    # or for backends that mis-handle streaming. Raw-SDK chat sites in
    # ``daemon/services/skill_{search,evolution}_service.py`` are NOT yet
    # wired for streaming (deferred — see commit message); they continue to
    # send non-streaming POSTs regardless of this flag. Embedding calls are
    # never streamed (the embeddings endpoint has no streaming surface).
    # Override via OPENAI_STREAMING env var. Precedent for the
    # OPENAI_REASONING_ECHO_DISABLED_MODELS denylist-style config chain.
    streaming: bool = Field(
        default=True,
        description=(
            "Send chat completions with stream: True on the wire so the "
            "connection survives Cloudflare's ~125s anycast proxy read "
            "timeout. LangChain invoke() aggregates chunks into the same "
            "AIMessage; callers see identical results. Default True."
        ),
    )

    @field_validator("streaming", mode="before")
    @classmethod
    def _coerce_streaming_empty_to_default(cls, value: Any) -> Any:
        """Coerce empty-string / YAML-null ``streaming`` to the default (True).

        Precedent: ``base_url_backup`` empty-guard at
        ``_coerce_base_url_backup_empty_to_none`` and the
        ``reasoning_echo_disabled_models`` empty-guard in
        ``_parse_reasoning_echo_disabled_models`` (both coerce ``""`` /
        whitespace to a sensible default instead of crashing pydantic
        bool parsing).

        ``OPENAI_STREAMING=""`` survives the ``${OPENAI_STREAMING:-true}``
        shell interpolation in some operator ``.env`` files (where an
        empty value pastes through without a substitution), and YAML
        files may carry a bare ``streaming:`` (None) when the operator
        deletes the value but leaves the key. Pydantic-settings raises
        ``ValidationError`` on bool parsing of an empty string and a
        missing-YAML-key default is None — both crash daemon boot.

        Rules:

        - ``""`` / whitespace → ``True`` (default)
        - ``None`` (YAML null) → ``True`` (default)
        - ``True`` / ``False`` → pass through unchanged
        - ``"true"`` / ``"false"`` / ``"1"`` / ``"0"`` → pydantic handles
          (delegated to bool coercion after our guard)
        """
        if value is None:
            return True
        if isinstance(value, str) and not value.strip():
            return True
        return value

    # Outbound proxy-buffering header opt-out. When True (default), every
    # LLM chat-completion request that carries the proxy identity headers
    # (``x-proxy-app`` / ``x-proxy-interleaved-thinking`` — the inline
    # ``default_headers`` sites in graph.py, compaction.py,
    # title_generation.py, keyword_extraction.py, and child_reports.py×2)
    # ALSO sends ``X-LLMProxy-Buffer-Response: true`` asking the proxy to
    # buffer the response. Set OPENAI_BUFFER_RESPONSE_HEADER=false to omit
    # the header entirely — the key is ABSENT, never sent as the literal
    # string "false" (a present-but-false header may be misread by the
    # proxy).
    # Override via OPENAI_BUFFER_RESPONSE_HEADER env var. Mirrors the
    # ``streaming`` flag directly above.
    buffer_response_header: bool = Field(
        default=True,
        description=(
            "Send the X-LLMProxy-Buffer-Response: true request header on "
            "every chat-completion request that carries the proxy identity "
            "headers, so the proxy buffers the response. Default True; set "
            "OPENAI_BUFFER_RESPONSE_HEADER=false to omit the header "
            "entirely (never sent as 'false')."
        ),
    )

    @field_validator("buffer_response_header", mode="before")
    @classmethod
    def _coerce_buffer_response_header_empty_to_default(cls, value: Any) -> Any:
        """Coerce empty-string / YAML-null to the default (True).

        Mirrors ``_coerce_streaming_empty_to_default`` above: an empty
        ``OPENAI_BUFFER_RESPONSE_HEADER=""`` pasting through the
        ``${OPENAI_BUFFER_RESPONSE_HEADER:-true}`` interpolation or a bare
        YAML ``buffer_response_header:`` (None) would otherwise crash
        daemon boot on pydantic bool parsing.
        """
        if value is None:
            return True
        if isinstance(value, str) and not value.strip():
            return True
        return value

    # Outbound LLM request-body gzip compression (opt-in). When True, the
    # LLM HTTP clients constructed by ``daemon.graph.clean_llm_config``
    # AND the raw-SDK ``_do_chat_call`` / ``_do_embed_call`` helpers in
    # ``daemon/services/{skill_search,skill_evolution,skill_embedding}_service``
    # use an httpx transport that gzip-compresses the request body and
    # stamps ``Content-Encoding: gzip`` (Content-Length auto-corrected to
    # the compressed size). Default DISABLED — when False the code path
    # runs byte-identical to pre-feature (no custom transport attached,
    # no headers injected). Response handling is completely untouched
    # (we never accept-encoding or accept gzip on the response side).
    #
    # The proxy must support request-body gzip for this to do anything
    # useful. The flag only adds the wire-level encoding; operators
    # enable it via ``OPENAI_REQUEST_GZIP=true`` to shrink outbound
    # payloads (text-heavy chat-completion bodies typically shrink 5-10x
    # with gzip). Empty / YAML-null coerces to the default (False) so an
    # ``OPENAI_REQUEST_GZIP=""`` paste-through or a bare YAML
    # ``request_gzip:`` key doesn't crash daemon boot on pydantic bool
    # parsing — same shape as the streaming / buffer-response-header
    # coercion pattern above.
    request_gzip: bool = Field(
        default=False,
        description=(
            "Outbound gzip compression of LLM HTTP request bodies. When "
            "True, request bodies are gzip-compressed on the wire and a "
            "Content-Encoding: gzip header is stamped (Content-Length "
            "auto-corrected). Default False (zero behavior change, "
            "pure passthrough). Override via OPENAI_REQUEST_GZIP env "
            "var."
        ),
    )

    @field_validator("request_gzip", mode="before")
    @classmethod
    def _coerce_request_gzip_empty_to_default(cls, value: Any) -> Any:
        """Coerce empty-string / YAML-null to the default (False).

        Mirrors ``_coerce_streaming_empty_to_default`` /
        ``_coerce_buffer_response_header_empty_to_default`` above: an
        empty ``OPENAI_REQUEST_GZIP=""`` pasting through the
        ``${OPENAI_REQUEST_GZIP:-false}`` interpolation or a bare YAML
        ``request_gzip:`` (None) would otherwise crash daemon boot on
        pydantic bool parsing.
        """
        if value is None:
            return False
        if isinstance(value, str) and not value.strip():
            return False
        return value

    @field_validator("reasoning_echo_disabled_models", mode="before")
    @classmethod
    def _parse_reasoning_echo_disabled_models(cls, value: Any) -> Any:
        """Accept comma-separated strings (and JSON arrays) from env / YAML.

        Delegates to ``_parse_csv_or_json_list`` for the shared parsing logic.
        The ``NoDecode`` annotation prevents pydantic-settings from
        auto-parsing env values, so we handle both forms here:
          - ``"gpt-4o,claude"`` → ``["gpt-4o", "claude"]``
          - ``'["gpt-4o","claude"]'`` → ``["gpt-4o", "claude"]``
          - ``["gpt-4o", "claude"]`` → unchanged (passthrough)
          - ``""`` or whitespace → ``[]``

        Env format example::

            OPENAI_REASONING_ECHO_DISABLED_MODELS="gpt-4o,claude"
        """
        return _parse_csv_or_json_list(value)

    @field_validator("base_url_backup", mode="before")
    @classmethod
    def _coerce_base_url_backup_empty_to_none(cls, value: Any) -> Any:
        """Normalize and validate ``base_url_backup`` input.

        Two rules:

        1. Coerce an empty-string ``base_url_backup`` to ``None``.
           ``config.yaml`` uses the substitution pattern
           ``base_url_backup: ${OPENAI_BASE_URL_BACKUP:-}`` which yields an
           empty string when the env var is unset. Pydantic-settings would
           otherwise store ``""`` as a valid ``str`` and the failover logic
           in :mod:`daemon.llm_error_classifier` would mistake it for a
           configured backup. Convert any whitespace-only value to ``None``
           so the "no backup configured" branch is taken (zero behavior
           change from the pre-HA system).

        2. Reject non-string values (YAML ``true`` / ``false`` / numbers).
           Pydantic's core ``str | None`` validation would reject them
           anyway, but raising HERE with a targeted message makes the
           operator's mistake legible: YAML booleans are the realistic
           footgun (``base_url_backup: true`` — the author meant to enable
           it, but there is no "enabled" boolean; the value IS the URL, and
           a bare ``true`` would otherwise be coerced by the env-var path
           into the literal string ``"true"`` — truthy enough to pass
           ``FailoverController.is_configured`` and point HTTP at an
           unresolvable host).
        """
        if value is None:
            return None
        if isinstance(value, str):
            return None if not value.strip() else value
        raise ValueError(
            f"base_url_backup must be a URL string or null/empty "
            f"(got {type(value).__name__}: {value!r}). There is no boolean "
            f"form — unset or empty means 'no backup', a URL string enables "
            f"the backup endpoint."
        )

    # Models allowed as instance model overrides at spawn time. Exact match
    # (case-insensitive) is performed against the override model name;
    # a match against ANY entry is sufficient. Empty list = all models
    # allowed (no restriction).
    #
    # SCOPE — this allowlist is consulted ONLY by the four spawn-time
    # selection flows: (1) `spawn model=` parameter override, (2) the
    # weighted `llm_models` pool filter on worker/coder, (3) the
    # `spawn_councilor` model-name validation, and (4) the
    # session-restore re-validation on a resumed checkpoint. Purpose-bound
    # models — ``model_title``, ``model_keywords`` (when set to a fixed
    # value like ``"quick"``), ``model_vision``, the compaction model,
    # the skill evolution model, and the purpose-bound consumer default
    # ``IMAGE_GEN_MODEL`` (default ``"img-gen"``,
    # ``daemon/tools/image_gen.py``) — NEVER consult this list; configure
    # them independently via their own env vars / YAML keys. The
    # purpose-id literals (``img-gen``, ``decision``) DO appear in the
    # shipped default below for spawn-time ``llm_model="img-gen"`` /
    # ``llm_model="decision"`` override consistency (mirrors how
    # ``vision`` is in the default for designer-agent vision-guard
    # compatibility).
    #
    # Override via the env-var pair ``OPENAI_SELECTABLE_MODELS`` (primary)
    # / ``OPENAI_ALLOWED_MODELS`` (legacy alias). Precedence and the
    # one-shot deprecation warning are wired in ``load_config`` (see
    # ``_resolve_allowed_models`` / ``warn_deprecated_allowed_models_env``)
    # — this field is never auto-mapped by pydantic-settings' env
    # mechanism because it has to honor both names with explicit ordering.
    # Example:
    #   OPENAI_SELECTABLE_MODELS="gpt-4,gpt-4o"
    # The NoDecode annotation prevents pydantic-settings from auto-JSON-decoding
    # the value, so our field_validator can handle comma-separated input.
    #
    # Shipped default (sel-default-20260927 + purpose-model-defaults
    # 2026-10-17; 2026-11-23 dropped the duplicate coding-family alias
    # — moved inside the proxy group feature): ``("agentic", "coding",
    # "vision", "img-gen", "decision")`` — see ``_ALLOWED_MODELS_DEFAULT`` and the
    # YAML interpolation literal at ``config.yaml:87``. ``vision`` is in
    # the default so the designer-agent vision-guard resolves
    # daemon-wide without forcing every deployment to add it to
    # ``OPENAI_SELECTABLE_MODELS`` explicitly. ``img-gen`` joins as the
    # default purpose-id for the image-generation tool
    # (``daemon/tools/image_gen.py::IMAGE_GEN_DEFAULT_MODEL``);
    # ``decision`` is reserved for the decision-purpose consumer
    # family. When neither env var is set, ``load_config`` emits a
    # one-shot WARNING naming the default (see
    # ``warn_default_allowed_models_applied``). The
    # drift-detector pin test
    # (``TestDefaultConsistencyPin.test_yaml_literal_matches_constant``)
    # keeps the two homes of the default aligned.
    allowed_models: Annotated[list[str], NoDecode] = Field(
        default_factory=list,
        description=(
            "Allowed model names (case-insensitive exact match) for instance "
            "model overrides at spawn time. Empty list = all models allowed "
            "(no restriction). Scoped to the four spawn-time selection flows "
            "(spawn model= override, weighted llm_models pool filter, "
            "spawn_councilor validation, session-restore re-validation); "
            "purpose-bound models (model_title, model_keywords when set to "
            "a fixed value, model_quick, model_vision, compaction, "
            "skill_evolution) are "
            "unaffected. Resolved from OPENAI_SELECTABLE_MODELS with "
            "OPENAI_ALLOWED_MODELS as a legacy alias (warn-once when the "
            "legacy name is the effective source). Default: ``(\"agentic\", "
            "\"coding\", \"vision\", \"img-gen\", \"decision\")`` "
            "— single source of truth is ``_ALLOWED_MODELS_DEFAULT``; "
            "YAML inlines the same list at the interpolation site; tests "
            "pin the equality."
        ),
    )

    # Feature #1 (spawn-time intelligence override). The configured
    # high-tier model name that ``spawn_instance(model_tier="high")``
    # resolves to. Resolved at boot by ``load_config`` from the
    # ``SPAWN_INTELLIGENCE_TIER_HIGH_MODEL`` env var (single env read
    # at boot — A6 hard rule; per-spawn reads FORBIDDEN to avoid
    # split-brain with the ``allowed_models`` boot snapshot). Default
    # ``"agentic"`` (mirrors the first element of
    # ``_ALLOWED_MODELS_DEFAULT``). The tool layer reads this via
    # ``manager.config.llm.spawn_intelligence_tier_high_model``; no
    # per-spawn ``os.environ`` access. If the resolved value is NOT in
    # ``allowed_models``, ``load_config`` emits a one-shot WARNING and
    # every ``model_tier="high"`` call raises loud until the env is
    # re-pointed and the daemon restarted.
    spawn_intelligence_tier_high_model: str = Field(
        default=_SPAWN_INTELLIGENCE_TIER_HIGH_DEFAULT,
        # M5 — this default MUST stay in lockstep with
        # ``_SPAWN_INTELLIGENCE_TIER_HIGH_DEFAULT`` (the single
        # source defined at daemon/config.py:~2340). The tool layer
        # at ``daemon/tools/instance.py`` (Feature #1 resolver
        # block) imports the same constant for its ``getattr``
        # fallback; ``_resolve_intelligence_tier_high_model``
        # (helper at daemon/config.py:2340-zone) returns it as the
        # empty=unset normalization target. Do not re-declare the
        # literal here.
        description=(
            "Boot-snapshot of the high-tier model that "
            "spawn_instance(model_tier='high') resolves to. Read once "
            "from SPAWN_INTELLIGENCE_TIER_HIGH_MODEL env at "
            "load_config; default 'agentic'."
        ),
    )

    @field_validator("allowed_models", mode="before")
    @classmethod
    def _parse_allowed_models(cls, value: Any) -> Any:
        """Accept comma-separated strings (and JSON arrays) from env / YAML.

        Delegates to ``_parse_csv_or_json_list`` for the shared parsing logic.
        The ``NoDecode`` annotation prevents pydantic-settings from
        auto-parsing env values, so we handle both forms here:
          - ``"gpt-4,gpt-4o"`` → ``["gpt-4", "gpt-4o"]``
          - ``'["gpt-4", "gpt-4o"]'`` → ``["gpt-4", "gpt-4o"]``
          - ``["gpt-4", "gpt-4o"]`` → unchanged (passthrough)
          - ``""`` or whitespace → ``[]``
        """
        return _parse_csv_or_json_list(value)

    @model_validator(mode="after")
    def set_title_model_fallback(self) -> "LLMConfig":
        """Ensure model_title, model_keywords and model_quick fall
        back to model if not set or empty."""
        if not self.model_title:  # Handles None and empty string
            self.model_title = self.model
        if not self.model_keywords:  # Handles None and empty string
            self.model_keywords = self.model
        if not self.model_quick:  # Handles None and empty string
            self.model_quick = self.model
        return self


class DaemonConfig(BaseSettings):
    """Daemon server configuration settings."""

    model_config = SettingsConfigDict(env_prefix="DAEMON_")

    host: str = Field(default="0.0.0.0")
    port: int = Field(default=8079)
    graceful_shutdown_timeout_seconds: int = Field(
        default=60,
        description=(
            "Uvicorn timeout_graceful_shutdown — SCOPE IS NARROWER THAN THE "
            "NAME SUGGESTS (uvicorn 0.41.0): it bounds ONLY "
            "_wait_tasks_to_complete(), i.e. the drain of in-flight "
            "connections/requests after SIGTERM. The FastAPI lifespan "
            "shutdown that follows (all 9 steps of manager.shutdown()) is "
            "NOT bounded by this value. The real hard bound on total "
            "shutdown time is the launcher's SIGKILL (launcher.sh "
            "CHILD_STOP_WAIT_S / scripts/stop-ensemble.sh WAIT_S, default "
            "70s = this value + 10s margin; stop-ensemble.sh reads "
            "DAEMON_GRACEFUL_SHUTDOWN_TIMEOUT_SECONDS from the staged "
            "INSTALL_DIR/.env to derive its budget — single source of "
            "truth). Per-step asyncio.wait_for budgets inside "
            "manager.shutdown() are deferred hardening (pre-Phase-3). "
            "Within its scope: increase to let long SSE streams and "
            "checkpoint flushes finish, decrease to restart faster."
        ),
    )
    bind_retry_max_wait_seconds: float = Field(
        default=30.0,
        description=(
            "Total budget (seconds) for the daemon-side BOUND bind-retry on "
            "the main listener port — how long the daemon waits out a "
            "transient EADDRINUSE before giving up and exiting 1 "
            "(daemon/services/bind_retry.py; the module owns the policy "
            "constants and the rationale — canonical arithmetic: the "
            "coupling note above BIND_RETRY_MAX_WAIT_CEILING_S). Default "
            "ON, and EQUAL TO the hard ceiling (30s): an operator request "
            "above the ceiling is CLAMPED with a loud warning. NOT sized "
            "to cover a wind-down: uvicorn closes the LISTEN socket FIRST "
            "in Server.shutdown() and the launcher is strictly sequential, "
            "so the daemon's own teardown never holds the port. The "
            "ceiling exists because the launcher's burst abort is "
            "reachable only while the failed child's uptime U stays <= 58s "
            "(6 crashes in the 600s window need 310 + 5U <= 600; U ~= "
            "boot-to-prebind + budget, and frozen-path boot-to-prebind "
            "measures ~18.3s worst-case). Set to 0 to fail fast on a busy "
            "port (the pre-fix behaviour). Values that REACH the module "
            "fail closed: a negative or malformed one is clamped to 0 "
            "(fail fast) with a warning; note the ENV path itself "
            "validates first and raises at boot on a non-numeric value. "
            "Env: DAEMON_BIND_RETRY_MAX_WAIT_SECONDS."
        ),
    )


class LimitsConfig(BaseSettings):
    """Instance and rate limits configuration."""

    model_config = SettingsConfigDict(env_prefix="LIMITS_")

    max_children_per_instance: int = Field(default=50)
    instance_timeout_minutes: int = Field(default=60)
    graph_recursion_limit: int = Field(default=100)
    llm_concurrency: int = Field(default=10, ge=1, description="Maximum concurrent LLM calls across all instances")
    # settings-worker-slots (D1): the two worker-pool sizes are ordinary
    # limits.* config resolved by the SAME 4-tier ladder as llm_concurrency
    # (DB > os.environ > yaml literal > default). The defaults are imported
    # FROM daemon.constants so the constant stays the single canonical
    # default-tier truth; env names fall out of ``env_prefix="LIMITS_"``:
    # ``LIMITS_WORKER_POOL_SIZE`` / ``LIMITS_CHAT_WORKER_POOL_SIZE``. The
    # manager resolves these once at boot via PoolOrchestrator.setup.
    worker_pool_size: int = Field(
        default=WORKER_POOL_SIZE,
        ge=1,
        description=(
            "Default-pool worker threads (boot-applied; DB/env/yaml resolve "
            "at boot via managed keys)"
        ),
    )
    chat_worker_pool_size: int = Field(
        default=CHAT_WORKER_POOL_SIZE,
        ge=1,
        description=(
            "Chat-lane worker threads (boot-applied; DB/env/yaml resolve "
            "at boot via managed keys)"
        ),
    )
    # records-capacity (2026-11-30): the POK per-project ACTIVE cap is an
    # ordinary limits.* config knob resolved by the SAME 4-tier ladder as
    # llm_concurrency (DB > os.environ > yaml literal > default), applied
    # onto this field at boot by the generic apply_db_settings_overrides
    # machinery. The default mirrors pok_service.POK_ACTIVE_CAP_PER_PROJECT
    # (the pack-pinned single definition site) — the two MUST stay in
    # lockstep; tests/test_settings_resolution.py pins the lockstep.
    # Env name falls out of ``env_prefix="LIMITS_"``:
    # ``LIMITS_POK_ACTIVE_CAP_PER_PROJECT``. Read once at factory/job
    # construction (create_pok_tools / POKLibrarianJob), so a change
    # requires a daemon restart.
    pok_active_cap_per_project: int = Field(
        default=2048,
        ge=1,
        description=(
            "POK per-project ACTIVE-entry admission cap — "
            "refuse-never-evict (boot-applied; DB/env/yaml resolve at "
            "boot via managed keys)"
        ),
    )
    # pok-store-tooling (2026-12-19): the POK per-FAMILY admission bound is
    # an ordinary limits.* config knob resolved by the SAME 4-tier ladder as
    # llm_concurrency (DB > os.environ > yaml literal > default), applied
    # onto this field at boot by the generic apply_db_settings_overrides
    # machinery. The default mirrors pok_service.POK_FAMILY_MAX (the
    # constructor fallback) as a LITERAL 6 — deliberately NOT an import
    # (daemon.config must not depend on the service layer) — the two MUST
    # stay in lockstep; tests/test_settings_resolution.py pins it.
    # Raised 4 → 6 on 2026-12-19 (front-door ruling, ADJ 1): the trio
    # (registry spec / this field / the service constant) moved together.
    # Env name falls out of ``env_prefix="LIMITS_"``: ``LIMITS_POK_FAMILY_MAX``.
    # Read once at factory/construction time (create_pok_tools /
    # pok_context / pok_ari_seam), so a change requires a daemon restart.
    pok_family_max: int = Field(
        default=6,
        ge=1,
        description=(
            "POK per-project FAMILY admission bound (boot-applied; "
            "DB/env/yaml resolve at boot via managed keys)"
        ),
    )
    # ── Checkpoint saver pool sizing (soak-gate-mcp-warmup, A4) ─────────
    # Two ordinary limits.* config knobs resolved by the SAME 4-tier ladder
    # as llm_concurrency (DB > os.environ > yaml literal > default). The
    # defaults are imported FROM daemon.constants so the constant stays the
    # single canonical default-tier truth; env names fall out of
    # ``env_prefix="LIMITS_"``: ``LIMITS_CHECKPOINT_POOL_MAX_SIZE`` /
    # ``LIMITS_CHECKPOINT_POOL_TIMEOUT_S``.
    #
    # Sizing arithmetic + the honesty note: see daemon/constants.py
    # (CHECKPOINT_POOL_MAX_SIZE_DEFAULT) — the single canonical home.
    checkpoint_pool_max_size: int = Field(
        default=CHECKPOINT_POOL_MAX_SIZE_DEFAULT,
        ge=5,
        le=20,
        description=(
            "psycopg checkpoint-saver pool max connections (boot-applied; "
            "DB/env/yaml resolve at boot via managed keys)"
        ),
    )
    checkpoint_pool_timeout_s: float = Field(
        default=CHECKPOINT_POOL_TIMEOUT_S_DEFAULT,
        gt=0,
        description=(
            "psycopg checkpoint-saver pool acquisition timeout in seconds "
            "(bounds the ghost-waiter lifetime an abandoned readiness "
            "probe leaves behind)"
        ),
    )

    # ── DB offload seam (wi-3f5bea95 / Phase 1) ─────────────────────
    db_offload_max_workers: int = Field(
        default=DB_OFFLOAD_MAX_WORKERS_DEFAULT,
        ge=1,
        description=(
            "Dedicated db-offload executor workers (boot-applied; "
            "DB/env/yaml resolve at boot via managed keys)"
        ),
    )
    db_offload_drain_bound_s: float = Field(
        default=DB_OFFLOAD_DRAIN_BOUND_S,
        gt=0,
        description=(
            "Bounded drain for the db-offload executor at shutdown "
            "(seconds)"
        ),
    )
    db_offload_wait_warn_sum: int | None = Field(
        default=None,
        description=(
            "Alarm threshold for waiters+in-flight on the db-offload "
            "gate; None resolves to workers+2 at configure() time"
        ),
    )

    # ── Manager engine pool sizing (devops incident fix item #7) ────────
    # One ordinary limits.* config knob resolved by the SAME 4-tier ladder
    # as checkpoint_pool_max_size (DB > os.environ > yaml literal >
    # default). The default is imported FROM daemon.constants so the
    # constant stays the single canonical default-tier truth; the env
    # name falls out of ``env_prefix="LIMITS_"``:
    # ``LIMITS_MANAGER_POOL_SIZE``.
    #
    # FAIL-LOUD bounds — floor 15 == the default and ceiling 30 are
    # validation-rejects, NOT clamps: a below-15 value reaching this
    # Field raises ValidationError (load crashes); an above-30 value
    # likewise. On the production boot path the shipped yaml literal
    # shadows the pydantic env tier and the settings resolver rejects
    # an out-of-range tier with a WARNING instead (lower tier active).
    # Budget rationale: see daemon/constants.py
    # (MANAGER_POOL_SIZE_DEFAULT) — the single canonical home.
    manager_pool_size: int = Field(
        default=MANAGER_POOL_SIZE_DEFAULT,
        ge=15,
        le=30,
        description=(
            "SQLAlchemy manager-engine pool_size — the PG engine every "
            "repository shares (boot-applied; DB/env/yaml resolve at "
            "boot via the managed key limits.manager_pool_size). "
            "Fail-loud bounds [15, 30] = [floor==default, ceiling]: "
            "out-of-range values are rejected, never clamped."
        ),
    )

    # ── O3 instance-graph cache bounding (resource-cost-control, 2026-10-18) ──
    # BOTH keys are MANAGED daemon settings (db-backed-settings registry,
    # ``daemon/services/settings_service.py``). Resolution ladder
    # (highest tier wins; the daemon re-resolves at every boot):
    #   1. DB override  (app_settings row — set from the settings API)
    #   2. env var      LIMITS_INSTANCE_CACHE_TTL_HOURS /
    #                   LIMITS_INSTANCE_CACHE_MAX_ENTRIES
    #   3. this yaml literal (tier 3 — kept; edit here still works)
    #   4. built-in default (ttl 6h, max 64)
    # The pydantic fields below are the tier-3/4 carriers that the boot
    # apply mutates IN PLACE (``apply_db_settings_overrides``), so the
    # manager reads EFFECTIVE values off ``config.limits`` at __init__.
    # Restart-required — the cache is sized once at manager construction.
    #
    # ``instance_cache_ttl_hours`` bounds how long a NON-ACTIVE
    # (terminal / paused) instance's compiled graph stays in the RAM
    # cache after its last DB ``updated_at`` (paused_at for PAUSED) —
    # the existing TTL-sweep semantics, default NARROWED 24h → 6h.
    # ``instance_cache_max_entries`` is an LRU cap over the cache;
    # active (non-terminal) entries are NEVER evicted and recency is
    # last graph ACCESS/reuse, not creation.
    instance_cache_ttl_hours: int = Field(
        default=6,
        ge=0,
        description=(
            "Post-terminal TTL (hours) for the in-memory instance-graph "
            "cache. Non-active cached graphs older than this are released "
            "on the periodic sweep. Env LIMITS_INSTANCE_CACHE_TTL_HOURS."
        ),
    )
    instance_cache_max_entries: int = Field(
        default=64,
        ge=1,
        description=(
            "LRU max-entries cap for the in-memory instance-graph cache. "
            "Beyond the cap the least-recently-used NON-ACTIVE entries are "
            "evicted (active instances are never evicted). Env "
            "LIMITS_INSTANCE_CACHE_MAX_ENTRIES."
        ),
    )

    # ── O2 chromium render concurrency (resource-cost-control) ──────────
    # MANAGED daemon setting (db-backed-settings registry,
    # ``daemon/services/settings_service.py``) driving the process-wide
    # chromium render gate in ``daemon/tools/chart_tools.py``. Resolution
    # ladder (highest wins; re-resolved at every boot):
    #   1. DB override (app_settings row — set from the settings API)
    #   2. env var LIMITS_CHART_RENDER_CONCURRENCY
    #   3. this yaml literal (tier 3 — kept; edit here still works)
    #   4. built-in default (2)
    # CEREMONY-GATED: the default ships in the resource-cost-control
    # branch; LIVE effect only at the next promote ceremony (the gate is
    # built once per process at the first render — requires_restart).
    # The consumption-side reader CLAMPS into [1, 4] with a WARN (the
    # registry's v1 constraint model is ge-only; the gate must stay sane
    # regardless of what any tier says).
    chart_render_concurrency: int = Field(
        default=2,
        ge=1,
        description=(
            "Max concurrent chromium renders across the daemon (O2). "
            "Concurrent renders spawn 150-400MB chromium children each; "
            "the gate bounds them. Effective value is clamped to [1, 4] "
            "by the consumer. Env LIMITS_CHART_RENDER_CONCURRENCY."
        ),
    )

    # ── Metrics collection (metrics-collection P0 — plan §5) ────────────
    # SEVEN managed knobs (the db-backed-settings registry in
    # ``daemon/services/settings_service.py``). Each default MIRRORS the
    # registry default EXACTLY — ONE truth (the A4-knob lesson): the
    # chain is ``daemon.constants`` → this Field → the registry default.
    # The env names fall out of ``env_prefix="LIMITS_"``.
    #
    # The KILL-SWITCH env var ``ENSEMBLE_METRICS_ENABLED`` is a DIFFERENT
    # variable (the authoritative per-request off-switch, read by
    # ``daemon/services/metrics_gate.py``); ``limits.metrics_enabled``
    # is the DB-backed tier of the same switch — and the gate's name
    # OUTRANKS this whole chain. The switch's applied sites are exactly
    # TWO (the metrics listener's response body and the metrics census
    # sampler's DB work); the served metrics surface
    # (``daemon/routers/metrics.py``) and the host-gauge collection are
    # NOT gated by it.
    metrics_enabled: bool = Field(
        default=False,
        description=(
            "Metrics kill-switch (managed tier). Read per request — no "
            "restart needed. The switch gates exactly TWO applied "
            "sites: the metrics LISTENER's response body (OFF ⇒ HTTP "
            "200 with a valid EMPTY body; the socket still binds and "
            "the registry keeps accumulating) and the metrics CENSUS "
            "sampler's DB work (OFF ⇒ the census tick performs no "
            "database work — the census goes dark). NOT gated by it: "
            "the served metrics surface (daemon/routers/metrics.py "
            "renders the registry regardless of the switch) and the "
            "host-gauge collection (reads no gate). Env "
            "LIMITS_METRICS_ENABLED (the registry's tier); the gate "
            "consults ENSEMBLE_METRICS_ENABLED FIRST, PER REQUEST, and "
            "that name outranks this whole chain."
        ),
    )
    # tool-usage P1 (A-7 option (a)): backing field for the collection
    # key's dotted config_path (limits.tool_usage_collection_enabled).
    # Mirrors metrics_enabled's Field+path lockstep — a dotted path with
    # no field is the v0.31.8 absent-config crash class. Default ON: this
    # phase IS the measurement slice. Env LIMITS_TOOL_USAGE_COLLECTION_ENABLED.
    tool_usage_collection_enabled: bool = Field(
        default=True,
        description=(
            "Tool-usage collection kill-switch (managed tier). Opt-OUT "
            "knob; default ON. Absent ⇒ code default (ON); present-but-"
            "unparseable ⇒ FAIL-CLOSED OFF. Env "
            "LIMITS_TOOL_USAGE_COLLECTION_ENABLED."
        ),
    )
    metrics_listener_port: int = Field(
        default=9798,
        ge=1024,
        le=65535,
        description=(
            "Port for the localhost-bound (127.0.0.1 only) /metrics "
            "exposition listener. Boot-applied (the socket is bound once). "
            "Env LIMITS_METRICS_LISTENER_PORT."
        ),
    )
    metrics_scrape_interval_hint_s: int = Field(
        default=15,
        ge=5,
        le=300,
        description=(
            "Advisory scrape-interval hint (seconds) — the registry's "
            "publisher cadence. Prometheus' own scrape_interval wins. "
            "Env LIMITS_METRICS_SCRAPE_INTERVAL_HINT_S."
        ),
    )
    metrics_census_interval_s: int = Field(
        default=15,
        ge=15,
        le=300,
        description=(
            "PostgreSQL census cadence (seconds) on its own dedicated "
            "non-pooled connection. Floor 15 s (never faster than the "
            "resource monitor). Boot-applied. Env "
            "LIMITS_METRICS_CENSUS_INTERVAL_S."
        ),
    )
    metrics_sampler_interval_s: int = Field(
        default=10,
        ge=1,
        le=60,
        description=(
            "/proc-style sampler cadence (seconds) for the host-side "
            "samplers AND the in-RAM trend-history sampler. Boot-applied. "
            "Env LIMITS_METRICS_SAMPLER_INTERVAL_S."
        ),
    )
    metrics_textfile_dir: str = Field(
        default="$INSTALL_DIR/data/metrics",
        description=(
            "Textfile collector directory for the out-of-process "
            "sampler's *.prom files. The literal $INSTALL_DIR token is "
            "resolved by the exporter that writes the files (P2). "
            "Boot-applied. Env LIMITS_METRICS_TEXTFILE_DIR."
        ),
    )
    metrics_cardinality_cap: int = Field(
        default=2000,
        ge=100,
        le=10000,
        description=(
            "HARD cardinality cap on the metric registry: observations "
            "beyond the cap are REJECTED (not warned). Read per "
            "observation — no restart needed. Env "
            "LIMITS_METRICS_CARDINALITY_CAP."
        ),
    )

    # ── Disk watchdog (system-disk-metric-alert, DATA lane) ─────────────────
    # DEFAULT tiers imported FROM daemon.constants so the constant stays
    # the single canonical default; the MANAGED_KEYS specs in
    # daemon/services/settings_service.py mirror these Fields (same
    # env names, bounds and requires_restart). Precedence at runtime:
    # DB override > env > yaml > these defaults. The watchdog service
    # snapshots the resolved values at boot (boot-applied).
    disk_watchdog_mount: str = Field(
        default=DISK_WATCHDOG_MOUNT,
        description=(
            "Filesystem mount point the disk watchdog samples "
            "(default '/'). Boot-applied. Env LIMITS_DISK_WATCHDOG_MOUNT."
        ),
    )
    disk_watchdog_cap_ratio: float = Field(
        default=DISK_WATCHDOG_CAP_RATIO,
        gt=0,
        le=1,
        description=(
            "Alert threshold as a used-ratio (used/size, 0.0..1.0, "
            "exclusive floor 0). Boot-applied. Env "
            "LIMITS_DISK_WATCHDOG_CAP_RATIO."
        ),
    )
    disk_watchdog_caution_bytes: int = Field(
        default=DISK_WATCHDOG_CAUTION_BYTES,
        ge=0,
        description=(
            "Caution-band floor in available BYTES (12 GiB default; "
            "0 disables the band). Boot-applied. Env "
            "LIMITS_DISK_WATCHDOG_CAUTION_BYTES."
        ),
    )
    disk_watchdog_relay_ratio: float = Field(
        default=DISK_WATCHDOG_RELAY_RATIO,
        gt=0,
        le=1,
        description=(
            "Relay/escalation threshold as a used-ratio (0.0..1.0, "
            "exclusive floor 0). Boot-applied. Env "
            "LIMITS_DISK_WATCHDOG_RELAY_RATIO."
        ),
    )
    disk_watchdog_sample_interval_s: int = Field(
        default=DISK_WATCHDOG_SAMPLE_INTERVAL_S,
        ge=10,
        le=300,
        description=(
            "Disk sampler cadence (seconds) for the watchdog — floor "
            "10 s (never hammer statvfs), ceiling 300 s (never staler "
            "than 5 minutes). Boot-applied. Env "
            "LIMITS_DISK_WATCHDOG_SAMPLE_INTERVAL_S."
        ),
    )
    disk_watchdog_sustain_s: int = Field(
        default=DISK_WATCHDOG_SUSTAIN_S,
        ge=10,
        le=86400,
        description=(
            "Two-sample sustain window (seconds) for the watchdog "
            "evaluator — a sustained breach requires >= 2 samples ALL "
            ">= threshold spanning >= this many seconds (anti-spike "
            "rule). Boot-applied. Env "
            "LIMITS_DISK_WATCHDOG_SUSTAIN_S."
        ),
    )
    disk_watchdog_critical_sustain_s: int = Field(
        default=DISK_WATCHDOG_CRITICAL_SUSTAIN_S,
        ge=10,
        le=3600,
        description=(
            "Critical-leg confirmation window (seconds): the relay "
            "threshold requires >= 2 samples ALL >= relay_ratio "
            "spanning >= this many seconds (120 s at the 60 s cadence "
            "= three contiguous samples). Boot-applied. Env "
            "LIMITS_DISK_WATCHDOG_CRITICAL_SUSTAIN_S."
        ),
    )
    disk_watchdog_min_spacing_s: int = Field(
        default=DISK_WATCHDOG_MIN_SPACING_S,
        ge=60,
        le=86400,
        description=(
            "Minimum spacing (seconds) between a productive lane's "
            "settle and the next AUTOMATIC dispatch (anti-runaway). "
            "Boot-applied. Env LIMITS_DISK_WATCHDOG_MIN_SPACING_S."
        ),
    )
    disk_watchdog_backoff_base_s: int = Field(
        default=DISK_WATCHDOG_BACKOFF_BASE_S,
        ge=60,
        le=86400,
        description=(
            "Anti-runaway backoff base (seconds) after a no-op lane; "
            "doubles per consecutive no-op lane up to the cap. "
            "Boot-applied. Env LIMITS_DISK_WATCHDOG_BACKOFF_BASE_S."
        ),
    )
    disk_watchdog_backoff_cap_s: int = Field(
        default=DISK_WATCHDOG_BACKOFF_CAP_S,
        ge=900,
        le=86400,
        description=(
            "Anti-runaway backoff cap (seconds) — the doubling "
            "ceiling. Boot-applied. Env "
            "LIMITS_DISK_WATCHDOG_BACKOFF_CAP_S."
        ),
    )
    disk_watchdog_noop_threshold_bytes: int = Field(
        default=DISK_WATCHDOG_NOOP_THRESHOLD_BYTES,
        ge=0,
        description=(
            "A lane is productive when its reclaimed bytes reach this "
            "floor AND it took a non-empty action (0 = every parsed "
            "result is productive). Boot-applied. Env "
            "LIMITS_DISK_WATCHDOG_NOOP_THRESHOLD_BYTES."
        ),
    )
    disk_watchdog_owner_notice_enabled: bool = Field(
        default=DISK_WATCHDOG_OWNER_NOTICE_ENABLED,
        description=(
            "Owner-tap enable: notice a live instance holding a large "
            "/tmp entry (never deletes anything). Boot-applied. Env "
            "LIMITS_DISK_WATCHDOG_OWNER_NOTICE_ENABLED."
        ),
    )
    disk_watchdog_owner_size_floor_bytes: int = Field(
        default=DISK_WATCHDOG_OWNER_SIZE_FLOOR_BYTES,
        ge=0,
        description=(
            "Owner-tap size floor in BYTES (300 MiB default; 0 = every "
            "/tmp entry qualifies). Boot-applied. Env "
            "LIMITS_DISK_WATCHDOG_OWNER_SIZE_FLOOR_BYTES."
        ),
    )
    disk_watchdog_deleted_open_alert_bytes: int = Field(
        default=DISK_WATCHDOG_DELETED_OPEN_ALERT_BYTES,
        ge=0,
        description=(
            "Deleted-but-open alert threshold in BYTES (2 GiB default): "
            "when the estimated bytes held by deleted files still open "
            "in processes exceeds it, the alert carries one explicit "
            "threshold line. Boot-applied. Env "
            "LIMITS_DISK_WATCHDOG_DELETED_OPEN_ALERT_BYTES."
        ),
    )
    disk_watchdog_stage_tree_repo: str = Field(
        default=DISK_WATCHDOG_STAGE_TREE_REPO,
        description=(
            "Stage-tree census repo root (empty = unset): the service "
            "path honours an EXPLICIT ENSEMBLE_STAGE_TREE_REPO env tier "
            "when this is unset, but the .git walk-up from cwd is NOT "
            "reachable from the service path. Boot-applied. Env "
            "LIMITS_DISK_WATCHDOG_STAGE_TREE_REPO."
        ),
    )

    # ── Governor recursive-spawn guard (Governor Recursion Guard, 2026-08-30) ──
    # Default ON (matches the locked design decision). The guard refuses to
    # spawn a governor instance when the prospective parent's chain (parent
    # ∪ ancestors) already contains ≥ K governors. K=1 → only one governor
    # in any chain; K=0 disables.
    #
    # Dual-read (decision made): BOTH this YAML field and the env const
    # ``LIMITS_GOVERNOR_RECURSION_GUARD_ENABLED=0`` are honored; the
    # Pydantic field is intentionally KEPT — the env resolver
    # (``_resolve_governor_recursion_guard_enabled`` in
    # ``daemon.repositories.instance.repository``) reads the override
    # directly and the call site gates on ``cfg_enabled AND env_enabled``.
    # Restart-required to pick up a flip from either side (matches the
    # ``ENSEMBLE_CASCADE_LINEAGE`` precedent).
    governor_recursion_guard_enabled: bool = Field(default=True)
    max_governor_ancestors: int = Field(default=1, ge=0)

    # ── S5 degenerate re-invoke cap (empty-response-guard Phase 1) ──────
    # Max consecutive reasoning-only / <think>-tag-only AIMessages the
    # router will re-invoke over before falling through to nudge/END
    # (``EMPTY_DEGENERATE_REINVOKE_CAP`` in daemon/graph.py — installed
    # at boot by the daemon entry points). Default 3 matches the
    # LoopDetector repetition threshold. Without the cap those branches
    # burned ~100 LLM calls until GraphRecursionError. Restart-required
    # (the graph module global is installed once at startup).
    empty_degenerate_reinvoke_cap: int = Field(default=3, ge=1)

    # ── b3 completion-gate run-deny cap (2026-10-01, incident 6f961c43) ─
    # Max deny CONTINUATIONS per leader mission the attestation gate
    # will route back to the agent before force-terminalizing LOUD
    # (``ATTESTATION_RUN_DENY_CAP`` in daemon/graph.py — installed at
    # boot by the daemon entry points, same class-var install pattern
    # as the S5 cap above). Belt-and-braces BEHIND the gate's primary
    # bounds — the P1 withhold budget (8, never-spoke conversions) and
    # the P2/P3 content-shape guards — counting EVERY deny
    # continuation regardless of cause, so a loop that evades the
    # shape guards (short-but-substantive replies interleaved with
    # legitimate child-status polls while awaiting a user nonce echo)
    # is still bounded. 100 deny cycles ≈ 200+ graph steps, below the
    # 300 GRAPH_RECURSION_LIMIT: the cap trips BEFORE recursion_limit
    # and trips via the standard escalation machinery (loud
    # COMPLETED-UNVERIFIED), never as a GraphRecursionError → instance
    # 'error'. Restart-required (module global installed at boot).
    attestation_run_deny_cap: int = Field(default=100, ge=1)

    # ── Turn step budget (release 1 — REPORT-ONLY by default) ─────────────
    # The turn-step budget is the guard that ends a LONG turn LOUDLY
    # instead of letting it die on LangGraph's recursion ceiling: a turn
    # whose every step is a NEW (tool, args) pair walks into the
    # ``recursion_limit`` and dies as an opaque ``GraphRecursionError``
    # → classified ``runtime_error`` → the lane REPORTS NOTHING, and the
    # parent's mission is abandoned with the work lost.
    #
    # The budget is counted in GRAPH STEPS as the DELTA of
    # ``config["metadata"]["langgraph_step"]`` since the turn's baseline.
    # The RAW ``langgraph_step`` value is ABSOLUTE across the instance's
    # whole life (the thread id never resets), so it is never the
    # measure; the per-turn baseline is what makes the delta meaningful.
    #
    # ``turn_step_budget`` = 0 ⇒ the guard is FULLY OFF (no measurement,
    # no trip, no durable event). The knob is kill-switched: 0 disables
    # every path including the report-mode observation — AND every
    # per-agent tier (absolute, class table, multiplier): the global
    # kill-switch wins over any per-agent budget.
    turn_step_budget: int = Field(
        default=240,
        ge=0,
        description=(
            "Per-turn graph-step budget. 240 is a provisional MEASUREMENT "
            "threshold below every current ceiling (base ceiling 300 in "
            "config.yaml; the long-running classes resolve to 2100) — the "
            "budget REPORTS; mode defaults to report so NOTHING is "
            "truncated. Per-agent resolution is LIVE at the dispatch site "
            "(daemon.registry.resolve_turn_step_budget, class table + "
            "clamp): the base (240) is a provisional MEASUREMENT threshold "
            "below every current ceiling, not a claim about any class's "
            "band; classes with no measured band fall through to the base "
            "— they get measured, not guessed. 0 = the guard is fully "
            "OFF and is the GLOBAL KILL-SWITCH: a base of 0 also disables "
            "every per-agent tier (the absolute meta knob, the class "
            "table, the multiplier) — the kill-switch wins over any "
            "per-agent budget; no per-agent budget can resurrect the "
            "guard once the base is 0. "
            "Counted as the DELTA of metadata.langgraph_step since the "
            "turn's baseline (the absolute value spans the instance's "
            "whole life and is never the measure). "
            "PER-AGENT OVERRIDES: the graph reads a per-agent budget from "
            "the runnable config's 'turn_step_budget' when a dispatch "
            "site provides one, and otherwise this base value. The "
            "per-agent resolver "
            "(daemon.registry.resolve_turn_step_budget) is wired at the "
            "dispatch site "
            "(InstanceMessagingService._process_message_with_tracking via "
            "_resolve_turn_step_budget_for_meta); a per-agent "
            "'turn_step_budget' or 'turn_step_budget_multiplier' in an "
            "agent's meta.json, or an entry in "
            "limits.turn_step_budget_by_agent, takes effect. "
            "THE RESUME ASYMMETRY (deliberate): the budget bounds the "
            "EPISODE, not the run. The graph's recursion ceiling resets "
            "per run, but a resume that carries no new message (is_retry"
            "=True) continues the SAME turn, so the budget continues "
            "across it — a resumed turn is measured against its "
            "ORIGINAL anchor, not a fresh one."
        ),
    )
    turn_step_budget_by_agent: dict[str, int] = Field(
        default_factory=lambda: {
            "developer": 1008,
            "developer[v2]": 1008,
            "wanderer": 1200,
            "architect": 1200,
        },
        description=(
            "Per-agent-class turn-step budget overrides, keyed by agent "
            "CLASS (registry composite key, e.g. 'developer' or "
            "'developer[v2]'). 2x the measured band top; developer band = "
            "168 tool calls x 3 production super-steps (agent -> "
            "watchover_check -> tools) = 504 -> 1008; wanderer/architect "
            "<= ~1200; ceilings 2100 so both fit; a value >= the class's "
            "effective recursion ceiling is clamped to ceiling-1 with a "
            "WARN; classes absent from the table fall through to the "
            "base. A base of 0 (the global kill-switch on "
            "limits.turn_step_budget) overrides EVERY entry in this "
            "table: no class budget can resurrect the guard once the "
            "base is 0."
        ),
    )
    # "report" (the DEFAULT, and the shipped release-1 behaviour) records
    # the observation and NEVER trips; "enforce" trips the turn with the
    # house's single ``[LOOP TERMINATION]`` loud terminal. An unknown
    # value is treated as "report" — the mode that never cuts a turn.
    turn_step_budget_mode: str = Field(
        default="report",
        description=(
            "'report' (default) records the observation and never trips; "
            "'enforce' trips the turn with the [LOOP TERMINATION] loud "
            "terminal. Any other value is treated as 'report'."
        ),
    )
    # The durable-append kill switch for the observer-channel seam: the
    # durable event write ships BEHIND its own switch, so the durable
    # write can be enabled independently of the guard's mode (and
    # independently of the guard being enabled at all).
    turn_step_budget_durable_events: bool = Field(
        default=False,
        description=(
            "Enable the durable observer-channel append for the turn-step "
            "budget (the trip event and the report-mode observations). "
            "Off by default: the durable write is a separate surface from "
            "the guard itself."
        ),
    )


# ── ResourceMonitorConfig ──────────────────────────────────────────────────
# resource-cost-control Phase 1 — observability spine (sampler + storage +
# roll-down + endpoint). 12 knobs per architecture-recommendation.md §2.9.
# Phase 4 extends the block with the 4 anomaly keys (anomaly_enabled /
# anomaly_interval_s / anomaly_mad_threshold / anomaly_min_baseline_points)
# per phase4-plan — 16 knobs total, env prefix unchanged.
# Env prefix ``RESOURCE_MONITOR_`` (unified per council — see plan §2).
#
# YAML block (config.yaml `resource_monitor:`) MUST stay free of literal
# values: pydantic-settings init-kwargs beat env vars, so any yaml literal
# silently kills the RESOURCE_MONITOR_* env tier. Same trap as
# LIMITS_LLM_CONCURRENCY (see db-backed-settings P1). The defaults below
# ARE the values; the yaml block carries comments documenting the defaults
# only, or omits the block entirely.
#
# Managed-key registry alignment is recorded as OPTIONAL future work
# (decisions.md AD14); NOT implemented in this commission.
class ResourceMonitorConfig(BaseSettings):
    """Resource monitor configuration (resource-cost-control Phase 1).

    16 knobs per architecture-recommendation.md §2.9 (binding) + the
    Phase-4 anomaly extension (phase4-plan Deliverables):

    * ``enabled``                  — global kill-switch (default ``True``).
    * ``sample_seconds``           — tick interval (default 30, ge=15, le=60).
    * ``retention_raw_minutes``    — raw-tier retention (default 2880 = 48h;
      floor 1440 = 24h).
    * ``retention_minute_hours``   — minute-rollup retention (default 336 =
      14d; floor 168 = 7d).
    * ``retention_hour_days``      — hour-rollup retention (default 180;
      floor 90).
    * ``detail_level``         — sampler scan depth (``auto``/``full``/
      ``reduced``/``minimal``).
    * ``instance_cap``         — max per-tick instance rows (default 50;
      ≤64 per architecture-recommendation §2.4).
    * ``self_cpu_budget_pct``      — EMA self-throttle trigger (default 1.0).
    * ``self_rss_budget_mb``       — runtime alarm/throttle knob (default 50;
      distinct from the test-level <20 MB sampler-RSS-delta floor).
    * ``profiling_enabled``        — opt-in on-demand profiling
      (default ``False``).
    * ``profile_timebox_s``        — profiler time-box (default 30,
      ge=10, le=120).
    * ``flush_batch_seconds``      — flusher batching window (default 60).

    Phase-4 anomaly keys (phase4-plan; extends §2.9, re-opens no ruling):

    * ``anomaly_enabled``          — anomaly-pass kill-switch (default
      ``True``); ``false`` ⇒ pass inert + endpoints return empty lists.
    * ``anomaly_interval_s``       — monotonic-interval gate between passes
      (default 600, ge=300, le=900 — the 5-15 min window). The pass
      piggybacks the FLUSHER thread; no new thread.
    * ``anomaly_mad_threshold``    — robust-z flag threshold (default 6.0).
    * ``anomaly_min_baseline_points`` — cold-start guard (default 12): the
      pass stays QUIET until a series carries ≥ this many baseline points.

    Env: ``RESOURCE_MONITOR_*``. Restart-required for any flip (matches
    ``LIMITS_*`` precedent).
    """

    model_config = SettingsConfigDict(env_prefix="RESOURCE_MONITOR_")

    enabled: bool = Field(
        default=True,
        description=(
            "Global kill-switch for the resource monitor subsystem. "
            "Default ON; ``RESOURCE_MONITOR_ENABLED=false`` disables "
            "sampling at boot without a code revert."
        ),
    )
    sample_seconds: int = Field(
        default=30,
        ge=15,
        le=60,
        description=(
            "Tick interval in seconds. Bound to [15, 60] per the "
            "phase1-plan D3 ruling. Env RESOURCE_MONITOR_SAMPLE_SECONDS."
        ),
    )
    retention_raw_minutes: int = Field(
        default=2880,  # 48h
        ge=1440,      # 24h floor
        description=(
            "Raw-tier retention in minutes. Default 2880 (48h); floor 1440 "
            "(24h). Knob-tunable; sweep is floor-gated."
        ),
    )
    retention_minute_hours: int = Field(
        default=336,   # 14d
        ge=168,        # 7d floor
        description=(
            "Minute-rollup retention in hours. Default 336 (14d); floor 168 "
            "(7d)."
        ),
    )
    retention_hour_days: int = Field(
        default=180,
        ge=90,  # 90d floor
        description="Hour-rollup retention in days. Default 180; floor 90.",
    )
    detail_level: str = Field(
        default="auto",
        description=(
            "Sampler scan depth. ``auto`` (default) lets the sampler "
            "decide per-tick; ``full`` / ``reduced`` / ``minimal`` are "
            "operator-pinned values."
        ),
    )
    instance_cap: int = Field(
        default=50,
        ge=1,
        le=64,
        description=(
            "Max per-tick instance rows emitted to the flusher (top-N + "
            "overflow sentinel). Hard cap 64 per architecture-"
            "recommendation §2.4 cardinality budget."
        ),
    )
    self_cpu_budget_pct: float = Field(
        default=1.0,
        ge=0.0,
        le=100.0,
        description=(
            "EMA self-throttle trigger as percent of ``sample_seconds``. "
            "EMA tick cost > this % ⇒ double interval + deep-scan off."
        ),
    )
    self_rss_budget_mb: int = Field(
        default=50,
        ge=1,
        description=(
            "Runtime RSS budget for the sampler in MB. Distinct from "
            "the test-level <20 MB sampler-RSS-delta floor (D12). "
            "Exposed via /api/resources/self-cost (rss_budget_mb)."
        ),
    )
    profiling_enabled: bool = Field(
        default=False,
        description=(
            "Opt-in gate for on-demand profiling. Off by default; "
            "operator flip required."
        ),
    )
    profile_timebox_s: int = Field(
        default=30,
        ge=10,
        le=120,
        description="Profiler time-box in seconds. Bound to [10, 120].",
    )
    flush_batch_seconds: int = Field(
        default=60,
        ge=1,
        description=(
            "Flusher batching window in seconds. Bounded "
            "executemany writes ride this window."
        ),
    )

    # ── Phase-4 anomaly keys (phase4-plan; env tier unchanged) ─────────
    anomaly_enabled: bool = Field(
        default=True,
        description=(
            "Anomaly-pass kill-switch (Phase 4). Default ON; "
            "``RESOURCE_MONITOR_ANOMALY_ENABLED=false`` makes the pass "
            "inert (zero findings; /anomalies + evidence endpoints "
            "return empty lists) without touching sampling."
        ),
    )
    anomaly_interval_s: int = Field(
        default=600,
        ge=300,
        le=900,
        description=(
            "Minimum seconds between anomaly passes. The pass "
            "piggybacks the FLUSHER thread behind this monotonic-"
            "interval gate — no new thread. Bound [300, 900] = the "
            "5-15 min window per phase4-plan."
        ),
    )
    anomaly_mad_threshold: float = Field(
        default=6.0,
        gt=0.0,
        description=(
            "Robust-z (MAD) flag threshold. A single-bucket deviation "
            "beyond this many robust sigmas is a spike candidate."
        ),
    )
    anomaly_min_baseline_points: int = Field(
        default=12,
        ge=1,
        description=(
            "Cold-start guard: the pass stays QUIET for a series "
            "until its baseline carries ≥ this many points (default "
            "12 = 1 h of 5-min buckets). Quiet, not an error."
        ),
    )


# ── RamGuardConfig ─────────────────────────────────────────────────────────
# RAM auto-termination Phase 5 (arch §4.6 / §15 B8) — the guard knob
# section. Peer of ``ResourceMonitorConfig`` (the house shape at
# config.py:920+). EXACTLY FOUR INT-ONLY knobs; every other tunable of
# the guard (the depth/node caps, the §4.1a re-arm pair
# ``RAM_GUARD_REARM_MAX_EXTRA_BYTES`` / ``RAM_GUARD_REARM_MIN_GROWTH_BYTES``,
# ``RAM_GUARD_PENDING_MAX``, ``RAM_GUARD_GRACE_POLL_SLICE_SECONDS``,
# ``WAIT_SLACK_MS``, §4.7's detector constants) is a MODULE CONSTANT,
# not a knob (asserted by tests/unit/test_ram_guard_config.py).
#
# YAML block (config.yaml ``ram_guard:``) MUST stay COMMENT-ONLY: a
# yaml literal would silently beat the env tier (pydantic init-kwargs
# outrank env — the ResourceMonitorConfig trap; here the trap is
# structural — load_config has NO ``ram_guard`` pass-through at all, so
# a yaml literal is ignored and the RAM_GUARD_* env tier is always the
# live one — and the comment-only rule keeps the yaml self-documenting).
#
# The master kill-switch ``ENSEMBLE_RAM_GUARD`` is deliberately NOT a
# pydantic bool: a pydantic bool would raise on ``""`` and abort boot,
# violating the reaper's "explicit anything else ⇒ ON" semantics. It is
# resolved by :func:`ram_guard_switch_from_env` (a pure function, the
# exact reaper semantics) and carried on the root ``Config`` as the
# DERIVED field ``ram_guard_derived_switch`` so the lifespan reads it
# without re-parsing the env.
ENSEMBLE_RAM_GUARD = "ENSEMBLE_RAM_GUARD"

#: The OFF values (case-insensitive after ``strip().lower()``) —
#: arch §15 B8, verbatim.
_RAM_GUARD_SWITCH_OFF_VALUES = frozenset({"0", "false", "no", "off"})


def ram_guard_switch_from_env(environ: "Dict[str, str] | None" = None) -> bool:
    """Resolve the ``ENSEMBLE_RAM_GUARD`` master switch (pure function).

    The exact reaper semantics (``bash_spawn_reaper.kill_switch_from_env``
    with the default ON; arch §15 B2/B8):

    * **absent** ⇒ ON (the default-ON guard);
    * **empty/whitespace** ⇒ ON (the operator exported the var but left
      it empty — explicit anything else ⇒ ON);
    * ``0`` / ``false`` / ``no`` / ``off`` (case-insensitive) ⇒ **OFF**;
    * explicit anything else ⇒ ON.

    OFF ⇒ a complete no-op guard (``app.state.ram_guard is None``, no
    thread, no registration, no measurement, zero DB queries, no /proc
    reads — arch §4.6 item 6). ``environ`` is injectable so tests never
    touch the live process env.
    """
    env = os.environ if environ is None else environ
    val = env.get(ENSEMBLE_RAM_GUARD)
    if val is None:
        return True  # absent ⇒ ON
    raw = val.strip().lower()
    if not raw:
        return True  # empty/whitespace ⇒ ON
    return raw not in _RAM_GUARD_SWITCH_OFF_VALUES


class RamGuardConfig(BaseSettings):
    """RAM auto-termination guard configuration (arch §4.6 / §15 B8).

    Exactly four INT-only knobs (the B8 field set, verbatim bounds;
    units are INT-only — a human-string size like ``"8G"`` is NOT
    accepted, the house rule):

    * ``ceiling_mib``              — the per-command absolute ceiling in
      MiB. ``None`` (UNSET) ⇒ the DYNAMIC per-SPAWN default derived from
      ``MemAvailable`` AT SPAWN (D2: ``clamp(fraction × MemAvailable,
      floor, hard_cap)``; ``MemTotal`` is NEVER an input). An EXPLICIT
      value is validated ``[64, 65536]`` and is NEVER clamped — the clamp binds
      the DERIVED value ONLY (EXPLICIT returns ``ceiling_mib * MIB`` directly,
      ``ceiling.py:137-143``); out-of-range ⇒ ``ValidationError`` out of ``load_config``
      ⇒ **BOOT ABORTS** (never clamped), unless the master switch is OFF, which beats validation (§15 B26).
    * ``poll_interval_ms``         — the tick cadence (default 1000).
    * ``grace_ms``                 — the TERM→KILL grace (default 250).
    * ``pss_confirm_deadline_ms``  — the one-shot PSS confirm deadline
      (default 250).

    The D2/D3 sizing family (all FLOAT/INT, all with stated defaults):

    * ``ceiling_fraction``          — fraction of ``MemAvailable`` at
      spawn that ONE execution may hold (default 0.50).
    * ``ceiling_floor_bytes``       — the per-execution floor (default
      256 MiB) — also the STATED fallback when ``MemAvailable`` is
      unreadable.
    * ``ceiling_hard_cap_bytes``    — the per-execution HARD CAP on the
      DERIVED ceiling (default 4 GiB); the EXPLICIT path is NOT clamped to it.
    * ``fleet_fraction``            — fraction of the fleet budget base
      (default 0.60).
    * ``fleet_reserve_bytes``       — the safety RESERVE R (default
      512 MiB): the kernel, the other units and the page-cache working
      set.  The fleet budget is ``max(0, min(fraction x A, A - D - R,
      hard cap))`` — there is NO fleet floor: on a starved host EVERY
      spawn is refused.
    * ``fleet_hard_cap_bytes``      — the fleet-budget absolute cap
      (default 6 GiB).
    * ``lane_fraction``             — fraction of the fleet budget one
      lane (instance) may hold (default 0.75).

    The MEASURED-ANCHORED LEDGER family (v0.32.49 — the reservation is
    NOT the ceiling; it is re-derived per tick from what the execution
    measures):

    * ``reserve_margin_bytes``      — the growth margin M a sampled
      execution carries (default 256 MiB).
    * ``reserve_cap_bytes``         — the per-execution LEDGER cap RC
      (default 2 GiB — never ``MemoryMax``).
    * ``unmeasured_budget_bytes``   — the cap U on the total provisional
      paper (default 2 GiB).
    * ``admission_gate``            — default ON; OFF disables ONLY the
      pre-spawn refusal (measure + kill stay armed).

    The OBSERVATION family (addendum 4/5):

    * ``budget_snapshot_path``      — the durable snapshot path (UNSET
      resolves to ``<install_root>/.agents/shared/state/``); a volatile
      path is REFUSED.
    * ``budget_publish_interval_ms`` — the bounded refresh interval
      (default 5000).

    The containment family (D1):

    * ``containment``               — ``require`` | ``auto`` | ``tracked``
      (default ``require`` — fail closed).
    * ``exec_swap_max_bytes``       — the child unit's ``MemorySwapMax``
      (default 0 — no swap escape).
    * ``exec_deny_unit_spawn``      — opt-in ``InaccessiblePaths`` fence on
      the child unit (default false — it blinds legitimate ``systemctl``
      reads inside guarded executions). ENFORCED on the legacy SYSTEM bus
      only; on the user manager the mount-ns family is accepted-not-
      enforced, so deny+user FAILS CLOSED at spawn (W4, 2026-12-19).

    Env: ``RAM_GUARD_*``. Restart-required for any flip. OFF (the
    master switch) bypasses BOTH validation and the settings sources
    (``model_construct`` in ``load_config``).
    """

    model_config = SettingsConfigDict(env_prefix="RAM_GUARD_")

    @field_validator("ceiling_mib", mode="before")
    @classmethod
    def _empty_string_is_unset(cls, v):  # noqa: ANN001
        # An EMPTY-string env value (``RAM_GUARD_CEILING_MIB=``) is the
        # UNSET semantics — never a boot abort (live-verified carryover).
        if isinstance(v, str) and not v.strip():
            return None
        return v

    ceiling_mib: Optional[int] = Field(
        default=None,
        ge=64,
        le=65536,
        description=(
            "Absolute per-command RAM ceiling in MiB. UNSET (None) ⇒ "
            "the DYNAMIC default derived at spawn: 50 % of MemAvailable, "
            "clamped to [256 MiB, 4 GiB] (never 70 % of MemTotal, never "
            "upper-unclamped). An explicit value "
            "is validated [64, 65536] and an out-of-range one ABORTS "
            "boot while the guard is ON (never clamped). Env "
            "RAM_GUARD_CEILING_MIB."
        ),
    )
    @field_validator(
        "poll_interval_ms", "grace_ms", "pss_confirm_deadline_ms", mode="before"
    )
    @classmethod
    def _empty_string_is_the_default(cls, v, info):  # noqa: ANN001
        # Same empty-string rule: ``RAM_GUARD_GRACE_MS=`` binds the
        # field's DEFAULT, never a boot abort.
        if isinstance(v, str) and not v.strip():
            return {"poll_interval_ms": 1000, "grace_ms": 250,
                    "pss_confirm_deadline_ms": 250}[info.field_name]
        return v

    @field_validator(
        "ceiling_floor_bytes",
        "ceiling_hard_cap_bytes",
        "fleet_reserve_bytes",
        "fleet_hard_cap_bytes",
        "exec_swap_max_bytes",
        "reserve_margin_bytes",
        "reserve_cap_bytes",
        "unmeasured_budget_bytes",
        mode="before",
    )
    @classmethod
    def _empty_int_is_zero_floor(cls, v, info):  # noqa: ANN001
        # An EMPTY string on an INT knob ⇒ 0 for the swap knob and the
        # field's DEFAULT floor for the sizing knobs — never a boot abort.
        if isinstance(v, str) and not v.strip():
            if info.field_name == "exec_swap_max_bytes":
                return 0
            return {
                "ceiling_floor_bytes": 268435456,
                "ceiling_hard_cap_bytes": 4294967296,
                "fleet_reserve_bytes": 536870912,
                "fleet_hard_cap_bytes": 6442450944,
                "reserve_margin_bytes": 268435456,
                "reserve_cap_bytes": 2147483648,
                "unmeasured_budget_bytes": 2147483648,
            }[info.field_name]
        return v

    @field_validator("admission_gate", mode="before")
    @classmethod
    def _empty_admission_gate_is_on(cls, v):  # noqa: ANN001
        # An EMPTY string binds the DEFAULT (ON) — never a boot abort,
        # and never the OFF posture (an empty export is not an intent).
        if isinstance(v, str) and not v.strip():
            return True
        return v

    @model_validator(mode="after")
    def _the_bounds_are_not_inverted(self):  # noqa: ANN201
        """A cap BELOW the floor is a CONFIG ERROR ⇒ a boot abort.

        Never clamped silently: an operator who inverted the pair meant
        something, and the guard must not guess which of the two was
        meant.  (The master switch OFF still bypasses validation.)

        **The measured-anchored ledger bounds (v0.32.49, §7)** — each
        violation a ``ValueError`` boot abort:

        * ``ceiling_floor ≤ floor + margin ≤ reserve_cap`` — a margin
          never exceeds the cap (and the cap is never below the floor);
        * ``reserve_cap ≤ fleet_hard_cap // 2`` — k = 2: two
          maximally-reserved executions fit the hard cap.  (The
          validator's operand is the RESERVE CAP, not the 4 GiB ceiling
          hard cap: validating ``fleet_hard_cap ≥ 2 × ceiling_hard_cap``
          would make today's defaults (6 < 8) abort boot.  The ceiling
          cap legitimately exceeds the ledger trust cap because the
          kernel enforces ``MemoryMax`` independently of the ledger.)
        * ``ceiling_floor ≤ unmeasured_budget ≤ fleet_hard_cap``.

        Defaults are valid: 6 GiB ≥ 2 × 2 GiB.
        """
        if self.ceiling_floor_bytes > self.ceiling_hard_cap_bytes:
            raise ValueError(
                "RAM_GUARD_CEILING_FLOOR_BYTES (%d) must not exceed "
                "RAM_GUARD_CEILING_HARD_CAP_BYTES (%d)"
                % (self.ceiling_floor_bytes, self.ceiling_hard_cap_bytes)
            )
        floor = self.ceiling_floor_bytes
        margin_plus_floor = floor + self.reserve_margin_bytes
        if margin_plus_floor > self.reserve_cap_bytes:
            raise ValueError(
                "RAM_GUARD_RESERVE_MARGIN_BYTES (%d) + "
                "RAM_GUARD_CEILING_FLOOR_BYTES (%d) = %d must not exceed "
                "RAM_GUARD_RESERVE_CAP_BYTES (%d) — a margin never "
                "exceeds the per-execution ledger cap"
                % (
                    self.reserve_margin_bytes,
                    floor,
                    margin_plus_floor,
                    self.reserve_cap_bytes,
                )
            )
        if self.reserve_cap_bytes > self.fleet_hard_cap_bytes // 2:
            raise ValueError(
                "RAM_GUARD_RESERVE_CAP_BYTES (%d) must not exceed "
                "RAM_GUARD_FLEET_HARD_CAP_BYTES // 2 (%d) — two "
                "maximally-reserved executions must fit the fleet hard "
                "cap (k = 2)"
                % (
                    self.reserve_cap_bytes,
                    self.fleet_hard_cap_bytes // 2,
                )
            )
        if (
            self.unmeasured_budget_bytes < floor
            or self.unmeasured_budget_bytes > self.fleet_hard_cap_bytes
        ):
            raise ValueError(
                "RAM_GUARD_UNMEASURED_BUDGET_BYTES (%d) must be within "
                "[RAM_GUARD_CEILING_FLOOR_BYTES (%d), "
                "RAM_GUARD_FLEET_HARD_CAP_BYTES (%d)]"
                % (
                    self.unmeasured_budget_bytes,
                    floor,
                    self.fleet_hard_cap_bytes,
                )
            )
        return self

    @field_validator("containment", mode="before")
    @classmethod
    def _normalise_containment(cls, v):  # noqa: ANN001
        # An UNKNOWN mode is a boot abort (never a silent downgrade to a
        # weaker containment); an empty string binds the default.
        if v is None:
            return "require"
        if isinstance(v, str):
            text = v.strip().lower()
            if not text:
                return "require"
            if text not in ("auto", "require", "tracked"):
                raise ValueError(
                    "RAM_GUARD_CONTAINMENT must be one of "
                    "auto|require|tracked (got %r)" % (v,)
                )
            return text
        return v

    poll_interval_ms: int = Field(
        default=1000,
        ge=50,
        le=2000,
        description=(
            "Tick cadence in milliseconds. Env RAM_GUARD_POLL_INTERVAL_MS."
        ),
    )
    grace_ms: int = Field(
        default=250,
        ge=0,
        le=2000,
        description=(
            "TERM→KILL grace in milliseconds (floor 0 argued in DQ4). "
            "Env RAM_GUARD_GRACE_MS."
        ),
    )
    pss_confirm_deadline_ms: int = Field(
        default=250,
        ge=50,
        le=2000,
        description=(
            "One-shot PSS confirm deadline in milliseconds; a confirm "
            "that overruns it is FAIL-OPEN ⇒ kill. Env "
            "RAM_GUARD_PSS_CONFIRM_DEADLINE_MS."
        ),
    )

    # ── D2 — the per-execution ceiling (derived from MemAvailable) ────────

    ceiling_fraction: float = Field(
        default=0.50,
        gt=0.0,
        le=1.0,
        description=(
            "Fraction of MemAvailable-at-spawn that ONE execution may "
            "hold. D2: the ceiling is NEVER a fraction of MemTotal. Env "
            "RAM_GUARD_CEILING_FRACTION."
        ),
    )
    ceiling_floor_bytes: int = Field(
        default=268435456,
        ge=67108864,
        description=(
            "The per-execution ceiling FLOOR (256 MiB default) — also the "
            "STATED fallback when MemAvailable is unreadable "
            "(ceiling_source='floor-fallback'). Env "
            "RAM_GUARD_CEILING_FLOOR_BYTES."
        ),
    )
    ceiling_hard_cap_bytes: int = Field(
        default=4294967296,
        ge=268435456,
        description=(
            "The per-execution ceiling HARD CAP (4 GiB default) — caps the DERIVED ceiling (0.50 × "
            "MemAvailable-at-spawn, floor 256 MiB, re-derived per spawn); the EXPLICIT RAM_GUARD_CEILING_MIB "
            "path is NOT clamped to it (it returns ceiling_mib * MIB directly, ceiling.py:137-143). Env RAM_GUARD_CEILING_HARD_CAP_BYTES."
        ),
    )

    # ── D3 — the fleet / lane reservation budget ───────────────────────────

    fleet_fraction: float = Field(
        default=0.60,
        gt=0.0,
        le=1.0,
        description=(
            "Fraction of the fleet-budget base one fleet may reserve. Env "
            "RAM_GUARD_FLEET_FRACTION."
        ),
    )
    fleet_reserve_bytes: int = Field(
        default=536870912,
        ge=0,
        description=(
            "The fleet-budget safety RESERVE (R, 512 MiB default) — the "
            "kernel, the other units and the page-cache working set. The "
            "fleet budget is max(0, min(fraction x A, A - D - R, hard "
            "cap)); there is NO fleet floor — on a starved host EVERY "
            "spawn is refused. Env RAM_GUARD_FLEET_RESERVE_BYTES."
        ),
    )
    fleet_hard_cap_bytes: int = Field(
        default=6442450944,
        ge=1073741824,
        description=(
            "The fleet-budget absolute cap (6 GiB default). Env "
            "RAM_GUARD_FLEET_HARD_CAP_BYTES."
        ),
    )
    lane_fraction: float = Field(
        default=0.75,
        gt=0.0,
        le=1.0,
        description=(
            "Fraction of the fleet budget ONE lane (instance) may hold. "
            "Env RAM_GUARD_LANE_FRACTION."
        ),
    )

    # ── The measured-anchored reservation knobs (v0.32.49, §3.1/§7) ───────

    reserve_margin_bytes: int = Field(
        default=268435456,
        ge=0,
        description=(
            "The growth MARGIN (M, 256 MiB default) a SAMPLED execution "
            "carries as ledger paper: reservation = clamp(measured + M, "
            "floor, min(ceiling, reserve_cap)).  Env "
            "RAM_GUARD_RESERVE_MARGIN_BYTES."
        ),
    )
    reserve_cap_bytes: int = Field(
        default=2147483648,
        ge=0,
        description=(
            "The per-execution LEDGER cap (RC, 2 GiB default) — never "
            "MemoryMax.  Validated <= fleet_hard_cap // 2 (k = 2: two "
            "maximally-reserved executions fit the fleet hard cap). Env "
            "RAM_GUARD_RESERVE_CAP_BYTES."
        ),
    )
    unmeasured_budget_bytes: int = Field(
        default=2147483648,
        ge=0,
        description=(
            "The UNMEASURED-exposure cap (U, 2 GiB default): the total "
            "provisional paper (in-flight + registered-unsampled) may "
            "never exceed min(U, fleet_limit - floor). Env "
            "RAM_GUARD_UNMEASURED_BUDGET_BYTES."
        ),
    )
    admission_gate: bool = Field(
        default=True,
        description=(
            "The ADMISSION GATE — default ON.  OFF disables ONLY the "
            "pre-spawn refusal (the v0.31.68 posture: no gate, measure "
            "+ kill stay armed); it is the surgical brake for exactly "
            "this regression class.  The master ENSEMBLE_RAM_GUARD "
            "switch remains the full no-op.  Env "
            "RAM_GUARD_ADMISSION_GATE (an empty value binds the ON "
            "default; OFF values 0/false/no/off)."
        ),
    )

    # ── D1 — the kernel containment mode ───────────────────────────────────

    containment: str = Field(
        default="require",
        description=(
            "Containment mode. DEFAULT 'require' — FAIL-CLOSED: when no "
            "enforcer can be armed (unsupported platform, missing "
            "account/group authorization, D-Bus down) the execution is "
            "REFUSED with the typed envelope naming the missing "
            "capability; it is NEVER run unguarded. 'auto' is the "
            "EXPLICIT opt-in: the cgroup enforcer first, a STATED tracked "
            "fallback (ERROR event + containment='tracked') when it is "
            "unavailable. 'tracked' is the EXPLICIT opt-in to the "
            "sampling lane only. Env RAM_GUARD_CONTAINMENT."
        ),
    )
    exec_swap_max_bytes: int = Field(
        default=0,
        ge=0,
        description=(
            "The child unit's MemorySwapMax (0 default — no swap escape). "
            "Env RAM_GUARD_EXEC_SWAP_MAX_BYTES."
        ),
    )
    exec_deny_unit_spawn: bool = Field(
        default=False,
        description=(
            "Opt-in fence: deny the child unit access to the D-Bus "
            "sockets so it cannot mint its own scope. ENFORCED ON THE "
            "LEGACY SYSTEM BUS ONLY (/run/dbus AND /run/user/<uid>/bus; "
            "probe P2, 2026-12-08). On the USER manager the mount-ns "
            "property family (InaccessiblePaths=) is ACCEPTED but NOT "
            "ENFORCED (measured 2026-12-19: a user transient read a file "
            "under the inaccessible path) — so deny+user FAILS CLOSED at "
            "spawn (it does not silently arm an unenforced control). WHAT "
            "REMAINS UNCOVERED: it is a PATH denial, not a sandbox — a "
            "payload that finds another route to a bus (a different "
            "socket, a setuid helper) is not stopped, and it says nothing "
            "about the unit's MemoryMax (the real cap). COST: systemctl "
            "and every other D-Bus client stop working INSIDE the guarded "
            "execution. OFF by default. Env "
            "RAM_GUARD_EXEC_DENY_UNIT_SPAWN."
        ),
    )

    # ── ADDENDUM 4/5 — the OBSERVATION (the durable publisher) ───────────

    budget_snapshot_path: Optional[str] = Field(
        default=None,
        description=(
            "The shared observer CHANNEL's directory (the observer's "
            "read-side). UNSET (None) resolves to "
            "<install_root>/.agents/shared/state/ — the directory that "
            "CONTAINS releases/, never a release directory and never "
            "/tmp. It names the DIRECTORY (not a file): the channel holds "
            "state.json (this lane's snapshot) and events.jsonl (the "
            "event ledger, whose rotation the channel owns). A volatile "
            "path is REFUSED (the publisher logs an ERROR and reports "
            "itself unpublished; the enforcement path is unaffected). Env "
            "RAM_GUARD_BUDGET_SNAPSHOT_PATH."
        ),
    )
    budget_publish_interval_ms: int = Field(
        default=5000,
        ge=250,
        le=300000,
        description=(
            "The bounded refresh interval of the durable budget snapshot. "
            "A ledger mutation publishes immediately. Env "
            "RAM_GUARD_BUDGET_PUBLISH_INTERVAL_MS."
        ),
    )


class PersistenceConfig(BaseSettings):
    """Persistence and checkpoint configuration."""

    model_config = SettingsConfigDict(env_prefix="PERSISTENCE_")

    db_path: str = Field(default="./data/instances.db")
    # NOTE: The historical ``checkpointer_db_path`` field has been removed.
    # The runtime checkpointer path is owned by ``EnsembleConfig.sqlite.checkpoints_db``
    # and read in ``daemon.persistence.get_checkpointer``. The lifespan in
    # ``daemon/api.py`` resolves the data directory from ``ENSEMBLE_DATA_DIR``
    # (with a ``DATA_DIR`` fallback) before loading ``ensemble.json``, so
    # there is no longer a second config knob to keep in sync.
    checkpoint_ttl_hours: int = Field(default=CHECKPOINT_TTL_HOURS)
    checkpoint_cleanup_interval: int = Field(default=CHECKPOINT_CLEANUP_INTERVAL_HOURS)
    maintenance_check_interval_minutes: int = Field(default=MAINTENANCE_CHECK_INTERVAL_MINUTES)
    max_instance_history: int = Field(default=MAX_INSTANCE_HISTORY)

    # ── VACUUM maintenance knobs (PG-only) ──────────────────────────────
    # The plain-VACUUM (ANALYZE) job registered on MaintenanceService
    # (daemon/services/maintenance.py). Plain VACUUM is non-blocking
    # (no table-level ACCESS EXCLUSIVE lock) so this defaults ON; the
    # operator can flip the kill-switch via
    # ``PERSISTENCE_VACUUM_ENABLED=0`` without a code change. The
    # SQLite path short-circuits inside the job (pg-only guard) so the
    # flags are harmless on dev installs.
    vacuum_enabled: bool = Field(default=VACUUM_ENABLED)
    vacuum_interval_hours: float = Field(
        default=VACUUM_INTERVAL_HOURS,
        ge=0.25,  # 15min floor — a sub-15-min maintenance cycle is abusive on its own
        description=(
            "Hours between VACUUM (ANALYZE) maintenance cycles. Default 24. "
            "Floor 0.25 (15min). Override via env: PERSISTENCE_VACUUM_INTERVAL_HOURS."
        ),
    )
    # Dead-tuple threshold gate. A table qualifies for VACUUM (ANALYZE)
    # when n_dead_tup >= max(vacuum_dead_tup_min, ceil(vacuum_dead_tup_scale_fraction * n_live_tup)).
    # The floor guards against false-positives on tiny tables; the
    # scale-fraction guards against false-positives on huge tables where
    # 1000 dead tuples is statistical noise (e.g. a 50M-row table with
    # 1000 dead tuples still has <0.002% bloat — autovacuum will catch up).
    vacuum_dead_tup_min: int = Field(
        default=VACUUM_DEAD_TUP_MIN,
        ge=1,
        description=(
            "Floor for the dead-tuple threshold (a table qualifies only "
            "when n_dead_tup >= this floor). Default 1000. Override "
            "via env: PERSISTENCE_VACUUM_DEAD_TUP_MIN. Floor is 1 "
            "(ge=1) — accepting 0 would let an operator override qualify "
            "an empty / cold table on every cycle (n_dead_tup >= 0 is "
            "always true), defeating the threshold gate."
        ),
    )
    vacuum_dead_tup_scale_fraction: float = Field(
        default=VACUUM_DEAD_TUP_SCALE_FRACTION,
        gt=0.0,
        lt=1.0,
        description=(
            "Scale-fraction for the dead-tuple threshold (a table "
            "qualifies when n_dead_tup >= ceil(fraction * n_live_tup)). "
            "Default 0.05. Override via env: PERSISTENCE_VACUUM_DEAD_TUP_SCALE_FRACTION."
        ),
    )

    # ── Per-thread retention cap (Op D prune, daemon/services/maintenance.py) ─
    # Max checkpoints to keep per (thread_id, checkpoint_ns). The cleanup job
    # in ``_prune_per_thread_checkpoints`` reads this value via
    # ``self._config.checkpoint_max_per_thread`` and prunes the oldest
    # checkpoints while preserving the latest N. Default 3 (was the hardcoded
    # ``daemon.constants.CHECKPOINT_MAX_PER_THREAD`` value of 50; lowered to 3
    # so long-running instances don't accumulate a multi-week checkpoint tail
    # they never resume against). Floor 1 enforced by ``ge=1`` — 0 / negative
    # would prune EVERY checkpoint (including the latest) and break resume;
    # pydantic raises ``ValidationError`` at config load when violated. Override via env: ``CHECKPOINT_MAX_PER_THREAD``.
    # ``validation_alias`` is explicit (no ``PERSISTENCE_`` prefix) so the
    # env name matches the historical Python constant and is discoverable
    # by operators who know the constant name. YAML key remains
    # ``persistence.checkpoint_max_per_thread``.
    checkpoint_max_per_thread: int = Field(
        default=3,
        ge=CHECKPOINT_MAX_PER_THREAD_FLOOR,
        validation_alias=AliasChoices(
            "checkpoint_max_per_thread",
            "CHECKPOINT_MAX_PER_THREAD",
        ),
        description=(
            "Max checkpoints to keep per thread (parent chain preserved). "
            "Default 3. Floor 1 (0/negative fails loud at config load — "
            "would prune ALL checkpoints including the latest, breaking "
            "resume). Override via env: CHECKPOINT_MAX_PER_THREAD."
        ),
    )


class QueueConfig(BaseSettings):
    """Message queue configuration settings."""

    model_config = SettingsConfigDict(env_prefix="QUEUE_")

    # Safe "backlog clear" on startup. When enabled, only UNSTARTED /
    # terminal work is discarded (PENDING tasks + their messages);
    # RUNNING (in-flight) and PAUSED (resumable) tasks — and the
    # messages backing them — are preserved, so a paused instance
    # still blocks system_defer_queue and can still be resumed across a
    # restart. Safe to leave enabled in dev for a clean backlog slate.
    # Note: This field is handled specially in load_config to ensure env var
    # QUEUE_DISCARD_ON_STARTUP takes highest priority over YAML config.
    discard_on_startup: bool | None = None

    # LLM retry configuration — per error category
    # Transient errors (500/502/503/429): fail fast, more retries fit in time budget
    llm_retry_transient_attempts: int = Field(default=10)  # ~17 min total retry time
    # Timeout errors: each attempt costs up to request_timeout (660s = 11 min)
    llm_retry_timeout_attempts: int = Field(default=3)

    # Non-status transient-channel pattern matching
    # (docs/plans/transient-channel-retry-widening.md work unit 7).
    # Case-insensitive substring match against the exception message.
    # Applied by ``load_config`` pushing these into
    # ``daemon.llm_error_classifier.configure_transient_channel_patterns``.
    # NoDecode + field_validator accepts CSV ("a,b") or JSON ('["a","b"]')
    # from env vars (QUEUE_TRANSIENT_APIERROR_ALLOWLIST, ...) and YAML
    # lists. An explicitly-EMPTY allowlist/pattern list disables the
    # corresponding classifier branch (additive-off switch).
    #
    # DEFAULTS ARE DERIVED from the classifier's canonical corpus bundle
    # (``DEFAULT_TRANSIENT_CHANNEL_PATTERNS``) — config.yaml entries are
    # pure operator overrides. Note: REMOVING a key from config.yaml
    # reverts to the built-in defaults; disabling requires an explicit
    # empty/trimmed list.
    #
    # allowlist: bare openai.APIError messages treated as transient.
    #   Timeout-body patterns (below) route to the 3-attempt timeout
    #   budget; other hits to the 10-attempt transient budget.
    transient_apierror_allowlist: Annotated[list[str], NoDecode] = Field(
        default=list(DEFAULT_TRANSIENT_CHANNEL_PATTERNS.apierror_allowlist),
        description=(
            "Bare openai.APIError message substrings classified transient "
            "(relayed rate-limit / upstream-timeout bodies from the proxy). "
            "Blocklist entries take mandatory precedence. Empty disables "
            "the branch (pure pass-through)."
        ),
    )
    # timeout patterns: subset of the allowlist whose hits consume the
    # timeout budget (each attempt can cost the upstream's full timeout —
    # docs/retry-architecture.md §5 wall-clock amplification guard).
    # Validated at load time: must be a subset of the allowlist.
    transient_apierror_timeout_patterns: Annotated[list[str], NoDecode] = Field(
        default=list(DEFAULT_TRANSIENT_CHANNEL_PATTERNS.apierror_timeout_patterns),
        description=(
            "Allowlist subset routed to the timeout retry budget "
            "(kind='timeout_body'). Must be a subset of "
            "transient_apierror_allowlist (validated)."
        ),
    )
    # blocklist: mandatory precedence over the allowlist — quota /
    # bad-params shapes stay terminal, on BOTH the bare-APIError and the
    # ValueError channels. Auth shapes are unreachable here by design
    # (auth errors arrive as APIStatusError, caught at the status
    # branch) so they are NOT listed.
    transient_apierror_blocklist: Annotated[list[str], NoDecode] = Field(
        default=list(DEFAULT_TRANSIENT_CHANNEL_PATTERNS.apierror_blocklist),
        description=(
            "Message substrings that force non-retryable even when an "
            "allowlist/pattern entry also matches (mandatory precedence, "
            "applied to both the bare-APIError and ValueError channels). "
            "Protects quota shapes like 'Token Plan usage limit reached'."
        ),
    )
    # ValueError-body patterns: 200-body proxy errors and zero-chunk
    # SSE streams parsed by LangChain into ValueError.
    transient_valueerror_patterns: Annotated[list[str], NoDecode] = Field(
        default=list(DEFAULT_TRANSIENT_CHANNEL_PATTERNS.valueerror_patterns),
        description=(
            "ValueError message substrings classified transient "
            "(200-body proxy error dicts, zero-chunk SSE streams). "
            "'ultimate_model_retry_exhausted' is proxy-dependent — "
            "disable it by setting an explicit trimmed list once the "
            "proxy transparency update ships. Empty disables the branch."
        ),
    )
    # C3 kill-switch: whether httpx.RemoteProtocolError (peer closed
    # mid-body) is retryable. Membership in the retry set is conditional
    # on this flag — the config lever the pattern channels' empty-list
    # switches already provide for their siblings.
    transient_remote_protocol_retryable: bool = Field(
        default=DEFAULT_TRANSIENT_CHANNEL_PATTERNS.remote_protocol_retryable,
        description=(
            "Whether httpx.RemoteProtocolError (peer closed connection "
            "mid-body, incomplete chunked read) is retryable. Flip to "
            "false to stop a broken-endpoint retry loop without a "
            "redeploy."
        ),
    )
    # Quota-window shapes typed as UsageLimitError
    # (docs/plans/usage-limit-deferral-path.md W1/W7). Checked BEFORE
    # the allowlist/blocklist flow on both non-status channels; the
    # dedicated deferral path (worker seam) owns recovery. MUST stay
    # disjoint from bad-params shapes — validated at load time. An
    # explicitly-EMPTY list disables the typed wrapper entirely
    # (additive-off switch: quota shapes revert to the untyped terminal
    # blocklist re-raise).
    usage_limit_patterns: Annotated[list[str], NoDecode] = Field(
        default=list(DEFAULT_USAGE_LIMIT_PATTERNS),
        description=(
            "Message substrings typed as UsageLimitError (provider "
            "quota windows — 'Token Plan usage limit reached', corpus "
            "2056). Terminal at L1; the dedicated deferral path owns "
            "recovery. Must NOT match bad-params shapes ('invalid "
            "params', corpus 2013) — validated. Empty disables the "
            "typed wrapper."
        ),
    )

    @field_validator(
        "transient_apierror_allowlist",
        "transient_apierror_timeout_patterns",
        "transient_apierror_blocklist",
        "transient_valueerror_patterns",
        "usage_limit_patterns",
        mode="before",
    )
    @classmethod
    def _parse_transient_channel_patterns(cls, value: Any) -> Any:
        """Accept CSV / JSON-array strings and YAML lists for the
        non-status transient-channel pattern fields."""
        return _parse_csv_or_json_list(value)

    @model_validator(mode="after")
    def _validate_timeout_patterns_subset(self) -> "QueueConfig":
        """Timeout-body patterns must be a subset of the allowlist.

        A relayed-timeout pattern present in the allowlist but missing
        here would silently consume the 10-attempt transient budget at
        up to request_timeout (660s) per attempt on the uncapped hot
        path — the exact wall-clock amplification the timeout budget
        exists to prevent. Fail the config load instead.
        """
        allowlist = {p.lower() for p in self.transient_apierror_allowlist}
        stray = [
            p
            for p in self.transient_apierror_timeout_patterns
            if p.lower() not in allowlist
        ]
        if stray:
            raise ValueError(
                f"queue.transient_apierror_timeout_patterns must be a subset "
                f"of queue.transient_apierror_allowlist; stray entries: "
                f"{stray}. Add them to the allowlist or remove them from "
                f"the timeout patterns."
            )
        return self

    @model_validator(mode="after")
    def _validate_usage_limit_disjoint_from_bad_params(self) -> "QueueConfig":
        """Usage-limit patterns must never match bad-params shapes.

        A pattern that substring-matches the corpus-2013 bad-params
        message ("invalid params, tool call result does not follow tool
        call") would type a GENUINE BUG as ``UsageLimitError`` and push
        it into a 6 h auto-retry episode — the exact false-positive the
        dedicated path must never commit. Hard requirement
        (usage-limit-deferral-path W1/W7): fail the config load instead.
        """
        bad_params_shape = (
            "invalid params, tool call result does not follow tool call (2013)"
        )
        overlapping = [
            p
            for p in self.usage_limit_patterns
            if p.lower() in bad_params_shape.lower()
        ]
        if overlapping:
            raise ValueError(
                f"queue.usage_limit_patterns must stay disjoint from the "
                f"bad-params shapes ('invalid params', corpus 2013); these "
                f"entries would type a genuine bug into the 6h usage-limit "
                f"auto-retry: {overlapping}. Remove them."
            )
        return self


class AgentsConfig(BaseSettings):
    """Agents directory configuration."""

    model_config = SettingsConfigDict(env_prefix="AGENTS_")

    directory: str = Field(default="./agents")


# Permissive bool-spelling vocabularies for ``proactive_enabled``.
# Shared by ``CompactionConfig._parse_proactive_enabled`` (the
# field validator — empty/raw env-var normalization) AND
# ``_resolve_proactive_enabled`` (the load_config resolver — the
# only production caller today, but the field validator must stay
# in sync so a direct ``CompactionConfig()`` construction (e.g. a
# test, an internal caller, a future second boot path) does NOT
# diverge from the boot path). Centralized here so the two sites
# cannot drift (cycle-3 cleanup — pre-cycle-3 each site had its
# own copy of these literals; the validator was unaware of the
# resolver's permissiveness and vice-versa).
_PROACTIVE_FALSE_BOOLS: frozenset[str] = frozenset({"0", "false", "no", "off"})
_PROACTIVE_TRUE_BOOLS: frozenset[str] = frozenset({"1", "true", "yes", "on"})


#: The documented default for ``compaction.compact_note_max_chars``
#: (architect §G — the architect's cap is AUTHORITATIVE). It lives HERE,
#: above the class, so the Field default, the resolver and the prose can
#: all name the SAME number instead of restating it.
DEFAULT_COMPACT_NOTE_MAX_CHARS: int = 12000


class CompactionConfig(BaseSettings):
    """Context compaction configuration."""

    model_config = SettingsConfigDict(env_prefix="COMPACTION_")

    enabled: bool = Field(default=True)
    threshold: float = Field(default=0.80, description="Trigger compaction when tokens exceed this fraction of context window")
    recent_message_window: int = Field(default=10, description="Number of most recent boundary GROUPS to keep intact during compaction")
    min_recent_window: int = Field(default=3, description="Hard minimum for recent window during progressive reduction")
    context_window_overrides: dict[str, int] = Field(
        default_factory=dict,
        description=(
            "Per-model context window overrides (model_name_substring -> tokens). "
            "Substring match against the active model name; longest key wins. "
            "Takes priority over the built-in MODEL_CONTEXT_LIMITS registry. "
            "Example: {'vision': 16385} caps any model name containing 'vision'."
        ),
    )

    @field_validator("context_window_overrides")
    @classmethod
    def _validate_overrides(cls, v: dict[str, int]) -> dict[str, int]:
        """Reject empty keys and non-positive values to fail fast on bad config."""
        cleaned: dict[str, int] = {}
        for key, value in v.items():
            if not isinstance(key, str) or not key.strip():
                raise ValueError(
                    f"context_window_overrides keys must be non-empty strings, got {key!r}"
                )
            if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
                raise ValueError(
                    f"context_window_overrides[{key!r}] must be a positive integer, got {value!r}"
                )
            cleaned[key] = value
        return cleaned
    context_window_default: int = Field(
        default=0,
        ge=0,
        description=(
            "Fallback context window used when neither context_window_overrides "
            "nor the built-in MODEL_CONTEXT_LIMITS registry match the active model. "
            "0 = fall through to the hard-coded DEFAULT_CONTEXT_LIMIT (700k)."
        ),
    )
    target_ratio: float = Field(default=0.40, description="Target token usage after compaction as fraction of context window")
    model: str = Field(
        default="",
        description=(
            "Model used by the compaction engine (summarization LLM calls AND "
            "context-window math). Empty = session model (current behavior). "
            "Settable via env COMPACTION_MODEL or YAML compaction.model; "
            "precedence COMPACTION_MODEL > compaction.model, resolved "
            "explicitly in load_config (_resolve_compaction_model), NOT by "
            "pydantic layering. When both this and the legacy "
            "summarization_model alias are set, this field wins."
        ),
    )
    summarization_model: str = Field(default="", description="Legacy alias for ``model``. Kept for backwards compatibility; ignored when ``model`` is set")
    min_messages_before_compaction: int = Field(default=10, description="Minimum number of messages before compaction is considered")
    summarization_chunk_threshold: float = Field(default=0.60, description="Fraction of context window above which summarization uses chunking")

    # ── Compact-note lane (prompt_reload(compact, compact_note)) ──────────────
    # The ONE knob the lane's scope fence allows (architect §G / §C SCOPE 5):
    # ``compact_note_max_chars``. The other relevant number — the 900s
    # deliberate-compact rate limit — is a HARDCODED module constant
    # (``daemon/constants.py``), NOT a knob.
    #
    # B6 (env precedence): pydantic-settings gives INIT KWARGS priority over
    # env vars, so a YAML value would silently defeat an operator's env
    # override. The knob is therefore resolved EXPLICITLY in ``load_config``
    # (env-first) — the ``_resolve_compaction_model`` / ``_resolve_proactive_enabled``
    # pattern — and the resolved value is passed as an init kwarg so
    # pydantic-settings does not re-read the env on the ``load_config`` path
    # (a DIRECTLY constructed ``CompactionConfig()`` — e.g. the one in
    # ``daemon/loader.py`` — DOES honour the env alias).
    compact_note_max_chars: int = Field(
        default=DEFAULT_COMPACT_NOTE_MAX_CHARS,
        ge=1,
        validation_alias=AliasChoices(
            "compact_note_max_chars",
            "COMPACTION_COMPACT_NOTE_MAX_CHARS",
        ),
        description=(
            "Maximum length (characters) of a compact note accepted by "
            "``prompt_reload(compact=True, compact_note=...)``. Default "
            f"{DEFAULT_COMPACT_NOTE_MAX_CHARS} (architect §G — "
            "AUTHORITATIVE). A note over the cap is REFUSED "
            "(``prompt_reload_note_over_cap``) — NEVER silently "
            "truncated. The boundary is INCLUSIVE. Env: "
            "COMPACTION_COMPACT_NOTE_MAX_CHARS."
        ),
    )

    # ── Proactive-compaction kill-switch (Phase 1 of proactive-compaction-fix) ─
    # Single-source flag governing BOTH auto triggers: the pre-dispatch
    # proactive gate (P1) AND the 95% pre-call reactive hook (P1b,
    # ``daemon/graph.py::_maybe_precall_compact_95``) — per ADDENDUM §A.8
    # of ``.agents/shared/planning/proactive-compaction-fix/architecture-recommendation.md``
    # (one feature, one seam, one kill-switch; no second flag). The CLE
    # trigger stays ungated.
    #
    # Widened semantics (live since P1b): the field name says
    # "proactive" but the same flag governs the reactive 95% hook. Name
    # accepted without churn; semantics documented here so the surface
    # is honest about its scope.
    #
    # Default ON (per ADDENDUM §A.2 — supersedes the main body's §3.7
    # OFF default). The env name is intentionally NOT
    # ``COMPACTION_PROACTIVE_ENABLED`` (the section's
    # ``env_prefix="COMPACTION_"``); the
    # ``validation_alias`` keeps the documented
    # ``ENSEMBLE_PROACTIVE_COMPACTION`` env name working without
    # pydantic layering churn. Setting the env to ``"0"`` /
    # ``"false"`` / ``"False"`` / ``"no"`` disables the trigger (the
    # field is parsed through ``_parse_proactive_enabled`` for the
    # documented permissive semantics).
    proactive_enabled: bool = Field(
        default=True,
        validation_alias=AliasChoices(
            "proactive_enabled",
            "ENSEMBLE_PROACTIVE_COMPACTION",
        ),
        description=(
            "Enable the proactive context-compaction trigger. "
            "Default ON. Env: ENSEMBLE_PROACTIVE_COMPACTION (0/false "
            "disables). Governs the P1 pre-dispatch gate AND the P1b "
            "95% pre-call reactive hook (single kill-switch, A.8)."
        ),
    )

    # ── Proactive-skip escalation knob (COMPACTION NEVER-BLOCKED, Verdict A) ──
    # When the proactive trigger has skipped N consecutive times (non-quiescent
    # checkpoint + status-reject + dedup) AND the context keeps growing, the
    # 95% pre-call reactive hook is temporarily lowered from 0.95 to 0.80
    # for that instance until a successful compaction clears the
    # escalation. The sticky window is recorded in
    # ``instance_metadata["compaction_escalation_until"]``; the 95% hook
    # reads it on every invoke. Default 3, env-configurable, OFF (0) disables
    # the escalation entirely. The escalation is a SOFT lowering — it does
    # NOT force-compact; it widens the reactive gate so an injected-heavy
    # instance can shrink before the 95% band is reached. Phase-1 report
    # C-finding noted the absence of a "shrink-before-the-line" path; this
    # knob is the answer.
    proactive_escalate_after: int = Field(
        default=3,
        validation_alias=AliasChoices(
            "proactive_escalate_after",
            "ENSEMBLE_COMPACTION_PROACTIVE_ESCALATE_AFTER",
        ),
        description=(
            "N consecutive proactive skips (status-reject or non-quiescent) "
            "while context keeps growing before the 95% pre-call hook is "
            "temporarily lowered to a lower ratio for this instance. Default 3, env: "
            "ENSEMBLE_COMPACTION_PROACTIVE_ESCALATE_AFTER. 0 disables. Sticky "
            "until a successful compaction clears it; cleared automatically "
            "by the next non-skip proactive success or by the on-invoke "
            "metadata read in _maybe_precall_compact_95."
        ),
    )

    # ── Escape-Hatch Hardening round 2 (2026-10-08) ─────────────────────────
    # Lane 1 fix — consolidate the two duplicated 60s dedup literals
    # (engine + executor) into ONE config-backed constant. Default 60
    # preserves pre-Lane-1 behavior byte-for-byte. Env:
    # ``ENSEMBLE_COMPACTION_DEDUP_WINDOW_S``. Operators tightening the
    # window (e.g. on a flooding rate) see the change in BOTH the
    # engine's ``_is_recently_compacted`` AND the executor's
    # pre-check mirror without a per-site edit.
    dedup_window_s: int = Field(
        default=60,
        ge=0,
        validation_alias=AliasChoices(
            "dedup_window_s",
            "ENSEMBLE_COMPACTION_DEDUP_WINDOW_S",
        ),
        description=(
            "Dedup window in seconds for ``last_compacted_at`` anti-refire. "
            "Engine (``daemon/compaction.py``) + executor pre-check "
            "(``daemon/services/compact_executor.py``) read the same config "
            "value; default 60s. Env: ENSEMBLE_COMPACTION_DEDUP_WINDOW_S. "
            "0 disables the dedup entirely (operator override; NOT recommended "
            "in production — anti-refire becomes a no-op)."
        ),
    )

    # Lane 5 fix — promote the hard-coded 0.80 escalation gate ratio at
    # graph.py:7477 to a config field so operators can tune the
    # widen-band without a code change. Default 0.80 preserves the
    # pre-Lane-5 behavior byte-for-byte. Env:
    # ``ENSEMBLE_COMPACTION_ESCALATION_GATE_RATIO``. Note: there are
    # THREE distinct 0.80s in the compaction subsystem (this field,
    # ``threshold`` above at config.py:878, and the at-risk band at
    # ``daemon/compaction.py`` ``precall_estimate_needs_refresh``
    # ``0.80 * trigger_window`` early-return) — disambiguated in
    # comments at every read site.
    escalation_gate_ratio: float = Field(
        default=0.80,
        ge=0.0,
        le=1.0,
        validation_alias=AliasChoices(
            "escalation_gate_ratio",
            "ENSEMBLE_COMPACTION_ESCALATION_GATE_RATIO",
        ),
        description=(
            "Gate ratio the 95% pre-call reactive hook lowers itself to "
            "when a proactive-skip escalation is active (see "
            "``proactive_escalate_after``). Default 0.80, env: "
            "ENSEMBLE_COMPACTION_ESCALATION_GATE_RATIO. Range (0,1]. "
            "Operators can raise the bar (e.g. 0.85) to widen the "
            "escalation further or lower it (e.g. 0.70) to widen more. "
            "Distinct from the engine's normal ``threshold`` (which "
            "governs the auto-path gate at the engine level)."
        ),
    )

    # Lane 3 fix — estimator realism knobs for non-text content blocks.
    # Pre-Lane-3 the loader's ``estimate_messages_tokens`` measured
    # dict-content blocks ONLY by ``block.get("text", "")`` — image /
    # file / audio blocks counted ≈ 0 tokens, which understated the
    # true provider-billed payload. Lane 3 adds per-block-type token
    # weights so the engine's gate math reflects reality.
    #
    # Defaults are calibrated against OpenAI's published provider-side
    # image-token pricing as of 2026-10-08 (gpt-4o family:
    # low=85, high=170 base; per-1024-tile detail costs are absorbed
    # in the high tier; "auto"/heuristic detail lands at high by
    # default for most client SDKs). The numbers are conservative
    # (image_high=170 is the documented base for sized tiles); a
    # tightening operator can raise image_high to estimate the worst
    # case or lower it for a more aggressive compaction ceiling.
    image_block_tokens: int = Field(
        default=170,
        ge=0,
        validation_alias=AliasChoices(
            "image_block_tokens",
            "ENSEMBLE_COMPACTION_IMAGE_BLOCK_TOKENS",
        ),
        description=(
            "Token estimate per image-type content block (Anthropic / "
            "OpenAI chat `image_url` blocks). Pre-Lane-3 these counted "
            "as ≈ 0 tokens via the loader's ``block.get('text', '')`` "
            "shortcut. Default 170 (OpenAI documented base for tiled "
            "images; high detail). Env: "
            "ENSEMBLE_COMPACTION_IMAGE_BLOCK_TOKENS."
        ),
    )
    file_block_tokens: int = Field(
        default=100,
        ge=0,
        validation_alias=AliasChoices(
            "file_block_tokens",
            "ENSEMBLE_COMPACTION_FILE_BLOCK_TOKENS",
        ),
        description=(
            "Token estimate per file-type content block (PDF / file "
            "blocks attached via OpenAI / Anthropic file tools). Pre- "
            "Lane-3 these counted as ≈ 0 tokens. Default 100 reflects "
            "the per-block overhead + a small body heuristic. Env: "
            "ENSEMBLE_COMPACTION_FILE_BLOCK_TOKENS."
        ),
    )
    audio_block_tokens: int = Field(
        default=100,
        ge=0,
        validation_alias=AliasChoices(
            "audio_block_tokens",
            "ENSEMBLE_COMPACTION_AUDIO_BLOCK_TOKENS",
        ),
        description=(
            "Token estimate per audio-type content block (input_audio "
            "blocks for OpenAI realtime / audio-preview). Pre-Lane-3 "
            "these counted as ≈ 0 tokens. Default 100 reflects a per- "
            "second approximation; provider billing is per-second of "
            "audio but we accept a flat estimate for compaction math. "
            "Env: ENSEMBLE_COMPACTION_AUDIO_BLOCK_TOKENS."
        ),
    )

    # Lane 2 fix — token-aware floor parameters. The
    # ``last_k_floor`` is the rock-bottom retained tail length
    # the iterative halving terminates at (default 4 messages;
    # preserves the last user message + 3 AI turns of context
    # which is the operator's minimum useful history). The
    # ``floor_max_halvings`` bounds the halving loop (default
    # 8; geometric convergence from 320 → 160 → 80 → 40 → 20
    # → 10 → 5 → 4 = 7 iterations; 8 leaves headroom).
    last_k_floor: int = Field(
        default=4,
        ge=1,
        validation_alias=AliasChoices(
            "last_k_floor",
            "ENSEMBLE_COMPACTION_LAST_K_FLOOR",
        ),
        description=(
            "Rock-bottom retained tail length for the token-aware "
            "floor halving loop (Lane 2). Default 4 messages; "
            "operator can raise (keep more history) or lower "
            "(more aggressive shrink). Env: "
            "ENSEMBLE_COMPACTION_LAST_K_FLOOR."
        ),
    )
    floor_max_halvings: int = Field(
        default=8,
        ge=1,
        validation_alias=AliasChoices(
            "floor_max_halvings",
            "ENSEMBLE_COMPACTION_FLOOR_MAX_HALVINGS",
        ),
        description=(
            "Maximum halving iterations the token-aware floor will "
            "perform (Lane 2). Default 8; geometric convergence "
            "from a half-tail of 320 reaches the last_k_floor in "
            "≤ 7 halvings. Env: "
            "ENSEMBLE_COMPACTION_FLOOR_MAX_HALVINGS."
        ),
    )

    @field_validator("proactive_enabled", mode="before")
    @classmethod
    def _parse_proactive_enabled(cls, value: Any) -> Any:
        """Permissive bool parser for ``ENSEMBLE_PROACTIVE_COMPACTION``.

        Bare ``KEY=`` lines in ``.env`` reach pydantic as the empty
        string. Pre-cycle-3 the validator normalized empty →
        ``None`` (pydantic treats ``None`` as an explicit value and
        raises ``bool_type`` validation error — boot crashes).
        Cycle 3 / W-1 fix: empty / whitespace-only values are
        normalized to the documented ``True`` default DIRECTLY so a
        direct ``CompactionConfig()`` construction (test, internal
        caller, future boot path) does NOT diverge from the
        resolver path. ``"0"`` / ``"false"`` / ``"no"`` /
        ``"off"`` (any case) → False; ``"1"`` / ``"true"`` /
        ``"yes"`` / ``"on"`` → True; non-empty unrecognized strings
        pass through (pydantic raises a clear type error so a typo
        is caught at startup).

        The spellings live in module-level
        :data:`_PROACTIVE_TRUE_BOOLS` / :data:`_PROACTIVE_FALSE_BOOLS`
        — shared with :func:`_resolve_proactive_enabled` so the
        field validator cannot drift from the resolver.
        """
        if value is None or (isinstance(value, str) and not value.strip()):
            # Empty / whitespace-only → documented ON default.
            # Returning the default explicitly (rather than ``None``)
            # is required: in a ``mode="before"`` validator, ``None``
            # is an EXPLICIT value (pydantic treats it as a user-set
            # value and applies the field type check), NOT a signal
            # to fall back to the Field default. The resolver at
            # :func:`_resolve_proactive_enabled` has the same
            # empty-string normalization contract — this validator
            # mirrors it so a direct ``CompactionConfig()``
            # construction (bypassing ``load_config``) does NOT
            # crash boot with a stray ``.env`` ``KEY=`` line.
            return True
        if isinstance(value, str):
            v = value.strip().lower()
            if v in _PROACTIVE_FALSE_BOOLS:
                return False
            if v in _PROACTIVE_TRUE_BOOLS:
                return True
            # Anything else is passed through; pydantic raises.
        return value

    # ── Adaptive LLM timeout (Phase 1 / WS-3) ──────────────────────────────────
    # Adaptive formula (per-call): ``min(cap, base + (tokens/100_000)*per_100k)``
    # applied at every ``_call_summarization_llm`` site. Replaces the prior
    # hard-coded ``timeout=30.0`` literal so merge/condense prompts (tiny)
    # get the base timeout instead of an oversized conversation-scale cap.
    timeout_base_s: float = Field(
        default=90.0,
        description=(
            "Adaptive LLM timeout base (seconds) for the per-call summarization "
            "wait. Combined with tokens-estimated scaling; result is min'd "
            "against timeout_cap_s. Default 90s replaces the prior 30s literal."
        ),
    )
    timeout_per_100k_tokens_s: float = Field(
        default=60.0,
        description=(
            "Adaptive LLM timeout scaling: extra seconds added per 100,000 "
            "tokens of the prompt being sent. Default 60s/100k."
        ),
    )
    timeout_cap_s: float = Field(
        default=300.0,
        description=(
            "Hard ceiling for the adaptive per-call LLM timeout (seconds). "
            "Default 300s."
        ),
    )
    timeout_facade_margin_s: float = Field(
        default=5.0,
        description=(
            "Wall-clock margin (seconds) added to the inner per-call cap when "
            "threaded into the HA failover facade's ``wall_clock_cap_s``. "
            "PINNED to 5s by architect §9.8 so tenacity retries stay inside "
            "the outer cap and the site-level TimeoutError trips first."
        ),
    )
    operation_budget_s: float = Field(
        default=300.0,
        description=(
            "Whole-operation budget (seconds) spanning all chunk calls in a "
            "single ``_summarize_chunked`` run. Cumulative clock enforced as "
            "a shared deadline around the parallel batch pool; on expiry the "
            "engine cancels in-flight batches, keeps the completed "
            "summaries, and proceeds to the partial/truncate fallback. The "
            "deadline lives entirely inside ``_summarize_chunked`` — never "
            "between the two ``aupdate_state`` persistence calls."
        ),
    )
    chunk_concurrency: int = Field(
        default=3,
        ge=1,
        le=32,
        description=(
            "Max batch-summarization calls running in parallel inside one "
            "chunked ``_summarize_chunked`` run (asyncio.Semaphore bound "
            "around the batch pool). 1 = effectively serial (pre-parallel "
            "behavior). Env knob: COMPACTION_CHUNK_CONCURRENCY (this config "
            "block's env_prefix; env-only — no yaml for this knob). Default "
            "3 is the conservative leader decision for local LLM proxies "
            "with no backup URL: N-way parallelism multiplies in-flight "
            "tenacity retries (worst case N x transient_max) against a "
            "single endpoint. Batches are independent (static per-batch "
            "prompt; merge runs after the pool), so this is a pure "
            "throughput ceiling."
        ),
    )


class SlashCommandConfig(BaseSettings):
    """Slash-command subsystem configuration (Phase 1 / WS-7).

    Surfaced to the operator via ``SLASH_COMMANDS_*`` environment variables.
    A later phase (compact_executor / command_dispatcher) consumes this
    config; engine code paths do NOT read it. Exact names here are a contract.
    """

    model_config = SettingsConfigDict(env_prefix="SLASH_COMMANDS_")

    enabled: bool = Field(
        default=True,
        description=(
            "Master switch. False disables slash-command parsing entirely — "
            "messages starting with / are treated as plain text (used as the "
            "kill-switch and for the WS-8 'no regression when feature off' "
            "test)."
        ),
    )
    escape_prefix: str = Field(
        default="//",
        description=(
            "Escape prefix checked BEFORE the leading / parse. Leading ``//`` "
            "strips one / and treats the rest as plain text (Slack convention, "
            "architect O-B1 ratified)."
        ),
    )
    min_interval_s: int = Field(
        default=10,
        description=(
            "Per-instance rate-limit minimum interval (seconds). The O-B13 "
            "abuse guard — second POST inside this window returns "
            "``rate_limited``. Checked BEFORE ExecutionGate acquisition."
        ),
    )
    noop_floor_ratio: float = Field(
        default=0.05,
        description=(
            "Executor noop floor as fraction of the resolved per-instance "
            "context window. Estimated tokens below this ratio of the window "
            "→ ``success + noop + reason=below_floor``; engine never invoked. "
            "5% is a tuning guess (architect §2: 'expect adjustment')."
        ),
    )
    state_ttl_s: int = Field(
        default=600,
        description=(
            "TTL (seconds) for in-memory command-state entries used by the "
            "GET ``/commands/active`` fallback. Mirrors the ``ttl_seconds`` "
            "field on the POST command-ack envelope."
        ),
    )
    max_state_per_instance: int = Field(
        default=20,
        description=(
            "Maximum number of terminal command-state entries retained in "
            "the daemon-wide ring per instance. Once the bound is reached, "
            "oldest terminal entry is evicted (LRU)."
        ),
    )


class ServiceToolConfig(BaseModel):
    """Knobs for the ``service`` tool category (service-tool Phase 1).

    Mounted on :class:`ServicesConfig` as ``service_tool`` so the
    operator surface is ``services.service_tool.*`` (yaml) and the
    ``ENSEMBLE_SERVICE_TOOL_*`` env family (resolved explicitly in
    :func:`load_config` — the init-kwarg-beats-env inversion trap is
    closed the same way as ``compaction.proactive_enabled``).

    A8 naming note: the reconciliation cadence is NOT a member here —
    it is the flat sibling field
    ``ServicesConfig.service_tool_reconcile_interval_seconds``
    (house ``{name}_interval_seconds`` convention, real
    ``Field(ge=1)`` fail-fast, read directly by the api lifespan —
    precedent ``eligible_pending_sweep_interval_seconds`` /
    ``job_lock_sweep_interval_seconds``).
    """

    enabled: bool = Field(
        default=True,
        description=(
            "Service-tool kill-switch (ENSEMBLE_SERVICE_TOOL_ENABLED, "
            "default ON). OFF = byte-identical pre-feature behavior: "
            "the ServiceToolManager gate is closed and the "
            "ServiceReconciliationService never starts. Restart to "
            "flip (resolved once at config-load time)."
        ),
    )
    max_concurrent: int = Field(
        default=10,
        ge=1,
        description=(
            "Daemon-global cap on concurrent (starting|running) "
            "services (ENSEMBLE_SERVICE_TOOL_MAX_CONCURRENT, default "
            "10 — matches the proc_tools MAX_PROCESSES_PER_INSTANCE "
            "precedent). Enforced by ServiceToolManager.start BEFORE "
            "the spawn; the value is fail-fast at boot via ge=1."
        ),
    )


class ServicesConfig(BaseSettings):
    """Worker pool and background service configuration."""

    model_config = SettingsConfigDict(env_prefix="SERVICES_")

    stale_task_recovery_interval: int = Field(
        default=60,
        description="How often to check for stale tasks and recover them (seconds)."
    )

    # ── RAG dependency health probe (Leg A — the in-daemon job) ──────
    # The probe's OWN tick, in seconds, on the maintenance fast-tick
    # lane (design §2.2/E3). This is the per-job ``check_interval_seconds``
    # AND the ``min_interval_hours`` floor source (interval/3600) for the
    # ``rag_health_probe`` registration in ``daemon/manager.py``. The
    # kill switch is separate: ENSEMBLE_RAG_HEALTH_PROBE_ENABLED=0
    # unregisters the job entirely (the boot gate RAG_IS_REQUIRED is
    # UNTOUCHED by this job — it keeps its strict preflight semantics).
    rag_health_probe_interval_seconds: int = Field(
        default=60,
        gt=0,
        description=(
            "Seconds between RAG dependency health-probe cycles (the "
            "in-daemon Leg A job on the maintenance fast-tick lane). "
            "Default 60. Env override: SERVICES_RAG_HEALTH_PROBE_INTERVAL_SECONDS."
        ),
    )

    # Task timeout and retry configuration
    task_timeout_minutes: float = Field(
        default=125.0,
        description=(
            "Maximum time a task can run before being cancelled (minutes). "
            "This is the OUTER ceiling enforced via CancellationToken; "
            "should be >= graph_timeout_minutes + small grace. Set to 0 to "
            "disable timeout."
        )
    )
    max_task_retries: int = Field(
        default=3,
        description="Maximum number of retry attempts for failed/timed-out tasks. Set to 0 to disable retries."
    )
    task_retry_backoff_base: int = Field(
        default=60,
        description="Base delay for exponential backoff between retries (seconds). Actual delay: base * 2^retry_count."
    )
    task_retry_backoff_max: int = Field(
        default=3600,
        description="Maximum delay between retries (seconds). Default: 1 hour."
    )
    # Dedicated usage-limit deferral path timing
    # (docs/plans/usage-limit-deferral-path.md W7). The window is the
    # RETRY HORIZON (anchor + deadline), not a timeout value — attempts
    # still fail in ~seconds; patience lives between tasks.
    usage_limit_window_seconds: int = Field(
        default=21600,
        description=(
            "Usage-limit episode horizon in seconds from the first "
            "quota sighting (anchor). 6h default — quota windows reset "
            "on the provider's schedule. Inside the window deferrals "
            "are budget-free; past it the episode terminalizes with "
            "exactly one report."
        ),
    )
    usage_limit_retry_delays_seconds: list[int] = Field(
        default=[180, 300, 600, 900],
        description=(
            "Usage-limit wake schedule step delays in seconds "
            "(3m, 5m, 10m; the final entry is the repeating cap "
            "beyond the listed slots). Elapsed-derived from the "
            "anchor, so restarts resume the window instead of "
            "restarting it."
        ),
    )
    # NOTE: unlike the queue pattern lists (where an explicitly-empty
    # list means "disable"), an EMPTY delay list is NOT a valid disable
    # switch — the schedule function requires non-empty positive
    # delays, and an empty list would strand quota-hit tasks RUNNING
    # with no retry and no terminal. Disabling the whole path is done
    # via queue.usage_limit_patterns: []. Validated below.
    usage_limit_retry_jitter_fraction: float = Field(
        default=0.1,
        description=(
            "Per-wake jitter for the usage-limit schedule, as a "
            "fraction of the slot's step delay (herd decoupling). "
            "The result is clamped to never schedule before "
            "now + 30s."
        ),
    )
    stale_task_cancel_grace_seconds: int = Field(
        default=30,
        description=(
            "Seconds to wait for graceful shutdown after requesting task "
            "cancellation in stale task recovery. Increased from 10s to 30s "
            "so a long-running graph can flush its final checkpoint token "
            "before the recovery sweeper force-cancels and creates a retry."
        ),
    )
    stale_task_recovery_threshold_minutes: int = Field(
        default=10,
        description=(
            "Minutes after which a RUNNING task is considered stale and "
            "recovered (transitioned to CANCELLED, with a retry task). "
            "Sized to limit how long sibling tasks for the same instance "
            "are blocked when a worker crashes (Fix B makes sibling-block "
            "the dominant visible symptom). Lower than task_timeout_minutes. "
            "Increased from 5 to 10 min to accommodate the longer 2h graph "
            "ceiling; the task's heartbeat is still refreshed every 30s so a "
            "live task's heartbeat is at most one interval old."
        ),
    )
    # Phase 3 (defer-seam bugfix, F5/F10) — periodic drift
    # reconciler interval. The reconciler detects and repairs
    # ``job_queue_items`` ↔ ``task`` drift states that arise at
    # runtime (P1 stuck pending, F10 zombie task). Bypasses the
    # ``MaintenanceService._is_idle`` gate — drift appears *during*
    # active work, which is precisely when the idle-gated loop skips.
    drift_reconcile_interval_seconds: int = Field(
        default=300,
        description=(
            "Interval (seconds) for the periodic dual-table drift "
            "reconciler (F5/F10). Default 300s (5min) — drift is rare "
            "so a slower cadence keeps the logs quiet."
        ),
    )
    # Phase 2 (pause-report-recovery, task 2.6): the periodic
    # ``ReportDeliveryRecoveryService`` sweep. S-e defaults —
    # tunable per-lane kill-switches; disabled → zero behavior
    # change.
    report_delivery_recovery_enabled: bool = Field(
        default=True,
        description=(
            "Master kill-switch for the periodic "
            "ReportDeliveryRecoveryService. When False the service "
            "is not constructed and the crash-recovery endpoint is "
            "unavailable. Defaults to True (S-e)."
        ),
    )
    report_delivery_recovery_interval_seconds: int = Field(
        default=300,
        description=(
            "Periodic sweep interval (seconds) for the "
            "ReportDeliveryRecoveryService. Default 300s (5min). "
            "S-e recommended default; tunable via env."
        ),
    )
    report_delivery_recovery_age_bound_minutes: int = Field(
        default=10,
        description=(
            "Minimum age before a DEFERRED / PENDING row is eligible "
            "for recovery (Lanes 1, 3, 4). Default 10 minutes."
        ),
    )
    report_delivery_recovery_batch_cap: int = Field(
        default=100,
        description=(
            "Maximum rows per lane per run (batch cap — MVP growth "
            "rule). Remainder logged and re-claimed next cycle."
        ),
    )
    report_delivery_recovery_retry_minutes: int = Field(
        default=1,
        description=(
            "Lane 4 retry interval (rows stamped "
            "recovery_attempted_at younger than this are skipped). "
            "S-e proposed default; flagged as proposed default."
        ),
    )
    report_delivery_recovery_lane_deferred: bool = Field(
        default=True,
        description=(
            "Lane 1 (DEFERRED rows for non-terminal parents) "
            "per-lane kill-switch. Gated by "
            "has_instance_busy(parent_id), no age bound — age "
            "filtering lives on Lanes 3+4. Defaults to True."
        ),
    )
    report_delivery_recovery_lane_no_row_backstop: bool = Field(
        default=True,
        description=(
            "Lane 2 (no-row backstop, C3 designed query) per-lane "
            "kill-switch. Defaults to True (the ONLY net under "
            "FM-11)."
        ),
    )
    report_delivery_recovery_lane_pending_age: bool = Field(
        default=True,
        description=(
            "Lane 3 (age-bounded PENDING, permanent W9) per-lane "
            "kill-switch. Defaults to True."
        ),
    )
    report_delivery_recovery_lane_recovery_retry: bool = Field(
        default=True,
        description=(
            "Lane 4 (recovery_attempted_at retry, permanent "
            "W9/FM-13) per-lane kill-switch. Defaults to True."
        ),
    )
    report_delivery_recovery_lane_orphan: bool = Field(
        default=True,
        description=(
            "Lane 5 (ORPHAN — terminal parents, W1) per-lane "
            "kill-switch. Defaults to True (NEVER silent — terminal-"
            "parent rows always reach a structured disposition)."
        ),
    )
    report_delivery_recovery_lane_stuck_wake: bool = Field(
        default=True,
        description=(
            "Lane 6 (stuck_wake heal — Block-1 G4 merge-gate) "
            "per-lane kill-switch. Defaults to True; the lane "
            "force-cancels a dead-worker wake task whose worker "
            "died with the daemon (F-1 epoch-belt preserves the "
            "wake row + the marker row + the RUNNING task status, "
            "but the per-instance busy guard at "
            "task/repository.py:2648-2650 blocks new claims until "
            "the stale-task-recovery F-1 boot_epoch amendment at "
            "task/repository.py:3411 elapses — typically after the "
            "parent has been wedged in waiting_children for the full "
            "F-1 15-minute DEFAULT_STALE_THRESHOLD_MINUTES). Setting "
            "this to False (env "
            "ENSEMBLE_REPORT_DELIVERY_RECOVERY_LANE_STUCK_WAKE=0) "
            "restores the pre-fix behavior — the wedge heals via "
            "stale_task_recovery once the F-1 boot_epoch amendment "
            "elapses, but the parent stays wedged for that "
            "interval. Production should leave this True (the lane "
            "is the heal frontier for the captured wedge shape)."
        ),
    )
    # Lane 7 (Proposal B PR3) — the mission-commission reconciliation
    # sweep. The lane is the ESCAPE VALVE for the "eternal mission"
    # class: an outstanding commission whose commissioned work will
    # never produce a report holds its mission open forever. The lane
    # is mode-gated by the EXISTING ``ENSEMBLE_MISSION_RECORDS`` ladder
    # (off → not queried / dry → detect + counters, zero writes /
    # enforce → writes) — there is NO second mode knob.
    report_delivery_recovery_lane_mission_reconciliation: bool = Field(
        default=True,
        description=(
            "Lane 7 (mission-commission reconciliation — Proposal B "
            "PR3) per-lane kill-switch. The lane resolves the "
            "provably-dead outstanding commissions to 'abandoned' (and "
            "the provably-delivered ones to 'satisfied') so the "
            "settle-hold can release. Its OWN posture is fail-MISS: "
            "every probe error HOLDS the row. Defaults to True; the "
            "ENSEMBLE_MISSION_RECORDS mode ladder still gates it (off → "
            "the lane is not even queried, dry → counters only, no "
            "writes)."
        ),
    )
    report_delivery_recovery_lane_wc_orphan_detector: bool = Field(
        default=True,
        description=(
            "wi-1fbee2ec PART 4 — the WC-orphan DETECTOR lane "
            "(observability-only; sweep-side per D2 ruling (a)). "
            "Fires a structured log + counter for every non-root "
            "WAITING_CHILDREN instance whose nearest non-WC "
            "ancestor (the chain's structural authority) is "
            "TERMINAL — the direct shape (WC child of a terminal "
            "parent) and the pure-WC-grandchildren sub-shape (a WC "
            "chain under a terminal root). NO lane sees these "
            "shapes today (healer roots-only; RDRS L2 excludes "
            "terminal parents; L5 sees only existing DEFERRED "
            "rows). DETECTION ONLY — never acts, never revives, "
            "never writes instance state; disposition is surfaced "
            "for the operator / a future lane. Default True "
            "(never-silent posture); env "
            "SERVICES_REPORT_DELIVERY_RECOVERY_LANE_WC_ORPHAN_"
            "DETECTOR=0 disables."
        ),
    )
    report_delivery_recovery_mission_commission_ttl_seconds: int = Field(
        default=21600,
        ge=1,
        description=(
            "The commission TTL horizon in seconds — the sweep's "
            "time-bounded fail-MISS backstop. Past this horizon AND "
            "with a SUCCESSFUL 'not live' liveness probe, an "
            "unprovable outstanding commission resolves to 'abandoned' "
            "loudly; a liveness-probe ERROR still holds at any age. "
            "Default 21600s (6h) — the same horizon family as "
            "MISSION_LIVE_ORPHAN_TIMEOUT_SECONDS BY DEFAULT (both "
            "default to 6 h), but independently tunable: this TTL MAY "
            "diverge from the guard's fixed constant. The "
            "ENSEMBLE_MISSION_COMMISSION_TTL_SECONDS env knob "
            "overrides this value (the operator lever; the operator "
            "typo convention: an invalid value warns and falls back to "
            "the default, never raising)."
        ),
    )
    # Satellites promote-time ROLL retry (roll-silent-exit fix plan §4,
    # DD3/DD8). The in-roll collision retry (ghost-window ``already-exists``)
    # uses these bounds; the defaults live in
    # ``daemon.satellites.backoff.RollRetryParams`` as well — keep them in sync.
    satellites_roll_retry_max_attempts: int = Field(
        default=6,
        ge=1,
        le=64,
        validation_alias=AliasChoices(
            "satellites_roll_retry_max_attempts",
            "ENSEMBLE_SATELLITES_ROLL_RETRY_MAX_ATTEMPTS",
        ),
        description=(
            "Total start attempts for ONE in-roll collision "
            "(the first attempt included; 1 = no retry). Default 6."
        ),
    )
    satellites_roll_retry_base_delay_s: float = Field(
        default=0.5,
        ge=0.0,
        validation_alias=AliasChoices(
            "satellites_roll_retry_base_delay_s",
            "ENSEMBLE_SATELLITES_ROLL_RETRY_BASE_DELAY_S",
        ),
        description="First wait (seconds) before the second attempt. Default 0.5.",
    )
    satellites_roll_retry_factor: float = Field(
        default=2.0,
        ge=1.0,
        validation_alias=AliasChoices(
            "satellites_roll_retry_factor",
            "ENSEMBLE_SATELLITES_ROLL_RETRY_FACTOR",
        ),
        description="Wait growth factor (exponential). Default 2.0.",
    )
    satellites_roll_retry_per_wait_cap_s: float = Field(
        default=5.0,
        ge=0.0,
        validation_alias=AliasChoices(
            "satellites_roll_retry_per_wait_cap_s",
            "ENSEMBLE_SATELLITES_ROLL_RETRY_PER_WAIT_CAP_S",
        ),
        description="Per-wait ceiling (seconds). Default 5.0.",
    )
    satellites_roll_retry_total_cap_s: float = Field(
        default=20.0,
        ge=0.0,
        validation_alias=AliasChoices(
            "satellites_roll_retry_total_cap_s",
            "ENSEMBLE_SATELLITES_ROLL_RETRY_TOTAL_CAP_S",
        ),
        description="Cumulative wait ceiling (seconds) per collision. Default 20.0.",
    )
    # Satellites re-ensure monitor (roll-silent-exit fix plan §4, DD9 — G8).
    # DEFAULT ON: the boot ensure is no longer the only chance a managed
    # satellite gets. The monitor loop re-runs the ensure with a bounded
    # backoff while the kingdom-node is up; the kill switch below turns the
    # whole loop off (one INFO log at boot, no audit rows).
    satellites_reensure_enabled: bool = Field(
        default=True,
        validation_alias=AliasChoices(
            "satellites_reensure_enabled",
            "ENSEMBLE_SATELLITES_REENSURE",
        ),
        description=(
            "Master kill-switch for the satellites re-ensure monitor. "
            "When False (or when ENSEMBLE_SATELLITES_REENSURE carries a "
            "house false token — 0/false/no/off) the monitor loop never "
            "starts: one INFO log at boot, no audit rows. Defaults to True."
        ),
    )

    @field_validator("satellites_reensure_enabled", mode="before")
    @classmethod
    def _coerce_reensure_switch(cls, value: Any) -> Any:
        """The house false-token rule (mirrors ``identity.FALSE_SWITCH_TOKENS``).

        ``0`` / ``false`` / ``no`` / ``off`` ⇒ OFF; ``1`` / ``true`` / ``yes``
        / ``on`` ⇒ ON; anything else (an operator typo) falls back to the
        DEFAULT (ON) and NEVER raises — a bad knob must not wedge the boot.
        """
        if value is None:
            return True
        if isinstance(value, bool):
            return value
        token = str(value).strip().lower()
        if not token:
            return True
        if token in ("0", "false", "no", "off"):
            return False
        return True
    satellites_reensure_initial_delay_s: float = Field(
        default=45.0,
        ge=0.0,
        validation_alias=AliasChoices(
            "satellites_reensure_initial_delay_s",
            "ENSEMBLE_SATELLITES_REENSURE_INITIAL_DELAY_S",
        ),
        description=(
            "Delay (seconds) before the monitor's first tick — the boot "
            "ensure gets the head start. Default 45.0."
        ),
    )
    satellites_reensure_interval_s: float = Field(
        default=30.0,
        ge=1.0,
        validation_alias=AliasChoices(
            "satellites_reensure_interval_s",
            "ENSEMBLE_SATELLITES_REENSURE_INTERVAL_S",
        ),
        description="Monitor tick interval (seconds). Default 30.0.",
    )
    satellites_reensure_base_backoff_s: float = Field(
        default=2.0,
        ge=0.0,
        validation_alias=AliasChoices(
            "satellites_reensure_base_backoff_s",
            "ENSEMBLE_SATELLITES_REENSURE_BASE_BACKOFF_S",
        ),
        description=(
            "First backoff wait (seconds) before a re-ensure attempt; each "
            "further attempt doubles it (x2). Default 2.0."
        ),
    )
    satellites_reensure_max_backoff_s: float = Field(
        default=120.0,
        ge=0.0,
        validation_alias=AliasChoices(
            "satellites_reensure_max_backoff_s",
            "ENSEMBLE_SATELLITES_REENSURE_MAX_BACKOFF_S",
        ),
        description="Per-wait backoff ceiling (seconds). Default 120.0.",
    )
    satellites_reensure_max_attempts: int = Field(
        default=5,
        ge=1,
        le=64,
        validation_alias=AliasChoices(
            "satellites_reensure_max_attempts",
            "ENSEMBLE_SATELLITES_REENSURE_MAX_ATTEMPTS",
        ),
        description=(
            "Bounded attempts per re-ensure cycle; the cap burns into a "
            "LOUD `reensure:exhausted` row + alarm, then a cooldown. Default 5."
        ),
    )
    satellites_reensure_cooldown_s: float = Field(
        default=600.0,
        ge=0.0,
        validation_alias=AliasChoices(
            "satellites_reensure_cooldown_s",
            "ENSEMBLE_SATELLITES_REENSURE_COOLDOWN_S",
        ),
        description=(
            "Cooldown (seconds) after an exhaustion: the monitor stands down "
            "for this long, then starts a FRESH cycle of N attempts. Default 600.0."
        ),
    )
    stale_pause_sweep_enabled: bool = Field(
        default=True,
        description=(
            "Master kill-switch for the stale-pause backstop sweep "
            "(StalePauseSweepService). When False the service is not "
            "constructed and the boot pass is skipped. Defaults to True."
        ),
    )
    # Legacy Q&A template conversion kill switch (S2). When False every
    # stored-template view on the public lane serves the typed notice
    # `legacy_view_unconvertible` (reason `conversion_disabled`) — never
    # raw template bytes, never a crash. F1/F1′ (shell pages) are
    # unaffected.
    legacy_qa_template_conversion_enabled: bool = Field(
        default=True,
        description=(
            "Master kill-switch for the lazy legacy-Q&A-template "
            "conversion seam (S2). When False the conversion is disabled "
            "and stored-template views serve the typed notice "
            "`legacy_view_unconvertible` (reason `conversion_disabled`). "
            "Defaults to True."
        ),
    )
    stale_pause_sweep_interval_seconds: int = Field(
        default=300,
        ge=1,
        description=(
            "Periodic sweep interval (seconds) for the stale-pause "
            "backstop. Default 300s (5min) — mirrors the "
            "report-delivery-recovery cadence."
        ),
    )
    stale_pause_sweep_age_bound_seconds: int = Field(
        default=7200,
        ge=0,
        description=(
            "Minimum age (seconds) a PAUSED instance must reach before "
            "the stale-pause sweep considers it stranded. The bound is "
            "measured on the PAUSE-CAUSE MARKER's ``paused_at`` — the "
            "moment the QUESTION pause parked the instance "
            "(``instances.metadata['question_paused']['paused_at']``; "
            "the selector filters on that value and uses the "
            "``instances.paused_at`` column only for ORDER BY). This "
            "knob decides 'stranded vs deliberately parked': a "
            "deliberate pause carries a tombstone instead of a "
            "question marker and is never swept. Default 7200s = 2h — "
            "comfortably longer than any legitimate 'waiting for the "
            "user's answer' window, and longer than the question "
            "wedge-guard's own escalation horizon."
        ),
    )
    stale_pause_sweep_batch_cap: int = Field(
        default=100,
        ge=1,
        description=(
            "Maximum candidates per sweep run (batch cap). Remainder is "
            "picked up on the next cycle."
        ),
    )
    drift_reconcile_min_pending_age_seconds: int = Field(
        default=300,
        description=(
            "Minimum age (seconds) for a PENDING task to be "
            "considered drift-eligible by the reconciler. Tasks "
            "younger than this are left alone to avoid racing with "
            "a freshly-enqueued worker. Default 300s = 5 minutes."
        ),
    )
    # Pattern (f) — orphan ACTIVE JobItem recovery
    # (``.agents/shared/planning/orphan-active-job-recovery/``,
    # 802095d8 incident). The ``active`` JobItem that has NO
    # ``task`` rows AND an alive/stale instance is the
    # restart-orphan signature: no Task is linked to the JobItem
    # via ``work_id``, so the JobItem is now ``active`` with
    # nothing to drive it forward. The reconciler Pattern (f1)
    # finalizes such JobItems to ``admission_state='dead'``
    # (DEAD) — distinct from Pattern (a)'s ``failed`` outcome.
    # The 15-minute default
    # matches the leader's design: long enough to absorb a normal
    # claim cycle (the existing P1 / Pattern (a) 5-minute default
    # for stuck PENDING tasks is the tighter window, but orphan
    # active jobs are a structural-inconsistency class and need a
    # wider grace to avoid racing with a healthy ``active`` job
    # that just happens to have a slow Task-side enqueue).
    drift_reconcile_min_orphan_age_seconds: int = Field(
        default=900,
        ge=1,
        description=(
            "Minimum age (seconds) of an orphan ACTIVE JobItem "
            "(active JobItem + no Task rows + alive instance) "
            "before Pattern (f1) finalizes it as DEAD. JobItems "
            "younger than this are left alone to avoid racing "
            "with a healthy active job whose Task row is still "
            "being enqueued. Default 900s = 15 minutes — wide "
            "enough to absorb a normal enqueue-to-claim cycle "
            "but short enough to surface a true restart-orphan "
            "within one reconciler cycle (5-minute default cadence)."
        ),
    )
    # Pattern (f1) subtree-alive guard — tree-activity window
    # (f1-misfire batch, incident 2026-08-31, JobItem 69a34b35).
    # ``last_activity_at`` freezes on waiting_children parents, so
    # the guard aggregates MAX(last_activity_at) over the whole
    # permanent lineage: a tree with activity inside this window is
    # ALIVE and must never be DEAD-finalized by f1, even when no
    # Task links to the JobItem via work_id. Also gated by the
    # ENSEMBLE_ORPHAN_F1_ENABLED kill-switch (env-only, default ON).
    f1_tree_activity_max_age_seconds: int = Field(
        default=900,
        ge=1,
        description=(
            "Subtree-alive window (seconds) for Pattern (f1)'s "
            "tree guard: when the JobItem's lineage tree reports "
            "MAX(last_activity_at) within this window, the f1 "
            "DEAD finalize is skipped (live work exists under a "
            "different work_id — the f1-misfire class). Default "
            "900s = 15 minutes, matching the f1 grace."
        ),
    )
    # Pattern (h) — zombie-ACTIVE JobItem close (wi-78967dba,
    # 2026-10-31). A task-kind JobItem whose backing Task reached an
    # organic terminal verdict but whose admission finalize was
    # missed (driving instance RUNNING-stalled) is held ACTIVE
    # forever: the f-arms' E1 gate self-holds on the zombie's own
    # non-terminal instance every cycle, its job_locks row is
    # immortal (excluded from BOTH lock sweeps by the
    # _ACTIVE_JOB_IDS_SUBQUERY NOT-IN guard — the comment+constant
    # unit at lock_repository.py:31-35), and with
    # concurrency_limit=1 queues a single zombie blocks the whole
    # queue indefinitely. The (h) leg in the drift reconciler
    # terminalizes exactly this shape through the census-registered
    # force_finalize_orphan seam (finalize FIRST, release LAST, ONE
    # transaction). Strand-heal knob template: fail-closed predicate
    # (any unprovable leg SKIPS), hours-wide monotone age bound on
    # task terminal stamps (NOT last_activity_at — frozen-by-design
    # for a stalled instance), small batch cap on terminalizing
    # writes, guarded single write seam, default-ON posture (the
    # kill-switch exists for the operator, not as the default
    # posture — watch_reconcile_sweep.py:37-38 codifies the rule;
    # job_lock_sweep.py:44, orphan_watcher_sweep.py:24,
    # eligible_pending_sweep.py:28 carry the same posture).
    drift_reconcile_zombie_close_enabled: bool = Field(
        default=True,
        description=(
            "Pattern (h) zombie-active close (wi-78967dba): whether "
            "the drift reconciler may terminalize zombie-ACTIVE "
            "task-kind JobItems (all backing Tasks terminal, driving "
            "instance non-terminal, age beyond the bound). Default "
            "TRUE. When False the leg is a COMPLETE no-op (no "
            "candidate query, no probe, no write) — pre-fix "
            "behavior byte-restored. Override via "
            "SERVICES_DRIFT_RECONCILE_ZOMBIE_CLOSE_ENABLED."
        ),
    )
    drift_reconcile_zombie_close_age_bound_seconds: int = Field(
        default=7200,
        ge=1,
        description=(
            "Pattern (h) zombie-active close: the monotone age bound "
            "(seconds) keyed on MAX(task terminal stamps) over the "
            "instance's Task rows — NOT instances.last_activity_at "
            "(enqueue-refreshable / frozen-by-design for a stalled "
            "instance; the strand-healer running-zombie precedent "
            "keys the SAME evidence class at 7200). A zombie younger "
            "than this bound is left ACTIVE. Default 7200s (2h) — "
            "the leg is a last-resort backstop behind the f-arms' "
            "300s cycles. Floor 1s; out-of-range values FAIL FAST "
            "AT BOOT. Override via "
            "SERVICES_DRIFT_RECONCILE_ZOMBIE_CLOSE_AGE_BOUND_SECONDS."
        ),
    )
    drift_reconcile_zombie_close_batch_cap: int = Field(
        default=25,
        ge=1,
        description=(
            "Pattern (h) zombie-active close: the maximum number of "
            "zombie-ACTIVE candidates examined per drift pass "
            "(oldest-terminal-first, deterministic order). "
            "Deliberately SMALL — the leg performs TERMINALIZING "
            "WRITES, so a tighter per-tick bound keeps the blast "
            "radius of a mis-predicate small (the strand-healer "
            "batch-cap template). A candidate beyond the cap is "
            "picked up on the next tick. Floor 1; out-of-range "
            "values FAIL FAST AT BOOT. Override via "
            "SERVICES_DRIFT_RECONCILE_ZOMBIE_CLOSE_BATCH_CAP."
        ),
    )
    # ─── WAITING_CHILDREN hang watchdog (issue #8) ───
    # The watchdog detects parents stuck in WAITING_CHILDREN because a
    # child is hung (non-terminal AND last_activity_at older than the
    # threshold) and injects a guidance notice into the parent so the
    # LangGraph turn can pick a remediation: inspect via
    # subtree_messages, one-shot revive (the agent-tool revive-once
    # guard is mechanically bounded), spawn a replacement, or
    # escalate. Defaults are conservative (1h cadence, 1h threshold)
    # so the watchdog is a quiet, infrequent background sweep that
    # only fires on genuine stalls. Set ``enabled`` to False to
    # disable globally (the lifespan task is skipped entirely).
    waiting_children_watchdog_enabled: bool = Field(
        default=True,
        description=(
            "Enable the periodic WAITING_CHILDREN hang watchdog. "
            "When False the daemon does not start the watchdog task "
            "in the lifespan (zero overhead, no DB scans). Default "
            "True. Override via SERVICES_WAITING_CHILDREN_WATCHDOG_ENABLED "
            "env var (true / false)."
        ),
    )
    waiting_children_watchdog_interval_seconds: int = Field(
        default=3600,
        ge=1,
        description=(
            "How often the WAITING_CHILDREN hang watchdog runs (seconds). "
            "Default 3600 = 1 hour. Lower = more responsive to genuine "
            "hangs but more DB scans. Must be >= 1 (0 would spin the "
            "loop); out-of-range values FAIL FAST AT BOOT — pydantic "
            "ValidationError raised at Settings instantiation inside "
            "load_config(), before the lifespan wiring (deliberate "
            "fail-fast, not a runtime disable). Override via "
            "SERVICES_WAITING_CHILDREN_WATCHDOG_INTERVAL_SECONDS env var."
        ),
    )
    waiting_children_watchdog_hang_threshold_seconds: int = Field(
        default=3600,
        ge=0,
        description=(
            "A non-terminal child whose last_activity_at is older than "
            "this (strictly greater than) is considered hung. Age is "
            "computed SQL-side via EXTRACT(EPOCH FROM (now()-col)) on "
            "PostgreSQL and julianday() on SQLite to avoid psycopg "
            "session-local-time skew. Default 3600 = 1 hour; 0 means "
            "any measurable age counts (test scenarios). Must be >= 0; "
            "negative values FAIL FAST AT BOOT — pydantic ValidationError "
            "raised at Settings instantiation inside load_config(), "
            "before the lifespan wiring (deliberate fail-fast, not a "
            "runtime disable). Override via "
            "SERVICES_WAITING_CHILDREN_WATCHDOG_HANG_THRESHOLD_SECONDS "
            "env var."
        ),
    )
    task_heartbeat_interval_seconds: int = Field(
        default=30,
        description=(
            "How often the per-worker heartbeat thread updates a task's "
            "last_heartbeat_at column while the task is in flight. The "
            "recovery service compares last_heartbeat_at against "
            "stale_task_recovery_threshold_minutes; a live task's heartbeat "
            "is at most one interval old, a crashed worker's heartbeat is "
            "the time of the last successful update. Keep this at least "
            "5x smaller than the stale threshold so a few missed beats "
            "don't false-positive flag live tasks."
        ),
    )
    eligible_pending_sweep_interval_seconds: int = Field(
        default=90,
        ge=1,
        description=(
            "Batch A — A3 (2026-09-11): how often the eligible-PENDING "
            "sweep runs (seconds). Default 90s (midpoint of the 60-120s "
            "brief range). The sweep is ALWAYS-ON infrastructure (no "
            "kill-switch env var — per the project owner's HARD POLICY "
            "on Batch A); the interval knob tunes responsiveness vs DB "
            "load. Lower = more responsive but more DB scans; the floor "
            "is 1s to prevent spin. Out-of-range values FAIL FAST AT BOOT "
            "via pydantic ValidationError at Settings instantiation "
            "(deliberate fail-fast, not a runtime disable). Override "
            "via SERVICES_ELIGIBLE_PENDING_SWEEP_INTERVAL_SECONDS env var."
        ),
    )
    eligible_pending_sweep_min_pending_age_seconds: int = Field(
        default=60,
        ge=0,
        description=(
            "Batch A — A3 (2026-09-11): minimum age (seconds) for a "
            "PENDING task to be considered eligible for the wake. "
            "Default 60s (the brief lower bound) — fresh enqueues are "
            "left alone to avoid racing with the natural claim path. "
            "The atomic claim guard on the worker-pool side prevents "
            "double-dispatch even when the sweep heals a row that is "
            "about to be claimed anyway. Out-of-range values FAIL FAST "
            "AT BOOT. Override via "
            "SERVICES_ELIGIBLE_PENDING_SWEEP_MIN_PENDING_AGE_SECONDS."
        ),
    )
    orphan_watcher_sweep_interval_seconds: int = Field(
        default=90,
        ge=1,
        description=(
            "Batch C — C2 (2026-09-11): how often the orphan-watcher "
            "sweep runs (seconds). Default 90s — shares the A3 cadence. "
            "The sweep is ALWAYS-ON infrastructure (no kill-switch env "
            "var — per the project owner's HARD POLICY on Batch A); "
            "the interval knob tunes responsiveness vs DB load. The "
            "sweep is the steady-state companion to the startup-time "
            "``DependencyBus.start()`` sweep: the startup sweep cleans "
            "the restart-window, the periodic sweep cleans orphans "
            "that accumulate mid-run (mid-run force-cancel, mid-run "
            "task death). Lower = more responsive but more DB scans; "
            "the floor is 1s to prevent spin. Out-of-range values FAIL "
            "FAST AT BOOT via pydantic ValidationError at Settings "
            "instantiation (deliberate fail-fast, not a runtime "
            "disable). Override via "
            "SERVICES_ORPHAN_WATCHER_SWEEP_INTERVAL_SECONDS env var."
        ),
    )
    husk_recovery_interval_seconds: int = Field(
        default=300,
        ge=60,
        description=(
            "How often the husk-recovery lane runs (seconds). Default 300s. "
            "Override via SERVICES_HUSK_RECOVERY_INTERVAL_SECONDS env var."
        ),
    )
    orphan_watcher_sweep_grace_seconds: int = Field(
        default=30,
        ge=0,
        description=(
            "Batch C — W-C (2026-09-11): grace window (seconds) that "
            "protects young PENDING watchers from the orphan sweep "
            "(``DependencyBus._sweep_orphan_watchers``). Watchers "
            "whose ``created_at`` is newer than ``now - grace`` are "
            "NOT cancelled, even if their ``source_task_id`` is no "
            "longer in the active-task set — the natural "
            "``emit_terminal`` path needs the commit→emit window to "
            "transition the watcher to FIRED before the sweep races "
            "it. Default 30s comfortably exceeds the worst-case "
            "commit→emit latency observed in production. Floor 0 "
            "(= disable grace; the sweep cancels every orphan "
            "regardless of age — same as the pre-W-C behavior, kept "
            "for operators who want the unbounded race surface "
            "during incident triage). Out-of-range values FAIL FAST "
            "AT BOOT via pydantic ValidationError. The grace is "
            "ALWAYS-ON infrastructure (no kill-switch env var — "
            "per the project owner's HARD POLICY on Batch A); the "
            "knob tunes responsiveness vs the commit→emit race. "
            "Override via SERVICES_ORPHAN_WATCHER_SWEEP_GRACE_SECONDS "
            "env var.\n\n            **SCOPE — periodic sweep only.** "
            "This knob governs the steady-state sweep tick driven "
            "by ``OrphanWatcherSweepService.sweep_once`` (wired in "
            "``daemon/api.py``). The STARTUP sweep in "
            "``DependencyBus.start()`` (around "
            "``daemon/services/dependency_bus.py:1553``) hard-"
            "defaults to ``DEFAULT_ORPHAN_SWEEP_GRACE_SECONDS`` "
            "(30s) regardless of this knob — the startup path "
            "calls ``_sweep_orphan_watchers()`` with no argument, "
            "so the config value is NOT threaded into the boot-"
            "time cleanup. This is deliberate: the startup sweep "
            "is a one-shot restart-window cleanup, not a tunable "
            "steady-state behavior; tightening the knob for "
            "incidents does NOT change what survives the restart."
        ),
    )
    # F3 (joblock-leak fix): periodic sweep cadence for
    # ``JobLockSweepService``. The startup-time
    # ``recover_stale_job_locks`` (in ``daemon/api.py``) clears
    # orphans from a previous process that died mid-execution; this
    # knob governs the steady-state companion that reclaims locks
    # left behind by the live daemon (F1 inline writers that won
    # the SQL guard race before ``_finalize_job_db_sync`` could
    # release the lock; F2 R6/R7 cancellations that aborted
    # mid-release; F5 ``force_finalize_orphan`` reaps). The sweep
    # is ALWAYS-ON infrastructure (no kill-switch env var — per
    # the project owner's HARD POLICY on Batch A); the interval
    # knob tunes reclaim responsiveness vs DB load. Default 90s
    # shares the A3 cadence. Lower = faster reclaim but more DB
    # scans; floor 1s prevents spin. Out-of-range values FAIL FAST
    # AT BOOT via pydantic ValidationError. Override via
    # SERVICES_JOB_LOCK_SWEEP_INTERVAL_SECONDS.
    job_lock_sweep_interval_seconds: int = Field(
        default=90,
        ge=1,
        description=(
            "F3 — joblock-leak fix (2026-09-14): how often the "
            "``JobLockSweepService`` reclaim tick runs (seconds). "
            "Default 90s shares the A3 cadence. The sweep calls "
            "``JobLockManager.cleanup_terminal_job_locks`` which "
            "delegates to ``LockRepository.clear_terminal_job_locks`` "
            "(DELETEs rows whose job is no longer in {queued, active}). "
            "Reclaims locks orphaned by F1 inline writer races, F2 "
            "cancellation mid-release, and F5 orphan reaps. "
            "ALWAYS-ON infrastructure (no kill-switch env var — per "
            "the project owner's HARD POLICY on Batch A); the "
            "interval knob tunes responsiveness vs DB load. "
            "Floor 1s; out-of-range values FAIL FAST AT BOOT. "
            "Override via SERVICES_JOB_LOCK_SWEEP_INTERVAL_SECONDS."
        ),
    )
    # Seam ``job-lock-reaper-act`` — the HOLDER-DERIVED leg of the
    # job-lock sweep. The shipped criterion above is TERMINALITY-ONLY: it
    # joins ``job_queue_items`` only and never reads ``instances``, so a
    # lock whose HOLDER is provably dead while its JobItem still reads
    # ``active`` is invisible to it and the queue's slot
    # (``uq_job_locks_slot``) stays occupied forever. This knob gates the
    # NEW holder-derived leg ONLY — the pre-existing terminality sweep
    # stays ALWAYS-ON (project-owner hard policy: "a kill-switch
    # defaulting OFF that gates a fix is an unacceptable deliverable").
    #
    # DEFAULT FALSE = REPORT-ONLY: the leg enumerates the lock
    # population against the holder-derived criterion (the ported
    # Pattern-(h) discounted mission-live verdict + the (h)
    # instance-inflight probe), logs SET A / SET B / holds / refusals,
    # and frees NOTHING.
    #
    # There is deliberately NO managed-key entry for this knob: the
    # engine resolver never consults the settings service, so a registry
    # entry alone would be a DEAD OVERRIDE (a silent no-op that looks
    # writable and is not). A managed-key surface is a SEPARATE lane
    # that needs BOTH the registry entry AND a re-point of the resolver
    # at ``daemon/api.py:4271`` (import) / ``daemon/api.py:4283``
    # (construction).
    #
    # RESTART-SCOPED: the value is read ONCE at BOOT (the lifespan's
    # job-lock sweep wiring), exactly like
    # ``job_lock_sweep_interval_seconds`` — a change applies at the next
    # daemon restart, never mid-tick.
    job_lock_sweep_holder_derived_reclaim_enabled: bool = Field(
        default=False,
        description=(
            "Seam 'job-lock-reaper-act': whether the HOLDER-DERIVED "
            "leg of the job-lock sweep may RECLAIM (destroy) locks "
            "whose holder is PROVABLY DEAD while its JobItem still "
            "reads 'active' (the wedge the terminality-only sweep "
            "can never see). Default FALSE = REPORT-ONLY: the leg "
            "enumerates and LOGS (SET A / SET B / holds / named "
            "refusals) and frees NOTHING. True = the qualifying rows "
            "are deleted in ONE transaction (DELETE-only on "
            "job_locks; the slot release is proven inside the same "
            "transaction and is visible to the queue's admission "
            "check with zero propagation delay). The leg NEVER frees "
            "a lock whose holder is ALIVE, and an unreadable / "
            "absent / indeterminate holder state REFUSES toward HOLD "
            "with a named token. RESTART-SCOPED (read once at BOOT). "
            "Override via "
            "SERVICES_JOB_LOCK_SWEEP_HOLDER_DERIVED_RECLAIM_ENABLED."
        ),
    )
    # v0.15.3 P1 Item 4 — upgrade-journal sweep + executor reaper knobs.
    # ALWAYS-ON infrastructure (no kill-switch — same HARD POLICY as the
    # F3 sweep); the levers are the interval + the reaper wait.
    upgrade_journal_sweep_interval_seconds: int = Field(
        default=90,
        ge=1,
        description=(
            "v0.15.3 P1 Item 4: how often the "
            "``UpgradeJournalSweepService`` runs its reconcile + "
            "pending-actions GC tick (seconds). Default 90s matches "
            "the other periodic sweeps. The tick reuses the UNCHANGED "
            "``reconcile_pending_op`` (tool entry is no longer the only "
            "sweep — stale armed ops no longer starve re-arm) and "
            "``gc_pending_actions(keep_run_id=None)``. A tick skips "
            "clearing while the armed op's executor pid is alive-recent "
            "(time-bound liveness, not bare pid-existence). Floor 1s; "
            "out-of-range values FAIL FAST AT BOOT. Override via "
            "SERVICES_UPGRADE_JOURNAL_SWEEP_INTERVAL_SECONDS."
        ),
    )
    upgrade_journal_reaper_timeout_seconds: int = Field(
        default=660,
        ge=60,
        description=(
            "v0.15.3 P1 Item 4: how long the "
            "``UpgradeJournalSweepService`` reaper waits for an armed "
            "executor child to exit before BENIGN-DETACH (journal "
            "``executor_still_running``, no kill, no raise — the child "
            "leads its own process group and the OS reaps it). Default "
            "660s: livez 60 + readyz 120 + soak 300 + overhead ≈ 490s "
            "observed minimum for a live promote. Floor 60s rejects "
            "nonsensical sub-minute values; out-of-range values FAIL "
            "FAST AT BOOT. Override via "
            "SERVICES_UPGRADE_JOURNAL_REAPER_TIMEOUT_SECONDS."
        ),
    )
    # Phase 3 of plane-integration-revival — retry machinery. Knobs for
    # ``PlaneSyncWatchdogService``. Mirrors the F3 / job-lock-sweep
    # convention (no kill-switch — ALWAYS-ON infrastructure; the only
    # lever is the interval). Defaults match
    # ``daemon/constants.py:PLANE_SYNC_WATCHDOG_*`` so the two stay
    # in lock-step.
    plane_sync_watchdog_interval_seconds: int = Field(
        default=300,
        ge=5,
        description=(
            "Phase 3 / plane-integration-revival (2026-09-20): how "
            "often ``PlaneSyncWatchdogService`` runs its re-drive "
            "sweep for projects in error/drift states (seconds). "
            "Default 300s — 5min cadence matches the SaaS API rate "
            "envelope (Plane does not need sub-minute retry). Lower = "
            "faster recovery for stuck projects but more API traffic; "
            "floor 5s prevents spin. Out-of-range values FAIL FAST AT "
            "BOOT via pydantic ValidationError. ALWAYS-ON (no kill-"
            "switch — per project owner's HARD POLICY on Batch A). "
            "Override via SERVICES_PLANE_SYNC_WATCHDOG_INTERVAL_SECONDS."
        ),
    )
    plane_sync_watchdog_backoff_base_seconds: int = Field(
        default=60,
        ge=1,
        description=(
            "Phase 3 / plane-integration-revival: per-project "
            "exponential backoff base (seconds). attempt_count=2 → "
            "BASE wait; attempt_count=3 → 2*BASE; etc., capped at "
            "plane_sync_watchdog_backoff_max_seconds. Default 60s. "
            "Override via SERVICES_PLANE_SYNC_WATCHDOG_BACKOFF_BASE_SECONDS."
        ),
    )
    plane_sync_watchdog_backoff_max_seconds: int = Field(
        default=1800,
        ge=1,
        description=(
            "Phase 3 / plane-integration-revival: per-project "
            "exponential backoff ceiling (seconds). Default 1800s "
            "(30min) — long outages do not push retry delay into the "
            "hours. Override via SERVICES_PLANE_SYNC_WATCHDOG_BACKOFF_MAX_SECONDS."
        ),
    )
    plane_sync_watchdog_max_attempts: int = Field(
        default=5,
        ge=1,
        description=(
            "Phase 3 / plane-integration-revival: consecutive-failure "
            "threshold above which the watchdog stops re-driving a "
            "project (writes a terminal dead-letter hint to "
            "plane_last_error). The operator can call POST "
            "/api/plane/sync/{project_id} to reset attempt_count and "
            "re-drive. Default 5 ≈ 25min of steady-state sweeps before "
            "quarantine. Override via SERVICES_PLANE_SYNC_WATCHDOG_MAX_ATTEMPTS."
        ),
    )
    # U1-SLICE FIX (2026-09-27, fix/u1-watch-reconcile) — periodic
    # backstop for held ``mission_terminal`` watcher rows. The
    # event hooks in ``JobFeedbackObserver`` (the
    # ``_fire_watcher_notify_for_terminal`` end-of-method seam
    # and the ``_finalize_job`` post-commit-outbox seam) are the
    # in-session fast-path; the periodic
    # ``WatchReconcileSweepService`` is the structural backstop
    # for the 310ms parent-lifecycle-completed vs last-child-
    # settle race the live evidence documented (row 538e2f59
    # held in-session despite the mission being terminal — only
    # the next boot's ``reconcile_terminal_watches`` sweep would
    # have re-fired it; before this fix, that gap could be
    # unbounded). ALWAYS-ON infrastructure (no kill-switch —
    # the same HARD POLICY as the F3 / JobLockSweepService and
    # v0.15.3 / UpgradeJournalSweepService sweeps); the only
    # tuning knob is the interval. Default 300s = the upper
    # bound the U1 commission mandated (delivery latency =
    # ``min(in-session event, 300s sweep)``); floor 1s prevents
    # spin. Out-of-range values FAIL FAST AT BOOT via pydantic
    # ``Field(ge=1)`` (matches the JobLockSweepService
    # convention — out-of-range values fail fast at boot). The
    # knob is exported on ``ServicesConfig`` and read in
    # ``daemon/api.py`` at lifespan boot. Override via
    # SERVICES_WATCH_RECONCILE_SWEEP_INTERVAL_SECONDS.
    watch_reconcile_sweep_interval_seconds: int = Field(
        default=300,
        ge=1,
        description=(
            "U1-SLICE FIX (2026-09-27): how often the "
            "``WatchReconcileSweepService`` runs its "
            "held-mission_terminal + zombie-GC tick (seconds). "
            "Default 300s — the upper bound the U1 commission "
            "mandated (delivery latency = ``min(in-session "
            "event, 300s sweep)``). ALWAYS-ON infrastructure "
            "(no kill-switch env var — per the project owner's "
            "HARD POLICY on Batch A codified in "
            "``job_lock_sweep.py``); the interval knob tunes "
            "responsiveness vs DB load. Floor 1s prevents "
            "spin; out-of-range values FAIL FAST AT BOOT. "
            "Override via "
            "SERVICES_WATCH_RECONCILE_SWEEP_INTERVAL_SECONDS."
        ),
    )
    # ── MissionStrandHealer (watcher-loss terminal strand,
    # 2026-10-14) — periodic write-side heal for stranded mission
    # trees (never-dispatched ghost members under terminal parents +
    # the zero-obligation WAITING_CHILDREN root). Single-invocation
    # heal via the sanctioned lifecycle lane + the existing emission
    # machinery; ALWAYS-ON (same HARD POLICY — no kill-switch); the
    # interval is the only knob. Default 300s = the same 300s-class
    # cadence as the watch-reconcile sweep. The in-session
    # downgrade-path hook in ``child_reports`` fires the same heal
    # EVENT-DRIVEN (zero sweep latency) when the emission gate
    # blocks with reason=tree_liveness. Floor 1s prevents spin;
    # out-of-range values FAIL FAST AT BOOT. Override via
    # SERVICES_MISSION_STRAND_HEAL_INTERVAL_SECONDS.
    mission_strand_heal_interval_seconds: int = Field(
        default=300,
        ge=1,
        description=(
            "Watcher-loss terminal strand (2026-10-14): how often "
            "the ``MissionStrandHealer`` runs its stranded-tree "
            "heal tick (seconds). Default 300s. ALWAYS-ON "
            "infrastructure (no kill-switch env var); the "
            "interval knob tunes responsiveness vs DB load. "
            "Floor 1s prevents spin; out-of-range values FAIL "
            "FAST AT BOOT. Override via "
            "SERVICES_MISSION_STRAND_HEAL_INTERVAL_SECONDS."
        ),
    )
    # ── MissionStrandHealer — running-zombie strand (2026-10-21) ──
    # The THIRD member of the strand family: a MISSION ROOT whose
    # instance row is stuck in ``running`` while every descendant is
    # terminal and the root's own latest task row is terminal-
    # COMPLETED (the completion EVENT was lost — live incident
    # 2026-10-19/20 live incident — stuck 25h). The f2 drift
    # finalizer heals only the JobItem; the INSTANCE row is a
    # different table and stays ``running`` forever.
    #
    # The strand is ALWAYS-ON infrastructure by default (same HARD
    # POLICY as the sibling strands), BUT it is the one heal lane
    # that performs a TERMINALIZING WRITE through the production
    # completion chain, so it ships with an explicit kill-switch the
    # other strands do not have: the operator can stop the lane
    # without a code change if the predicate is ever suspected. The
    # default TRUE is justified by the fail-CLOSED predicate (every
    # leg must hold; any unprovable leg SKIPS), the age bound (2h)
    # that keeps the lane away from live turns, and the dev-staged
    # + promote-gated rollout (the kill-switch exists for the
    # operator, not as the default posture).
    mission_strand_heal_running_zombie_enabled: bool = Field(
        default=True,
        description=(
            "Running-zombie strand (2026-10-21): whether the "
            "``MissionStrandHealer`` may heal mission roots stuck in "
            "``running`` whose completion event was lost. Default "
            "TRUE. When False the lane is a COMPLETE no-op (no "
            "candidate selection, no probe, no drive) and the "
            "waiting_children strand is unaffected. Override via "
            "SERVICES_MISSION_STRAND_HEAL_RUNNING_ZOMBIE_ENABLED."
        ),
    )
    mission_strand_heal_running_zombie_age_bound_seconds: int = Field(
        default=7200,
        ge=1,
        description=(
            "Running-zombie strand (2026-10-21): the age bound (in "
            "seconds) applied to the root's LATEST TASK ROW "
            "``completed_at`` stamp. A root whose latest task "
            "completed longer ago than this, whose instance row is "
            "still ``running``, and whose whole permanent tree is "
            "terminal, is a running-zombie candidate. Default 7200s "
            "(2h) — the same class as the stale-pause sweep's age "
            "bound, comfortably longer than any legitimate short "
            "turn and well under the 6h zombie backstop horizon. "
            "NOTE: the age keys on ``task.completed_at`` — NOT "
            "``instances.last_activity_at``, which is frozen-by-"
            "design for a running root and cannot distinguish a "
            "zombie from a long-legitimate turn. Floor 1s prevents "
            "an instant-sweep posture; out-of-range values FAIL FAST "
            "AT BOOT. Override via "
            "SERVICES_MISSION_STRAND_HEAL_RUNNING_ZOMBIE_AGE_BOUND_"
            "SECONDS."
        ),
    )
    mission_strand_heal_running_zombie_batch_cap: int = Field(
        default=25,
        ge=1,
        description=(
            "Running-zombie strand (2026-10-21): the maximum number "
            "of RUNNING mission roots examined per sweep pass. "
            "Deliberately SMALLER than the stale-pause sweep's 100 — "
            "this strand performs TERMINALIZING WRITES through the "
            "production completion chain, so a tighter per-tick "
            "bound keeps the blast radius of a mis-predicate small. "
            "A root beyond the cap is picked up on the next tick. "
            "Floor 1s; out-of-range values FAIL FAST AT BOOT. "
            "Override via "
            "SERVICES_MISSION_STRAND_HEAL_RUNNING_ZOMBIE_BATCH_CAP."
        ),
    )
    # source-gc (board wi-ed230eb4, user directive 2026-11-07):
    # knobs for ``SourcesGcService`` — the sweep that archives +
    # deletes unused terminal scheduler rows (``source_configs`` rows
    # that are ``source_type='scheduler' AND enabled=false AND status
    # IN (stopped,cancelled)`` past the retention window; the
    # predicate is repo-level and NOT widenable from here). Kill
    # switch INCLUDED (strand-heal counter-precedent class): this
    # lane deletes CONFIG ROWS, not regenerable files, so the
    # tmp-image no-kill-switch HARD POLICY does not apply — a panic
    # off lever is warranted for a terminalizing-write lane.
    sources_gc_enabled: bool = Field(
        default=True,
        description=(
            "source-gc (2026-11-07): whether ``SourcesGcService`` "
            "runs at all. Default TRUE. When False the service "
            "schedules NO sweep task (a complete no-op). Override "
            "via SERVICES_SOURCES_GC_ENABLED."
        ),
    )
    sources_gc_dry_run: bool = Field(
        default=False,
        description=(
            "source-gc (2026-11-07): report-only mode — every tick "
            "logs the candidate set + counters and writes NOTHING. "
            "Default FALSE (destructive-on-promote per LEADER RULING "
            "2; the fences are the repo-level predicate + the AM-1 "
            "race-safe txn + this knob family). Set true for the "
            "SP-1 promote recipe's one-boot observe pass. Restart to "
            "flip. Override via SERVICES_SOURCES_GC_DRY_RUN."
        ),
    )
    sources_gc_interval_seconds: int = Field(
        default=3600,
        ge=1,
        description=(
            "source-gc (2026-11-07): how often ``SourcesGcService`` "
            "runs its sweep tick (seconds). Default 3600s — hourly "
            "(deletion latency <= retention + interval; the scan is "
            "a cheap indexed SELECT at live scale). Floor 1s; "
            "out-of-range values FAIL FAST AT BOOT via pydantic "
            "ValidationError. Restart to flip. Override via "
            "SERVICES_SOURCES_GC_INTERVAL_SECONDS."
        ),
    )
    sources_gc_terminal_retention_days: int = Field(
        default=14,
        ge=1,
        description=(
            "source-gc (2026-11-07): terminal-retention window — a "
            "scheduler row that is disabled AND stopped/cancelled "
            "for longer than this many days is archived + deleted. "
            "Default 14. The SP-1 promote recipe temporarily sets 7 "
            "(floor 7 — do NOT go lower: resume-after-reap is a "
            "bare 'Schedule not found' ValueError, "
            "scheduling_service.py:989-991, so a reaped 3-day-old "
            "paused schedule is a broken promise); restore 14 after "
            "the collect window (completion signal: "
            "'remainder=0 deferred' in the work-log). A very large "
            "value effectively disables collection without removing "
            "the service. NOTE: a paused schedule past this window "
            "IS collected — raise this knob to protect one "
            "(disclosure in daemon/tools/scheduling.py). Floor 1; "
            "out-of-range values FAIL FAST AT BOOT. Restart to "
            "flip. Override via "
            "SERVICES_SOURCES_GC_TERMINAL_RETENTION_DAYS."
        ),
    )
    sources_gc_batch_cap: int = Field(
        default=25,
        ge=1,
        description=(
            "source-gc (2026-11-07): the maximum number of rows "
            "collected per sweep tick (oldest-first; the newest "
            "defer to the next tick). Default 25 — the SP-1 recipe "
            "arithmetic assumes it (~4 hourly ticks clear the ~100 "
            "row backlog within ~4h). Floor 1; out-of-range values "
            "FAIL FAST AT BOOT. Override via "
            "SERVICES_SOURCES_GC_BATCH_CAP."
        ),
    )
    # clipboard-image-chat Phase 1 / Task 2b (architect amendment #3):
    # hard cap on the tmp-image store's total disk usage. The store
    # performs a walkdir sum BEFORE each write and raises
    # ``TmpImageStoreFull`` if ``current + new_size > max_bytes``;
    # the router turns that into HTTP 507. This is the ONLY safeguard
    # against unbounded fill while phase 3's sweep service is
    # pending — per architect ruling the store is the choke point
    # (no kill-switch, no per-upload override). Default 1 GiB is
    # generous enough for ~10k typical clipboard pastes; raise via
    # SERVICES_TMP_IMAGE_STORE_MAX_BYTES. Floor 1 MiB — out-of-range
    # values FAIL FAST AT BOOT via pydantic ValidationError.
    tmp_image_store_max_bytes: int = Field(
        default=1024 ** 3,
        ge=1024 ** 2,
        description=(
            "clipboard-image-chat Phase 1 (Task 2b, architect "
            "amendment #3): hard cap on the tmp-image store's total "
            "disk usage in bytes. The store walks the directory "
            "before each write and refuses the write (HTTP 507) if "
            "``current_total + new_size > max_bytes``. Default 1 GiB; "
            "override via SERVICES_TMP_IMAGE_STORE_MAX_BYTES. Floor "
            "1 MiB — out-of-range values FAIL FAST AT BOOT. NO "
            "kill-switch — the cap is the safety net until phase 3 "
            "ships the retention sweep."
        ),
    )
    # clipboard-image-chat Phase 3 / Tasks 2 + 3 (architect amendment
    # #15): cadence + retention window for ``TmpImageCleanupService``
    # — the always-on sweep that reaps ``data/tmp_images/`` entries
    # older than the retention window. Two knobs, NOT three: the
    # kill-switch (``tmp_image_cleanup_enabled`` /
    # ``SERVICES_TMP_IMAGE_CLEANUP_ENABLED``) is DELETED per amendment
    # #15 — it contradicts the project owner's HARD POLICY on
    # always-on infrastructure codified in ``job_lock_sweep.py`` (the
    # unique failure mode of a toggle is silent permanent storage
    # growth when flipped by accident). The retention-days knob IS
    # the operator lever (set it very large to effectively disable
    # reaping without removing the service).
    tmp_image_cleanup_interval_seconds: int = Field(
        default=3600,
        ge=1,
        description=(
            "clipboard-image-chat Phase 3 (Task 2, architect §7): how "
            "often ``TmpImageCleanupService`` runs its retention "
            "sweep over ``data/tmp_images/`` (seconds). Default "
            "3600s — PINNED hourly (was 86400 in the draft plan; "
            "hourly wins because deletion latency ≤ retention + "
            "interval and the scan is a cheap filesystem stat-walk, "
            "no DB). The sweep is ALWAYS-ON infrastructure (no "
            "kill-switch env var — per the project owner's HARD "
            "POLICY on Batch A); the interval knob tunes deletion "
            "latency vs scan frequency. Floor 1s; out-of-range "
            "values FAIL FAST AT BOOT via pydantic ValidationError. "
            "Restart to flip (resolved once at config-load time). "
            "Override via SERVICES_TMP_IMAGE_CLEANUP_INTERVAL_SECONDS."
        ),
    )
    tmp_image_cleanup_retention_days: int = Field(
        default=30,
        ge=1,
        description=(
            "clipboard-image-chat Phase 3 (Task 2, architect §7): "
            "age threshold for the tmp-image retention sweep — "
            "entries in ``data/tmp_images/`` older than this many "
            "days (age source: the sidecar's ``uploaded_at`` "
            "timestamp, falling back to the file's mtime when the "
            "sidecar is missing or unparseable) are reaped as a "
            "blob+sidecar pair. Default 30 days. This knob IS the "
            "operator lever for the ALWAYS-ON sweep (no kill-switch "
            "env var — per the project owner's HARD POLICY on Batch "
            "A): set it to a very large value to effectively "
            "disable reaping without removing the service. Floor 1 "
            "day — 0 would delete everything on the first tick. "
            "Out-of-range values FAIL FAST AT BOOT via pydantic "
            "ValidationError. Restart to flip. Override via "
            "SERVICES_TMP_IMAGE_CLEANUP_RETENTION_DAYS."
        ),
    )
    # service-tool Phase 1 (A8): reconciliation cadence for
    # ``ServiceReconciliationService`` — the D6 boot sweep +
    # periodic PID-liveness / start-time-match reconcile that marks
    # dead or recycled services EXITED. House
    # ``{name}_interval_seconds`` convention (real ``Field(ge=1)``
    # fail-fast knob read DIRECTLY by ``daemon/api.py`` — no getattr
    # fallback); precedent
    # ``eligible_pending_sweep_interval_seconds`` above. Default 90s
    # shares the A3/eligible/orphan/job-lock sweep cadence. The
    # enabled / max_concurrent knobs live in the nested
    # ``ServiceToolConfig`` block (``service_tool.``) — the interval
    # is flat here so the lifespan read matches the house pattern.
    service_tool_reconcile_interval_seconds: int = Field(
        default=90,
        ge=1,
        description=(
            "service-tool Phase 1 (A8): how often the "
            "``ServiceReconciliationService`` reconcile tick runs "
            "(seconds). Default 90s shares the A3 cadence. The sweep "
            "scans ``service_tracking`` rows in ('starting','running') "
            "and marks dead / PID-recycled rows EXITED (NO re-spawn). "
            "Override via ENSEMBLE_SERVICE_TOOL_RECONCILE_INTERVAL "
            "(resolved explicitly in load_config) or the "
            "SERVICES_SERVICE_TOOL_RECONCILE_INTERVAL_SECONDS "
            "BaseSettings binding. Floor 1s; out-of-range values FAIL "
            "FAST AT BOOT via pydantic ValidationError."
        ),
    )
    # service-tool Phase 1: kill-switch + cap block (mounted).
    service_tool: ServiceToolConfig = Field(
        default_factory=ServiceToolConfig,
        description=(
            "service-tool kill-switch (``enabled``) and daemon-global "
            "concurrent-services cap (``max_concurrent``). The "
            "reconciliation interval is the flat "
            "``service_tool_reconcile_interval_seconds`` sibling "
            "field (A8 house naming)."
        ),
    )
    readiness_refresh_interval_seconds: int = Field(
        default=10,
        description=(
            "How often the /readyz background refresher recomputes the "
            "readiness composite (database SELECT 1, queue heartbeat "
            "freshness, critical service presence). The HTTP handler "
            "itself is an O(1) memory read — this interval is the ONLY "
            "thing that touches the database for readiness."
        ),
    )
    readiness_queue_freshness_threshold_seconds: int = Field(
        default=120,
        description=(
            "Max allowed age of the newest Task.last_heartbeat_at among "
            "RUNNING tasks before the queue_freshness readiness component "
            "flips to degraded. Heartbeat cadence is 30s "
            "(task_heartbeat_interval_seconds), so 120s = 3 missed "
            "intervals + one interval of margin. An empty RUNNING set "
            "counts as fresh."
        ),
    )
    graph_timeout_minutes: float = Field(
        default=120.0,
        description=(
            "Hard timeout for LangGraph execution via MainLoopBridge (minutes). "
            "Increased from 55 to 120 min so long-running tasks (e.g. multi-"
            "phase refactors that spawn several explorer children and run "
            "dozens of LLM turns) can complete without hitting the safety "
            "net. The CancellationToken path (task_timeout_minutes, "
            "default 125 min) remains 5 min longer so a graceful "
            "OperationCancelledError usually fires before the thread-side "
            "TimeoutError; if the coroutine still completes within a few "
            "seconds of the safety timeout, the worker_pool's "
            "_handle_cancellation path now detects the already-COMPLETED "
            "message and skips the retry. Set to 0 to disable."
        ),
    )

    @field_validator("usage_limit_retry_delays_seconds")
    @classmethod
    def _validate_usage_limit_delays(cls, v: list[int]) -> list[int]:
        """Usage-limit wake delays must be non-empty and positive.

        ``next_usage_limit_retry_at`` hard-requires this; an empty or
        non-positive list must fail AT LOAD, not strand quota-hit tasks
        RUNNING forever inside the never-raise worker handler (and
        break the stale sweep's episode-kwargs derivation the same
        way). Note this list has NO empty-disables semantics — the
        path's kill-switch is ``queue.usage_limit_patterns: []``.
        """
        if not v:
            raise ValueError(
                "services.usage_limit_retry_delays_seconds must be a "
                "non-empty list of positive seconds. To disable the "
                "usage-limit deferral path entirely, set "
                "queue.usage_limit_patterns: [] instead."
            )
        bad = [d for d in v if not isinstance(d, int) or isinstance(d, bool) or d <= 0]
        if bad:
            raise ValueError(
                f"services.usage_limit_retry_delays_seconds entries must "
                f"be positive integers; invalid: {bad}."
            )
        return v


class JobSystemConfig(BaseSettings):
    """Configuration for the job system.

    The DependencyBus is the SOLE completion authority for parent-waits-for-children.
    There is no fallback or rollback path; the CorrelationManager was fully removed.
    """

    model_config = SettingsConfigDict(env_prefix="ENSEMBLE_JOB_SYSTEM_")

    default_max_retries: int = Field(default=3, description="Default max retry attempts for failed jobs")
    retry_backoff_base_seconds: int = Field(default=60, description="Base delay in seconds for exponential backoff")
    retry_backoff_max_seconds: int = Field(default=3600, description="Maximum delay in seconds for retry backoff")
    retry_backoff_multiplier: float = Field(default=2.0, description="Exponential multiplier for backoff (2^retry_count * multiplier)")
    dlq_enabled: bool = Field(default=True, description="Enable dead letter queue functionality")
    event_dispatch_enabled: bool = Field(default=True, description="Enable event-based job dispatch")
    observer_health_check_interval_seconds: int = Field(
        default=300,
        description=(
            "Interval (seconds) at which ``JobFeedbackObserver`` re-checks "
            "its own health. OWNER: this field lives on ``JobSystemConfig`` "
            "(env ``ENSEMBLE_JOB_SYSTEM_OBSERVER_HEALTH_CHECK_INTERVAL_"
            "SECONDS``) and is ALIVE — its consumer is "
            "``daemon/services/job_feedback_observer.py`` (the observer's "
            "``_health_check_interval``). It is NOT a ``SERVICES_*`` knob "
            "and must not be moved (a field move would change its env var "
            "and silently disable a live knob — engine-arc P1 T1.13)."
        ),
    )
    idempotency_key_ttl_hours: int = Field(default=24, description="TTL in hours for idempotency key deduplication")
    job_retry_scheduler_enabled: bool | None = Field(default=None, description="Enable background retry scheduler. None/empty = disabled.")

    # Phase 5 cutover: every public/external entry point creates a
    # JobItem (``job_type='message'``) alongside the Task row via
    # :meth:`InstanceManager.enqueue_message_job`. The raw
    # :meth:`InstanceManager.enqueue_message` path remains as
    # internal-only (reports, nudges, ``[JOB_EVENT]`` delivery,
    # compaction, ``invoke_and_wait``) and is intentionally invisible
    # to the WorkResolver facade.

    # Phase 7: the WorkResolverService is the only read path. Legacy
    # per-table primitives (``get_job`` / ``list_jobs`` / ``cancel_job``)
    # are retained for internal callers but no longer gated by a config
    # flag.


class SchedulingConfig(BaseSettings):
    """Configuration for the scheduled-tasks feature.

    Scheduling is layered on top of the existing scheduler adapter
    (``daemon/sources/adapters/scheduler.py``) — this class only adds
    daemon-wide knobs. Per-schedule settings (cron expression, run_at,
    agent, message, etc.) live in ``source_configs.config``.

    Environment prefix ``ENSEMBLE_SCHEDULING_`` — auto-covered by the
    tests' ``_TRACKED_ENV_PREFIXES = ("OPENAI_", "ENSEMBLE_")`` prefix
    match in ``tests/conftest.py`` (no conftest edits required for new
    keys under this prefix).
    """

    model_config = SettingsConfigDict(env_prefix="ENSEMBLE_SCHEDULING_")

    default_timezone: str | None = Field(
        default=None,
        description="Default IANA timezone for user-stated local times. "
                    "None = use host-local tz detector, UTC fallback with loud warning. "
                    "Env (auto-derived from field name): ENSEMBLE_SCHEDULING_DEFAULT_TIMEZONE.",
    )
    one_shot_max_lateness_seconds: int | None = Field(
        default=None,
        description="Max lateness (seconds) for one-shot schedules past run_at. "
                    "None = unlimited (current behavior preserved). "
                    "Beyond cap = no dispatch, write SKIPPED schedule_executions row. "
                    "Env: ENSEMBLE_SCHEDULING_ONE_SHOT_MAX_LATENESS_SECONDS.",
    )
    tz_warning_echo_to_tool_output: bool = Field(
        default=True,
        description="When tz resolves to UTC fallback, include the warning in tool/list/REST output. "
                    "Env: ENSEMBLE_SCHEDULING_TZ_WARNING_ECHO_TO_TOOL_OUTPUT.",
    )
    host_local_tz_cache_seconds: int = Field(
        default=300,
        description="Cache duration (seconds) for host-local tz detector. 0 disables cache. "
                    "Env: ENSEMBLE_SCHEDULING_HOST_LOCAL_TZ_CACHE_SECONDS.",
    )
    negative_cache_seconds: int = Field(
        default=60,
        description="Cache duration (seconds) for NEGATIVE host-local tz results (no detection). "
                    "min(60, host_local_tz_cache_seconds) applied. Architecture §4.4. "
                    "Env: ENSEMBLE_SCHEDULING_NEGATIVE_CACHE_SECONDS.",
    )
    # ── scheduler deferred-delivery bounds (commission
    #    ``scheduler-deferred-alarm-delivery``; decisions.md DEC-19) ─────
    # Pydantic-settings, NOT DDL — the migration delta stays EMPTY (plan
    # §(d) D5). Both bounds are checked at FIRE TICKS ONLY (no polling
    # loop — the hard non-goal).
    defer_max_count: int = Field(
        default=16,
        ge=1,
        description="Max coalesced deferral occurrences per generation. "
                    "At saturation the count PINS at this value and the delivered "
                    "body carries the saturating '<cap>+ occurrences' display "
                    "(never min(count+1, cap)). "
                    "Env: ENSEMBLE_SCHEDULING_DEFER_MAX_COUNT.",
    )
    defer_max_age_seconds: int = Field(
        default=86400,
        ge=60,
        description="Max age (seconds) of the non-delivery episode carrier "
                    "('_defer_since'). On breach the episode terminates VISIBLY: "
                    "the still-pending delivery is abandoned with ONE guarded "
                    "statement and the occurrence is consumed with a terminal "
                    "'failed' row (reason 'nondelivery_age_cap') + a WARNING. "
                    "Env: ENSEMBLE_SCHEDULING_DEFER_MAX_AGE_SECONDS.",
    )


#: Retired config keys (engine-arc dead-knob sweep). Single source of truth
#: shared by ``load_config`` (pops) and ``config_compat_contract`` (tolerated
#: set). Adding a key here surfaces in BOTH the pop behavior and the contract.
RETIRED_CONFIG_KEYS: dict[str, tuple[str, ...]] = {
    "persistence": ("checkpointer_db_path", "checkpoint_interval"),
    "services": ("worker_poll_interval", "lease_heartbeat_interval_seconds"),
}


class EngineConfig(BaseSettings):
    """Configuration for the central polling/event engine (Engine Arc P1).

    Env prefix ``ENSEMBLE_ENGINE_`` (the commission names it explicitly —
    NOT ``SERVICES_ENGINE_*``; engine knobs are a different subsystem's
    knobs and must not pollute the flat ``ServicesConfig`` — plan D1.8).
    [Non-absolute wording — AMD-11: the former "70-field" count rotted
    (tree truth 68 after the T1.12 dead-knob cleanup); this class is
    large enough that a literal count is a lie in waiting.]

    **DORMANCY TRUTH TABLE (D1.9 / CS-5 — three INDEPENDENT axes).** P1
    freezes the NAMES only; P3/P4 implement the reads.

    1. ``enabled`` (``ENSEMBLE_ENGINE_ENABLED``) — does the tick loop run?
       Defaults **True**.
    2. ``shadow_mode`` (``ENSEMBLE_ENGINE_SHADOW_MODE``) — is due-ness
       computed and ``would_fire`` recorded while ``execute_fn`` is NEVER
       invoked? Defaults **True**.
    3. ``SERVICES_<MODULE>_USE_ENGINE`` (a separate, later-phase family) —
       per-module execution ownership; OFF means the module's legacy loop
       keeps execution. Zero flags are set in Phase 1.

    The shipped combination is ``enabled=True`` + ``shadow_mode=True`` +
    zero ``USE_ENGINE`` flags: **registered, observing, executing nothing**.
    ``enabled=False`` stays the one-flag full-off.

    AMD-8 RESOLVER NOTE (read by P3's fail-to-legacy resolver): a
    MALFORMED / missing VALUE means fail-to-legacy (``engine_enabled =
    False``, fail-closed); an ABSENT environment variable means the
    pydantic default above (``enabled=True`` — observing). Absent and
    malformed are deliberately different outcomes so a zero-env boot can
    never silently kill the observatory.

    The yaml ``engine:`` section in ``config.yaml`` is passed through by
    ``load_config`` ONLY when it is present (the ``job_system`` /
    ``scheduling`` pattern), so the ``ENSEMBLE_ENGINE_*`` env source stays
    the canonical resolver for absent keys.
    """

    model_config = SettingsConfigDict(env_prefix="ENSEMBLE_ENGINE_")

    enabled: bool = Field(
        default=True,
        description=(
            "Axis 1 of the dormancy truth table: does the tick loop run? "
            "Default True. False = the one-flag full-off (the engine still "
            "constructs and exposes its registration inventory). "
            "Env: ENSEMBLE_ENGINE_ENABLED."
        ),
    )
    shadow_mode: bool = Field(
        default=True,
        description=(
            "Axis 2: compute due-ness and record would_fire/SKIPPED_SHADOW "
            "evidence while execute_fn is NEVER invoked. Default True (the "
            "shipped dormant posture — 'dormant' is not 'absent'). "
            "Env: ENSEMBLE_ENGINE_SHADOW_MODE."
        ),
    )
    tick_resolution_seconds: float = Field(
        default=1.0,
        ge=0.1,
        description=(
            "Tick-loop resolution (seconds). One engine task owns the loop "
            "and sleeps this long between due-set computations — never a "
            "per-job sleep loop (phase2 D2.1). "
            "Env: ENSEMBLE_ENGINE_TICK_RESOLUTION_SECONDS."
        ),
    )
    tick_workers: int = Field(
        default=2,
        ge=1,
        description=(
            "Size of the engine's dedicated ThreadPoolExecutor used by the "
            "DEDICATED_EXECUTOR concurrency class (CPU-bound work must not "
            "steal the shared db_offload permits — phase2 D2.2). "
            "Env: ENSEMBLE_ENGINE_TICK_WORKERS."
        ),
    )
    watchdog_interval_seconds: float = Field(
        default=5.0,
        gt=0,
        description=(
            "Cadence (seconds) of the engine-independent daemon-thread "
            "watchdog sampler (phase4 D4.8 — a config value, never a "
            "literal). Env: ENSEMBLE_ENGINE_WATCHDOG_INTERVAL_SECONDS."
        ),
    )
    boot_max_window_seconds: float = Field(
        default=120.0,
        gt=0,
        description=(
            "The boot window the watchdog's stall threshold derives from: "
            "stall when last-tick age > 3 x tick_resolution_seconds + "
            "boot_max_window_seconds (phase4 D4.6). Default 120.0 = the "
            "Emperor boot SLO (boot_epoch -> readyz-green <= 120s). "
            "Env: ENSEMBLE_ENGINE_BOOT_MAX_WINDOW_SECONDS."
        ),
    )
    boot_sweep_deadline_seconds: float = Field(
        default=15.0,
        gt=0,
        description=(
            "Per-pass deadline for an engine BOOT_SWEEP pass (awaited, "
            "hard-deadlined; expiry logs ERROR and boot CONTINUES — boot "
            "hygiene must never block boot). "
            "Env: ENSEMBLE_ENGINE_BOOT_SWEEP_DEADLINE_SECONDS."
        ),
    )
    boot_pass_deadline_seconds: float = Field(
        default=30.0,
        gt=0,
        description=(
            "Per-pass deadline for an engine BOOT_PASS pass (awaited, "
            "best-effort). Env: ENSEMBLE_ENGINE_BOOT_PASS_DEADLINE_SECONDS."
        ),
    )
    extend_ceiling_seconds: float = Field(
        default=30.0,
        gt=0,
        description=(
            "Ceiling (seconds) for an extend-policy await before the "
            "dispatch is treated as a late failure (W-2). On breach the "
            "existing TPE/dead escalation path takes over. The await is "
            "bounded by asyncio.wait_for(asyncio.shield(task), "
            "timeout=ceiling); on breach the task is then cancelled "
            "(task.cancel()) and a bounded asyncio.gather awaits only the "
            "cancelled task's settle. The to_thread payloads at "
            "daemon/services/engine/execution.py:148/:184/:293 are NOT "
            "bounded by this await ceiling — a payload already past "
            "cancellation cannot be force-killed (residual thread-escape "
            "window). "
            "Env: ENSEMBLE_ENGINE_EXTEND_CEILING_SECONDS."
        ),
    )
    retry_backoff_cap_seconds: float = Field(
        default=30.0,
        gt=0,
        description=(
            "Cap (seconds) on a single retry backoff sleep so a long "
            "backoff cannot stall the whole tick loop (W-2). "
            "Env: ENSEMBLE_ENGINE_RETRY_BACKOFF_CAP_SECONDS."
        ),
    )
    run_retention_days: int = Field(
        default=30,
        ge=1,
        description=(
            "Retention window for engine_runs rows in days. P1 only fixes "
            "the KNOB (config surface); the prune sweep itself rides the "
            "module-migration tail (routed follow-up, phase1 section 5 "
            "retention note / AMD-1(e)). "
            "Env: ENSEMBLE_ENGINE_RUN_RETENTION_DAYS."
        ),
    )


    @field_validator("enabled", mode="before")
    @classmethod
    def _coerce_engine_enabled_empty_to_safe(cls, value: Any) -> Any:
        """AMD-8: absent => pydantic default; empty/malformed => safe (False).

        Fail-to-legacy: an unreadable engine switch must never make the
        engine own execution. A non-boolean, non-str, non-int value (e.g. a
        list/dict) is NOT a kill switch and keeps fail-fast ValidationError.
        """
        if value is None:
            return False
        if isinstance(value, bool):
            return value
        if isinstance(value, int):
            if value == 0:
                return False
            if value == 1:
                return True
            raise ValueError(
                f"enabled must be a boolean-like value (got {value!r})"
            )
        if isinstance(value, str):
            s = value.strip().lower()
            if s == "":
                return False
            if s in ("0", "false", "no", "off"):
                return False
            if s in ("1", "true", "yes", "on"):
                return True
            return False
        raise ValueError(f"enabled must be a boolean-like value (got {value!r})")

    @field_validator("shadow_mode", mode="before")
    @classmethod
    def _coerce_engine_shadow_mode_empty_to_safe(cls, value: Any) -> Any:
        """AMD-8: absent => default (True); empty/malformed => safe (True).

        Safe shadow value is True (never invoke execute_fn).
        """
        if value is None:
            return True
        if isinstance(value, bool):
            return value
        if isinstance(value, int):
            if value == 0:
                return False
            if value == 1:
                return True
            raise ValueError(
                f"shadow_mode must be a boolean-like value (got {value!r})"
            )
        if isinstance(value, str):
            s = value.strip().lower()
            if s == "":
                return True
            if s in ("0", "false", "no", "off"):
                return False
            if s in ("1", "true", "yes", "on"):
                return True
            return True
        raise ValueError(
            f"shadow_mode must be a boolean-like value (got {value!r})"
        )


class NotifyUserConfig(BaseSettings):
    """Configuration for the ``notify_user`` tool (ari-voice, 2026-10-25).

    Class name + env prefix per the N8 fold-2 ruling: ``NotifyUserConfig``
    with prefix ``ENSEMBLE_NOTIFY_USER_`` (consistent with tool
    ``notify_user`` / category ``notify-user``). Auto-covered by the
    tests' ``_TRACKED_ENV_PREFIXES = ("OPENAI_", "ENSEMBLE_")`` prefix
    match in ``tests/conftest.py`` (no conftest edits required).

    The kill-switch (N9) is ``enabled`` — ``false`` disables the tool
    with the typed refusal ``notify_disabled``.
    """

    model_config = SettingsConfigDict(env_prefix="ENSEMBLE_NOTIFY_USER_")

    enabled: bool = Field(
        default=True,
        description="Kill-switch (N9). false disables the notify_user tool "
                    "with the typed refusal notify_disabled. Cheap insurance "
                    "against the disclosed prompt-injection exfil residual. "
                    "Env: ENSEMBLE_NOTIFY_USER_ENABLED.",
    )
    max_per_hour: int = Field(
        default=6,
        ge=1,
        description="M — the rolling-hour cap PER RESOLVED DESTINATION "
                    "(target_hash = sha256(source_id + ':' + external_user_id), "
                    "W1), counted from the notify_audit ledger (C3 "
                    "commit-before-count; ONLY accepted rows consume budget, "
                    "N3). Calibrated to the 1800s self-alarm floor. "
                    "Env: ENSEMBLE_NOTIFY_USER_MAX_PER_HOUR.",
    )
    min_interval_seconds: int = Field(
        default=60,
        ge=0,
        description="OWNER: this field lives on ``NotifyUserConfig`` "
                    "(env ENSEMBLE_NOTIFY_USER_MIN_INTERVAL_SECONDS) — the "
                    "``notify_user`` tool's rate limiter, NOT a SERVICES_* "
                    "knob and NOT a periodic-engine interval. It must not be "
                    "moved (a field move would change its env var and "
                    "silently disable a live knob — engine-arc P1 T1.13). "
                    "Value: the >=60s per-instance interval proxy for N=1/turn "
                    "(strict turn identity is not tool-visible; turns are "
                    "serialized per instance). Baseline = the instance's "
                    "last ACCEPTED-class ledger row (fold-able 4 pin) — "
                    "refusals never extend the cooldown. "
                    "Env: ENSEMBLE_NOTIFY_USER_MIN_INTERVAL_SECONDS.",
    )
    timeout_seconds: float = Field(
        default=10.0,
        gt=0,
        description="The ONE never-block bound (W4): wait_for(preflight + "
                    "send + retry, timeout). Every path returns within this "
                    "budget; backoff is computed from the remaining budget. "
                    "Env: ENSEMBLE_NOTIFY_USER_TIMEOUT_SECONDS.",
    )
    max_chars: int = Field(
        default=2000,
        ge=1,
        description="D6 size cap — the tool-side rejection bound BEFORE any "
                    "resolution or dispatch (single-chunk policy: one notify "
                    "= one chat message). 2000 reuses DISCORD_MAX_MESSAGE_"
                    "LENGTH; the adapter's post-format split residual is "
                    "disclosed. Env: ENSEMBLE_NOTIFY_USER_MAX_CHARS.",
    )


# ── The prompt-assent fail-closed defaults (D-2 / K-9 — ONE home) ─────────
#
# Declared BEFORE ``PromptAssentConfig`` (the M5 pattern: the
# ``Field(default=...)`` references below need the names at
# class-construction time). Consumed by:
#   (a) the ``PromptAssentConfig`` field defaults (this module),
#   (b) the tool layer's call-time resolver
#       (``daemon/tools/prompt_assent.py`` IMPORTS both names from here —
#       never a second literal).
# The architect's D-2 ruling @ ``df8da01a6``: ONE fail-closed OFF default
# constant consumed by BOTH the Phase-2 resolver and this class — the
# prior "resolver off / class on" split is a defect under either default
# and is reconciled here. The defaults LIVE here (this module), not in
# the tool module: config is the bottom layer and the
# ``notify_user``/M5 precedent already runs tool-layer ← config imports.
PROMPT_ASSENT_DEFAULT_ENABLED: bool = False
PROMPT_ASSENT_DEFAULT_HOURLY_MISMATCH_BUDGET: int = 10


class PromptAssentConfig(BaseSettings):
    """Configuration for the ``prompt_assent`` tool (prompt-assent lane,
    2026-11-10).

    Class name + env prefix per the architect's D-2 / H-11 ruling
    (``architecture-recommendation.md`` @ ``df8da01a6``):
    ``PromptAssentConfig`` with prefix ``ENSEMBLE_PROMPT_ASSENT_``. The
    RETIRED planner-drift spellings (the ``PromptAssist`` stem, §7
    defect 1) must never appear anywhere in the tree — a structural pin
    greps for both retired literals. Auto-covered by the tests'
    ``_TRACKED_ENV_PREFIXES = ("OPENAI_", "ENSEMBLE_")`` prefix match in
    ``tests/conftest.py`` (no conftest edits required).

    THE DEFAULT IS OFF — fail-closed (D-2 OVERRULED the planner's
    fail-open): ``ENSEMBLE_PROMPT_ASSENT_ENABLED`` unset OR invalid ⇒ the
    lane is off ⇒ the tool refuses ``lane-disabled`` (the tool STAYS
    registered; ``mint`` is refused too). This is the first lane in the
    tree that can change a live agent's own guardrails through a chat
    message; the house's most recent user-ratified posture for a
    novel authority surface (Decision Module P1, 2026-11-09: "dormant by
    default, nothing decides anything") is exactly this shape. Arming is
    ONE env var per environment — no code change.

    BOTH consumers — this class and the tool's call-time resolver — read
    the SAME ``PROMPT_ASSENT_DEFAULT_ENABLED`` constant (declared
    above); a structural pin proves neither re-declares it.

    ENV-ONLY (the ``nest_report`` precedent): this section has NO
    ``config.yaml`` block and ``load_config`` has NO pass-through for
    it, so a hand-added yaml block would be silently ignored — and would
    ALSO shadow the env knob (explicit kwargs beat env at pydantic-init;
    the defect class the ``memoir_reflection`` fold names). The tool
    reads the knob AT CALL TIME (the ``notify_user`` ``_resolve_bounds``
    shape), so an env flip needs no restart.
    """

    model_config = SettingsConfigDict(env_prefix="ENSEMBLE_PROMPT_ASSENT_")

    enabled: bool = Field(
        default=PROMPT_ASSENT_DEFAULT_ENABLED,
        description="The lane kill-switch (D-2). Default OFF — fail-closed: "
                    "unset or invalid ⇒ the prompt_assent tool refuses "
                    "lane-disabled (the tool stays registered; mint is "
                    "refused too). Arming is ONE env var per environment. "
                    "Env: ENSEMBLE_PROMPT_ASSENT_ENABLED.",
    )
    hourly_mismatch_budget: int = Field(
        default=PROMPT_ASSENT_DEFAULT_HOURLY_MISMATCH_BUDGET,
        ge=1,
        description="K-9 / D-3b — the per-relay-instance hourly "
                    "token-mismatch bound. The MECHANISM is P2-owned "
                    "(an in-RAM counter keyed by relay instance, cleared "
                    "by the hour bucket and by a restart); exhaustion ⇒ "
                    "the typed refusal mismatch-budget-exceeded. "
                    "Env: ENSEMBLE_PROMPT_ASSENT_HOURLY_MISMATCH_BUDGET.",
    )


class NestReportConfig(BaseSettings):
    """Configuration for the ``report_anomaly`` tool (nest-anomaly-report).

    Class name + env prefix per the R9 naming ruling: the OPERATIONAL
    surfaces take the ``nest-`` prefix (``NestReportConfig`` /
    ``ENSEMBLE_NEST_REPORT_``), while the DATA layer keeps the
    ``anomaly-`` names (the ``anomaly_reports`` / ``anomaly_clusters``
    tables, the ``report_anomaly`` tool function). Auto-covered by the
    tests' ``_TRACKED_ENV_PREFIXES = ("OPENAI_", "ENSEMBLE_")`` prefix
    match in ``tests/conftest.py`` (no conftest edits required).

    The kill-switch is ``enabled`` — ``false`` disables the tool with
    the typed refusal ``tool-disabled``. The per-writer deny list is
    ``disabled_agents`` (AM-16) — the surgical lever the whole-surface
    kill-switch lacks.

    AM-10 — THE BUDGET IS PER AGENT **TYPE**
    ---------------------------------------
    ``agent_id`` is the agent TYPE (the instance's agent type, e.g.
    ``worker``), never the instance id. Consequences, stated here
    because the field docs below are the agent-visible surface:

    * SPAWNING DOES NOT MULTIPLY THE BUDGET — an orchestrator that
      spawns fifty workers still spends ONE ``worker`` budget.
    * A TYPE'S INSTANCES SHARE ONE BUDGET (the noisy-neighbour
      trade-off: one agent's burst can consume its siblings' quota).
    * The KEY SPACE IS NOT AGENT-EXPANDABLE — custom agents exist
      only through the auth-gated REST route, so the distinct budget
      keys are fixed by the in-repo agent catalogue (re-derived at
      each release).

    AM-16 — THE DEFAULT-ON POSTURE IS CONDITIONAL
    ---------------------------------------------
    ``enabled`` defaults to ``True`` IFF the four security amendments
    (AM-9 capacity fences, AM-11 scrub fence, AM-12 board ceilings,
    AM-13 board-item ceilings) have landed AND are verified by the
    lane's gate. If any of the four is missing or unverified at gate
    time, the lane ships default-OFF plus a mandatory morning-report
    disclosure. The env kill-switch stays the operator escape hatch
    in either case. This field doc IS that conditionality, written
    where an operator will read it.
    """

    model_config = SettingsConfigDict(env_prefix="ENSEMBLE_NEST_REPORT_")

    enabled: bool = Field(
        default=True,
        description="Kill-switch (N9 mirror). false disables the "
                    "report_anomaly tool with the typed refusal "
                    "tool-disabled. DEFAULT-ON IS CONDITIONAL (AM-16): "
                    "the default stays True IFF AM-9 + AM-11 + AM-12 + "
                    "AM-13 have landed and are verified by the lane's "
                    "gate; if any is missing or unverified at gate time "
                    "the lane ships default-OFF plus a mandatory "
                    "morning-report disclosure line. Restart-required. "
                    "Env: ENSEMBLE_NEST_REPORT_ENABLED.",
    )
    rate_window_seconds: int = Field(
        default=600,
        ge=1,
        description="The minor/major rate window (R5b) — 10 minutes. "
                    "Env: ENSEMBLE_NEST_REPORT_RATE_WINDOW_SECONDS.",
    )
    rate_max_per_agent: int = Field(
        default=5,
        ge=1,
        description="The minor/major cap per rolling window, counted "
                    "from ACCEPTED rows only (a refused report never "
                    "consumes budget). AM-10: the budget key is the "
                    "agent TYPE, so a type's instances SHARE one "
                    "budget and SPAWNING DOES NOT MULTIPLY IT (the key "
                    "space is not agent-expandable). N3: the check is "
                    "read-then-insert, so '5 per 10 min' is "
                    "BEST-EFFORT under concurrency, not a hard "
                    "invariant. Env: "
                    "ENSEMBLE_NEST_REPORT_RATE_MAX_PER_AGENT.",
    )
    critical_window_seconds: int = Field(
        default=3600,
        ge=1,
        description="The critical rate window (R5b) — 1 hour. "
                    "Env: ENSEMBLE_NEST_REPORT_CRITICAL_WINDOW_SECONDS.",
    )
    critical_max_per_agent: int = Field(
        default=20,
        ge=1,
        description="The critical cap per rolling hour. Critical "
                    "reports are EXEMPT from the minor/major cap but "
                    "capped here — a nest-wide critical burst past "
                    "this is still VISIBLE (the cluster exists and the "
                    "rate-limited counter spikes; the counter is "
                    "itself a nest-distress signal). AM-10: the key is "
                    "the agent TYPE (instances share one budget; "
                    "spawning does not multiply it). Env: "
                    "ENSEMBLE_NEST_REPORT_CRITICAL_MAX_PER_AGENT.",
    )
    excerpt_max_messages: int = Field(
        default=5,
        ge=1,
        description="R6 — how many ERROR-BEARING tool messages the "
                    "excerpt keeps (the last N of the scan window). "
                    "Env: ENSEMBLE_NEST_REPORT_EXCERPT_MAX_MESSAGES.",
    )
    excerpt_max_chars_per_message: int = Field(
        default=500,
        ge=1,
        description="R6 — the per-excerpt character cap. Env: "
                    "ENSEMBLE_NEST_REPORT_EXCERPT_MAX_CHARS_PER_MESSAGE.",
    )
    excerpt_max_total_chars: int = Field(
        default=2000,
        ge=1,
        description="R6 — the total excerpt character cap across the "
                    "kept excerpts. Env: "
                    "ENSEMBLE_NEST_REPORT_EXCERPT_MAX_TOTAL_CHARS.",
    )
    cluster_window_seconds: int = Field(
        default=900,
        ge=1,
        description="R5 — the clustering sliding window W (15 min), "
                    "measured from the cluster's LAST report (never "
                    "fixed buckets: a fixed bucket splits one incident "
                    "that spans a boundary). Env: "
                    "ENSEMBLE_NEST_REPORT_CLUSTER_WINDOW_SECONDS.",
    )
    resolve_window_seconds: int = Field(
        default=3600,
        ge=1,
        description="R5 — the DERIVED resolution window (1h): a "
                    "cluster reads as open while last_report_at >= "
                    "now - this. There is no status column and no "
                    "reopen race. Env: "
                    "ENSEMBLE_NEST_REPORT_RESOLVE_WINDOW_SECONDS.",
    )
    wedge_match_window_seconds: int = Field(
        default=300,
        ge=1,
        description="AM-8d — the wedge cross-link window: a capture "
                    "matches when its captured_at is within +/- this "
                    "window of the report AND its boot_epoch equals "
                    "the report's (canonicalized to naive-UTC on BOTH "
                    "sides). Env: "
                    "ENSEMBLE_NEST_REPORT_WEDGE_MATCH_WINDOW_SECONDS.",
    )
    description_max_chars: int = Field(
        default=1000,
        ge=1,
        description="The description cap (authored text; over-length "
                    "input truncates with an envelope note, never a "
                    "refusal). Env: "
                    "ENSEMBLE_NEST_REPORT_DESCRIPTION_MAX_CHARS.",
    )
    suspected_cause_max_chars: int = Field(
        default=500,
        ge=1,
        description="The suspected_cause cap (authored text; "
                    "over-length input truncates with an envelope "
                    "note, never a refusal). Env: "
                    "ENSEMBLE_NEST_REPORT_SUSPECTED_CAUSE_MAX_CHARS.",
    )
    retention_days: int = Field(
        default=30,
        ge=1,
        description="R6 — the retention window for reports AND "
                    "clusters (30 days). Env: "
                    "ENSEMBLE_NEST_REPORT_RETENTION_DAYS.",
    )
    retention_batch_size: int = Field(
        default=500,
        ge=1,
        description="R6 — the batched retention DELETE size (LIMIT per "
                    "batch; the caller loops). Env: "
                    "ENSEMBLE_NEST_REPORT_RETENTION_BATCH_SIZE.",
    )
    refusal_ledger_max_per_agent: int = Field(
        default=10,
        ge=0,
        description="AM-9 — the refusal-ledger fence: at most this "
                    "many rate-limited ledger rows per agent TYPE per "
                    "window. Beyond it the SAME rate-limited envelope "
                    "returns with NO ledger row (the metric is the "
                    "scalable signal; the ledger is for morning "
                    "review). AM-10: the key is the agent TYPE. Env: "
                    "ENSEMBLE_NEST_REPORT_REFUSAL_LEDGER_MAX_PER_AGENT.",
    )
    max_rows_global: int = Field(
        default=50000,
        ge=1,
        description="AM-9 (F-1 correction) — the SINGLE TOTAL-row "
                    "bound (accepted + refused; the refusal-ledger "
                    "INSERT is gated by it too). This is the nest-wide "
                    "WALL: at the ceiling the envelope is "
                    "capacity-exhausted, NO row is written, and the "
                    "capacity-exhausted counter increments. Env: "
                    "ENSEMBLE_NEST_REPORT_MAX_ROWS_GLOBAL.",
    )
    max_rows_per_tree_root: int = Field(
        default=2000,
        ge=1,
        description="AM-9 / C3(ii) — the per-tree row cap. It SHEDS, "
                    "it NEVER refuses: at the threshold the oldest "
                    "rows for that tree are trimmed in batches (with "
                    "the per-cluster report_count decremented per "
                    "AM-6), so one tree can never go dark — the "
                    "durable critical record is the board item, which "
                    "the trim does not remove. Env: "
                    "ENSEMBLE_NEST_REPORT_MAX_ROWS_PER_TREE_ROOT.",
    )
    max_accepted_per_hour_global: int = Field(
        default=1500,
        ge=1,
        description="AM-9 — the pre-harvest global ceiling on ACCEPTED "
                    "reports per hour. D3: 5,000 -> 2,000 -> 1,500 — "
                    "the budget key is the agent TYPE (the key count "
                    "follows the in-repo agent catalogue, re-derived at "
                    "each release), so the maximal steady rate is "
                    "keys x (30 minor/major + 20 critical) and 1,500 "
                    "binds in steady state. This knob is an "
                    "OPERATOR BRAKE, not a security fence (the per-type "
                    "caps are the inner brake). Env: "
                    "ENSEMBLE_NEST_REPORT_MAX_ACCEPTED_PER_HOUR_GLOBAL.",
    )
    disabled_agents: str = Field(
        default="",
        description="AM-16 — the per-writer deny list: a "
                    "comma-separated list of agent TYPE ids. A listed "
                    "writer gets the typed refusal tool-disabled while "
                    "the other writers in the same boot are unaffected. "
                    "Checked PRE-rate-gate. Restart-required. Env: "
                    "ENSEMBLE_NEST_REPORT_DISABLED_AGENTS.",
    )
    max_board_items_per_tree_root_per_hour: int = Field(
        default=3,
        ge=1,
        description="AM-13 — the per-tree board-item ceiling per hour. "
                    "Beyond it the board surface appends a NOTE to the "
                    "tree's most recent anomaly board item instead of "
                    "creating another one (the suppressed counter "
                    "increments). Enforced in phase 2's board sink. "
                    "Env: "
                    "ENSEMBLE_NEST_REPORT_MAX_BOARD_ITEMS_PER_TREE_ROOT_PER_HOUR.",
    )
    max_board_items_per_hour_global: int = Field(
        default=20,
        ge=1,
        description="AM-13 (W-6 correction: 50 -> 20) — the global "
                    "board-item ceiling per hour: 20/h = 480/day, "
                    "which matches the architect's stated harm bound "
                    "and trips under a uniform multi-tree flood. "
                    "Enforced in phase 2's board sink. Env: "
                    "ENSEMBLE_NEST_REPORT_MAX_BOARD_ITEMS_PER_HOUR_GLOBAL.",
    )

# ── Memoir Store v1 — the kill-switch knob (phase 0, D0.4/D0.5) ─────────────
#
# ONE authority for the memoir surface toggle. The raw environment
# string is classified INSIDE this model (``field_validator(mode="before")``
# on :class:`MemoirConfig`) — never by a consumer. Three parsers would be
# three truths, and the fail-closed rule would have to be re-implemented
# three times.
#
# The knob truth table (canonical — copied verbatim into
# ``daemon/tools/memoir_knob.py``, which is the single authority for
# phases 3/4/5/6):
#
#   | ``ENSEMBLE_MEMOIR_ENABLED`` | Resolved | Surface | Log (once per boot) |
#   |---|---|---|---|
#   | absent | config default (**ON** in v1) | ENABLED | **WARNING** |
#   | empty string | = absent | ENABLED | as above |
#   | ``true``/``1``/``yes``/``on``/``t``/``y`` (any case) | true | ENABLED | INFO |
#   | ``false``/``0``/``no``/``off``/``f``/``n`` (any case) | false | DISABLED | INFO |
#   | any other present value | **INDETERMINATE** | **DISABLED (fail closed)** | **WARNING** |
#   | unparseable AND the fallback also fails | — | DISABLED | ERROR |
#
# WHY A ``mode="before"`` VALIDATOR (mechanism N-2): a plain
# ``bool`` field would raise on a garbage value BEFORE any resolver
# could classify it, and the raise would abort the boot instead of
# failing the surface closed. The before-validator maps the raw string
# onto the table above and never raises.
#
# DELIBERATE DIVERGENCE from ``notify_user`` (D0.6): ``notify_user``
# REPAIRS a garbage value to the validated fallback (= the default =
# ON) and is therefore FAIL-OPEN. The memoir knob FAILS CLOSED on the
# indeterminate case (DR-3). The cost asymmetry decides it: a mis-set
# notify knob leaves a bounded, rate-limited, audited chat message; a
# mis-set memoir knob leaves unbounded, append-only, never-hard-deleted
# first-person narrative rows.
#
# ACCEPTED RESIDUAL (D0.8): a MISSPELLED variable NAME is
# indistinguishable from unset, so the surface is ON and only the
# per-boot WARNING distinguishes it. Unpreventable by any knob design —
# the mitigation is LOUDNESS, not prevention.

MEMOIR_ENABLED_ENV_VAR = "ENSEMBLE_MEMOIR_ENABLED"

#: Canonical truthy spellings (case-insensitive, whitespace-trimmed).
MEMOIR_TRUTHY_VALUES: frozenset[str] = frozenset(
    {"true", "1", "yes", "on", "t", "y"}
)
#: Canonical falsy spellings (case-insensitive, whitespace-trimmed).
MEMOIR_FALSY_VALUES: frozenset[str] = frozenset(
    {"false", "0", "no", "off", "f", "n"}
)

# Resolution codes — the vocabulary the knob module maps onto log levels.
MEMOIR_RESOLUTION_DEFAULT = "default"
MEMOIR_RESOLUTION_EXPLICIT_ON = "explicit_on"
MEMOIR_RESOLUTION_EXPLICIT_OFF = "explicit_off"
MEMOIR_RESOLUTION_CONFIG = "config"
MEMOIR_RESOLUTION_INDETERMINATE = "indeterminate"
MEMOIR_RESOLUTION_UNPARSEABLE = "unparseable"
MEMOIR_RESOLUTION_ERROR = "error"
# The NUMERIC half of the vocabulary (added with the proposal lane's
# fetch-cap multiplier). The Enabled-flags codes above are UNCHANGED — a
# v1 pin reads them verbatim; these two are ADDITIVE and say what the
# boolean codes cannot: that a legal value was set by the operator
# (``explicit_value``) or that a legal-but-out-of-range value was
# CLAMPED into the legal band (``clamped``). ``indeterminate`` remains
# the GARBAGE row (a fail-closed value, never a wide one).
MEMOIR_RESOLUTION_EXPLICIT_VALUE = "explicit_value"
MEMOIR_RESOLUTION_CLAMPED = "clamped"


def classify_memoir_enabled(raw: str) -> tuple[bool, str, str | None]:
    """Classify a raw ``ENSEMBLE_MEMOIR_ENABLED`` value (pure).

    This is the truth-table implementation. It lives with the model
    because the model is the knob's single authority (D0.4/N-2): the raw
    environment string is classified HERE, inside the model layer, and
    no consumer ever classifies it for itself.

    Args:
        raw: The raw environment string (the exact value the operator
            set — it is NOT lower-cased or trimmed by the caller, this
            function does both).

    Returns:
        ``(enabled, resolution, rejected_value)`` where ``enabled`` is
        the resolved surface state, ``resolution`` is one of the
        ``MEMOIR_RESOLUTION_*`` codes, and ``rejected_value`` is the
        offending raw string for the indeterminate case (else ``None``).
    """
    text = raw.strip()
    if not text:
        # Empty string == absent (truth table row 2).
        return True, MEMOIR_RESOLUTION_DEFAULT, None
    lowered = text.lower()
    if lowered in MEMOIR_TRUTHY_VALUES:
        return True, MEMOIR_RESOLUTION_EXPLICIT_ON, None
    if lowered in MEMOIR_FALSY_VALUES:
        return False, MEMOIR_RESOLUTION_EXPLICIT_OFF, None
    # INDETERMINATE -> fail CLOSED (DR-3). The rejected value is carried
    # out so the WARNING can name it.
    return False, MEMOIR_RESOLUTION_INDETERMINATE, raw


class DecisionSeamsConfig(BaseSettings):
    """Configuration for Decision Module per-seam switches (P1, shadow-only)."""

    model_config = SettingsConfigDict(env_prefix="DECISION_SEAM_")

    snapshot_l3_selection_enabled: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "snapshot_l3_selection_enabled",
            "DECISION_SEAM_SNAPSHOT_L3_SELECTION",
            "DECISION_SEAM_SNAPSHOT_L3_SELECTION_ENABLED",
        ),
        description=(
            "Whether S1 (snapshot L3 selection) overlay consult is enabled. "
            "Default False. Env: DECISION_SEAM_SNAPSHOT_L3_SELECTION."
        ),
    )
    snapshot_l3_selection_stage: str = Field(
        default="shadow",
        validation_alias=AliasChoices(
            "snapshot_l3_selection_stage",
            "DECISION_SEAM_SNAPSHOT_L3_SELECTION_STAGE",
        ),
        description=(
            "Stage for S1 (snapshot L3 selection) overlay. "
            "Default 'shadow'. Env: DECISION_SEAM_SNAPSHOT_L3_SELECTION_STAGE."
        ),
    )


class DecisionConfig(BaseSettings):
    """Configuration for Decision Module (P1, shadow-only).

    Namespace for the typed overlay client, kill channels, and seams.
    Base URL and API key reuse OPENAI_* values by default (never mint
    new key material); the reuse itself is resolved in
    ``daemon/services/decision/config.py`` ``resolve_values`` (the
    OPENAI fallback lives there, not as a property on this class).
    Model defaults to 'decision' (purpose-id literal, already in _ALLOWED_MODELS_DEFAULT).
    """

    model_config = SettingsConfigDict(env_prefix="DECISION_")

    base_url: str = Field(
        default="",
        description="Decision proxy base URL (defaults to OPENAI_BASE_URL if empty). Env: DECISION_BASE_URL.",
    )
    api_key: str = Field(
        default="",
        description="Decision proxy API key (defaults to OPENAI_API_KEY if empty). Env: DECISION_API_KEY.",
    )
    model: str = Field(
        default="",
        description="Decision purpose-id model (resolves to 'decision' if empty). Env: DECISION_MODEL.",
    )
    timeout_s: float = Field(
        default=5.0,
        gt=0,
        description="Per-lane call timeout in seconds. Env: DECISION_TIMEOUT_S.",
    )
    cost_ceiling_usd: float = Field(
        default=50.0,
        gt=0,
        description="Ratified global monthly cost ceiling in USD. Env: DECISION_COST_CEILING_USD.",
    )
    token_ceiling: int = Field(
        default=10_000_000,
        gt=0,
        description="Global monthly token ceiling fail-safe. Env: DECISION_TOKEN_CEILING.",
    )
    cost_floor_per_attempt_usd: float = Field(
        default=0.0005,
        ge=0,
        description=(
            "D3 per-attempt conservative cost floor in USD, applied to any "
            "socket-reaching attempt that carries no usage. Env: "
            "DECISION_COST_FLOOR_PER_ATTEMPT_USD. Lives beside the per-model "
            "rate table. 0.0 disables the floor."
        ),
    )
    pricing_usd_per_million_tokens: str = Field(
        default="",
        description="JSON object mapping model to USD rate per million tokens. Env: DECISION_PRICING_USD_PER_MILLION_TOKENS.",
    )
    global_enabled: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "global_enabled",
            "DECISION_ENABLED",
            "DECISION_GLOBAL_ENABLED",
        ),
        description="Global master kill switch for Decision Module. Default False. Env: DECISION_ENABLED.",
    )
    seams: DecisionSeamsConfig = Field(default_factory=DecisionSeamsConfig)

# ── the Memoir Store v2 three-class numeric governance (V2-16 / §3-A4) ──
#
# ONE shared classifier, consumed by EVERY v2 numeric field through a
# ``mode="before"`` Pydantic validator. The three classes (the §3-A4
# truth tables) are:
#
# | Class | Knobs | Unset | Garbage / out-of-range |
# |---|---|---|---|
# | Enabled flags | ``ENSEMBLE_MEMOIR_REFLECTION_ENABLED`` | ON + one WARNING naming the var (DR-3 verbatim) | fail-CLOSED OFF + WARNING naming the value |
# | Budget bounds | syntheses/pass, chars/synthesis, LLM calls/pass, nightly cap, trigger sum | constitutional default + AGGREGATE WARNING naming every unset budget knob | CLAMP to default + WARNING naming value AND default. NEVER zero |
# | Cadence tunables | tick intervals, timeouts, debounce base/ceiling, force-fire | default, SILENT | default + WARNING |
#
# WHY THIS EXISTS (the anomaly it closes): a bare ``Field(gt=...)`` on a
# numeric raises ``ValidationError`` on an unparseable env var, and the
# unguarded ``load_config`` at ``api.py``/``__main__.py`` then takes the
# daemon DOWN. House anomaly ``33028b27``. The v2 lane simply must not
# EXTEND that defect — so every v2 numeric goes through this classifier,
# which NEVER raises.
#
# NEVER ZERO: a zero cap masquerades as a kill-switch, which violates the
# one-truth-per-concept rule (a "disabled" budget and a "disabled lane"
# are different facts). A garbage budget knob clamps to the constitutional
# default, never to zero.

#: The three numeric knob classes (§3-A4).
NUMERIC_CLASS_ENABLED = "enabled"
NUMERIC_CLASS_BUDGET = "budget"
NUMERIC_CLASS_CADENCE = "cadence"

#: The once-per-process log dedupe for the v2 knob warnings. A CHANGED
#: value re-warns; a repeated resolution stays quiet. This is a LOG guard
#: only — the resolved VALUE is never memoized here.
_V2_KNOB_WARNED: set[str] = set()


def _reset_v2_knob_warnings() -> None:
    """Clear the once-per-process knob-warning dedupe (test seam)."""
    _V2_KNOB_WARNED.clear()


def _emit_v2_knob_warning(message: str) -> None:
    """Emit a v2 knob warning ONCE per process (the house dedupe shape).

    A repeated resolution stays quiet; a CHANGED message re-warns (the
    dedupe is keyed on the message text).
    """
    if message in _V2_KNOB_WARNED:
        return
    _V2_KNOB_WARNED.add(message)
    logger.warning(message)


class NumericResolution(NamedTuple):
    """The resolved numeric value plus its PROVENANCE.

    The provenance is what a per-lane resolver needs and what the scalar
    view cannot carry: WHICH truth-table row produced the value
    (``resolution``), the offending raw string for the garbage row
    (``rejected_value``), and the value a clamp landed on
    (``clamped_to``). The value itself stays in ``value``.
    """

    value: Any
    resolution: str
    rejected_value: str | None
    clamped_to: Any | None
    raw: Any


def _resolve_numeric(
    raw: Any,
    *,
    default: float,
    numeric_class: str,
    name: str,
    minimum: float | None = None,
    maximum: float | None = None,
) -> NumericResolution:
    """Classify ONE numeric knob value — the shared three-class helper.

    The function NEVER raises and NEVER returns zero for a garbage input:
    a garbage value always resolves to the constitutional default (or the
    nearest legal value), so a mis-typed tuning knob can never take the
    daemon down and can never masquerade as a kill-switch.

    This is the ONE truth-table implementation for the numeric class:
    :func:`_classify_numeric` is its scalar view, and the per-lane
    resolvers consume the PROVENANCE this function returns. There is no
    second reader of what a numeric value MEANS (the A2 debt budget is
    capped at the one known duplicate).

    Args:
        raw: The incoming value — the raw env string, a YAML number, or
            ``None`` (unset). A non-string, non-numeric type is treated
            as garbage (fail-safe, never raise).
        default: The constitutional default for this knob.
        numeric_class: One of ``NUMERIC_CLASS_BUDGET`` /
            ``NUMERIC_CLASS_CADENCE`` (the ``NUMERIC_CLASS_ENABLED``
            class is a boolean flag and is served by
            :func:`_classify_enabled_flag`).
        name: The knob's env-var name — quoted in the WARNING.
        minimum: The lowest legal value. A value below it clamps UP to
            it (for a BUDGET this means "never zero": the minimum is at
            least 1).
        maximum: The highest legal value. A value above it clamps DOWN.

    Returns:
        The :class:`NumericResolution` — the resolved value plus the
        truth-table row that produced it.
    """
    if raw is None:
        # UNSET: the default stands. Budget knobs are named in the
        # AGGREGATE warning by the model (not here); cadence knobs are
        # SILENT by design (tuning, not governance).
        return NumericResolution(
            value=default,
            resolution=MEMOIR_RESOLUTION_DEFAULT,
            rejected_value=None,
            clamped_to=None,
            raw=raw,
        )
    if isinstance(raw, bool):
        # A boolean is not a number; treat it as garbage rather than
        # silently coercing True to 1.
        value: float | None = None
    elif isinstance(raw, (int, float)):
        value = float(raw)
    elif isinstance(raw, str):
        text = raw.strip()
        if not text:
            # EMPTY == ABSENT (the house truth table, row 2).
            return NumericResolution(
                value=default,
                resolution=MEMOIR_RESOLUTION_DEFAULT,
                rejected_value=None,
                clamped_to=None,
                raw=raw,
            )
        try:
            value = float(text)
        except ValueError:
            value = None
    else:
        value = None

    # An INTEGER field must resolve to an integer: pydantic refuses a
    # fractional float for an ``int`` field (a ValidationError ⇒ a boot
    # abort), so a fractional value is treated as GARBAGE here — it
    # resolves to the constitutional default with a WARNING.
    integral = isinstance(default, int) and not isinstance(default, bool)

    if value is None or (integral and not float(value).is_integer()):
        # GARBAGE: clamp to the default and WARN, naming the value AND
        # the default. NEVER zero, NEVER a raise.
        _emit_v2_knob_warning(
            f"[MemoirV2] {name}={raw!r} is not a valid number — using the "
            f"default {default:g} ({numeric_class} knob; the daemon never "
            f"aborts on a mis-set tuning value)"
        )
        return NumericResolution(
            value=default,
            resolution=MEMOIR_RESOLUTION_INDETERMINATE,
            rejected_value=raw if isinstance(raw, str) else str(raw),
            clamped_to=None,
            raw=raw,
        )

    clamped = value
    if minimum is not None and clamped < minimum:
        clamped = float(minimum)
    if maximum is not None and clamped > maximum:
        clamped = float(maximum)
    resolved_value: Any = int(clamped) if integral else clamped
    if clamped != value:
        _emit_v2_knob_warning(
            f"[MemoirV2] {name}={raw!r} is out of range — clamped to "
            f"{clamped:g} ({numeric_class} knob; the default is {default:g})"
        )
        return NumericResolution(
            value=resolved_value,
            resolution=MEMOIR_RESOLUTION_CLAMPED,
            rejected_value=None,
            clamped_to=resolved_value,
            raw=raw,
        )
    return NumericResolution(
        value=resolved_value,
        resolution=MEMOIR_RESOLUTION_EXPLICIT_VALUE,
        rejected_value=None,
        clamped_to=None,
        raw=raw,
    )


def _classify_numeric(
    raw: Any,
    *,
    default: float,
    numeric_class: str,
    name: str,
    minimum: float | None = None,
    maximum: float | None = None,
) -> Any:
    """Classify ONE numeric knob value — the shared three-class helper.

    The function NEVER raises and NEVER returns zero for a garbage input:
    a garbage value always resolves to the constitutional default (or the
    nearest legal value), so a mis-typed tuning knob can never take the
    daemon down and can never masquerade as a kill-switch.

    Args:
        raw: The incoming value — the raw env string, a YAML number, or
            ``None`` (unset). A non-string, non-numeric type is treated
            as garbage (fail-safe, never raise).
        default: The constitutional default for this knob.
        numeric_class: One of ``NUMERIC_CLASS_BUDGET`` /
            ``NUMERIC_CLASS_CADENCE`` (the ``NUMERIC_CLASS_ENABLED``
            class is a boolean flag and is served by
            :func:`_classify_enabled_flag`).
        name: The knob's env-var name — quoted in the WARNING.
        minimum: The lowest legal value. A value below it clamps UP to
            it (for a BUDGET this means "never zero": the minimum is at
            least 1).
        maximum: The highest legal value. A value above it clamps DOWN.

    Returns:
        The resolved numeric value.
    """
    return _resolve_numeric(
        raw,
        default=default,
        numeric_class=numeric_class,
        name=name,
        minimum=minimum,
        maximum=maximum,
    ).value


def _classify_enabled_flag(
    raw: Any,
    *,
    name: str,
    default: bool = True,
) -> bool:
    """Classify ONE enabled-flag knob — the boolean half of §3-A4.

    The Enabled-flags class of the truth table: UNSET resolves to the
    default (ON for the v2 lane) and is NEVER silent — the model emits
    the loud WARNING naming the variable. A GARBAGE value fails CLOSED
    (OFF) and warns, naming the value. The function NEVER raises, so a
    mis-set kill-switch can never abort the boot.

    THE WARNING LIVES IN THE KNOB MODULE, NOT HERE (the house
    precedent — ``daemon/tools/memoir_knob.py`` owns the operator-facing
    log lines, and the model is the CLASSIFIER, mechanism N-2). Emitting
    the warning from the model would fire it on EVERY ``Config()``
    construction — the config object is built in many places — and the
    v1 knob's own warning-count pin would count a warning that has
    nothing to do with the v1 knob. The knob module resolves the raw
    value and warns once per boot.
    """
    if raw is None:
        return default
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            # EMPTY == ABSENT (the house truth table, row 2).
            return default
        lowered = text.lower()
        if lowered in MEMOIR_TRUTHY_VALUES:
            return True
        if lowered in MEMOIR_FALSY_VALUES:
            return False
        # GARBAGE -> fail CLOSED (DR-3).
        return False
    # A non-string, non-bool type is garbage -> fail CLOSED.
    return False


#: The env-var name of the reflection kill-switch (§3-A4 Enabled-flags).
MEMOIR_REFLECTION_ENABLED_ENV_VAR = "ENSEMBLE_MEMOIR_REFLECTION_ENABLED"

#: The budget-bound knobs — the field → env-var map used by the AGGREGATE
#: unset warning and by the budget-bound before-validator.
_MEMOIR_REFLECTION_BUDGET_ENV_VARS: dict[str, str] = {
    "max_syntheses_per_pass": "ENSEMBLE_MEMOIR_REFLECTION_MAX_SYNTHESES_PER_PASS",
    "max_chars_per_synthesis": "ENSEMBLE_MEMOIR_REFLECTION_MAX_CHARS_PER_SYNTHESIS",
    "max_llm_calls_per_pass": "ENSEMBLE_MEMOIR_REFLECTION_MAX_LLM_CALLS_PER_PASS",
    "constellation_max_llm_calls_per_pass": (
        "ENSEMBLE_MEMOIR_REFLECTION_CONSTELLATION_MAX_LLM_CALLS_PER_PASS"
    ),
    "trigger_sum": "ENSEMBLE_MEMOIR_REFLECTION_TRIGGER_SUM",
    "nightly_cap": "ENSEMBLE_MEMOIR_REFLECTION_NIGHTLY_CAP",
}

#: The cadence-tunable knobs — the field → env-var map. These are SILENT
#: when unset.
_MEMOIR_REFLECTION_CADENCE_ENV_VARS: dict[str, str] = {
    "tick_budget_s": "ENSEMBLE_MEMOIR_REFLECTION_TICK_BUDGET_S",
    "call_timeout_s": "ENSEMBLE_MEMOIR_REFLECTION_CALL_TIMEOUT_S",
    "tick_interval_s": "ENSEMBLE_MEMOIR_REFLECTION_TICK_INTERVAL_S",
    "debounce_base_s": "ENSEMBLE_MEMOIR_REFLECTION_DEBOUNCE_BASE_S",
    "debounce_ceiling_s": "ENSEMBLE_MEMOIR_REFLECTION_DEBOUNCE_CEILING_S",
    "force_fire_s": "ENSEMBLE_MEMOIR_REFLECTION_FORCE_FIRE_S",
    "scan_window_days": "ENSEMBLE_MEMOIR_REFLECTION_SCAN_WINDOW_DAYS",
}


class MemoirReflectionConfig(BaseSettings):
    """The Memoir Store v2 REFLECTION lane knobs (phase 2, T2.4).

    An ISOLATED section — the plan's N1 / V2-D 4.9 precedent: the
    reflection knobs live in their own model with their own env prefix
    and are NOT folded into the v1 ``MemoirConfig`` section, and there is
    NO global knob-resolver clone (the classifier is shared, the RESOLVER
    is per-lane).

    The env prefix is ``ENSEMBLE_MEMOIR_REFLECTION_``:

    * ``ENSEMBLE_MEMOIR_REFLECTION_ENABLED`` — the kill-switch
      (Enabled-flags class: unset ON + WARNING, garbage OFF + WARNING,
      never a ``ValidationError``);
    * ``ENSEMBLE_MEMOIR_REFLECTION_MAX_SYNTHESES_PER_PASS`` — budget bound;
    * ``ENSEMBLE_MEMOIR_REFLECTION_MAX_CHARS_PER_SYNTHESIS`` — budget bound;
    * ``ENSEMBLE_MEMOIR_REFLECTION_MAX_LLM_CALLS_PER_PASS`` — budget bound;
    * ``ENSEMBLE_MEMOIR_REFLECTION_CONSTELLATION_MAX_LLM_CALLS_PER_PASS`` —
      budget bound (DECOUPLED from the synthesis cap, V2-31 / SF7);
    * ``ENSEMBLE_MEMOIR_REFLECTION_TRIGGER_SUM`` — budget bound;
    * ``ENSEMBLE_MEMOIR_REFLECTION_NIGHTLY_CAP`` — budget bound;
    * ``ENSEMBLE_MEMOIR_REFLECTION_TICK_BUDGET_S`` — cadence tunable;
    * ``ENSEMBLE_MEMOIR_REFLECTION_CALL_TIMEOUT_S`` — cadence tunable;
    * ``ENSEMBLE_MEMOIR_REFLECTION_TICK_INTERVAL_S`` — cadence tunable;
    * ``ENSEMBLE_MEMOIR_REFLECTION_DEBOUNCE_BASE_S`` — cadence tunable;
    * ``ENSEMBLE_MEMOIR_REFLECTION_DEBOUNCE_CEILING_S`` — cadence tunable;
    * ``ENSEMBLE_MEMOIR_REFLECTION_FORCE_FIRE_S`` — cadence tunable;
    * ``ENSEMBLE_MEMOIR_REFLECTION_SCAN_WINDOW_DAYS`` — cadence tunable;
    * ``ENSEMBLE_MEMOIR_REFLECTION_MODEL`` — the lane's purpose-bound
      model name (the cheap ``quick`` lane; the proxy resolves the
      alias server-side).

    EVERY numeric goes through the shared ``_classify_numeric`` helper
    through a ``mode="before"`` validator, so a garbage value clamps to
    the constitutional default and NEVER aborts the boot (§3-A4 /
    Register #12 / V2-16). NO bare ``Field(gt=...)`` on a v2 numeric.
    """

    model_config = SettingsConfigDict(env_prefix="ENSEMBLE_MEMOIR_REFLECTION_")

    enabled: bool = Field(
        default=True,
        description="Kill-switch for the reflection lane (Enabled-flags "
                    "class). Unset resolves ON with a loud WARNING; a "
                    "garbage value fails CLOSED (OFF) with a WARNING; "
                    "neither raises. Env: ENSEMBLE_MEMOIR_REFLECTION_ENABLED.",
    )
    max_syntheses_per_pass: int = Field(
        default=5,
        description="Maximum accepted syntheses per pass (§3.2). "
                    "Env: ENSEMBLE_MEMOIR_REFLECTION_MAX_SYNTHESES_PER_PASS.",
    )
    max_chars_per_synthesis: int = Field(
        default=1000,
        description="Maximum characters per synthesis claim (§3.2). A "
                    "longer claim is REJECTED, never truncated. "
                    "Env: ENSEMBLE_MEMOIR_REFLECTION_MAX_CHARS_PER_SYNTHESIS.",
    )
    max_llm_calls_per_pass: int = Field(
        default=4,
        description="Maximum LLM calls per reflection pass (§3.2), "
                    "incremented AT DISPATCH. The JEV call counts towards "
                    "it. Env: ENSEMBLE_MEMOIR_REFLECTION_MAX_LLM_CALLS_PER_PASS.",
    )
    constellation_max_llm_calls_per_pass: int = Field(
        default=2,
        description="The DECOUPLED constellation-extraction budget (V2-31 / "
                    "SF7) — constellation extraction never starves core "
                    "synthesis generation. "
                    "Env: ENSEMBLE_MEMOIR_REFLECTION_CONSTELLATION_MAX_LLM_CALLS_PER_PASS.",
    )
    trigger_sum: int = Field(
        default=25,
        description="The derived trigger threshold: the in-day pass fires "
                    "when the DERIVED unreflected sum reaches this. "
                    "Env: ENSEMBLE_MEMOIR_REFLECTION_TRIGGER_SUM.",
    )
    nightly_cap: int = Field(
        default=30,
        description="Maximum episodes consumed by one nightly pass (§3.2). "
                    "Env: ENSEMBLE_MEMOIR_REFLECTION_NIGHTLY_CAP.",
    )
    tick_budget_s: float = Field(
        default=180.0,
        description="The per-pass wall-clock budget in seconds (§3.2). A "
                    "pass that would exceed it defers the remainder. This "
                    "is a PRE-DISPATCH check BETWEEN chunks — it is NOT a "
                    "mid-call abort; the per-call timeout bounds an "
                    "in-flight call. It must not sit BELOW the per-ATTEMPT "
                    "call timeout (call_timeout_s); the multi-attempt "
                    "worst case per call OUTLIVES this budget BY DESIGN "
                    "(see call_timeout_s) — a slow in-flight call is never "
                    "aborted, the remainder of the pass defers to the next "
                    "tick. "
                    "Env: ENSEMBLE_MEMOIR_REFLECTION_TICK_BUDGET_S.",
    )
    call_timeout_s: float = Field(
        default=180.0,
        description="The per-LLM-call timeout in seconds (§3.2). It is ONE "
                    "ATTEMPT's httpx READ timeout AND the facade's "
                    "between-attempts wall-clock cap (the cap is an INPUT "
                    "to tenacity's stop predicate, NOT a hard total — it "
                    "fires BETWEEN attempts, after the wait is computed), "
                    "so the TOTAL worst case per call is "
                    "C + backoff + T = 180 + ≤2 + 180 = 362 s — which now "
                    "OUTLIVES the 180 s tick budget; that is BY DESIGN "
                    "(the tick budget is a PRE-DISPATCH check BETWEEN "
                    "chunks and NEVER aborts an in-flight call). The "
                    "old 45 s default cut a healthy call mid-flight with "
                    "an APITimeoutError on every pass. "
                    "Env: ENSEMBLE_MEMOIR_REFLECTION_CALL_TIMEOUT_S.",
    )
    model: str = Field(
        default="quick",
        description="The reflection lane's purpose-bound model name (the "
                    "cheap 'quick' lane; the proxy resolves the alias "
                    "server-side). Falls back to 'quick' when cleared. "
                    "Env: ENSEMBLE_MEMOIR_REFLECTION_MODEL.",
    )
    tick_interval_s: int = Field(
        default=30,
        description="The worker tick interval in seconds (§3.1). "
                    "Env: ENSEMBLE_MEMOIR_REFLECTION_TICK_INTERVAL_S.",
    )
    debounce_base_s: float = Field(
        default=60.0,
        description="The base idle-debounce window in seconds (§3.1). "
                    "Env: ENSEMBLE_MEMOIR_REFLECTION_DEBOUNCE_BASE_S.",
    )
    debounce_ceiling_s: float = Field(
        default=960.0,
        description="The ceiling of the doubling idle-debounce window "
                    "in seconds (§3.1). "
                    "Env: ENSEMBLE_MEMOIR_REFLECTION_DEBOUNCE_CEILING_S.",
    )
    force_fire_s: float = Field(
        default=3600.0,
        description="The force-fire interval in seconds (§3.1) — the "
                    "continuous-load escape hatch. "
                    "Env: ENSEMBLE_MEMOIR_REFLECTION_FORCE_FIRE_S.",
    )
    scan_window_days: int = Field(
        default=2,
        description="The scan window in days for the regular intake (§3.2). "
                    "The nightly catch-up pass walks the pre-cutover "
                    "backlog without this restriction. "
                    "Env: ENSEMBLE_MEMOIR_REFLECTION_SCAN_WINDOW_DAYS.",
    )

    #: WHICH budget knobs are unset (recorded by the after-validator; the
    #: knob module turns this into the AGGREGATE warning). Private: never
    #: env-bound, never serialized.
    _unset_budget_knobs: tuple[str, ...] = PrivateAttr(default=())

    # ── the three-class before-validators (§3-A4 / Register #12) ──────────

    @model_validator(mode="before")
    @classmethod
    def _env_tier_wins(cls, data: Any) -> Any:
        """The ENV tier wins over the init/yaml tier — and the UNSET case
        is LOUD.

        Two jobs, one home (the ``MemoirConfig`` precedent, D0.4):

        1. A present env value overrides an init/yaml value — the
           operator's knob must not be silently shadowed by a config file
           (§3-A4 names that shadowing as a defect of the bare-Field
           pattern);
        2. An ABSENT env value injects ``None`` for ``enabled`` so the
           field validator runs and emits the loud UNSET WARNING. An
           absent field would otherwise take its default SILENTLY — and
           "unset ⇒ ON" is admissible only because it is never silent.
        """
        if not isinstance(data, dict):
            return data
        merged = dict(data)
        raw = os.environ.get(MEMOIR_REFLECTION_ENABLED_ENV_VAR)
        if raw is not None and raw.strip():
            merged["enabled"] = raw
        elif "enabled" not in merged:
            merged["enabled"] = None
        return merged

    @field_validator("enabled", mode="before")
    @classmethod
    def _classify_enabled_flag(cls, value: Any) -> Any:
        """The Enabled-flags class — unset ON, garbage fail-CLOSED OFF."""
        return _classify_enabled_flag(
            value, name=MEMOIR_REFLECTION_ENABLED_ENV_VAR, default=True
        )

    @field_validator(
        "max_syntheses_per_pass",
        "max_chars_per_synthesis",
        "max_llm_calls_per_pass",
        "constellation_max_llm_calls_per_pass",
        "trigger_sum",
        "nightly_cap",
        mode="before",
    )
    @classmethod
    def _classify_budget_bound(cls, value: Any, info: Any) -> Any:
        """The Budget-bounds class — clamp to the default, NEVER zero.

        A garbage budget knob CLAMPS to the constitutional default and
        WARNS naming the value AND the default. The minimum is 1: a zero
        cap would masquerade as a kill-switch.
        """
        name = _MEMOIR_REFLECTION_BUDGET_ENV_VARS.get(info.field_name, info.field_name)
        default = cls.model_fields[info.field_name].default
        return _classify_numeric(
            value,
            default=default,
            numeric_class=NUMERIC_CLASS_BUDGET,
            name=name,
            minimum=1,
        )

    @field_validator(
        "tick_budget_s",
        "call_timeout_s",
        "debounce_base_s",
        "debounce_ceiling_s",
        "force_fire_s",
        mode="before",
    )
    @classmethod
    def _classify_cadence_tunable(cls, value: Any, info: Any) -> Any:
        """The Cadence-tunables class — default, SILENT when unset."""
        name = _MEMOIR_REFLECTION_CADENCE_ENV_VARS.get(info.field_name, info.field_name)
        default = cls.model_fields[info.field_name].default
        return _classify_numeric(
            value,
            default=default,
            numeric_class=NUMERIC_CLASS_CADENCE,
            name=name,
            minimum=0.001,
        )

    @field_validator(
        "tick_interval_s",
        "scan_window_days",
        mode="before",
    )
    @classmethod
    def _classify_cadence_count(cls, value: Any, info: Any) -> Any:
        """The Cadence-tunables class for the INTEGER knobs.

        An integer knob resolves to an integer — a fractional value is
        GARBAGE (the constitutional default), never a ``ValidationError``.
        """
        name = _MEMOIR_REFLECTION_CADENCE_ENV_VARS.get(info.field_name, info.field_name)
        default = cls.model_fields[info.field_name].default
        return _classify_numeric(
            value,
            default=default,
            numeric_class=NUMERIC_CLASS_CADENCE,
            name=name,
            minimum=1,
        )

    @model_validator(mode="after")
    def _record_budget_knob_state(self) -> "MemoirReflectionConfig":
        """Record WHICH budget knobs are unset — the knob module warns.

        The AGGREGATE warning itself lives in
        :mod:`daemon.tools.memoir_knob` (the house precedent: the knob
        module owns the operator-facing log lines, and the model is the
        CLASSIFIER). This validator only RECORDS the fact — the knob
        module reads it and emits the warning once per boot, so the
        warning never fires on every ``Config()`` construction.
        """
        self._unset_budget_knobs = tuple(
            env_name
            for env_name in _MEMOIR_REFLECTION_BUDGET_ENV_VARS.values()
            if os.environ.get(env_name, "").strip() == ""
        )
        return self


# ── the POIGNANCY lane's knobs (phase 4, T4.4 / V2-D 4.7) ───────────────
#
# The env-var name of the poignancy kill-switch (§3-A4 Enabled-flags).
MEMOIR_POIGNANCY_ENABLED_ENV_VAR = "ENSEMBLE_MEMOIR_POIGNANCY_ENABLED"

#: The budget-bound knobs — the field → env-var map used by the AGGREGATE
#: unset warning and by the budget-bound before-validator.
#:
#: ``backfill_max`` is the ONLY budget-bound knob in this family, and its
#: constitutional default is ZERO — zero means "the backfill is DISABLED",
#: which is a MEANINGFUL state, not a masquerading kill-switch. The
#: shared classifier's "never zero" rule (a budget cap masquerading as a
#: kill-switch) does NOT apply here: the floor is 0, so a garbage value
#: resolves to 0 (the backfill stays OFF — the fail-SAFE side) and a
#: negative value clamps to 0.
_MEMOIR_POIGNANCY_BUDGET_ENV_VARS: dict[str, str] = {
    "backfill_max": "ENSEMBLE_MEMOIR_POIGNANCY_BACKFILL_MAX",
}

#: The cadence-tunable knobs — the field → env-var map. These are SILENT
#: when unset (tuning, not governance).
_MEMOIR_POIGNANCY_CADENCE_ENV_VARS: dict[str, str] = {
    "tick_s": "ENSEMBLE_MEMOIR_POIGNANCY_TICK_S",
    "batch_cap": "ENSEMBLE_MEMOIR_POIGNANCY_BATCH_CAP",
}

#: THE per-knob numeric SPEC — ``field → (env name, numeric class, floor)``.
#:
#: ONE source, consumed by BOTH tiers: the model's own ``mode="before"``
#: validators (the BOOT tier) and the worker's per-tick reader (the LIVE
#: tier). Two hand-written copies of the class/floor assignment would be
#: exactly the drift class §3-A4 exists to prevent — the boot tier and
#: the worker tier must never disagree about what a value MEANS.
_MEMOIR_POIGNANCY_NUMERIC_SPEC: dict[str, tuple[str, str, float]] = {
    "backfill_max": (
        "ENSEMBLE_MEMOIR_POIGNANCY_BACKFILL_MAX",
        NUMERIC_CLASS_BUDGET,
        0,
    ),
    "tick_s": ("ENSEMBLE_MEMOIR_POIGNANCY_TICK_S", NUMERIC_CLASS_CADENCE, 1),
    "batch_cap": (
        "ENSEMBLE_MEMOIR_POIGNANCY_BATCH_CAP",
        NUMERIC_CLASS_CADENCE,
        1,
    ),
}


class MemoirPoignancyConfig(BaseSettings):
    """The Memoir Store v2 POIGNANCY lane knobs (phase 4, T4.4).

    An ISOLATED section — the plan's N1 / V2-D 4.9 precedent: the
    poignancy knobs live in their own model with their own env prefix
    and are NOT folded into the v1 ``MemoirConfig`` section, and the
    worker NEVER calls the global knob resolver (``resolve_memoir_knob``)
    — the CLASSIFIER is shared, the RESOLVER is per-lane.

    The env prefix is ``ENSEMBLE_MEMOIR_POIGNANCY_``:

    * ``ENSEMBLE_MEMOIR_POIGNANCY_ENABLED`` — the kill-switch
      (Enabled-flags class: unset ON + WARNING, garbage OFF + WARNING,
      never a ``ValidationError``);
    * ``ENSEMBLE_MEMOIR_POIGNANCY_BACKFILL_MAX`` — the opt-in legacy
      backfill budget (Budget-bounds class, default 0 = disabled);
    * ``ENSEMBLE_MEMOIR_POIGNANCY_TICK_S`` — the worker tick interval
      (Cadence class);
    * ``ENSEMBLE_MEMOIR_POIGNANCY_BATCH_CAP`` — the episodes scored per
      tick (Cadence class).

    EVERY numeric goes through the shared ``_classify_numeric`` helper
    through a ``mode="before"`` validator, so a garbage value clamps to
    the constitutional default and NEVER aborts the boot (§3-A4 /
    Register #12 / V2-16). NO bare ``Field(gt=...)`` on a v2 numeric.
    """

    model_config = SettingsConfigDict(env_prefix="ENSEMBLE_MEMOIR_POIGNANCY_")

    enabled: bool = Field(
        default=True,
        description="Kill-switch for the poignancy scoring lane "
                    "(Enabled-flags class). Unset resolves ON with a loud "
                    "WARNING; a garbage value fails CLOSED (OFF) with a "
                    "WARNING; neither raises. "
                    "Env: ENSEMBLE_MEMOIR_POIGNANCY_ENABLED.",
    )
    backfill_max: int = Field(
        default=0,
        description="The opt-in legacy backfill budget: how many "
                    "'legacy' (pre-cutover) episodes are scored per pass. "
                    "0 (the default) means NO legacy episode is ever "
                    "scored (V2-14 / §3-A3). "
                    "Env: ENSEMBLE_MEMOIR_POIGNANCY_BACKFILL_MAX.",
    )
    tick_s: int = Field(
        default=20,
        description="The worker tick interval in seconds (V2-D 4.2 / "
                    "§3.1). Env: ENSEMBLE_MEMOIR_POIGNANCY_TICK_S.",
    )
    batch_cap: int = Field(
        default=10,
        description="The maximum episodes scored per tick (V2-D 4.2 / "
                    "§3.1). Env: ENSEMBLE_MEMOIR_POIGNANCY_BATCH_CAP.",
    )

    #: WHICH budget knobs are unset (recorded by the after-validator; the
    #: knob module turns this into the AGGREGATE warning). Private: never
    #: env-bound, never serialized.
    _unset_budget_knobs: tuple[str, ...] = PrivateAttr(default=())

    # ── the three-class before-validators (§3-A4 / Register #12) ──────────

    @model_validator(mode="before")
    @classmethod
    def _env_tier_wins(cls, data: Any) -> Any:
        """The ENV tier wins over the init/yaml tier — and the UNSET case
        is LOUD.

        The same shape as the reflection section: a present env value
        overrides an init/yaml value, and an ABSENT env value injects
        ``None`` for ``enabled`` so the field validator runs and the
        "unset ⇒ ON" case is never silent.
        """
        if not isinstance(data, dict):
            return data
        merged = dict(data)
        raw = os.environ.get(MEMOIR_POIGNANCY_ENABLED_ENV_VAR)
        if raw is not None and raw.strip():
            merged["enabled"] = raw
        elif "enabled" not in merged:
            merged["enabled"] = None
        return merged

    @field_validator("enabled", mode="before")
    @classmethod
    def _classify_enabled_flag(cls, value: Any) -> Any:
        """The Enabled-flags class — unset ON, garbage fail-CLOSED OFF."""
        return _classify_enabled_flag(
            value, name=MEMOIR_POIGNANCY_ENABLED_ENV_VAR, default=True
        )

    @field_validator("backfill_max", mode="before")
    @classmethod
    def _classify_budget_bound(cls, value: Any, info: Any) -> Any:
        """The Budget-bounds class — clamp to the default, floor ZERO.

        The floor is 0 (not 1) BECAUSE 0 is this knob's constitutional
        default and its meaningful "disabled" state: a garbage value
        resolves to 0 (the backfill stays off — the fail-safe side) and
        a negative value clamps to 0. The class and the floor come from
        the shared SPEC, so this validator and the worker's per-tick
        reader cannot drift.
        """
        name, numeric_class, floor = _MEMOIR_POIGNANCY_NUMERIC_SPEC.get(
            info.field_name,
            (info.field_name, NUMERIC_CLASS_BUDGET, 0),
        )
        default = cls.model_fields[info.field_name].default
        return _classify_numeric(
            value,
            default=default,
            numeric_class=numeric_class,
            name=name,
            minimum=floor,
        )

    @field_validator(
        "tick_s",
        "batch_cap",
        mode="before",
    )
    @classmethod
    def _classify_cadence_count(cls, value: Any, info: Any) -> Any:
        """The Cadence-tunables class for the INTEGER knobs.

        An integer knob resolves to an integer — a fractional value is
        GARBAGE (the constitutional default), never a ``ValidationError``.
        The class and the floor come from the shared SPEC.
        """
        name, numeric_class, floor = _MEMOIR_POIGNANCY_NUMERIC_SPEC.get(
            info.field_name,
            (info.field_name, NUMERIC_CLASS_CADENCE, 1),
        )
        default = cls.model_fields[info.field_name].default
        return _classify_numeric(
            value,
            default=default,
            numeric_class=numeric_class,
            name=name,
            minimum=floor,
        )

    @model_validator(mode="after")
    def _record_budget_knob_state(self) -> "MemoirPoignancyConfig":
        """Record WHICH budget knobs are unset — the knob module warns.

        The AGGREGATE warning itself lives in
        :mod:`daemon.tools.memoir_knob` (the house precedent: the knob
        module owns the operator-facing log lines, and the model is the
        CLASSIFIER). This validator only RECORDS the fact.
        """
        self._unset_budget_knobs = tuple(
            env_name
            for env_name in _MEMOIR_POIGNANCY_BUDGET_ENV_VARS.values()
            if os.environ.get(env_name, "").strip() == ""
        )
        return self


# ── the WAKE-REFRESH lane's knob (phase 6, T6.5 / V2-D 6.4 / §3-A4) ─────
#
# The env-var name of the wake-refresh kill-switch (Enabled-flags class).
MEMOIR_WAKE_REFRESH_ENABLED_ENV_VAR = "ENSEMBLE_MEMOIR_WAKE_REFRESH_ENABLED"


class MemoirWakeRefreshConfig(BaseSettings):
    """The Memoir Store v2 WAKE-REFRESH lane's knob (phase 6, T6.5).

    An ISOLATED section — the N1 / V2-D 4.9 precedent the reflection and
    poignancy lanes already follow: the wake-refresh knobs live in their
    own model with their own env prefix and are NOT folded into the v1
    ``MemoirConfig`` section. The CLASSIFIER is shared
    (:func:`_classify_enabled_flag`); the RESOLVER is per-lane — the
    seam re-reads the env tier LIVE at call time so a mid-run flip takes
    effect on the next qualifying wake WITHOUT a restart.

    ONE field only: this lane has no numeric knobs (the payload budget is
    the briefing's own DR-1 ceiling, not a tuning surface), so no
    Budget-bounds or Cadence class member exists here.

    The truth table is the Enabled-flags row of §3-A4 (DR-3):

    | ``ENSEMBLE_MEMOIR_WAKE_REFRESH_ENABLED`` | Resolved | Log (once/boot) |
    |---|---|---|
    | absent / empty | ON (the default) | WARNING — unset + the off hint |
    | true/1/yes/on/t/y | ON | INFO |
    | false/0/no/off/f/n | OFF | INFO |
    | any other value | OFF (fail CLOSED) | WARNING naming the value |

    A mis-set knob NEVER raises and NEVER aborts the boot: a
    ``ValidationError`` out of ``load_config`` would take the daemon down
    (the house anomaly ``33028b27``); the surface simply stays closed.
    """

    model_config = SettingsConfigDict(env_prefix="ENSEMBLE_MEMOIR_WAKE_REFRESH_")

    enabled: bool = Field(
        default=True,
        description="Kill-switch for the wake-refresh context block "
                    "(Enabled-flags class). Unset resolves ON with a loud "
                    "WARNING; a garbage value fails CLOSED (OFF) with a "
                    "WARNING; neither raises. "
                    "Env: ENSEMBLE_MEMOIR_WAKE_REFRESH_ENABLED.",
    )

    @model_validator(mode="before")
    @classmethod
    def _env_tier_wins(cls, data: Any) -> Any:
        """A present env value overrides the init/yaml tier.

        The same shape as the reflection / poignancy sections: the
        operator's env knob must not be silently shadowed by a config
        file, and the precedence rule lives INSIDE the model so a
        consumer never re-reads the env for the VALUE.
        """
        if not isinstance(data, dict):
            return data
        merged = dict(data)
        raw = os.environ.get(MEMOIR_WAKE_REFRESH_ENABLED_ENV_VAR)
        if raw is not None and raw.strip():
            merged["enabled"] = raw
        return merged

    @field_validator("enabled", mode="before")
    @classmethod
    def _classify_enabled_flag(cls, value: Any) -> Any:
        """The Enabled-flags class — unset ON, garbage fail-CLOSED OFF."""
        return _classify_enabled_flag(
            value, name=MEMOIR_WAKE_REFRESH_ENABLED_ENV_VAR, default=True
        )


# ── the PROPOSAL lane's knob (phase 6, closure #3) ───────────────────────
#
# The env-var name of the keepsake-proposal candidate-window's fetch-cap
# multiplier (the SANCTIONED ESCAPE for a pathological corpus).
MEMOIR_PROPOSAL_FETCH_CAP_MULTIPLIER_ENV_VAR = (
    "ENSEMBLE_MEMOIR_PROPOSAL_FETCH_CAP_MULTIPLIER"
)

#: The constitutional DEFAULT for the fetch-cap multiplier — 3, the
#: bounded over-fetch W-2 shipped with (``MEMOIR_PROPOSAL_WINDOW_FETCH_MULTIPLE``
#: in ``daemon/services/memoir_keepsake_proposal_service.py`` aliases this
#: constant, so the value has exactly ONE home).
MEMOIR_PROPOSAL_FETCH_CAP_MULTIPLIER_DEFAULT = 3

#: The LOWEST legal multiplier. 1 means "no over-fetch" (the window only);
#: 0 is illegal — a zero cap would masquerade as a kill-switch (the house
#: NEVER-ZERO rule).
MEMOIR_PROPOSAL_FETCH_CAP_MULTIPLIER_MIN = 1

#: The HIGHEST legal multiplier. The bound keeps the escape a BOUNDED
#: scan (never an unbounded corpus walk — the cost constitution: reflection
#: must never become a rewrite hazard).
MEMOIR_PROPOSAL_FETCH_CAP_MULTIPLIER_MAX = 20


class MemoirProposalConfig(BaseSettings):
    """The Memoir Store v2 PROPOSAL lane's knob (phase 6, closure #3).

    An ISOLATED section — the N1 / V2-D 4.9 precedent the reflection,
    poignancy and wake-refresh lanes already follow: the proposal knobs
    live in their own model with their own env prefix and are NOT folded
    into the v1 ``MemoirConfig`` section. The CLASSIFIER is shared
    (:func:`_classify_numeric`); the RESOLVER is per-lane
    (``daemon.tools.memoir_knob.resolve_memoir_proposal_fetch_cap_multiplier``)
    and re-reads the env tier LIVE at call time, so an operator raises the
    bound WITHOUT a restart.

    ONE field only: ``fetch_cap_multiplier`` — how many times the window
    the candidate scan may over-fetch per pass. The DEFAULT is 3 (the
    bounded over-fetch W-2 shipped with); raising it is the SANCTIONED
    ESCAPE for a pathological corpus whose whole head-of-line is terse
    (a permanent deferral at the default bound).

    The truth table is the Budget-bounds row of §3-A4 (DR-3):

    | ``ENSEMBLE_MEMOIR_PROPOSAL_FETCH_CAP_MULTIPLIER`` | Resolved | Log |
    |---|---|---|
    | absent / empty | the default (3) | WARNING — unset budget knobs are never silent |
    | a legal integer in [1, 20] | that value | INFO |
    | a legal integer outside [1, 20] | CLAMPED into the band | WARNING naming the clamp |
    | any other value | the default (3), fail CLOSED | WARNING naming the value |

    A mis-set knob NEVER raises and NEVER aborts the boot: a
    ``ValidationError`` out of ``load_config`` would take the daemon down
    (the house anomaly ``33028b27``); the bound simply stays where it
    was.
    """

    model_config = SettingsConfigDict(env_prefix="ENSEMBLE_MEMOIR_PROPOSAL_")

    fetch_cap_multiplier: int = Field(
        default=MEMOIR_PROPOSAL_FETCH_CAP_MULTIPLIER_DEFAULT,
        description="How many times the candidate window the keepsake-"
                    "proposal scan may over-fetch per pass (the SANCTIONED "
                    "ESCAPE for a pathological corpus). Unset resolves to "
                    "this default with a loud WARNING; a garbage value "
                    "fails CLOSED to this default with a WARNING; a legal "
                    "value outside [1, 20] is CLAMPED into the band with a "
                    "WARNING. Env: ENSEMBLE_MEMOIR_PROPOSAL_FETCH_CAP_MULTIPLIER.",
    )

    @field_validator("fetch_cap_multiplier", mode="before")
    @classmethod
    def _classify_budget_bound(cls, value: Any) -> Any:
        """The Budget-bounds class — clamp to the default, NEVER zero.

        A garbage budget knob CLAMPS to the constitutional default and
        WARNS naming the value AND the default. The minimum is 1: a zero
        cap would masquerade as a kill-switch.
        """
        return _classify_numeric(
            value,
            default=MEMOIR_PROPOSAL_FETCH_CAP_MULTIPLIER_DEFAULT,
            numeric_class=NUMERIC_CLASS_BUDGET,
            name=MEMOIR_PROPOSAL_FETCH_CAP_MULTIPLIER_ENV_VAR,
            minimum=MEMOIR_PROPOSAL_FETCH_CAP_MULTIPLIER_MIN,
            maximum=MEMOIR_PROPOSAL_FETCH_CAP_MULTIPLIER_MAX,
        )


class MemoirConfig(BaseSettings):
    """Configuration for the Memoir Store surface (phase 0, D0.4).

    The kill-switch is ``enabled`` — ``false`` disables the whole
    memoir personality (tools refuse ``memoir_disabled``; the briefing
    is not built and the memory is unreadable; the embedding worker
    parks; the ``inner_soul`` ari branch still returns the loud
    not-recorded notice; **the data is untouched**).

    The env prefix is ``ENSEMBLE_MEMOIR_`` (consistent with the tool
    name ``memoir`` / category ``memoir``), auto-covered by the tests'
    ``_TRACKED_ENV_PREFIXES = ("OPENAI_", "ENSEMBLE_")`` prefix match in
    ``tests/conftest.py``.

    The raw env string is classified by :meth:`_classify_enabled`
    (mechanism N-2) so a garbage value NEVER raises and NEVER enables
    the surface by accident. The classification outcome is carried on
    the instance as private attributes (``_resolution`` /
    ``_rejected_value`` / ``_env_present``) — private so they are never
    env-bound and never serialized.
    """

    model_config = SettingsConfigDict(env_prefix="ENSEMBLE_MEMOIR_")

    enabled: bool = Field(
        default=True,
        description="Kill-switch (DR-3). false disables the memoir surface "
                    "(tools refuse memoir_disabled; the briefing is not "
                    "built and the memory is unreadable; the worker parks; "
                    "the DATA is untouched). Unset resolves to this default "
                    "(ON in v1) and is NEVER silent — one WARNING per boot "
                    "names the variable. A present-but-unrecognised value is "
                    "INDETERMINATE and fails CLOSED. "
                    "Env: ENSEMBLE_MEMOIR_ENABLED.",
    )
    embedding_tick_s: int = Field(
        default=60,
        gt=0,
        description="Embedding worker tick interval in seconds (phase 3 "
                    "owns the worker; the knob is re-read EVERY tick). "
                    "Env: ENSEMBLE_MEMOIR_EMBEDDING_TICK_S.",
    )
    embedding_batch_cap: int = Field(
        default=8,
        gt=0,
        description="Maximum rows embedded per tick (embeds are SEQUENTIAL "
                    "— the batch is a count, not a concurrency). "
                    "Env: ENSEMBLE_MEMOIR_EMBEDDING_BATCH_CAP.",
    )
    embedding_dimensions: int = Field(
        default=1536,
        gt=0,
        description="Expected embedding dimensionality. A per-row mismatch "
                    "is TERMINAL (never silently zipped). "
                    "Env: ENSEMBLE_MEMOIR_EMBEDDING_DIMENSIONS.",
    )

    # Resolution metadata — written by the after-validator below.
    # Private attributes: never env-bound, never serialized.
    _resolution: str = PrivateAttr(default=MEMOIR_RESOLUTION_DEFAULT)
    _rejected_value: str | None = PrivateAttr(default=None)
    _env_present: bool = PrivateAttr(default=False)

    @model_validator(mode="before")
    @classmethod
    def _env_tier_wins(cls, data: Any) -> Any:
        """Let the env tier override the config-file tier for ``enabled``.

        A kill-switch env var must beat ``config.yaml``: the operator
        sets the env var precisely to override the shipped default. The
        override is applied INSIDE the model so the precedence rule has
        exactly one home (a consumer never re-reads the env).

        An ABSENT or EMPTY env value does NOT override: an empty string
        is "= absent" (truth table row 2), so the config-file tier
        stands.
        """
        if not isinstance(data, dict):
            return data
        raw = os.environ.get(MEMOIR_ENABLED_ENV_VAR)
        if raw is None or not raw.strip():
            return data
        merged = dict(data)
        merged["enabled"] = raw
        return merged

    @field_validator("enabled", mode="before")
    @classmethod
    def _classify_enabled(cls, value: Any) -> Any:
        """Classify the raw env string against the knob truth table.

        Mechanism N-2 — the classification lives HERE, inside the model,
        so no consumer parses the env itself. This validator NEVER
        raises: an unrecognised value resolves to DISABLED (fail closed,
        DR-3) instead of aborting the boot.

        Tidier item 14: the former tail ``return value`` passed ANY
        non-str/non-bool value through to Pydantic's ``bool`` coercion,
        which RAISED ``ValidationError`` for a list/dict/float (a
        config-file list would abort the boot) while silently coercing
        other truthy objects. Unvalidated types now FAIL CLOSED; the
        YAML-conventional integer scalars ``0`` / ``1`` stay accepted
        (an operator's ``enabled: 1`` must not become a disable on
        upgrade), and every other integer is out of domain ⇒ DISABLED.
        """
        if value is None:
            return True
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            enabled, _resolution, _rejected = classify_memoir_enabled(value)
            return enabled
        if isinstance(value, int):
            # YAML boolean-ish scalars only; anything else fails CLOSED.
            return bool(value) if value in (0, 1) else False
        # list / dict / float / anything else: garbage ⇒ DISABLED, and
        # NEVER a raise (DR-3: a mis-set knob must not abort the boot).
        return False

    @model_validator(mode="after")
    def _record_resolution(self) -> "MemoirConfig":
        """Record the truth-table resolution on the instance.

        The env tier decides the resolution when it is present; the
        config-file tier decides it when the env is absent (an explicit
        ``memoir.enabled: false`` in ``config.yaml`` is an operator
        decision — INFO, not the "unset" WARNING).
        """
        raw = os.environ.get(MEMOIR_ENABLED_ENV_VAR)
        if raw is not None and raw.strip():
            _enabled, resolution, rejected = classify_memoir_enabled(raw)
            self._resolution = resolution
            self._rejected_value = rejected
            self._env_present = True
        else:
            self._env_present = False
            self._rejected_value = None
            self._resolution = (
                MEMOIR_RESOLUTION_DEFAULT
                if self.enabled
                else MEMOIR_RESOLUTION_CONFIG
            )
        return self


class McpPoolConfig(BaseSettings):
    """MCP warm-up connection pool configuration."""

    model_config = SettingsConfigDict(env_prefix="MCP_POOL_")

    enabled: bool = Field(default=True, description="Enable MCP warm-up pool for faster tool access")
    default_pool_size: int = Field(default=1, ge=1, description="Default number of pre-warmed connections per server")
    servers: dict[str, int] = Field(
        default_factory=dict,
        description="Per-server pool size overrides (server_name → pool_size)"
    )
    health_check_interval: int = Field(default=60, ge=10, description="Health check interval in seconds")
    health_check_timeout: int = Field(default=5, ge=1, description="Health check timeout per connection in seconds")
    idle_reap_seconds: int = Field(
        default=1800,
        ge=0,
        description="Reap IDLE pooled STDIO connections after this many seconds "
        "with no use (graceful close, then SIGKILL escalation via the transport "
        "teardown; each reap is logged with the server name + idle duration). "
        "Default 1800 (30 minutes). Set to 0 to disable idle reaping entirely. "
        "In-use connections are never reaped — they are absent from the pool "
        "queue while acquired.",
    )
    tool_call_timeout: int = Field(
        default=120,
        ge=0,
        le=3600,
        description="Timeout in seconds for individual MCP tool call executions. "
        "Applies to all transport types (STDIO, SSE, Streamable HTTP). "
        "Set to 0 to disable timeout.",
    )


class LiveViewsRootConfig(BaseModel):
    """One registered view-roots entry (Phase 1 of live-view subsystem).

    A root maps a public name (used in the URL path) to a filesystem
    directory the daemon is allowed to serve. Per the Phase 1
    contract the registry is populated from ``config.yaml`` /
    env (deployment-time config) — NOT a DB migration — so an
    operator can add or disable a root via a config edit + restart
    without a schema change. Restart to flip; values are read once
    at lifespan start.

    ``type`` discriminates the resolution contract:

    * ``"filesystem"`` — ``path`` is a literal directory on disk.
    * ``"project_scoped"`` — ``path`` is a SUBDIRECTORY TEMPLATE under
      a project's workdir. The URL ``/views/<name>/<project_shortname>/<rel>``
      resolves to ``<project_workdir>/<path>/<rel>`` where the project
      is looked up by shortname at request time. Used for the
      ``planning`` root where the data lives under each project's
      ``.agents/shared/planning/`` tree.
    * ``"tmp_images"`` — the daemon tmp-image substrate. No ``path``;
      the resolver delegates to the per-app ``TmpImageStore`` via
      the sidecar (extensionless blobs, MIME from sidecar record).
    """

    type: Literal["filesystem", "project_scoped", "tmp_images"] = Field(
        default="filesystem",
        description="One of 'filesystem' | 'project_scoped' | 'tmp_images'.",
    )
    # Operator-UX (B4-9.1, 2026-10-07): the dict key under
    # ``LiveViewsConfig.roots`` is the canonical root name; the
    # field_validator(mode="before") on the parent injects it here
    # BEFORE pydantic constructs each entry, so the per-root
    # validation errors below can name the offending entry. Direct
    # constructors (``LiveViewsRootConfig(type=..., path=...)``)
    # leave it None — the validator is only useful when the entry
    # has a registry identity, which direct constructions don't.
    name: str | None = Field(
        default=None,
        description=(
            "Registry name (the dict key under LiveViewsConfig.roots). "
            "Set automatically by the parent field_validator; do not "
            "write this from config.yaml. None on direct construction."
        ),
    )
    path: str | None = Field(
        default=None,
        description=(
            "Filesystem directory (filesystem) OR subdirectory template under "
            "the project workdir (project_scoped). Required for filesystem + "
            "project_scoped; ignored for tmp_images."
        ),
    )
    enabled: bool = Field(
        default=True,
        description="When false, the root is registered but every request 404s.",
    )
    # R-ASSET-GATE / E9 (qna-angular-spa, 2026-12-16): the ONLY field the
    # anonymous asset-lane exemption asserts. A root flagged read-only is
    # a build artifact tree (the `qa-app` SPA bundle) the daemon never
    # writes; the public-lane exemption in `daemon/routers/live_views.py`
    # REFUSES a root that does not set it. Default False keeps every
    # existing seed root and every operator config byte-identical
    # (serialization-compatible: the default is omitted on dump only
    # when the caller asks for defaults; the field itself is additive).
    read_only: bool = Field(
        default=False,
        description=(
            "Mark the root as read-only daemon-owned asset storage. The "
            "public-lane asset exemption (root-keyed, `qa-app` ONLY) "
            "REFUSES a root without this flag — a writable root must never "
            "obtain an anonymous serve lane. Default False: every "
            "operator-declared and seeded root stays exactly as before."
        ),
    )
    allowed_extensions: list[str] | None = Field(
        default=None,
        description=(
            "Optional lowercase extension allowlist (without leading dot). "
            "None = no extension gate. Files whose extension is not in this "
            "list are 404'd. Ignored for tmp_images (MIME from sidecar)."
        ),
    )
    required_rel_subpath: list[str] | None = Field(
        default=None,
        description=(
            "Optional structural gate for project_scoped roots. The rel "
            "path's ``/``-separated parts must contain the listed segments "
            "as a CONTIGUOUS subsequence (e.g. ``['design', 'mockups']`` "
            "enforces the canonical mockups subtree prefix). When set, any "
            "rel that does not contain the subpath as a contiguous "
            "subsequence 404s uniformly — the operator cannot accidentally "
            "expose the parent planning tree under a sub-scoped name. "
            "Ignored for filesystem + tmp_images (they are entry-scoped, "
            "not sub-scoped)."
        ),
    )
    description: str = Field(
        default="",
        description="Free-form description (logs, agent docs).",
    )

    @model_validator(mode="after")
    def _validate_root_shape(self) -> "LiveViewsRootConfig":
        """HARDENING (M11): fail loud at config load on a structurally
        invalid root entry.

        The resolver would catch most of these at request time
        and serve the uniform 404 (no path disclosure), but a
        config that boots with a broken root is operationally
        worse than one that refuses to boot. First release has
        no legacy configs to break; an operator that hits this
        validator gets a single actionable error pointing at
        the field + the type-specific reason.

        A root with ``enabled=False`` SKIPS the shape checks
        below: a disabled root never resolves, so the
        ``type``/``path``/``required_rel_subpath`` shape is
        moot. This restores the documented ``{enabled: false}``
        disable shorthand (see ``_seed_phase1_roots`` docstring
        above) that ``LiveViewsRootConfig()`` defaults to
        ``type='filesystem'`` + ``path=None`` — a combination
        the strict rules would otherwise reject at boot. The
        shorthand is canonical: operators use it to disable a
        single seeded root without writing a full type/path
        triple.

        Rules (enabled roots only — disabled roots skip
        everything below):

        * ``filesystem`` / ``project_scoped`` roots MUST have
          a non-empty ``path``. Empty / missing → fail loud.
        * ``tmp_images`` roots MUST have ``path`` unset (the
          store is the substrate, not a directory). Setting
          a ``path`` on a ``tmp_images`` root is a likely
          miscopy from one of the other two types.
        * ``required_rel_subpath`` is only meaningful for
          ``project_scoped``. Setting it on ``filesystem`` /
          ``tmp_images`` is silently ignored at request time
          and a config bug we want to surface now.
        * ``required_rel_subpath`` elements must be non-empty
          strings; an empty element can never match a real
          path segment and would uniformly 404 the whole root.
        """
        # Disabled root: skip all shape checks. A root that
        # never resolves cannot have a "wrong" path/type/subpath
        # — the operator's intent is the disable, not the shape.
        # This is the documented ``{enabled: false}`` shorthand
        # from the _seed_phase1_roots docstring.
        if not self.enabled:
            return self
        if self.type in ("filesystem", "project_scoped"):
            if not self.path or not self.path.strip():
                # Operator-UX (B4-9.1, 2026-10-07): include the
                # registry name so the operator can locate the
                # offending entry from a single log line. The
                # parent field_validator stamps ``self.name`` from
                # the dict key; direct constructors (tests, the
                # seed builder) leave it None and we fall back to
                # the bare class+type tag.
                _id = (
                    f"LiveViewsRootConfig(name={self.name!r}, type={self.type!r})"
                    if self.name is not None
                    else f"LiveViewsRootConfig(type={self.type!r})"
                )
                raise ValueError(
                    f"{_id} requires a non-empty 'path' (the literal "
                    f"directory for filesystem, or the per-project "
                    f"subdirectory template for project_scoped). Got "
                    f"path={self.path!r}."
                )
        elif self.type == "tmp_images":
            # ``path`` is a tri-state here: None (the seeded
            # shape, store is the substrate), empty string
            # (likely YAML miscopy / explicit ""), or
            # non-empty (a real directory that should belong
            # to a filesystem-typed root). Any of the last
            # two is a misconfig we want to surface at load
            # time.
            if self.path is not None:
                # Operator-UX (B4-9.1, 2026-10-07): same naming
                # rule as the path-required branch above.
                _id = (
                    f"LiveViewsRootConfig(name={self.name!r}, type='tmp_images')"
                    if self.name is not None
                    else "LiveViewsRootConfig(type='tmp_images')"
                )
                raise ValueError(
                    f"{_id} must NOT set 'path' — the resolver "
                    f"delegates to the per-app TmpImageStore "
                    f"substrate. Got path={self.path!r}. If you "
                    f"meant a directory-backed root, change type "
                    f"to 'filesystem' or 'project_scoped'."
                )
        if self.required_rel_subpath is not None:
            if self.type != "project_scoped":
                raise ValueError(
                    f"LiveViewsRootConfig(type={self.type!r}) cannot "
                    f"set 'required_rel_subpath' — that gate is "
                    f"project_scoped-only. Got required_rel_subpath="
                    f"{self.required_rel_subpath!r}. Use 'type: "
                    f"project_scoped' if you need the subpath gate."
                )
            if any(not seg or not seg.strip() for seg in self.required_rel_subpath):
                raise ValueError(
                    f"LiveViewsRootConfig.required_rel_subpath contains "
                    f"an empty segment — the sliding-window gate can "
                    f"never match a real path segment, so the root "
                    f"would uniformly 404 every URL. Got "
                    f"required_rel_subpath={self.required_rel_subpath!r}."
                )
        return self


def _seed_phase1_roots() -> dict[str, "LiveViewsRootConfig"]:
    """Return the three Phase-1 root entries seeded by default.

    Out of the box (no operator config, no env vars) the live-views
    subsystem ships with these three roots registered so the
    ``view_link`` tool and ``/views/*`` route family are NOT
    inert on a default boot:

    * ``designer-artifact`` (project_scoped) — the canonical
      ``<workdir>/.agents/shared/planning/<feature>/design/mockups/``
      subtree of the project named in the URL. REWORK 2026-10-07
      (M2, user decision): the root is project_scoped, NOT
      filesystem-against-calling-instance, so an anonymous
      browser hit resolves by shortname lookup exactly like
      ``planning``. The first URL segment after the root is the
      project shortname; the rest is the path under
      ``.agents/shared/planning/``. The mockups subtree
      prefix is enforced by the ``required_rel_subpath``
      structural gate (``['design', 'mockups']``) so the
      URL cannot serve arbitrary planning files under the
      ``designer-artifact`` name (M3: enforcement is
      structural, not conventional).
    * ``planning`` (project_scoped) — the project workdir's
      ``.agents/shared/planning/`` tree, addressed via the
      project's registered shortname as the first URL segment.
    * ``tmp-images`` (tmp_images) — the daemon's existing
      ``TmpImageStore`` substrate. The store's directory is bound
      at service construction (the ``LiveViewsService`` reads
      ``tmp_image_store.dir`` at request time); the root entry
      itself has no path (MIME comes from the sidecar, not the
      extension, per architect risk #7).

    Operator override model: writing a ``live_views.roots:``
    block in ``config.yaml`` REPLACES the seeded dict (pydantic
    semantics — explicit operator config wins). To disable a
    specific seed root, include the entry with ``enabled: false``:

    ```yaml
    live_views:
      roots:
        designer-artifact: {enabled: false}   # disables ONLY designer-artifact
        planning: {type: project_scoped, path: .agents/shared/planning}
        tmp-images: {type: tmp_images}
    ```
    """
    return {
        "designer-artifact": LiveViewsRootConfig(
            type="project_scoped",
            path=".agents/shared/planning",
            # REWORK 2026-10-07 (M3): structural mockups-subtree
            # enforcement. The rel's ``/``-separated parts must
            # contain ``design/mockups`` as a contiguous
            # subsequence; ``feat/design/mockups/landing.html``
            # passes (``design``+``mockups`` are adjacent parts),
            # ``feat/random.html`` 404s uniformly.
            required_rel_subpath=["design", "mockups"],
            description=(
                "Designer mockups under "
                "<project_workdir>/.agents/shared/planning/<feature>/design/mockups/. "
                "Project-scoped via shortname (REWORK M2 2026-10-07): "
                "URL shape /views/designer-artifact/<project_shortname>/<feature>/design/mockups/<file>. "
                "The required_rel_subpath gate enforces the canonical "
                "mockups subtree shape by construction."
            ),
        ),
        "planning": LiveViewsRootConfig(
            type="project_scoped",
            path=".agents/shared/planning",
            description=(
                "Per-project planning tree. URL shape: "
                "/views/planning/<project_shortname>/<rel>."
            ),
        ),
        "tmp-images": LiveViewsRootConfig(
            type="tmp_images",
            description=(
                "Daemon tmp-image substrate (TmpImageStore). "
                "MIME from sidecar, not extension."
            ),
        ),
        "video-artifact": LiveViewsRootConfig(
            type="project_scoped",
            path=".agents/shared/planning",
            required_rel_subpath=["video"],
            allowed_extensions=["html", "png", "md", "mp4"],
            description=(
                "Video-team deliverables under "
                "<project_workdir>/.agents/shared/planning/video/<project-id>/. "
                "Project-scoped via shortname (URL shape /views/video-artifact/"
                "<project_shortname>/video/<project-id>/...); the structural 'video' "
                "subtree gate restricts exposure to the video subtree only. Seeded by "
                "activation step 2a (architecture.md V3); mp4 inline playback rides the "
                "media-streaming lane (fb39b4df1)."
            ),
        ),
    }


#: Default media-serve cap (2 GiB) for the Range-capable live-view media
#: lane. SINGLE source of truth: the ``LiveViewsConfig.max_media_bytes``
#: Field default, both resolver fallbacks, and the router's no-service
#: fallback all read this constant. Defined BEFORE ``LiveViewsConfig``
#: (the Field default is evaluated at class-creation time on import, so
#: a later definition would raise NameError).
DEFAULT_LIVE_VIEWS_MAX_MEDIA_BYTES: int = 2 * 1024 * 1024 * 1024


class LiveViewsConfig(BaseSettings):
    """Configuration for the live-view subsystem (Phase 1).

    Owns the public surface:

    * ``enabled`` — global kill-switch for the subsystem. When false
      the ``/views/*`` route family is not mounted and ``view_link``
      mints empty / refused URLs.
    * ``external_base_url`` — when set, ``view_link`` mints
      fully-qualified URLs (``https://example.com/views/<root>/<rel>``)
      instead of path-relative (``/views/<root>/<rel>``). Path-relative
      is the safe default because the daemon has no canonical
      public hostname.
    * ``authenticated_base_url`` — optional direct (behind-OAuth) lane
      mint base for the ``Authenticated URL`` line. Falls back to
      ``external_base_url`` when unset or malformed (neutral).
    * ``roots`` — name → :class:`LiveViewsRootConfig` mapping. Seeded
      with the three Phase-1 roots (``designer-artifact``,
      ``planning``, ``tmp-images``) but every entry is operator-editable
      via config.yaml. Unknown / disabled / removed roots return a
      uniform 404 from the route family and an ``Error: ...`` from
      ``view_link`` — never a partial URL.

    Environment prefix ``ENSEMBLE_LIVE_VIEWS_`` — auto-covered by the
    tests' ``_TRACKED_ENV_PREFIXES = ("OPENAI_", "ENSEMBLE_")`` prefix
    match in ``tests/conftest.py``.
    """

    model_config = SettingsConfigDict(env_prefix="ENSEMBLE_LIVE_VIEWS_")

    enabled: bool = Field(
        default=True,
        description="Global kill-switch for the live-view subsystem.",
    )
    external_base_url: str | None = Field(
        default=None,
        description=(
            "When set, view_link mints fully-qualified URLs against this "
            "base. When unset, mints path-relative /views/<root>/<rel> "
            "URLs (recommended for behind-OAuth-proxy deployments)."
        ),
    )
    authenticated_base_url: str | None = Field(
        default=None,
        description=(
            "DIRECT (behind-OAuth) lane mint base for the Authenticated "
            "URL line. Env: "
            "ENSEMBLE_LIVE_VIEWS_AUTHENTICATED_BASE_URL. ABSENT => "
            "NEUTRAL: the Authenticated URL line mints against "
            "external_base_url (today's behaviour). A set-but-malformed "
            "value falls back to the public base at mint time."
        ),
    )
    # ── ENSEMBLE-53: the STANDALONE PUBLIC-SURFACE ROLE (phase A) ───────
    # FOUR FLAT fields on LiveViewsConfig. FLAT, not a nested block:
    # there is NO ``env_nested_delimiter`` anywhere in ``daemon/``
    # (grep: zero hits), so a nested sub-model under this config reads
    # NO env var here — a nested block would make the role
    # un-settable per process, and the install ``config.yaml`` is SHARED
    # by the main and the standalone (the role MUST be per-process).
    # ⇒ the flat field is the only shape that gives the role an env var.
    # The env var names fall out of ``env_prefix="ENSEMBLE_LIVE_VIEWS_"``.
    #
    # Every description below STATES the absent-config resolution
    # (NEUTRAL) and names the env var — the absent-config ledger
    # (docs/guidelines/guideline-absent-config-neutral.md) pins these
    # tokens.
    standalone_role: str | None = Field(
        default=None,
        description=(
            "The STANDALONE ROLE MARKER for this process: "
            "``main-fenced`` or ``public-surface``. Env: "
            "ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE. ABSENT => NEUTRAL: no "
            "standalone role, no fence, no second process — the app "
            "behaves exactly as today (the resolver's "
            "resolve_role(None, None) -> None). The install config.yaml "
            "is SHARED by both processes, so the ENV tier is the role's "
            "ONLY channel; a live_views.standalone_role in the yaml is "
            "IGNORED — the resolver honours only the environment — and "
            "reported LOUDLY at boot."
        ),
    )
    # F2 round-4: the YAML tier's RAW role, surfaced independently of the
    # resolved (yaml-or-env) ``standalone_role`` field. Populated in
    # load_config from the yaml's ``live_views`` block ONLY — never from
    # the env, and never from an init kwarg the yaml can forge. Callers
    # pass this as the resolver's ``yaml_role`` so the ignored-value report
    # names the yaml's value (or stays silent when the yaml carries none).
    standalone_role_yaml: str | None = Field(
        default=None,
        description=(
            "RAW yaml-tier value of live_views.standalone_role (F2). "
            "Populated by load_config from the yaml block only; never from "
            "the env. ABSENT => None."
        ),
    )
    standalone_bind_host: str | None = Field(
        default=None,
        description=(
            "Bind host for the standalone public-surface role (the "
            "operator-declared LAN address, e.g. 192.168.1.151). Env: "
            "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST. THE ENV TIER IS "
            "THE ONLY TIER for this field: the install config.yaml is "
            "SHARED by the main and the standalone, so a yaml value "
            "could never tell the two apart (and the yaml's live_views "
            "block beats the env var) — a live_views.standalone_bind_host "
            "in the yaml is IGNORED and reported LOUDLY at boot. ABSENT "
            "(the env var unset) => NEUTRAL: the merged value is None "
            "and the public role falls back to config.daemon.host at the "
            "read sites (the bind-evidence tier of the URL resolver). "
            "This is its own key on purpose — DAEMON_PORT/daemon.host in "
            "the shared yaml would drag the MAIN's bind along with it."
        ),
    )
    standalone_bind_port: int | None = Field(
        default=None,
        description=(
            "Bind port for the standalone public-surface role (the unit "
            "sets 9850 explicitly). Env: "
            "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT. THE ENV TIER IS "
            "THE ONLY TIER for this field (the same rule as the bind "
            "host): a live_views.standalone_bind_port in the shared "
            "yaml is IGNORED and reported LOUDLY at boot. ABSENT (the "
            "env var unset) => NEUTRAL: the merged value is None and the "
            "public role falls back to config.daemon.port; the fallback "
            "is the MAIN's port and two processes cannot share a port, "
            "so the unit MUST set this key."
        ),
    )
    trusted_front: bool = Field(
        default=False,
        description=(
            "Anchor: an operator-declared trusted front (a TLS-terminating "
            "proxy) sits in front of this process. Env: "
            "ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT. THE ENV TIER WINS over "
            "the yaml tier; the yaml's live_views.trusted_front serves "
            "only as the SHARED DEFAULT when the env tier is SILENT (both "
            "processes sit behind the same edge, so a shared default is "
            "coherent) — and a DISAGREEMENT between the two is reported "
            "at boot with BOTH values named. ABSENT from BOTH tiers "
            "(False) => NEUTRAL: no front is declared, so the "
            "forwarded-scheme chain behaves EXACTLY as today (the blind "
            "read) — the tightening is opt-in, and declaring it later is "
            "safe (absent-config resolution: NEUTRAL, not stricter)."
        ),
    )
    # P2 of live-view-passcode (phase2-plan.md D14): per-IP
    # token-bucket knobs for the public-lane verify endpoint.
    # Env vars: ``ENSEMBLE_LIVE_VIEWS_VERIFY_RATE_LIMIT_CAPACITY`` /
    # ``ENSEMBLE_LIVE_VIEWS_VERIFY_RATE_LIMIT_REFILL_PER_MINUTE``.
    # Defaults: 5 burst / 5 per minute — the binding part is the
    # interplay pin (429 → no strike; success → neither bucket nor
    # strike; wrong → both), not the exact numbers (architecture-
    # recommendation.md D7:85, ``planner-tunables``).
    verify_rate_limit_capacity: int = Field(
        default=5,
        description=(
            "Per-IP token-bucket capacity (burst) for the public-lane "
            "verify endpoint. Exceeding this from a single IP returns "
            "429 WITHOUT consuming a strike counter attempt (the "
            "binding interplay pin — architecture-recommendation.md D7 + "
            "phase2-plan.md D14)."
        ),
    )
    verify_rate_limit_refill_per_minute: int = Field(
        default=5,
        description=(
            "Per-IP token-bucket refill rate (tokens per minute) for the "
            "public-lane verify endpoint. Combined with "
            "verify_rate_limit_capacity: 5 / 5 ≈ 1 token / 12s sustained, "
            "burst 5."
        ),
    )
    # Lockout threshold + grant TTL — knobs the P2 service
    # reads at request time. Defaults: 10 strikes (requirement
    # 4), 24h grant TTL (matches the oauth2-proxy house
    # precedent ``oauth2-proxy.yaml:29 --cookie-expire=24h``).
    # Env vars: ``ENSEMBLE_LIVE_VIEWS_PASSCODE_LOCKOUT_THRESHOLD`` /
    # ``ENSEMBLE_LIVE_VIEWS_PASSCODE_GRANT_TTL_SECONDS``.
    #
    # C4 pre-promote: range ``1 ≤ threshold ≤ 100`` chosen to
    # cover every plausible operator posture — a threshold of 1
    # is the most aggressive single-strike lockout (paranoid);
    # 100 is a polite-wait cap (high-friction UX for legitimate
    # typos but never unreachable). Out-of-range values are
    # refused at config validation so the daemon refuses to
    # boot with an unintentionally weak/strong ceiling. Field
    # ``description`` carries the operator-facing rationale;
    # the range gate is the machine-facing guard. ``default=10``
    # keeps the spec default (architecture-recommendation.md
    # D5) byte-identical for every operator who does NOT set
    # the knob.
    passcode_lockout_threshold: int = Field(
        default=10,
        ge=1,
        le=100,
        description=(
            "Number of consecutive wrong verify attempts that flips the "
            "view's passcode row to ``locked=true``. ``view_link(refresh="
            "True)`` is the only recovery path (no time-boxed auto-"
            "unlock; spec default ratified in architecture-recommendation."
            "md D5). C4 pre-promote wiring (D14): range gate 1..100, "
            "default 10 preserves the spec ceiling byte-identical for "
            "unconfigured operators."
        ),
    )
    passcode_grant_ttl_seconds: int = Field(
        default=86400,
        description=(
            "Lifetime of the public-lane grant cookie (~24h matches the "
            "oauth2-proxy house precedent). Refresh silently revokes all "
            "outstanding grants via the generation bump."
        ),
    )
    max_media_bytes: int = Field(
        default=DEFAULT_LIVE_VIEWS_MAX_MEDIA_BYTES,
        ge=1,
        description=(
            "Separate size cap for media (video/audio) files served via "
            "the Range-capable streamed lane. Env: "
            "ENSEMBLE_LIVE_VIEWS_MAX_MEDIA_BYTES. Default 2 GiB. "
            "Precedence: env > yaml live_views.max_media_bytes > default."
        ),
    )
    roots: dict[str, LiveViewsRootConfig] = Field(
        default_factory=_seed_phase1_roots,
        description=(
            "Map of root-name → LiveViewsRootConfig. Seeded with the "
            "three Phase-1 roots (designer-artifact, planning, "
            "tmp-images) by default — see ``_seed_phase1_roots`` for "
            "the full list and the operator-override model."
        ),
    )

    @field_validator("roots", mode="before")
    @classmethod
    def _stamp_root_names(
        cls, v: object
    ) -> object:
        """Operator-UX (B4-9.1, 2026-10-07): stamp each root's
        dict key into the inner ``name`` field BEFORE pydantic
        constructs each ``LiveViewsRootConfig``, so the per-root
        validation errors can name the offending entry.

        Runs on the raw input shape: for operator config the
        value is ``dict[str, dict]`` (we stamp the inner dicts);
        for ``default_factory=_seed_phase1_roots`` the value is
        already ``dict[str, LiveViewsRootConfig]`` (we pass it
        through — the seeds don't need stamping and re-stamping
        them would mask the seed-construction validation).
        """
        if not isinstance(v, dict):
            return v
        out: dict[str, object] = {}
        for k, inner in v.items():
            if isinstance(inner, dict) and "name" not in inner:
                out[k] = {**inner, "name": k}
            else:
                out[k] = inner
        return out

    @field_validator("roots", mode="after")
    @classmethod
    def _reject_reserved_root_names(
        cls, v: object
    ) -> object:
        """Reserved-root guard (P2 of live-view-passcode,
        ``architecture-recommendation.md`` D1:27, phase2-plan.md
        T2.2). A configured root whose name is in
        :data:`daemon.services.live_views.RESERVED_ROOT_NAMES`
        (today: ``"public"`` and ``"board"``) refuses to boot with
        a clear actionable error.

        Three-layer guard posture (D1:27):

        * registry layer — this validator (config load fails
          closed with the offending root name in the error)
        * route layer — public sub-routes are declared on the
          ``/views`` router BEFORE the parametrized handlers,
          and the public-lane gate collapses reserved-name
          misses to uniform 404 (``daemon/routers/live_views.py``)
        * handler layer — the generic (non-public) handler
          additionally 404s ``root_name == "public"``
          defensively

        Boot-time refusal is the only safe posture: a root
        literally named ``"public"`` would make
        ``/views/public/<root>/<rel>`` URLs unparseable (the
        router would see a 4-segment path and try
        ``root="public", rel="<root>/<rel>"``). The kebab-case
        regex permits the name today; this guard is what
        rejects it.

        ari-tools Phase 3 (A-39): the message is GENERIC — it no
        longer claims the reserved set has a single occupant
        ("the public passcode lane occupies this prefix"), which
        became inaccurate once ``board`` joined the reserved set.
        String-only change; no behaviour change.
        """
        # Lazy import — config is a leaf module; the
        # reserved-names set is a single source of truth in the
        # service layer (architecture-recommendation.md D11:128
        # + phase2-plan.md D11).
        from daemon.services.live_views import (
            RESERVED_ROOT_NAMES,
            is_reserved_root_name,
        )

        if not isinstance(v, dict):
            return v
        for name in v.keys():
            if is_reserved_root_name(name):
                raise ValueError(
                    f"LiveViewsConfig.roots: {name!r} is a "
                    f"reserved root name "
                    f"({sorted(RESERVED_ROOT_NAMES)}); the "
                    f"live-views router reserves these "
                    f"names for its own lanes (the public "
                    f"passcode lane, the live board). The "
                    f"registry MUST NOT name a root with one "
                    f"of them. Rename the entry in your "
                    f"config and restart."
                )
        return v


class LiveViewNotifyCapConfig(BaseSettings):
    """Configuration for the PER-VIEW notify cap (notify message lane).

    The sidecar's ``/notify`` (and ``/commit``'s auto-signal) reach the
    creator's queue through the shared message lane, so an anonymous
    viewer can otherwise flood that queue at machine speed. This section
    bounds the number of notify-lane SIGNALS per view inside a rolling
    window.

    THE WINDOW IS ROLLING AND THE LEDGER IS DERIVED: the count is taken
    from the durable notify-lane ``job_queue_items`` rows themselves —
    the rows whose ``idempotency_key`` carries the view-scoped notify
    prefix (``qa-notify:{view_id}:``) and whose ``created_at`` falls
    inside the window. No new table, no schema change, no migration: the
    lane's own rows ARE the ledger.

    THE CAP IS PER VIEW, THEREFORE IT APPLIES ON BOTH SURFACES — the
    interactive router is SHARED between the MAIN and the public-surface
    sidecar, so the same bound governs both. A sidecar-only cap would be
    a lie (the MAIN serves the same anonymous write path).

    Environment prefix ``ENSEMBLE_LIVE_VIEW_NOTIFY_`` — auto-covered by
    the tests' ``_TRACKED_ENV_PREFIXES = ("OPENAI_", "ENSEMBLE_")`` prefix
    match in ``tests/conftest.py``. ENV-ONLY (the ``prompt_assent`` /
    ``nest_report`` precedent): this section has NO config.yaml block and
    ``load_config`` has NO pass-through for it, so a hand-added yaml
    block would be silently ignored — and would ALSO shadow the env knob
    (explicit kwargs beat env at pydantic-init).
    """

    model_config = SettingsConfigDict(env_prefix="ENSEMBLE_LIVE_VIEW_NOTIFY_")

    enabled: bool = Field(
        default=True,
        description="Kill-switch for the per-view notify cap. False "
                    "disables the cap entirely (the notify lane then "
                    "behaves as it did before the cap landed). "
                    "Env: ENSEMBLE_LIVE_VIEW_NOTIFY_ENABLED.",
    )
    max_per_hour: int = Field(
        default=5,
        ge=1,
        description="M — the maximum number of notify-lane signals per "
                    "view inside the rolling window. A notify beyond M "
                    "is refused with 429 (nothing is written); a commit's "
                    "auto-signal beyond M is SKIPPED (the commit stays "
                    "durable). Env: ENSEMBLE_LIVE_VIEW_NOTIFY_MAX_PER_HOUR.",
    )
    window_seconds: int = Field(
        default=3600,
        ge=1,
        description="The ROLLING window the cap counts inside, in "
                    "seconds. The count is derived from the notify-lane "
                    "JobItems' ``created_at`` — a job older than the "
                    "window no longer consumes budget. "
                    "Env: ENSEMBLE_LIVE_VIEW_NOTIFY_WINDOW_SECONDS.",
    )


class AuthConfig(BaseSettings):
    """OAuth2 authentication settings (oauth2-auth Phase 1 config surface).

    Owns the 23 `ENSEMBLE_AUTH_*` env vars from [REQ] §6.1 (phase1-plan
    T1.1) plus two NON-env derived/reserved fields. Follows the
    :class:`LiveViewsConfig` template (D1.1): a ``BaseSettings`` section
    aggregated into root :class:`Config` via ``Field(default_factory=...)``.

    OFF-state contract (NFR-2 / G1.3): when ``enabled`` is false the
    ``@model_validator`` combination checks return early — every other
    field still parses, but nothing is validated, nothing is logged, and
    no behavior reads the section. ``OFF`` + everything-set (including
    out-of-range values) boots byte-equivalent to the pre-feature state.

    Secrets (D1.2): ``client_secret`` / ``bootstrap_token`` are
    ``SecretStr`` — ``repr()``/``str()`` of the section never carries the
    material, and no code path in this module logs it (NFR-12 groundwork;
    pinned by ``tests/unit/test_auth_secret_hygiene.py``).

    Non-env fields (mechanism: ``_strip_non_env_fields`` before-validator —
    the :class:`CriticalNotesConfig` "no-env-by-construction" philosophy,
    applied per-field): ``live_view_external_base_url_fallback`` is
    populated ONCE at lifespan from ``config.live_views.external_base_url``
    (AMEND v1.1/D2 one-shot-copy pattern) and ``kb_mcp_auth_enabled`` is a
    reserved seam (AMEND v1.2/A3, default False). Both are stripped from
    EVERY input source (env, yaml, init kwargs) inside the validator, so
    the only legitimate writer is post-construction attribute assignment —
    ``ENSEMBLE_AUTH_LIVE_VIEW_EXTERNAL_BASE_URL_FALLBACK`` /
    ``ENSEMBLE_AUTH_KB_MCP_AUTH_ENABLED`` are deliberately NOT effective.

    Typo guard (D1.3 completion): pydantic-settings' ``extra="forbid"``
    sees yaml/dotenv/init extras but NOT bare ``os.environ`` typos (the
    env source only reads field-derived names), so
    ``_reject_unknown_auth_env_vars`` scans the process env for unknown
    ``ENSEMBLE_AUTH_*`` keys — enabled-gated so an OFF deployment with a
    stale var still boots byte-equivalent (NFR-2).

    Validation (T1.2): the [REQ] §6.3 invalid-combination matrix runs in
    ``_validate_combinations`` at config-load time (D1.5) — 14 active
    rows (15 table rows, row 6 SQLite retracted per D17: inert-tables
    posture, NO PG-only or SQLite-refusal boot behavior anywhere). The
    cross-section rows (10, and 8's positive case) need the daemon bind
    identity, which lives OUTSIDE this section — those are enumerated by
    :func:`auth_config_boot_refusals` (the exit-78 helper), not here.
    Discovery/JWKS fetch is P2+ lifespan behavior (WARN, NFR-7/C4) —
    deliberately absent here: zero network I/O at config time.
    """

    model_config = SettingsConfigDict(
        env_prefix="ENSEMBLE_AUTH_",
        extra="forbid",
        case_sensitive=False,
    )

    # ── 23 env vars ([REQ] §6.1 table order) ─────────────────────────
    enabled: bool = Field(
        default=False,
        description="Master switch. Default OFF — the whole subsystem is "
        "inert and the section is silently ignored.",
    )
    client_id: str | None = Field(
        default=None,
        description="OAuth2 client id (RFC 6749 §2.2). Required when enabled.",
    )
    client_secret: SecretStr | None = Field(
        default=None,
        description="OAuth2 client secret. SecretStr — never logged (D1.2). "
        "Required when enabled.",
    )
    issuer: HttpUrl | None = Field(
        default=None,
        description="The IdP issuer URL. Required when enabled; must be "
        "https:// unless allow_insecure_cookie=true (§6.3 row 4).",
    )
    discovery_url: HttpUrl | None = Field(
        default=None,
        description="Optional OIDC discovery override. Default derives as "
        "<issuer>/.well-known/openid-configuration. Must share the issuer "
        "origin (§6.3 row 11). Fetch is P2+ lifespan (WARN) — never here.",
    )
    external_redirect_base: str | None = Field(
        default=None,
        description="AMEND v1.2/A2 — CANONICAL tier-1 operator override for "
        "the redirect_uri base. scheme+host[:port] only (no path). Wins over "
        "live_view_external_base_url_fallback (tier-2) and Host-capture "
        "(tier-3) in the D3.5 chain.",
    )
    redirect_uri: str | None = Field(
        default=None,
        description="EXACT-URI override ONLY (operator needs a path-different "
        "callback, e.g. reverse-proxy URI rewrite). Not redundant with "
        "external_redirect_base: the base mints the redirect URI; this "
        "overrides the whole mint.",
    )
    scopes: Annotated[list[str], NoDecode] = Field(
        default=["openid", "profile", "email"],
        description="Requested scopes. CSV or JSON list (NoDecode + "
        "_parse_csv_or_json_list, D1.4). 'openid' is mandatory for OIDC.",
    )
    session_ttl_seconds: int = Field(
        default=28800,
        description="Server-side session TTL (8h). Range [60, 86400] when "
        "enabled. Sliding renewal OFF keeps audits clean.",
    )
    sliding_renewal: bool = Field(
        default=False,
        description="When true, expires_at is extended on each validate.",
    )
    clock_skew_seconds: int = Field(
        default=60,
        description="Tolerance for exp/nbf checks. Range [0, 300].",
    )
    discovery_cache_ttl_seconds: int = Field(
        default=3600,
        description="Discovery doc cache window. Range [60, 86400].",
    )
    jwks_cache_ttl_seconds: int = Field(
        default=3600,
        description="JWKS cache window. Range [60, 86400].",
    )
    cookie_samesite: Literal["Lax", "Strict", "None"] = Field(
        default="Lax",
        description="Session cookie SameSite. Strict breaks the top-level "
        "POST callback redirect — WARN, not refuse (§6.3 row 14).",
    )
    cookie_secure: bool = Field(
        default=True,
        description="Session cookie Secure flag. false is a security "
        "regression — requires allow_insecure_cookie=true (§6.3 row 15).",
    )
    allow_insecure_cookie: bool = Field(
        default=False,
        description="LAN-only deployment opt-in: drops the cookie Secure "
        "flag and permits http:// issuer/redirect URLs.",
    )
    fingerprint_by_ip_subnet: bool = Field(
        default=False,
        description="When true, the /24 of the client IP is bound to the "
        "session. Carrier-grade-NAT false positives are common; OFF default.",
    )
    bearer_token_ttl_seconds: int = Field(
        default=2592000,
        description="Default static-bearer token TTL at mint time (30d). "
        "Range [60, 31536000].",
    )
    docs_enabled: bool = Field(
        default=True,
        description="When false, FastAPI docs/redoc/openapi URLs are "
        "disabled (OQ-11).",
    )
    vscode_protected: bool = Field(
        default=False,
        description="When true, /vscode/* is PROTECTED with bearer auth. "
        "Off in v1 (loopback posture unchanged; OQ-9). Requires "
        "auth.enabled=true — the combination with enabled=false is "
        "refused at boot (R3, 2026-10-11 merge gate: the flag would "
        "disable the /vscode loopback peer gate with no middleware "
        "behind it).",
    )
    allowed_origins: Annotated[list[str], NoDecode] = Field(
        default=[],
        description="Explicit CORS origins replacing the wildcard+credentials "
        "posture while auth is ON (D15/FR-27, §6.3 row 5). CSV or JSON list. "
        "Wildcard-every-origin entries ('*', 'https://*', '*.*' and the like) "
        "are refused while auth is ON because the daemon CORS mount keeps "
        "allow_credentials=true.",
    )
    bootstrap_token: SecretStr | None = Field(
        default=None,
        description="One-time mint path for the first admin bearer (C2: "
        "consumed at first mint). SecretStr — never logged (D1.2). NOT "
        "required at boot: the refusal is the CLI mint lane's helpful "
        "message (§6.3 row 12).",
    )
    anonymous_view_paths: Annotated[tuple[str, ...], NoDecode] = Field(
        default=(),
        description="AMENDED v1.1/S-19 — anonymous-public /views subpath "
        "prefixes, consulted by the P3 middleware BEFORE session validation. "
        "v1 ships empty + regression-cage entry; v2 auto-populates from "
        "view_shares rows. CSV or JSON list.",
    )

    # ── non-env derived/reserved fields (stripped from every source) ──
    live_view_external_base_url_fallback: str | None = Field(
        default=None,
        description="NOT an env var. Populated once at lifespan from "
        "config.live_views.external_base_url (AMEND v1.1/D2 one-shot-copy "
        "pattern) so the D3.5 chain's tier-2 fallback is consulted. Tier-1 "
        "is external_redirect_base (env-populatable); this field is the "
        "tier-2 fallback for proxy-fronted deployments that only set "
        "ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL.",
    )
    kb_mcp_auth_enabled: bool = Field(
        default=False,
        description="NOT an env var. AMEND v1.2/A3 reserved seam placeholder "
        "only; the v1 posture is /api/mcp/kb and /api/mcp/kb/sse pass "
        "through untouched (D1 as amended; module-lane per the v1.4 "
        "ruling, D19/D20). NOT the module-lane switch (§6.6).",
    )

    @field_validator("scopes", "allowed_origins", "anonymous_view_paths", mode="before")
    @classmethod
    def _parse_auth_csv_or_json_list(cls, v: object) -> object:
        """CSV/JSON list parsing for the NoDecode list fields (D1.4).

        Delegates to the shared ``_parse_csv_or_json_list`` — the SAME
        parser the ``llm.allowed_models`` field uses — so CSV env values
        (``openid,profile,email``) and JSON array strings both parse.
        The returned list coerces to ``tuple[str, ...]`` for
        ``anonymous_view_paths`` via the annotation.
        """
        return _parse_csv_or_json_list(v)

    @model_validator(mode="before")
    @classmethod
    def _strip_non_env_fields(cls, data: Any) -> Any:
        """Make the two derived/reserved fields non-env-populatable.

        Stripped from EVERY input source (env read by pydantic-settings,
        yaml passthrough via init kwargs, direct construction). The only
        legitimate writer is the documented post-construction lifespan
        assignment — see the class docstring for the mechanism rationale.
        """
        if isinstance(data, dict):
            data.pop("live_view_external_base_url_fallback", None)
            data.pop("kb_mcp_auth_enabled", None)
        return data

    @model_validator(mode="before")
    @classmethod
    def _reject_unknown_auth_env_vars(cls, data: Any) -> Any:
        """D1.3 completion: fail loudly on unknown ``ENSEMBLE_AUTH_*`` env vars.

        ``extra="forbid"`` covers yaml/dotenv/init extras, but
        pydantic-settings' env source only reads field-derived names, so a
        typo'd or stale os.environ var would otherwise be silently
        ignored — exactly the failure the plan's Phase-1 risk table calls
        out ("Error message names the offending key"). Enabled-gated: an
        OFF deployment carrying a stale var must keep booting
        byte-equivalent (NFR-2 zero-disruption).
        """
        if not isinstance(data, dict):
            return data
        raw_enabled = data.get("enabled")
        if isinstance(raw_enabled, bool):
            enabled = raw_enabled
        elif isinstance(raw_enabled, str):
            enabled = raw_enabled.strip().lower() in ("true", "1", "yes", "on")
        else:
            enabled = False
        if not enabled:
            return data
        prefix = "ENSEMBLE_AUTH_"
        known = {name.upper() for name in cls.model_fields}
        stale = sorted(
            key
            for key in os.environ
            if key.upper().startswith(prefix)
            and key[len(prefix):].upper() not in known
        )
        if stale:
            raise ValueError(
                f"unknown ENSEMBLE_AUTH_* env var(s): {', '.join(stale)} — "
                "typo'd or stale; no such auth config field exists"
            )
        return data

    @model_validator(mode="after")
    def _validate_combinations(self) -> "AuthConfig":
        """[REQ] §6.3 invalid-combination matrix (T1.2) — config-load fast-fail.

        Row numbering below follows the §6.3 table (rows 1-15; row 6
        retracted per D17). All checks are enabled-gated: the OFF state is
        silently ignored (§6.3 row 9 / NFR-2). Cross-section rows (10;
        8's positive case) live in :func:`auth_config_boot_refusals` —
        they compare against the daemon bind identity, which is not part
        of this section.
        """
        if not self.enabled:
            return self

        # Rows 1-3: required credentials/issuer. Empty/whitespace counts
        # as missing (§6.3's "CLIENT_SECRET= (empty)" rows); SecretStr
        # must be unwrapped — bool(SecretStr("")) is True, the naive
        # sketch check `if not self.client_secret` would MISS it.
        missing: list[str] = []
        if not (self.client_id or "").strip():
            missing.append("client_id")
        if _secret_str_missing(self.client_secret):
            missing.append("client_secret")
        if self.issuer is None:
            missing.append("issuer")
        if missing:
            env_names = ", ".join(f"ENSEMBLE_AUTH_{name.upper()}" for name in missing)
            raise ValueError(
                f"auth.enabled=true but missing: {missing} — "
                f"set env var(s): {env_names}"
            )

        # §6.1 URL-scheme validation (rows 4 + discovery/redirect
        # siblings): https everywhere unless the operator opted into the
        # LAN-only insecure posture. Messages name the offending env var
        # exactly — the exit-78 lane prints them verbatim.
        insecure_ok = self.allow_insecure_cookie
        if not insecure_ok and not str(self.issuer).lower().startswith("https://"):
            raise ValueError(
                "auth.issuer must be https:// unless allow_insecure_cookie=true "
                "(env var ENSEMBLE_AUTH_ISSUER)"
            )
        if self.discovery_url is not None:
            if not insecure_ok and not str(self.discovery_url).lower().startswith("https://"):
                raise ValueError(
                    "auth.discovery_url must be https:// unless "
                    "allow_insecure_cookie=true "
                    "(env var ENSEMBLE_AUTH_DISCOVERY_URL)"
                )
            # Row 11: a discovery doc hosted on a different origin than
            # the issuer can never carry the configured issuer — refuse
            # statically. (Same-origin/different-path stays legal: the
            # post-fetch issuer check is the P2+ lifespan WARN lane.)
            if _url_origin(str(self.discovery_url)) != _url_origin(str(self.issuer)):
                raise ValueError(
                    "discovery document issuer does not match auth.issuer "
                    f"(discovery_url origin {_url_origin(str(self.discovery_url))} "
                    f"!= issuer origin {_url_origin(str(self.issuer))}; "
                    "env vars ENSEMBLE_AUTH_DISCOVERY_URL, ENSEMBLE_AUTH_ISSUER)"
                )
        if self.external_redirect_base is not None:
            _validate_redirect_base_shape(self.external_redirect_base)
        if self.redirect_uri is not None and not insecure_ok and not str(
            self.redirect_uri
        ).lower().startswith("https://"):
            raise ValueError(
                "auth.redirect_uri must be https:// unless "
                "allow_insecure_cookie=true "
                "(env var ENSEMBLE_AUTH_REDIRECT_URI)"
            )

        # Row 5: the daemon's CORS posture is allow_origins=['*'] +
        # allow_credentials=True by construction (api.py) — cookies under
        # wildcard CORS is the canonical XSRF recipe. auth ON must name
        # its origins (D15; wildcard replacement is wired in a later
        # phase; this is the static refusal half).
        if not self.allowed_origins:
            raise ValueError(
                "auth.allowed_origins must replace wildcard + credentials "
                "(the daemon CORS is allow_origins=['*'] + "
                "allow_credentials=true; wildcard CORS + cookies is the "
                "canonical XSRF recipe — set ENSEMBLE_AUTH_ALLOWED_ORIGINS)"
            )

        # Row 5b (CWE-942 follow-up): a wildcard-every-origin entry in
        # allowed_origins is as dangerous as the wildcard it replaces while
        # the daemon CORS mount keeps allow_credentials=true. The daemon
        # mounts CORSMiddleware with allow_credentials=True by construction
        # and copies auth_config.allowed_origins into allow_origins at
        # daemon/api.py:7848-7855 (api.py is OUT OF SCOPE here — do not
        # edit it); the refusal is the config-load fast-fail.
        _wildcard_offenders = _wildcard_any_origin_entries(
            self.allowed_origins, allow_credentials=True
        )
        if _wildcard_offenders:
            raise ValueError(
                "auth.allowed_origins contains wildcard-every-origin entries "
                f"{_wildcard_offenders!r} which are refused because the "
                "daemon CORS mount uses allow_credentials=true "
                "(wildcard CORS + credentials is the canonical XSRF "
                "recipe — set ENSEMBLE_AUTH_ALLOWED_ORIGINS to explicit "
                "origins)"
            )

        # Row 13: 'openid' is mandatory for OIDC (empty list included).
        if "openid" not in self.scopes:
            raise ValueError(
                "auth.scopes must include 'openid' "
                "(env var ENSEMBLE_AUTH_SCOPES)"
            )

        # Row 7 (section-local half): when BOTH the exact-URI override and
        # the tier-1 base are set, they must agree on origin. (When the
        # base is unset the effective origin is Host-capture/bind — a
        # runtime quantity; the login path handles it per D6.)
        if self.redirect_uri is not None and self.external_redirect_base is not None:
            if _url_origin(self.redirect_uri) != _url_origin(
                self.external_redirect_base
            ):
                raise ValueError(
                    "auth.redirect_uri must be same-origin "
                    f"({_url_origin(self.redirect_uri)} != "
                    f"external_redirect_base origin "
                    f"{_url_origin(self.external_redirect_base)}; "
                    "env vars ENSEMBLE_AUTH_REDIRECT_URI, "
                    "ENSEMBLE_AUTH_EXTERNAL_REDIRECT_BASE)"
                )

        # Row 14: Strict breaks the top-level POST callback redirect —
        # WARN and proceed, never refuse.
        if self.cookie_samesite == "Strict":
            logger.warning(
                "auth.cookie_samesite=Strict will break OAuth POST callback — "
                "use Lax (SameSite=Strict will break OAuth callback; env var "
                "ENSEMBLE_AUTH_COOKIE_SAMESITE)"
            )

        # Row 15: cookie_secure=false is a security regression — explicit
        # opt-in required.
        if not self.cookie_secure and not self.allow_insecure_cookie:
            raise ValueError(
                "cookie_secure=false requires allow_insecure_cookie=true "
                "(env vars ENSEMBLE_AUTH_COOKIE_SECURE, "
                "ENSEMBLE_AUTH_ALLOW_INSECURE_COOKIE)"
            )

        # Security-review minor #2 (2026-10-11): SameSite=None WITHOUT
        # Secure is a REFUSAL, not a warn — deliberately row-15-shaped
        # (a security regression gets the boot fast-fail; row 14's
        # Strict stays a WARN because that one is a functional break,
        # not a security hole). Browsers reject insecure None cookies
        # outright, and a client that did honor one would ship the
        # session credential on every cross-site request.
        if self.cookie_samesite == "None" and not self.cookie_secure:
            raise ValueError(
                "cookie_samesite=None requires cookie_secure=true "
                "(browsers reject SameSite=None without Secure; env vars "
                "ENSEMBLE_AUTH_COOKIE_SAMESITE, ENSEMBLE_AUTH_COOKIE_SECURE)"
            )

        # §6.1 range validation (enabled-gated — an OFF deployment may
        # carry out-of-range values and must still boot, NFR-2).
        if not 60 <= self.session_ttl_seconds <= 86400:
            raise ValueError(
                f"auth.session_ttl_seconds out of range [60, 86400]: "
                f"{self.session_ttl_seconds} "
                "(env var ENSEMBLE_AUTH_SESSION_TTL_SECONDS)"
            )
        if not 0 <= self.clock_skew_seconds <= 300:
            raise ValueError(
                f"auth.clock_skew_seconds out of range [0, 300]: "
                f"{self.clock_skew_seconds} "
                "(env var ENSEMBLE_AUTH_CLOCK_SKEW_SECONDS)"
            )
        if not 60 <= self.discovery_cache_ttl_seconds <= 86400:
            raise ValueError(
                f"auth.discovery_cache_ttl_seconds out of range [60, 86400]: "
                f"{self.discovery_cache_ttl_seconds} "
                "(env var ENSEMBLE_AUTH_DISCOVERY_CACHE_TTL_SECONDS)"
            )
        if not 60 <= self.jwks_cache_ttl_seconds <= 86400:
            raise ValueError(
                f"auth.jwks_cache_ttl_seconds out of range [60, 86400]: "
                f"{self.jwks_cache_ttl_seconds} "
                "(env var ENSEMBLE_AUTH_JWKS_CACHE_TTL_SECONDS)"
            )
        if not 60 <= self.bearer_token_ttl_seconds <= 31536000:
            raise ValueError(
                f"auth.bearer_token_ttl_seconds out of range [60, 31536000]: "
                f"{self.bearer_token_ttl_seconds} "
                "(env var ENSEMBLE_AUTH_BEARER_TOKEN_TTL_SECONDS)"
            )
        return self


def _secret_str_missing(value: SecretStr | None) -> bool:
    """True when a SecretStr field is unset OR empty/whitespace.

    ``SecretStr`` never defines ``__bool__``, so ``not secret`` is False
    even for ``SecretStr("")`` — the §6.2 sketch's missing-check would
    silently accept an empty ``ENSEMBLE_AUTH_CLIENT_SECRET=``. Unwrap
    before the emptiness test.
    """
    if value is None:
        return True
    return not value.get_secret_value().strip()


def _url_origin(url: str) -> str:
    """scheme://host[:port] of a URL string, lower-cased (origin identity)."""
    parts = urlparse(url)
    return f"{parts.scheme.lower()}://{parts.netloc.lower()}"


def _validate_redirect_base_shape(value: str) -> None:
    """§6.1 EXTERNAL_REDIRECT_BASE shape: scheme+host[:port] only, no path.

    The tier-1 base mints ``<base>/api/auth/callback``; a path component
    would silently double-prefix. Raised as ValueError so it surfaces in
    the same ValidationError lane as the other matrix rows.
    """
    parts = urlparse(value)
    if not parts.scheme or not parts.netloc:
        raise ValueError(
            f"auth.external_redirect_base must be a parseable URL with "
            f"scheme+host[:port] (got {value!r})"
        )
    if parts.path not in ("", "/") or parts.query or parts.fragment:
        raise ValueError(
            f"auth.external_redirect_base must be scheme+host[:port] only "
            f"— no path/query/fragment (got {value!r})"
        )


# §6.3 row 5b (CWE-942 follow-up): wildcard-every-origin entries are as
# dangerous as the wildcard they replace while the daemon CORS mount keeps
# allow_credentials=true. The helper is pure (no pydantic/IO) so it can be
# unit-tested directly; the validator calls it with allow_credentials=True.
def _wildcard_any_origin_entries(
    origins: list[str], allow_credentials: bool
) -> list[str]:
    """Return the entries that are wildcard-every-origin patterns.

    Wildcard predicate (EXACT): an origin entry that, treating ``*`` as a
    glob, matches EVERY origin. After case/whitespace normalization the
    entry is a wildcard-every-origin pattern when its HOSTNAME — extracted
    by stripping the scheme (everything up to and including ``://`` when
    present), userinfo (everything up to and including the last ``@`` before
    the host), port (a trailing ``:digits`` or ``:`` suffix), path, query
    and fragment — consists ONLY of ``*`` and ``.`` characters and contains
    at least one ``*``. At minimum this covers ``*``, ``http://*``,
    ``https://*``, ``*.*``; the obvious variants ``*://*``,
    ``https://*.*`` and ``http*://*`` are covered too, as well as shapes
    that carry a port/path/userinfo such as ``https://*:443``,
    ``*:8080``, ``https://*/path`` and ``https://*@*``. Scoped patterns
    such as ``https://*.example.com`` (host anchored to a domain suffix)
    do NOT match every origin → NOT returned. Explicit origins such as
    ``https://ensemble.example.com`` → NOT returned.

    The scheme component never narrows the refusal: an attacker controls
    the scheme of their own page, so any scheme over a fully-unconstrained
    host (``ftp://*`` included) is returned. Returns ``[]`` when
    ``allow_credentials`` is false.
    """
    if not allow_credentials:
        return []
    refused: list[str] = []
    for entry in origins:
        # Normalize case + whitespace (strip outer + collapse internal).
        normalized = re.sub(r"\s+", "", str(entry)).lower()
        # Strip scheme.
        if "://" in normalized:
            _scheme, _sep, rest = normalized.partition("://")
        else:
            rest = normalized
        # Strip path / query / fragment.
        for sep in ("/", "?", "#"):
            if sep in rest:
                rest = rest.split(sep, 1)[0]
        # Strip userinfo (last '@' before the host).
        if "@" in rest:
            rest = rest.rsplit("@", 1)[-1]
        # Strip port (trailing ':digits' or ':').
        if ":" in rest:
            host_part, _sep, port = rest.rpartition(":")
            if port == "" or port.isdigit():
                rest = host_part
        host = rest
        # host must be non-empty, consist only of '*' and '.', and contain
        # at least one '*'.
        if host and set(host) <= set("*.") and "*" in host:
            refused.append(str(entry))
    return refused


# §6.3 row 12 — the bootstrap-token refusal is NOT a boot refusal (the
# token is "recommended", not required); it is the helpful message the
# first-admin-mint CLI lane emits when the env var is unset (P2+ CLI
# consumes this constant — config stays valid without the token).
AUTH_BOOTSTRAP_TOKEN_REQUIRED_MESSAGE: str = (
    "set ENSEMBLE_AUTH_BOOTSTRAP_TOKEN to mint first admin token"
)


def _is_auth_config_validation_error(exc: ValidationError) -> bool:
    """True when a ValidationError originated in the auth config section.

    Matches both shapes the boot path can produce: a direct
    ``AuthConfig`` construction failure (``title == "AuthConfig"``) and a
    root ``Config`` failure on the nested ``auth`` field
    (``loc[:1] == ("auth",)``).
    """
    if exc.title == "AuthConfig":
        return True
    errors = exc.errors()
    return bool(errors) and len(errors[0].get("loc", ())) >= 1 and errors[0]["loc"][0] == "auth"


def _format_auth_env_var_error_lines(exc: ValidationError) -> list[str]:
    """Format an auth-section ValidationError into operator-readable lines.

    Every line names the offending ``ENSEMBLE_AUTH_*`` env var exactly —
    the exit-78 preflight logs one line per refusal (phase1-plan T1.3).
    Model-level matrix messages already embed the env-var names (see
    ``_validate_combinations`` rows 1-3); field-level errors get the env
    name appended from the error location.
    """
    lines: list[str] = []
    for err in exc.errors():
        msg = str(err.get("msg", "")).removeprefix("Value error, ")
        loc = err.get("loc", ())
        # Root-Config shape: loc starts with ("auth", ...) — strip the
        # section prefix so the field name is what remains.
        field_loc = loc[1:] if (loc and loc[0] == "auth") else loc
        if field_loc:
            field_name = str(field_loc[0])
            env_var = f"ENSEMBLE_AUTH_{field_name.upper()}"
            lines.append(f"auth.{field_name}: {msg} (env var {env_var})")
        else:
            # Model-level validator message (rows 1-3 et al.) — already
            # carries the env-var names.
            lines.append(msg)
    return lines


def auth_config_boot_refusals(config: "Config | None" = None) -> list[str]:
    """Enumerate operator-actionable auth-config boot refusals.

    The SINGLE authority for the exit-78 lane (phase1-plan T1.3 + §6
    risk 3 — P2+ callers invoke THIS helper; there is no second exit
    site). Static validation only: yaml/env reads, zero network I/O.

    Two lanes, one return shape (a list of operator-readable refusal
    lines, each naming the offending env var):

    * The config-load lane: a misconfigured auth section raises
      ``ValidationError`` during :func:`load_config` (D1.5 config-load
      fast-fail). This helper catches the auth-section error,
      formats it via :func:`_format_auth_env_var_error_lines`, and
      returns the lines. Non-auth validation errors RE-RAISE — this
      lane must never swallow or re-frame unrelated config breakage.
    * The cross-section lane: rows that need the daemon bind identity
      (row 10, and row 8's positive case) run on the loaded config —
      they cannot live inside :meth:`AuthConfig._validate_combinations`
      because the bind host/port belong to ``config.daemon``, not the
      section. When the bind host is a wildcard (0.0.0.0 / ::) the
      daemon has no static self-origin to compare against, so the
      operator override IS the origin declaration and the check is
      skipped (the documented reverse-proxy wire-up — technical-analysis
      §Operator-facing wire-up — sets a public hostname over a wildcard
      bind; runtime enforcement stays with the P3 resolver/D6).

    OFF state (enabled=false): returns ``[]`` — silently, no log lines
    (G1.3 OFF-state silence) — WITH ONE EXCEPTION (R3, 2026-10-11 merge
    gate): ``vscode_protected=true ∧ enabled=false`` is refused even in
    the OFF state. The flag claims bearer protection for /vscode, but
    with auth disabled the OAuth2 middleware never constructs
    (``create_app`` skips it) while ``api.py`` sizes the proxy's
    loopback peer gate as ``not vscode_protected`` — i.e. the
    protective-sounding flag would DISABLE the only gate on /vscode and
    open it to remote peers with nothing behind it. The refusal names
    both env vars; each var alone (either flag value with a consistent
    auth state) never refuses.
    """
    if config is None:
        try:
            config = load_config()
        except ValidationError as exc:
            if not _is_auth_config_validation_error(exc):
                raise
            return _format_auth_env_var_error_lines(exc)
    section = config.auth
    # R3 (2026-10-11 merge gate): cross-field refusal — evaluated BEFORE
    # the OFF-state silence, because the dangerous combination is
    # precisely ``enabled=false``. Reuses THIS helper (the single
    # exit-78 lane); there is no second exit site.
    if section.vscode_protected and not section.enabled:
        return [
            "auth.vscode_protected=true requires auth.enabled=true: with "
            "auth disabled the OAuth2 middleware does not exist and the "
            "/vscode loopback peer gate would be disabled with nothing "
            "behind it (remote-open under a protective-sounding flag). "
            "Set ENSEMBLE_AUTH_ENABLED=true (and its required pair "
            "ENSEMBLE_AUTH_VSCODE_PROTECTED=true), or clear "
            "ENSEMBLE_AUTH_VSCODE_PROTECTED."
        ]
    if not section.enabled:
        return []
    refusals: list[str] = []
    # Row 10: the operator override cannot redirect to a foreign origin
    # — it must point at the daemon itself (loopback-trust model, §6.3).
    if section.external_redirect_base is not None:
        bind_host = (config.daemon.host or "").strip()
        wildcard_bind = bind_host in ("", "0.0.0.0", "::")
        if not wildcard_bind:
            bind_origin = _url_origin(f"http://{bind_host}:{config.daemon.port}")
            base_origin = _url_origin(section.external_redirect_base)
            if base_origin != bind_origin:
                refusals.append(
                    "auth.external_redirect_base must be same-origin as the "
                    f"daemon bind host (external_redirect_base origin "
                    f"{base_origin} != bind origin {bind_origin})"
                )
    return refusals


class EmbeddingConfig(BaseSettings):
    """Shared embedding configuration for all subsystems (skills, blueprints, future).

    Subclasses set their own ``env_prefix`` (e.g. ``SKILL_EVOLUTION_``) and may
    override individual field defaults. The ``_shared_embedding_fallback``
    validator applies the shared ``EMBEDDING_*`` environment variables as a
    fallback when no prefix-specific env var was set and the field still equals
    its base default (``None`` for optional fields, ``1536`` for
    ``embedding_dimensions``).

    Precedence (highest → lowest):

    1. ``{SUBSYSTEM_PREFIX}_EMBEDDING_*`` env var
       (e.g. ``SKILL_EVOLUTION_EMBEDDING_MODEL``)
    2. Shared ``EMBEDDING_*`` env var
    3. Field default

    Subclass non-None defaults (e.g. ``SkillEvolutionConfig.embedding_model =
    "text-embedding-3-small"``) are preserved — the operator who wants the
    shared value must set the prefix-specific var. Rationale: a subclass that
    picks a concrete default is asserting a deliberate choice; silently
    shadowing it with ``EMBEDDING_*`` would be surprising.
    """

    embedding_model: str | None = Field(
        default=None,
        description=(
            "Embedding model name. Subclasses may override the default "
            "(e.g. SkillEvolutionConfig uses 'text-embedding-3-small')."
        ),
    )
    embedding_dimensions: int = Field(
        default=1536,
        description=(
            "Embedding vector dimensions. OpenAI text-embedding-3-* uses 1536; "
            "older models (text-embedding-ada-002) also 1536."
        ),
    )
    embedding_base_url: str | None = Field(
        default=None,
        description=(
            "Override the embeddings API base URL. When unset, embedding calls "
            "fall back to LLMConfig.base_url."
        ),
    )
    embedding_api_key: str | None = Field(
        default=None,
        description=(
            "Override the embeddings API key. When unset, embedding calls "
            "fall back to LLMConfig.api_key."
        ),
    )

    @model_validator(mode="before")
    @classmethod
    def _shared_embedding_fallback(cls, values: Any) -> Any:
        """Apply shared ``EMBEDDING_*`` env vars as fallback.

        Runs after pydantic-settings has merged prefix-specific env vars and
        field defaults into ``values``. We inject the shared ``EMBEDDING_*``
        env var only when the field still matches its BASE default:

        * ``None`` for optional fields (``embedding_model``,
          ``embedding_base_url``, ``embedding_api_key``)
        * ``1536`` for ``embedding_dimensions`` (never ``None``)

        See class docstring for the full precedence rules and rationale.

        NOTE on pydantic-settings behavior: when the subclass sets its own
        ``env_prefix`` (e.g. ``SKILL_EVOLUTION_``), pydantic-settings does
        NOT look up unprefixed ``EMBEDDING_*`` env vars. So ``values`` may
        arrive here as an empty dict — the subclass default has not been
        merged yet. We therefore must consult the SUBCLASS's own field
        defaults (``cls.model_fields[field].default``) to decide whether
        the shared fallback should apply.
        """
        if not isinstance(values, dict):
            return values

        # Resolve the EFFECTIVE default for each field on the current class
        # (which may be a subclass that re-declared the field with a non-None
        # default). Pydantic-settings doesn't merge subclass defaults into
        # ``values`` before this validator runs, so we must read them
        # ourselves.
        effective_defaults = {
            name: cls.model_fields[name].default
            for name in ("embedding_model", "embedding_dimensions",
                         "embedding_base_url", "embedding_api_key")
            if name in cls.model_fields
        }

        # Optional fields: fallback only when the field is absent from
        # ``values`` AND the subclass default is None. This preserves
        # subclass non-None defaults like
        # ``SkillEvolutionConfig.embedding_model = "text-embedding-3-small"``
        # while still resolving shared ``EMBEDDING_*`` for subclasses (like
        # ``BlueprintConfig``) that default to None.
        for field_key, env_key in (
            ("embedding_model", "EMBEDDING_MODEL"),
            ("embedding_base_url", "EMBEDDING_BASE_URL"),
            ("embedding_api_key", "EMBEDDING_API_KEY"),
        ):
            if field_key in values:
                # Prefix-specific env var already populated this field;
                # it wins over the shared fallback.
                continue
            if effective_defaults.get(field_key) is not None:
                # Subclass has a non-None default — respect it; the operator
                # who wants the shared value must set the prefix-specific
                # var explicitly.
                continue
            shared = os.environ.get(env_key)
            if shared:
                values[field_key] = shared

        # embedding_dimensions defaults to 1536 (int, never None) — fallback
        # when value is still the default AND the subclass hasn't overridden
        # it. Malformed env vars are silently ignored (the field default
        # stands).
        if "embedding_dimensions" not in values:
            if effective_defaults.get("embedding_dimensions") == 1536:
                shared = os.environ.get("EMBEDDING_DIMENSIONS")
                if shared:
                    try:
                        values["embedding_dimensions"] = int(shared)
                    except ValueError:
                        pass

        return values


class ProjectSkillSourceConfig(BaseSettings):
    """File-backed project skill source (project-skill-loader Phase 4).

    Two knobs, both BOOT-TIME only (restart-required — no hot switch in
    v1; the services are constructed once during manager init):

    * ``ENSEMBLE_PROJECT_SKILL_SOURCE_ENABLED`` — the kill-switch.
      Default **ON** per the corrected two-class rule (architect A18 +
      leader ruling, 2026-10-31): the house kill-switch family is MIXED
      — evolution lane default-OFF (``SkillEvolutionConfig.evolution_lane_enabled``,
      incident-driven), notify-user ON (``NotifyUserConfig.enabled``),
      hard-reboot boot-pass ON (``message_queue_boot_recovery.py``) —
      and the governing rule is **ON for zero-user-action read/serve
      surfaces, OFF for agent-authored mutation lanes**. The file source
      is a read/serve surface (search/list/view read repo files the
      daemon already owns; create/fix stay DB-gated), so it lands in
      the ON class. Projects without an ``.agents/*/skills/`` canon
      contribute nothing (inert-absent).
    * ``ENSEMBLE_PROJECT_SKILL_SOURCE_EXTRA_ROOTS`` — comma-separated
      ABSOLUTE roots (dev/testing only, default empty). Every entry is
      still bound through the W-5 resolver rule (a root is accepted
      only when it binds to the caller's resolved project; non-binding
      entries are ignored with a WARNING — fail-closed), so this can
      never widen scope, only surface a second canon directory for the
      SAME project (e.g. a dev worktree root). Documented
      non-production: operators should not point this at foreign trees.
    """

    model_config = SettingsConfigDict(env_prefix="ENSEMBLE_PROJECT_SKILL_SOURCE_")

    enabled: bool = Field(
        default=True,
        description=(
            "Kill-switch for the file-backed project skill source "
            "(boot-time only, restart-required). Default ON (A18 "
            "two-class rule: read/serve surface). OFF ⇒ "
            "file_source=None on every service (byte-identical "
            "search/list/view results) and zero `pf-` rows in any "
            "skill table. Env: ENSEMBLE_PROJECT_SKILL_SOURCE_ENABLED."
        ),
    )
    # The NoDecode annotation prevents pydantic-settings from
    # auto-JSON-decoding the env string; the validator below parses
    # comma-separated (or JSON-list) values — the shared house CSV
    # idiom (see LLMConfig.reasoning_echo_disabled_models).
    extra_roots: Annotated[list[str], NoDecode] = Field(
        default_factory=list,
        description=(
            "Comma-separated ABSOLUTE extra canon roots (dev/testing "
            "only; default empty). Each entry is W-5-bound to the "
            "caller's resolved project at resolve time — non-binding "
            "entries are ignored with a WARNING (fail-closed). "
            "Env: ENSEMBLE_PROJECT_SKILL_SOURCE_EXTRA_ROOTS."
        ),
    )

    @field_validator("extra_roots", mode="before")
    @classmethod
    def _parse_extra_roots(cls, value: Any) -> Any:
        """Parse the CSV/JSON env form into ``list[str]``.

        Delegates to ``_parse_csv_or_json_list`` for the shared parsing
        logic. The ``NoDecode`` annotation prevents pydantic-settings
        from JSON-decoding the raw env string before the validator
        sees it.
        """
        return _parse_csv_or_json_list(value)


class SkillEvolutionConfig(EmbeddingConfig):
    """Configuration for the skill evolution system."""

    model_config = SettingsConfigDict(env_prefix="SKILL_EVOLUTION_")

    # Embedding fields are inherited from EmbeddingConfig. The
    # ``embedding_model`` default is re-declared here to preserve the
    # existing string default + non-optional type (the test at
    # tests/test_skill_evolution_config.py:35 pins this to
    # "text-embedding-3-small"). ``embedding_dimensions``,
    # ``embedding_base_url``, and ``embedding_api_key`` use the base
    # defaults (1536, None, None) — unchanged from the pre-refactor
    # behavior.
    embedding_model: str = Field(default="text-embedding-3-small")

    # Evolution models
    evolution_model: str | None = Field(default=None)  # Falls back to main model
    analysis_model: str | None = Field(default=None)  # Cheap model for Tier 2

    # Stage-3 skill-search LLM selector model (``SkillSearchService._llm_select``).
    # LITERAL default "quick" — deliberately NOT the None→llm.model fallback
    # pattern used by ``evolution_model`` / ``analysis_model`` above: an
    # unconfigured selector must resolve to the cheap "quick" tier, never
    # silently ride the main OPENAI_MODEL.
    selector_model: str = Field(default="quick")

    # Injection
    max_inject_skills: int = Field(default=2)
    min_score_full_inject: float = Field(default=0.7)
    min_score_low_match: float = Field(default=0.3)
    bm25_top_k: int = Field(default=10)
    llm_select_top_k: int = Field(default=5)

    # Triggers
    default_task_count_threshold: int = Field(default=20)
    default_daily_scan_hour: int = Field(default=3)  # 3 AM

    # Phase 4: how often the ``skill_metric_scan`` maintenance job
    # runs (hours). Defaults to daily (24h). The actual run-time gate
    # lives in ``MaintenanceService._is_idle`` so the scan waits
    # until the system has no in-flight work.
    metric_scan_interval_hours: float = Field(default=24.0)

    # A/B testing
    ab_sample_size: int = Field(default=20)  # Changed from 10 (D15 — silent upgrade)
    ab_min_difference: float = Field(default=0.15)  # Loser must be at least 15% worse
    max_extensions: int = Field(default=3)

    # ── D2/C2 (2026-11-17): stalled-pair inactivity timeout ──────────
    # A pair with ``comparisons == 0`` (zero genuine injections — the
    # counter bumps ONLY on real variant routing) older than this many
    # days is STALLED: it can never reach ``ab_sample_size`` and never
    # self-resolves (``check_ab_test_resolution`` returns
    # ``needs_more_data`` before the extension bump). The sanctioned
    # resolver (E-6 rule) may close such pairs; the age gate is the
    # TRIGGER condition only — winner selection is by GENERATION
    # NUMBER, never timestamps (user ruling E-6, 2026-11-17).
    ab_stall_timeout_days: float = Field(default=7.0)

    # ── Multi-metric composite scoring (Milestone 2 Phase 3) ──
    # Weights for the 5-metric composite A/B winner score.
    # All weights should sum to 1.0.
    ab_weight_completion: float = Field(default=0.35)
    ab_weight_applied: float = Field(default=0.20)
    ab_weight_efficiency: float = Field(default=0.20)
    ab_weight_fallback: float = Field(default=0.15)
    ab_weight_speed: float = Field(default=0.10)

    # Capture
    capture_min_iterations: int = Field(default=5)
    capture_min_duration_seconds: int = Field(default=60)

    # ── Evolution-lane gate (2026-10-22 confinement fix) ──────────
    # Tier-3 mutation admission (FIX/DERIVED/CAPTURED via
    # SkillJobDispatcher.enqueue_evolution). DEFAULT OFF: the
    # 2026-10-21 incident showed this lane admitting agent-authored
    # fix directions straight into an executor, with no switch, no
    # dedup, and no cooldown. Opting in is a deliberate operator act.
    #
    # ADMISSION vs EXECUTION semantics (both governed by this switch):
    #   * ADMISSION — ``SkillJobDispatcher.enqueue_evolution`` refuses
    #     NEW Tier-3 jobs while the lane is off (returns ``None``;
    #     the ``skill_fix`` tool and POST /api/skills/{id}/fix report
    #     the refusal instead of pretending a job exists).
    #   * EXECUTION — the job processor refuses to EXECUTE a queued
    #     ``skill_evolution`` row while the lane is off (rows admitted
    #     before the lane was turned off are failed loudly, never
    #     silently executed). Scope: skill_evolution rows only.
    #   * The inline ``skill_evolve`` tool path (a keeper instance
    #     already running) is NOT covered by this switch — disclosed
    #     residual, tracked for the master skill-system switch.
    #
    # The RUNTIME gate resolves PER-CALL: the dedicated
    # ``ENSEMBLE_SKILL_EVOLUTION_ENABLED`` env is the CANONICAL switch
    # and WINS whenever set; when unset/empty, THIS field is the
    # default the dispatcher was constructed with. The env accepts
    # EXACTLY the same tokens as the capture switch (1/true/yes/on vs
    # 0/false/no/off); an invalid value raises at first use and logs an
    # ERROR at load time.
    #
    # ALIAS SURFACE (review iteration 3 — DISCLOSED, not eliminated):
    # pydantic's env_prefix ALSO exposes this field as
    # ``SKILL_EVOLUTION_EVOLUTION_LANE_ENABLED``. Elimination was
    # probed and is NOT mechanical: validation_alias pinning breaks the
    # by-name yaml/test/wiring surface, and populate_by_name=True
    # re-enables the field name for env lookup (the alias survives).
    # Both surfaces therefore exist, with a strict precedence: the
    # canonical var wins at every resolution (the resolver reads it
    # per-call BEFORE this field is ever consulted); the alias var can
    # only set the CONSTRUCTED DEFAULT, which is inert whenever the
    # canonical var is set. Setting the alias var alone DOES enable the
    # lane — that is the disclosed residual.
    evolution_lane_enabled: bool = Field(
        default=False,
        description=(
            "Tier-3 skill-evolution lane (default OFF — incident "
            "2026-10-21). Governs BOTH admission (no new "
            "skill_evolution jobs) and queued-execution (queued "
            "skill_evolution rows are TERMINALLY refused by the job "
            "processor — admission_state='done', "
            "terminal_reason='lane_disabled' — never silently "
            "executed, never left blocking the queue head). TWO env "
            "surfaces exist (disclosed): the CANONICAL "
            "ENSEMBLE_SKILL_EVOLUTION_ENABLED (wins at every "
            "resolution) and the pydantic-prefix alias "
            "SKILL_EVOLUTION_EVOLUTION_LANE_ENABLED (sets the "
            "constructed default only; inert when the canonical var "
            "is set)."
        ),
    )
    # Minimum seconds between ACCEPTED FIX admissions for the same
    # (project_id, skill_id). Refusals inside the window return None
    # from the dispatcher (no job). RAM-only rate limiter; the DB-side
    # idempotency_key dedup covers the non-terminal window.
    fix_cooldown_seconds: int = Field(
        default=1800,
        description=(
            "Min seconds between FIX admissions for the same "
            "(project, skill); 0 disables the cooldown (not "
            "recommended — the 2026-10-21 burst re-FIXed one skill "
            "3x in 38 minutes)."
        ),
    )
    # ── Durable re-fix burst cap (2026-11-09 — phase1-plan §9 E1) ──
    # The RAM cooldown above DRAINS ON RESTART and a sliding window
    # still permits a slow trickle (one admission per 30 min, forever).
    # This cap is the durable backstop: it counts COMMITTED
    # ``skill_evolution`` FIX admissions for the SAME SKILL within
    # ``fix_burst_window_seconds`` and refuses the next one
    # ("refused: burst cap" + an anomaly row). The count is keyed on
    # the SKILL IDENTITY in the job metadata — NOT on the
    # ``idempotency_key`` (a re-admission is suffixed with ``#<uuid8>``,
    # so a job-keyed count could never trip).
    #
    # The knobs live HERE (the config surface) rather than as new
    # ``ENSEMBLE_*`` env flags — the house rule is "no new ENSEMBLE_*
    # flags without owner authorization". As with every field of this
    # config, pydantic's ``env_prefix`` ALSO exposes them as
    # ``SKILL_EVOLUTION_FIX_BURST_CAP`` /
    # ``SKILL_EVOLUTION_FIX_BURST_WINDOW_SECONDS``; those aliases set
    # the CONSTRUCTED DEFAULT only.
    fix_burst_cap: int = Field(
        default=3,
        ge=0,
        description=(
            "Max FIX admissions per skill within "
            "fix_burst_window_seconds. The next admission inside the "
            "window is refused ('refused: burst cap') with an anomaly "
            "row; 0 disables the cap. Default 3 per 24h — the "
            "2026-10-21 burst re-FIXed one skill 3x in 37 minutes. "
            "MUST be >= 0: a NEGATIVE value is rejected at load rather "
            "than silently clamped to 0 (which would DISARM the cap)."
        ),
    )
    fix_burst_window_seconds: int = Field(
        default=86400,
        ge=1,
        description=(
            "Window (seconds) for the durable FIX burst cap. Default "
            "86400 (24h) — the Phase-2 observation window. MUST be >= 1: "
            "a zero/negative window is rejected at load rather than "
            "silently disarming the cap."
        ),
    )


class LoopBreakerConfig(BaseSettings):
    """Configuration for the general hallucination loop breaker.

    The loop breaker detects consecutive identical tool-call patterns (any
    tool, parallel-aware) and triggers a repair cycle that removes the
    repetitive messages and re-injects a fresh summary. Detection runs in
    ``agent_node`` before the LLM call; repair is wired in Phase 3.

    State storage is RAM-only (``InstanceManager._loop_breaker_state``)
    following the existing ``_gii_throttle`` pattern — see
    ``.agents/shared/planning/general-hallucination-fix/decisions.md`` D4.
    """

    model_config = SettingsConfigDict(env_prefix="LOOP_BREAKER_")

    enabled: bool = Field(default=True, description="Enable general hallucination loop breaker")
    threshold: int = Field(default=3, description="Consecutive identical tool calls required to trigger detection")
    max_repairs: int = Field(default=3, description="Maximum repair attempts per instance before giving up")
    summarization_timeout_seconds: int = Field(default=120, description="Timeout for the repair LLM summarization call")
    excluded_tools: list[str] = Field(default_factory=list, description="Tool names to skip during detection (e.g. legitimately polled resources)")


class ReportRepairConfig(BaseSettings):
    """Configuration for unhappy-path report repair.

    When a child instance's last assistant message is much shorter than
    its earlier messages, the LLM repair node re-composed the report from
    the last 3 assistant messages. If the LLM fails or times out, the 3
    messages are combined into one report.

    The factor-5 size ratio threshold (default) is an accuracy guard
    to prevent false positives on legitimately-concise reports —
    an earlier message must be at least 5× the last message's word
    count before repair is triggered. Was 2.0 prior to 2026-08-11; a
    prod incident (governor 36-word final message after a 143-word
    prior turn) showed that factor 2 fired on intentional short
    reports. Factor 5 absorbs intentional concision while still
    catching mid-sentence truncation.
    """

    model_config = SettingsConfigDict(env_prefix="REPORT_REPAIR_", populate_by_name=True)

    enabled: bool = Field(default=True, description="Enable unhappy-path report repair")
    # Factor-5 accuracy guard (was 2.0 pre-2026-08-11). Intentional short
    # reports (e.g., governor's 36-word final message after a 143-word
    # prior turn) are NOT repaired — only mid-sentence truncation is.
    size_ratio_threshold: float = Field(default=5.0, ge=1.0, description="Word-count ratio (earlier/last) that triggers repair")
    # Agent IDs whose reports are NEVER repaired (and never carry the (c)
    # sanity marker). The default DERIVES from the shared constant
    # ``daemon.constants.REPORT_REPAIR_EXCLUDED_AGENTS`` (NR-2 lift,
    # C2-D2.15 LOCKED) — one source of truth; text-only-by-design agents
    # (wanderer, explorer, watcher) belong there, documented at the
    # constant. Override via the REPORT_REPAIR_EXCLUDED_AGENTS env var
    # (comma-separated, REPLACES the set — add or remove IDs, e.g. drop
    # ``watcher``). NR-2 fix note: the env name was previously dead —
    # ``env_prefix`` + the field name resolved to
    # ``REPORT_REPAIR_REPAIR_EXCLUDED_AGENTS`` (silently ignored), and
    # ``set[str]`` env parsing was JSON-only (comma strings crashed).
    # ``NoDecode`` + the ``_parse_repair_excluded_agents`` validator +
    # ``validation_alias`` make the documented name work; empty string →
    # empty set (explicit "no exclusions", mirroring
    # ``reasoning_echo_disabled_models``).
    repair_excluded_agents: Annotated[set[str], NoDecode] = Field(
        default_factory=lambda: set(REPORT_REPAIR_EXCLUDED_AGENTS),
        validation_alias=AliasChoices(
            "REPORT_REPAIR_EXCLUDED_AGENTS", "repair_excluded_agents"
        ),
        description="Agent IDs whose reports are never repaired (text-only-by-design agents naturally produce short zero-tool reports)",
    )

    @field_validator("repair_excluded_agents", mode="before")
    @classmethod
    def _parse_repair_excluded_agents(cls, value: Any) -> Any:
        """Accept comma-separated strings (and JSON arrays) from env / YAML.

        Delegates to ``_parse_csv_or_json_list`` for the shared parsing
        logic; the ``NoDecode`` annotation prevents pydantic-settings from
        auto-JSON-decoding env values, so we handle both forms here:
          - ``"gamma,delta"`` → ``{"gamma", "delta"}``
          - ``'["gamma"]'`` → ``{"gamma"}``
          - ``{"gamma"}`` / ``["gamma"]`` → passthrough → set
          - ``""`` or whitespace → empty set (explicit "no exclusions")

        Env format example::

            REPORT_REPAIR_EXCLUDED_AGENTS="wanderer,explorer"
        """
        if isinstance(value, (set, frozenset)):
            return set(value)
        parsed = _parse_csv_or_json_list(value)
        if isinstance(parsed, list):
            return set(parsed)
        return parsed

    # W2: tighter default timeout (30s instead of 120s) — repair should be
    # fast; on timeout we fall back to combine. 120s is excessive given the
    # prompt is bounded to recent messages.
    timeout_seconds: int = Field(default=30, description="Timeout for the repair LLM call")
    # S2: validator — must be >=1 message.
    lookback_messages: int = Field(default=5, ge=1, description="Number of recent assistant messages to pass to LLM repair")


class ReportIntegrityConfig(BaseSettings):
    """Report-integrity gate configuration (wc-wake-report-integrity).

    Hosts the (b) terminal-child-aware waiting guard's kill-switch
    (``WC_REPORT_INTEGRITY_B_TERMINAL_WAITING_GUARD_ENABLED`` — the
    name is single-homed in ``daemon/constants.py``; the derived env
    binding below MUST equal it, pinned by
    ``tests/unit/services/test_b_kill_switch_registry.py``).

    Flip semantics (D2.5-FLIP default promotion LANDED 2026-10-31;
    the pre-committed operator flip was executed — no auto-flip
    exists anywhere, the default simply ships ON now):

    * **ON (default, ship state since 2026-10-31)** — enforcement:
      when the same-tx evaluation finds a declared-waiting violation
      at a parent-COMPLETED stamp, ONE adjudication notice is
      injected to the parent via the durable enqueue path
      (``system:report-integrity-guard``). It NEVER blocks completion
      (C2-D2.6 fail-OPEN) and never touches the stamp transaction.
    * **OFF (kill switch: set env ``=0``)** — log-only mode: the
      stage-ii ``[ReportIntegrityGuard]`` WARNING still fires at the
      completion-stamp sites; NO notice is ever injected. Setting
      ``=0`` is the revert path — NEVER blanking the env.
    * **Restart required** — the resolver reads + caches the env once
      at boot; flipping mid-flight has no effect until restart.
      Token/blank semantics (AUTHORITATIVE home — ``daemon/constants.py``
      and the guard-module comment point here): truthy
      ``1``/``true``/``yes``/``on``; falsy ``0``/``false``/``no``/
      ``off``; unset → ON; set-but-blank/unknown FAILS BOOT at config
      validation (this pydantic bool binding rejects it —
      ValidationError); blank ≡ unset only for config-less readers
      (the resolver's warn-once→ON fallback — tests/harnesses).

    The reserved candidate-(a) kill-switch name (see
    ``daemon/constants.py``, the ``WC_REPORT_INTEGRITY_A_*`` constant)
    deliberately has NO field here — reserved-unused per
    C2-D2.2/D2.3 LOCKED (and its literal must not appear in this
    module — pinned by the B.S.8 registry test).
    """

    model_config = SettingsConfigDict(env_prefix="WC_REPORT_INTEGRITY_")

    # Dual-read mirror of the ``LIMITS_GOVERNOR_RECURSION_GUARD_ENABLED``
    # precedent (config.py:~484 ``LimitsConfig.governor_recursion_guard_enabled``):
    # this Pydantic field is the declarative binding (env + optional YAML
    # override surface) while the runtime gate
    # (``daemon/services/report_integrity_guard.is_report_integrity_b_enforcement_active``)
    # reads the env via the constants NAME and ANDs this field — an
    # explicit YAML ``false`` vetoes an unset/truthy env
    # (defense-in-depth); a YAML ``true`` never FORCES ON against an
    # explicit ``=0`` (the env still rules).
    b_terminal_waiting_guard_enabled: bool = Field(
        default=True,
        description=(
            "(b) terminal-child-aware waiting guard: ON (default since "
            "2026-10-31, D2.5-FLIP landed) = enforcement (adjudication "
            "notice injected to the parent at the completion stamp, "
            "never blocks); OFF (set env =0) = log-only (stage-ii "
            "[ReportIntegrityGuard] WARNING still fires). The =0 kill "
            "switch is retained. Restart required to flip."
        ),
    )


class ContextMessagesConfig(BaseSettings):
    """Context-message builder configuration (kv-ambient-awareness-fix C2).

    Hosts the DEFECT 3 kill-switch
    (``ENSEMBLE_KV_AMBIENT_SYSTEM_DEFAULT_ENABLED`` — the name is
    single-homed in ``daemon/constants.py``; the binding below uses
    that NAME constant so no literal env-name fork can appear —
    B.S.8 registry discipline, mirroring
    :class:`ReportIntegrityConfig` above).

    Shape A (decisions.md D5 RATIFIED): a daemon-config concern with
    an immediate same-class peer — ``ENSEMBLE_PROACTIVE_COMPACTION``
    (``CompactionConfig.proactive_enabled``) solves the same class of
    bug (silent ambient suppression; behavior-BUG fix default ON) and
    shares the empty-string-safe bool vocabulary
    (:data:`_PROACTIVE_TRUE_BOOLS` / :data:`_PROACTIVE_FALSE_BOOLS`).

    Polarity (decisions.md D8 RATIFIED): **default ON**; ``=0`` (or
    ``=false``/``=no``/``=off``) disables. The un-fixed behavior IS
    the bug — every default-project instance silently dropped ambient
    shared-meta-KV (phase3-plan Root Cause) — so ``=0`` restores the
    legacy suppression as the incident-revert path, not the default.

    Flip semantics: **restart-to-flip**. ``load_config`` resolves the
    effective bool once (env > yaml > default, via
    :func:`_resolve_kv_ambient_from_sources`), installs it into the
    module cache (:func:`_install_kv_ambient_system_default_enabled`)
    and emits the boot INFO line naming the resolved state; the
    runtime gate in ``daemon/services/context_messages.py`` reads the
    cache via :func:`_resolve_kv_ambient_system_default_enabled`.
    Flipping the env mid-flight has no effect until restart.
    """

    model_config = SettingsConfigDict(env_prefix="CONTEXT_MESSAGES_")

    kv_ambient_system_default_enabled: bool = Field(
        default=True,
        validation_alias=AliasChoices(
            "kv_ambient_system_default_enabled",
            ENSEMBLE_KV_AMBIENT_SYSTEM_DEFAULT_ENABLED,
        ),
        description=(
            "Surface ambient shared-meta-KV on the system-default "
            "project path (standalone [SYSTEM CONTEXT: Shared Meta KV] "
            "block when the tree-root partition has rows). Default ON. "
            "Env: ENSEMBLE_KV_AMBIENT_SYSTEM_DEFAULT_ENABLED (0/false/"
            "no/off disables — restores the legacy skip-the-DB-read "
            "suppression). Restart required to flip."
        ),
    )

    @field_validator("kv_ambient_system_default_enabled", mode="before")
    @classmethod
    def _parse_kv_ambient_system_default_enabled(cls, value: Any) -> Any:
        """Permissive bool parser (mirror of
        ``CompactionConfig._parse_proactive_enabled``).

        Bare ``KEY=`` lines in ``.env`` reach pydantic as the empty
        string; empty / whitespace-only values normalize to the
        documented ``True`` default DIRECTLY (in a ``mode="before"``
        validator ``None`` is an EXPLICIT value and would raise
        ``bool_type`` — boot crash). ``0``/``false``/``no``/``off``
        (any case) → False; ``1``/``true``/``yes``/``on`` → True;
        non-empty unrecognized strings pass through (pydantic raises a
        clear type error so a typo is caught at startup). The
        spellings live in the shared module-level
        :data:`_PROACTIVE_TRUE_BOOLS` / :data:`_PROACTIVE_FALSE_BOOLS`
        vocabularies so this validator cannot drift from
        :func:`_resolve_kv_ambient_from_sources` (Risk 7).
        """
        if value is None or (isinstance(value, str) and not value.strip()):
            return True
        if isinstance(value, str):
            v = value.strip().lower()
            if v in _PROACTIVE_FALSE_BOOLS:
                return False
            if v in _PROACTIVE_TRUE_BOOLS:
                return True
        return value


class CriticalNotesConfig(BaseModel):
    """Critical-notes tiered loading + maintenance knobs (Phase 1).

    Deliberately a PLAIN ``BaseModel`` — NOT ``BaseSettings`` — so the
    knob set has NO environment-variable binding of any kind. D4 (user
    ruling, 2026-09-15): the feature is always-on and tuned at the
    config layer ONLY; the ``ENSEMBLE_*`` env family is NOT extended
    (there is no kill-switch; rollback = redeploy the previous build).
    A ``BaseSettings`` subclass would mechanically mint
    ``CRITICAL_NOTES_*`` env names via ``env_prefix`` — an env layer in
    everything but spelling — so the stronger no-env-by-construction
    shape is used instead.

    Knobs (§4.7 as amended by leader ruling N3 — the v1 ``tiered`` knob
    is DROPPED entirely; always-on has no shape switch):

    Phase-1 consumers:
    * ``core_cap`` (8) — max pinned notes in the always-injected core
      tier; the 9th pin REJECTS with demotion candidates named.
    * ``reference_max`` (500) — tool-reject bound (authoritative) +
      injection-side truncation bound (defensive backstop only).
    * ``stale_days`` (90) — STALE marking + archive-candidate horizon
      in the list/housekeeping surface.

    Reserved Phase-2/3 fields — defaults ONLY, no consumer machinery
    ships in Phase 1: ``tail_cap``, ``section_char_cap``,
    ``fusion_bm25_weight``, ``fusion_vector_weight``,
    ``fusion_threshold``, ``floor_count``, ``query_max_chars``,
    ``mint_cap_per_read``.

    N7 (D4 compliance): the reserved Phase-3 knob ``llm_select`` gets
    NO ``ENSEMBLE_*`` env var — like every knob in this section it is
    config.yaml-only, and this class's plain-BaseModel shape makes an
    env binding structurally impossible.
    """

    core_cap: int = Field(
        default=8, ge=1,
        description="Max pinned notes in the always-injected core tier (reject-don't-evict beyond this).",
    )
    tail_cap: int = Field(
        default=6, ge=0,
        description="RESERVED Phase 2: max selected tail notes per first turn. No Phase-1 consumer.",
    )
    section_char_cap: int = Field(
        default=12000, ge=0,
        description="RESERVED Phase 2: hard char cap on the notes section of the injected block. No Phase-1 consumer.",
    )
    fusion_bm25_weight: float = Field(
        default=0.4, ge=0.0, le=1.0,
        description="RESERVED Phase 2: BM25 fusion weight (BlueprintMatcher parity). No Phase-1 consumer.",
    )
    fusion_vector_weight: float = Field(
        default=0.6, ge=0.0, le=1.0,
        description="RESERVED Phase 2: vector fusion weight. No Phase-1 consumer.",
    )
    fusion_threshold: float = Field(
        default=0.30, ge=0.0, le=1.0,
        description="RESERVED Phase 2: minimum fusion score for tail selection. No Phase-1 consumer.",
    )
    floor_count: int = Field(
        default=2, ge=0,
        description="RESERVED Phase 2: priority floor size when fusion under-selects. No Phase-1 consumer.",
    )
    reference_max: int = Field(
        default=500, ge=1,
        description="Tool-reject bound for reference (authoritative) + injection truncation bound (defensive).",
    )
    query_max_chars: int = Field(
        default=2000, ge=1,
        description="RESERVED Phase 2: query truncation for embed/BM25 input. No Phase-1 consumer.",
    )
    stale_days: int = Field(
        default=90, ge=1,
        description="Staleness horizon for STALE marks + archive-candidate proposals in list surfaces.",
    )
    mint_cap_per_read: int = Field(
        default=10, ge=0,
        description="RESERVED Phase 2: lazy embedding mint cap per first-turn read. No Phase-1 consumer.",
    )
    llm_select: bool = Field(
        default=False,
        description=(
            "RESERVED Phase 3 (C2 quick-LLM stage). Ships false and "
            "unimplemented. NO env var exists for this knob (D4)."
        ),
    )


class LongToolCallNudgeConfig(BaseSettings):
    """Configuration for the long-tool-call nudge scanner.

    Nested ``BaseSettings`` per the ``LoopBreakerConfig`` precedent
    (the modern house style for grouped infra-loop knobs). Env vars
    derive mechanically from ``env_prefix`` + field names:

    * ``LONG_TOOL_NUDGE_ENABLED`` (default ON) — kill-switch. When
      OFF: no scanner loop, no nudge delivery, and (phase 3) no
      ``set_instance_tunable`` writes. The wrapper's stamping and the
      per-completion ``[LongToolNudge] TOOL_COMPLETED`` log line
      CONTINUE by design — stamp/log presence ≠ delivery (SC9).
    * ``LONG_TOOL_NUDGE_INTERVAL_SECONDS`` (default 60, ge=1) —
      scanner tick cadence.
    * ``LONG_TOOL_NUDGE_DEFAULT_THRESHOLD_SECONDS`` (default 900,
      ge=1, le=1800) — per-child fallback when the
      ``long_tool_call_threshold_seconds`` metadata key is absent or
      invalid (read-side floor 60, AD-38).

    Canonical threshold precedence chain (AD-41): kill-switch →
    per-child metadata key → this env default → ``min(·, 1800)``
    clamp → strict ``>`` comparison in the scanner.
    """

    model_config = SettingsConfigDict(env_prefix="LONG_TOOL_NUDGE_")

    enabled: bool = Field(
        default=True,
        description="Enable the long-tool-call nudge scanner and delivery (kill-switch)",
    )
    # Empty-string convention (ladder-family precedent — mirrors
    # ``CompactionConfig._parse_proactive_enabled``). A bare
    # ``LONG_TOOL_NUDGE_ENABLED=`` line in .env reaches pydantic as the
    # empty string and would otherwise raise ``bool_parsing`` at boot
    # (kill-switch crash on a typo-free config). Empty / whitespace-only
    # → documented True default. ``"0"`` / ``"false"`` / ``"no"`` /
    # ``"off"`` → False; ``"1"`` / ``"true"`` / ``"yes"`` / ``"on"`` →
    # True; ANY other non-empty string still raises (fail-loud
    # contract preserved — 'maybe' / '2' / typos continue to crash
    # boot loud per the kill-switch convention).
    @field_validator("enabled", mode="before")
    @classmethod
    def _parse_long_tool_nudge_enabled(cls, value: Any) -> Any:
        if value is None or (isinstance(value, str) and not value.strip()):
            return True  # documented default ON (restart-pending activation)
        if isinstance(value, str):
            v = value.strip().lower()
            if v in _PROACTIVE_FALSE_BOOLS:
                return False
            if v in _PROACTIVE_TRUE_BOOLS:
                return True
            # Anything else passes through; pydantic raises with
            # a clear type error so a typo is caught at startup.
        return value

    interval_seconds: int = Field(
        default=60,
        ge=1,
        description="Seconds between long-tool-nudge scanner ticks",
    )
    default_threshold_seconds: int = Field(
        default=900,
        ge=1,
        description="Default per-child long-tool threshold in seconds (hard max 1800)",
    )

    @field_validator("default_threshold_seconds")
    @classmethod
    def _enforce_hard_max_from_canonical_home(cls, v: int) -> int:
        # Lazy import (validator-run time). The ``daemon.services``
        # package __init__ imports ``daemon.config`` at runtime
        # (job_retry_engine -> JobSystemConfig; context_messages ->
        # _resolve_kv_ambient_system_default_enabled), so a module-top
        # import here would partial-initialize config into a cycle.
        # By the time this validator runs (load_config),
        # ``daemon.config`` is fully initialized and the import
        # resolves cleanly. The constant object is STILL the
        # canonical one from ``daemon.services.long_tool_nudge``
        # (AD-30) — only the import mechanism is deferred.
        from daemon.services.long_tool_nudge import (
            HARD_MAX_THRESHOLD_SECONDS,
        )

        if v > HARD_MAX_THRESHOLD_SECONDS:
            raise ValueError(
                "default_threshold_seconds must be <= "
                f"{HARD_MAX_THRESHOLD_SECONDS} "
                f"(HARD_MAX_THRESHOLD_SECONDS); got {v}"
            )
        return v


class LanguageConfig(BaseSettings):
    """Language check configuration."""

    model_config = SettingsConfigDict(env_prefix="LANGUAGE_")

    check_enabled: bool = Field(
        default=False,
        description="Enable language check node — adds up to 3× LLM cost per turn when wrong language detected. Set to true to enable."
    )


class VSCodeConfig(BaseSettings):
    """Configuration for the VS Code Server editor integration."""

    model_config = SettingsConfigDict(env_prefix="VSCODE_")

    allow_remote: bool = Field(default=False)  # C1: default to localhost-only binding
    binary_path: str | None = Field(default=None)  # null = use PATH lookup (shutil.which)
    user_data_dir: str | None = Field(default=None)  # null = data/vscode-user-data
    extensions: list[str] = Field(default_factory=list)  # extensions to pre-install

    # fix-vscode-image-preview Step 1 — meta-CSP rewrite gate. When
    # ON (default), the proxy rewrites the strict meta-CSP inside the
    # webview HTML response so extension resources on the
    # ``vscode-remote+<port>.vscode-resource.vscode-cdn.net`` virtual
    # host (e.g. media-preview imagePreview.{css,js}, image bytes) are
    # permitted to load through the daemon's /vscode proxy. The
    # kill-switch ``ENSEMBLE_VSCODE_WEBVIEW_CSP_FIX`` overrides this
    # default at runtime; the env var is resolved EXPLICITLY in
    # ``load_config`` (init-kwarg-beats-env inversion trap class —
    # mirrors ``_resolve_kv_ambient_from_sources``). Restart-to-flip.
    # ``=0`` + restart restores the exact pre-fix blocking behavior
    # (incident-revert path). See ``daemon/routers/vscode_proxy.py``
    # for the rewrite seam and the resolver in this module
    # (``_resolve_vscode_webview_csp_fix_from_sources``) for the
    # precedence + empty-string contract.
    webview_csp_fix: bool = Field(default=True)


class BlueprintConfig(EmbeddingConfig):
    """Configuration for the Project Blueprint matching system.

    Defaults: bm25_weight (alpha) = 0.4, vector_weight (beta) = 0.6,
    match_threshold = 0.30, max_results = 5. Tuned in Phase 6.

    Embedding fields are inherited from :class:`EmbeddingConfig` and
    default to ``None`` / ``1536`` — matching the pre-refactor behavior.
    The ``_shared_embedding_fallback`` validator resolves shared
    ``EMBEDDING_*`` env vars when the prefix-specific ``BLUEPRINT_EMBEDDING_*``
    is unset.
    """

    model_config = SettingsConfigDict(env_prefix="BLUEPRINT_")

    bm25_weight: float = Field(default=0.4)
    vector_weight: float = Field(default=0.6)
    match_threshold: float = Field(default=0.30)
    max_results: int = Field(default=5)
    # G8: statuses eligible for matcher loading. The repository's
    # ``search_candidates`` uses a hardcoded ``"published"`` filter
    # for now; this option is reserved for future flexibility
    # (e.g. phased rollouts, ``"review"`` for human approval
    # checkpoints). Drafts are excluded by default.
    matchable_statuses: list[str] = Field(
        default_factory=lambda: ["published"],
        description="Blueprint statuses eligible for matching (G8). Drafts excluded by default.",
    )
    # C7 / Phase 3: gate for automated blueprint triggers (daily scan,
    # post-experience sidecars). Manual triggers always work. Default ON —
    # set BLUEPRINT_AUTO_REBUILD_ENABLED=false to disable.
    auto_rebuild_enabled: bool = Field(
        default=True,
        description="Gate for automated blueprint triggers (daily scan, "
                    "post-experience). Manual triggers always work. "
                    "Default ON — set BLUEPRINT_AUTO_REBUILD_ENABLED=false to disable.",
    )
    # Phase 4 / Doc Maintenance: opt-in gate for doc-maintainer workers.
    # Two flags compose the doc-maintenance trust ladder:
    #
    # * ``doc_maintenance_enabled`` — doc-maintainer workers WRITE docs/ and
    #   code comments at all. Off by default — operators must explicitly
    #   opt in to having a background agent touch project docs.
    # * ``doc_maintenance_commit_enabled`` — atomic build-validation +
    #   git-commit step runs after doc writes. Off by default — operators
    #   can dry-run the writes first and commit manually.
    #
    # Both default to False. Set BLUEPRINT_DOC_MAINTENANCE_ENABLED=true and
    # BLUEPRINT_DOC_MAINTENANCE_COMMIT_ENABLED=true to enable. The flags
    # compose: commit_enabled implies enabled.
    doc_maintenance_enabled: bool = Field(
        default=False,
        description="Opt-in gate for doc-maintenance writes. When false, "
                    "doc-maintainer workers are not dispatched. Default OFF — "
                    "set BLUEPRINT_DOC_MAINTENANCE_ENABLED=true to enable.",
    )
    doc_maintenance_commit_enabled: bool = Field(
        default=False,
        description="Opt-in gate for the atomic build-validation + git-commit "
                    "step. When false, doc-maintenance changes stay in the "
                    "working tree for manual review. Default OFF — set "
                    "BLUEPRINT_DOC_MAINTENANCE_COMMIT_ENABLED=true to enable "
                    "(requires doc_maintenance_enabled=true).",
    )
    doc_maintenance_build_cmd: str | None = Field(
        default=None,
        description="Optional override for the build/test command. If set, "
                    "replaces the detected command (npm test, pytest -x, etc.). "
                    "Parsed via shlex.split. Override via "
                    "BLUEPRINT_DOC_MAINTENANCE_BUILD_CMD or per-project metadata.",
    )


# ── Sonic pre-flight (2026-12-05) ─────────────────────────────────────────
# The provider-permission gate that refuses a sonic spawn BEFORE any row
# is written (see ``daemon/services/sonic_preflight.py`` for the contract).
#
# WHY THE MEMBER MAP IS CONFIG-SIDE AND OPERATOR-MAINTAINED: the proxy's
# PUBLIC ``GET /v1/models`` returns 27 ids and is NOT scope-filtered
# (measured 2026-12-05: three different tokens return IDENTICAL id sets),
# a live group request carries NO member-identifying response header, and
# the admin model-detail endpoint is OAuth/admin-gated.  The ensemble
# therefore CANNOT enumerate live group membership — the map below is the
# enumeration, and it is validated against the public catalog so drift
# (STALE mapped member / UNMAPPED catalog id) is LOUD.
#
# ⛔ COMPLETENESS GAP (read before trusting a green verdict): a member
# ADDED TO THE PROXY AFTER THIS MAP WAS WRITTEN IS INVISIBLE TO THE
# CHECK.  The map is a snapshot of operator belief, NOT an authoritative
# read.  The USER-OWNED completion of this design is a proxy-side read: a
# read-scoped token for the admin model endpoint, or a public membership
# endpoint.
_SONIC_PREFLIGHT_PROVENANCE_20261114 = (
    "DOCUMENTED topology (NOT a live store read): llm-supervisor-proxy "
    ".agents/tester/RESULTS/2026-11-14-agentic-group-hidden-member-repro-red.md "
    "— 'T1 fixture = live-store topology: agentic-Main (default, w10, healthy), "
    "9router-sonnet (backup w2, 503), opendesign-flash (backup w2, 402 both "
    "creds), agentic-go (backup w1, cred kha=429 + cred mindspath=healthy), "
    "coding-free2 (backup w1, DISABLED — negative control, never attempted)'"
)

_SONIC_PREFLIGHT_PROVENANCE_20261205 = (
    "Measured against the live proxy on 2026-12-05 with the ensemble's own "
    "credential (max_tokens=128): agentic-Main -> 200 served_model=glm-5.4; "
    "agentic-go -> 200 served_model=deepseek-v4.1-flash; coding-free -> 200 "
    "served_model=glm-5.3-flash (the 2026-12-03 training gate did NOT "
    "reproduce that day); quick-main -> 200; 9router-sonnet / opendesign-flash "
    "-> 502 insufficient_balance (wallet-dead)"
)

#: The upstream/wallet annotation tier vocabulary (see
#: ``SonicPreflightMember``).  ⛔ The annotation is INFORMATION for the
#: operator — the gate's verdict comes ONLY from the LIVE per-member probe.
_SONIC_PREFLIGHT_UPSTREAM_TIER_MEASURED = (
    "MEASURED 2026-12-05 (API-read fingerprint of the DIRECT member "
    "request's response `model` field + error provenance) — NOT a store read"
)
_SONIC_PREFLIGHT_UPSTREAM_TIER_INFERRED = (
    "HIGH-CONFIDENCE INFERENCE 2026-12-05 (API-read fingerprint of the "
    "member's RESOLVED UPSTREAM + error provenance; the definitive read "
    "needs the proxy's credential metadata (OAuth-gated) or a pod-direct "
    "store dump) — NOT a store read"
)
_SONIC_PREFLIGHT_WALLET_ZAI = (
    "ZAI Coding Plan wallet — the SAME wallet family as the 2026-12-04 "
    "terminal fault (instance 775569b9, coder on coding)"
)
_SONIC_PREFLIGHT_WALLET_OWN = (
    "its OWN wallet (NOT the ZAI Coding Plan) — measured 502 "
    "insufficient_balance"
)

SONIC_PREFLIGHT_DEFAULT_MEMBER_MAP: Dict[str, Dict[str, Any]] = {
    # ── agentic ────────────────────────────────────────────────────────
    # alias -> group: an INFERENCE from the naming plus the observed
    # behaviour (the proxy resolves the bare alias server-side), NOT a
    # store read.  Labelled as such in the group note.
    "agentic": {
        "group": "agentic-group",
        "default_member": "agentic-Main",
        "enumeration_complete": False,
        "note": (
            "alias->group mapping is an INFERENCE from the naming plus the "
            "observed behaviour (the proxy resolves the bare alias "
            "server-side); it is NOT a store read. Member roles come from "
            "the documented 2026-11-14 topology. `agentic-mini` and "
            "`agentic-turbo` were ADDED on 2026-12-05 after the drift "
            "detector named them UNMAPPED: the commissioning authority's "
            "API-read fingerprint measurement places both in THIS group, "
            "and both resolve to glm-5.3-flash on the SAME ZAI Coding Plan "
            "wallet as the 2026-12-04 terminal fault — i.e. two "
            "poison-capable members that were invisible to the guard. "
            "Their membership is an INFERENCE (not a store read), so this "
            "group's enumeration is marked INCOMPLETE."
        ),
        "members": [
            {
                "id": "agentic-Main",
                "default": True,
                "provenance": _SONIC_PREFLIGHT_PROVENANCE_20261114,
                "verified": "2026-11-14",
                "resolved_upstream": "glm-5.4",
                "wallet": _SONIC_PREFLIGHT_WALLET_ZAI,
                "upstream_tier": _SONIC_PREFLIGHT_UPSTREAM_TIER_MEASURED,
                "upstream_verified": "2026-12-05",
            },
            {
                "id": "agentic-go",
                "provenance": _SONIC_PREFLIGHT_PROVENANCE_20261114,
                "verified": "2026-11-14",
                "resolved_upstream": "deepseek-v4.1-flash",
                "wallet": "opencode-go gateway — a DIFFERENT provider",
                "upstream_tier": _SONIC_PREFLIGHT_UPSTREAM_TIER_MEASURED,
                "upstream_verified": "2026-12-05",
            },
            {
                "id": "agentic-mini",
                "provenance": (
                    "GROUP MEMBERSHIP: HIGH-CONFIDENCE INFERENCE (measured "
                    "2026-12-05 by an API-read of the member's RESOLVED "
                    "UPSTREAM — response-body fingerprint + error "
                    "provenance); the definitive read needs the proxy's "
                    "credential metadata (OAuth-gated) or a pod-direct store "
                    "dump. Added to the map because the drift detector "
                    "named it UNMAPPED and it is poison-capable."
                ),
                "verified": "2026-12-05",
                "resolved_upstream": "glm-5.3-flash",
                "wallet": _SONIC_PREFLIGHT_WALLET_ZAI,
                "upstream_tier": _SONIC_PREFLIGHT_UPSTREAM_TIER_INFERRED,
                "upstream_verified": "2026-12-05",
                "note": (
                    "backup member (weight unknown — the documented topology "
                    "predates it); a merely DEGRADED state here WARNS, a "
                    "PERMISSION-DEFECTIVE state REFUSES"
                ),
            },
            {
                "id": "agentic-turbo",
                "provenance": (
                    "GROUP MEMBERSHIP: HIGH-CONFIDENCE INFERENCE (measured "
                    "2026-12-05 by an API-read of the member's RESOLVED "
                    "UPSTREAM — response-body fingerprint + error "
                    "provenance); the definitive read needs the proxy's "
                    "credential metadata (OAuth-gated) or a pod-direct store "
                    "dump. Added to the map because the drift detector "
                    "named it UNMAPPED and it is poison-capable."
                ),
                "verified": "2026-12-05",
                "resolved_upstream": "glm-5.3-flash",
                "wallet": _SONIC_PREFLIGHT_WALLET_ZAI,
                "upstream_tier": _SONIC_PREFLIGHT_UPSTREAM_TIER_INFERRED,
                "upstream_verified": "2026-12-05",
                "note": (
                    "backup member (weight unknown — the documented topology "
                    "predates it); a merely DEGRADED state here WARNS, a "
                    "PERMISSION-DEFECTIVE state REFUSES"
                ),
            },
            {
                "id": "9router-sonnet",
                "provenance": _SONIC_PREFLIGHT_PROVENANCE_20261114,
                "verified": "2026-11-14",
                "resolved_upstream": "",
                "wallet": _SONIC_PREFLIGHT_WALLET_OWN,
                "upstream_tier": _SONIC_PREFLIGHT_UPSTREAM_TIER_MEASURED,
                "upstream_verified": "2026-12-05",
                "note": "never served a successful completion on 2026-12-05",
            },
            {
                "id": "opendesign-flash",
                "provenance": _SONIC_PREFLIGHT_PROVENANCE_20261114,
                "verified": "2026-11-14",
                "resolved_upstream": "",
                "wallet": _SONIC_PREFLIGHT_WALLET_OWN,
                "upstream_tier": _SONIC_PREFLIGHT_UPSTREAM_TIER_MEASURED,
                "upstream_verified": "2026-12-05",
                "note": "never served a successful completion on 2026-12-05",
            },
            {
                "id": "coding-free2",
                "disabled": True,
                "in_catalog": False,
                "provenance": _SONIC_PREFLIGHT_PROVENANCE_20261114,
                "verified": "2026-11-14",
                "resolved_upstream": "",
                "wallet": "",
                "upstream_tier": "",
                "upstream_verified": "",
                "note": (
                    "DISABLED — negative control, never attempted (not in the "
                    "public catalog either). Not routable, therefore not "
                    "probed; re-enable it in the proxy AND re-check this map."
                ),
            },
        ],
    },
    # ── coding ─────────────────────────────────────────────────────────
    "coding": {
        "group": "coding-group",
        "default_member": "coding2",
        "enumeration_complete": True,
        "note": (
            "The bare alias `coding` is the ALIAS for this group (the proxy "
            "resolves it server-side); it is NOT a member id and is NOT "
            "probed as one — every member below is probed individually, "
            "which is what the worst-member rule needs. `coding-free` is "
            "the BACKUP-ONLY poisoned row that carried the 2026-12-03 "
            "training gate."
        ),
        "members": [
            {
                "id": "coding2",
                "default": True,
                "provenance": _SONIC_PREFLIGHT_PROVENANCE_20261205,
                "verified": "2026-12-05",
                "resolved_upstream": "glm-5.3-flash",
                "wallet": _SONIC_PREFLIGHT_WALLET_ZAI,
                "upstream_tier": _SONIC_PREFLIGHT_UPSTREAM_TIER_MEASURED,
                "upstream_verified": "2026-12-05",
                "note": "catalog id; default of the coding family",
            },
            {
                "id": "coding3",
                "default": True,
                "provenance": _SONIC_PREFLIGHT_PROVENANCE_20261205,
                "verified": "2026-12-05",
                "resolved_upstream": "hy4-flash",
                "wallet": "UUID member id — a DIFFERENT provider",
                "upstream_tier": _SONIC_PREFLIGHT_UPSTREAM_TIER_MEASURED,
                "upstream_verified": "2026-12-05",
                "note": "catalog id",
            },
            {
                "id": "coding4",
                "default": True,
                "provenance": _SONIC_PREFLIGHT_PROVENANCE_20261205,
                "verified": "2026-12-05",
                "resolved_upstream": "MiniMax-M3.1-Flash",
                "wallet": "MiniMax",
                "upstream_tier": _SONIC_PREFLIGHT_UPSTREAM_TIER_MEASURED,
                "upstream_verified": "2026-12-05",
                "note": "catalog id",
            },
            {
                "id": "coding-free",
                "provenance": (
                    "The POISONED ROW: opencode-backed over a deprecated "
                    "upstream; it carried the 2026-12-03 training gate "
                    "(76 hits; instance 1c797306 agent=sonic-tester "
                    "model=coding). BACKUP-ONLY member of the coding group — "
                    "the group can route to it intermittently."
                ),
                "verified": "2026-12-03",
                "resolved_upstream": "glm-5.3-flash",
                "wallet": _SONIC_PREFLIGHT_WALLET_ZAI,
                "upstream_tier": _SONIC_PREFLIGHT_UPSTREAM_TIER_MEASURED,
                "upstream_verified": "2026-12-05",
                "note": "backup-only member; permission-defective on 2026-12-03",
            },
        ],
    },
    # ── quick ──────────────────────────────────────────────────────────
    "quick": {
        "group": "quick-group",
        "default_member": "quick-main",
        "enumeration_complete": False,
        "note": (
            "ENUMERATION INCOMPLETE — the member that carried the 2026-12-03 "
            "training gate is NOT readable from any public surface, so the "
            "group's full membership is UNKNOWN. The check still probes every "
            "member it knows, and it refuses on a permission-defective member "
            "— but it cannot claim completeness for this group."
        ),
        "members": [
            {
                "id": "quick-main",
                "default": True,
                "provenance": _SONIC_PREFLIGHT_PROVENANCE_20261205,
                "verified": "2026-12-05",
                "resolved_upstream": "glm-5.3-flash",
                "wallet": _SONIC_PREFLIGHT_WALLET_ZAI,
                "upstream_tier": _SONIC_PREFLIGHT_UPSTREAM_TIER_MEASURED,
                "upstream_verified": "2026-12-05",
                "note": "catalog id; default of the quick group",
            },
        ],
    },
    # ── vision ─────────────────────────────────────────────────────────
    "vision": {
        "group": "vision-group",
        "default_member": "",
        "enumeration_complete": True,
        "note": (
            "The default head of the vision group is NOT separately citable, "
            "so NO member is marked default — a degraded member therefore "
            "WARNS instead of refusing (the permission-defective rule still "
            "refuses, on any member)."
        ),
        "members": [
            {
                "id": "vision2",
                "provenance": _SONIC_PREFLIGHT_PROVENANCE_20261205,
                "verified": "2026-12-05",
                "note": "catalog id",
            },
            {
                "id": "vision-minimax",
                "provenance": _SONIC_PREFLIGHT_PROVENANCE_20261205,
                "verified": "2026-12-05",
                "note": "catalog id",
            },
        ],
    },
}


class SonicPreflightMember(BaseModel):
    """One member row of the operator-maintained group-member map.

    ``default`` marks the group's default member (a default member that
    is not healthy REFUSES the spawn — the group cannot serve).  A member
    marked ``disabled`` is not routable and is therefore NOT probed.
    ``in_catalog`` marks whether the member is expected to appear in the
    proxy's PUBLIC catalog (alias heads are not catalog ids).

    ⓘ THE UPSTREAM/WALLET ANNOTATION IS INFORMATION, NEVER A VERDICT
    INPUT.  ``resolved_upstream`` / ``wallet`` record what the member
    resolved to when it was last MEASURED (labelled with its tier and
    date in ``upstream_tier`` / ``upstream_verified``).  The gate's
    verdict comes ONLY from the LIVE per-member probe — the response
    ``model`` field of a DIRECT member request.  A member's recorded
    upstream must NEVER substitute for probing it: the recorded value can
    be stale, and the recorded tier can be an inference.
    """

    model_config = ConfigDict(extra="ignore")

    id: str
    default: bool = False
    disabled: bool = False
    in_catalog: bool = True
    provenance: str = ""
    verified: str = ""
    note: str = ""
    #: The measured resolved upstream (the response ``model`` field of a
    #: DIRECT member request). Empty when the member never served.
    resolved_upstream: str = ""
    #: The wallet family / provider the member rides on.
    wallet: str = ""
    #: The evidence tier of the upstream/wallet annotation.
    upstream_tier: str = ""
    #: The date of the upstream/wallet annotation.
    upstream_verified: str = ""


class SonicPreflightGroup(BaseModel):
    """One group row of the operator-maintained member map."""

    model_config = ConfigDict(extra="ignore")

    group: str = ""
    default_member: str | None = None
    enumeration_complete: bool = True
    members: list[SonicPreflightMember] = Field(default_factory=list)
    note: str = ""


class SonicPreflightConfig(BaseSettings):
    """Knobs for the sonic pre-flight provider-permission gate.

    Env prefix ``ENSEMBLE_SONIC_PREFLIGHT_`` (auto-covered by the
    ``ENSEMBLE_`` prefix match in ``tests/conftest.py``).  The ENV tier
    wins over the ``config.yaml`` tier — the precedence rule has exactly
    ONE home (the ``settings_customise_sources`` override below), so a
    hand-edited YAML literal can never shadow the env knob.
    """

    model_config = SettingsConfigDict(env_prefix="ENSEMBLE_SONIC_PREFLIGHT_")

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: Any,
        init_settings: Any,
        env_settings: Any,
        dotenv_settings: Any,
        file_secret_settings: Any,
    ) -> tuple[Any, ...]:
        """ENV tier first, init (yaml) tier last.

        The repo's ``memoir`` section already documents the hazard this
        avoids: when a section is wired to ``config.yaml``, the yaml
        literal would otherwise SHADOW the env knob.  Resolving the
        precedence INSIDE the model keeps exactly one home for the rule.
        """
        return (env_settings, dotenv_settings, file_secret_settings, init_settings)

    enabled: bool = Field(
        default=True,
        description=(
            "Kill-switch for the sonic pre-flight provider-permission gate. "
            "false => the gate is skipped entirely (NO probe). Default ON. "
            "Env: ENSEMBLE_SONIC_PREFLIGHT_ENABLED."
        ),
    )
    agents: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: [
            "sonic-leader",
            "sonic-developer",
            "sonic-coder",
            "sonic-reviewer",
            "sonic-tester",
            "adaptive-developer",
            "adaptive-coder",
            "adaptive-tester",
            "adaptive-code-reviewer",
        ],
        description=(
            "The agent set the gate applies to. Every agent OUTSIDE this "
            "set early-exits before ANY probe (the hot path stays free). "
            "Env: ENSEMBLE_SONIC_PREFLIGHT_AGENTS (comma separated)."
        ),
    )
    member_map: Dict[str, SonicPreflightGroup] = Field(
        default_factory=lambda: {
            alias: SonicPreflightGroup(**group)
            for alias, group in SONIC_PREFLIGHT_DEFAULT_MEMBER_MAP.items()
        },
        description=(
            "alias -> group -> members map (the operator-maintained "
            "enumeration). Env: ENSEMBLE_SONIC_PREFLIGHT_MEMBER_MAP (JSON)."
        ),
    )
    vision_capable_models: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["vision"],
        description=(
            "Models that require the agent's `image` tool category. Env: "
            "ENSEMBLE_SONIC_PREFLIGHT_VISION_CAPABLE_MODELS (comma separated)."
        ),
    )
    probe_timeout_s: float = Field(
        default=10.0,
        gt=0,
        description=(
            "Per-member probe timeout in seconds. Env: "
            "ENSEMBLE_SONIC_PREFLIGHT_PROBE_TIMEOUT_S."
        ),
    )
    probe_max_tokens: int = Field(
        default=128,
        ge=128,
        description=(
            "Probe max_tokens. The floor is 128 and it is STRUCTURAL: at "
            "max_tokens=8 a REASONING model returns HTTP 200 with EMPTY "
            "content, which is a FALSE failure that would refuse HEALTHY "
            "members. The repo's own probe (probe-primary.sh) uses 128. "
            "Env: ENSEMBLE_SONIC_PREFLIGHT_PROBE_MAX_TOKENS."
        ),
    )
    deadline_s: float = Field(
        default=30.0,
        gt=0,
        description=(
            "Overall pre-flight deadline in seconds — the check fails CLOSED "
            "with `preflight-deadline` rather than hanging a spawn. Env: "
            "ENSEMBLE_SONIC_PREFLIGHT_DEADLINE_S."
        ),
    )
    failure_cache_ttl_s: float = Field(
        default=60.0,
        ge=0,
        description=(
            "TTL of the fail-fast NEGATIVE cache (a recent FAIL may skip a "
            "probe; a cached PASS is NEVER a verdict). Keyed by a provider "
            "fingerprint (base_url + member id + a short hash of the api_key) "
            "so a provider change invalidates it. Env: "
            "ENSEMBLE_SONIC_PREFLIGHT_FAILURE_CACHE_TTL_S."
        ),
    )
    catalog_cache_ttl_s: float = Field(
        default=300.0,
        ge=0,
        description=(
            "TTL of the PUBLIC-catalog cache used ONLY for drift detection "
            "(STALE mapped member / UNMAPPED catalog id). The catalog is "
            "enumeration metadata, never a permission verdict — caching it "
            "does not weaken the cold-path rule. Env: "
            "ENSEMBLE_SONIC_PREFLIGHT_CATALOG_CACHE_TTL_S."
        ),
    )

    @field_validator("agents", "vision_capable_models", mode="before")
    @classmethod
    def _split_csv(cls, value: Any) -> Any:
        """Accept a comma-separated env value (NoDecode keeps it a string)."""
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        return value


class Config(BaseSettings):
    """Main configuration class aggregating all sections."""

    model_config = SettingsConfigDict(env_prefix="")

    llm: LLMConfig = Field(default_factory=LLMConfig)
    daemon: DaemonConfig = Field(default_factory=DaemonConfig)
    limits: LimitsConfig = Field(default_factory=LimitsConfig)
    # resource-cost-control Phase 1 — observability spine (sampler +
    # storage + roll-down + /api/resources/*). Peer of `limits:`. The
    # yaml block is kept free of literal values so the env tier
    # (RESOURCE_MONITOR_*) stays live — see ResourceMonitorConfig docstring.
    resource_monitor: ResourceMonitorConfig = Field(
        default_factory=ResourceMonitorConfig
    )
    # RAM auto-termination Phase 5 — the guard knob section (arch §15
    # B8, verbatim root field). Peer of `resource_monitor:`; the yaml
    # block stays COMMENT-ONLY (no load_config pass-through either), so
    # `default_factory` IS the env tier (RAM_GUARD_*) and no literal
    # can shadow it. NOT `| None`: OFF is a VALUE, not an absence.
    ram_guard: RamGuardConfig = Field(default_factory=RamGuardConfig)
    # The master kill-switch ENSEMBLE_RAM_GUARD is NOT a pydantic bool —
    # it is a DERIVED value (reaper semantics, resolved by
    # ram_guard_switch_from_env in load_config and passed as an init
    # kwarg, so the lifespan reads it without re-parsing the env).
    # Default True = the absent-default (the switch defaults ON).
    ram_guard_derived_switch: bool = True
    persistence: PersistenceConfig = Field(default_factory=PersistenceConfig)
    agents: AgentsConfig = Field(default_factory=AgentsConfig)
    queue: QueueConfig = Field(default_factory=QueueConfig)
    compaction: CompactionConfig = Field(default_factory=CompactionConfig)
    slash_commands: SlashCommandConfig = Field(default_factory=SlashCommandConfig)
    services: ServicesConfig = Field(default_factory=ServicesConfig)
    job_system: JobSystemConfig = Field(default_factory=JobSystemConfig)
    scheduling: SchedulingConfig = Field(default_factory=SchedulingConfig)
    # ari-voice (2026-10-25): the notify_user knob section (N8 — class
    # NotifyUserConfig, env prefix ENSEMBLE_NOTIFY_USER_). Peers with
    # `scheduling:` — the yaml block mirrors the field names exactly.
    notify_user: NotifyUserConfig = Field(default_factory=NotifyUserConfig)
    # sonic-preflight (2026-12-05): the provider-permission gate that
    # refuses a sonic spawn BEFORE any row is written (class
    # SonicPreflightConfig, env prefix ENSEMBLE_SONIC_PREFLIGHT_). Peers
    # with `notify_user:` — the yaml block mirrors the field names and
    # load_config passes it through ONLY when present (the job_system /
    # scheduling pattern), so the ENV tier stays canonical for absent
    # keys. The ENV tier WINS over the yaml tier (resolved inside the
    # model — one home for the precedence rule).
    sonic_preflight: SonicPreflightConfig = Field(
        default_factory=SonicPreflightConfig
    )
    # engine-arc Phase 1 (Substrate, T1.6): the central polling/event
    # engine knob section (class EngineConfig, env prefix
    # ENSEMBLE_ENGINE_). Peers with `notify_user:` — the yaml block
    # mirrors the field names exactly and load_config passes it through
    # ONLY when present (the job_system / scheduling pattern), so env
    # stays the canonical resolver for absent keys. Defaults ship the
    # DORMANT posture: enabled=true + shadow_mode=true (D1.9 / CS-5).
    engine: EngineConfig = Field(default_factory=EngineConfig)
    # prompt-assent (2026-11-10): the prompt_assent knob section
    # (architect D-2/H-11 — class PromptAssentConfig, env prefix
    # ENSEMBLE_PROMPT_ASSENT_): the DEFAULT-OFF fail-closed lane
    # kill-switch + the K-9 hourly mismatch budget. Peers with
    # `notify_user:`. ENV-ONLY (the nest_report precedent): this
    # section has NO config.yaml block and load_config has NO
    # pass-through for it, so a hand-added yaml block would be silently
    # ignored — and would ALSO shadow the env knob (explicit kwargs
    # beat env at pydantic-init). The tool reads the knob AT CALL TIME.
    prompt_assent: PromptAssentConfig = Field(default_factory=PromptAssentConfig)
    # nest-anomaly-report (2026-11-05): the report_anomaly knob section
    # (R9 — class NestReportConfig, env prefix ENSEMBLE_NEST_REPORT_;
    # the OPERATIONAL surfaces take the nest- prefix while the DATA
    # layer keeps the anomaly- names). ENV-ONLY: this section has no
    # config.yaml block and ``load_config`` has no pass-through for
    # it, so a hand-added yaml block would be silently ignored.
    nest_report: NestReportConfig = Field(default_factory=NestReportConfig)
    # Memoir Store v1 (phase 0, D0.4): the memoir kill-switch section
    # (class MemoirConfig, env prefix ENSEMBLE_MEMOIR_). Peers with
    # `notify_user:` — the yaml block mirrors the field names exactly
    # and the ENV tier wins over the yaml tier (resolved INSIDE the
    # model, so the precedence rule has exactly one home).
    memoir: MemoirConfig = Field(default_factory=MemoirConfig)
    # Memoir Store v2 (phase 2, T2.4): the REFLECTION lane's isolated
    # knob section (class MemoirReflectionConfig, env prefix
    # ENSEMBLE_MEMOIR_REFLECTION_). ISOLATED by design (N1 / V2-D 4.9):
    # the reflection knobs are NOT folded into the v1 ``memoir:`` section
    # and there is NO global knob-resolver clone — the CLASSIFIER is
    # shared (``_classify_numeric``), the RESOLVER is per-lane.
    # ENV-ONLY (the ``nest_report`` precedent): this section has NO
    # ``config.yaml`` block and ``load_config`` has NO pass-through for
    # it, so a hand-added yaml block is silently ignored and the ENV
    # tier is always the live one. (A yaml tier would ALSO shadow the
    # env knob — the defect §3-A4 names.)
    memoir_reflection: MemoirReflectionConfig = Field(
        default_factory=MemoirReflectionConfig
    )
    # Memoir Store v2 (phase 4, T4.4): the POIGNANCY lane's isolated
    # knob section (class MemoirPoignancyConfig, env prefix
    # ENSEMBLE_MEMOIR_POIGNANCY_). ISOLATED by design (N1 / V2-D 4.9):
    # the poignancy knobs are NOT folded into the v1 ``memoir:`` section
    # and the worker NEVER calls the global knob resolver — the
    # CLASSIFIER is shared (``_classify_numeric`` /
    # ``_classify_enabled_flag``), the RESOLVER is per-lane.
    # ENV-ONLY (the ``memoir_reflection`` precedent): this section has NO
    # ``config.yaml`` block and ``load_config`` has NO pass-through for
    # it, so a hand-added yaml block is silently ignored and the ENV tier
    # is always the live one.
    memoir_poignancy: MemoirPoignancyConfig = Field(
        default_factory=MemoirPoignancyConfig
    )
    # Memoir Store v2 (phase 6, T6.5): the WAKE-REFRESH lane's isolated
    # knob section (class MemoirWakeRefreshConfig, env prefix
    # ENSEMBLE_MEMOIR_WAKE_REFRESH_). ISOLATED by design (N1 / V2-D 6.4 /
    # the memoir_reflection precedent), and ENV-ONLY (no config.yaml
    # block, no load_config pass-through): the seam re-reads the env tier
    # LIVE at call time, so a mid-run flip lands on the next qualifying
    # wake without a restart.
    memoir_wake_refresh: MemoirWakeRefreshConfig = Field(
        default_factory=MemoirWakeRefreshConfig
    )
    # Memoir Store v2 (phase 6, closure #3): the PROPOSAL lane's isolated
    # knob section (class MemoirProposalConfig, env prefix
    # ENSEMBLE_MEMOIR_PROPOSAL_). ISOLATED by design (N1 / V2-D 4.9 / the
    # memoir_reflection precedent), and ENV-ONLY (no config.yaml block, no
    # load_config pass-through): the lane's resolver re-reads the env tier
    # LIVE at call time, so an operator raises the candidate-window
    # over-fetch bound WITHOUT a restart.
    memoir_proposal: MemoirProposalConfig = Field(
        default_factory=MemoirProposalConfig
    )
    mcp_pool: McpPoolConfig = Field(default_factory=McpPoolConfig)
    live_views: LiveViewsConfig = Field(default_factory=LiveViewsConfig)
    # live-view notify cap (2026-12-17): the per-view notify-lane signal
    # bound (class LiveViewNotifyCapConfig, env prefix
    # ENSEMBLE_LIVE_VIEW_NOTIFY_). Peers with `live_views:` — ENV-ONLY
    # (the prompt_assent / nest_report precedent): no config.yaml block
    # and no load_config pass-through, so the env tier is canonical for
    # absent keys. The cap is PER VIEW ⇒ it binds the MAIN and the
    # public-surface sidecar alike (the interactive router is shared).
    live_view_notify_cap: LiveViewNotifyCapConfig = Field(
        default_factory=LiveViewNotifyCapConfig
    )
    skill_evolution: SkillEvolutionConfig = Field(default_factory=SkillEvolutionConfig)
    # project-skill-loader (2026-10-31 Phase 4): the file-backed project
    # skill source knob section (env prefix
    # ENSEMBLE_PROJECT_SKILL_SOURCE_). Peers with ``skill_evolution:``
    # — deliberately a SEPARATE section: the file source is ON-class
    # (A18) and must stay live when the evolution lane is OFF
    # (D-Q8b: gating file skills behind evolution would defeat the
    # commission's purpose — the file canon is the only authoritative
    # copy of the gate recipes while the evolution lane is disabled).
    project_skill_source: ProjectSkillSourceConfig = Field(
        default_factory=ProjectSkillSourceConfig
    )
    loop_breaker: LoopBreakerConfig = Field(default_factory=LoopBreakerConfig)
    long_tool_nudge: LongToolCallNudgeConfig = Field(default_factory=LongToolCallNudgeConfig)
    report_repair: ReportRepairConfig = Field(default_factory=ReportRepairConfig)
    report_integrity: ReportIntegrityConfig = Field(default_factory=ReportIntegrityConfig)
    language: LanguageConfig = Field(default_factory=LanguageConfig)
    vscode: VSCodeConfig = Field(default_factory=VSCodeConfig)
    blueprint: BlueprintConfig = Field(default_factory=BlueprintConfig)
    context_messages: ContextMessagesConfig = Field(
        default_factory=ContextMessagesConfig
    )
    critical_notes: CriticalNotesConfig = Field(
        default_factory=CriticalNotesConfig
    )
    # OAuth2 auth section (phase1-plan T1.1, D1.1): additive aggregation,
    # same default_factory pattern as every sibling section. Default OFF —
    # an auth-less yaml/env boots byte-equivalent to the pre-feature state.
    auth: AuthConfig = Field(default_factory=AuthConfig)
    # Decision Module (P1, shadow-only): typed overlay client and kill channels.
    decision: DecisionConfig = Field(default_factory=DecisionConfig)


# Warn-only deprecation guard for the removed reasoning-echo allowlist env
# var. The value is deliberately read into NO behavior — the denylist key
# OPENAI_REASONING_ECHO_DISABLED_MODELS is the only effective control.
_reasoning_echo_deprecation_warned = False


def warn_deprecated_reasoning_echo_env() -> None:
    """Log a single per-process warning if the old allowlist env var is set.

    ``OPENAI_REASONING_ECHO_MODELS`` stopped being read when the
    reasoning_content echo default flipped to ON for all models; its
    replacement is the denylist key ``OPENAI_REASONING_ECHO_DISABLED_MODELS``.
    Called from ``load_config`` and the startup wiring sites
    (``daemon/__main__.py``, ``daemon/api.py``); the module-level guard makes
    the warning fire at most once per process.
    """
    global _reasoning_echo_deprecation_warned
    if _reasoning_echo_deprecation_warned:
        return
    _reasoning_echo_deprecation_warned = True
    if "OPENAI_REASONING_ECHO_MODELS" not in os.environ:
        return
    logger.warning(
        "[Config] OPENAI_REASONING_ECHO_MODELS is set but no longer read; "
        "reasoning_content echo now defaults to ON for all models. Use "
        'OPENAI_REASONING_ECHO_DISABLED_MODELS (e.g. "gpt-4o,claude") to '
        "disable echo for models whose endpoint rejects the field."
    )


# Shared normalizer for env-var values read out of ``os.environ``. Bare
# ``KEY=`` lines in ``.env`` reach ``os.environ`` via
# ``launcher.sh`` ``load_env_file`` exactly as the empty string — without
# normalization, the precedence chain below would treat the empty
# string as "set", defeating the documented default-on-empty semantics.
def _clean_env_value(v: str | None) -> str | None:
    """Return the trimmed string, or ``None`` for ``None`` / empty / whitespace-only."""
    if v is None:
        return None
    stripped = v.strip()
    return stripped or None


# Warn-only deprecation guard for the legacy OPENAI_ALLOWED_MODELS env var.
# The new primary name is OPENAI_SELECTABLE_MODELS — the old name is still
# honored when the new one is unset, but every process emits exactly one
# warning at startup when the legacy name is the effective source.
_allowed_models_deprecation_warned = False


def warn_deprecated_allowed_models_env() -> None:
    """Log a single per-process warning when the legacy allowlist env var is the effective source.

    Emits exactly when BOTH conditions hold:

      * ``OPENAI_ALLOWED_MODELS`` is present in the environment AND has a
        non-empty (non-whitespace) value, AND
      * ``OPENAI_SELECTABLE_MODELS`` is unset (or present-but-empty).

    Empty / whitespace-only values are treated as UNSET for BOTH names
    so the warn function faithfully tracks the precedence winner (the
    same normalization the resolver applies). A bare ``KEY=`` line in
    ``.env`` is therefore never logged as spurious — it produces the
    documented default, not a deprecation nag. Operators who set the new
    name are also silent, even when the legacy name lingers on the same
    machine: only the effective source triggers the warning.

    Called from ``load_config`` (after the precedence is resolved) and
    the startup wiring sites (``daemon/__main__.py``,
    ``daemon/api.py``); the module-level guard makes the warning fire
    at most once per process even if the function is invoked from
    multiple entry points.
    """
    global _allowed_models_deprecation_warned
    if _allowed_models_deprecation_warned:
        return
    _allowed_models_deprecation_warned = True
    if _clean_env_value(os.environ.get("OPENAI_ALLOWED_MODELS")) is None:
        return
    if _clean_env_value(os.environ.get("OPENAI_SELECTABLE_MODELS")) is not None:
        return
    logger.warning(
        "[Config] OPENAI_ALLOWED_MODELS is set but renamed to "
        "OPENAI_SELECTABLE_MODELS — the legacy name is still honored as a "
        "fallback when the new name is unset, but please rename the env "
        "var in your deployment (.env / launcher exports) to silence this "
        "warning. The internal config field (config.llm.allowed_models) "
        "is unchanged; only the env-var-level aliasing changed."
    )


# Documented default for ``allowed_models`` when neither env var is set.
# SINGLE SOURCE OF TRUTH (sel-default-20260927): this tuple MUST match the
# ``config.yaml`` interpolation literal
# ``${OPENAI_SELECTABLE_MODELS:-agentic,coding,vision,img-gen,decision}``
# EXACTLY.
# The drift-detector pin test in
# ``tests/unit/test_llm_allowed_models_precedence.py``
# (``TestDefaultConsistencyPin.test_yaml_literal_matches_constant``)
# parses ``config.yaml`` raw text at test time and asserts the equality —
# if either side drifts, that test fails loudly so the operator-facing
# default and the documented default stay aligned.
#
# ``vision`` is in the default so the designer agent's
# ``llm_model: "vision"`` resolves daemon-wide (P1-WP1 designer-agent
# mission, base 1a40bc56) without requiring every deployment to add
# ``vision`` to ``OPENAI_SELECTABLE_MODELS`` explicitly. Operators who
# want to tighten the list export ``OPENAI_SELECTABLE_MODELS`` (or
# hardcode ``allowed_models: []`` in ``config.yaml`` to lift
# restrictions entirely).
#
# When neither env var is set, the resolver / load_config / startup
# wiring also emit a one-shot WARNING via
# :func:`warn_default_allowed_models_applied` — operators see exactly
# once per process that the default fired and what it includes.
_ALLOWED_MODELS_DEFAULT: tuple[str, ...] = (
    "agentic",
    "coding",
    # 2026-11-23: dropped the duplicate coding-family alias (Emperor
    # ruling — moved inside the proxy group feature); no longer shipped
    # in the selectable default.
    "vision",
    # purpose-model-defaults commission (2026-10-17): join the
    # established purpose-id family alongside agentic/coding/vision.
    # ``img-gen`` is the default purpose-id for the image-generation tool
    # (see ``daemon/tools/image_gen.py::IMAGE_GEN_DEFAULT_MODEL``);
    # ``decision`` is reserved for the decision-purpose consumer family
    # (no current consumer — added for spawn-time ``llm_model="decision"``
    # override consistency, mirrors how ``vision`` is in the default for
    # designer-agent vision-guard compatibility).
    "img-gen",
    "decision",
)


# Warn-once guard for the default-applied WARNING — when neither
# ``OPENAI_SELECTABLE_MODELS`` nor legacy ``OPENAI_ALLOWED_MODELS`` is
# exported (or both are bare ``KEY=`` / whitespace-only), the resolver
# substitutes ``_ALLOWED_MODELS_DEFAULT`` and we log a single WARNING
# per process naming the default list and the env-var escape hatch.
# Mirrors the module-guard pattern of
# :data:`_allowed_models_deprecation_warned` so the function is safe
# to invoke from multiple entry points (load_config, __main__,
# api.py) without duplicating records.
_default_allowed_models_warned = False


def warn_default_allowed_models_applied() -> None:
    """Log a single per-process WARNING when the documented default applies.

    Emits exactly when BOTH conditions hold:

      * ``OPENAI_SELECTABLE_MODELS`` is unset (or present-but-empty
        after ``_clean_env_value`` normalization — bare ``KEY=`` /
        whitespace-only are treated as UNSET, matching the resolver
        and ``warn_deprecated_allowed_models_env`` semantics), AND
      * ``OPENAI_ALLOWED_MODELS`` (legacy alias) is likewise unset /
        empty.

    Decided by inspecting ``os.environ`` directly — NOT by inspecting
    the ``yaml_value`` the resolver receives, because the YAML
    interpolation ``${OPENAI_SELECTABLE_MODELS:-agentic,coding,vision,img-gen,decision}``
    inlines the default and is therefore indistinguishable from an
    operator hard-coded value at the resolver layer.

    The message names the actual default list (so operators see what
    the daemon will accept at spawn time), notes that ``vision`` is
    included (designer-agent vision-guard compatibility), and points
    to ``OPENAI_SELECTABLE_MODELS`` as the override.

    Called from ``load_config`` (immediately after the resolver
    decides the default branch) AND the explicit startup wiring
    sites (``daemon/__main__.py``, ``daemon/api.py``) so a fresh
    process that only goes through the startup path still gets the
    warning. The module-level ``_default_allowed_models_warned``
    guard makes the second-and-subsequent calls silent — at most
    one record per process, regardless of how many call sites invoke
    it.
    """
    global _default_allowed_models_warned
    if _default_allowed_models_warned:
        return
    _default_allowed_models_warned = True
    if _clean_env_value(os.environ.get("OPENAI_SELECTABLE_MODELS")) is not None:
        return
    if _clean_env_value(os.environ.get("OPENAI_ALLOWED_MODELS")) is not None:
        return
    logger.warning(
        "[Config] allowed_models default applied: %s — the shipped "
        "default is used because neither OPENAI_SELECTABLE_MODELS nor "
        "the legacy OPENAI_ALLOWED_MODELS env var is set. ``vision`` "
        "is included so the designer-agent vision-guard resolves "
        "daemon-wide; ``img-gen`` is the default purpose-id for the "
        "image-generation tool; ``decision`` is reserved for the "
        "decision-purpose consumer family. Set OPENAI_SELECTABLE_MODELS "
        "to override this list (comma-separated or JSON array). To "
        "silence this WARNING, set the env var explicitly — even to "
        "your current default value — and restart.",
        list(_ALLOWED_MODELS_DEFAULT),
    )


# ─── Spawn Intelligence (Feature #1) ──────────────────────────────────────────
# Operator-side configuration for the ``spawn_instance(model_tier="high")``
# opt-in surface. The env var ``SPAWN_INTELLIGENCE_TIER_HIGH_MODEL`` overrides
# the high-tier model name; default is ``"agentic"`` (mirrors the first
# element of ``_ALLOWED_MODELS_DEFAULT``). Process-lifetime config (A6 / D8) —
# the boot-snapshot is read ONCE in ``load_config`` (no per-spawn
# ``os.environ`` reads) and installed as ``llm.spawn_intelligence_tier_high_model``.
#
# M5 — ``_SPAWN_INTELLIGENCE_TIER_HIGH_DEFAULT`` is the SINGLE SOURCE of
# truth for the documented default. The constant itself is declared at
# module top (just before ``LLMConfig`` — so the ``Field(default=...)``
# at :425 can reference it directly at class-construction time). This
# block retains the cross-ref comment so future readers know the
# canonical home is upstream of LLMConfig. Consumed by:
#   (a) the Pydantic ``Field(default=...)`` at daemon/config.py:425,
#   (b) ``_resolve_intelligence_tier_high_model`` below (returns it as
#       the empty=unset normalization target),
#   (c) the tool layer's
#       ``getattr(..., default=_SPAWN_INTELLIGENCE_TIER_HIGH_DEFAULT)``
#       fallback at ``daemon/tools/instance.py`` (Feature #1 resolver
#       block). Changing the constant ripples to all three call sites
#       automatically. Do not re-declare the literal elsewhere.


def _resolve_intelligence_tier_high_model(env_value: str | None) -> str:
    """Resolve the configured high-tier model for ``model_tier="high"`` spawns.

    Pure function — caller passes the env-var string (or ``None``); we
    apply the ``_clean_env_value`` empty/whitespace normalization and
    fall back to the documented default. No ``os.environ`` reads here;
    ``load_config`` does the single env lookup and calls this helper.

    Args:
        env_value: Raw env-var string (or ``None``).

    Returns:
        Trimmed non-empty value if the env var is set; otherwise the
        documented default ``"agentic"``.
    """
    cleaned = _clean_env_value(env_value)
    if cleaned is None:
        return _SPAWN_INTELLIGENCE_TIER_HIGH_DEFAULT
    return cleaned


def _resolve_allowed_models(
    yaml_value: Any,
    *,
    new_var: str | None,
    old_var: str | None,
    on_legacy: Callable[[], None] | None = None,
) -> Any:
    """Pure resolver for the ``allowed_models`` precedence chain.

    Precedence (mirrors the documented contract):

      1. ``new_var`` (``OPENAI_SELECTABLE_MODELS``) — when SET and
         NON-EMPTY (empty/whitespace are treated as UNSET), wins
         outright, no warning.
      2. ``old_var`` (``OPENAI_ALLOWED_MODELS``) — when SET and
         NON-EMPTY, AND the new name is unset/empty, used as the
         effective source AND the ``on_legacy`` callback (typically
         :func:`warn_deprecated_allowed_models_env`) is invoked
         exactly once per process.
      3. ``yaml_value`` — the YAML-interpolated value. The shipped
         ``config.yaml`` now inlines the default in its interpolation
         (``${OPENAI_SELECTABLE_MODELS:-agentic,coding,vision,img-gen,decision}``),
         so the YAML layer hands us either the new-var value or that
         default — not an empty string. The empty-string branch is
         retained as defense-in-depth for custom/programmatic yaml and
         direct resolver calls: we substitute the documented default
         ``("agentic", "coding", "vision", "img-gen", "decision")`` (single source of
         truth: ``_ALLOWED_MODELS_DEFAULT``) so a no-env-var deployment
         matches the shipped YAML default. Non-empty values (e.g. an
         operator hard-coded the value in YAML bypassing the env vars)
         are passed through untouched.

    Pure function (no ``os.environ`` access, no module-level mutation):
    tests pass the resolved env values directly, which keeps the
    precedence chain deterministic and side-effect-free. ``load_config``
    does the ``os.environ`` lookup once and calls this function with
    the resolved strings.

    Empty / whitespace-only values for ``new_var`` or ``old_var`` are
    treated as UNSET (legacy shell-style ``:-`` semantics preserved).
    ``launcher.sh`` ``load_env_file`` exports bare ``KEY=`` lines
    verbatim into ``os.environ``, so this normalization keeps a stray
    blank entry from being read as "set-but-empty" — which would
    otherwise defeat the documented default. Consequence: there is no
    env path to an unrestricted allowlist; operators who want to lift
    restrictions entirely must hardcode ``allowed_models: []`` in
    ``config.yaml``.
    """
    new_clean = _clean_env_value(new_var)
    old_clean = _clean_env_value(old_var)
    if new_clean is not None:
        return new_clean
    if old_clean is not None:
        if on_legacy is not None:
            on_legacy()
        return old_clean
    # Neither env var set. If YAML gave us an empty-string placeholder,
    # fall back to the documented default; otherwise pass the YAML value
    # through (it'll go through the CSV/JSON field validator downstream).
    if isinstance(yaml_value, str) and not yaml_value.strip():
        return ",".join(_ALLOWED_MODELS_DEFAULT)
    return yaml_value


def _resolve_compaction_model(yaml_value: Any, *, env_value: str | None) -> str:
    """Pure resolver for the ``compaction.model`` precedence chain.

    Precedence (documented contract for the compaction-model setting):

      1. ``env_value`` (``COMPACTION_MODEL``) — when SET and NON-EMPTY
         (empty/whitespace treated as UNSET), wins outright.
      2. ``yaml_value`` (``compaction.model``) — when non-blank.
      3. Unset — empty string, which the engine treats as "no override"
         (session-model accessor + ``context_window_overrides``, the
         pre-existing behavior).

    Pure function (no ``os.environ`` access): ``load_config`` does the
    env lookup once and calls this with the resolved string, mirroring
    ``_resolve_allowed_models``. The explicit resolution exists because
    passing the YAML ``compaction`` dict straight through as pydantic
    init kwargs would give YAML silent priority over the env var —
    the OPPOSITE of the documented order (see ``skill_evolution`` /
    ``blueprint`` None-strip comments in ``load_config`` for the same
    pydantic-settings init-kwarg-beats-env trap).

    ``None`` (yaml key absent or explicit ``null``) and blank strings
    normalize to ``""`` so the ``str`` field never receives ``None``
    and "unset" always means the empty string.
    """
    env_clean = _clean_env_value(env_value)
    if env_clean is not None:
        return env_clean
    if yaml_value is None:
        return ""
    if isinstance(yaml_value, str) and not yaml_value.strip():
        return ""
    return yaml_value


# agent-snapshot v1 — PR2 — ``SNAPSHOT_MODEL`` precedence chain.
# Mirrors :func:`_resolve_compaction_model` for the env-only knob
# that overrides the effective snapshot-summarization model. The
# chain documented in design-exploration.md §2.3 item 4 /
# feasibility-notes §A.3 is ``SNAPSHOT_MODEL > COMPACTION_MODEL >
# session model``. The ``SNAPSHOT_MODEL`` env is env-only
# (mirroring the operator-only "cheap tier" surface area — no
# YAML ``snapshot.model`` knob by design) and overrides the
# compaction model chain at the top of the resolution. When
# ``SNAPSHOT_MODEL`` is unset/empty, the chain delegates to
# :func:`_resolve_compaction_model` (which itself returns the
# compaction YAML/env model, or ``""`` for "no override" = session
# model).
#
# The bare-``""`` semantics — a missed env UNSET, NOT a fallback to
# session model — is the load-bearing invariant called out in
# design §2.3 item 4 ("a bare ``""`` must NOT fall straight to the
# session model — that would make every snapshot a main-model call"):
# the chain DELIBERATELY threads through the compaction resolver,
# so unset-env snapshots inherit whatever the operator pinned on
# the compaction tier (cheap by default) instead of leaping to the
# session model.
def _resolve_snapshot_model(env_value: str | None) -> str:
    """Pure resolver for the ``SNAPSHOT_MODEL`` env-only override.

    Precedence (documented contract for the snapshot-model setting —
    agent-snapshot v1, design-exploration §2.3 / feasibility-notes
    §A.3):

      1. ``env_value`` (``SNAPSHOT_MODEL``) — when SET and NON-EMPTY
         (empty/whitespace treated as UNSET, like every other env
         override in this module — see :func:`_clean_env_value`),
         wins outright. A snapshot-side operator who pinned the
         cheap-tier model explicitly gets cheap snapshot calls.
      2. Unset — empty string (``""``). The chain in
         :func:`daemon.compaction.resolve_snapshot_model`
         interprets ``""`` as "fall through to the compaction chain,
         then session model". This is THE explicit ``""``-never-means-
         session-model bullet from design §2.3 item 4 — the empty
         string here is a signal to the chain resolver, NOT a
         session-model request.

    Pure function (no ``os.environ`` access). The boot path
    (``:func:`_install_snapshot_model_for_boot`` and
    :func:`load_config`) reads ``os.environ`` ONCE and threads the
    string through to the resolver; the runtime caller of
    :func:`daemon.compaction.resolve_snapshot_model` does the same
    so the snapshot service in Wave 1b has access to the resolved
    value at call time.

    ``None`` and blank strings normalize to ``""`` so the ``str``
    channel never receives ``None`` and "unset" always means the
    empty string.
    """
    cleaned = _clean_env_value(env_value)
    if cleaned is None:
        return ""
    return cleaned


# Module-level resolved value for the snapshot-model chain. Boot
# path installs it once via :func:`_install_snapshot_model_for_boot`;
# runtime callers (the snapshot service in Wave 1b) read it via
# :func:`get_snapshot_model_env_resolved` (no-arg, cached, mirrors
# ``_VSCODE_WEBVIEW_CSP_FIX`` precedent). Tests use
# :func:`_reset_snapshot_model_resolved_for_tests` to go back to cold
# between cases.
_SNAPSHOT_MODEL_RESOLVED: str | None = None


def _install_snapshot_model_for_boot(env_value: str | None) -> None:
    """Install the resolved ``SNAPSHOT_MODEL`` env value into the
    module cache (boot path).

    Called by :func:`load_config` after the env is read once. The
    installed value is the post-resolution field value so the boot
    log and the runtime gate can never disagree.

    Mirrors the existing module-cached install pattern
    (:func:`_install_vscode_webview_csp_fix`,
    :func:`_install_proactive_enabled`).
    """
    global _SNAPSHOT_MODEL_RESOLVED
    _SNAPSHOT_MODEL_RESOLVED = _resolve_snapshot_model(env_value)


def get_snapshot_model_env_resolved() -> str:
    """Read the resolved snapshot-model env value (no-arg, cached).

    Returns the operator-resolved string the boot path installed.
    Empty string (``""``) when the env was unset/blank — the
    intended "chain continues to the compaction resolver"
    sentinel, NOT a session-model request.
    """
    return _SNAPSHOT_MODEL_RESOLVED or ""


def _reset_snapshot_model_resolved_for_tests() -> None:
    """Reset the resolved snapshot-model cached value to ``None``.

    Test-only helper — production callers never invoke this. Used
    by the unit trio + the hot-reload test path to ensure
    "unset at boot" tests see the cold state, NOT a previous
    test's accidentally-leaked env value.
    """
    global _SNAPSHOT_MODEL_RESOLVED
    _SNAPSHOT_MODEL_RESOLVED = None


# Permissive parse for proactive_enabled env values. Mirrors the legacy
# ``_parse_proactive_enabled`` field validator but raises a clear
# ``ValueError`` on an unrecognized string so a typo is caught at boot
# (the field validator relied on pydantic's downstream type error;
# here, the resolver is called from ``load_config`` BEFORE the model is
# constructed, so the explicit error is more operator-friendly).
#
# Cycle 3 — the bool-spelling vocabularies now live at module scope
# (see :data:`_PROACTIVE_TRUE_BOOLS` / :data:`_PROACTIVE_FALSE_BOOLS`
# at the top of this module) and are SHARED between this resolver
# and the field validator. Pre-cycle-3 each site had its own copy
# of the literals; a future spelling added to one site but not
# the other would silently diverge (e.g. accepting "yes" at the
# field but rejecting it at the resolver).
def _parse_proactive_str(v: str) -> bool:
    """Parse a permissive proactive_enabled env value to ``bool``.

    Accepts (case-insensitive, leading/trailing whitespace ignored):
    ``"0"`` / ``"false"`` / ``"no"`` / ``"off"`` → ``False``;
    ``"1"`` / ``"true"`` / ``"yes"`` / ``"on"`` → ``True``.

    Any other non-empty string raises :class:`ValueError` with a
    message naming the bad value (caught by ``load_config`` and
    re-raised so the operator sees a clear boot failure).
    """
    s = v.strip().lower()
    if s in _PROACTIVE_FALSE_BOOLS:
        return False
    if s in _PROACTIVE_TRUE_BOOLS:
        return True
    raise ValueError(
        f"Invalid proactive_enabled value {v!r} — expected one of "
        f"0/false/no/off (disable) or 1/true/yes/on (enable)"
    )


def _parse_bool_switch(v: str, *, setting: str) -> bool:
    """Parse a permissive boolean env switch value to ``bool``.

    Generic sibling of :func:`_parse_proactive_str` (same accepted
    vocabulary, same strictness) parameterized by the setting name so
    the ValueError names the offending knob. Accepts (case-insensitive,
    whitespace-trimmed): ``"0"``/``"false"``/``"no"``/``"off"`` →
    ``False``; ``"1"``/``"true"``/``"yes"``/``"on"`` → ``True``. Any
    other non-empty string raises :class:`ValueError` (boot fails loud
    — the kill-switch convention).
    """
    s = v.strip().lower()
    if s in _PROACTIVE_FALSE_BOOLS:
        return False
    if s in _PROACTIVE_TRUE_BOOLS:
        return True
    raise ValueError(
        f"Invalid {setting} value {v!r} — expected one of "
        f"0/false/no/off (disable) or 1/true/yes/on (enable)"
    )


def _resolve_empty_response_guard_enabled(env_value: str | None) -> bool:
    """Pure resolver for the ``ENSEMBLE_EMPTY_RESPONSE_GUARD`` kill-switch.

    Empty-response-guard Phase 1 item 5. Mirrors the
    :func:`_resolve_proactive_enabled` env-first contract, minus a YAML
    field (the knob is env-only by design — no config section exists for
    it; documented default ON). ``load_config`` calls this and installs
    the result into ``daemon.response_validation`` via
    :func:`daemon.response_validation.install_empty_guard_config`, so
    pydantic-settings never re-reads the env and a bare ``KEY=`` line in
    .env (empty string) normalizes to the default instead of crashing
    boot. An operator typo MUST fail boot loud (ValueError) per the
    kill-switch convention.
    """
    cleaned = _clean_env_value(env_value)
    if cleaned is None:
        return True  # documented default ON (restart-pending activation)
    return _parse_bool_switch(cleaned, setting="ENSEMBLE_EMPTY_RESPONSE_GUARD")


def _resolve_empty_guard_compaction_skip(env_value: str | None) -> bool:
    """Pure resolver for ``ENSEMBLE_EMPTY_GUARD_COMPACTION_SKIP``.

    Empty-response-guard Phase 1 item 5. Default OFF = the S1 guard
    stays ACTIVE on compaction summarizer calls (leader decision): an
    empty summary retries then lands in the existing truncation
    fallback. ON = the compaction call sites opt out via
    ``response_validation.empty_guard_disabled``. Same env-only +
    fail-loud contract as :func:`_resolve_empty_response_guard_enabled`.
    """
    cleaned = _clean_env_value(env_value)
    if cleaned is None:
        return False  # documented default OFF (guard active on compaction)
    return _parse_bool_switch(cleaned, setting="ENSEMBLE_EMPTY_GUARD_COMPACTION_SKIP")


# ── Hallucination-recovery ladder kill-switches (phase 1) ───────────────────
#
# ADR-0008 convention: master + per-class sub-flags; OFF = byte-identical
# ROUTING with telemetry intentionally KEPT (W1 precedent — OFF-mode storms
# must stay visible during an OFF soak). Resolver contract mirrors
# :func:`_resolve_empty_response_guard_enabled`: pure env-first resolver,
# empty/whitespace normalizes to the documented default (a bare ``KEY=``
# line in .env must never brick boot), any other unrecognized value raises
# :class:`ValueError` naming the knob (boot fails loud — kill-switch
# convention). The RESOLVED values are installed once at config-resolution
# time (``load_config``) so the runtime gates and the boot log can never
# disagree; restart-required to flip (install happens at boot only).
#
# * Master ``ENSEMBLE_SYMPTOM_REPAIR_LADDER`` — default ON,
#   restart-pending. OFF ⇒ every new branch is gated BEFORE behavior:
#   the durable repair path is a no-op pass-through, the shipped
#   ``LoopRepairer`` transient routing + WARN+continue exhaustion are
#   preserved byte-identically (P-11 / T-8 golden routing pins).
# * Sub ``ENSEMBLE_REPAIR_LOOP_DURABLE`` — phase-1 enrollment granularity
#   for the loop class (ADR-0002), default ON. Surgical disable of the
#   durable carrier without killing the whole ladder surface.

_SYMPTOM_REPAIR_LADDER_ENABLED: bool | None = None
_REPAIR_LOOP_DURABLE_ENABLED: bool | None = None

# tool-pairing empty-id hardening (SW1) — cached resolution slot.
# See ``get_tool_pairing_reid_empty_ids_enabled`` below.
_TOOL_PAIRING_REID_EMPTY_IDS_ENABLED: bool | None = None


def _resolve_symptom_repair_ladder(env_value: str | None) -> bool:
    """Pure resolver for the ``ENSEMBLE_SYMPTOM_REPAIR_LADDER`` master kill-switch.

    Hallucination-recovery ladder phase 1 (F-1). Mirrors
    :func:`_resolve_empty_response_guard_enabled` (env-only knob — no
    config section exists for it; documented default ON, restart-pending).
    """
    cleaned = _clean_env_value(env_value)
    if cleaned is None:
        return True  # documented default ON (restart-pending activation)
    return _parse_bool_switch(cleaned, setting="ENSEMBLE_SYMPTOM_REPAIR_LADDER")


def _resolve_repair_loop_durable(env_value: str | None) -> bool:
    """Pure resolver for the ``ENSEMBLE_REPAIR_LOOP_DURABLE`` sub kill-switch.

    Phase-1 loop-class enrollment granularity (ADR-0008). Same contract
    as :func:`_resolve_symptom_repair_ladder`; default ON.
    """
    cleaned = _clean_env_value(env_value)
    if cleaned is None:
        return True  # documented default ON (restart-pending activation)
    return _parse_bool_switch(cleaned, setting="ENSEMBLE_REPAIR_LOOP_DURABLE")


def get_symptom_repair_ladder_enabled() -> bool:
    """Read the resolved master ladder kill-switch (no-arg, cached).

    Warm cache (``load_config`` already ran): return the installed value.
    Cold cache (tests / programmatic boots that never call
    ``load_config``): resolve ONCE from the env directly and cache —
    an unrecognized non-empty value raises (fail loud, never silently
    defaulted). SILENT either way — the boot INFO line is owned by
    ``load_config``.
    """
    global _SYMPTOM_REPAIR_LADDER_ENABLED
    if _SYMPTOM_REPAIR_LADDER_ENABLED is None:
        raw = _clean_env_value(os.environ.get("ENSEMBLE_SYMPTOM_REPAIR_LADDER"))
        _SYMPTOM_REPAIR_LADDER_ENABLED = (
            True
            if raw is None
            else _parse_bool_switch(raw, setting="ENSEMBLE_SYMPTOM_REPAIR_LADDER")
        )
    return _SYMPTOM_REPAIR_LADDER_ENABLED


def get_repair_loop_durable_enabled() -> bool:
    """Read the resolved loop-durable sub kill-switch (no-arg, cached)."""
    global _REPAIR_LOOP_DURABLE_ENABLED
    if _REPAIR_LOOP_DURABLE_ENABLED is None:
        raw = _clean_env_value(os.environ.get("ENSEMBLE_REPAIR_LOOP_DURABLE"))
        _REPAIR_LOOP_DURABLE_ENABLED = (
            True
            if raw is None
            else _parse_bool_switch(raw, setting="ENSEMBLE_REPAIR_LOOP_DURABLE")
        )
    return _REPAIR_LOOP_DURABLE_ENABLED


# ---------------------------------------------------------------------------
# Tool-pairing empty-id hardening — SW1
# ``ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS`` (boot-time kill-switch, default ON)
# ---------------------------------------------------------------------------
#
# Same contract as the symptom-repair ladder knobs above (ADR-0008 kill-switch
# convention): resolved ONCE at config-resolution time, installed by
# ``load_config``, read at runtime through the cached no-arg getter only.
# Default ON when the env value is absent or empty; an unrecognized non-empty
# value RAISES (boot fails loud — never silently defaulted).
#
# ON  ⇒ the pairing probe sees a falsy ``tool_call`` id (legs L1/L1b), the
#       heal pre-step re-ids it to a provider-shaped deterministic
#       ``call_<24hex>`` id and answers it, and the ``tool_calls`` ∪
#       ``invalid_tool_calls`` union is order-preserving-deduped.
# OFF ⇒ today's behaviour byte-for-byte: the probe reports CLEAN on a
#       phantom-only history, the heal mints no synthetic id, moves no
#       ``ToolMessage``, rewrites nothing, and the union is today's union.
#
# The companion switch ``ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY`` (SW2, the
# classifier family gate) resolves through its own getter; the boot INFO line
# written by ``load_config`` is the SINGLE owner that names BOTH env vars.


def _resolve_tool_pairing_reid_empty_ids(env_value: str | None) -> bool:
    """Pure resolver for the ``ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS`` switch.

    Default ON when absent/empty; an unrecognized non-empty value raises
    :class:`ValueError` naming the knob (kill-switch convention).
    """
    cleaned = _clean_env_value(env_value)
    if cleaned is None:
        return True  # documented default ON (restart-pending activation)
    return _parse_bool_switch(
        cleaned, setting="ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS"
    )


def get_tool_pairing_reid_empty_ids_enabled() -> bool:
    """Read the resolved empty-id re-id kill-switch (no-arg, cached).

    Warm cache (``load_config`` already ran): return the installed value.
    Cold cache (tests / programmatic boots that never call ``load_config``):
    resolve ONCE from the env directly and cache — an unrecognized non-empty
    value raises (fail loud, never silently defaulted). SILENT either way;
    the boot INFO line is owned by ``load_config``.

    This getter is the ONLY access path ``daemon.tool_pairing_history`` uses
    for the switch (probe legs L1/L1b, the S1 heal pre-step, and H2).
    """
    global _TOOL_PAIRING_REID_EMPTY_IDS_ENABLED
    if _TOOL_PAIRING_REID_EMPTY_IDS_ENABLED is None:
        raw = _clean_env_value(
            os.environ.get("ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS")
        )
        _TOOL_PAIRING_REID_EMPTY_IDS_ENABLED = (
            True
            if raw is None
            else _parse_bool_switch(
                raw, setting="ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS"
            )
        )
    return _TOOL_PAIRING_REID_EMPTY_IDS_ENABLED


def _install_tool_pairing_reid_empty_ids_config(*, enabled: bool) -> None:
    """Install the resolved SW1 value (boot path — called by ``load_config``).

    Mirrors ``install_symptom_repair_ladder_config``: the RESOLVED value is
    installed once at config-resolution time so the runtime gates and the boot
    log can never disagree. Restart-required to pick up an env flip.
    """
    global _TOOL_PAIRING_REID_EMPTY_IDS_ENABLED
    _TOOL_PAIRING_REID_EMPTY_IDS_ENABLED = bool(enabled)


def _reset_tool_pairing_reid_empty_ids_for_tests() -> None:
    """Clear the cached SW1 state (unit-test isolation only)."""
    global _TOOL_PAIRING_REID_EMPTY_IDS_ENABLED
    _TOOL_PAIRING_REID_EMPTY_IDS_ENABLED = None


# ---------------------------------------------------------------------------
# Tool-pairing empty-id hardening — SW2 (signature family)
# ``ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY`` (boot-time kill-switch, default
# ON) — companion to SW1. Resolves through the same kill-switch convention.
# ---------------------------------------------------------------------------
_TOOL_PAIRING_SIGNATURE_FAMILY_ENABLED: bool | None = None


def _resolve_tool_pairing_signature_family(env_value: str | None) -> bool:
    """Pure resolver for the ``ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY`` switch.

    Default ON when absent/empty; an unrecognized non-empty value raises
    :class:`ValueError` naming the knob (kill-switch convention).
    """
    cleaned = _clean_env_value(env_value)
    if cleaned is None:
        return True  # documented default ON (restart-pending activation)
    return _parse_bool_switch(
        cleaned, setting="ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY"
    )


def get_tool_pairing_signature_family_enabled() -> bool:
    """Read the resolved signature-family kill-switch (no-arg, cached).

    Warm cache (``load_config`` already ran): return the installed value.
    Cold cache (tests / programmatic boots that never call ``load_config``):
    resolve ONCE from the env directly and cache — an unrecognized non-empty
    value raises (fail loud, never silently defaulted). SILENT either way;
    the boot INFO line is owned by ``load_config``.
    """
    global _TOOL_PAIRING_SIGNATURE_FAMILY_ENABLED
    if _TOOL_PAIRING_SIGNATURE_FAMILY_ENABLED is None:
        raw = _clean_env_value(
            os.environ.get("ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY")
        )
        _TOOL_PAIRING_SIGNATURE_FAMILY_ENABLED = (
            True
            if raw is None
            else _parse_bool_switch(
                raw, setting="ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY"
            )
        )
    return _TOOL_PAIRING_SIGNATURE_FAMILY_ENABLED


def _install_tool_pairing_signature_family_config(*, enabled: bool) -> None:
    """Install the resolved SW2 value (boot path — called by ``load_config``)."""
    global _TOOL_PAIRING_SIGNATURE_FAMILY_ENABLED
    _TOOL_PAIRING_SIGNATURE_FAMILY_ENABLED = bool(enabled)


def _reset_tool_pairing_signature_family_for_tests() -> None:
    """Clear the cached SW2 state (unit-test isolation only)."""
    global _TOOL_PAIRING_SIGNATURE_FAMILY_ENABLED
    _TOOL_PAIRING_SIGNATURE_FAMILY_ENABLED = None


def _install_symptom_repair_ladder_config(
    *, ladder_enabled: bool, loop_durable_enabled: bool
) -> None:
    """Install the resolved ladder knobs (boot path — called by load_config).

    Mirrors ``install_empty_guard_config``: the RESOLVED values are
    installed once at config-resolution time so the runtime gates and the
    boot log can never disagree. Restart-required to pick up an env flip.
    """
    global _SYMPTOM_REPAIR_LADDER_ENABLED, _REPAIR_LOOP_DURABLE_ENABLED
    _SYMPTOM_REPAIR_LADDER_ENABLED = bool(ladder_enabled)
    _REPAIR_LOOP_DURABLE_ENABLED = bool(loop_durable_enabled)


def _reset_symptom_repair_ladder_for_tests() -> None:
    """Clear the cached kill-switch state (unit-test isolation only)."""
    global _SYMPTOM_REPAIR_LADDER_ENABLED, _REPAIR_LOOP_DURABLE_ENABLED
    _SYMPTOM_REPAIR_LADDER_ENABLED = None
    _REPAIR_LOOP_DURABLE_ENABLED = None


def _resolve_proactive_enabled(
    yaml_value: Any,
    *,
    ens_value: str | None,
    cpe_value: str | None,
) -> bool:
    """Pure resolver for the ``compaction.proactive_enabled`` kill-switch.

    Cycle 2 of ``feature/proactive-compaction-fix`` (review W-1 + W-2).
    Explicit resolution for the SAME reason as
    :func:`_resolve_compaction_model` (pydantic-settings treats a
    passed-in init kwarg as taking priority over env vars — a YAML
    ``proactive_enabled: true`` would silently defeat an operator
    ``ENSEMBLE_PROACTIVE_COMPACTION=0`` kill-switch and weaken the
    incident-revert path). ``load_config`` reads the env once, calls
    this function, and passes the resolved ``bool`` as an init kwarg
    so pydantic-settings never re-reads the env itself.

    Precedence (documented contract for the kill-switch):

      1. ``ens_value`` (``ENSEMBLE_PROACTIVE_COMPACTION``) — when SET
         and NON-EMPTY (empty/whitespace treated as UNSET, per
         :func:`_clean_env_value` shell-style ``:-`` semantics), wins
         outright. This is the documented env name.
      2. ``cpe_value`` (``COMPACTION_PROACTIVE_ENABLED``) — when SET
         and NON-EMPTY AND ``ens_value`` is unset/empty. The legacy
         alias kept for back-compat with operators who use the
         section's ``env_prefix="COMPACTION_"``-style name; no
         deprecation warning (single kill-switch — minimal surprise).
      3. ``yaml_value`` (``compaction.proactive_enabled``) — when env
         is unset/empty, used as-is if it's already a ``bool``;
         parsed via :func:`_parse_proactive_str` if it's a string.
      4. Default ``True`` (documented ON; ADDENDUM §A.2) — only
         reached when env is unset/empty AND yaml is absent or
         explicit ``None``.

    Empty env normalization (W-1): a bare ``KEY=`` line in ``.env``
    (re-exported as empty string via ``launcher.sh``
    ``load_env_file``) used to crash the daemon at boot —
    pydantic-settings converts the empty string to ``None`` for a
    ``bool`` field, which the field validator cannot recover into the
    documented default. Resolving in ``load_config`` first means the
    model field receives the explicit resolved ``bool``, bypassing
    pydantic-settings env-var handling entirely. An operator typo on
    the kill-switch itself MUST NEVER brick boot — the empty string
    falls through to the yaml value (or the documented ON default).
    """
    ens_clean = _clean_env_value(ens_value)
    if ens_clean is not None:
        return _parse_proactive_str(ens_clean)
    cpe_clean = _clean_env_value(cpe_value)
    if cpe_clean is not None:
        return _parse_proactive_str(cpe_clean)
    # Env unset / empty → yaml or default.
    if isinstance(yaml_value, bool):
        return yaml_value
    if yaml_value is None:
        return True  # documented default ON
    if isinstance(yaml_value, str):
        if not yaml_value.strip():
            # Defensive — yaml shipped an empty string. Same as unset.
            return True
        return _parse_proactive_str(yaml_value)
    # Anything else (int, etc.) — coerce via truthiness; the field
    # type is ``bool`` and the upstream pydantic layer is the
    # canonical truthy check site. Booleans and strings cover the
    # realistic yaml shapes; an int is treated as truthy to match
    # the prior validator's pass-through.
    return bool(yaml_value)


# ── Compact-note lane resolver (prompt_reload(compact, compact_note)) ──────────
#
# B6 (the lane's env-precedence disclosure): pydantic-settings gives INIT
# KWARGS priority over env vars. ``load_config`` passes the YAML section
# through as init kwargs, so a YAML ``compaction.compact_note_max_chars:``
# would silently defeat an operator's env override. The knob is therefore
# resolved EXPLICITLY, ENV-FIRST, and the resolved value is handed back as
# an init kwarg.


def _resolve_compact_note_max_chars(
    yaml_value: Any,
    *,
    env_value: str | None,
) -> int:
    """Pure resolver for ``compaction.compact_note_max_chars``.

    Precedence (documented contract):

      1. ``COMPACTION_COMPACT_NOTE_MAX_CHARS`` (the env name) — when SET
         and NON-EMPTY (empty/whitespace treated as UNSET, per
         :func:`_clean_env_value` shell-style ``:-`` semantics), wins
         outright.
      2. ``yaml_value`` (``compaction.compact_note_max_chars``) — when the
         env is unset/empty and the yaml value is a positive int.
      3. Default ``12000`` (the architect's authoritative cap).

    A malformed env value falls back to the yaml/default rather than
    bricking boot — the note cap is an admission bound, not a
    correctness invariant, and a daemon that refuses to boot over a
    mistyped cap is a worse failure than a wrong cap (which only
    changes a refusal boundary).
    """
    env_clean = _clean_env_value(env_value)
    if env_clean is not None:
        try:
            parsed = int(env_clean)
        except (TypeError, ValueError):
            logger.warning(
                "Invalid COMPACTION_COMPACT_NOTE_MAX_CHARS value %r — "
                "expected an integer; falling back to the yaml/default "
                "value.",
                env_value,
            )
        else:
            if parsed >= 1:
                return parsed
            logger.warning(
                "Invalid COMPACTION_COMPACT_NOTE_MAX_CHARS value %r — "
                "must be >= 1; falling back to the yaml/default value.",
                env_value,
            )
    if isinstance(yaml_value, int) and not isinstance(yaml_value, bool):
        if yaml_value >= 1:
            return yaml_value
    return DEFAULT_COMPACT_NOTE_MAX_CHARS


# ── service-tool knobs (Phase 1 of service-tool) ────────────────────────────
#
# Resolved-once cache (restart-to-flip; Shape-A precedent —
# ``_KV_AMBIENT_SYSTEM_DEFAULT_ENABLED`` /
# ``_VSCODE_WEBVIEW_CSP_FIX``). ``load_config`` reads each
# ``ENSEMBLE_SERVICE_TOOL_*`` env ONCE at TOP LEVEL (outside the
# ``"services" in processed_config`` guard — the section-absent
# review-MAJOR-2 class), resolves via the ``_resolve_service_tool_*``
# functions below, installs the kill-switch here via
# :func:`_install_service_tool_enabled`, and emits the one boot INFO
# line naming the resolved state (S13 reviewer gate: emitted AT
# CONFIG-RESOLUTION time — a lazy first-call emit would make a
# quiet-daemon boot-log grep false-fail).
_SERVICE_TOOL_ENABLED: bool | None = None

#: Env var names — kept as module constants so the boot probe, the
#: resolvers, and tests all name the operator surface from one place.
ENSEMBLE_SERVICE_TOOL_ENABLED = "ENSEMBLE_SERVICE_TOOL_ENABLED"
ENSEMBLE_SERVICE_TOOL_MAX_CONCURRENT = "ENSEMBLE_SERVICE_TOOL_MAX_CONCURRENT"
ENSEMBLE_SERVICE_TOOL_RECONCILE_INTERVAL = "ENSEMBLE_SERVICE_TOOL_RECONCILE_INTERVAL"
ENSEMBLE_LIVE_VIEWS_MAX_MEDIA_BYTES = "ENSEMBLE_LIVE_VIEWS_MAX_MEDIA_BYTES"

# ── ENSEMBLE-53 (third commit): the STANDALONE BIND's + the TRUSTED
# ── FRONT's TIER. The names are DERIVED from the config prefix
# ── (``LiveViewsConfig.model_config.env_prefix == "ENSEMBLE_LIVE_VIEWS_"``
# ── + the flat field names), so there is no hand-written name to drift.
ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST = (
    "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST"
)
ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT = (
    "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT"
)
ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT = "ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT"
# qna-angular-spa D1b — the PER-PROCESS PUBLIC ORIGIN. The name is
# DERIVED from the config prefix + the flat field name (same shape as
# the bind/trusted_front constants above); it is the UNIT-OWNED env
# var (E6): the wrapper's ALLOWED_ENV_NAMES + UNIT_OWNED_ENV_NAMES and
# the unit's Environment= line must carry it — never the shared .env.
ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL = "ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL"


def _resolve_service_tool_enabled(ens_value: str | None, yaml_value: Any) -> bool:
    """Pure resolver for the ``ENSEMBLE_SERVICE_TOOL_ENABLED`` kill-switch.

    Precedence: env > yaml (``services.service_tool.enabled``) >
    default ``True``. Empty-string safe (a bare ``KEY=`` line in
    ``.env`` normalizes to UNSET — the ``_clean_env_value``
    contract); an unrecognized NON-empty value raises
    :class:`ValueError` naming the env (kill-switch fail-loud
    convention — ``_parse_bool_switch``).
    """
    cleaned = _clean_env_value(ens_value)
    if cleaned is not None:
        return _parse_bool_switch(cleaned, setting=ENSEMBLE_SERVICE_TOOL_ENABLED)
    if isinstance(yaml_value, bool):
        return yaml_value
    if yaml_value is None:
        return True  # documented default ON (D7)
    if isinstance(yaml_value, str):
        if not yaml_value.strip():
            return True  # defensive — yaml shipped an empty string
        return _parse_bool_switch(yaml_value, setting="services.service_tool.enabled")
    return bool(yaml_value)


def _parse_service_tool_int(v: Any, *, env_name: str) -> int:
    """Strict int parse for the service-tool knob envs.

    Non-integer (or non-positive-integer-looking) strings raise
    :class:`ValueError` naming the offending env so an operator typo
    fails boot loud instead of silently falling back to the default.
    """
    if isinstance(v, bool):
        raise ValueError(
            f"Invalid {env_name} value {v!r} — expected an integer"
        )
    if isinstance(v, int):
        return v
    if isinstance(v, str):
        try:
            return int(v.strip())
        except (TypeError, ValueError):
            raise ValueError(
                f"Invalid {env_name} value {v!r} — expected an integer"
            ) from None
    raise ValueError(
        f"Invalid {env_name} value {v!r} — expected an integer"
    )


def _resolve_service_tool_max_concurrent(ens_value: str | None, yaml_value: Any) -> int:
    """Pure resolver for ``ENSEMBLE_SERVICE_TOOL_MAX_CONCURRENT``.

    Precedence: env > yaml (``services.service_tool.max_concurrent``)
    > default 10 (the ``proc_tools.MAX_PROCESSES_PER_INSTANCE``
    precedent). Empty-string safe; non-int raises
    :class:`ValueError` naming the env. The ``ge=1`` floor is
    enforced by the ``ServiceToolConfig.max_concurrent`` pydantic
    constraint at model validation (fail-fast at boot).
    """
    cleaned = _clean_env_value(ens_value)
    if cleaned is not None:
        return _parse_service_tool_int(
            cleaned, env_name=ENSEMBLE_SERVICE_TOOL_MAX_CONCURRENT
        )
    if yaml_value is None:
        return 10  # documented default (D5)
    if isinstance(yaml_value, str) and not yaml_value.strip():
        return 10  # defensive — yaml shipped an empty string
    return _parse_service_tool_int(
        yaml_value, env_name="services.service_tool.max_concurrent"
    )


def _resolve_service_tool_reconcile_interval(ens_value: str | None, yaml_value: Any) -> int:
    """Pure resolver for ``ENSEMBLE_SERVICE_TOOL_RECONCILE_INTERVAL``.

    Precedence: env > yaml > default 90 (shares the A3 sweep
    cadence). Empty-string safe; non-int raises
    :class:`ValueError` naming the env. The ``ge=1`` floor is
    enforced by the ``ServicesConfig.service_tool_reconcile_interval_seconds``
    pydantic constraint at model validation (fail-fast at boot).
    """
    cleaned = _clean_env_value(ens_value)
    if cleaned is not None:
        return _parse_service_tool_int(
            cleaned, env_name=ENSEMBLE_SERVICE_TOOL_RECONCILE_INTERVAL
        )
    if yaml_value is None:
        return 90  # documented default (D6)
    if isinstance(yaml_value, str) and not yaml_value.strip():
        return 90  # defensive — yaml shipped an empty string
    return _parse_service_tool_int(
        yaml_value, env_name="services.service_tool_reconcile_interval_seconds"
    )


def _resolve_live_views_max_media_bytes(ens_value: str | None, yaml_value: Any) -> int:
    """Pure resolver for ``ENSEMBLE_LIVE_VIEWS_MAX_MEDIA_BYTES``.

    Precedence: env > yaml (``live_views.max_media_bytes``) >
    :data:`DEFAULT_LIVE_VIEWS_MAX_MEDIA_BYTES` (2 GiB). Empty-string
    safe; non-int or <=0 raises :class:`ValueError` naming the env.
    The ``ge=1`` floor is enforced by
    ``LiveViewsConfig.max_media_bytes`` at model validation
    (fail-fast at boot).

    Every non-``int`` yaml value raises — including floats
    (``4096.9`` / ``4096.0``), ``bool`` and containers. There is no
    ``int()`` coercion: silently truncating a float would ship a cap
    the operator never wrote.
    """
    cleaned = _clean_env_value(ens_value)
    if cleaned is not None:
        val = _parse_service_tool_int(cleaned, env_name=ENSEMBLE_LIVE_VIEWS_MAX_MEDIA_BYTES)
        if val <= 0:
            raise ValueError(
                f"Invalid {ENSEMBLE_LIVE_VIEWS_MAX_MEDIA_BYTES} value "
                f"{cleaned!r} — expected a positive integer"
            )
        return val
    if yaml_value is None:
        return DEFAULT_LIVE_VIEWS_MAX_MEDIA_BYTES
    if isinstance(yaml_value, str):
        if not yaml_value.strip():
            return DEFAULT_LIVE_VIEWS_MAX_MEDIA_BYTES
        val = _parse_service_tool_int(
            yaml_value, env_name="live_views.max_media_bytes"
        )
        if val <= 0:
            raise ValueError(
                f"Invalid live_views.max_media_bytes value {yaml_value!r} "
                f"— expected a positive integer"
            )
        return val
    if isinstance(yaml_value, bool):
        raise ValueError(
            f"Invalid live_views.max_media_bytes value {yaml_value!r} "
            f"— expected an integer"
        )
    if isinstance(yaml_value, int):
        if yaml_value <= 0:
            raise ValueError(
                f"Invalid live_views.max_media_bytes value {yaml_value!r} "
                f"— expected a positive integer"
            )
        return yaml_value
    # Anything else (float, list, dict, …) is a CONFIG ERROR — the
    # boot must fail loudly. ``int(4096.9)`` silently truncating to
    # 4096 would ship a cap the operator never wrote.
    raise ValueError(
        f"Invalid live_views.max_media_bytes value {yaml_value!r} "
        f"— expected an integer"
    )


# ─────────────────────────────────────────────────────────────────────
# ENSEMBLE-53 (third commit): the STANDALONE BIND's TIER + the TRUSTED
# FRONT's TIER — the PURE resolvers.
#
# THE INVARIANT UNDERNEATH BOTH RULINGS: **THE SHARED YAML NEVER
# DEFEATS THE ENVIRONMENT TIER.** The install ``config.yaml`` is the one
# file BOTH processes (the main and the standalone) share, so it cannot
# be the per-process channel for a per-process knob.
# ─────────────────────────────────────────────────────────────────────


class StandaloneBindResolution(NamedTuple):
    """THE RESOLVED STANDALONE BIND — PURE (no daemon state, no I/O).

    Attributes:
        value: The resolved bind value — the ENV tier's value, or
            ``None`` (the field's default) when the env tier is SILENT.
            **THE YAML VALUE IS NEVER HERE.**
        source: ``"env"`` (the env tier supplied the bind) or
            ``"default"`` (the env tier is silent ⇒ the field's default
            applies ⇒ the read sites fall back to the MAIN's bind).
        ignored_yaml: The yaml value that was IGNORED (or ``None`` when
            the yaml carries nothing for this key) — the caller reports
            it LOUDLY (an operator who put a bind in the shared yaml MUST
            see that it did not take effect).
    """

    value: str | None | int | None
    source: str
    ignored_yaml: Any


def _resolve_standalone_bind_host(
    ens_value: str | None, yaml_value: Any
) -> StandaloneBindResolution:
    """Pure resolver for ``ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST``.

    **THE ENV TIER IS THE ONLY TIER** (ruled 2026-12-13, ENSEMBLE-53's
    third commit): the install ``config.yaml`` is SHARED by the main and
    the standalone, so a yaml bind could never tell the two apart — and
    the yaml's ``live_views`` block lands as pydantic INIT KWARGS, which
    BEAT env (measured on this venv), so a ``config.yaml`` copied from
    another host (carrying ``0.0.0.0``) would silently move the PUBLIC
    SURFACE onto every interface.

    ⇒ the yaml value NEVER wins: it rides the record as
    ``ignored_yaml`` so the caller can report it LOUDLY.

    Empty-string safe (a bare ``KEY=`` line in ``.env`` normalizes to
    UNSET — the ``_clean_env_value`` contract).
    """
    cleaned = _clean_env_value(ens_value)
    if cleaned is not None:
        return StandaloneBindResolution(cleaned, "env", yaml_value)
    return StandaloneBindResolution(None, "default", yaml_value)


def _resolve_standalone_bind_port(
    ens_value: str | None, yaml_value: Any
) -> StandaloneBindResolution:
    """Pure resolver for ``ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT``.

    Same ENV-ONLY rule as the host (see
    :func:`_resolve_standalone_bind_host`). A malformed ENV value
    raises :class:`ValueError` naming the env (the house's int
    convention — ``_parse_service_tool_int``): a bind port is the
    process's own network exposure, so a typo must fail the boot loud
    rather than fall back to the MAIN's port (which the standalone
    cannot share).

    Empty-string safe (the ``_clean_env_value`` contract).
    """
    cleaned = _clean_env_value(ens_value)
    if cleaned is not None:
        port = _parse_service_tool_int(
            cleaned, env_name=ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT
        )
        return StandaloneBindResolution(port, "env", yaml_value)
    return StandaloneBindResolution(None, "default", yaml_value)


class TrustedFrontResolution(NamedTuple):
    """THE RESOLVED ``trusted_front`` ANCHOR — PURE (no daemon state).

    Attributes:
        value: The resolved bool.
        source: ``"env"`` (the env tier supplied it), ``"yaml"`` (the
            env tier is SILENT and the yaml served as the SHARED
            DEFAULT) or ``"default"`` (both tiers are silent ⇒ the
            field's default, ``False``).
            **THIS FIELD KEEPS ITS ``yaml`` LABEL ON PURPOSE** — the
            ``env``/``none`` vocabulary belongs to the ROLE's label
            alone (the role's yaml tier is REFUSED, never honoured; the
            anchor's yaml tier IS honoured as a default).
        env_parsed: The PARSED env bool, or ``None`` when the env tier
            is absent (or malformed — see ``env_malformed``).
        env_raw: The RAW env string, or ``None`` when the env tier is
            absent.
        env_malformed: True when the env tier carried a non-empty value
            that is not a boolean. A malformed ENV value must NOT crash
            the boot (the anchor's absent-config resolution is NEUTRAL),
            so it is IGNORED and reported LOUDLY by the caller.
        yaml_parsed: The PARSED yaml bool, or ``None`` when the yaml
            carries nothing usable for this key.
        yaml_raw: The RAW yaml value (or ``None``).
        yaml_malformed: True when the yaml carries a value that is not a
            boolean. A malformed YAML value RAISES (the house's
            fail-loud convention for an operator-authored yaml — the
            boot fails with the value named), so this flag is only ever
            False on a successful resolution.
    """

    value: bool
    source: str
    env_parsed: bool | None
    env_raw: str | None
    env_malformed: bool
    yaml_parsed: bool | None
    yaml_raw: Any
    yaml_malformed: bool


def _parse_live_views_bool(value: Any) -> bool:
    """Parse a bool the way PYDANTIC parses it — the model is the oracle.

    ``LiveViewsConfig.trusted_front`` is a pydantic ``bool`` field, so
    the value pydantic-settings would bind from the env var is parsed by
    pydantic's own bool coercion (case-insensitive ``1/true/yes/on/t/y``
    ⇒ True, ``0/false/no/off/f/n`` ⇒ False; anything else is invalid).
    Using pydantic's coercion — instead of a hand-rolled string compare —
    is what makes the yaml/env comparison a comparison of PARSED bools
    (``"true"`` vs ``"True"`` vs ``"1"`` are the SAME value), and it
    keeps this resolver honest against the model it feeds.

    Raises:
        ValueError: the value is not a boolean.
    """
    try:
        return bool(_BOOL_ADAPTER.validate_python(value))
    except Exception as exc:  # pydantic ValidationError (and anything else)
        raise ValueError(f"not a boolean: {value!r} ({exc})") from None


def _resolve_live_views_trusted_front(
    ens_value: str | None, yaml_value: Any
) -> TrustedFrontResolution:
    """Pure resolver for ``ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT``.

    **THE ENV TIER WINS; THE YAML MAY SERVE AS A DEFAULT.**

    Both processes sit behind the SAME edge, so a SHARED DEFAULT is
    coherent — and the MAIN's unit is NOT the standalone lane's
    artifact, so making this knob environment-only would silently strip
    the XFF trust from the MAIN (a regression a shipping release must
    not carry). ⇒ the yaml tier is consulted ONLY when the env tier is
    SILENT.

    The comparison between the tiers is on the PARSED bools (the same
    parsing pydantic applies to the env var — see
    :func:`_parse_live_views_bool`), never on the raw strings.

    A MALFORMED ENV value does not crash the boot: it is IGNORED (the
    env tier is treated as silent) and the caller reports it LOUDLY.
    A MALFORMED YAML value RAISES (the house's fail-loud convention for
    an operator-authored yaml — the boot fails with the value named).

    Empty-string safe on the env tier (the ``_clean_env_value``
    contract: a bare ``KEY=`` line in ``.env`` normalizes to UNSET).
    """
    cleaned_env = _clean_env_value(ens_value)
    env_parsed: bool | None = None
    env_malformed = False
    if cleaned_env is not None:
        try:
            env_parsed = _parse_live_views_bool(cleaned_env)
        except ValueError:
            env_malformed = True

    yaml_parsed: bool | None = None
    yaml_malformed = False
    if yaml_value is not None:
        if isinstance(yaml_value, str) and not yaml_value.strip():
            yaml_value = None  # a blank yaml value is NOT a value
        else:
            try:
                yaml_parsed = _parse_live_views_bool(yaml_value)
            except ValueError:
                raise ValueError(
                    f"Invalid live_views.trusted_front value {yaml_value!r} "
                    f"— expected a boolean"
                ) from None

    if env_parsed is not None:
        return TrustedFrontResolution(
            value=env_parsed,
            source="env",
            env_parsed=env_parsed,
            env_raw=cleaned_env,
            env_malformed=env_malformed,
            yaml_parsed=yaml_parsed,
            yaml_raw=yaml_value,
            yaml_malformed=yaml_malformed,
        )
    if yaml_parsed is not None:
        return TrustedFrontResolution(
            value=yaml_parsed,
            source="yaml",
            env_parsed=None,
            env_raw=cleaned_env,
            env_malformed=env_malformed,
            yaml_parsed=yaml_parsed,
            yaml_raw=yaml_value,
            yaml_malformed=yaml_malformed,
        )
    return TrustedFrontResolution(
        value=False,
        source="default",
        env_parsed=None,
        env_raw=cleaned_env,
        env_malformed=env_malformed,
        yaml_parsed=None,
        yaml_raw=yaml_value,
        yaml_malformed=yaml_malformed,
    )


class LiveViewsExternalBaseResolution(NamedTuple):
    """THE RESOLVED ``external_base_url`` ANCHOR — PURE (no daemon state).

    qna-angular-spa D1b: the ``trusted_front`` SHAPE (env wins; the yaml
    stays the SHARED DEFAULT), applied ONLY when the process's
    ENV-RESOLVED role is the public surface (see
    :func:`_external_base_url_role_gate_armed` — the gate reads the ROLE
    ENV itself, never the yaml-forgeable ``standalone_role`` field).

    Attributes:
        value: The resolved, NORMALIZED base (the same normalization
            ``LiveViewsService._validate_external_base_url`` applies —
            trailing slash stripped, scheme lowercased), or ``None``
            when both tiers are silent.
        source: ``"env"`` / ``"yaml"`` / ``"default"`` — same vocabulary
            as :class:`TrustedFrontResolution.source`.
        env_raw: The cleaned env string, or ``None`` when absent.
        yaml_raw: The raw yaml value (or ``None``).
        env_malformed: True when the env tier carried a non-empty value
            that is not a valid base. The RESOLVER ignores it (the tier
            is treated as silent) and FLAGS it; the CALLER decides: in
            the ARMED branch (the only production caller) a malformed
            env value RAISES (F-2 — the house's fail-loud convention,
            mirroring the yaml tier), because a silent fallback to the
            ``www`` default is indistinguishable from "the wrapper never
            landed at all".
        yaml_malformed: True when the yaml carries a value that is not
            a valid base. A malformed YAML value RAISES in the caller
            (the house's fail-loud convention for operator-authored
            yaml), so this flag is only ever False on a successful
            resolution.
    """

    value: str | None
    source: str
    env_raw: str | None
    yaml_raw: Any
    env_malformed: bool
    yaml_malformed: bool


def _validate_external_base_url_shape(value: str) -> str | None:
    """Validate a base URL the way the SERVICE validates it (the oracle).

    Lazy-imports ``BaseURLResolver._validate_external_base_url`` — the
    single normalization/structural gate the runtime consumer applies —
    so the config tier cannot accept a value the service would refuse
    (or normalize it differently). Returns the normalized value, or
    ``None`` when malformed. config.py stays a leaf at IMPORT time (the
    lazy import mirrors the ``roots`` validator's pattern above).
    """
    from daemon.services.live_views import BaseURLResolver

    return BaseURLResolver._validate_external_base_url(value)


def _resolve_live_views_external_base_url(
    ens_value: str | None, yaml_value: Any
) -> LiveViewsExternalBaseResolution:
    """Pure resolver for ``ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL`` (D1b).

    **THE ENV TIER WINS; THE YAML MAY SERVE AS A DEFAULT** — the
    ``trusted_front`` shape, NOT the bind-key env-only shape: both
    processes share the install yaml, and the MAIN's unit is not this
    lane's artifact, so a yaml ``www`` value must survive as the
    main's default. The caller applies the result ONLY when the
    ENV-RESOLVED role is the public surface (the role gate); in every
    other process the yaml tier stands untouched (today's init-kwarg
    pass-through).

    The tier comparison is on the NORMALIZED values (the service's own
    normalization — trailing slash, scheme case) so ``…dev`` and
    ``…dev/`` are the SAME value.

    A MALFORMED ENV value is IGNORED by the resolver (the env tier is
    treated as silent) and FLAGGED; the CALLER decides — in the ARMED
    branch it RAISES (F-2: a malformed armed-sidecar env value is a
    config error, mirroring the MALFORMED YAML value, which RAISES in
    the caller — the house's fail-loud convention for operator-authored
    values). The EMPTY env stays silent (the legitimate "not armed"
    case).

    Empty-string safe on the env tier (the ``_clean_env_value``
    contract: a bare ``KEY=`` line in ``.env`` normalizes to UNSET).
    """
    cleaned_env = _clean_env_value(ens_value)
    env_normalized: str | None = None
    env_malformed = False
    if cleaned_env is not None:
        env_normalized = _validate_external_base_url_shape(cleaned_env)
        if env_normalized is None:
            env_malformed = True

    yaml_normalized: str | None = None
    yaml_malformed = False
    if yaml_value is not None:
        if isinstance(yaml_value, str) and not yaml_value.strip():
            yaml_value = None  # a blank yaml value is NOT a value
        else:
            yaml_normalized = _validate_external_base_url_shape(
                str(yaml_value)
            )
            if yaml_normalized is None:
                yaml_malformed = True

    if env_normalized is not None:
        return LiveViewsExternalBaseResolution(
            value=env_normalized,
            source="env",
            env_raw=cleaned_env,
            yaml_raw=yaml_value,
            env_malformed=env_malformed,
            yaml_malformed=yaml_malformed,
        )
    if yaml_normalized is not None:
        return LiveViewsExternalBaseResolution(
            value=yaml_normalized,
            source="yaml",
            env_raw=cleaned_env,
            yaml_raw=yaml_value,
            env_malformed=env_malformed,
            yaml_malformed=yaml_malformed,
        )
    return LiveViewsExternalBaseResolution(
        value=None,
        source="default",
        env_raw=cleaned_env,
        yaml_raw=yaml_value,
        env_malformed=env_malformed,
        yaml_malformed=yaml_malformed,
    )


def _external_base_url_role_gate_armed(env_role_raw: str | None) -> bool:
    """The D1b role gate — PURE.

    Arms the ``external_base_url`` carve-out ONLY for the public
    surface. **THE ROLE IS READ FROM THE ENV ITSELF** (the raw value is
    passed in by the caller, which reads it through
    ``standalone_mode.read_role_from_env`` — ``config.py`` never reads
    the role's env directly): the yaml is copied WHOLESALE into init
    kwargs (``load_config`` builds ``live_views_config`` from the yaml
    block) and ``standalone_role`` is never popped (only
    ``standalone_role_yaml`` is), so a forged yaml role MUST NOT arm
    the gate — the same B1 ruling that made the role env-only for the
    boot dispatch.

    The dispatch is the BOOT DISPATCH ITSELF
    (``standalone_mode.resolve_role_dispatch``) with ``yaml_role=None``:
    its exact-env rule (the raw bytes must equal ``public-surface`` —
    no trimming, no case folding) is the wrapper guard's rule too, so
    the daemon and the wrapper can never disagree about which process
    this is. A padded or case-folded value resolves NEUTRAL/REFUSE and
    the gate stays OFF.
    """
    if env_role_raw is None:
        return False
    from daemon.services.standalone_mode import (
        DISPATCH_PUBLIC_SURFACE,
        resolve_role_dispatch,
    )

    dispatch = resolve_role_dispatch(env_role_raw, yaml_role=None)
    return dispatch.decision == DISPATCH_PUBLIC_SURFACE


def _install_service_tool_enabled(value: bool) -> None:
    """Install the RESOLVED kill-switch into the module cache.

    Called from ``load_config`` only (after the boot probe's source
    values are final). The runtime consumer (Phase 2
    ``ServiceToolManager`` gate and the api lifespan DISABLED branch)
    reads the cache via :func:`service_tool_enabled`.
    """
    global _SERVICE_TOOL_ENABLED
    _SERVICE_TOOL_ENABLED = bool(value)


def service_tool_enabled() -> bool:
    """Read the resolved service-tool kill-switch (no-arg, cached).

    SILENT — the boot INFO line is owned by ``load_config`` (S13
    reviewer gate). Warm cache: return the installed value
    (restart-to-flip). Cold cache (tests / programmatic boots that
    never call ``load_config``): resolve ONCE from the env var
    directly; unset/empty → the documented ``True`` default.
    """
    global _SERVICE_TOOL_ENABLED
    if _SERVICE_TOOL_ENABLED is None:
        raw = os.environ.get(ENSEMBLE_SERVICE_TOOL_ENABLED)
        _SERVICE_TOOL_ENABLED = _resolve_service_tool_enabled(raw, None)
    return _SERVICE_TOOL_ENABLED


def _reset_service_tool_for_tests() -> None:
    """Clear the cached kill-switch state (test-only reset)."""
    global _SERVICE_TOOL_ENABLED
    _SERVICE_TOOL_ENABLED = None


# ── kv-ambient ambient KV gate (C2 — kv-ambient-awareness-fix, Shape A) ──────
#
# Resolved-once cache (restart-to-flip; phase3-plan Kill-Switch Design →
# Restart-to-flip). ``load_config`` resolves the effective bool via
# :func:`_resolve_kv_ambient_from_sources`, installs it here via
# :func:`_install_kv_ambient_system_default_enabled`, and emits the
# one boot INFO line naming the resolved state (S13: the line is
# emitted AT CONFIG-RESOLUTION TIME — a lazy first-call emit would
# make quiet-daemon boot-log grep false-fail). The runtime gate
# (``daemon/services/context_messages.py::assemble_context_messages``)
# reads the cache via :func:`_resolve_kv_ambient_system_default_enabled`
# — flipping the env mid-flight has no effect until restart.
#
# Cache discipline (mirrors the Shape-B ``ENSEMBLE_WC_WAKE_ENQUEUE``
# precedent — instance_messaging.py:110-197 — for the caching half
# only; the CONFIG surface here is Shape A per decisions.md D5):
# ``None`` = cold (no ``load_config`` yet in this process — tests /
# programmatic boots). The cold path resolves ONCE from the env var
# directly (same vocabulary, SILENT — the boot INFO is owned by
# ``load_config``, never by the per-call accessor) so a direct
# assembler call without a boot neither crashes nor logs.
_KV_AMBIENT_SYSTEM_DEFAULT_ENABLED: bool | None = None


def _parse_kv_ambient_env_value(v: str) -> bool:
    """Parse a permissive ``ENSEMBLE_KV_AMBIENT_SYSTEM_DEFAULT_ENABLED``
    value to ``bool``.

    Accepts (case-insensitive, leading/trailing whitespace ignored):
    ``"0"`` / ``"false"`` / ``"no"`` / ``"off"`` → ``False``;
    ``"1"`` / ``"true"`` / ``"yes"`` / ``"on"`` → ``True``. Shares the
    module-level ``_PROACTIVE_TRUE_BOOLS`` / ``_PROACTIVE_FALSE_BOOLS``
    vocabularies (Risk 7 — one vocabulary, two consumers: this parser
    and the ``ContextMessagesConfig`` field validator).

    Any other non-empty string raises :class:`ValueError` with a
    message naming the bad value (caught by ``load_config`` and
    re-raised so the operator sees a clear boot failure).
    """
    s = v.strip().lower()
    if s in _PROACTIVE_FALSE_BOOLS:
        return False
    if s in _PROACTIVE_TRUE_BOOLS:
        return True
    raise ValueError(
        f"Invalid {ENSEMBLE_KV_AMBIENT_SYSTEM_DEFAULT_ENABLED} value "
        f"{v!r} — expected one of 0/false/no/off (disable) or "
        f"1/true/yes/on (enable)"
    )


def _resolve_kv_ambient_from_sources(
    yaml_value: Any,
    *,
    ens_value: str | None,
) -> bool:
    """Pure resolver for the ``context_messages`` KV-ambient kill-switch.

    Mirror of :func:`_resolve_proactive_enabled` (minus the legacy
    alias layer — this flag has no legacy alias). Explicit resolution
    for the SAME reason: pydantic-settings treats a passed-in init
    kwarg as taking priority over env vars, so a YAML
    ``kv_ambient_system_default_enabled: true`` would silently defeat
    an operator ``ENSEMBLE_KV_AMBIENT_SYSTEM_DEFAULT_ENABLED=0``
    kill-switch and weaken the incident-revert path. ``load_config``
    reads the env once, calls this function, and passes the resolved
    ``bool`` as an init kwarg so pydantic-settings never re-reads the
    env itself.

    Precedence (documented contract):

      1. ``ens_value`` (``ENSEMBLE_KV_AMBIENT_SYSTEM_DEFAULT_ENABLED``)
         — when SET and NON-EMPTY (empty/whitespace treated as UNSET
         per :func:`_clean_env_value`), wins outright.
      2. ``yaml_value`` (``context_messages.kv_ambient_system_default_enabled``)
         — when env is unset/empty, used as-is if it's already a
         ``bool``; parsed via :func:`_parse_kv_ambient_env_value` if
         it's a string.
      3. Default ``True`` (documented ON; decisions.md D8) — only
         reached when env is unset/empty AND yaml is absent or
         explicit ``None``.

    An operator typo on the kill-switch itself MUST NEVER brick boot
    via the empty-string crash class (W-1 precedent): a bare ``KEY=``
    line falls through to the yaml value (or the documented ON
    default); an unrecognized NON-empty value raises here so the
    typo is caught at startup with a flag-naming error.
    """
    ens_clean = _clean_env_value(ens_value)
    if ens_clean is not None:
        return _parse_kv_ambient_env_value(ens_clean)
    if isinstance(yaml_value, bool):
        return yaml_value
    if yaml_value is None:
        return True  # documented default ON
    if isinstance(yaml_value, str):
        if not yaml_value.strip():
            # Defensive — yaml shipped an empty string. Same as unset.
            return True
        return _parse_kv_ambient_env_value(yaml_value)
    # Anything else (int, etc.) — coerce via truthiness, mirroring
    # :func:`_resolve_proactive_enabled`.
    return bool(yaml_value)


def _install_kv_ambient_system_default_enabled(value: bool) -> None:
    """Install the resolved flag into the module cache (boot path).

    Called by ``load_config`` after the ``Config`` model is
    constructed — the installed value is the post-validation field
    value, so the boot log and the runtime gate can never disagree.
    Production callers only; tests use
    :func:`_reset_kv_ambient_for_tests` to go back to cold.
    """
    global _KV_AMBIENT_SYSTEM_DEFAULT_ENABLED
    _KV_AMBIENT_SYSTEM_DEFAULT_ENABLED = bool(value)


def _resolve_kv_ambient_system_default_enabled() -> bool:
    """Read the resolved KV-ambient kill-switch (no-arg, cached).

    This is the runtime gate's ONLY read path — the assembler imports
    it from this module and calls it per assembly, so it must be
    cheap and SILENT (the boot INFO line is owned by ``load_config``;
    this accessor never logs — S13 reviewer gate).

    Warm cache (``load_config`` already ran in this process): return
    the installed value. Restart-to-flip semantics — env changes
    mid-flight are invisible.

    Cold cache (tests / programmatic boots that never call
    ``load_config``): resolve ONCE from the env var directly — same
    permissive vocabulary as :func:`_parse_kv_ambient_env_value` — and
    cache the result. Unset / empty env → the documented ``True``
    default (an unrecognized non-empty value raises, matching the
    boot-path fail-loud posture).
    """
    global _KV_AMBIENT_SYSTEM_DEFAULT_ENABLED
    if _KV_AMBIENT_SYSTEM_DEFAULT_ENABLED is None:
        raw = os.environ.get(ENSEMBLE_KV_AMBIENT_SYSTEM_DEFAULT_ENABLED)
        if raw is None or not raw.strip():
            _KV_AMBIENT_SYSTEM_DEFAULT_ENABLED = True
        else:
            _KV_AMBIENT_SYSTEM_DEFAULT_ENABLED = _parse_kv_ambient_env_value(raw)
    return _KV_AMBIENT_SYSTEM_DEFAULT_ENABLED


def _reset_kv_ambient_for_tests() -> None:
    """Clear the cached kill-switch state so tests can re-resolve after
    mutating the env. Test-only — production code never invokes this
    (mirror of ``_reset_wc_wake_enqueue_for_tests``)."""
    global _KV_AMBIENT_SYSTEM_DEFAULT_ENABLED
    _KV_AMBIENT_SYSTEM_DEFAULT_ENABLED = None


# ── VSCode webview-CSP-rewrite kill-switch (Shape A) ────────────────────────
#
# Resolved-once cache (restart-to-flip; mirrors the
# ``ENSEMBLE_KV_AMBIENT_SYSTEM_DEFAULT_ENABLED`` / ``ENSEMBLE_WC_WAKE_ENQUEUE``
# Shape-A precedent). ``load_config`` resolves the effective bool via
# :func:`_resolve_vscode_webview_csp_fix_from_sources`, installs it here
# via :func:`_install_vscode_webview_csp_fix`, and emits the one boot
# INFO line naming the resolved state. The runtime gate
# (``daemon/routers/vscode_proxy.py::_buffer_and_maybe_rewrite_webview``,
# which reads :func:`_resolve_vscode_webview_csp_fix`) — flipping the
# env mid-flight has no effect until restart.
# flipping the env mid-flight has no effect until restart.
#
# Cache discipline: ``None`` = cold (no ``load_config`` yet in this
# process — tests / programmatic boots). The cold path resolves ONCE
# from the env var directly (same vocabulary as
# :func:`_parse_kv_ambient_env_value`) so a direct accessor call without
# a boot neither crashes nor logs. The boot INFO line is owned by
# ``load_config``, NEVER by the per-call accessor (S13 reviewer gate).
_VSCODE_WEBVIEW_CSP_FIX: bool | None = None


def _resolve_vscode_webview_csp_fix_from_sources(
    yaml_value: Any,
    *,
    ens_value: str | None,
) -> bool:
    """Pure resolver for the ``ENSEMBLE_VSCODE_WEBVIEW_CSP_FIX`` kill-switch.

    Mirrors :func:`_resolve_kv_ambient_from_sources` (Shape A; init-kwarg
    beats env inversion is the same trap class — pydantic-settings treats
    a passed-in init kwarg as taking priority over env vars, so a YAML
    ``vscode.webview_csp_fix: true`` would silently defeat an operator
    ``ENSEMBLE_VSCODE_WEBVIEW_CSP_FIX=0`` kill-switch and weaken the
    incident-revert path). ``load_config`` reads the env once, calls this
    function, and passes the resolved ``bool`` as an init kwarg so
    pydantic-settings never re-reads the env itself.

    Precedence (documented contract for the kill-switch):

      1. ``ens_value`` (``ENSEMBLE_VSCODE_WEBVIEW_CSP_FIX``) — when SET
         and NON-EMPTY (empty/whitespace treated as UNSET per
         :func:`_clean_env_value`), wins outright.
      2. ``yaml_value`` (``vscode.webview_csp_fix``) — when env is
         unset/empty, used as-is if it's already a ``bool``; parsed via
         :func:`_parse_kv_ambient_env_value` if it's a string.
      3. Default ``True`` (documented ON) — only reached when env is
         unset/empty AND yaml is absent or explicit ``None``.

    Empty-string normalization (W-1 precedent): a bare ``KEY=`` line in
    ``.env`` falls through to the yaml value (or the documented ON
    default); an unrecognized NON-empty value raises here so the typo is
    caught at startup with a flag-naming error.
    """
    ens_clean = _clean_env_value(ens_value)
    if ens_clean is not None:
        return _parse_kv_ambient_env_value(ens_clean)
    if isinstance(yaml_value, bool):
        return yaml_value
    if yaml_value is None:
        return True  # documented default ON
    if isinstance(yaml_value, str):
        if not yaml_value.strip():
            # Defensive — yaml shipped an empty string. Same as unset.
            return True
        return _parse_kv_ambient_env_value(yaml_value)
    # Anything else (int, etc.) — coerce via truthiness, mirroring
    # :func:`_resolve_kv_ambient_from_sources`.
    return bool(yaml_value)


def _resolve_critical_notes_llm_select(yaml_value: Any) -> bool:
    """Explicit resolver for the reserved ``critical_notes.llm_select`` knob.

    Mirror of the ``_resolve_compaction_model`` pattern, adapted to a
    knob that has NO env source: pydantic-settings gives a passed-in
    init kwarg priority over env vars (the inversion trap), so the
    value is resolved EXPLICITLY in ``load_config`` and handed to the
    model as a normalized bool instead of a raw ``None`` (an explicit
    yaml ``llm_select: null`` would otherwise raise ``bool_type`` and
    crash boot).

    N7 / D4 compliance: this knob — like every ``critical_notes.``
    knob — gets NO ``ENSEMBLE_*`` env var. ``CriticalNotesConfig`` is a
    plain ``BaseModel`` (not ``BaseSettings``), so no env binding exists
    at all; the only sources are config.yaml and the documented default
    (``False`` until Phase 3).

    Accepted inputs: ``bool`` passthrough; ``None`` / blank string →
    default ``False``; the shared permissive bool vocabulary
    (:data:`_PROACTIVE_TRUE_BOOLS` / :data:`_PROACTIVE_FALSE_BOOLS`)
    for string spellings; anything else raises so a yaml typo is caught
    at startup.
    """
    if isinstance(yaml_value, bool):
        return yaml_value
    if yaml_value is None:
        return False  # documented default — reserved knob, Phase 3
    if isinstance(yaml_value, str):
        s = yaml_value.strip().lower()
        if not s or s in _PROACTIVE_FALSE_BOOLS:
            return False
        if s in _PROACTIVE_TRUE_BOOLS:
            return True
    raise ValueError(
        f"Invalid critical_notes.llm_select value {yaml_value!r} — "
        f"expected a boolean (0/false/no/off or 1/true/yes/on)"
    )


def _resolve_vscode_binary_path(
    yaml_value: str | None,
    *,
    env_value: str | None,
) -> str | None:
    """Pure resolver for ``VSCODE_BINARY_PATH`` (string Shape A).

    Mirrors :func:`_resolve_compaction_model` /
    :func:`_resolve_vscode_webview_csp_fix_from_sources`: pydantic-settings
    gives a passed-in init kwarg priority over env vars, so the YAML
    ``vscode.binary_path`` passthrough in ``load_config`` silently defeated
    an operator ``VSCODE_BINARY_PATH`` (live-proven: a yaml
    ``binary_path: null`` init kwarg dead the env knob, and the manager
    fell back to ``shutil.which("code-server")`` — the deprecated brew
    binary — even with the env pointing at a standalone code-server).

    Precedence (documented contract):

      1. ``env_value`` (``VSCODE_BINARY_PATH``) — when SET and NON-EMPTY
         (empty/whitespace treated as UNSET per
         :func:`_clean_env_value`), wins outright — ALWAYS, including
         over a NON-null yaml value.
      2. ``yaml_value`` (``vscode.binary_path``) — when env is
         unset/empty, used as-is if non-blank.
      3. ``None`` — env unset AND yaml null/absent/blank: the manager
         (``vscode_server_manager._resolve_binary``) then PATH-looks-up
         via ``shutil.which`` (pre-existing fallback, unchanged).

    Pure function (no ``os.environ`` access): ``load_config`` reads the
    env once and passes the resolved string-or-``None`` as the init
    kwarg, so pydantic-settings never re-reads the env itself. String
    resolver — deliberately NOT the bool parser
    (:func:`_parse_kv_ambient_env_value`); only
    :func:`_clean_env_value` empty-string normalization is shared.

    The literal env name ``VSCODE_BINARY_PATH`` at the ``load_config``
    call site MUST stay in sync with ``VSCodeConfig`` (``env_prefix=
    "VSCODE_"`` + field ``binary_path``); the unit test pins both sides.
    """
    env_clean = _clean_env_value(env_value)
    if env_clean is not None:
        return env_clean
    if yaml_value is None:
        return None
    if isinstance(yaml_value, str) and not yaml_value.strip():
        # Defensive — yaml shipped an empty string. Same as unset.
        return None
    return yaml_value


def _install_vscode_webview_csp_fix(value: bool) -> None:
    """Install the resolved flag into the module cache (boot path).

    Called by ``load_config`` — the installed value is the
    post-validation field value, so the boot log and the runtime gate
    can never disagree. Production callers only; tests use
    :func:`_reset_vscode_webview_csp_fix_for_tests` to go back to cold.
    """
    global _VSCODE_WEBVIEW_CSP_FIX
    _VSCODE_WEBVIEW_CSP_FIX = bool(value)


def _resolve_vscode_webview_csp_fix() -> bool:
    """Read the resolved webview-CSP-fix kill-switch (no-arg, cached).

    This is the runtime gate's ONLY read path — the proxy imports it
    from this module and calls it per request (cheap), so it must be
    SILENT (the boot INFO line is owned by ``load_config``; this
    accessor never logs).

    Warm cache (``load_config`` already ran in this process): return
    the installed value. Restart-to-flip semantics — env changes
    mid-flight are invisible.

    Cold cache (tests / programmatic boots that never call
    ``load_config``): resolve ONCE from the env var directly — same
    permissive vocabulary as :func:`_parse_kv_ambient_env_value` — and
    cache the result. Unset / empty env → the documented ``True``
    default; an unrecognized non-empty value raises.
    """
    global _VSCODE_WEBVIEW_CSP_FIX
    if _VSCODE_WEBVIEW_CSP_FIX is None:
        raw = os.environ.get(ENSEMBLE_VSCODE_WEBVIEW_CSP_FIX)
        if raw is None or not raw.strip():
            _VSCODE_WEBVIEW_CSP_FIX = True
        else:
            _VSCODE_WEBVIEW_CSP_FIX = _parse_kv_ambient_env_value(raw)
    return _VSCODE_WEBVIEW_CSP_FIX


def _reset_vscode_webview_csp_fix_for_tests() -> None:
    """Clear the cached kill-switch state so tests can re-resolve after
    mutating the env. Test-only — production code never invokes this
    (mirror of ``_reset_kv_ambient_for_tests``)."""
    global _VSCODE_WEBVIEW_CSP_FIX
    _VSCODE_WEBVIEW_CSP_FIX = None


def resolve_injected_notes_absorb() -> bool:
    """Resolve the ``ENSEMBLE_INJECTED_NOTES_ABSORB`` kill-switch.

    Injected-notes hoisting fix follow-up. Governs the answered-note
    absorb contract in ``daemon/compaction.py`` — when ON (default), a
    bare-flag injected note with a later ``AIMessage`` joins the
    selectable pool and is absorbed into the compacted span; when OFF,
    the absorbed-id set is empty and EVERY bare-flag note returns to
    the legacy preserve-forever hoisting (the pre-fix two-bucket
    behavior). ``context_kind`` messages are permanent in BOTH states
    (different contract, not governed by this flag).

    Env-only resolver — deliberately NOT a ``CompactionConfig`` field:
    the flag is consulted at the single boundary site
    (``_injected_note_absorbed_ids``) at compaction time, and adding a
    pydantic-settings bool field without an explicit ``_resolve_*`` in
    ``load_config`` would reintroduce the init-kwarg-beats-env
    inversion trap (a YAML/init value silently defeating the operator
    kill-switch). Mirrors the ``ENSEMBLE_PROACTIVE_COMPACTION``
    falsy-parsing convention: empty/whitespace (bare ``KEY=`` in
    ``.env``) is treated as UNSET → documented ON default;
    ``0``/``false``/``no``/``off`` (any case) → OFF;
    ``1``/``true``/``yes``/``on`` (any case) → ON; any other
    non-empty string raises :class:`ValueError` naming the flag (the
    compaction path fails open and the typo is loud, never silently
    defaulted).

    Not coupled to ``ENSEMBLE_PROACTIVE_COMPACTION`` — that flag arms
    the auto-trigger ladder (P1/P1b); this one flips the absorb
    contract itself.
    """
    raw = _clean_env_value(os.environ.get("ENSEMBLE_INJECTED_NOTES_ABSORB"))
    if raw is None:
        return True  # documented default ON
    s = raw.strip().lower()
    if s in _PROACTIVE_FALSE_BOOLS:
        return False
    if s in _PROACTIVE_TRUE_BOOLS:
        return True
    raise ValueError(
        f"Invalid ENSEMBLE_INJECTED_NOTES_ABSORB value {raw!r} — expected "
        f"one of 0/false/no/off (disable) or 1/true/yes/on (enable)"
    )


# Emit-once guard for the ``spawn_intelligence_tier_high_model`` boot
# WARNING (daemon/config.py:3254-3264). The boot path invokes
# ``load_config`` twice (daemon/api.py:245 lifespan startup +
# daemon/services/attestation_resolver.py:513 judge-model boot-log
# resolution); both calls re-enter the WARNING emit. Ops grep-count
# WARNINGs as health signals — a permanent 2x count breaks exactly-N
# checks. Mirrors the sibling precedent ``_allowed_models_deprecation_warned``
# at daemon/config.py:2309 (same module-level flag checked-and-set idiom).
_spawn_intelligence_tier_boot_warned = False


# db-backed-settings P1 (iteration-003, shape (a)) — raw-limits module
# accessor. The PROCESSED limits-section dict is captured inside
# ``load_config`` BELOW, BEFORE the pydantic merge, and exposed via
# :func:`raw_yaml_limits`. The settings resolver
# (daemon/services/settings_service.py) uses it to read the yaml tier
# as the RAW FILE LITERAL (present = literally in the file, absent
# otherwise) — the pydantic-merged Config field can NEVER serve this
# role because it cannot distinguish a yaml literal from the field
# default. Precedent: the ``_install_service_tool_enabled`` module-
# cache + getter idiom. This accessor is the ONLY config.py change
# the db-backed-settings commission carries.
_RAW_YAML_LIMITS: Dict[str, Any] | None = None
_RAW_YAML_DECISION: Dict[str, Any] | None = None
_RAW_YAML_SERVICES: Dict[str, Any] | None = None


def raw_yaml_limits() -> Dict[str, Any] | None:
    """Return the RAW processed ``limits`` section dict from the most
    recent :func:`load_config` call in this process, or ``None`` when
    the loaded file had no ``limits`` section (or ``load_config`` has
    not run). Values are pre-pydantic-merge literals (post env-var
    interpolation) — consumers must validate before use. Read-only
    evidence accessor: nobody mutates the returned dict on the
    module's behalf (the copy is taken at capture time)."""
    return _RAW_YAML_LIMITS


def raw_yaml_decision() -> Dict[str, Any] | None:
    """Return the RAW processed ``decision`` section dict from the most
    recent :func:`load_config` call in this process, or ``None`` when
    the loaded file had no ``decision`` section (or ``load_config`` has
    not run)."""
    return _RAW_YAML_DECISION


def raw_yaml_services() -> Dict[str, Any] | None:
    """Return the RAW processed ``services`` section dict from the most
    recent :func:`load_config` call in this process, or ``None`` when
    the loaded file had no ``services`` section (or ``load_config`` has
    not run). Values are pre-pydantic-merge literals (post env-var
    interpolation) — consumers must validate before use. Read-only
    evidence accessor: nobody mutates the returned dict on the
    module's behalf (the copy is taken at capture time). Consumed by
    the settings resolver's yaml tier for the managed keys whose
    config_path lives under ``services`` (the S2 legacy-conversion kill
    switch)."""
    return _RAW_YAML_SERVICES


def load_config(config_path: str | None = None) -> Config:
    """
    Load configuration from YAML file with environment variable substitution.

    Args:
        config_path: Path to config file. If None, uses ENSEMBLE_CONFIG env var
                    or defaults to ./config.yaml

    Returns:
        Validated Config instance

    Raises:
        FileNotFoundError: If config file does not exist
        ValueError: If config file is invalid
    """
    # Warn-once deprecation notice for the removed allowlist env var
    warn_deprecated_reasoning_echo_env()

    # Determine config file path
    if config_path is None:
        config_path = os.environ.get("ENSEMBLE_CONFIG", "./config.yaml")

    config_file = Path(config_path)

    if not config_file.exists():
        raise FileNotFoundError(
            f"Config file not found: {config_path}. "
            "Set ENSEMBLE_CONFIG environment variable or create config.yaml"
        )

    # Read and parse YAML
    try:
        with open(config_file, "r", encoding="utf-8") as f:
            raw_config = yaml.safe_load(f)
    except yaml.YAMLError as e:
        raise ValueError(f"Failed to parse config file: {e}")

    if raw_config is None:
        raise ValueError("Config file is empty")

    # Substitute environment variables
    processed_config = substitute_env_vars(raw_config)

    # Build nested dict for Pydantic
    config_dict: Dict[str, Any] = {}

    # Review-council follow-up MAJOR 2 — hoist the
    # ``ENSEMBLE_VSCODE_WEBVIEW_CSP_FIX`` env read to the top level
    # so it applies whether or not the yaml has a ``vscode:``
    # section. Pydantic natively binds ``VSCODE_WEBVIEW_CSP_FIX`` via
    # ``VSCodeConfig.env_prefix="VSCODE_"`` — it does NOT bind the
    # ``ENSEMBLE_*`` form — so a section-less custom config would
    # silently ignore the documented kill-switch and break the
    # incident-revert path. The hoisted value is consumed inside
    # the ``if "vscode" in processed_config:`` guard below; we ALSO
    # feed it through to the field default via
    # ``VSCodeConfig.webview_csp_fix`` so section-less configs
    # still honour the env override at pydantic-init time.
    _resolved_vscode_webview_csp_fix_env_value: str | None = (
        os.environ.get(ENSEMBLE_VSCODE_WEBVIEW_CSP_FIX)
    )

    # Resolve the OPENAI_SELECTABLE_MODELS / OPENAI_ALLOWED_MODELS
    # precedence chain for ``llm.allowed_models``. The shipped
    # config.yaml inlines the default in its interpolation
    # (``${OPENAI_SELECTABLE_MODELS:-agentic,coding,vision,img-gen,decision}``),
    # so the YAML layer hands us either the new-var value or that
    # default — not an empty string. We still need explicit precedence
    # here (and an os.environ check for the legacy name) so:
    #   * both vars set → new wins, no warning
    #   * only legacy set → legacy wins + one-shot warning
    #   * neither set → documented default
    #     ("agentic","coding","vision","img-gen","decision") + one-shot
    #     default-applied WARNING naming the list
    # The "neither set" branch is defense-in-depth: it only fires when
    # a custom/programmatic yaml (or direct resolver call) presents
    # an empty yaml_value.
    # ``warn_deprecated_allowed_models_env`` is called HERE on the
    # "old-var-is-effective" branch (via the resolver callback), and
    # ALSO from the startup entry points (daemon/__main__.py,
    # daemon/api.py) so a fresh process that only goes through the
    # startup path (rare — load_config normally precedes those sites)
    # still gets the warning. The module-level guards
    # (``_allowed_models_deprecation_warned`` /
    # ``_default_allowed_models_warned``) make the second-and-subsequent
    # calls silent.
    # The default-applied WARNING is fired here (NOT in
    # ``_resolve_allowed_models``) because the resolver is a pure
    # function that does no ``os.environ`` access — its job is the
    # pure precedence chain. The default-applied decision is made by
    # inspecting ``os.environ`` directly here, mirroring the
    # ``warn_default_allowed_models_applied`` env-check. This way
    # the YAML-interpolated default (indistinguishable from an
    # operator-hardcoded value at the resolver layer) does NOT
    # trigger a spurious WARNING — only the true "no env var" case
    # does.
    # See ``_resolve_allowed_models`` for the full contract.
    llm_config: Dict[str, Any] = {}
    if "llm" in processed_config:
        llm_config = processed_config["llm"].copy()
    resolved_allowed = _resolve_allowed_models(
        llm_config.get("allowed_models", ""),
        new_var=os.environ.get("OPENAI_SELECTABLE_MODELS"),
        old_var=os.environ.get("OPENAI_ALLOWED_MODELS"),
        on_legacy=warn_deprecated_allowed_models_env,
    )
    llm_config["allowed_models"] = resolved_allowed
    # Default-applied WARNING (sel-default-20260927): fires exactly once
    # per process when neither env var is set. The resolver decided the
    # value (it may be the YAML-inlined default OR the constant fallback
    # for a custom yaml), but the WARNING gate is the env-check here so
    # we never false-positive on an operator-hardcoded YAML value.
    if (
        _clean_env_value(os.environ.get("OPENAI_SELECTABLE_MODELS")) is None
        and _clean_env_value(os.environ.get("OPENAI_ALLOWED_MODELS")) is None
    ):
        warn_default_allowed_models_applied()
    # Feature #1 (spawn-time intelligence override) — single ``os.environ``
    # read at boot (A6 hard rule: per-spawn reads FORBIDDEN to avoid
    # split-brain with the ``allowed_models`` boot snapshot above). The
    # resolved value is installed as ``llm.spawn_intelligence_tier_high_model``
    # for the tool layer (``manager.config.llm.spawn_intelligence_tier_high_model``).
    spawn_intelligence_tier_high_model = _resolve_intelligence_tier_high_model(
        os.environ.get("SPAWN_INTELLIGENCE_TIER_HIGH_MODEL"),
    )
    llm_config["spawn_intelligence_tier_high_model"] = spawn_intelligence_tier_high_model
    # R-A6 boot WARNING (owner-ratified 2026-09-14; W4 verbatim pin):
    # if the resolved tier-default is NOT in the boot-snapshot
    # ``allowed_models``, emit ONE WARNING so operators can re-point
    # the env var. WARNING, NOT boot-fail — the mismatch is semantic
    # (well-formed string, wrong list), not malformed. Per-spawn loud
    # ``ValueError`` remains the parent-facing contract (D2).
    # NOTE: ``llm_config["allowed_models"]`` is the pre-pydantic raw value
    # (CSV string from YAML interpolation or list from env); use the
    # shared parser to mirror what pydantic's field validator will do.
    _allowed_raw = llm_config.get("allowed_models")
    _parsed_allowed_for_warn = _parse_csv_or_json_list(_allowed_raw)
    # Emit-once guard (D-1): the boot path runs ``load_config`` twice
    # (daemon/api.py:245 + daemon/services/attestation_resolver.py:513);
    # the WARNING must still fire exactly once per process. Mirrors the
    # sibling precedent at :2309 (``_allowed_models_deprecation_warned``).
    global _spawn_intelligence_tier_boot_warned
    if not _spawn_intelligence_tier_boot_warned and (
        _parsed_allowed_for_warn
        and spawn_intelligence_tier_high_model not in _parsed_allowed_for_warn
    ):
        _spawn_intelligence_tier_boot_warned = True
        logger.warning(
            "[Config] spawn_intelligence_tier_high_model resolves to '%s', "
            "which is NOT in allowed_models %s; model_tier='high' spawns "
            "will raise until the env is re-pointed.",
            spawn_intelligence_tier_high_model,
            _parsed_allowed_for_warn,
        )
    config_dict["llm"] = llm_config
    if "daemon" in processed_config:
        config_dict["daemon"] = processed_config["daemon"]
    # db-backed-settings P1 — capture the RAW processed limits-section
    # dict BEFORE the pydantic merge (the merged field cannot
    # distinguish a yaml literal from a field default). Exposed via
    # :func:`raw_yaml_limits`; consumed by the settings resolver's
    # yaml tier. Copy taken so later mutation of processed_config
    # cannot rewrite history.
    global _RAW_YAML_LIMITS
    global _RAW_YAML_DECISION
    global _RAW_YAML_SERVICES
    raw_limits_section = processed_config.get("limits")
    _RAW_YAML_LIMITS = (
        dict(raw_limits_section) if isinstance(raw_limits_section, dict) else None
    )
    raw_decision_section = processed_config.get("decision")
    _RAW_YAML_DECISION = (
        dict(raw_decision_section) if isinstance(raw_decision_section, dict) else None
    )
    raw_services_section = processed_config.get("services")
    _RAW_YAML_SERVICES = (
        dict(raw_services_section) if isinstance(raw_services_section, dict) else None
    )
    if "limits" in processed_config:
        config_dict["limits"] = processed_config["limits"]
    if "persistence" in processed_config:
        config_dict["persistence"] = processed_config["persistence"]
    if "agents" in processed_config:
        config_dict["agents"] = processed_config["agents"]
    # sonic-preflight (2026-12-05): the provider-permission gate section.
    # Passed through ONLY when present (the job_system / scheduling /
    # engine pattern) so the ENV tier stays canonical for absent keys.
    # The ENV tier wins over this yaml tier — resolved INSIDE the model
    # (SonicPreflightConfig.settings_customise_sources), so a hand-edited
    # yaml literal can never shadow the env knob.
    if "sonic_preflight" in processed_config:
        config_dict["sonic_preflight"] = processed_config["sonic_preflight"]

    # Handle queue config with env var priority for discard_on_startup
    queue_config: Dict[str, Any] = {}
    if "queue" in processed_config:
        queue_config = processed_config["queue"].copy()

    # Env var QUEUE_DISCARD_ON_STARTUP has highest priority
    if "QUEUE_DISCARD_ON_STARTUP" in os.environ:
        env_val = os.environ["QUEUE_DISCARD_ON_STARTUP"].lower()
        queue_config["discard_on_startup"] = env_val in ("true", "1", "yes")

    config_dict["queue"] = queue_config

    # Handle persistence config - env vars take priority over YAML
    # This allows dev.sh to override paths via PERSISTENCE_DB_PATH.
    persistence_config: Dict[str, Any] = {}
    if "persistence" in processed_config:
        persistence_config = processed_config["persistence"].copy()
    if "PERSISTENCE_DB_PATH" in os.environ:
        persistence_config["db_path"] = os.environ["PERSISTENCE_DB_PATH"]
    else:
        persistence_config.setdefault("db_path", "./data/instances.db")
    # ``checkpointer_db_path`` was removed (see PersistenceConfig above).
    # Silently drop it from the YAML dict so old configs keep loading.
    for _rk in RETIRED_CONFIG_KEYS.get("persistence", ()):
        persistence_config.pop(_rk, None)
    config_dict["persistence"] = persistence_config

    # compaction.model precedence (env COMPACTION_MODEL > yaml
    # compaction.model > unset) is resolved EXPLICITLY here, not left to
    # pydantic layering: a plain passthrough of the YAML ``compaction``
    # dict would pass ``model`` as an init kwarg, and pydantic-settings
    # gives init kwargs priority over env vars — silently inverting the
    # documented order. The section is now ALWAYS present in
    # ``config_dict`` so an env-only deployment (no ``compaction:`` key
    # in yaml) still resolves ``COMPACTION_MODEL``. See
    # ``_resolve_compaction_model`` for the contract.
    compaction_config: Dict[str, Any] = {}
    if "compaction" in processed_config:
        compaction_config = processed_config["compaction"].copy()
    compaction_config["model"] = _resolve_compaction_model(
        compaction_config.get("model", ""),
        env_value=os.environ.get("COMPACTION_MODEL"),
    )

    # agent-snapshot v1 — PR2 — SNAPSHOT_MODEL precedence chain.
    # Env-only override (design-exploration.md §2.3 item 4 / feasibility-notes
    # §A.3): the snapshot service's summarizer calls consult this resolver
    # BEFORE the compaction-model chain, so an operator who pinned the
    # cheap compaction tier gets cheap snapshot calls by default. Bare
    # ``""`` does NOT fall through to the session model — the snapshot
    # chain resolver continues to the compaction chain on empty,
    # preserving the documented chain ``SNAPSHOT_MODEL > COMPACTION_MODEL
    # > session model`` even when both env and yaml overrides are unset
    # (because ``_resolve_compaction_model`` returns ``""`` → snapshot
    # chain continues to "session model" semantics).
    #
    # Install pattern mirrors :func:`_install_vscode_webview_csp_fix`:
    # the boot path reads the env ONCE, hands the resolved string to
    # the module cache, and runtime callers read the cached value. No
    # per-snapshot re-reads of ``os.environ`` (cost model: cheap, but
    # never gratuitous).
    _install_snapshot_model_for_boot(os.environ.get("SNAPSHOT_MODEL"))

    # Cycle 2 (proactive-compaction-fix review W-1 + W-2) — explicit
    # resolution for ``proactive_enabled`` mirrors
    # ``_resolve_compaction_model`` above. pydantic-settings treats an
    # init kwarg as beating the env var, so a YAML
    # ``proactive_enabled: true`` would silently defeat an operator
    # ``ENSEMBLE_PROACTIVE_COMPACTION=0`` kill-switch and weaken the
    # incident-revert path. Resolving in load_config passes the
    # effective bool as an init kwarg; pydantic-settings never
    # re-reads the env. The resolver also normalizes a bare ``KEY=``
    # in .env (empty string) to the documented default — the
    # previously-unhandled crash on ``ENSEMBLE_PROACTIVE_COMPACTION=``
    # (W-1) is fixed here. See ``_resolve_proactive_enabled`` for the
    # precedence + empty-string normalization contract.
    compaction_config["proactive_enabled"] = _resolve_proactive_enabled(
        compaction_config.get("proactive_enabled"),
        ens_value=os.environ.get("ENSEMBLE_PROACTIVE_COMPACTION"),
        cpe_value=os.environ.get("COMPACTION_PROACTIVE_ENABLED"),
    )
    # Compact-note lane (prompt_reload(compact, compact_note)) — explicit
    # resolution for the lane knob, mirroring the resolvers above. The
    # init-kwarg-beats-env inversion would otherwise let a YAML
    # ``compaction.compact_note_max_chars`` defeat an operator's env
    # override. The resolved value is handed back as an init kwarg;
    # pydantic-settings never re-reads the env itself. See
    # ``_resolve_compact_note_max_chars`` for the contract.
    compaction_config["compact_note_max_chars"] = _resolve_compact_note_max_chars(
        compaction_config.get("compact_note_max_chars"),
        env_value=os.environ.get("COMPACTION_COMPACT_NOTE_MAX_CHARS"),
    )
    # kv-ambient C2 (kv-ambient-awareness-fix) — explicit resolution
    # for ``context_messages.kv_ambient_system_default_enabled``
    # mirrors ``_resolve_proactive_enabled`` directly above
    # (init-kwarg-beats-env inversion + empty-string normalization).
    # The section is ALWAYS present in ``config_dict`` so an env-only
    # deployment (no ``context_messages:`` key in yaml) still
    # resolves the kill-switch. See ``_resolve_kv_ambient_from_sources``
    # for the precedence + empty-string contract.
    context_messages_config: Dict[str, Any] = {}
    if "context_messages" in processed_config:
        context_messages_config = processed_config["context_messages"].copy()
    context_messages_config["kv_ambient_system_default_enabled"] = (
        _resolve_kv_ambient_from_sources(
            context_messages_config.get("kv_ambient_system_default_enabled"),
            ens_value=os.environ.get(
                ENSEMBLE_KV_AMBIENT_SYSTEM_DEFAULT_ENABLED
            ),
        )
    )
    config_dict["context_messages"] = context_messages_config

    # critical-notes-retrieval Phase 1 (D4): the section is ALWAYS
    # present in ``config_dict`` so an env-free deployment (no
    # ``critical_notes:`` key in yaml) gets the documented defaults.
    # ``llm_select`` is resolved EXPLICITLY (mirroring the resolvers
    # above) so a yaml ``null`` normalizes to the reserved default
    # instead of crashing pydantic bool validation. There is NO env
    # read here BY DESIGN — D4: no ``ENSEMBLE_*`` env var exists for
    # any knob in this section (see CriticalNotesConfig docstring).
    critical_notes_config: Dict[str, Any] = {}
    raw_critical_notes = processed_config.get("critical_notes")
    if raw_critical_notes is None:
        # Section absent — fall through to documented defaults below
        # (test_section_absent_yields_documented_defaults pins this).
        pass
    elif isinstance(raw_critical_notes, dict):
        # Drop null values so partial yaml sections (``key:`` with no
        # value) fall through to documented defaults rather than
        # crashing nested-model validation (skill_evolution/blueprint
        # None-strip precedent). A section that is present but entirely
        # null (``critical_notes:`` with no keys) is treated as absent.
        critical_notes_config = {
            k: v for k, v in raw_critical_notes.items() if v is not None
        }
    else:
        # Loud guard (2026-09-15): a non-dict ``critical_notes:`` section
        # (e.g. ``critical_notes: 5`` or a bare string) used to silently
        # fall through to defaults — masking an operator typo. Match the
        # crash-loud idiom of sibling config sections: name the offending
        # value so the operator sees the actual misconfiguration. Absent
        # / None still yields documented defaults above.
        raise ValueError(
            f"config.critical_notes must be a mapping (got "
            f"{type(raw_critical_notes).__name__}: {raw_critical_notes!r}). "
            f"Fix the yaml — e.g. ``critical_notes:\\n  core_cap: 8``."
        )
    critical_notes_config["llm_select"] = _resolve_critical_notes_llm_select(
        critical_notes_config.get("llm_select")
    )
    config_dict["critical_notes"] = critical_notes_config

    # OAuth2 auth section (phase1-plan T1.1/T1.4): yaml passthrough with
    # the house None-strip (skill_evolution/blueprint precedent — a yaml
    # ``key: null`` must not shadow the env var via the
    # init-kwarg-beats-env inversion). ``enabled`` gets an EXPLICIT
    # env-over-yaml resolution (QUEUE_DISCARD_ON_STARTUP precedent):
    # the shipped config.yaml carries ``auth.enabled: false`` as an
    # active key, and a bare passthrough would make that init kwarg
    # silently defeat an operator's ENSEMBLE_AUTH_ENABLED=true.
    auth_config: Dict[str, Any] = {}
    raw_auth = processed_config.get("auth")
    if raw_auth is not None:
        if not isinstance(raw_auth, dict):
            # Loud guard, critical_notes precedent: a non-dict auth
            # section (``auth: 5``) must not silently fall through to
            # defaults — name the offending value.
            raise ValueError(
                f"config.auth must be a mapping (got "
                f"{type(raw_auth).__name__}: {raw_auth!r}). "
                f"Fix the yaml — e.g. ``auth:\\n  enabled: false``."
            )
        auth_config = {k: v for k, v in raw_auth.items() if v is not None}
    _env_auth_enabled = _clean_env_value(os.environ.get("ENSEMBLE_AUTH_ENABLED"))
    if _env_auth_enabled is not None:
        auth_config["enabled"] = _env_auth_enabled.lower() in (
            "true", "1", "yes", "on",
        )
    config_dict["auth"] = auth_config
    # Boot-time validation for the injected-notes absorb kill-switch
    # (``ENSEMBLE_INJECTED_NOTES_ABSORB``). The resolver is read-at-call by
    # ``daemon/compaction.py::_injected_note_absorbed_ids``; invoking it
    # here on every ``load_config`` makes any unrecognized value (e.g.
    # ``purple``) raise during daemon startup with the flag-naming
    # ValueError, so the mid-flight CLE recovery turn can never inherit a
    # garbage env. Mirrors the ``_resolve_proactive_enabled`` /
    # ``_resolve_compaction_model`` precedent above — env-only, deliberately
    # NOT a ``CompactionConfig`` field (re-adding it as a pydantic bool
    # would reintroduce the init-kwarg-beats-env inversion trap this call
    # site was carved out to avoid; see ``resolve_injected_notes_absorb``
    # docstring). The resolver's return is discarded — the side effect
    # (raising on bad input) is the contract; read-at-call in
    # ``daemon/compaction.py`` is the live source.
    resolve_injected_notes_absorb()
    config_dict["compaction"] = compaction_config
    if "slash_commands" in processed_config:
        # Phase 1 / WS-7: operators may set SLASH_COMMANDS_* via YAML; let
        # the nested section fall through to ``SlashCommandConfig`` so the
        # ``SLASH_COMMANDS_*`` env-var prefix still wins (default-factory
        # would otherwise shadow YAML → env precedence; mirroring the
        # ``blueprint`` / ``skill_evolution`` None-strip pattern keeps the
        # order intentional and grep-able).
        sc_raw = processed_config["slash_commands"]
        config_dict["slash_commands"] = {
            k: v for k, v in sc_raw.items() if v is not None
        }
    if "services" in processed_config:
        # service-tool Phase 1 (1.C.10): the three ENSEMBLE_SERVICE_TOOL_*
        # env reads sit at TOP LEVEL — they run whether or not the yaml
        # carries a ``services:`` section (section-absent review-MAJOR-2
        # class: an env-only deployment must still see the operator
        # kill-switch). The resolved values are injected into
        # ``services_config`` (below) as init kwargs so pydantic-settings
        # never re-reads the env (init-kwarg-beats-env inversion trap).
        services_config: Dict[str, Any] = dict(processed_config["services"]) \
            if isinstance(processed_config["services"], dict) else {}
    else:
        services_config = {}
    # The engine-arc dead-knob sweep (T1.12) retired these two ServicesConfig
    # fields. ServicesConfig runs extra="forbid", so a deployed config still
    # carrying either would fail validation at boot — drop them so old
    # configs keep loading (same precedent as the persistence pop above).
    for _rk in RETIRED_CONFIG_KEYS.get("services", ()):
        services_config.pop(_rk, None)
    # Extract the yaml-side values (nested ``service_tool:`` block for
    # enabled/max_concurrent; the flat A8-named interval field).
    _st_yaml_block = services_config.get("service_tool")
    _st_yaml_block = _st_yaml_block if isinstance(_st_yaml_block, dict) else {}
    services_config["service_tool"] = {
        "enabled": _resolve_service_tool_enabled(
            os.environ.get(ENSEMBLE_SERVICE_TOOL_ENABLED),
            _st_yaml_block.get("enabled"),
        ),
        "max_concurrent": _resolve_service_tool_max_concurrent(
            os.environ.get(ENSEMBLE_SERVICE_TOOL_MAX_CONCURRENT),
            _st_yaml_block.get("max_concurrent"),
        ),
    }
    services_config["service_tool_reconcile_interval_seconds"] = (
        _resolve_service_tool_reconcile_interval(
            os.environ.get(ENSEMBLE_SERVICE_TOOL_RECONCILE_INTERVAL),
            services_config.get("service_tool_reconcile_interval_seconds"),
        )
    )
    # P0.5 fix: pass-through for orphan_watcher + husk_recovery intervals.
    if "orphan_watcher_sweep_interval_seconds" not in services_config:
        services_config["orphan_watcher_sweep_interval_seconds"] = int(
            os.environ.get(
                "SERVICES_ORPHAN_WATCHER_SWEEP_INTERVAL_SECONDS", "90"
            )
        )
    else:
        services_config["orphan_watcher_sweep_interval_seconds"] = int(
            os.environ.get(
                "SERVICES_ORPHAN_WATCHER_SWEEP_INTERVAL_SECONDS",
                services_config["orphan_watcher_sweep_interval_seconds"],
            )
        )
    if "husk_recovery_interval_seconds" not in services_config:
        services_config["husk_recovery_interval_seconds"] = int(
            os.environ.get("SERVICES_HUSK_RECOVERY_INTERVAL_SECONDS", "300")
        )
    else:
        services_config["husk_recovery_interval_seconds"] = int(
            os.environ.get(
                "SERVICES_HUSK_RECOVERY_INTERVAL_SECONDS",
                services_config["husk_recovery_interval_seconds"],
            )
        )
    config_dict["services"] = services_config
    if "job_system" in processed_config:
        config_dict["job_system"] = processed_config["job_system"]
    if "scheduling" in processed_config:
        # Scheduling knobs default from env (ENSEMBLE_SCHEDULING_*); mirror
        # the job_system / mcp_pool pattern — only pass through when the
        # yaml carries the section so pydantic-settings' env source stays
        # the canonical resolver for absent keys.
        config_dict["scheduling"] = processed_config["scheduling"]
    if "engine" in processed_config:
        # engine-arc P1 (T1.6 / AC4): EngineConfig knobs default from env
        # (ENSEMBLE_ENGINE_*). The section is passed through only when the
        # yaml carries it (the job_system / scheduling shape) — BUT a
        # plain passthrough would invert the documented precedence:
        # pydantic-settings gives INIT KWARGS priority over env vars, so a
        # yaml literal would shadow a live ENSEMBLE_ENGINE_* override
        # (the "init-kwarg-beats-env" inversion trap the compaction /
        # service_tool resolve sites were carved out to avoid). AC4
        # requires "a yaml engine: section is honored AND an env value
        # still wins on a present key", so any yaml key whose
        # ENSEMBLE_ENGINE_<KEY> env var is SET is dropped here and left to
        # the env source. Absent keys keep the yaml value; a wholly absent
        # section keeps pydantic defaults.
        _raw_engine = processed_config["engine"]
        engine_config: Dict[str, Any] = (
            dict(_raw_engine) if isinstance(_raw_engine, dict) else {}
        )
        for _engine_key in list(engine_config):
            if f"ENSEMBLE_ENGINE_{_engine_key.upper()}" in os.environ:
                engine_config.pop(_engine_key, None)
        config_dict["engine"] = engine_config
    if "mcp_pool" in processed_config:
        config_dict["mcp_pool"] = processed_config["mcp_pool"]
    # Live-views max_media_bytes resolution (D2): env >
    # yaml live_views.max_media_bytes > 2 GiB default. Always
    # inject so the init-kwarg-beats-env inversion cannot occur
    # (pydantic-settings env source must not win over the
    # resolved value).
    _lv_yaml_block = processed_config.get("live_views")
    _lv_yaml_block = _lv_yaml_block if isinstance(_lv_yaml_block, dict) else {}
    _lv_yaml_max = _lv_yaml_block.get("max_media_bytes")
    _lv_resolved_max = _resolve_live_views_max_media_bytes(
        os.environ.get(ENSEMBLE_LIVE_VIEWS_MAX_MEDIA_BYTES),
        _lv_yaml_max,
    )
    _cleaned_env = _clean_env_value(
        os.environ.get(ENSEMBLE_LIVE_VIEWS_MAX_MEDIA_BYTES)
    )
    if _cleaned_env is not None:
        _lv_source = "env"
    elif _lv_yaml_max is not None and not (
        isinstance(_lv_yaml_max, str) and not _lv_yaml_max.strip()
    ):
        _lv_source = "yaml"
    else:
        _lv_source = "default"
    logger.info(
        "[LiveViews] max_media_bytes=%d (source=%s)",
        _lv_resolved_max,
        _lv_source,
    )
    live_views_config: dict = dict(_lv_yaml_block)
    # strip None-valued keys
    for _k in [k for k, v in live_views_config.items() if v is None]:
        del live_views_config[_k]
    live_views_config["max_media_bytes"] = _lv_resolved_max

    # ─────────────────────────────────────────────────────────────────
    # ENSEMBLE-53 (third commit): the STANDALONE BIND's TIER — ENV ONLY.
    #
    # THE BIND HOST/PORT ARE THE STANDALONE'S PER-PROCESS KNOBS, so they
    # come from the ENVIRONMENT only: the install ``config.yaml`` is the
    # one file BOTH processes share, so it cannot be the per-process
    # channel for a per-process knob. The yaml's ``live_views`` block
    # lands as pydantic INIT KWARGS, which BEAT env (measured on this
    # venv) ⇒ a ``config.yaml`` copied from another host (carrying
    # ``0.0.0.0``) would silently move the PUBLIC SURFACE onto every
    # interface, defeating the operator's unit-level LAN bind.
    #
    # THE MECHANISM (the max_media_bytes shape): RESOLVE, then INJECT.
    # The yaml's bind keys are DROPPED from the block and the RESOLVED
    # value is injected in their place ⇒ the yaml value is structurally
    # UNABLE to reach the field, and the init-kwarg-beats-env inversion
    # cannot occur (the injected value IS the env's value).
    # ─────────────────────────────────────────────────────────────────
    _lv_bind_host = _resolve_standalone_bind_host(
        os.environ.get(ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST),
        _lv_yaml_block.get("standalone_bind_host"),
    )
    _lv_bind_port = _resolve_standalone_bind_port(
        os.environ.get(ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT),
        _lv_yaml_block.get("standalone_bind_port"),
    )
    for _key, _env_name, _res in (
        ("standalone_bind_host", ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST, _lv_bind_host),
        ("standalone_bind_port", ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT, _lv_bind_port),
    ):
        _ignored = _res.ignored_yaml
        if _ignored is None or (
            isinstance(_ignored, str) and not _ignored.strip()
        ):
            # nothing to report — the yaml carries nothing for this key
            continue
        logger.warning(
            "[LiveViews] the install config.yaml carries live_views.%s (%r) "
            "— it is IGNORED: the bind is honoured ONLY from the ENV tier "
            "(%s), because the install yaml is SHARED by the main and the "
            "standalone (a yaml value can never tell the two apart) and its "
            "live_views block would BEAT the env var. The bind resolves to "
            "%r (source=%s) — the read sites fall back to the MAIN's bind.",
            _key,
            _ignored,
            _env_name,
            _res.value,
            _res.source,
        )
    live_views_config.pop("standalone_bind_host", None)
    live_views_config.pop("standalone_bind_port", None)
    live_views_config["standalone_bind_host"] = _lv_bind_host.value
    live_views_config["standalone_bind_port"] = _lv_bind_port.value
    logger.info(
        "[LiveViews] standalone bind host=%s port=%s (source=%s) — the ENV "
        "tier is the ONLY tier for the bind",
        _lv_bind_host.value,
        _lv_bind_port.value,
        _lv_bind_host.source,
    )

    # ─────────────────────────────────────────────────────────────────
    # ENSEMBLE-53 (third commit): the TRUSTED FRONT's TIER — the ENV
    # WINS; the yaml MAY serve as the SHARED DEFAULT.
    #
    # Both processes sit behind the SAME edge, so a shared default is
    # coherent — and the MAIN's unit is NOT this lane's artifact, so
    # making the anchor environment-only would silently strip the XFF
    # trust from the MAIN. ⇒ the yaml tier is consulted ONLY when the
    # env tier is SILENT; when both are present and DISAGREE, the env
    # wins and the disagreement is reported with BOTH values named.
    #
    # The comparison is on the PARSED bools (pydantic's own coercion),
    # never on the raw strings.
    # ─────────────────────────────────────────────────────────────────
    _lv_trusted_front = _resolve_live_views_trusted_front(
        os.environ.get(ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT),
        _lv_yaml_block.get("trusted_front"),
    )
    if _lv_trusted_front.env_malformed:
        logger.warning(
            "[LiveViews] the ENV tier's %s value (%r) is NOT a valid "
            "boolean — it is IGNORED (the accepted spellings are "
            "1/true/yes/on/t/y and 0/false/no/off/f/n, case-insensitive). "
            "The trusted_front anchor resolves from source=%s.",
            ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT,
            _lv_trusted_front.env_raw,
            _lv_trusted_front.source,
        )
    if (
        _lv_trusted_front.env_parsed is not None
        and _lv_trusted_front.yaml_parsed is not None
        and _lv_trusted_front.env_parsed != _lv_trusted_front.yaml_parsed
    ):
        logger.warning(
            "[LiveViews] trusted_front DISAGREEMENT: the ENV tier says %s "
            "(%s=%r) and the install yaml says %s "
            "(live_views.trusted_front=%r) — they DISAGREE; the ENV tier "
            "WINS (the yaml serves only as the shared default when the env "
            "tier is silent). The resolved value is %s (source=%s).",
            _lv_trusted_front.env_parsed,
            ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT,
            _lv_trusted_front.env_raw,
            _lv_trusted_front.yaml_parsed,
            _lv_trusted_front.yaml_raw,
            _lv_trusted_front.value,
            _lv_trusted_front.source,
        )
    live_views_config.pop("trusted_front", None)
    live_views_config["trusted_front"] = _lv_trusted_front.value
    logger.info(
        "[LiveViews] trusted_front=%s (source=%s)",
        _lv_trusted_front.value,
        _lv_trusted_front.source,
    )

    # ─────────────────────────────────────────────────────────────────
    # qna-angular-spa D1b: the PER-PROCESS PUBLIC ORIGIN —
    # ``external_base_url`` in the trusted_front SHAPE, ROLE-GATED on
    # the ENV-RESOLVED role.
    #
    # The yaml is SHARED by the main and the sidecar; the sidecar's
    # public origin (view.ensem.dev) must not touch the MAIN's (www).
    # The bind-key env-only shape would apply to BOTH processes and
    # strip the main's www — forbidden. So:
    #
    # * the carve-out ARMS ONLY when the process's ENV-RESOLVED role is
    #   the public surface (:func:`_external_base_url_role_gate_armed`
    #   reads the ROLE ENV itself through the boot dispatch's exact-env
    #   rule — never the yaml-forgeable ``standalone_role`` field);
    # * when ARMED, the resolution is RESOLVE-then-INJECT (pop the yaml
    #   key, inject the resolved value) so the init-kwarg-beats-env
    #   inversion cannot occur, and a two-tier DISAGREEMENT is reported
    #   LOUDLY with BOTH values named (env wins);
    # * when NOT armed, the yaml tier stands UNTOUCHED (the main keeps
    #   its yaml ``www`` even if its environment carries a sidecar
    #   value) — byte-identical to today's pass-through.
    # ─────────────────────────────────────────────────────────────────
    from daemon.services.standalone_mode import read_role_from_env

    _lv_env_role_raw = read_role_from_env()
    if _external_base_url_role_gate_armed(_lv_env_role_raw):
        _lv_external_base = _resolve_live_views_external_base_url(
            os.environ.get(ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL),
            _lv_yaml_block.get("external_base_url"),
        )
        if _lv_external_base.yaml_malformed:
            raise ValueError(
                f"Invalid live_views.external_base_url value "
                f"{_lv_external_base.yaml_raw!r} — expected an "
                f"http(s):// base URL with no path or userinfo"
            )
        if _lv_external_base.env_malformed:
            # F-2 (final small round): a malformed ARMED-sidecar env
            # value is a CONFIG ERROR — it RAISES, mirroring the yaml
            # tier (which raises in the armed branch only). The old
            # behaviour (a WARNING + the ``www`` default) was SILENT
            # in the one way that hurts: its end state is
            # INDISTINGUISHABLE from "the wrapper never landed at
            # all" (a 403 storm that reads as an attack). The EMPTY
            # env stays SILENT — that is the legitimate "not armed"
            # case, not a malformed one.
            #
            # The RAW VALUE IS NOT ECHOED: an operator-set env value
            # can carry secret-shaped text, so the error NAMES THE
            # VARIABLE and the expected shape only.
            raise ValueError(
                f"Invalid {ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL} value — "
                f"expected an http(s):// base URL with no path or "
                f"userinfo (the accepted shape is scheme://host[:port])"
            )
        if (
            _lv_external_base.env_raw is not None
            and _lv_external_base.yaml_raw is not None
            and _lv_external_base.source == "env"
            and _validate_external_base_url_shape(
                str(_lv_external_base.yaml_raw)
            )
            != _lv_external_base.value
        ):
            logger.warning(
                "[LiveViews] external_base_url DISAGREEMENT: the ENV tier "
                "says %s (%s=%r) and the install yaml says %s "
                "(live_views.external_base_url=%r) — they DISAGREE; the "
                "ENV tier WINS (the yaml serves only as the shared "
                "default when the env tier is silent). The resolved "
                "value is %s (source=%s).",
                _lv_external_base.value,
                ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL,
                _lv_external_base.env_raw,
                _validate_external_base_url_shape(
                    str(_lv_external_base.yaml_raw)
                ),
                _lv_external_base.yaml_raw,
                _lv_external_base.value,
                _lv_external_base.source,
            )
        live_views_config.pop("external_base_url", None)
        live_views_config["external_base_url"] = _lv_external_base.value
        logger.info(
            "[LiveViews] external_base_url=%s (source=%s, "
            "role_gate=armed role=%r) — the D1b carve-out is applied "
            "for THIS process only",
            _lv_external_base.value,
            _lv_external_base.source,
            _lv_env_role_raw,
        )
    else:
        # NOT ARMED — the yaml tier stands untouched (the main keeps
        # its yaml value; the init-kwarg pass-through is today's
        # behavior, byte-identical). The role gate NEVER consults the
        # yaml's standalone_role: a forged yaml role must not arm this.
        logger.info(
            "[LiveViews] external_base_url carve-out not armed "
            "(role_gate=off for role=%r) — live_views.external_base_url "
            "resolves from the yaml/init-kwarg tier (%r)",
            _lv_env_role_raw,
            _lv_yaml_block.get("external_base_url"),
        )
    # Operator can override / disable individual seed roots by
    # writing a ``live_views.roots:`` block in config.yaml —
    # pydantic REPLACES the default dict (the seeded
    # ``designer-artifact`` / ``planning`` / ``tmp-images`` are
    # the no-operator-config baseline). See
    # ``_seed_phase1_roots`` for the full operator-override
    # model.
    # F2: surface the yaml's RAW role as a dedicated field that the yaml
    # cannot forge (popped from the init kwargs) and that never carries the
    # env's value. Injected from the yaml block only.
    live_views_config.pop("standalone_role_yaml", None)
    live_views_config["standalone_role_yaml"] = _lv_yaml_block.get("standalone_role")

    config_dict["live_views"] = live_views_config
    if "memoir" in processed_config:
        # Memoir Store v1 (phase 0, D0.4): the yaml tier for the memoir
        # kill-switch. The ENV tier wins over this tier — the override is
        # applied INSIDE ``MemoirConfig`` (the before-validator), so the
        # precedence rule has exactly one home and no consumer re-reads
        # the environment.
        config_dict["memoir"] = processed_config["memoir"]
    if "skill_evolution" in processed_config:
        # Drop keys whose YAML value is ``null`` (None). pydantic-settings
        # treats an explicitly-passed init kwarg — even ``None`` — as taking
        # priority over environment variables, so a YAML ``embedding_base_url:
        # null`` would shadow ``SKILL_EVOLUTION_EMBEDDING_BASE_URL`` and force
        # the embedding service to fall back to ``llm.base_url`` (a chat-only
        # endpoint with no ``/embeddings`` route -> "404 page not found").
        # Stripping None lets the BaseSettings env-var source fill these in,
        # matching the documented contract (``.env.example`` /
        # ``config.yaml`` comments: "Falls back to llm.* if null", with env
        # vars overriding YAML).
        se_raw = processed_config["skill_evolution"]
        config_dict["skill_evolution"] = {
            k: v for k, v in se_raw.items() if v is not None
        }
    if "blueprint" in processed_config:
        # Drop keys whose YAML value is ``null`` (None). pydantic-settings
        # treats an explicitly-passed init kwarg — even ``None`` — as taking
        # priority over environment variables, so a YAML ``embedding_model:
        # null`` would shadow ``BLUEPRINT_EMBEDDING_MODEL`` and prevent the
        # embedding service from resolving the right model. Stripping None
        # lets the BaseSettings env-var source fill these in, matching the
        # same contract as ``skill_evolution`` (env vars override YAML).
        bp_raw = processed_config["blueprint"]
        config_dict["blueprint"] = {
            k: v for k, v in bp_raw.items() if v is not None
        }
    if "vscode" in processed_config:
        # fix-vscode-image-preview Step 1 — explicit resolution for
        # ``webview_csp_fix`` mirrors ``_resolve_proactive_enabled`` /
        # ``_resolve_kv_ambient_from_sources`` (init-kwarg-beats-env
        # inversion + empty-string normalization). A YAML
        # ``vscode.webview_csp_fix: true`` would silently defeat an
        # operator ``ENSEMBLE_VSCODE_WEBVIEW_CSP_FIX=0`` kill-switch
        # and weaken the incident-revert path. Resolving in load_config
        # passes the effective bool as an init kwarg; pydantic-settings
        # never re-reads the env. The resolver also normalizes a bare
        # ``KEY=`` in .env (empty string) to the documented default.
        # See ``_resolve_vscode_webview_csp_fix_from_sources`` for the
        # precedence + empty-string contract.
        #
        # Review-council follow-up MAJOR 2 — the env read sits at the
        # TOP LEVEL (outside this guard) so section-less configs
        # (``vscode:`` absent from yaml) still see the
        # ``ENSEMBLE_VSCODE_WEBVIEW_CSP_FIX`` env var. Pydantic
        # natively binds only ``VSCODE_WEBVIEW_CSP_FIX`` via
        # ``env_prefix="VSCODE_"`` (does NOT bind the
        # ``ENSEMBLE_*`` form), so without this hoist, a
        # custom-config that omits the ``vscode`` section would
        # silently ignore the documented incident-revert kill-switch.
        vs_raw = processed_config["vscode"].copy()
        vs_raw["webview_csp_fix"] = _resolve_vscode_webview_csp_fix_from_sources(
            vs_raw.get("webview_csp_fix"),
            ens_value=_resolved_vscode_webview_csp_fix_env_value,
        )
        # fix-vscode-image-preview Step 2 — same inversion, string flavor:
        # the yaml ``binary_path`` passthrough (including the common
        # ``binary_path: null``) would land as an init kwarg and beat an
        # operator ``VSCODE_BINARY_PATH``. Resolved EXPLICITLY here so
        # env > yaml > None (None → manager ``shutil.which`` PATH
        # fallback, unchanged). Literal env name must stay in sync with
        # ``VSCodeConfig`` (``env_prefix="VSCODE_"`` + field
        # ``binary_path``) — pinned in
        # ``tests/unit/test_vscode_binary_path_config.py``.
        vs_raw["binary_path"] = _resolve_vscode_binary_path(
            vs_raw.get("binary_path"),
            env_value=os.environ.get("VSCODE_BINARY_PATH"),
        )
        config_dict["vscode"] = vs_raw
    elif _resolved_vscode_webview_csp_fix_env_value is not None:
        # Review-council follow-up MAJOR 2 — section-less configs
        # (``vscode:`` absent from yaml) MUST still see the
        # ``ENSEMBLE_VSCODE_WEBVIEW_CSP_FIX`` env override. Pydantic
        # binds only ``VSCODE_WEBVIEW_CSP_FIX`` via
        # ``env_prefix="VSCODE_"``, so we have to seed
        # ``config_dict["vscode"]`` ourselves with at least the
        # resolved bool. Without this branch the kill-switch env
        # silently no-ops on custom configs that omit the section
        # — the documented incident-revert path breaks.
        #
        # No import of ``VSCodeConfig`` here — the field defaults
        # (``allow_remote=False``, ``binary_path=None``,
        # ``user_data_dir=None``, ``extensions=[]``) are populated
        # by ``VSCodeConfig``'s own default-factory on the
        # pydantic-init pass below; we only need to inject the
        # operator-overridable ``webview_csp_fix``.
        config_dict["vscode"] = {
            "webview_csp_fix": _resolve_vscode_webview_csp_fix_from_sources(
                None,
                ens_value=_resolved_vscode_webview_csp_fix_env_value,
            ),
        }

    if "decision" in processed_config:
        dec_raw = processed_config["decision"]
        if isinstance(dec_raw, dict):
            clean_dec: dict[str, Any] = {}
            for k, v in dec_raw.items():
                if v is None:
                    continue
                if k == "seams" and isinstance(v, dict):
                    clean_dec[k] = {sk: sv for sk, sv in v.items() if sv is not None}
                else:
                    clean_dec[k] = v
            config_dict["decision"] = clean_dec
        else:
            config_dict["decision"] = dec_raw

    # ── RAM auto-termination Phase 5 — the OFF short-circuit (§15 B26) ──
    # The master switch is parsed FIRST (before any knob validation):
    # when OFF, ``RamGuardConfig.model_construct`` bypasses BOTH
    # validation and the settings sources, and pydantic v2 does not
    # re-validate an exact-class instance passed into a field — so NO
    # ge/le check runs while OFF (env OR yaml): ``ENSEMBLE_RAM_GUARD=0``
    # + an out-of-range ceiling BOOTS FINE with the guard inert. When
    # ON, no ``ram_guard`` key is injected ⇒ the root field's
    # ``default_factory`` runs the normal construction (env tier +
    # validation ⇒ BOOT ABORTS on out-of-range). ``default_factory``
    # IS the env tier; there is deliberately NO ``ram_guard`` yaml
    # pass-through (config.yaml's block is comment-only), so a yaml
    # literal can never shadow the env tier either way.
    _ram_guard_switch = ram_guard_switch_from_env()
    if not _ram_guard_switch:
        config_dict["ram_guard"] = RamGuardConfig.model_construct(
            ceiling_mib=None,
            poll_interval_ms=1000,
            grace_ms=250,
            pss_confirm_deadline_ms=250,
        )
    config_dict["ram_guard_derived_switch"] = _ram_guard_switch

    # Create and validate config
    config = Config(**config_dict)

    # service-tool Phase 1 (1.C.10) — install the RESOLVED kill-switch
    # into the module cache and emit the boot INFO line HERE, at
    # config-resolution time (S13 reviewer gate: the line MUST stay on
    # the boot path so a quiet-daemon grep never false-fails; EXACT
    # format pinned by plan task 1.C.10). Operators verify the live
    # state via: grep '\[ServiceTool\]' data/logs/ensemble.log
    _install_service_tool_enabled(config.services.service_tool.enabled)
    logger.info(
        "[ServiceTool] service_tool_enabled=%s (env ENSEMBLE_SERVICE_TOOL_ENABLED), "
        "max_concurrent=%s, reconcile_interval=%ss",
        config.services.service_tool.enabled,
        config.services.service_tool.max_concurrent,
        config.services.service_tool_reconcile_interval_seconds,
    )

    # kv-ambient C2 (S13 reviewer gate) — install the RESOLVED flag
    # into the module cache and emit the boot INFO line HERE, at
    # config-resolution time. This line MUST stay on the boot path:
    # moving it into the per-call accessor
    # (``_resolve_kv_ambient_system_default_enabled``) would make a
    # quiet-daemon boot-log grep false-fail (no traffic since restart
    # → line never printed → operator misreads the flag as OFF).
    # Operators verify the live state via: grep
    # 'kv_ambient_system_default_enabled' data/logs/ensemble.log
    _install_kv_ambient_system_default_enabled(
        config.context_messages.kv_ambient_system_default_enabled
    )
    logger.info(
        "[ContextMessages] kv_ambient_system_default_enabled=%s "
        "(env %s)",
        config.context_messages.kv_ambient_system_default_enabled,
        ENSEMBLE_KV_AMBIENT_SYSTEM_DEFAULT_ENABLED,
    )

    # VSCode webview-CSP-rewrite kill-switch (fix-vscode-image-preview
    # Step 1) — install the RESOLVED flag into the module cache and
    # emit the boot INFO line HERE, at config-resolution time. Same
    # S13 reviewer gate as the KV-ambient flag: this line MUST stay on
    # the boot path; moving it into the per-call accessor would make a
    # quiet-daemon boot-log grep false-fail (no traffic since restart
    # → line never printed → operator misreads the flag as OFF).
    # Operators verify the live state via: grep
    # 'webview_csp_fix' data/logs/ensemble.log
    _install_vscode_webview_csp_fix(
        config.vscode.webview_csp_fix
    )
    logger.info(
        "[VSCode] webview_csp_fix=%s (env %s)",
        config.vscode.webview_csp_fix,
        ENSEMBLE_VSCODE_WEBVIEW_CSP_FIX,
    )

    # critical-notes-retrieval Phase 1 — install the Phase-1 consumer
    # knobs into the tool + render module caches and emit the boot INFO
    # state line HERE, at config-resolution time (same S13
    # reviewer-gate rationale as the KV-ambient / vscode-CSP installs:
    # the line MUST stay on the boot path so a quiet-daemon boot-log
    # grep never false-fails). Lazy imports — config.py must not import
    # tool/graph-adjacent modules at module load. D4: this line is
    # state VISIBILITY, not a switch — the feature is always-on and the
    # ENSEMBLE_* env family is NOT extended (rollback = redeploy the
    # previous build).
    from .tools.critical_notes import install_critical_notes_config
    from .services.context_messages import install_critical_notes_render_config
    from .services.critical_notes_selection_orchestrator import (
        install_critical_notes_selection_config,
    )

    install_critical_notes_config(
        core_cap=config.critical_notes.core_cap,
        reference_max=config.critical_notes.reference_max,
        stale_days=config.critical_notes.stale_days,
    )
    install_critical_notes_render_config(
        reference_max=config.critical_notes.reference_max,
        section_char_cap=config.critical_notes.section_char_cap,
    )
    install_critical_notes_selection_config(
        tail_cap=config.critical_notes.tail_cap,
        section_char_cap=config.critical_notes.section_char_cap,
        fusion_bm25_weight=config.critical_notes.fusion_bm25_weight,
        fusion_vector_weight=config.critical_notes.fusion_vector_weight,
        fusion_threshold=config.critical_notes.fusion_threshold,
        floor_count=config.critical_notes.floor_count,
        query_max_chars=config.critical_notes.query_max_chars,
        mint_cap_per_read=config.critical_notes.mint_cap_per_read,
    )
    _cn = config.critical_notes
    # Phase-1 ACTIVE knobs on the primary line (ops-grep target, pinned
    # by tests/test_critical_notes_migrations.py and the runtime
    # anchor grep). Phase-2 ADDS new knobs via the dedicated
    # follow-up line so the primary line stays short and meaningful
    # for the always-on path.
    logger.info(
        "[CriticalNotes] core_cap=%s reference_max=%s stale_days=%s "
        "(always-on per D4 — no ENSEMBLE_* env flag)",
        _cn.core_cap,
        _cn.reference_max,
        _cn.stale_days,
    )
    logger.info(
        "[CriticalNotes:reserved] tail_cap=%s section_char_cap=%s "
        "floor_count=%s query_max_chars=%s mint_cap_per_read=%s "
        "fusion_bm25_weight=%s fusion_vector_weight=%s fusion_threshold=%s "
        "llm_select=%s (all CONSUMED Phase-2; defaults only — "
        "no ENSEMBLE_* env flag, D4)",
        _cn.tail_cap,
        _cn.section_char_cap,
        _cn.floor_count,
        _cn.query_max_chars,
        _cn.mint_cap_per_read,
        _cn.fusion_bm25_weight,
        _cn.fusion_vector_weight,
        _cn.fusion_threshold,
        _cn.llm_select,
    )
    # Phase-2 boot-state probe (architect §4.2 [#8]): moved OUT of
    # ``load_config`` (B2 fix — the original inline probe imported a
    # nonexistent ``get_db_engine`` from the repositories factory, so
    # it raised ImportError on EVERY boot and permanently logged the
    # deferred branch). The probe needs the LIVE engine, which does
    # not exist at config-load time; it is now injected from the api
    # lifespan via :func:`probe_critical_notes_boot_state` once
    # ``manager.initialize()`` has built ``manager.engine``.

    # Empty-response-guard Phase 1 (item 5) — install the RESOLVED
    # guard knobs into the response_validation module cache and emit
    # the boot INFO lines HERE, at config-resolution time (same S13
    # reviewer-gate rationale as the KV-ambient / vscode-CSP installs:
    # the lines MUST stay on the boot path so a quiet-daemon grep never
    # false-fails). Kill-switch contract: OFF restores the pre-guard
    # pass-through byte-identically; restart-required either way (the
    # install runs once at boot). Lazy import — config.py must not
    # import langchain-adjacent modules at module load.
    from .response_validation import install_empty_guard_config

    _empty_guard_enabled = _resolve_empty_response_guard_enabled(
        os.environ.get("ENSEMBLE_EMPTY_RESPONSE_GUARD")
    )
    _empty_guard_compaction_skip = _resolve_empty_guard_compaction_skip(
        os.environ.get("ENSEMBLE_EMPTY_GUARD_COMPACTION_SKIP")
    )
    install_empty_guard_config(
        enabled=_empty_guard_enabled,
        compaction_skip=_empty_guard_compaction_skip,
    )
    logger.info(
        "[ResponseValidation] empty_response_guard=%s "
        "(env ENSEMBLE_EMPTY_RESPONSE_GUARD), "
        "empty_guard_compaction_skip=%s (env ENSEMBLE_EMPTY_GUARD_COMPACTION_SKIP)",
        _empty_guard_enabled,
        _empty_guard_compaction_skip,
    )

    # Hallucination-recovery ladder phase 1 (F-1/F-2 boot probe) — resolve
    # + install the ladder kill-switches and emit the boot INFO line HERE,
    # at config-resolution time (same S13 reviewer-gate rationale as the
    # empty-guard / KV-ambient / vscode-CSP installs: the line MUST stay
    # on the boot path so a quiet-daemon grep never false-fails).
    # Kill-switch contract (ADR-0008): both default ON restart-pending;
    # OFF = byte-identical routing (shipped transient repair + WARN+continue
    # exhaustion preserved), telemetry stays (W1 KEEP).
    _symptom_ladder_enabled = _resolve_symptom_repair_ladder(
        os.environ.get("ENSEMBLE_SYMPTOM_REPAIR_LADDER")
    )
    _repair_loop_durable_enabled = _resolve_repair_loop_durable(
        os.environ.get("ENSEMBLE_REPAIR_LOOP_DURABLE")
    )
    _install_symptom_repair_ladder_config(
        ladder_enabled=_symptom_ladder_enabled,
        loop_durable_enabled=_repair_loop_durable_enabled,
    )
    logger.info(
        "[SymptomRepair] symptom_repair_ladder=%s "
        "(env ENSEMBLE_SYMPTOM_REPAIR_LADDER), "
        "repair_loop_durable=%s (env ENSEMBLE_REPAIR_LOOP_DURABLE)",
        _symptom_ladder_enabled,
        _repair_loop_durable_enabled,
    )

    # Tool-pairing empty-id hardening switches (lane feature/tool-pairing-
    # empty-id). SW1 is resolved + installed here; the shared boot INFO line
    # below is the SINGLE owner naming BOTH switch env vars (SW2's getter is
    # asserted against this line, never written by a second site).
    _tool_pairing_reid_empty_ids_enabled = (
        _resolve_tool_pairing_reid_empty_ids(
            os.environ.get("ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS")
        )
    )
    _install_tool_pairing_reid_empty_ids_config(
        enabled=_tool_pairing_reid_empty_ids_enabled
    )
    # SW2 (signature family) — resolved + installed here. The boot INFO line
    # below (F8-owned) names BOTH switch env vars; SW2's getter is asserted
    # against this line, never written by a second site.
    _tool_pairing_signature_family_enabled = (
        _resolve_tool_pairing_signature_family(
            os.environ.get("ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY")
        )
    )
    _install_tool_pairing_signature_family_config(
        enabled=_tool_pairing_signature_family_enabled
    )
    logger.info(
        "[ToolPairing] reid_empty_ids=%s (env ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS), "
        "signature_family=%s (env ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY)",
        _tool_pairing_reid_empty_ids_enabled,
        _tool_pairing_signature_family_enabled,
    )

    # Push the non-status transient-channel pattern lists into the
    # classifier module (docs/plans/transient-channel-retry-widening.md
    # work unit 7) so the classifier and the L2 facade share one
    # config-driven source of truth. Lazy import to avoid any import
    # cycle at module load; load_config is called rarely (startup /
    # tests), so the call cost is negligible. The install is a SINGLE
    # atomic bundle assignment, so runtime reloads (keyword extraction
    # calls load_config) can never leave a mid-classification reader
    # with a torn old/new pattern view.
    from .llm_error_classifier import configure_transient_channel_patterns

    configure_transient_channel_patterns(
        apierror_allowlist=config.queue.transient_apierror_allowlist,
        apierror_timeout_patterns=config.queue.transient_apierror_timeout_patterns,
        apierror_blocklist=config.queue.transient_apierror_blocklist,
        valueerror_patterns=config.queue.transient_valueerror_patterns,
        remote_protocol_retryable=config.queue.transient_remote_protocol_retryable,
    )

    # Quota-window typing patterns (usage-limit-deferral-path W1/W7) —
    # same config-driven single-source-of-truth convention, installed
    # beside the transient-channel bundle so a runtime reload swaps both
    # atomically-independently. An explicitly-empty list disables the
    # typed wrapper (pure pass-through to the blocklist flow).
    from .llm_error_classifier import configure_usage_limit_patterns

    configure_usage_limit_patterns(
        patterns=config.queue.usage_limit_patterns,
    )

    return config


def probe_critical_notes_boot_state(*, engine: Any) -> None:
    """Emit the Phase-2 ``[CriticalNotes:state]`` boot-state probe line.

    Reports the ``projects_with_pins=N/M total_pinned=K`` segment the
    architecture recommendation §4.2 [#8] defines: operators grep this
    line to confirm the tiered-activation gate status at startup
    (gating active when ``projects_with_pins >= 1``; projects without
    pins fall back to the render-all shape).

    B2 wiring choice — INJECTION, not construction: the probe lives at
    the api lifespan (``daemon/api.py``), called right after
    ``manager.initialize()`` with the manager's LIVE shared engine.
    The original in-``load_config`` site could not receive an engine
    (config load runs before any engine exists) and its fallback
    imported a nonexistent ``get_db_engine``, so the probe deferred on
    every boot. Injecting the live reference avoids constructing a
    second long-lived engine purely for a probe.

    Best-effort / never raises: any failure logs the deferred ``?/?``
    variant under the same canonical prefix. State VISIBILITY, not a
    gate — the feature is always-on regardless of probe outcome.

    Args:
        engine: The live shared SQLAlchemy engine (``manager.engine``).
    """
    try:
        from .repositories.project.repository import (
            SQLModelProjectRepository,
        )

        proj_repo = SQLModelProjectRepository(engine)
        all_projects = proj_repo.list_projects()
        projects_with_pins = 0
        total_pinned = 0
        for proj in all_projects:
            pid = getattr(proj, "project_id", None)
            if not pid:
                continue
            count = int(
                proj_repo.count_pinned_critical_notes(pid)
            )
            total_pinned += count
            if count > 0:
                projects_with_pins += 1
        logger.info(
            "[CriticalNotes:state] tiered=true projects_with_pins=%d/%d "
            "total_pinned=%d (gating active when projects_with_pins>=1 per §4.2 #8; "
            "projects without pins fall back to render-all)",
            projects_with_pins,
            len(all_projects),
            total_pinned,
        )
    except Exception as e:
        # Best-effort probe. Boot-state visibility is a nice-to-have,
        # not a gate; the feature is always-on regardless of probe
        # outcome. A ``projects_with_pins=N/M total_pinned=K`` follow-up
        # line will appear in the FIRST first-turn log instead.
        logger.info(
            "[CriticalNotes:state] tiered=true projects_with_pins=?/? "
            "total_pinned=? (probe deferred — %s: %s)",
            type(e).__name__,
            e,
        )


# ── agent-restart safety-rail knobs (§4 rails b/c1/c2 + §4f gate) ─────────────
#
# LIVE-ONLY anti-flap rails (demo/dev/sandbox stay FREE — §1.2/§4 Env
# column). Read per call (NOT cached at boot) so an operator flip takes
# effect on the next system_restart without a daemon restart. The
# journal-side budget helpers (daemon/tools/upgrade_journal.py) DELEGATE
# to these accessors (hygiene fold H1) — one knob surface, ONE parser.
#
#   ENSEMBLE_RESTART_MIN_UPTIME_S      default 600 (launcher horizon,
#                                      launcher.sh:59) — rail c1
#   ENSEMBLE_RESTART_BUDGET_24H        default 3                  — rail c2
#   ENSEMBLE_RESTART_BUDGET_WINDOW_S   default 86400              — rail c2
#   ENSEMBLE_RESTART_GATE_REQUIRE_READY default 1 (true)          — §4f:
#                                      /readyz required in the restart
#                                      gate; 0 = report-only

RESTART_MIN_UPTIME_S: int = 600
RESTART_BUDGET_24H: int = 3
RESTART_BUDGET_WINDOW_S: int = 86400

# Knob env names as named constants (hygiene fold): restart.sh reads the
# READY var textually (``${…:-1}``) — the string literals here are the
# single in-repo Python-side spelling of the same names.
RESTART_MIN_UPTIME_S_ENV = "ENSEMBLE_RESTART_MIN_UPTIME_S"
RESTART_BUDGET_24H_ENV = "ENSEMBLE_RESTART_BUDGET_24H"
RESTART_BUDGET_WINDOW_S_ENV = "ENSEMBLE_RESTART_BUDGET_WINDOW_S"
RESTART_GATE_REQUIRE_READY_ENV = "ENSEMBLE_RESTART_GATE_REQUIRE_READY"


def _restart_int_knob(env_name: str, default: int) -> int:
    """Best-effort int knob (agent-restart §4). Unset/empty → default;
    garbage → default (logged by the caller's structured refusal — the
    rails fail CLOSED on their own unavailable signals, but a knob typo
    degrades to the documented default rather than wedging the tool).
    Trimming rides the shared ``_clean_env_value`` helper (hygiene
    fold)."""
    raw = _clean_env_value(os.environ.get(env_name))
    if raw is None:
        return default
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return default
    return val if val > 0 else default


def restart_min_uptime_s() -> int:
    """Rail c1 threshold (seconds) — live-only minimum uptime before a
    restart may arm (``now − boot_epoch ≥ threshold``)."""
    return _restart_int_knob(RESTART_MIN_UPTIME_S_ENV, RESTART_MIN_UPTIME_S)


def restart_budget_24h() -> int:
    """Rail c2 cap — live-only sliding-window restart budget."""
    return _restart_int_knob(RESTART_BUDGET_24H_ENV, RESTART_BUDGET_24H)


def restart_budget_window_s() -> int:
    """Rail c2 window (seconds) for the sliding budget. Called by the
    journal-side sliding helpers (H1 delegation)."""
    return _restart_int_knob(
        RESTART_BUDGET_WINDOW_S_ENV, RESTART_BUDGET_WINDOW_S
    )


def restart_gate_require_ready() -> bool:
    """§4f: is /readyz REQUIRED in the restart.sh gate? Default true;
    ``ENSEMBLE_RESTART_GATE_REQUIRE_READY=0`` makes the probe
    report-only.

    SHELL-MIRROR ACCESSOR (hygiene fold H1): the LIVE reader of this knob
    is restart.sh (``${ENSEMBLE_RESTART_GATE_REQUIRE_READY:-1}``) — this
    Python accessor currently has no in-repo caller; it is kept as the
    documented Python-side mirror of the shell default (test seam +
    future tool-side rendering), not a second enforcement point."""
    # NOTE (hygiene fold): deliberately NOT routed through
    # ``_parse_bool_switch`` — that helper RAISES on garbage (the
    # boot-fails-loud convention); this knob's contract is permissive
    # (unknown value → required=true default). Routing it through would
    # be a semantic change (prohibited by the fold's DO-NOT list).
    raw = _clean_env_value(os.environ.get(RESTART_GATE_REQUIRE_READY_ENV))
    if raw is None:
        return True
    return raw.lower() not in {"0", "false", "no", "off"}


# Convenience function for getting the config
def get_config(config_path: str | None = None) -> Config:
    """Get the configuration, loading it if not already loaded."""
    return load_config(config_path)
