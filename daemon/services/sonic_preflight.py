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
  spawn, naming that MEMBER and its RESOLVED UPSTREAM.  This is the
  worst-member rule on the permission class, and it is the class that
  killed the testers.
* ``INCONCLUSIVE`` (HTTP 200 + a parsed body with no usable content):
  WARN, do NOT refuse.  ⛔ MEASURED CORRECTION (2026-12-05 ~19:4x UTC,
  superseding the earlier "HTTP 200 + non-empty content => PASS" rule):
  EMPTY CONTENT IS AN INTERMITTENT MEMBER-STATE ON A HEALTHY ALIAS — 2
  of 5 probes on the ``coding`` alias returned HTTP 200 with EMPTY
  content (``finish_reason='stop'``) and the SAME request returned
  content on a later probe.  The measured PASS criterion is::

      PASS = HTTP 200 AND a parsed body AND non-empty content AND
      finish_reason in {stop, length}

  and an empty-content response is re-probed ONCE (a doubled token
  budget) and then WARNED.  Refusing on it would be a false-positive
  storm against healthy members.
* ``DEFAULT member not healthy`` => REFUSE (the group cannot serve).
* ``BACKUP member merely DEGRADED`` (wallet/quota exhaustion, timeout,
  5xx) => WARN, do NOT refuse.

  ⚠️ JUDGMENT CALL (flagged for reviewer adjudication): refusing on a
  transient wallet outage would block EVERY sonic spawn, because the
  ``agentic`` group's backups ``9router-sonnet`` and ``opendesign-flash``
  are wallet-dead (measured 2026-12-05: HTTP 502
  ``insufficient_balance``).  A backup member that is merely degraded
  therefore WARNS.  A permission-defective backup still REFUSES.

  ⚠️ AND A CAVEAT THAT MUST BE STATED WITH IT: WARN-only is correct for
  a PRE-FLIGHT (do not block a healthy spawn on a degraded backup), but
  it is NOT a runtime guarantee — a degraded member CAN still kill a
  turn at runtime when the group cannot fail over.  Measured 2026-12-04
  14:59:38, instance 775569b9 (agent=coder, model=coding): "[code=
  insufficient_balance] Coding Plan quota is exhausted and wallet
  balance is insufficient ... quota resets at 2026-12-08T11:43:43Z" —
  the SAME terminal kill shape as the training gate.

WHY THIS GATE EXISTS (the mechanism, measured)
----------------------------------------------
Both fault classes are TERMINAL, NON-RETRYABLE, and kill the turn — no
wrong model, no silent capability loss, no degraded-but-working
response: provider error -> llm_error_classifier "Non-retryable API
error" -> graph "Unexpected error after retries" -> task_failed
(error_type=execution_error) -> instance finalized FAILED -> error
report to the parent.  The request dies at its FIRST token; in-flight
work in that turn is lost.  Two dated classes: (a) TRAINING GATE — all
76 hits in ONE log rotation window (2026-12-03 07:45:45 -> 07:48:13),
5 distinct instances killed, ZERO occurrences from 2026-12-03 10:55
through 2026-12-05 19:40 (the gate does NOT reproduce now — a
pre-flight, not a monitor, is what survives that intermittency);
(b) WALLET/QUOTA — a separate, MORE RECENT live fault (2026-12-04).
And: NO deprecation-class error appears anywhere in the retained 5-day
daemon logs — that symptom is PROXY-SIDE and not daemon-observable,
which is another reason the pre-flight must PROBE the provider rather
than trust daemon logs.

CACHE (the cold-path rule)
---------------------------
The COLD path wins.  A cached PASS must NEVER be served as the verdict —
the verdict requires a COLD probe of every member.  The only cache entry
that may short-circuit a probe is a RECENT FAIL (fail-fast negative
cache), keyed by a provider fingerprint (base_url + member id + a short
hash prefix of the api_key) so a provider change invalidates it.  Default:
a COLD probe per member per spawn — the cost is N probes per spawn,
where N is the member count of the serving group.

