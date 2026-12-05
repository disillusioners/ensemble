"""Sonic pre-flight provider-permission check (2026-12-05).

WHY THIS EXISTS
---------------
On 2026-12-03 a ``sonic-tester`` instance pinned to the ``coding`` alias
died at first token with the verbatim provider error::

    openai: Every provider serving this model trains on request data.
    Turn on 'Allow paid endpoints that train on request data' at
    https://opencode.ai/console/org_01M76PPR38ZKX6G04B17Z5B0RA/settings/privacy#training

The console toggle is USER-OWNED — this repo cannot flip it.  What this
repo CAN do is refuse the spawn LOUDLY, BEFORE the instance row is
written, instead of letting the instance die at first token with a
transcript-shaped error.  The check therefore runs in
``InstanceLifecycleService.spawn_instance`` immediately after model
resolution and before ``_build_llm_config`` — a point at which NO row
has been written yet (the instance row is written later, inside
``_spawn_instance_db_sync``).

THE THREE DIMENSIONS (all must hold; ANY failure refuses the spawn)
------------------------------------------------------------------
1. ``PERMISSION`` — the effective model must be in
   ``config.llm.allowed_models`` AND must NOT be a purpose-bound model
   (the purpose-bound set is read from the CONFIG OBJECT — never a
   hardcoded list that can drift).
2. ``TOOL-PROFILE`` — a vision-capable model requires the ``image`` tool
   category in the agent's tool allow-list (``sonic-tester`` has no
   ``image`` category, so a vision model is refused for it).
3. ``SERVABILITY`` — per GROUP MEMBER (see below).

T2(b) — THE GROUP-MEMBER RULE (the load-bearing redesign)
----------------------------------------------------------
"Selectable" is not "permitted", and a per-ALIAS probe is NOT a
permission check.  A failover group's behaviour is its WORST member: the
group can route to a poisoned member intermittently, which is exactly the
failure mode that makes a pre-flight look green while testers still die.
So the check ENUMERATES every member of the alias's group and CHECKS
every member.  On failure it names the MEMBER (not the alias).

ENUMERATION IS CONFIG-SIDE, AND THAT IS A KNOWN GAP
----------------------------------------------------
Measured live on 2026-12-05 against the proxy (``llm.ensem.dev``):

* the PUBLIC ``GET /v1/models`` returns 27 ids and is NOT scope-filtered
  (three different tokens return IDENTICAL id sets) — the public catalog
  does NOT expose group membership;
* a live group request carries NO member-identifying response header;
* the admin model-detail endpoint is OAuth/admin-gated — unreadable by
  the ensemble.

=> The ensemble CANNOT enumerate live membership.  The shipped
enumeration is therefore a CONFIG-SIDE, OPERATOR-MAINTAINED MEMBER MAP
(``config.sonic_preflight.member_map``: alias -> group -> members, each
group's DEFAULT member marked), validated against the public catalog so
drift is LOUD instead of silently swallowed:

* a mapped member ABSENT from the public catalog  => flagged ``STALE``;
* a catalog id NOT covered by any map entry        => flagged ``UNMAPPED``.

⛔ COMPLETENESS GAP (read this before trusting a green verdict): a member
ADDED TO THE PROXY AFTER THE MAP WAS WRITTEN IS INVISIBLE TO THIS CHECK.
The map is a snapshot of what the operator believes the group contains —
it is NOT authoritative.  The USER-OWNED completion of this design is a
proxy-side read: a read-scoped token for the admin model endpoint, or a
public membership endpoint.  Until that exists, the map is the best
available approximation and every green verdict carries this caveat.

PER-MEMBER OUTCOME CLASSES (the rule that matters)
----------------------------------------------------
* ``PERMISSION-DEFECTIVE`` (training-gate / deprecated / not-permitted
  upstream): ANY member — default OR backup — in this class REFUSES the
  spawn, naming that MEMBER.  This is the worst-member rule on the
  permission class, and it is the class that killed the testers.
* ``DEFAULT member not healthy`` => REFUSE (the group cannot serve).
* ``BACKUP member merely DEGRADED`` (wallet/quota exhaustion, timeout,
  5xx) => WARN, do NOT refuse.

  ⚠️ JUDGMENT CALL (flagged for reviewer adjudication): refusing on a
  transient wallet outage would block EVERY sonic spawn, because the
  ``agentic`` group's backups ``9router-sonnet`` and ``opendesign-flash``
  are wallet-dead (measured 2026-12-05: HTTP 502
  ``insufficient_balance``).  A backup member that is merely degraded
  therefore WARNS.  A permission-defective backup still REFUSES.

CACHE (the cold-path rule)
---------------------------
The COLD path wins.  A cached PASS must NEVER be served as the verdict —
the verdict requires a COLD probe of every member.  The only cache entry
that may short-circuit a probe is a RECENT FAIL (fail-fast negative
cache), keyed by a provider fingerprint (base_url + member id + a short
hash prefix of the api_key) so a provider change invalidates it.  Default:
a COLD probe per member per spawn — the cost is N probes per spawn,
where N is the member count of the serving group.

TESTABILITY
-----------
Every network-touching step goes through an injectable seam:
``run_sonic_preflight(..., probe=...)`` (the real implementation is the
default) plus module-level indirections (``default_probe``,
``fetch_catalog``, ``classify_probe_failure``, ``resolve_group_members``,
``agent_allows_image_category``, ``lookup_failure_cache``,
``member_failure_action``, ``collect_purpose_bound_models``,
``is_model_allowed``, ``is_preflight_agent``, ``is_preflight_enabled``,
``resolve_deadline_s``).  The pack plants a FAKE provider through those
seams and NEVER contacts the live provider.
"""

from __future__ import annotations

import hashlib
import logging
import os
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Mapping, Sequence
from urllib.parse import urlparse

