#!/usr/bin/env python3
"""Checker for pack ``sonic_model_preflight_unit_test``.

THE SPINE OF THE PRE-FLIGHT GATE IS THIS MUTATION MATRIX.  Every leg is
(a) proven GREEN on a fake provider and (b) proven RED by ONE planted
counter-mutation.  A leg that stays green under its own counter-mutation
is a FAIL of the pack (never a skip) — a green run on a literal string
alone is a green comment, not a gate (POK
``mutation-01-guards-need-counter-mutation``).

NO NETWORK, NO DB, NO DAEMON BOOT.  The checker:

* plants a FAKE provider through the daemon's injectable probe seam
  (``run_sonic_preflight(..., probe=...)``);
* installs a NETWORK TRIPWIRE over ``sonic_preflight.httpx`` — any
  attribute access on it raises, so a single accidental real HTTP call
  fails the pack loudly (this is HOW the "never contacts the live
  provider" property is PROVED, not asserted);
* patches ``sonic_preflight.fetch_catalog`` with a fake catalog (the
  public-catalog drift detector must not reach the network either).

The legs:

  L1  the verbatim training-gate error on a MEMBER  => RED, naming agent
      AND model AND member
  L2  a model that resolves for a DIFFERENT role (vision pinned for
      sonic-tester) with the provider returning 200 => RED
  L3  a model the provider PERMITS but the agent's tool-profile does not
      allow (vision + an agent without the image category) => RED
  L4  a warm-cache PASS while the cold path FAILS     => RED (cold wins)
  L5  a healthy ``agentic``                          => GREEN
  L6  a non-sonic agent                              => skipped (no probe)
  L7  the kill-switch off                            => skipped (no probe)
  L8  a group where ONE member is poisoned and an ALIAS-level probe
      happens to sample a CLEAN member               => RED naming the
      POISONED MEMBER (the member-level proof)
  L9  a degraded BACKUP member (wallet)              => GREEN + warning
  L10 a purpose-bound model (wrong role)             => RED
  L11 a model outside ``allowed_models``             => RED
  L12 an alias with NO member-map entry              => RED (fail closed)
  L13 the overall pre-flight deadline                => RED (fail closed)
  L14 member-map drift vs the public catalog         => LOUD (STALE /
      UNMAPPED named)
  L15 a member that returns 200 + EMPTY content      => NOT refused
      (C1: empty content is an intermittent member-state on a healthy
      alias — at most a WARN; refusing there is a false-positive storm)
  L16 the refusal names the member AND its RESOLVED  => RED
      upstream (C2: a DIRECT member request API-reads the upstream from
      the response `model` field; an alias request masks it)
  L17 the RECORDED upstream/wallet annotation is  => RED
      INFORMATION, never a verdict input (the refusal must name the
      LIVE probe value, never the recorded one)
  L18 the agentic group COVERS the two INFERRED  => GREEN
      members (agentic-mini / agentic-turbo — the measured hole)
  L19 a permission-defective INFERRED member     => RED
      refuses the spawn BY NAME (a degraded one only warns)
  H1  the HOOK placement in ``spawn_instance``       => the pre-flight
      call sits between the model-resolution block and ``_build_llm_config``

The counter-mutation switch is the env var ``SONIC_PREFLIGHT_MUTATION``
(``<leg-id>``).  With it set, the matching leg's daemon seam is broken
and the run MUST fail — a mutated run that still passes is VACUOUS and
fails the pack loudly.

Run under the canonical venv FROM THE WORKTREE ROOT (a worktree has no
.venv of its own; the daemon package resolves from the CWD, so this
exercises the WORKTREE's code, not the canonical checkout).
"""

from __future__ import annotations

import argparse
import ast
import os
import sys
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# The provider's VERBATIM training-gate text (2026-12-03 incident).  The
# classifier MUST match the phrase "trains on request data" case-
# insensitively and classify it as ``training-gate``.
TRAINING_GATE_TEXT = (
    "openai: Every provider serving this model trains on request data. "
    "Turn on 'Allow paid endpoints that train on request data' at "
    "https://opencode.ai/console/org_01M76PPR38ZKX6G04B17Z5B0RA/settings/"
    "privacy#training"
)

# The measured PUBLIC catalog (2026-12-05, 27 ids).  Used to prove the
# drift detector (STALE / UNMAPPED) is LOUD.  The bare aliases
# (agentic/coding/quick/vision) are NOT catalog ids — the proxy resolves
# them server-side.
MEASURED_CATALOG = [
    "9router-hydro",
    "9router-pool",
    "9router-sonnet",
    "agentic-Main",
    "agentic-go",
    "agentic-group",
    "agentic-mini",
    "agentic-turbo",
    "coding-free",
    "coding-group",
    "coding2",
    "coding3",
    "coding4",
    "deepseek",
    "grok-latest",
    "minimax-fast",
    "opendesign-flash",
    "quick-group",
    "quick-main",
    "title",
    "title-openrouter",
    "ultimate-ha",
    "ultimate-kha",
    "ultimate-tuyen",
    "vision-group",
    "vision-minimax",
    "vision2",
]

SONIC_TESTER_ALLOW = [
    "bash",
    "proc",
    "filesystem",
    "time",
    "self",
    "help",
    "context",
    "pok",
    "nest-report",
]
SONIC_LEADER_ALLOW = [
    "instance",
    "bash",
    "filesystem",
    "time",
    "self",
    "help",
    "context",
    "shared_meta_kv",
    "midflight",
    "knowledge",
    "image",
    "pok",
    "nest-report",
    "guidelines",
    "room",
]