CACHE (the concurrency contract — f1-cachelocks)
-------------------------------------------------
The two module dicts (``_FAILURE_CACHE``, ``_CATALOG_CACHE``) are
PROCESS-GLOBAL, and sonic spawns run on worker threads — so two spawns
can hit them CONCURRENTLY.  Every read-modify-write on
``_FAILURE_CACHE`` (lookup-with-expiry-pop, store, clear) holds
``_FAILURE_CACHE_LOCK``; the WHOLE check→fetch→store sequence of the
catalog drift check holds ``_CATALOG_LOCK``, which makes the public
catalog fetch happen AT MOST ONCE per TTL even under a concurrent cold
burst — a waiter blocks for at most one fetch timeout (≤ 5 s at the
call site) and then hits the fresh cache, strictly less work than
fetching itself.  The locks are never held together and never held
while a member probe runs; ``__all__``, the dict names, and every
injectable seam are unchanged (the packs patch ``sp.fetch_catalog`` and
clear ``sp._CATALOG_CACHE`` directly).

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
import threading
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
REASON_INCONCLUSIVE = "inconclusive"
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
#:
#: Measured note (2026-12-05): NO deprecation-class error appears anywhere
#: in the retained 5-day daemon logs (only metric-alias deprecation
#: warnings) — the deprecation symptom is PROXY-SIDE and not
#: daemon-observable, which is exactly why the pre-flight PROBES the
#: provider rather than trusting daemon logs.
DEPRECATED_MARKERS = (
    "deprecated",
    "model is retired",
    "no longer supported",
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

    ``ok`` is True only on the MEASURED pass criterion (2026-12-05):

        PASS = HTTP 200 AND a parsed body AND non-empty content AND
        ``finish_reason`` in ``{stop, length}``.

    ⛔ CORRECTION (measured 2026-12-05 ~19:4x UTC, superseding the
    "HTTP 200 + non-empty content" rule): EMPTY CONTENT IS AN
    INTERMITTENT MEMBER-STATE ON A HEALTHY ALIAS — 2 of 5 probes on the
    ``coding`` alias returned HTTP 200 with EMPTY content
    (``finish_reason='stop'``), and the SAME request returned content on
    a later probe.  ``finish_reason='length'`` also occurs (the 128-token
    budget consumed by reasoning).  So an empty-content response is
    INCONCLUSIVE/DEGRADED — it is re-probed once and then WARNED; it
    NEVER refuses the spawn on its own (a refusal there would be a
    false-positive storm against healthy members).
    """

    ok: bool
    status_code: int | None = None
    finish_reason: str | None = None
    completion_tokens: int | None = None
    response_model: str | None = None
    error_text: str = ""
    detail: str = ""
    timed_out: bool = False
    #: True for HTTP 200 + a parsed body that carried NO usable content
    #: (or an unexpected ``finish_reason``) — the INCONCLUSIVE class.
    empty_content: bool = False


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
        ["sonic-leader", "sonic-developer", "sonic-coder", "sonic-reviewer", "sonic-tester", "adaptive-developer", "adaptive-coder", "adaptive-tester", "adaptive-code-reviewer"],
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

    INCONCLUSIVE (=> WARN only, NEVER a refusal): HTTP 200 with a parsed
    body but no usable content (the measured intermittent member-state on
    a healthy alias).

    DEGRADED (=> a BACKUP member only WARNS; a DEFAULT member still
    refuses because the group cannot serve): wallet / quota exhaustion,
    auth failure, timeout, 5xx, anything else.
    """
    text = f"{outcome.error_text} {outcome.detail}".lower()
    # The permission-class markers are checked FIRST: a training-gate
    # body returned with HTTP 200 must still refuse.
    if TRAINING_GATE_MARKER in text:
        return REASON_TRAINING_GATE, True
    if any(marker in text for marker in DEPRECATED_MARKERS):
        return REASON_DEPRECATED_MODEL, True
    if any(marker in text for marker in NOT_PERMITTED_MARKERS):
        return REASON_NOT_PERMITTED, True
    if outcome.empty_content:
        return REASON_INCONCLUSIVE, False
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


def member_failure_action(
    member: Any,
    cause_slug: str,
    is_permission_defective: bool,
    *,
    inconclusive: bool = False,
) -> str:
    """``"refuse"`` or ``"warn"`` for a failed member probe.

    * permission-defective (ANY member)      => refuse (worst-member rule)
    * INCONCLUSIVE (empty content)           => warn  (NEVER refuse: an
      empty-content response is an intermittent member-state on a healthy
      alias — measured 2026-12-05, 2 of 5 probes on ``coding`` — and a
      refusal there would be a false-positive storm)
    * default member, merely degraded        => refuse (group cannot serve)
    * backup member, merely degraded         => warn  (JUDGMENT CALL — a
      transient wallet outage must not block EVERY sonic spawn)

    ⚠️ CAVEAT (measured 2026-12-04 14:59:38, instance 775569b9,
    agent=coder, model=coding: "[code=insufficient_balance] Coding Plan
    quota is exhausted and wallet balance is insufficient ... quota resets
    at 2026-12-08T11:43:43Z"): the WARN-only degraded class is correct
    for a PRE-FLIGHT (do not block a healthy spawn on a degraded backup),
    but it is NOT a runtime guarantee — a degraded member CAN still kill
    a turn at runtime when the group cannot fail over.  775569b9 died
    exactly that way (terminal, non-retryable provider error -> task
    failed -> instance finalized FAILED).
    """
    if is_permission_defective:
        return "refuse"
    if inconclusive:
        return "warn"
    if _member_flag(member, "default", False):
        return "refuse"
    return "warn"


def member_annotation(member: Any) -> tuple[str, str]:
    """The RECORDED upstream/wallet annotation of a mapped member.

    ⓘ INFORMATION ONLY — never a verdict input.  The gate's verdict comes
    from the LIVE per-member probe (the response ``model`` field of a
    DIRECT member request).  This helper exists so the operator can see
    the recorded value next to the live one (and so a stale annotation is
    visible), NOT so it can stand in for a probe.  A member whose
    recorded upstream differs from the LIVE one is a DRIFT SIGNAL
    (warning) — never a verdict change.
    """
    if isinstance(member, Mapping):
        upstream = member.get("resolved_upstream", "")
        wallet = member.get("wallet", "")
    else:
        upstream = getattr(member, "resolved_upstream", "")
        wallet = getattr(member, "wallet", "")
    return str(upstream or ""), str(wallet or "")


def build_member_failure_detail(
    outcome: ProbeOutcome,
    cause_slug: str,
    member: Any = None,
) -> str:
    """The failure detail carried by the refusal.

    It names the RESOLVED UPSTREAM — ALWAYS the LIVE probe value
    (``outcome.response_model``, the response ``model`` field of the
    DIRECT member request: measured ``coding-free`` -> ``glm-5.3-flash``,
    ``coding2`` -> ``glm-5.3-flash``, ``coding3`` -> ``hy4-flash``,
    ``coding4`` -> ``MiniMax-M3.1-Flash``, ``agentic-Main`` -> ``glm-5.4``,
    ``quick-main`` -> ``glm-5.3-flash``) — together with the finish
    reason, the token count and the status code, so a future false
    positive is diagnosable from the error text alone.

    ⓔ ``member`` is accepted ONLY as the counter-mutation seam: the
    defect class guarded against here is a verdict that reads the
    member's RECORDED upstream instead of the LIVE probe value.  The
    implementation deliberately IGNORES the recorded annotation — the
    upstream in this text is always ``outcome.response_model``.
    """
    return (
        f"cause={cause_slug}; status={outcome.status_code}; "
        f"finish_reason={outcome.finish_reason}; "
        f"completion_tokens={outcome.completion_tokens}; "
        f"resolved_upstream={outcome.response_model or 'unknown'}; "
        f"detail={outcome.error_text[:400]}"
    )


# ─────────────────────────────────────────────────────────────────────────
# Provider probe (the default implementation — the injectable seam)
# ─────────────────────────────────────────────────────────────────────────
#: The ``finish_reason`` values that count as a PASS (measured 2026-12-05:
#: the proxy returns ``stop``; ``length`` occurs when the 128-token budget
#: is consumed by reasoning).
PASS_FINISH_REASONS = ("stop", "length")


def interpret_response(
    status_code: int,
    data: Any,
    raw_text: str = "",
) -> ProbeOutcome:
    """Apply the MEASURED pass criterion to one provider response.

    THE PASS CRITERION (2026-12-05 correction — supersedes the earlier
    "HTTP 200 + non-empty content" rule)::

        PASS = HTTP 200 AND a parsed body AND non-empty content AND
        finish_reason in {stop, length}

    Anything else that is NOT a hard failure (HTTP 200 + a parsed body
    with no usable content, or an unexpected ``finish_reason``) is the
    INCONCLUSIVE class: EMPTY CONTENT IS AN INTERMITTENT MEMBER-STATE ON
    A HEALTHY ALIAS (measured: 2 of 5 probes on the ``coding`` alias
    returned HTTP 200 + EMPTY content with ``finish_reason='stop'``, and
    the SAME request returned content on a later probe).  An
    inconclusive outcome is re-probed ONCE by the caller and then WARNED
    — it NEVER refuses the spawn on its own.

    The response ``model`` field is the RESOLVED UPSTREAM for a DIRECT
    member request (measured: ``coding-free`` -> ``glm-5.3-flash``,
    ``coding2`` -> ``glm-5.3-flash``, ``coding3`` -> ``hy4-flash``,
    ``coding4`` -> ``MiniMax-M3.1-Flash``, ``agentic-Main`` -> ``glm-5.4``,
    ``quick-main`` -> ``glm-5.3-flash``).  An ALIAS request MASKS the
    serving member (the response ``model`` echoes the requested alias),
    which is exactly why the per-member instrument addresses each member
    DIRECTLY and records the resolved upstream.
    """
    raw = (raw_text or "")[:2000]
    response_model: Any = None
    finish_reason: Any = None
    completion_tokens: Any = None
    content = ""

    if isinstance(data, Mapping):
        response_model = data.get("model")
        choices = data.get("choices") or []
        if choices and isinstance(choices[0], Mapping):
            choice = choices[0]
            finish_reason = choice.get("finish_reason")
            message = choice.get("message") or {}
            if isinstance(message, Mapping):
                raw_content = message.get("content") or ""
                content = raw_content if isinstance(raw_content, str) else str(raw_content)
        usage = data.get("usage") or {}
        if isinstance(usage, Mapping):
            completion_tokens = usage.get("completion_tokens")

    if status_code != 200:
        return ProbeOutcome(
            ok=False,
            status_code=status_code,
            finish_reason=finish_reason,
            completion_tokens=completion_tokens,
            response_model=response_model,
            error_text=raw or f"HTTP {status_code}",
        )

    if not isinstance(data, Mapping):
        return ProbeOutcome(
            ok=False,
            status_code=200,
            response_model=response_model,
            error_text=f"non-JSON body: {raw[:500]}",
        )

    if content.strip() and finish_reason in PASS_FINISH_REASONS:
        return ProbeOutcome(
            ok=True,
            status_code=200,
            finish_reason=finish_reason,
            completion_tokens=completion_tokens,
            response_model=response_model,
        )

    # HTTP 200 + a parsed body, but no usable content (or an unexpected
    # finish_reason): the INCONCLUSIVE class.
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
        detail=raw[:1000],
        empty_content=True,
    )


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
    different provider endpoint.  The member is addressed DIRECTLY (not
    through its alias): a DIRECT member request API-reads the member's
    RESOLVED UPSTREAM in the response ``model`` field, while an alias
    request masks it.

    ``max_tokens`` is floored at 128 by the caller: at ``max_tokens=8`` a
    REASONING model returns HTTP 200 with EMPTY content, which is a
    FALSE failure.  The repo's own probe (``probe-primary.sh``) uses 128
    and asserts non-empty content with ``finish_reason`` in
    ``{stop,length}``.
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

    try:
        data = response.json()
    except ValueError:
        data = None
    return interpret_response(response.status_code, data, response.text or "")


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
# CONCURRENCY (f1-cachelocks): the two dicts below are PROCESS-GLOBAL
# module state and — since sonic spawns run on worker threads — can be
# touched by CONCURRENT ``run_sonic_preflight`` calls.  Every
# read-modify-write on ``_FAILURE_CACHE`` holds ``_FAILURE_CACHE_LOCK``;
# the whole check→fetch→store sequence in ``_catalog_drift_check`` holds
# ``_CATALOG_LOCK`` (so the public catalog is fetched AT MOST ONCE per
# TTL even under a concurrent cold burst — a waiter blocks at most one
# fetch timeout, ≤ 5 s, then hits the fresh cache).  The locks are NEVER
# held together, and ``_CATALOG_LOCK`` is never held while a member probe
# runs (the probe path never enters ``_catalog_drift_check``).
_FAILURE_CACHE: dict[str, CacheEntry] = {}
_CATALOG_CACHE: dict[str, tuple[float, list[str], list[str]]] = {}
_FAILURE_CACHE_LOCK = threading.Lock()
_CATALOG_LOCK = threading.Lock()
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

    CONCURRENCY CONTRACT (f1-cachelocks): the WHOLE check→fetch→store
    sequence runs under the module-level ``_CATALOG_LOCK``, so a
    concurrent cold burst performs EXACTLY ONE ``fetch_catalog`` call —
    every waiter blocks for at most one fetch timeout (bounded by the
    caller's ``timeout_s``, ≤ 5 s at the call site) and then hits the
    fresh cache, which is strictly less work than fetching itself.  The
    lock is never held while a member probe runs, and never held
    together with ``_FAILURE_CACHE_LOCK``.
    """
    key_hash = hashlib.sha256(str(api_key or "").encode("utf-8")).hexdigest()[:12]
    key = f"{str(base_url).rstrip('/')}|{key_hash}"
    with _CATALOG_LOCK:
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
            _CATALOG_CACHE[key] = (
                now_ts + max(float(ttl_s), 0.0),
                [],
                [],
            )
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

    The get → expire-check → pop sequence is atomic under
    ``_FAILURE_CACHE_LOCK`` (concurrent spawns share this process-global
    dict).
    """
    with _FAILURE_CACHE_LOCK:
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


def _store_entry_unlocked(
    key: str, *, ok: bool, reason: str, detail: str, ttl_s: float
) -> None:
    """Write one ``_FAILURE_CACHE`` entry — CALLER HOLDS THE LOCK."""
    if ttl_s <= 0:
        return
    _FAILURE_CACHE[key] = CacheEntry(
        key=key,
        ok=bool(ok),
        reason=reason,
        detail=detail,
        expires_at=time.time() + float(ttl_s),
    )


def store_cached_outcome(
    key: str, *, ok: bool, reason: str, detail: str, ttl_s: float
) -> None:
    """Record a cache entry.

    The normal path stores FAILURES only (:func:`store_failure_cache`).
    A PASS entry may be stored (it is never served as a verdict) — the
    pack uses that to prove the cold path wins.

    The write is guarded by ``_FAILURE_CACHE_LOCK``.
    """
    with _FAILURE_CACHE_LOCK:
        _store_entry_unlocked(
            key, ok=ok, reason=reason, detail=detail, ttl_s=ttl_s
        )


def store_failure_cache(
    key: str, *, reason: str, detail: str, ttl_s: float
) -> None:
    """Record a RECENT FAILURE (the only cacheable outcome).

    The write is guarded by ``_FAILURE_CACHE_LOCK`` (same lock as
    :func:`store_cached_outcome` — the delegation is inlined onto a
    shared lock-held writer so one plain ``Lock`` never re-enters
    itself).
    """
    with _FAILURE_CACHE_LOCK:
        _store_entry_unlocked(
            key, ok=False, reason=reason, detail=detail, ttl_s=ttl_s
        )


def clear_failure_cache() -> None:
    """Drop every cache entry (used by the pack between scenarios).

    The clear is guarded by ``_FAILURE_CACHE_LOCK``.
    """
    with _FAILURE_CACHE_LOCK:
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
        if not outcome.ok and outcome.empty_content:
            # C1 — EMPTY CONTENT IS AN INTERMITTENT MEMBER-STATE ON A
            # HEALTHY ALIAS (measured 2026-12-05: 2 of 5 probes on the
            # `coding` alias returned HTTP 200 with EMPTY content,
            # finish_reason='stop', and the SAME request returned content
            # on a later probe).  Re-probe ONCE with a doubled budget
            # before believing it; the inconclusive class NEVER refuses.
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
                    "probe and non-empty content on the bounded re-probe"
                )
            else:
                outcome = retry
        if outcome.ok:
            # ⓘ INFORMATION ONLY: the RECORDED upstream/wallet annotation
            # is compared against the LIVE probe value so a stale
            # annotation is visible to the operator.  It NEVER changes the
            # verdict — the verdict is the live probe, full stop.
            recorded_upstream, recorded_wallet = member_annotation(member)
            live_upstream = str(outcome.response_model or "")
            if recorded_upstream and live_upstream and recorded_upstream != live_upstream:
                report.warnings.append(
                    f"member {member_id} resolved to {live_upstream} LIVE but the "
                    f"map records {recorded_upstream} — the recorded annotation "
                    "is stale (INFORMATION ONLY: the verdict is the live probe)"
                )
                logger.warning(
                    "sonic_preflight: member %s upstream drift — live=%s "
                    "recorded=%s wallet=%s (information only; the verdict is "
                    "the live probe)",
                    member_id,
                    live_upstream,
                    recorded_upstream,
                    recorded_wallet or "unknown",
                    extra={"event": "sonic_preflight_annotation_drift"},
                )
            continue

        cause, permission_defective = classify_probe_failure(outcome)
        inconclusive = bool(outcome.empty_content)
        action = member_failure_action(
            member, cause, permission_defective, inconclusive=inconclusive
        )
        detail = build_member_failure_detail(outcome, cause, member)
        if action == "warn":
            if inconclusive:
                report.warnings.append(
                    f"member {member_id} was INCONCLUSIVE (cause={cause}, "
                    "empty content on the direct member probe) — WARNING only, "
                    "never a refusal: an empty-content response is an "
                    "intermittent member-state on a healthy alias"
                )
            else:
                report.warnings.append(
                    f"member {member_id} is degraded but not permission-defective "
                    f"(cause={cause}) — WARNING only (a degraded BACKUP does not "
                    "refuse the spawn; this is NOT a runtime guarantee — a "
                    "degraded member can still kill a turn when the group cannot "
                    "fail over)"
                )
            logger.warning(
                "sonic_preflight: member %s not confirmed healthy "
                "(cause=%s, status=%s, resolved_upstream=%s) — warning only; "
                "the group may route to it",
                member_id,
                cause,
                outcome.status_code,
                outcome.response_model,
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
            "reason=%s cause=%s status=%s resolved_upstream=%s",
            agent_id,
            effective_model,
            member_id,
            reason,
            cause,
            outcome.status_code,
            outcome.response_model,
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