import httpx

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────────────
# Reason slugs — distinct + greppable.  The two member classes MUST stay
# distinguishable (``member-permission-defect`` vs ``member-degraded``);
# the cause slug rides inside the detail (``cause=training-gate``).
# ─────────────────────────────────────────────────────────────────────────
REASON_NOT_ALLOWED = "not-allowed"
REASON_PURPOSE_BOUND = "purpose-bound"
REASON_TOOL_PROFILE = "tool-profile"
REASON_ENUMERATION_UNAVAILABLE = "enumeration-unavailable"
REASON_MEMBER_PERMISSION_DEFECT = "member-permission-defect"
REASON_MEMBER_DEGRADED = "member-degraded"
REASON_TRAINING_GATE = "training-gate"
REASON_DEPRECATED_MODEL = "deprecated-model"
REASON_NOT_PERMITTED = "not-permitted"
REASON_QUOTA = "quota"
REASON_AUTH = "auth"
REASON_TIMEOUT = "timeout"
REASON_PROVIDER_ERROR = "provider-error"
REASON_PREFLIGHT_DEADLINE = "preflight-deadline"

#: Verbatim provider phrase that marks the OpenCode training gate.  The
#: provider's text MUST classify as ``training-gate`` — match is
#: case-insensitive on this phrase.
TRAINING_GATE_MARKER = "trains on request data"

#: Provider phrases that mark a retired / deprecated upstream model.
DEPRECATED_MARKERS = (
    "deprecated",
    "model is retired",
    "no longer supported",
    "model not found",
)

#: Provider phrases that mark an upstream permission refusal.
NOT_PERMITTED_MARKERS = (
    "not permitted",
    "not allowed to use",
    "not authorized to use",
    "forbidden",
)

#: Provider phrases that mark wallet / quota exhaustion (DEGRADED class).
QUOTA_MARKERS = (
    "insufficient_balance",
    "insufficient balance",
    "insufficient credit",
    "insufficient quota",
    "quota exceeded",
    "rate_limit",
    "rate limit",
    "too many requests",
    "payment required",
)

#: The tool CATEGORY that a vision-capable model requires in the agent's
#: tool allow-list (``daemon/tools/_tool_registry.py`` category key).
IMAGE_TOOL_CATEGORY = "image"

#: The USER-OWNED fix.  The repo guard does NOT fix the proxy — it fails
#: loudly instead of letting the spawn die at first token.
TRAINING_GATE_HINT = (
    "HINT: the provider-side toggle is USER-OWNED and cannot be fixed in "
    "this repo — enable 'Allow paid endpoints that train on request data' "
    "at https://opencode.ai/console/org_01M76PPR38ZKX6G04B17Z5B0RA/"
    "settings/privacy#training (OpenCode console -> org settings -> "
    "privacy -> training). This repo's gate fails LOUDLY at spawn time "
    "instead of letting the instance die at first token; the daemon-side "
    "guard does NOT repair the proxy."
)


class SonicPreflightError(ValueError):
    """Raised when the pre-flight refuses a spawn.

    A ``ValueError`` subclass on purpose: the spawn tool layer already
    surfaces ``ValueError`` from ``spawn_instance`` to the caller, and the
    Governor recursion guard sets the same precedent.

    The message shape is FROZEN::

        [SONIC-PREFLIGHT] agent=<agent_id> model=<model>
        member=<member|alias> provider=<provider host>
        reason=<reason-slug>: <detail>

    The attributes carry the same facts for programmatic callers.
    """

    def __init__(
        self,
        *,
        agent_id: str,
        model: str,
        member: str,
        provider: str,
        reason: str,
        detail: str,
        hint: str = TRAINING_GATE_HINT,
    ) -> None:
        self.agent_id = agent_id
        self.model = model
        self.member = member
        self.provider = provider
        self.reason = reason
        self.detail = detail
        self.hint = hint
        message = (
            f"[SONIC-PREFLIGHT] agent={agent_id} model={model} "
            f"member={member} provider={provider} reason={reason}: {detail}"
        )
        if hint:
            message = f"{message}. {hint}"
        super().__init__(message)


@dataclass
class ProbeOutcome:
    """The result of ONE member probe.

    ``ok`` is True only on HTTP 200 AND non-empty content — the
    ``max_tokens >= 128`` floor (enforced structurally by the config
    field's ``ge=128``) is what keeps REASONING models from returning
    HTTP 200 with EMPTY content (measured false-failure at
    ``max_tokens=8``).
    """

    ok: bool
    status_code: int | None = None
    finish_reason: str | None = None
    completion_tokens: int | None = None
    response_model: str | None = None
    error_text: str = ""
    detail: str = ""
    timed_out: bool = False

    @property
    def is_truncated_empty(self) -> bool:
        """True for the HTTP-200-but-empty-content-with-length shape.

        This is the known reasoning-model false-failure signature: the
        model spent the whole token budget on reasoning and returned no
        visible content.  The probe retries ONCE with a doubled budget
        before the failure is believed (see ``run_sonic_preflight``).
        """
        return (
            not self.ok
            and self.status_code == 200
            and self.finish_reason in ("length", "max_tokens")
        )


@dataclass
class CacheEntry:
    """One negative-cache entry (a recorded FAILURE)."""

    key: str
    ok: bool
    reason: str
    detail: str
    expires_at: float


@dataclass
class PreflightReport:
    """The outcome of one pre-flight evaluation (never an exception)."""

    agent_id: str
    model: str = ""
    group: str = ""
    members: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    skipped: bool = False
    skip_reason: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "agent_id": self.agent_id,
            "model": self.model,
            "group": self.group,
            "members": list(self.members),
            "warnings": list(self.warnings),
            "skipped": self.skipped,
            "skip_reason": self.skip_reason,
        }


# ─────────────────────────────────────────────────────────────────────────
# Config readers — the Governor-guard style (``getattr(block, field, default)``)
# so a missing/renamed knob degrades to the documented default instead of
# raising inside a spawn path.
# ─────────────────────────────────────────────────────────────────────────
def _cfg(config: Any, block: str, name: str, default: Any) -> Any:
    section = getattr(config, block, None)
    if section is None:
        return default
    value = getattr(section, name, None)
    return default if value is None else value


def is_preflight_enabled(config: Any) -> bool:
    """Kill-switch read (config default ON)."""
    return bool(_cfg(config, "sonic_preflight", "enabled", True))