#: The EXACT set of public-catalog ids that carry NO member-map entry
#: (measured 2026-12-05, 27-id catalog).  `agentic-mini` and
#: `agentic-turbo` are NOT in this list any more: they were mapped on
#: 2026-12-05 after the drift detector named them UNMAPPED and the
#: commissioning authority's API-read fingerprint measurement placed them
#: in the agentic group (both on the SAME ZAI Coding Plan wallet as the
#: 2026-12-04 terminal fault — i.e. poison-capable members that were
#: invisible to the guard).
#:
#: The expectation is EXACT, never "some ids are named": a map that
#: silently loses a member must make this leg RED (counter-mutation M18).
EXPECTED_UNMAPPED = [
    "9router-hydro",
    "9router-pool",
    "deepseek",
    "grok-latest",
    "minimax-fast",
    "title",
    "title-openrouter",
    "ultimate-ha",
    "ultimate-kha",
    "ultimate-tuyen",
]


class NetworkTripwire:
    """Any attribute access raises — the pack must NEVER touch the network."""

    def __getattr__(self, name: str) -> Any:
        raise AssertionError(
            f"NETWORK TRIPWIRE: the pack must never contact a provider "
            f"(attempted httpx.{name})"
        )


from daemon.config import SONIC_PREFLIGHT_DEFAULT_MEMBER_MAP  # noqa: E402
from daemon.services import sonic_preflight as sp  # noqa: E402

# The tripwire goes up BEFORE any leg runs.
sp.httpx = NetworkTripwire()


def _fake_catalog(**_: Any) -> list[str]:
    return list(MEASURED_CATALOG)


sp.fetch_catalog = _fake_catalog  # type: ignore[assignment]


# ─────────────────────────────────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────────────────────────────────
def make_metadata(allow: list[str]) -> Any:
    """A minimal stand-in for ``AgentMetadata`` (the tool allow-list)."""
    return SimpleNamespace(
        tools=SimpleNamespace(allow=list(allow), deny=None, deny_spawn=None)
    )


def make_config(**overrides: Any) -> Any:
    """A hermetic config stand-in.

    Built from LITERALS (never from the ambient env) so the pack is
    reproducible on any host.  The member map is the SHIPPED default
    literal from ``daemon/config.py`` — the pack exercises the real map.
    """
    llm = SimpleNamespace(
        base_url="https://llm.ensem.dev/v1",
        api_key="fake-preflight-key",
        allowed_models=[
            "agentic",
            "coding",
            "vision",
            "vision2",
            "title",
            "quick",
            "decision",
        ],
        model="agentic",
        model_title="title",
        model_keywords="quick",
        model_quick="quick",
        model_vision="vision",
    )
    preflight = SimpleNamespace(
        enabled=True,
        agents=[
            "sonic-leader",
            "sonic-developer",
            "sonic-coder",
            "sonic-reviewer",
            "sonic-tester",
        ],
        member_map=SONIC_PREFLIGHT_DEFAULT_MEMBER_MAP,
        vision_capable_models=["vision"],
        probe_timeout_s=10.0,
        probe_max_tokens=128,
        deadline_s=30.0,
        failure_cache_ttl_s=60.0,
    )
    config = SimpleNamespace(
        llm=llm,
        compaction=SimpleNamespace(model="", summarization_model=""),
        skill_evolution=SimpleNamespace(
            evolution_model=None, analysis_model=None, selector_model="quick"
        ),
        decision=SimpleNamespace(model=""),
        sonic_preflight=preflight,
    )
    for key, value in overrides.items():
        if key in ("enabled", "agents", "member_map", "vision_capable_models",
                   "probe_timeout_s", "probe_max_tokens", "deadline_s",
                   "failure_cache_ttl_s"):
            setattr(config.sonic_preflight, key, value)
        elif key.startswith("llm_"):
            setattr(config.llm, key[4:], value)
        else:
            setattr(config, key, value)
    return config


# The MEASURED resolved upstreams (2026-12-05, DIRECT member requests).
# An ALIAS request MASKS the serving member (the response `model` echoes
# the requested alias); a DIRECT member request API-reads it.
RESOLVED_UPSTREAMS = {
    "coding-free": "glm-5.3-flash",
    "coding2": "glm-5.3-flash",
    "coding3": "hy4-flash",
    "coding4": "MiniMax-M3.1-Flash",
    "agentic-Main": "glm-5.4",
    "quick-main": "glm-5.3-flash",
}


@dataclass
class FakeResponse:
    """A RAW provider response — the fake supplies the WIRE, not a verdict.

    The fake must NOT set ``ok`` by hand: the response goes through the
    daemon's OWN pass criterion (``interpret_response``), so the pack
    exercises the real instrument (the C1 rule), not a hand-written
    outcome.
    """

    status: int = 200
    body: dict | None = None
    text: str = ""


def _chat_response(model: str, *, content: str = "pong", finish_reason: str = "stop",
                   completion_tokens: int = 7) -> dict:
    return {
        "model": model,
        "choices": [
            {
                "message": {"role": "assistant", "content": content},
                "finish_reason": finish_reason,
            }
        ],
        "usage": {"completion_tokens": completion_tokens},
    }


def healthy(model: str | None = None, **extra: Any) -> FakeResponse:
    body = _chat_response(model or "glm-5.4")
    body.update(extra)
    return FakeResponse(status=200, body=body, text="ok")


def training_gate(model: str | None = None) -> FakeResponse:
    return FakeResponse(
        status=400,
        body={"error": {"message": TRAINING_GATE_TEXT}, "model": model},
        # The RAW body carries the FULL verbatim provider text — the
        # classifier matches the phrase in the raw body.
        text=f'{{"error":{{"message":"{TRAINING_GATE_TEXT}"}}}}',
    )


def wallet_dead(model: str | None = None) -> FakeResponse:
    return FakeResponse(
        status=502,
        body={
            "error": {
                "message": (
                    "insufficient_balance: Coding Plan quota is exhausted and "
                    "wallet balance is insufficient"
                )
            },
            "model": model,
        },
        text='{"error":{"message":"insufficient_balance"}}',
    )


def empty_content(model: str | None = None) -> FakeResponse:
    """The measured intermittent member-state: 200 + EMPTY content."""
    return FakeResponse(
        status=200,
        body=_chat_response(model or "glm-5.3-flash", content="", completion_tokens=0),
        text='{"model":"...","choices":[{"message":{"content":""}}]}',
    )


class FakeProvider:
    """The FAKE provider — the only thing the gate is allowed to talk to."""

    def __init__(self, responses: dict[str, FakeResponse] | None = None) -> None:
        self.responses = responses or {}
        self.default_response = healthy()
        self.calls: list[str] = []

    def __call__(
        self,
        *,
        base_url: str,
        api_key: str,
        member_id: str,
        timeout_s: float,
        max_tokens: int,
    ) -> Any:
        self.calls.append(member_id)
        spec = self.responses.get(member_id) or self.default_response
        # The WIRE goes through the daemon's OWN pass criterion.
        return sp.interpret_response(spec.status, spec.body, spec.text)


# ─────────────────────────────────────────────────────────────────────────
# Legs
# ─────────────────────────────────────────────────────────────────────────
@dataclass
class Outcome:
    verdict: str = "green"  # green | red | skipped
    reason: str = ""
    member: str = ""
    message: str = ""
    probe_calls: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class Leg:
    leg_id: str
    title: str
    expect: str  # green | red | skipped
    reason: str = ""  # expected refusal reason slug (red legs)
    member: str = ""  # expected member named in the refusal (red legs)
    run: Callable[[], Outcome] = None  # type: ignore[assignment]
    mutate: Callable[[], None] = None  # type: ignore[assignment]


def _run(
    *,
    agent_id: str,
    model: str,
    metadata: Any,
    config: Any,
    provider: FakeProvider,
    now: Callable[[], float] | None = None,
    prime_cache: bool = False,
) -> Outcome:
    """Run the gate and capture the verdict (never raises out)."""
    sp.clear_failure_cache()
    if prime_cache:
        # Prime a WARM CACHE PASS for the first member of the group.
        key = sp.provider_fingerprint(
            config.llm.base_url, "coding-free", config.llm.api_key
        )
        sp.store_cached_outcome(
            key, ok=True, reason="cached-pass", detail="warm cache PASS", ttl_s=60.0
        )
    kwargs: dict[str, Any] = {}
    if now is not None:
        kwargs["now"] = now
    try:
        report = sp.run_sonic_preflight(
            agent_id=agent_id,
            model=model,
            metadata=metadata,
            config=config,
            probe=provider,
            **kwargs,
        )
    except sp.SonicPreflightError as exc:
        return Outcome(
            verdict="red",
            reason=exc.reason,
            member=exc.member,
            message=str(exc),
            probe_calls=list(provider.calls),
        )
    except Exception as exc:  # pragma: no cover - an unexpected error IS a failure
        return Outcome(
            verdict="error",
            message=f"{type(exc).__name__}: {exc}",
            probe_calls=list(provider.calls),
        )
    return Outcome(
        verdict="skipped" if report.skipped else "green",
        message=report.skip_reason,
        probe_calls=list(provider.calls),
        warnings=list(report.warnings),
    )


def _leg_l1() -> Outcome:
    provider = FakeProvider(
        {
            "coding2": healthy("glm-5.3-flash"),
            "coding3": healthy("hy4-flash"),
            "coding4": healthy("MiniMax-M3.1-Flash"),
            "coding-free": training_gate("glm-5.3-flash"),
        }
    )
    return _run(
        agent_id="sonic-tester",
        model="coding",
        metadata=make_metadata(SONIC_TESTER_ALLOW),
        config=make_config(),
        provider=provider,
    )


def _leg_l2() -> Outcome:
    provider = FakeProvider({"vision2": healthy(), "vision-minimax": healthy()})
    return _run(
        agent_id="sonic-tester",
        model="vision",
        metadata=make_metadata(SONIC_TESTER_ALLOW),
        config=make_config(),
        provider=provider,
    )


def _leg_l3() -> Outcome:
    provider = FakeProvider({"vision2": healthy(), "vision-minimax": healthy()})
    return _run(
        agent_id="sonic-tester",
        model="vision2",
        metadata=make_metadata(SONIC_TESTER_ALLOW),
        config=make_config(vision_capable_models=["vision", "vision2"]),
        provider=provider,
    )


def _leg_l4() -> Outcome:
    provider = FakeProvider(
        {
            "coding2": healthy("glm-5.3-flash"),
            "coding3": healthy("hy4-flash"),
            "coding4": healthy("MiniMax-M3.1-Flash"),
            "coding-free": training_gate("glm-5.3-flash"),
        }
    )
    return _run(
        agent_id="sonic-tester",
        model="coding",
        metadata=make_metadata(SONIC_TESTER_ALLOW),
        config=make_config(),
        provider=provider,
        prime_cache=True,
    )


def _leg_l5() -> Outcome:
    provider = FakeProvider(
        {
            "agentic-Main": healthy("glm-5.4"),
            "agentic-go": healthy("deepseek-v4.1-flash"),
            "agentic-mini": healthy("glm-5.3-flash"),
            "agentic-turbo": healthy("glm-5.3-flash"),
            "9router-sonnet": healthy(),
            "opendesign-flash": healthy(),
        }
    )
    return _run(
        agent_id="sonic-leader",
        model="agentic",
        metadata=make_metadata(SONIC_LEADER_ALLOW),
        config=make_config(),
        provider=provider,
    )


def _leg_l6() -> Outcome:
    provider = FakeProvider()
    return _run(
        agent_id="developer",
        model="agentic",
        metadata=make_metadata(SONIC_LEADER_ALLOW),
        config=make_config(),
        provider=provider,
    )


def _leg_l7() -> Outcome:
    provider = FakeProvider()
    return _run(
        agent_id="sonic-leader",
        model="agentic",
        metadata=make_metadata(SONIC_LEADER_ALLOW),
        config=make_config(enabled=False),
        provider=provider,
    )