def _string_seq(value: Any) -> list[str] | None:
    """Normalise a config list-ish value into a list of strings.

    Returns ``None`` when the value is NOT a list/tuple/set (a mock, a
    string, garbage).  Callers treat ``None`` as "the knob is unusable"
    and fail SAFE — a malformed knob must never raise inside a spawn
    path.
    """
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple, set, frozenset)):
        return [str(item) for item in value]
    return None


def is_preflight_agent(agent_id: str, config: Any) -> bool:
    """Is this agent inside the configured pre-flight set?

    The hot path stays FREE for every other agent: this predicate is the
    FIRST thing the hook consults, before any probe and before any other
    work.
    """
    agents = _cfg(
        config,
        "sonic_preflight",
        "agents",
        ["sonic-leader", "sonic-developer", "sonic-coder", "sonic-reviewer", "sonic-tester"],
    )
    entries = _string_seq(agents)
    if entries is None or not entries:
        # A malformed agent set cannot authorise anything — skip the check
        # rather than raising inside the spawn path.
        return False
    wanted = {entry.strip().lower() for entry in entries if entry.strip()}
    return str(agent_id).strip().lower() in wanted


def resolve_vision_capable_models(config: Any) -> set[str]:
    """The config-driven vision-capable model set (default: the ``vision`` alias)."""
    models = _string_seq(
        _cfg(config, "sonic_preflight", "vision_capable_models", ["vision"])
    )
    if models is None:
        models = ["vision"]
    return {model.strip().lower() for model in models if model.strip()}


def resolve_deadline_s(config: Any) -> float:
    """The overall pre-flight deadline (seconds)."""
    try:
        return float(_cfg(config, "sonic_preflight", "deadline_s", 30.0))
    except (TypeError, ValueError):
        return 30.0


def resolve_probe_timeout_s(config: Any) -> float:
    """The per-member probe timeout (seconds)."""
    try:
        return float(_cfg(config, "sonic_preflight", "probe_timeout_s", 10.0))
    except (TypeError, ValueError):
        return 10.0


def resolve_probe_max_tokens(config: Any) -> int:
    """The probe ``max_tokens`` (floor 128 — see the module docstring)."""
    try:
        value = int(_cfg(config, "sonic_preflight", "probe_max_tokens", 128))
    except (TypeError, ValueError):
        value = 128
    return max(128, value)


def resolve_member_map(config: Any) -> Mapping[str, Any]:
    """The operator-maintained alias -> group -> members map."""
    mapping = _cfg(config, "sonic_preflight", "member_map", {}) or {}
    return mapping if isinstance(mapping, Mapping) else {}


# ─────────────────────────────────────────────────────────────────────────
# Dimension 1 — PERMISSION
# ─────────────────────────────────────────────────────────────────────────
def is_model_allowed(model: str, config: Any) -> bool:
    """Is the effective model in ``config.llm.allowed_models``?

    Mirrors the repo's allowlist SEMANTICS exactly: an EMPTY
    ``allowed_models`` list means "all models allowed" (see
    ``InstanceLifecycleService._resolve_model_override``).  Match is
    exact and case-insensitive.

    A MALFORMED allowlist (not a list/tuple/set) fails CLOSED — a
    permission gate must not wave a model through because the knob is
    garbage.
    """
    allowed = getattr(getattr(config, "llm", None), "allowed_models", None)
    if allowed is None:
        return True
    entries = _string_seq(allowed)
    if entries is None:
        return False
    if not entries:
        return True
    lowered = str(model).strip().lower()
    return any(entry.strip().lower() == lowered for entry in entries if entry.strip())


def collect_purpose_bound_models(config: Any) -> set[str]:
    """The purpose-bound model set, read from the CONFIG OBJECT.

    Purpose-bound models are consumed by a FIXED lane (title generation,
    keyword extraction, group-chat member naming, vision, compaction,
    skill evolution, image generation, the decision lane).  An agent
    pinned to one of them is pinned to the WRONG ROLE — the check refuses
    that even when the model is inside ``allowed_models`` (the shipped
    ``_ALLOWED_MODELS_DEFAULT`` contains the purpose-id literals
    ``img-gen`` and ``decision``, so the allowlist check ALONE is not
    sufficient).

    Values are read from the config object — never a hardcoded list that
    can drift:

    * ``config.llm.model_title`` / ``model_keywords`` / ``model_quick`` /
      ``model_vision``
    * ``config.compaction.model`` (+ the legacy ``summarization_model``)
    * ``config.skill_evolution.evolution_model`` / ``analysis_model`` /
      ``selector_model``
    * the decision lane's ``config.decision.model``
    * the image-generation purpose model — resolved PER CALL by
      ``daemon/tools/image_gen.py`` (env ``IMAGE_GEN_MODEL`` -> the
      ``img-gen`` literal), so the pre-flight mirrors that resolution at
      the SAME granularity (a per-spawn env read is correct here: it is
      NOT the ``allowed_models`` boot snapshot)
    * the purpose-id literals ``img-gen`` and ``decision``
    """
    bound: set[str] = set()

    def _add(value: Any) -> None:
        if value is None:
            return
        if not isinstance(value, (str, int, float)):
            # A malformed knob (a mock, an object) is NOT a model name —
            # ignore it rather than laundering a repr into the set.
            return
        text = str(value).strip()
        if text:
            bound.add(text.lower())

    llm = getattr(config, "llm", None)
    for name in ("model_title", "model_keywords", "model_quick", "model_vision"):
        _add(getattr(llm, name, None))

    compaction = getattr(config, "compaction", None)
    _add(getattr(compaction, "model", None))
    _add(getattr(compaction, "summarization_model", None))

    evolution = getattr(config, "skill_evolution", None)
    for name in ("evolution_model", "analysis_model", "selector_model"):
        _add(getattr(evolution, name, None))

    _add(getattr(getattr(config, "decision", None), "model", None))

    # Purpose-id literals (always purpose-bound).
    _add("img-gen")
    _add("decision")

    # The image-generation purpose model — resolved per call by the image
    # tool itself (env first, then the literal).  Mirrored here so the
    # pre-flight never checks a DIFFERENT model than the tool uses.
    try:  # pragma: no cover - defensive import (no cycle at module load)
        from daemon.tools.image_gen import IMAGE_GEN_DEFAULT_MODEL

        _add(IMAGE_GEN_DEFAULT_MODEL)
    except Exception:  # pragma: no cover - the literal fallback below
        _add("img-gen")
    image_gen_env = os.environ.get("IMAGE_GEN_MODEL")
    if image_gen_env and image_gen_env.strip():
        _add(image_gen_env.strip())

    return bound