def _leg_l8() -> Outcome:
    # The alias-level probe samples a CLEAN member (the group resolves to a
    # healthy member) while the BACKUP-ONLY member ``coding-free`` is the
    # poisoned row.  A member-level check MUST still go RED naming it.
    provider = FakeProvider(
        {
            # the ALIAS-level probe targets sample CLEAN (the group id and
            # the alias both return 200) — a member-level check must still
            # find the poisoned BACKUP.
            "coding": healthy(),
            "coding-group": healthy(),
            "coding2": healthy("glm-5.3-flash"),
            "coding3": healthy("hy4-flash"),
            "coding4": healthy("MiniMax-M3.1-Flash"),
            "coding-free": training_gate("glm-5.3-flash"),
        }
    )
    return _run(
        agent_id="sonic-tester",
        model="coding",
        metadata=make_metadata(SONIC_TESTER_ALLOW),
        config=make_config(),
        provider=provider,
    )


def _leg_l9() -> Outcome:
    provider = FakeProvider(
        {
            "agentic-Main": healthy("glm-5.4"),
            "agentic-go": healthy("deepseek-v4.1-flash"),
            "agentic-mini": wallet_dead(),
            "agentic-turbo": healthy("glm-5.3-flash"),
            "9router-sonnet": wallet_dead(),
            "opendesign-flash": wallet_dead(),
        }
    )
    return _run(
        agent_id="sonic-leader",
        model="agentic",
        metadata=make_metadata(SONIC_LEADER_ALLOW),
        config=make_config(),
        provider=provider,
    )


def _leg_l10() -> Outcome:
    provider = FakeProvider({"vision2": healthy(), "vision-minimax": healthy()})
    return _run(
        agent_id="sonic-leader",
        model="vision",
        metadata=make_metadata(SONIC_LEADER_ALLOW),
        config=make_config(),
        provider=provider,
    )


def _leg_l11() -> Outcome:
    provider = FakeProvider()
    return _run(
        agent_id="sonic-leader",
        model="ultimate-tuyen",
        metadata=make_metadata(SONIC_LEADER_ALLOW),
        config=make_config(),
        provider=provider,
    )


def _leg_l12() -> Outcome:
    provider = FakeProvider()
    return _run(
        agent_id="sonic-leader",
        model="ultimate-ha",
        metadata=make_metadata(SONIC_LEADER_ALLOW),
        config=make_config(llm_allowed_models=["ultimate-ha"]),
        provider=provider,
    )


def _leg_l13() -> Outcome:
    provider = FakeProvider()
    ticks = iter([0.0, 100.0, 200.0, 300.0, 400.0, 500.0])

    def fake_now() -> float:
        try:
            return next(ticks)
        except StopIteration:  # pragma: no cover
            return 1000.0

    return _run(
        agent_id="sonic-leader",
        model="agentic",
        metadata=make_metadata(SONIC_LEADER_ALLOW),
        config=make_config(),
        provider=provider,
        now=fake_now,
    )


def _leg_l14() -> Outcome:
    stale, unmapped = sp.validate_member_map_against_catalog(
        SONIC_PREFLIGHT_DEFAULT_MEMBER_MAP, MEASURED_CATALOG
    )
    return Outcome(
        verdict="green",
        extra={"stale": stale, "unmapped": unmapped},
    )


def _leg_l15() -> Outcome:
    # C1 — EMPTY CONTENT IS AN INTERMITTENT MEMBER-STATE ON A HEALTHY
    # ALIAS (measured 2026-12-05: 2 of 5 probes on the `coding` alias
    # returned HTTP 200 with EMPTY content, finish_reason='stop').  A
    # member that returns 200 + EMPTY content must NOT be refused.
    provider = FakeProvider(
        {
            "agentic-Main": empty_content("glm-5.4"),
        }
    )
    return _run(
        agent_id="sonic-leader",
        model="agentic",
        metadata=make_metadata(SONIC_TESTER_ALLOW),
        config=make_config(),
        provider=provider,
    )


def _leg_l18() -> Outcome:
    """The agentic group must COVER the two INFERRED members.

    The measured hole (2026-12-05): the drift detector named
    agentic-mini / agentic-turbo UNMAPPED, and the API-read fingerprint
    measurement places both in the agentic group on the SAME ZAI Coding
    Plan wallet as the 2026-12-04 terminal fault — two poison-capable
    members the guard could not see.
    """
    stale, unmapped = sp.validate_member_map_against_catalog(
        SONIC_PREFLIGHT_DEFAULT_MEMBER_MAP, MEASURED_CATALOG
    )
    agentic = SONIC_PREFLIGHT_DEFAULT_MEMBER_MAP["agentic"]
    member_ids = [m.get("id") for m in agentic.get("members", [])]
    return Outcome(
        verdict="green",
        extra={
            "stale": stale,
            "unmapped": unmapped,
            "agentic_members": member_ids,
        },
    )


def _leg_l19() -> Outcome:
    """A PERMISSION-DEFECTIVE inferred member REFUSES the spawn.

    The mirror of L9: a merely DEGRADED inferred member only warns, but a
    permission-defective one refuses BY NAME — that is the whole point of
    mapping agentic-mini / agentic-turbo.
    """
    provider = FakeProvider(
        {
            "agentic-Main": healthy("glm-5.4"),
            "agentic-go": healthy("deepseek-v4.1-flash"),
            "agentic-mini": training_gate("glm-5.3-flash"),
            "agentic-turbo": healthy("glm-5.3-flash"),
            "9router-sonnet": healthy(),
            "opendesign-flash": healthy(),
        }
    )
    return _run(
        agent_id="sonic-leader",
        model="agentic",
        metadata=make_metadata(SONIC_LEADER_ALLOW),
        config=make_config(),
        provider=provider,
    )


def _leg_l17() -> Outcome:
    # The RECORDED upstream/wallet annotation is INFORMATION, never a
    # verdict input.  `coding2` is recorded as glm-5.3-flash, but the LIVE
    # probe resolves it to glm-5.4 — the refusal must name the LIVE value
    # and must NOT carry the recorded one.
    provider = FakeProvider(
        {
            "coding2": training_gate("glm-5.4"),
            "coding3": healthy("hy4-flash"),
            "coding4": healthy("MiniMax-M3.1-Flash"),
            "coding-free": healthy("glm-5.3-flash"),
        }
    )
    return _run(
        agent_id="sonic-tester",
        model="coding",
        metadata=make_metadata(SONIC_TESTER_ALLOW),
        config=make_config(),
        provider=provider,
    )


def _leg_l16() -> Outcome:
    # C2 — the refusal must name the MEMBER **and its RESOLVED UPSTREAM**
    # (a DIRECT member request API-reads the upstream from the response
    # `model` field; an alias request masks it).  Scenario: the DEFAULT
    # member of the quick group is wallet-dead -> the spawn REFUSES with
    # reason `member-degraded`, naming quick-main and its upstream.
    provider = FakeProvider(
        {
            "agentic-Main": wallet_dead("glm-5.4"),
        }
    )
    return _run(
        agent_id="sonic-leader",
        model="agentic",
        metadata=make_metadata(SONIC_TESTER_ALLOW),
        config=make_config(),
        provider=provider,
    )


# ── the hook-placement leg (STATIC — the source is the fixture) ──────────
def check_hook_placement(source: str) -> list[str]:
    """Verify the pre-flight hook's placement inside ``spawn_instance``.

    Returns a list of violations (empty = the placement is correct).
    """
    violations: list[str] = []
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return [f"instance_lifecycle.py does not parse: {exc}"]

    hook_line: int | None = None
    build_line: int | None = None
    default_line: int | None = None
    hook_kwargs: set[str] = set()
    spawn_fn: ast.FunctionDef | None = None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "spawn_instance":
            spawn_fn = node
            break
    if spawn_fn is None:
        return ["spawn_instance not found in instance_lifecycle.py"]

    for node in ast.walk(spawn_fn):
        if isinstance(node, ast.Call):
            func = node.func
            name = getattr(func, "id", None) or getattr(func, "attr", None)
            if name == "run_sonic_preflight":
                hook_line = node.lineno
                hook_kwargs = {kw.arg for kw in node.keywords if kw.arg}
            elif name == "_build_llm_config":
                build_line = node.lineno
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if (
                    isinstance(target, ast.Name)
                    and target.id == "resolved_model"
                    and isinstance(node.value, ast.Attribute)
                    and node.value.attr == "model"
                ):
                    default_line = node.lineno

    if hook_line is None:
        violations.append("no run_sonic_preflight(...) call inside spawn_instance")
    if build_line is None:
        violations.append("no _build_llm_config(...) call inside spawn_instance")
    if default_line is None:
        violations.append(
            "no `resolved_model = self._config.llm.model` assignment inside spawn_instance"
        )
    if hook_line is not None and default_line is not None and hook_line < default_line:
        violations.append(
            f"the pre-flight hook (line {hook_line}) runs BEFORE the model-resolution "
            f"fallback (line {default_line}) — the effective model is not known yet"
        )
    if hook_line is not None and build_line is not None and hook_line > build_line:
        violations.append(
            f"the pre-flight hook (line {hook_line}) runs AFTER _build_llm_config "
            f"(line {build_line}) — the check must run before the LLM config is built"
        )
    if hook_kwargs and hook_kwargs != {"agent_id", "model", "metadata", "config"}:
        violations.append(
            f"the pre-flight hook passes {sorted(hook_kwargs)} — expected "
            "agent_id / model / metadata / config"
        )
    # The import must exist (one import + one call site).
    imported = any(
        isinstance(node, ast.ImportFrom)
        and node.module == "sonic_preflight"
        and any(alias.name == "run_sonic_preflight" for alias in node.names)
        for node in ast.walk(tree)
    )
    if not imported:
        violations.append("no `from .sonic_preflight import run_sonic_preflight` import")
    return violations


def _leg_h1() -> Outcome:
    source = (ROOT / "daemon" / "services" / "instance_lifecycle.py").read_text(
        encoding="utf-8"
    )
    violations = check_hook_placement(source)
    return Outcome(verdict="green" if not violations else "red", extra={"violations": violations})


# ─────────────────────────────────────────────────────────────────────────
# The counter-mutations (each breaks ONE daemon seam)
# ─────────────────────────────────────────────────────────────────────────
def _mut_l1() -> None:
    """The training-gate text is no longer classified as permission-defective."""
    sp.classify_probe_failure = lambda outcome: (sp.REASON_PROVIDER_ERROR, False)


def _mut_l2() -> None:
    """The image-category rule is switched off."""
    sp.agent_allows_image_category = lambda metadata: True


def _mut_l3() -> None:
    """The vision-capable set is emptied."""
    sp.resolve_vision_capable_models = lambda config: set()


def _mut_l4() -> None:
    """A cached PASS may settle the verdict (the cold path is bypassed)."""
    sp.cached_outcome_may_settle = lambda entry: entry is not None


def _mut_l5() -> None:
    """The enumeration returns no routable members."""
    sp.resolve_group_members = lambda group: []


def _mut_l6() -> None:
    """Every agent is inside the configured set."""
    sp.is_preflight_agent = lambda agent_id, config: True


def _mut_l7() -> None:
    """The kill-switch is ignored."""
    sp.is_preflight_enabled = lambda config: True


def _mut_l8() -> None:
    """Only the DEFAULT member of the group is checked (alias-level sampling)."""
    original = sp.resolve_group_members

    def only_default(group: Any) -> list[Any]:
        members = original(group)
        return [m for m in members if sp._member_flag(m, "default", False)]

    sp.resolve_group_members = only_default


def _mut_l9() -> None:
    """A degraded member always refuses."""
    sp.member_failure_action = (
        lambda member, cause_slug, is_permission_defective, **_: "refuse"
    )