# ─────────────────────────────────────────────────────────────────────────
# Dimension 2 — TOOL-PROFILE
# ─────────────────────────────────────────────────────────────────────────
def agent_allows_image_category(metadata: Any) -> bool:
    """Does the agent's tool allow-list carry the ``image`` CATEGORY?

    ``metadata.tools.allow`` holds tool CATEGORIES or individual tool
    names.  ``None`` (no filter) means every tool is allowed.  The
    category key is ``image`` (``daemon/tools/_tool_registry.py``).

    A MALFORMED allow-list (not a list/tuple/set) fails CLOSED — a tool
    profile we cannot read cannot be cleared for a vision model.
    """
    if metadata is None:
        return True
    tools = getattr(metadata, "tools", None)
    if tools is None:
        return True
    allow = getattr(tools, "allow", None)
    if allow is None:
        return True
    entries = _string_seq(allow)
    if entries is None:
        return False
    return any(entry.strip().lower() == IMAGE_TOOL_CATEGORY for entry in entries)


# ─────────────────────────────────────────────────────────────────────────
# Dimension 3 — SERVABILITY (group-member enumeration)
# ─────────────────────────────────────────────────────────────────────────
def _member_id(member: Any) -> str:
    if isinstance(member, str):
        # A hand-written map may list a member as a bare string.
        return member.strip()
    if isinstance(member, Mapping):
        return str(member.get("id") or member.get("member") or "").strip()
    return str(getattr(member, "id", "") or "").strip()


def _member_flag(member: Any, name: str, default: bool) -> bool:
    if isinstance(member, str):
        return default
    if isinstance(member, Mapping):
        value = member.get(name, default)
    else:
        value = getattr(member, name, default)
    return default if value is None else bool(value)


def _member_note(member: Any, name: str) -> str:
    if isinstance(member, str):
        return ""
    if isinstance(member, Mapping):
        value = member.get(name, "")
    else:
        value = getattr(member, name, "")
    return str(value or "")


def resolve_group_for_model(model: str, member_map: Mapping[str, Any]) -> tuple[str, Any] | None:
    """Resolve the serving GROUP for an effective model.

    Two shapes, in order:

    1. the model IS an alias in the map (``agentic`` -> ``agentic-group``);
    2. the model IS a member id of a mapped group (``agentic-Main`` ->
       the ``agentic`` group) — a direct member is NEVER substituted for
       the group; the whole group is still checked.

    Returns ``None`` when the model has NO map entry — the caller then
    fails closed with ``enumeration-unavailable`` (completeness cannot be
    claimed for an unmapped alias).
    """
    key = str(model or "").strip()
    if not key:
        return None
    direct = member_map.get(key)
    if direct is not None:
        group_name = str(
            (direct.get("group") if isinstance(direct, Mapping) else getattr(direct, "group", ""))
            or key
        )
        return group_name, direct
    for alias, group in member_map.items():
        members = (
            group.get("members") if isinstance(group, Mapping) else getattr(group, "members", [])
        ) or []
        for member in members:
            if _member_id(member) == key:
                return str(alias), group
    return None


def resolve_group_members(group: Any) -> list[Any]:
    """The member list of a mapped group (the members that get CHECKED).

    ``disabled`` members are EXCLUDED here: a disabled member is not
    routable, so it cannot poison a spawn — the 2026-11-14 documented
    topology records ``coding-free2`` as "DISABLED — negative control,
    never attempted".  The skip is logged, never silent.
    """
    if isinstance(group, Mapping):
        members = group.get("members") or []
    else:
        members = getattr(group, "members", []) or []
    checked: list[Any] = []
    for member in members:
        if _member_flag(member, "disabled", False):
            member_id = _member_id(member)
            if member_id not in _ANNOUNCED_SKIPPED:
                # Announce ONCE per member id — a loud fact, not a per-spawn
                # log line.
                _ANNOUNCED_SKIPPED.add(member_id)
                logger.warning(
                    "sonic_preflight: member %s is marked disabled — not routable, "
                    "skipped by the member check",
                    member_id,
                    extra={"event": "sonic_preflight_member_skipped"},
                )
            continue
        checked.append(member)
    return checked


def _group_default_member(group: Any) -> str:
    if isinstance(group, Mapping):
        return str(group.get("default_member") or "").strip()
    return str(getattr(group, "default_member", "") or "").strip()


def _group_name(group: Any, fallback: str) -> str:
    if isinstance(group, Mapping):
        return str(group.get("group") or fallback).strip()
    return str(getattr(group, "group", "") or fallback).strip()


# ─────────────────────────────────────────────────────────────────────────
# Failure classification
# ─────────────────────────────────────────────────────────────────────────
def classify_probe_failure(outcome: ProbeOutcome) -> tuple[str, bool]:
    """Classify a failed probe into ``(cause_slug, is_permission_defective)``.

    PERMISSION-DEFECTIVE (=> the member REFUSES the spawn, default or
    backup): the OpenCode training gate, a deprecated upstream, an
    upstream "not permitted" refusal.

    DEGRADED (=> a BACKUP member only WARNS; a DEFAULT member still
    refuses because the group cannot serve): wallet / quota exhaustion,
    auth failure, timeout, 5xx, anything else.
    """
    text = f"{outcome.error_text} {outcome.detail}".lower()
    if TRAINING_GATE_MARKER in text:
        return REASON_TRAINING_GATE, True
    if any(marker in text for marker in DEPRECATED_MARKERS):
        return REASON_DEPRECATED_MODEL, True
    if any(marker in text for marker in NOT_PERMITTED_MARKERS):
        return REASON_NOT_PERMITTED, True
    status = outcome.status_code
    if status == 401:
        return REASON_AUTH, False
    if status == 403:
        return REASON_NOT_PERMITTED, True
    if status in (402, 429) or any(marker in text for marker in QUOTA_MARKERS):
        return REASON_QUOTA, False
    if outcome.timed_out:
        return REASON_TIMEOUT, False
    if status is not None and status >= 500:
        return REASON_PROVIDER_ERROR, False
    return REASON_PROVIDER_ERROR, False