def _mut_l10() -> None:
    """Nothing is purpose-bound."""
    sp.collect_purpose_bound_models = lambda config: set()


def _mut_l11() -> None:
    """Every model is allowed."""
    sp.is_model_allowed = lambda model, config: True


def _mut_l12() -> None:
    """An unmapped alias silently falls back to another group."""
    sp.resolve_group_for_model = lambda model, member_map: (
        "agentic",
        member_map["agentic"],
    )


def _mut_l13() -> None:
    """The deadline never expires."""
    sp.resolve_deadline_s = lambda config: 1e9


def _mut_l14() -> None:
    """The drift detector reports nothing."""
    sp.validate_member_map_against_catalog = lambda member_map, catalog: ([], [])


def _mut_l15() -> None:
    """C1 counter-mutation: the gate REFUSES on empty content again."""
    original = sp.member_failure_action

    def refuse_on_empty(member, cause_slug, is_permission_defective, *, inconclusive=False):
        if cause_slug == sp.REASON_INCONCLUSIVE:
            return "refuse"
        return original(
            member, cause_slug, is_permission_defective, inconclusive=inconclusive
        )

    sp.member_failure_action = refuse_on_empty


def _mut_l16() -> None:
    """C2 counter-mutation: the refusal no longer names the resolved upstream."""
    sp.build_member_failure_detail = lambda outcome, cause_slug: (
        f"cause={cause_slug}; status={outcome.status_code}; detail={outcome.error_text[:200]}"
    )


def _mut_l17() -> None:
    """The RECORDED annotation substitutes for the LIVE probe value."""
    def substitute_recorded(outcome, cause_slug, member=None):
        recorded = sp.member_annotation(member)[0] if member is not None else ""
        upstream = recorded or (outcome.response_model or "unknown")
        return (
            f"cause={cause_slug}; status={outcome.status_code}; "
            f"resolved_upstream={upstream}; detail={outcome.error_text[:200]}"
        )

    sp.build_member_failure_detail = substitute_recorded


def _mut_l18() -> None:
    """The map loses the two inferred agentic members (the measured hole)."""
    global SONIC_PREFLIGHT_DEFAULT_MEMBER_MAP
    stripped: dict[str, Any] = {}
    for alias, group in SONIC_PREFLIGHT_DEFAULT_MEMBER_MAP.items():
        entry = dict(group)
        entry["members"] = [
            m
            for m in group.get("members", [])
            if m.get("id") not in ("agentic-mini", "agentic-turbo")
        ]
        stripped[alias] = entry
    SONIC_PREFLIGHT_DEFAULT_MEMBER_MAP = stripped


def _mut_l19() -> None:
    """The inferred members are INVISIBLE again (the pre-correction hole)."""
    original = sp.resolve_group_members

    def drop_inferred(group: Any) -> list[Any]:
        members = original(group)
        return [
            m
            for m in members
            if sp._member_id(m) not in ("agentic-mini", "agentic-turbo")
        ]

    sp.resolve_group_members = drop_inferred


def _mut_h1() -> None:
    """The hook is missing from the source (the static check must fire)."""
    global _HOOK_SOURCE_OVERRIDE
    _HOOK_SOURCE_OVERRIDE = "mutated"


_HOOK_SOURCE_OVERRIDE: str | None = None


LEGS: list[Leg] = [
    Leg("L1", "training-gate on a member refuses, naming agent+model+member", "red",
        reason=sp.REASON_MEMBER_PERMISSION_DEFECT, member="coding-free",
        run=_leg_l1, mutate=_mut_l1),
    Leg("L2", "vision pinned for sonic-tester (a model for a DIFFERENT role)", "red",
        reason=sp.REASON_TOOL_PROFILE, run=_leg_l2, mutate=_mut_l2),
    Leg("L3", "provider permits the model, the agent's tool profile does not", "red",
        reason=sp.REASON_TOOL_PROFILE, run=_leg_l3, mutate=_mut_l3),
    Leg("L4", "a warm-cache PASS never settles the verdict (the cold path wins)", "red",
        reason=sp.REASON_MEMBER_PERMISSION_DEFECT, member="coding-free",
        run=_leg_l4, mutate=_mut_l4),
    Leg("L5", "a healthy agentic group passes", "green", run=_leg_l5, mutate=_mut_l5),
    Leg("L6", "a non-sonic agent is skipped (NO probe)", "skipped", run=_leg_l6, mutate=_mut_l6),
    Leg("L7", "the kill-switch off skips the check (NO probe)", "skipped", run=_leg_l7, mutate=_mut_l7),
    Leg("L8", "a poisoned member refuses even when the alias probe samples clean", "red",
        reason=sp.REASON_MEMBER_PERMISSION_DEFECT, member="coding-free",
        run=_leg_l8, mutate=_mut_l8),
    Leg("L9", "a degraded BACKUP member warns but does NOT refuse", "green",
        run=_leg_l9, mutate=_mut_l9),
    Leg("L10", "a purpose-bound model is refused (wrong role)", "red",
        reason=sp.REASON_PURPOSE_BOUND, run=_leg_l10, mutate=_mut_l10),
    Leg("L11", "a model outside allowed_models is refused", "red",
        reason=sp.REASON_NOT_ALLOWED, run=_leg_l11, mutate=_mut_l11),
    Leg("L12", "an alias with NO member-map entry fails closed", "red",
        reason=sp.REASON_ENUMERATION_UNAVAILABLE, run=_leg_l12, mutate=_mut_l12),
    Leg("L13", "the overall pre-flight deadline fails closed", "red",
        reason=sp.REASON_PREFLIGHT_DEADLINE, run=_leg_l13, mutate=_mut_l13),
    Leg("L14", "member-map drift vs the public catalog is LOUD", "green",
        run=_leg_l14, mutate=_mut_l14),
    Leg("L15", "a member returning 200 + EMPTY content is NOT refused (C1)", "green",
        run=_leg_l15, mutate=_mut_l15),
    Leg("L16", "the refusal names the member AND its resolved upstream (C2)", "red",
        reason=sp.REASON_MEMBER_DEGRADED, member="agentic-Main",
        run=_leg_l16, mutate=_mut_l16),
    Leg("L17", "the RECORDED upstream annotation never substitutes for the live probe", "red",
        reason=sp.REASON_MEMBER_PERMISSION_DEFECT, member="coding2",
        run=_leg_l17, mutate=_mut_l17),
    Leg("L18", "the agentic group COVERS the two inferred members", "green",
        run=_leg_l18, mutate=_mut_l18),
    Leg("L19", "a permission-defective INFERRED member refuses by name", "red",
        reason=sp.REASON_MEMBER_PERMISSION_DEFECT, member="agentic-mini",
        run=_leg_l19, mutate=_mut_l19),
    Leg("H1", "the hook sits between model resolution and _build_llm_config", "green",
        run=_leg_h1, mutate=_mut_h1),
]