def member_failure_action(member: Any, cause_slug: str, is_permission_defective: bool) -> str:
    """``"refuse"`` or ``"warn"`` for a failed member probe.

    * permission-defective (ANY member)      => refuse (worst-member rule)
    * default member, merely degraded        => refuse (group cannot serve)
    * backup member, merely degraded         => warn  (JUDGMENT CALL — a
      transient wallet outage must not block EVERY sonic spawn)
    """
    if is_permission_defective:
        return "refuse"
    if _member_flag(member, "default", False):
        return "refuse"
    return "warn"


# ─────────────────────────────────────────────────────────────────────────
# Provider probe (the default implementation — the injectable seam)
# ─────────────────────────────────────────────────────────────────────────
def default_probe(
    *,
    base_url: str,
    api_key: str,
    member_id: str,
    timeout_s: float,
    max_tokens: int,
) -> ProbeOutcome:
    """Probe ONE group member through the daemon's own client config.

    Uses ``config.llm.base_url`` / ``config.llm.api_key`` — never a
    different provider endpoint.  ``max_tokens`` is floored at 128 by the
    caller: at ``max_tokens=8`` a REASONING model returns HTTP 200 with
    EMPTY content, which is a FALSE failure (it would refuse healthy
    members).  The repo's own probe (``probe-primary.sh``) uses 128 and
    asserts non-empty content with ``finish_reason`` in ``{stop,length}``.
    """
    url = f"{str(base_url).rstrip('/')}/chat/completions"
    payload = {
        "model": member_id,
        "messages": [{"role": "user", "content": "ping"}],
        "max_tokens": int(max_tokens),
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    try:
        with httpx.Client(timeout=float(timeout_s)) as client:
            response = client.post(url, json=payload, headers=headers)
    except httpx.TimeoutException as exc:
        return ProbeOutcome(
            ok=False,
            error_text=f"timeout after {timeout_s}s: {exc}",
            timed_out=True,
        )
    except httpx.HTTPError as exc:
        return ProbeOutcome(ok=False, error_text=f"transport error: {exc}")

    if response.status_code != 200:
        return ProbeOutcome(
            ok=False,
            status_code=response.status_code,
            error_text=(response.text or "")[:2000],
        )

    try:
        data = response.json()
    except ValueError:
        return ProbeOutcome(
            ok=False,
            status_code=200,
            error_text=f"non-JSON body: {(response.text or '')[:500]}",
        )
    if not isinstance(data, Mapping):
        return ProbeOutcome(
            ok=False,
            status_code=200,
            error_text="response body is not a JSON object",
        )

    choices = data.get("choices") or []
    finish_reason: str | None = None
    content = ""
    if choices:
        choice = choices[0] or {}
        finish_reason = choice.get("finish_reason")
        message = choice.get("message") or {}
        content = message.get("content") or ""
        if not isinstance(content, str):
            content = str(content)
    usage = data.get("usage") or {}
    completion_tokens = usage.get("completion_tokens") if isinstance(usage, Mapping) else None
    response_model = data.get("model")

    if not content.strip():
        return ProbeOutcome(
            ok=False,
            status_code=200,
            finish_reason=finish_reason,
            completion_tokens=completion_tokens,
            response_model=response_model,
            error_text=(
                "HTTP 200 with EMPTY content"
                f" (finish_reason={finish_reason}, completion_tokens={completion_tokens})"
            ),
        )

    return ProbeOutcome(
        ok=True,
        status_code=200,
        finish_reason=finish_reason,
        completion_tokens=completion_tokens,
        response_model=response_model,
    )


def fetch_catalog(
    *,
    base_url: str,
    api_key: str,
    timeout_s: float,
) -> list[str] | None:
    """Fetch the PUBLIC model catalog ids (``GET {base_url}/models``).

    Used ONLY for drift detection (STALE / UNMAPPED), never for the
    verdict.  The public catalog is NOT scope-filtered and does NOT expose
    group membership — that is precisely why the member map is
    config-side.  Returns ``None`` when the catalog is unreachable (the
    caller logs and carries on: the drift gap stays LOUD, the verdict
    stays driven by the map).
    """
    url = f"{str(base_url).rstrip('/')}/models"
    headers = {"Authorization": f"Bearer {api_key}"}
    try:
        with httpx.Client(timeout=float(timeout_s)) as client:
            response = client.get(url, headers=headers)
    except httpx.HTTPError as exc:
        logger.warning(
            "sonic_preflight: public catalog fetch failed (%s) — member-map "
            "drift detection is degraded for this window",
            exc,
            extra={"event": "sonic_preflight_catalog_unreachable"},
        )
        return None
    if response.status_code != 200:
        logger.warning(
            "sonic_preflight: public catalog fetch returned HTTP %s — "
            "member-map drift detection is degraded for this window",
            response.status_code,
            extra={"event": "sonic_preflight_catalog_unreachable"},
        )
        return None
    try:
        data = response.json()
    except ValueError:
        return None
    entries = data.get("data") if isinstance(data, Mapping) else None
    if not isinstance(entries, list):
        return None
    ids: list[str] = []
    for entry in entries:
        if isinstance(entry, Mapping) and entry.get("id"):
            ids.append(str(entry["id"]))
    return ids


def validate_member_map_against_catalog(
    member_map: Mapping[str, Any], catalog: Sequence[str]
) -> tuple[list[str], list[str]]:
    """Compare the member map against the public catalog.

    Returns ``(stale, unmapped)``:

    * ``stale`` — mapped members ABSENT from the public catalog (named);
    * ``unmapped`` — catalog ids NOT covered by any map entry (named).

    Disabled members are exempt from the STALE check (a disabled member
    is legitimately absent from the catalog — e.g. ``coding-free2``).
    Group rows (``agentic-group`` and friends) count as COVERED: they are
    group ids, not members.
    """
    covered: set[str] = set()
    stale: list[str] = []
    for group in member_map.values():
        members = (
            group.get("members") if isinstance(group, Mapping) else getattr(group, "members", [])
        ) or []
        group_name = (
            group.get("group") if isinstance(group, Mapping) else getattr(group, "group", "")
        )
        if group_name:
            covered.add(str(group_name).strip().lower())
        for member in members:
            member_id = _member_id(member)
            if not member_id:
                continue
            covered.add(member_id.lower())
            if _member_flag(member, "disabled", False):
                continue
            if not _member_flag(member, "in_catalog", True):
                continue
            if member_id.lower() not in {str(c).strip().lower() for c in catalog}:
                stale.append(member_id)
    catalog_set = {str(c).strip().lower() for c in catalog}
    unmapped = sorted(
        str(c) for c in catalog_set if c and c not in covered
    )
    return stale, unmapped


# ─────────────────────────────────────────────────────────────────────────
# Negative cache (fail-fast only — a cached PASS is NEVER a verdict)
# ─────────────────────────────────────────────────────────────────────────
_FAILURE_CACHE: dict[str, CacheEntry] = {}
_CATALOG_CACHE: dict[str, tuple[float, list[str], list[str]]] = {}
_ANNOUNCED_SKIPPED: set[str] = set()


def _catalog_drift_check(
    *,
    base_url: str,
    api_key: str,
    member_map: Mapping[str, Any],
    timeout_s: float,
    ttl_s: float,
) -> tuple[list[str], list[str]]:
    """Compare the member map against the PUBLIC catalog (best effort).

    Never decides the verdict — it only makes the drift gap LOUD:

    * ``STALE``  — a mapped member is ABSENT from the public catalog;
    * ``UNMAPPED`` — a public catalog id has NO member-map entry.

    The catalog is fetched at most once per TTL (it is enumeration
    metadata, NOT a permission verdict — caching it does not weaken the
    cold-path rule).  A catalog that cannot be read degrades the drift
    detection only; the verdict still comes from the member probes.
    """
    key_hash = hashlib.sha256(str(api_key or "").encode("utf-8")).hexdigest()[:12]
    key = f"{str(base_url).rstrip('/')}|{key_hash}"
    now_ts = time.time()
    cached = _CATALOG_CACHE.get(key)
    if cached is not None and cached[0] > now_ts:
        # The drift result is cached WITH the catalog — the warnings are
        # emitted once per TTL, not once per spawn.
        return cached[1], cached[2]
    catalog = fetch_catalog(
        base_url=base_url, api_key=api_key, timeout_s=timeout_s
    )
    if catalog is None:
        _CATALOG_CACHE[key] = (now_ts + max(float(ttl_s), 0.0), [], [])
        return [], []
    stale, unmapped = validate_member_map_against_catalog(member_map, catalog)
    if stale:
        logger.warning(
            "sonic_preflight: STALE mapped members (absent from the public "
            "catalog): %s",
            ", ".join(sorted(stale)),
            extra={"event": "sonic_preflight_map_stale"},
        )
    if unmapped:
        logger.warning(
            "sonic_preflight: UNMAPPED public catalog ids (no member-map "
            "entry — a member added to the proxy after the map was written "
            "is INVISIBLE to this check): %s",
            ", ".join(unmapped),
            extra={"event": "sonic_preflight_map_unmapped"},
        )
    _CATALOG_CACHE[key] = (now_ts + max(float(ttl_s), 0.0), stale, unmapped)
    return stale, unmapped


def provider_fingerprint(base_url: str, member_id: str, api_key: str) -> str:
    """The cache key: base_url + member id + a short hash of the api_key.

    A provider change (new base_url or a rotated key) invalidates the
    entry — the fingerprint moves.
    """
    key_hash = hashlib.sha256(str(api_key or "").encode("utf-8")).hexdigest()[:12]
    raw = f"{str(base_url).rstrip('/')}|{member_id}|{key_hash}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def lookup_cached_outcome(key: str) -> CacheEntry | None:
    """The raw cache entry for a provider fingerprint (PASS or FAIL).

    Expired entries are dropped.  Whether a cached entry may SETTLE the
    verdict is decided by :func:`cached_outcome_may_settle` — the cold
    path rule lives there, not here.
    """
    entry = _FAILURE_CACHE.get(key)
    if entry is None:
        return None
    if entry.expires_at <= time.time():
        _FAILURE_CACHE.pop(key, None)
        return None
    return entry


def cached_outcome_may_settle(entry: CacheEntry | None) -> bool:
    """May a cached entry settle the verdict? ONLY a RECENT FAIL may.

    ⛔ THE COLD-PATH RULE: a cached PASS must NEVER be served as the
    verdict — the verdict requires a COLD probe of every member.  A
    cached FAIL may short-circuit the probe (fail-fast negative cache);
    a cached PASS never does.
    """
    return entry is not None and not entry.ok


def store_cached_outcome(
    key: str, *, ok: bool, reason: str, detail: str, ttl_s: float
) -> None:
    """Record a cache entry.

    The normal path stores FAILURES only (:func:`store_failure_cache`).
    A PASS entry may be stored (it is never served as a verdict) — the
    pack uses that to prove the cold path wins.
    """
    if ttl_s <= 0:
        return
    _FAILURE_CACHE[key] = CacheEntry(
        key=key,
        ok=bool(ok),
        reason=reason,
        detail=detail,
        expires_at=time.time() + float(ttl_s),
    )


def store_failure_cache(
    key: str, *, reason: str, detail: str, ttl_s: float
) -> None:
    """Record a RECENT FAILURE (the only cacheable outcome)."""
    store_cached_outcome(key, ok=False, reason=reason, detail=detail, ttl_s=ttl_s)


def clear_failure_cache() -> None:
    """Drop every cache entry (used by the pack between scenarios)."""
    _FAILURE_CACHE.clear()


# ─────────────────────────────────────────────────────────────────────────
# The gate
# ─────────────────────────────────────────────────────────────────────────
def _provider_host(base_url: str) -> str:
    try:
        return urlparse(str(base_url)).netloc or str(base_url)
    except Exception:  # pragma: no cover - urlparse is total in practice
        return str(base_url)


def run_sonic_preflight(
    *,
    agent_id: str,
    model: str | None,
    metadata: Any | None,
    config: Any,
    probe: Callable[..., ProbeOutcome] | None = None,
    now: Callable[[], float] = time.monotonic,
) -> PreflightReport:
    """Evaluate the pre-flight for one spawn.

    Raises :class:`SonicPreflightError` when the spawn must be REFUSED.
    Returns a :class:`PreflightReport` when the spawn may proceed (or
    when the check was skipped — a non-sonic agent, or the kill-switch
    off — in which case ``skipped`` is True and NO probe was made).
    """
    report = PreflightReport(agent_id=str(agent_id), model=str(model or "").strip())

    # ── Gate 0: kill-switch + agent set. The hot path stays FREE for
    # every agent outside the configured set — this is the FIRST
    # predicate, before any probe, any catalog fetch, any config walk.
    if not is_preflight_enabled(config):
        report.skipped = True
        report.skip_reason = "kill-switch-off"
        return report
    if not is_preflight_agent(agent_id, config):
        report.skipped = True
        report.skip_reason = "agent-outside-configured-set"
        return report

    effective_model = str(model or "").strip()
    report.model = effective_model
    llm_config = getattr(config, "llm", None)
    base_url = str(getattr(llm_config, "base_url", "") or "")
    api_key = str(getattr(llm_config, "api_key", "") or "")
    provider = _provider_host(base_url)

    def _refuse(reason: str, member: str, detail: str) -> None:
        raise SonicPreflightError(
            agent_id=str(agent_id),
            model=effective_model,
            member=member,
            provider=provider,
            reason=reason,
            detail=detail,
        )

    # ── Dimension 1: PERMISSION ─────────────────────────────────────
    if not effective_model:
        _refuse(
            REASON_ENUMERATION_UNAVAILABLE,
            effective_model or "<unresolved>",
            "the effective model could not be resolved — the serving group "
            "cannot be enumerated, so completeness cannot be claimed",
        )
    if not is_model_allowed(effective_model, config):
        _refuse(
            REASON_NOT_ALLOWED,
            effective_model,
            "the effective model is not in config.llm.allowed_models "
            f"({getattr(llm_config, 'allowed_models', None)})",
        )

    # ── Dimension 2: TOOL-PROFILE ───────────────────────────────────
    # Evaluated BEFORE the purpose-bound rule on purpose: with
    # ``model_vision`` defaulting to the ``vision`` alias, a purpose-bound
    # check FIRST would swallow every vision pin and the tool-profile rule
    # would be unreachable for the very model it targets (a shadowed
    # dimension is a dead dimension).  The purpose-bound rule still fires
    # for every non-vision purpose model (title / keywords / quick /
    # compaction / skill-evolution / image-gen / decision).
    vision_models = resolve_vision_capable_models(config)
    if effective_model.lower() in vision_models and not agent_allows_image_category(metadata):
        _refuse(
            REASON_TOOL_PROFILE,
            effective_model,
            "the effective model is vision-capable "
            f"({sorted(vision_models)}) but the agent's tool allow-list has no "
            f"'{IMAGE_TOOL_CATEGORY}' category — the model cannot do the work "
            "the agent's tool profile assumes",
        )

    # ── Dimension 1b: PERMISSION (purpose-bound) ────────────────────
    purpose_bound = collect_purpose_bound_models(config)
    if effective_model.lower() in purpose_bound:
        _refuse(
            REASON_PURPOSE_BOUND,
            effective_model,
            "the effective model is purpose-bound (a fixed lane owns it: "
            "title / keywords / quick / vision / compaction / skill-evolution / "
            "image-gen / decision) — pinning an agent to it resolves the model "
            "for a DIFFERENT role",
        )

    # ── Dimension 3: SERVABILITY (per GROUP MEMBER) ─────────────────
    member_map = resolve_member_map(config)
    resolved_group = resolve_group_for_model(effective_model, member_map)
    if resolved_group is None:
        _refuse(
            REASON_ENUMERATION_UNAVAILABLE,
            effective_model,
            "no member-map entry for the effective model — the serving group's "
            "membership cannot be enumerated (the public catalog does NOT "
            "expose group membership), so completeness cannot be claimed",
        )
    group_alias, group = resolved_group
    group_name = _group_name(group, group_alias)
    report.group = group_name
    members = resolve_group_members(group)
    if not members:
        _refuse(
            REASON_ENUMERATION_UNAVAILABLE,
            group_name,
            "the mapped group has no routable members — the serving group "
            "cannot be enumerated",
        )
    report.members = [_member_id(m) for m in members]

    if not _group_enumeration_complete(group):
        report.warnings.append(
            f"group '{group_name}' enumeration is INCOMPLETE "
            f"({_group_note(group)}) — members added to the proxy after the "
            "map was written are INVISIBLE to this check"
        )
        logger.warning(
            "sonic_preflight: group %s enumeration is INCOMPLETE — %s",
            group_name,
            _group_note(group),
            extra={"event": "sonic_preflight_enumeration_incomplete"},
        )

    # ── Probe EVERY member (cold). A cached PASS is never a verdict; a
    # cached FAIL may short-circuit the probe (fail-fast negative cache).
    probe_fn = probe if probe is not None else default_probe
    per_member_timeout = resolve_probe_timeout_s(config)
    max_tokens = resolve_probe_max_tokens(config)
    deadline_s = resolve_deadline_s(config)
    ttl_s = float(_cfg(config, "sonic_preflight", "failure_cache_ttl_s", 60.0) or 0.0)
    started = now()

    # ── Drift detection (best effort — it NEVER decides the verdict).
    # The public catalog is read at most once per TTL; the fetch is
    # bounded by the REMAINING deadline so the whole pre-flight stays
    # inside its budget.
    remaining = deadline_s - (now() - started)
    if remaining > 0:
        _catalog_drift_check(
            base_url=base_url,
            api_key=api_key,
            member_map=member_map,
            timeout_s=min(per_member_timeout, 5.0, remaining),
            ttl_s=float(
                _cfg(config, "sonic_preflight", "catalog_cache_ttl_s", 300.0) or 0.0
            ),
        )

    for member in members:
        member_id = _member_id(member)
        remaining = deadline_s - (now() - started)
        if remaining <= 0:
            _refuse(
                REASON_PREFLIGHT_DEADLINE,
                member_id,
                f"the pre-flight deadline ({deadline_s}s) expired before every "
                "member was probed — failing closed instead of hanging the spawn",
            )
        timeout_s = min(per_member_timeout, remaining)
        cache_key = provider_fingerprint(base_url, member_id, api_key)
        cached = lookup_cached_outcome(cache_key)
        if cached_outcome_may_settle(cached):
            # Fail-fast: a RECENT FAIL may be served. A cached PASS never is
            # (see ``cached_outcome_may_settle`` — the cold path wins).
            _refuse(
                cached.reason,
                member_id,
                f"cause={cached.reason}; cached failure (fingerprint={cache_key[:12]}) "
                f"— {cached.detail}",
            )
        outcome = probe_fn(
            base_url=base_url,
            api_key=api_key,
            member_id=member_id,
            timeout_s=timeout_s,
            max_tokens=max_tokens,
        )
        if not outcome.ok and outcome.is_truncated_empty:
            # Bounded false-positive guard: a reasoning model can spend the
            # whole budget on reasoning and return HTTP 200 with EMPTY
            # content. ONE retry with a doubled budget before believing it.
            retry = probe_fn(
                base_url=base_url,
                api_key=api_key,
                member_id=member_id,
                timeout_s=timeout_s,
                max_tokens=min(max_tokens * 2, 512),
            )
            if retry.ok:
                outcome = retry
                report.warnings.append(
                    f"member {member_id} returned empty content on the first "
                    "probe and non-empty content on the bounded retry"
                )
        if outcome.ok:
            continue

        cause, permission_defective = classify_probe_failure(outcome)
        action = member_failure_action(member, cause, permission_defective)
        detail = (
            f"cause={cause}; status={outcome.status_code}; "
            f"finish_reason={outcome.finish_reason}; "
            f"completion_tokens={outcome.completion_tokens}; "
            f"served_model={outcome.response_model}; "
            f"detail={outcome.error_text[:400]}"
        )
        if action == "warn":
            report.warnings.append(
                f"member {member_id} is degraded but not permission-defective "
                f"(cause={cause}) — WARNING only (a degraded BACKUP does not "
                "refuse the spawn)"
            )
            logger.warning(
                "sonic_preflight: member %s degraded (cause=%s, status=%s) — "
                "warning only (backup member); the group may route to it",
                member_id,
                cause,
                outcome.status_code,
                extra={"event": "sonic_preflight_member_degraded"},
            )
            continue

        reason = (
            REASON_MEMBER_PERMISSION_DEFECT
            if permission_defective
            else REASON_MEMBER_DEGRADED
        )
        store_failure_cache(cache_key, reason=reason, detail=detail, ttl_s=ttl_s)
        logger.warning(
            "sonic_preflight: refusing spawn — agent=%s model=%s member=%s "
            "reason=%s cause=%s status=%s",
            agent_id,
            effective_model,
            member_id,
            reason,
            cause,
            outcome.status_code,
            extra={"event": "sonic_preflight_blocked"},
        )
        _refuse(reason, member_id, detail)

    logger.info(
        "sonic_preflight: PASS agent=%s model=%s group=%s members=%s",
        agent_id,
        effective_model,
        group_name,
        ",".join(report.members),
        extra={"event": "sonic_preflight_passed"},
    )
    return report


def _group_enumeration_complete(group: Any) -> bool:
    if isinstance(group, Mapping):
        value = group.get("enumeration_complete", True)
    else:
        value = getattr(group, "enumeration_complete", True)
    return True if value is None else bool(value)


def _group_note(group: Any) -> str:
    if isinstance(group, Mapping):
        value = group.get("note", "")
    else:
        value = getattr(group, "note", "")
    return str(value or "no note recorded")


def describe_member_map(member_map: Mapping[str, Any]) -> str:
    """A one-line-per-alias dump of the map (operator-facing)."""
    lines: list[str] = []
    for alias, group in (member_map or {}).items():
        members = resolve_group_members(group)
        ids = ", ".join(_member_id(m) for m in members)
        lines.append(f"{alias} -> {_group_name(group, alias)} [{ids}]")
    return "\n".join(lines)


__all__ = [
    "CacheEntry",
    "IMAGE_TOOL_CATEGORY",
    "PreflightReport",
    "ProbeOutcome",
    "REASON_AUTH",
    "REASON_DEPRECATED_MODEL",
    "REASON_ENUMERATION_UNAVAILABLE",
    "REASON_MEMBER_DEGRADED",
    "REASON_MEMBER_PERMISSION_DEFECT",
    "REASON_NOT_ALLOWED",
    "REASON_NOT_PERMITTED",
    "REASON_PREFLIGHT_DEADLINE",
    "REASON_PROVIDER_ERROR",
    "REASON_PURPOSE_BOUND",
    "REASON_QUOTA",
    "REASON_TIMEOUT",
    "REASON_TOOL_PROFILE",
    "REASON_TRAINING_GATE",
    "SonicPreflightError",
    "TRAINING_GATE_HINT",
    "TRAINING_GATE_MARKER",
    "agent_allows_image_category",
    "cached_outcome_may_settle",
    "classify_probe_failure",
    "clear_failure_cache",
    "collect_purpose_bound_models",
    "default_probe",
    "describe_member_map",
    "fetch_catalog",
    "is_model_allowed",
    "is_preflight_agent",
    "is_preflight_enabled",
    "lookup_cached_outcome",
    "member_failure_action",
    "provider_fingerprint",
    "resolve_group_for_model",
    "resolve_group_members",
    "resolve_vision_capable_models",
    "run_sonic_preflight",
    "store_cached_outcome",
    "store_failure_cache",
    "validate_member_map_against_catalog",
]