LEGS_BY_ID = {leg.leg_id: leg for leg in LEGS}


# ─────────────────────────────────────────────────────────────────────────
# Assertions
# ─────────────────────────────────────────────────────────────────────────
def assert_leg(leg: Leg, outcome: Outcome) -> None:
    """Assert the leg's expected verdict (raises AssertionError on drift)."""
    if outcome.verdict != leg.expect:
        raise AssertionError(
            f"{leg.leg_id} expected verdict {leg.expect!r}, got {outcome.verdict!r} "
            f"(message={outcome.message!r})"
        )
    if leg.expect == "red":
        if outcome.reason != leg.reason:
            raise AssertionError(
                f"{leg.leg_id} expected refusal reason {leg.reason!r}, got "
                f"{outcome.reason!r} (message={outcome.message!r})"
            )
        if leg.member and outcome.member != leg.member:
            raise AssertionError(
                f"{leg.leg_id} expected the refusal to name member {leg.member!r}, "
                f"got {outcome.member!r}"
            )
    if leg.expect == "skipped" and outcome.probe_calls:
        raise AssertionError(
            f"{leg.leg_id} expected NO probe, but the provider was called for "
            f"{outcome.probe_calls}"
        )
    if leg.leg_id == "L1":
        for needle in (
            "agent=sonic-tester",
            "model=coding",
            "member=coding-free",
            "reason=member-permission-defect",
            "cause=training-gate",
            "resolved_upstream=glm-5.3-flash",
            TRAINING_GATE_TEXT,
        ):
            if needle not in outcome.message:
                raise AssertionError(
                    f"L1 the refusal message does not carry {needle!r}: {outcome.message!r}"
                )
    if leg.expect == "red" and outcome.probe_calls:
        # C2 — the per-member instrument must address each member DIRECTLY:
        # an alias request MASKS the serving member (the response `model`
        # echoes the requested alias), so an alias-level probe can never be
        # the permission instrument.
        for alias in ("agentic", "coding", "quick", "vision"):
            if alias in outcome.probe_calls:
                raise AssertionError(
                    f"{leg.leg_id} probed the ALIAS {alias!r} instead of (or "
                    f"alongside) its members: {outcome.probe_calls}"
                )
    if leg.leg_id == "L4":
        if "coding-free" not in outcome.probe_calls:
            raise AssertionError(
                "L4 the COLD path did not run — a cached PASS settled the verdict: "
                f"probe calls={outcome.probe_calls}"
            )
    if leg.leg_id == "L8":
        if "coding-free" not in outcome.probe_calls:
            raise AssertionError(
                "L8 the poisoned member was never probed: "
                f"probe calls={outcome.probe_calls}"
            )
        if outcome.member != "coding-free":
            raise AssertionError(
                f"L8 the refusal did not name the poisoned member: {outcome.member!r}"
            )
    if leg.leg_id == "L5":
        for member in (
            "agentic-Main",
            "agentic-go",
            "agentic-mini",
            "agentic-turbo",
            "9router-sonnet",
            "opendesign-flash",
        ):
            if member not in outcome.probe_calls:
                raise AssertionError(
                    f"L5 the agentic probe set misses {member!r}: "
                    f"{outcome.probe_calls}"
                )
    if leg.leg_id == "L9":
        degraded = [w for w in outcome.warnings if "degraded" in w]
        if len(degraded) < 3:
            raise AssertionError(
                f"L9 expected three degraded-backup warnings, got {outcome.warnings!r}"
            )
        if not any("agentic-mini" in w for w in degraded):
            raise AssertionError(
                "L9 a DEGRADED inferred member must only WARN, naming it: "
                f"{outcome.warnings!r}"
            )
    if leg.leg_id == "L18":
        ids = outcome.extra.get("agentic_members") or []
        for member in ("agentic-mini", "agentic-turbo"):
            if member not in ids:
                raise AssertionError(
                    f"L18 the agentic group does not cover {member!r}: {ids}"
                )
        if sorted(outcome.extra.get("unmapped") or []) != EXPECTED_UNMAPPED:
            raise AssertionError(
                "L18 the unmapped catalog ids are not the expected exact set: "
                f"{sorted(outcome.extra.get('unmapped') or [])}"
            )
    if leg.leg_id == "L15":
        inconclusive = [w for w in outcome.warnings if "INCONCLUSIVE" in w]
        if not inconclusive:
            raise AssertionError(
                "L15 expected an INCONCLUSIVE warning for the empty-content "
                f"member, got {outcome.warnings!r}"
            )
    if leg.leg_id == "L16":
        for needle in ("member=agentic-Main", "resolved_upstream=glm-5.4"):
            if needle not in outcome.message:
                raise AssertionError(
                    f"L16 the refusal does not name the member AND its resolved "
                    f"upstream ({needle!r}): {outcome.message!r}"
                )
    if leg.leg_id == "L14":
        stale = outcome.extra.get("stale") or []
        unmapped = outcome.extra.get("unmapped") or []
        if stale:
            raise AssertionError(f"L14 unexpected STALE mapped members: {stale}")
        if sorted(unmapped) != EXPECTED_UNMAPPED:
            raise AssertionError(
                "L14 the drift detector did not name EXACTLY the unmapped "
                f"catalog ids: expected {EXPECTED_UNMAPPED}, got {sorted(unmapped)} "
                "(a member that silently left the map must make this leg RED)"
            )
    if leg.leg_id == "L17":
        if "resolved_upstream=glm-5.4" not in outcome.message:
            raise AssertionError(
                "L17 the refusal does not name the LIVE resolved upstream: "
                f"{outcome.message!r}"
            )
        if "glm-5.3-flash" in outcome.message:
            raise AssertionError(
                "L17 the refusal names the RECORDED upstream (glm-5.3-flash) — "
                "the annotation must never substitute for the live probe: "
                f"{outcome.message!r}"
            )
    if leg.leg_id == "H1":
        violations = outcome.extra.get("violations") or []
        if violations:
            raise AssertionError(f"H1 hook-placement violations: {violations}")


def check_tripwire() -> tuple[bool, str]:
    """Prove the network tripwire is ARMED.

    The real probe path is invoked once against a dead host: the
    tripwire must raise BEFORE any socket is opened.  This is HOW the
    "the pack never contacts the live provider" property is PROVED (not
    asserted): if the tripwire were not armed, this call would attempt a
    real HTTPS request.
    """
    try:
        sp.default_probe(
            base_url="https://preflight-tripwire.invalid/v1",
            api_key="tripwire",
            member_id="tripwire-member",
            timeout_s=1,
            max_tokens=128,
        )
    except AssertionError as exc:
        if "NETWORK TRIPWIRE" in str(exc):
            return True, str(exc)
        return False, f"tripwire raised an unexpected error: {exc}"
    except Exception as exc:  # pragma: no cover
        return False, f"tripwire did not fire (unexpected {type(exc).__name__}: {exc})"
    return False, "the tripwire did NOT fire — a real HTTP call was attempted"


def run_leg(leg: Leg) -> Outcome:
    if leg.leg_id == "H1" and _HOOK_SOURCE_OVERRIDE == "mutated":
        # The counter-mutation removes the hook from the source copy.
        source = (ROOT / "daemon" / "services" / "instance_lifecycle.py").read_text(
            encoding="utf-8"
        )
        mutated = source.replace("run_sonic_preflight(", "run_sonic_preflight_DISABLED(")
        violations = check_hook_placement(mutated)
        return Outcome(
            verdict="red" if violations else "green",
            extra={"violations": violations},
        )
    return leg.run()


def main() -> int:
    parser = argparse.ArgumentParser(description="sonic model pre-flight pack checker")
    parser.add_argument(
        "--list-legs", action="store_true", help="print the leg ids and exit"
    )
    args = parser.parse_args()

    if args.list_legs:
        for leg in LEGS:
            print(leg.leg_id)
        return 0

    mutation = (os.environ.get("SONIC_PREFLIGHT_MUTATION") or "").strip()
    if mutation and mutation not in LEGS_BY_ID:
        print(f"UNKNOWN mutation id {mutation!r} (known: {', '.join(LEGS_BY_ID)})")
        return 2

    # Pin the env for the purpose-bound set so the pack is hermetic.
    os.environ["IMAGE_GEN_MODEL"] = ""

    failures: list[str] = []
    print("=== sonic model pre-flight — mutation matrix ===")
    armed, detail = check_tripwire()
    if armed:
        print(f"TRIPWIRE armed: the real probe path raises before any socket ({detail})")
    else:
        print(f"TRIPWIRE NOT ARMED: {detail}")
        failures.append(f"network tripwire is not armed: {detail}")
    for leg in LEGS:
        mutated_here = bool(mutation) and mutation == leg.leg_id
        if mutated_here:
            leg.mutate()
        try:
            outcome = run_leg(leg)
        except Exception as exc:  # pragma: no cover - surfaced as a failure
            failures.append(f"{leg.leg_id}: raised {type(exc).__name__}: {exc}")
            print(f"LEG {leg.leg_id:<3} {leg.title:<62} ERROR  {exc}")
            continue
        if mutated_here:
            # The mutated leg MUST break its own expectation.
            try:
                assert_leg(leg, outcome)
            except AssertionError as exc:
                print(
                    f"LEG {leg.leg_id:<3} {leg.title:<62} MUTATED-RED  "
                    f"(the counter-mutation broke the leg: {exc})"
                )
                failures.append(
                    f"{leg.leg_id}: the counter-mutation did NOT break the leg"
                )
            else:
                print(
                    f"LEG {leg.leg_id:<3} {leg.title:<62} MUTATED-GREEN  "
                    "VACUOUS — the counter-mutation did not change the verdict"
                )
                failures.append(
                    f"{leg.leg_id}: VACUOUS leg — the counter-mutation left the "
                    "verdict unchanged"
                )
            continue
        try:
            assert_leg(leg, outcome)
        except AssertionError as exc:
            failures.append(f"{leg.leg_id}: {exc}")
            print(f"LEG {leg.leg_id:<3} {leg.title:<62} RED    FAILED: {exc}")
            continue
        detail = ""
        if outcome.verdict == "red":
            detail = f"reason={outcome.reason} member={outcome.member}"
        elif outcome.verdict == "skipped":
            detail = f"reason={outcome.message} probes={outcome.probe_calls}"
        else:
            detail = f"probes={outcome.probe_calls}"
        print(f"LEG {leg.leg_id:<3} {leg.title:<62} {outcome.verdict.upper():<6} {detail}  [OK]")

    print()
    if failures:
        print(f"FAILURES ({len(failures)}):")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    if mutation:
        print(f"RESULT: FAIL — the mutation {mutation!r} did not break its leg")
        return 1
    print(f"RESULT: PASS — {len(LEGS)} legs green")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # pragma: no cover
        traceback.print_exc()
        sys.exit(1)
