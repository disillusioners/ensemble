#!/usr/bin/env python3
"""INDEPENDENT mutation-proof for the sonic pre-flight provider-permission gate.

WHY THIS EXISTS
---------------
The commission ships its own pack (``sonic_model_preflight_checks.py``).  A
pack that grades itself is not evidence.  This file is a SECOND, INDEPENDENT
instrument: it builds the REAL config objects (never a hand-rolled mirror),
plants the failure shapes the gate exists to catch, and asserts the verdict
the gate MUST produce.  Every leg carries a counter-mutation: with
``SONIC_PREFLIGHT_PROOF_MUTATION=<leg-id>`` set, ONE daemon seam is broken
and the leg MUST fail.  A leg that stays green under its own counter-mutation
is VACUOUS and fails this pack loudly.

It shares NO helper with the shipped checker — different fake provider,
different config construction, different tripwire.

THE SHAPES PLANTED (the seven the commission's gate exists for)
---------------------------------------------------------------
  P1  a PERMISSION-DEFECTIVE member (the verbatim training-gate body)
      => the spawn is REFUSED, and the refusal names the MEMBER and the
      LIVE RESOLVED UPSTREAM — not just the alias
  P2  a DEGRADED BACKUP member (wallet / quota / 5xx)
      => WARN only, NO refusal
  P3  an UNHEALTHY DEFAULT member
      => REFUSE
  P4  HTTP 200 + EMPTY content
      => INCONCLUSIVE => re-probe ONCE => WARN, NEVER a refusal
  P5  the probe budget floor
      => max_tokens >= 128 is STRUCTURAL; a smaller budget would
         false-positive a healthy reasoning member
  P6  a warm cache
      => a cached PASS may NEVER serve as the verdict (the cold path wins)
  P7  a member added to the proxy AFTER the map was written
      => the drift detector NAMES it (UNMAPPED) instead of passing silently
  P8  a model that resolves for a DIFFERENT role (purpose-bound)
      => REFUSED with reason slug ``purpose-bound``
  P9  a model the provider PERMITS but the agent's tool-profile forbids
      => REFUSED with reason slug ``tool-profile``
  P10 the hook ORDER: the pre-flight call precedes ``_build_llm_config``
      and every instance-row write
  P11 the operator kill-switch
      => the gate is skipped entirely (NO probe) when it is off
  P12 a DISABLED member
      => not routable => never probed
  P13 a model outside ``config.llm.allowed_models``
      => REFUSED with reason slug ``not-allowed``
  P14 the refusal MESSAGE shape (frozen: agent/model/member/provider/reason)

NO NETWORK, NO DB, NO DAEMON BOOT, NO live-install contact.  The probe is
injected; the public-catalog fetch is faked; a tripwire is armed over
``sonic_preflight.httpx`` so a single accidental real HTTP call fails this
pack loudly.
"""

from __future__ import annotations

import logging
import os
import re
import sys
import traceback
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from daemon.config import SonicPreflightConfig  # noqa: E402
from daemon.services import sonic_preflight as sp  # noqa: E402


# ─────────────────────────────────────────────────────────────────────────
# The provider's VERBATIM training-gate body (2026-12-03 incident).
# ─────────────────────────────────────────────────────────────────────────
TRAINING_GATE_BODY = (
    "openai: Every provider serving this model trains on request data. "
    "Turn on 'Allow paid endpoints that train on request data' at "
    "https://opencode.ai/console/org_01M76PPR38ZKX6G04B17Z5B0RA/settings/"
    "privacy#training"
)

#: The measured PUBLIC catalog (2026-12-05, 27 ids).
PUBLIC_CATALOG = [
    "9router-hydro", "9router-pool", "9router-sonnet", "agentic-Main",
    "agentic-go", "agentic-group", "agentic-mini", "agentic-turbo",
    "coding-free", "coding-group", "coding2", "coding3", "coding4",
    "deepseek", "grok-latest", "minimax-fast", "opendesign-flash",
    "quick-group", "quick-main", "title", "title-openrouter", "ultimate-ha",
    "ultimate-kha", "ultimate-tuyen", "vision-group", "vision-minimax",
    "vision2",
]


# ─────────────────────────────────────────────────────────────────────────
# The fake provider.  Records every call so a leg can assert HOW MANY
# times a member was probed and with WHAT budget.
# ─────────────────────────────────────────────────────────────────────────
@dataclass
class Call:
    member_id: str
    max_tokens: int
    timeout_s: float


class FakeProvider:
    """A deterministic stand-in for the proxy.

    ``behaviour`` maps a member id to a callable
    ``(max_tokens) -> sp.ProbeOutcome``.  A member absent from the map
    answers healthy.
    """

    def __init__(self, behaviour: dict[str, Callable[[int], sp.ProbeOutcome]] | None = None,
                 default: Callable[[int], sp.ProbeOutcome] | None = None) -> None:
        self.behaviour = dict(behaviour or {})
        self.default = default or (lambda max_tokens: healthy("glm-5.3-flash"))
        self.calls: list[Call] = []

    def __call__(self, *, base_url: str, api_key: str, member_id: str,
                 timeout_s: float, max_tokens: int) -> sp.ProbeOutcome:
        self.calls.append(Call(member_id=member_id, max_tokens=max_tokens, timeout_s=timeout_s))
        fn = self.behaviour.get(member_id, self.default)
        return fn(max_tokens)

    def calls_for(self, member_id: str) -> list[Call]:
        return [c for c in self.calls if c.member_id == member_id]


def healthy(upstream: str = "glm-5.3-flash") -> sp.ProbeOutcome:
    return sp.ProbeOutcome(
        ok=True, status_code=200, finish_reason="stop", completion_tokens=7,
        response_model=upstream,
    )


def training_gate(upstream: str = "glm-5.3-flash", status: int = 400) -> sp.ProbeOutcome:
    return sp.ProbeOutcome(
        ok=False, status_code=status, finish_reason=None, completion_tokens=None,
        response_model=upstream, error_text=TRAINING_GATE_BODY,
        detail=TRAINING_GATE_BODY,
    )


def wallet_dead(upstream: str | None = "glm-5.3-flash", status: int = 502) -> sp.ProbeOutcome:
    return sp.ProbeOutcome(
        ok=False, status_code=status, finish_reason=None, completion_tokens=None,
        response_model=upstream, error_text="insufficient_balance",
        detail='{"error":{"message":"insufficient_balance"}}',
    )


def empty_content(upstream: str = "glm-5.3-flash") -> sp.ProbeOutcome:
    return sp.ProbeOutcome(
        ok=False, status_code=200, finish_reason="stop", completion_tokens=0,
        response_model=upstream, empty_content=True,
        detail="HTTP 200 with EMPTY content (finish_reason=stop, completion_tokens=0)",
    )


# ─────────────────────────────────────────────────────────────────────────
# Config construction — the REAL SonicPreflightConfig class (the shipped
# member map is the thing under test), plus the minimal llm/compaction/
# skill_evolution/decision blocks the gate reads.
# ─────────────────────────────────────────────────────────────────────────
def make_config(*, member_map: dict[str, Any] | None = None, enabled: bool = True,
                probe_max_tokens: int = 128, allowed_models: list[str] | None = None,
                preflight: SonicPreflightConfig | None = None) -> Any:
    if preflight is None:
        kwargs: dict[str, Any] = {"enabled": enabled, "probe_max_tokens": probe_max_tokens}
        if member_map is not None:
            kwargs["member_map"] = member_map
        preflight = SonicPreflightConfig(**kwargs)
    llm = SimpleNamespace(
        allowed_models=(allowed_models if allowed_models is not None
                        else ["agentic", "coding", "quick", "vision", "ultimate-tuyen"]),
        base_url="https://llm.ensem.dev/v1",
        api_key="probe-key-not-a-real-secret",
        model="gpt-4",
        model_title="title",
        model_keywords="keywords",
        model_quick="quick",
        model_vision="vision",
    )
    return SimpleNamespace(
        llm=llm,
        sonic_preflight=preflight,
        compaction=SimpleNamespace(model="compaction"),
        skill_evolution=SimpleNamespace(
            evolution_model="skill-evolution",
            analysis_model="skill-analysis",
            selector_model="skill-selector",
        ),
        decision=SimpleNamespace(model="decision"),
    )


def make_metadata(allow: list[str] | None = None) -> Any:
    if allow is None:
        return SimpleNamespace(tools=SimpleNamespace(allow=None))
    return SimpleNamespace(tools=SimpleNamespace(allow=list(allow)))


#: A map with an explicit DEFAULT member and an explicit BACKUP member.
TWO_MEMBER_MAP: dict[str, Any] = {
    "coding": {
        "group": "coding-group",
        "default_member": "coding2",
        "enumeration_complete": True,
        "members": [
            {"id": "coding2", "default": True, "resolved_upstream": "glm-5.3-flash",
             "wallet": "ZAI Coding Plan"},
            {"id": "coding3", "default": False, "resolved_upstream": "hy4-flash",
             "wallet": "another provider"},
        ],
    },
}


def run(cfg: Any, *, agent: str = "sonic-tester", model: str = "coding",
        metadata: Any = None, provider: FakeProvider | None = None,
        catalog: list[str] | None = None, clear_cache: bool = True) -> tuple[Any, sp.PreflightReport | None, sp.SonicPreflightError | None]:
    """Run the gate; return (report, error).  ``error`` is None on a pass.

    ``clear_cache=False`` keeps any cache entry the leg planted — the
    warm-cache leg DEPENDS on that.
    """
    provider = provider or FakeProvider()
    catalog = PUBLIC_CATALOG if catalog is None else catalog
    if clear_cache:
        sp.clear_failure_cache()
    # The public catalog is TTL-cached inside the module; the fake catalog
    # must ALWAYS take effect, so that cache is dropped per run.
    sp._CATALOG_CACHE.clear()
    original_fetch = sp.fetch_catalog
    original_httpx = sp.httpx
    sp.fetch_catalog = lambda **kw: list(catalog)
    sp.httpx = _Tripwire()
    try:
        report = sp.run_sonic_preflight(
            agent_id=agent,
            model=model,
            metadata=metadata,
            config=cfg,
            probe=provider,
        )
        return report, None
    except sp.SonicPreflightError as exc:
        return None, exc
    finally:
        sp.fetch_catalog = original_fetch
        sp.httpx = original_httpx


class LogCapture:
    """Collect the gate's LOG records (the drift detector names go to the
    LOG, not to ``report.warnings`` — asserting on the wrong surface is
    how a test proves nothing)."""

    def __init__(self) -> None:
        self.records: list[str] = []
        self._handler = logging.Handler()
        self._handler.emit = self._emit  # type: ignore[method-assign]
        self._logger = logging.getLogger("daemon.services.sonic_preflight")
        self._prev_level = self._logger.level
        self._prev_prop = self._logger.propagate

    def _emit(self, record: logging.LogRecord) -> None:
        try:
            self.records.append(record.getMessage())
        except Exception:
            self.records.append(str(record.msg))

    def __enter__(self) -> "LogCapture":
        self._logger.addHandler(self._handler)
        self._logger.setLevel(logging.WARNING)
        self._logger.propagate = False
        return self

    def __exit__(self, *exc: Any) -> None:
        self._logger.removeHandler(self._handler)
        self._logger.setLevel(self._prev_level)
        self._logger.propagate = self._prev_prop

    @property
    def blob(self) -> str:
        return " ".join(self.records)


class _Tripwire:
    """Any attribute access on the module's httpx raises — no real HTTP."""

    def __getattr__(self, name: str) -> Any:
        raise AssertionError(
            f"NETWORK TRIPWIRE: the pack must never contact a provider "
            f"(attempted httpx.{name})"
        )


# ─────────────────────────────────────────────────────────────────────────
# Assertion helpers
# ─────────────────────────────────────────────────────────────────────────
def expect_refusal(report: Any, error: Any, *, reason: str, member: str | None = None,
                   must_contain: tuple[str, ...] = ()) -> None:
    if error is None:
        raise AssertionError(
            f"expected a REFUSAL (reason={reason}) but the gate ALLOWED the spawn "
            f"(report={report.as_dict() if report else None})"
        )
    if error.reason != reason:
        raise AssertionError(
            f"expected refusal reason {reason!r}, got {error.reason!r} "
            f"(detail={error.detail!r})"
        )
    if member is not None and error.member != member:
        raise AssertionError(
            f"expected the refusal to name member {member!r}, got {error.member!r}"
        )
    blob = f"{error} {error.detail}"
    for needle in must_contain:
        if needle not in blob:
            raise AssertionError(
                f"the refusal does not contain {needle!r}: {blob!r}"
            )


def expect_pass(report: Any, error: Any) -> None:
    if error is not None:
        raise AssertionError(
            f"expected the spawn to be ALLOWED, but the gate REFUSED it: {error}"
        )
    if report is None:
        raise AssertionError("the gate returned no report and no error")


# ─────────────────────────────────────────────────────────────────────────
# The legs
# ─────────────────────────────────────────────────────────────────────────
@dataclass
class Leg:
    id: str
    desc: str
    run: Callable[[], None]


def leg_p1_permission_defective_member() -> None:
    """A training-gate member REFUSES, naming the MEMBER + LIVE upstream."""
    cfg = make_config(member_map=TWO_MEMBER_MAP)
    provider = FakeProvider(
        behaviour={
            "coding3": lambda mt: training_gate("glm-5.3-flash"),
        },
    )
    report, error = run(cfg, provider=provider)
    expect_refusal(
        report, error,
        reason=sp.REASON_MEMBER_PERMISSION_DEFECT,
        member="coding3",
        must_contain=("coding3", "glm-5.3-flash"),
    )
    # The refusal must NOT merely name the alias.
    if "coding-group" in str(error):
        raise AssertionError("the refusal names the group alias, not the MEMBER")


def leg_p1b_training_gate_with_http_200() -> None:
    """A training-gate body returned with HTTP 200 STILL refuses."""
    cfg = make_config(member_map=TWO_MEMBER_MAP)
    provider = FakeProvider(
        behaviour={"coding3": lambda mt: training_gate("glm-5.3-flash", status=200)},
    )
    report, error = run(cfg, provider=provider)
    expect_refusal(
        report, error,
        reason=sp.REASON_MEMBER_PERMISSION_DEFECT,
        member="coding3",
        must_contain=("training-gate",),
    )


def leg_p2_degraded_backup_warns_only() -> None:
    """A DEGRADED BACKUP member warns and NEVER refuses."""
    cfg = make_config(member_map=TWO_MEMBER_MAP)
    provider = FakeProvider(
        behaviour={"coding3": lambda mt: wallet_dead()},
    )
    report, error = run(cfg, provider=provider)
    expect_pass(report, error)
    if not any("coding3" in w for w in report.warnings):
        raise AssertionError(
            f"the degraded backup member was not warned about: {report.warnings!r}"
        )


def leg_p2b_degraded_default_refuses() -> None:
    """An UNHEALTHY DEFAULT member refuses (the group cannot serve)."""
    cfg = make_config(member_map=TWO_MEMBER_MAP)
    provider = FakeProvider(
        behaviour={"coding2": lambda mt: wallet_dead()},
    )
    report, error = run(cfg, provider=provider)
    expect_refusal(
        report, error,
        reason=sp.REASON_MEMBER_DEGRADED,
        member="coding2",
        must_contain=("coding2",),
    )


def leg_p3_empty_content_never_refuses() -> None:
    """HTTP 200 + EMPTY content => INCONCLUSIVE => re-probe ONCE => WARN."""
    cfg = make_config(member_map=TWO_MEMBER_MAP)
    provider = FakeProvider(
        behaviour={
            "coding2": lambda mt: empty_content("glm-5.3-flash"),
            "coding3": lambda mt: empty_content("hy4-flash"),
        },
    )
    report, error = run(cfg, provider=provider)
    expect_pass(report, error)
    for member in ("coding2", "coding3"):
        calls = provider.calls_for(member)
        if len(calls) != 2:
            raise AssertionError(
                f"member {member} was probed {len(calls)} times; the empty-content "
                f"path must re-probe EXACTLY ONCE (2 calls total)"
            )
    if not any("INCONCLUSIVE" in w for w in report.warnings):
        raise AssertionError(
            f"the empty-content members were not reported as INCONCLUSIVE: "
            f"{report.warnings!r}"
        )


def leg_p4_probe_budget_floor() -> None:
    """max_tokens >= 128 is STRUCTURAL; a smaller budget false-positives."""
    # (a) the CONFIG CLASS refuses a budget below 128 outright (fail loud
    #     at config load, never a silent false-positive).
    try:
        SonicPreflightConfig(probe_max_tokens=8)
    except Exception:
        pass
    else:
        raise AssertionError(
            "the config class ACCEPTED probe_max_tokens=8 — a budget below 128 "
            "is the measured false-positive and must be refused at config load"
        )
    # (b) the READER floors a raw value even when the config object was
    #     hand-built (the belt to the pydantic braces).
    raw = make_config(member_map=TWO_MEMBER_MAP)
    raw.sonic_preflight = SimpleNamespace(
        **{k: getattr(raw.sonic_preflight, k) for k in
           ("enabled", "agents", "member_map", "vision_capable_models",
            "probe_timeout_s", "deadline_s", "failure_cache_ttl_s",
            "catalog_cache_ttl_s")},
        probe_max_tokens=8,
    )
    if sp.resolve_probe_max_tokens(raw) < 128:
        raise AssertionError(
            f"the probe budget floor was NOT enforced: "
            f"{sp.resolve_probe_max_tokens(raw)} < 128"
        )
    # (c) a reasoning member answers EMPTY at a small budget and NON-EMPTY
    #     at 128 — the measured trap.  At the floored budget the gate must
    #     PASS; at 8 it would have looked like a failure.
    def reasoning(max_tokens: int) -> sp.ProbeOutcome:
        if max_tokens < 128:
            return empty_content("glm-5.3-flash")
        return healthy("glm-5.3-flash")

    cfg = make_config(member_map=TWO_MEMBER_MAP)
    provider = FakeProvider(behaviour={"coding2": reasoning, "coding3": reasoning})
    report, error = run(cfg, provider=provider)
    expect_pass(report, error)
    for call in provider.calls:
        if call.max_tokens < 128:
            raise AssertionError(
                f"the gate probed member {call.member_id} with max_tokens="
                f"{call.max_tokens} (< 128) — that is the measured false-positive"
            )
    # (d) the same provider at a SMALL budget really does produce the
    #     false-positive — so the floor is load-bearing, not decorative.
    small = FakeProvider(behaviour={"coding2": reasoning, "coding3": reasoning})
    small_outcomes = [small(member_id=m, max_tokens=8, timeout_s=1.0, base_url="u", api_key="k")
                      for m in ("coding2", "coding3")]
    if not all(o.empty_content for o in small_outcomes):
        raise AssertionError(
            "the simulated small-budget false-positive did not reproduce — the "
            "floor's justification is not demonstrated"
        )


def leg_p5_warm_cache_never_serves_a_pass() -> None:
    """A cached PASS may NEVER settle the verdict — the cold path wins."""
    cfg = make_config(member_map=TWO_MEMBER_MAP)
    base_url = cfg.llm.base_url
    api_key = cfg.llm.api_key
    for member in ("coding2", "coding3"):
        key = sp.provider_fingerprint(base_url, member, api_key)
        sp.store_cached_outcome(
            key, ok=True, reason="cached-pass", detail="a WARM PASS", ttl_s=60.0
        )
    provider = FakeProvider(
        behaviour={"coding3": lambda mt: training_gate("glm-5.3-flash")},
    )
    # clear_cache=False — the planted WARM PASS must survive into the gate.
    report, error = run(cfg, provider=provider, clear_cache=False)
    expect_refusal(
        report, error,
        reason=sp.REASON_MEMBER_PERMISSION_DEFECT,
        member="coding3",
        must_contain=("coding3",),
    )
    if not provider.calls_for("coding3"):
        raise AssertionError(
            "the cold path did NOT probe the member — a cached PASS was served "
            "as the verdict"
        )
    # A cached FAIL, by contrast, MAY short-circuit (fail-fast).
    sp.clear_failure_cache()
    for member in ("coding2", "coding3"):
        key = sp.provider_fingerprint(base_url, member, api_key)
        sp.store_cached_outcome(
            key, ok=False, reason=sp.REASON_MEMBER_PERMISSION_DEFECT,
            detail="a WARM FAIL", ttl_s=60.0,
        )
    provider2 = FakeProvider()
    report2, error2 = run(cfg, provider=provider2, clear_cache=False)
    expect_refusal(report2, error2, reason=sp.REASON_MEMBER_PERMISSION_DEFECT)
    if provider2.calls:
        raise AssertionError(
            "a cached FAIL did not short-circuit the probe (fail-fast is broken)"
        )


def leg_p6_drift_detector_names_a_new_member() -> None:
    """A member added to the proxy AFTER the map was written is NAMED."""
    cfg = make_config(member_map=TWO_MEMBER_MAP)
    catalog = list(PUBLIC_CATALOG) + ["coding-brand-new-2026-12-06"]
    provider = FakeProvider()
    with LogCapture() as cap:
        report, error = run(cfg, provider=provider, catalog=catalog)
    expect_pass(report, error)
    blob = cap.blob
    if "coding-brand-new-2026-12-06" not in blob:
        raise AssertionError(
            "the drift detector did NOT name the member added after the map "
            f"was written. log={blob!r} report_warnings={report.warnings!r}"
        )
    if "UNMAPPED" not in blob:
        raise AssertionError(
            f"the drift report did not carry the UNMAPPED label: {blob!r}"
        )


def leg_p6b_drift_detector_names_a_stale_member() -> None:
    """A mapped member ABSENT from the catalog is named STALE."""
    cfg = make_config(member_map=TWO_MEMBER_MAP)
    catalog = [c for c in PUBLIC_CATALOG if c not in ("coding2", "coding3")]
    provider = FakeProvider()
    with LogCapture() as cap:
        report, error = run(cfg, provider=provider, catalog=catalog)
    expect_pass(report, error)
    blob = cap.blob
    if "STALE" not in blob:
        raise AssertionError(f"the drift report did not carry the STALE label: {blob!r}")
    for member in ("coding2", "coding3"):
        if member not in blob:
            raise AssertionError(
                f"the drift detector did not name the STALE member {member}: {blob!r}"
            )


def leg_p7_purpose_bound_refused() -> None:
    """A model that resolves for a DIFFERENT role => ``purpose-bound``."""
    cfg = make_config(member_map=TWO_MEMBER_MAP)
    provider = FakeProvider()
    report, error = run(cfg, model="quick", provider=provider)
    expect_refusal(report, error, reason=sp.REASON_PURPOSE_BOUND, member="quick")


def leg_p8_tool_profile_refused() -> None:
    """Provider permits it, the agent's tool-profile does not => ``tool-profile``."""
    cfg = make_config(member_map=TWO_MEMBER_MAP)
    provider = FakeProvider()
    metadata = make_metadata(allow=["instance", "bash", "filesystem"])  # NO image category
    report, error = run(cfg, model="vision", metadata=metadata, provider=provider)
    expect_refusal(report, error, reason=sp.REASON_TOOL_PROFILE, member="vision")
    if provider.calls:
        raise AssertionError(
            "the tool-profile refusal made a provider probe — the refusal is a "
            "PERMISSION decision and must not cost a network call"
        )


def leg_p9_not_allowed_refused() -> None:
    """A model outside ``allowed_models`` => ``not-allowed``."""
    cfg = make_config(member_map=TWO_MEMBER_MAP, allowed_models=["agentic", "coding"])
    provider = FakeProvider()
    report, error = run(cfg, model="ultimate-tuyen", provider=provider)
    expect_refusal(report, error, reason=sp.REASON_NOT_ALLOWED, member="ultimate-tuyen")


def leg_p10_hook_order() -> None:
    """The pre-flight call PRECEDES ``_build_llm_config`` and every row write."""
    src = (ROOT / "daemon" / "services" / "instance_lifecycle.py").read_text()
    try:
        preflight_at = src.index("run_sonic_preflight(")
        build_at = src.index("_build_llm_config(override_model=resolved_model)")
        insert_at = src.index("session.add(new_instance)")
    except ValueError as exc:
        raise AssertionError(f"hook anchor missing from the source: {exc}")
    if not preflight_at < build_at:
        raise AssertionError(
            f"the pre-flight call ({preflight_at}) does NOT precede "
            f"_build_llm_config ({build_at})"
        )
    if not preflight_at < insert_at:
        raise AssertionError(
            f"the pre-flight call ({preflight_at}) does NOT precede the "
            f"instance-row write ({insert_at})"
        )


def leg_p11_kill_switch_skips_everything() -> None:
    """The operator kill-switch skips the gate entirely (NO probe)."""
    cfg = make_config(member_map=TWO_MEMBER_MAP, enabled=False)
    provider = FakeProvider()
    report, error = run(cfg, provider=provider)
    expect_pass(report, error)
    if not report.skipped or report.skip_reason != "kill-switch-off":
        raise AssertionError(
            f"the kill-switch did not skip the gate: {report.as_dict()!r}"
        )
    if provider.calls:
        raise AssertionError("the kill-switch still made a provider probe")


def leg_p12_disabled_member_never_probed() -> None:
    """A DISABLED member is not routable => never probed."""
    member_map = {
        "coding": {
            "group": "coding-group",
            "default_member": "coding2",
            "enumeration_complete": True,
            "members": [
                {"id": "coding2", "default": True},
                {"id": "coding-free2", "default": False, "disabled": True},
            ],
        },
    }
    cfg = make_config(member_map=member_map)
    provider = FakeProvider()
    report, error = run(cfg, provider=provider)
    expect_pass(report, error)
    if provider.calls_for("coding-free2"):
        raise AssertionError("a DISABLED member was probed")
    if "coding-free2" in report.members:
        raise AssertionError(
            f"a DISABLED member was reported as checked: {report.members!r}"
        )


def leg_p13_refusal_message_shape() -> None:
    """The refusal message shape is frozen."""
    cfg = make_config(member_map=TWO_MEMBER_MAP)
    provider = FakeProvider(
        behaviour={"coding3": lambda mt: training_gate("glm-5.3-flash")},
    )
    report, error = run(cfg, provider=provider)
    if error is None:
        raise AssertionError("expected a refusal")
    blob = str(error)
    for needle in (
        "[SONIC-PREFLIGHT]",
        "agent=sonic-tester",
        "model=coding",
        "member=coding3",
        "provider=llm.ensem.dev",
        f"reason={sp.REASON_MEMBER_PERMISSION_DEFECT}",
    ):
        if needle not in blob:
            raise AssertionError(f"the refusal message lacks {needle!r}: {blob!r}")


def leg_p14_shipped_map_is_probeable() -> None:
    """The SHIPPED member map is the one under test (real config class)."""
    cfg = make_config(preflight=SonicPreflightConfig())
    shipped = cfg.sonic_preflight.member_map
    if "coding" not in shipped or "agentic" not in shipped:
        raise AssertionError(f"the shipped member map lost an alias: {sorted(shipped)}")
    coding_members = [m.id for m in shipped["coding"].members]
    if "coding-free" not in coding_members:
        raise AssertionError(
            f"the shipped coding group lost `coding-free`: {coding_members!r}"
        )
    agentic_members = [m.id for m in shipped["agentic"].members]
    for member in ("agentic-mini", "agentic-turbo"):
        if member not in agentic_members:
            raise AssertionError(
                f"the shipped agentic group lost the inferred member {member}: "
                f"{agentic_members!r}"
            )
    # The shipped coding group's DEFAULT member must refuse when degraded.
    defaults = [m.id for m in shipped["coding"].members if getattr(m, "default", False)]
    if not defaults:
        raise AssertionError("the shipped coding group has no DEFAULT member")


LEGS: list[Leg] = [
    Leg("P1", "a permission-defective member refuses, naming the MEMBER + LIVE upstream",
        leg_p1_permission_defective_member),
    Leg("P1b", "a training-gate body returned with HTTP 200 STILL refuses",
        leg_p1b_training_gate_with_http_200),
    Leg("P2", "a degraded BACKUP member warns and NEVER refuses",
        leg_p2_degraded_backup_warns_only),
    Leg("P2b", "an unhealthy DEFAULT member refuses",
        leg_p2b_degraded_default_refuses),
    Leg("P3", "HTTP 200 + EMPTY content is INCONCLUSIVE: re-probed ONCE, WARN, never a refusal",
        leg_p3_empty_content_never_refuses),
    Leg("P4", "the probe budget floor (>=128) is structural — a smaller budget false-positives",
        leg_p4_probe_budget_floor),
    Leg("P5", "a warm cached PASS never settles the verdict (the cold path wins)",
        leg_p5_warm_cache_never_serves_a_pass),
    Leg("P6", "a member added to the proxy AFTER the map was written is NAMED (UNMAPPED)",
        leg_p6_drift_detector_names_a_new_member),
    Leg("P6b", "a mapped member ABSENT from the catalog is named STALE",
        leg_p6b_drift_detector_names_a_stale_member),
    Leg("P7", "a purpose-bound model (a DIFFERENT role) is refused",
        leg_p7_purpose_bound_refused),
    Leg("P8", "a model the provider permits but the tool-profile forbids is refused",
        leg_p8_tool_profile_refused),
    Leg("P9", "a model outside allowed_models is refused",
        leg_p9_not_allowed_refused),
    Leg("P10", "the hook precedes _build_llm_config and every instance-row write",
        leg_p10_hook_order),
    Leg("P11", "the operator kill-switch skips the gate entirely (NO probe)",
        leg_p11_kill_switch_skips_everything),
    Leg("P12", "a DISABLED member is never probed",
        leg_p12_disabled_member_never_probed),
    Leg("P13", "the refusal message shape is frozen",
        leg_p13_refusal_message_shape),
    Leg("P14", "the SHIPPED member map is the one under test",
        leg_p14_shipped_map_is_probeable),
]


# ─────────────────────────────────────────────────────────────────────────
# The counter-mutations.  Each breaks ONE daemon seam so its own leg MUST
# fail.  A mutated run that still passes is VACUOUS.
# ─────────────────────────────────────────────────────────────────────────
def _mut_p1() -> None:
    """Make the training-gate body look like a mere DEGRADED member."""
    original = sp.classify_probe_failure

    def patched(outcome: sp.ProbeOutcome) -> tuple[str, bool]:
        cause, defective = original(outcome)
        if cause == sp.REASON_TRAINING_GATE:
            return (sp.REASON_QUOTA, False)
        return (cause, defective)

    sp.classify_probe_failure = patched


def _mut_p2() -> None:
    """Make the degraded BACKUP member a DEFAULT member (must then refuse)."""
    original = sp.member_failure_action

    def patched(member, cause_slug, is_permission_defective, *, inconclusive=False):
        if not is_permission_defective and not inconclusive:
            member = {"id": "coding3", "default": True}
        return original(member, cause_slug, is_permission_defective,
                        inconclusive=inconclusive)

    sp.member_failure_action = patched


def _mut_p2b() -> None:
    """Make the unhealthy DEFAULT member a mere backup (must then warn)."""
    original = sp.member_failure_action

    def patched(member, cause_slug, is_permission_defective, *, inconclusive=False):
        if not is_permission_defective and not inconclusive:
            member = {"id": "coding2", "default": False}
        return original(member, cause_slug, is_permission_defective,
                        inconclusive=inconclusive)

    sp.member_failure_action = patched


def _mut_p3() -> None:
    """Classify EMPTY CONTENT as permission-defective (must then refuse)."""
    original = sp.classify_probe_failure

    def patched(outcome: sp.ProbeOutcome) -> tuple[str, bool]:
        cause, defective = original(outcome)
        if outcome.empty_content:
            return (sp.REASON_TRAINING_GATE, True)
        return (cause, defective)

    sp.classify_probe_failure = patched


def _mut_p4() -> None:
    """Drop the max_tokens floor (must then probe below 128)."""
    sp.resolve_probe_max_tokens = lambda config: 8


def _mut_p5() -> None:
    """Let a cached PASS settle the verdict (must then serve the cache)."""
    sp.cached_outcome_may_settle = lambda entry: entry is not None


def _mut_p6() -> None:
    """Make the drift detector silent (must then not name the new member)."""
    sp.validate_member_map_against_catalog = lambda member_map, catalog: ([], [])


def _mut_p6b() -> None:
    """Make the drift detector silent (must then not name the stale member)."""
    sp.validate_member_map_against_catalog = lambda member_map, catalog: ([], [])


def _mut_p7() -> None:
    """Empty the purpose-bound set (must then allow `quick`)."""
    sp.collect_purpose_bound_models = lambda config: set()


def _mut_p8() -> None:
    """Pretend every agent carries the image category (must then allow it)."""
    sp.agent_allows_image_category = lambda metadata: True


def _mut_p9() -> None:
    """Allow every model (must then allow `ultimate-tuyen`)."""
    sp.is_model_allowed = lambda model, config: True


def _mut_p10() -> None:
    """Reorder the hook in the SOURCE TEXT (must then fail the order check)."""
    # The order check reads the file from disk; the mutation therefore
    # rewrites a COPY of the source in memory via a patched Path.read_text.
    import pathlib

    original_read_text = pathlib.Path.read_text

    def patched_read_text(self, *args, **kwargs):
        text = original_read_text(self, *args, **kwargs)
        if self.name == "instance_lifecycle.py" and "run_sonic_preflight(" in text:
            # Move the pre-flight call AFTER the _build_llm_config call.
            pre = "        run_sonic_preflight(\n            agent_id=resolved_agent_id,\n            model=resolved_model,\n            metadata=metadata,\n            config=self._config,\n        )\n"
            build = "        llm_config = self._build_llm_config(override_model=resolved_model)\n"
            if pre in text and build in text:
                text = text.replace(pre, "").replace(build, build + pre)
        return text

    pathlib.Path.read_text = patched_read_text  # type: ignore[assignment]


def _mut_p11() -> None:
    """Ignore the kill-switch (must then probe)."""
    sp.is_preflight_enabled = lambda config: True


def _mut_p12() -> None:
    """Probe the disabled member too (must then probe it)."""
    original = sp.resolve_group_members

    def patched(group):
        # The member map arrives as PYDANTIC MODELS (SonicPreflightGroup),
        # not dicts — read the member list through either shape.
        if isinstance(group, dict):
            members = group.get("members") or []
        else:
            members = getattr(group, "members", []) or []
        return list(members)

    sp.resolve_group_members = patched


def _mut_p13() -> None:
    """Break the frozen message shape."""
    original = sp.SonicPreflightError.__init__

    def patched(self, **kwargs):
        original(self, **kwargs)
        self.args = ("redacted",)

    sp.SonicPreflightError.__init__ = patched


def _mut_p14() -> None:
    """Drop a shipped member from the map (must then fail the shipped-map leg)."""
    original = SonicPreflightConfig.__init__

    def patched(self, **kwargs):
        original(self, **kwargs)
        try:
            self.member_map = dict(self.member_map)
        except Exception:
            return
        coding = self.member_map.get("coding")
        if coding is None:
            return
        try:
            coding.members = [m for m in coding.members if m.id != "coding-free"]
        except Exception:
            pass

    SonicPreflightConfig.__init__ = patched


MUTATIONS: dict[str, Callable[[], None]] = {
    "P1": _mut_p1,
    "P1b": _mut_p1,
    "P2": _mut_p2,
    "P2b": _mut_p2b,
    "P3": _mut_p3,
    "P4": _mut_p4,
    "P5": _mut_p5,
    "P6": _mut_p6,
    "P6b": _mut_p6b,
    "P7": _mut_p7,
    "P8": _mut_p8,
    "P9": _mut_p9,
    "P10": _mut_p10,
    "P11": _mut_p11,
    "P12": _mut_p12,
    "P13": _mut_p13,
    "P14": _mut_p14,
}


def main() -> int:
    if "--list-legs" in sys.argv:
        for leg in LEGS:
            print(leg.id)
        return 0
    mutation = (os.environ.get("SONIC_PREFLIGHT_PROOF_MUTATION") or "").strip()
    if mutation:
        fn = MUTATIONS.get(mutation)
        if fn is None:
            print(f"unknown mutation id {mutation!r}", file=sys.stderr)
            return 2
        fn()
        print(f"COUNTER-MUTATION {mutation} armed")

    failures = 0
    print("=== sonic pre-flight — INDEPENDENT mutation proof ===")
    for leg in LEGS:
        try:
            leg.run()
        except Exception as exc:  # noqa: BLE001
            failures += 1
            print(f"LEG {leg.id}  RED    {leg.desc}")
            print(f"    {type(exc).__name__}: {exc}")
            if os.environ.get("SONIC_PREFLIGHT_PROOF_TRACE"):
                traceback.print_exc()
        else:
            print(f"LEG {leg.id}  GREEN  {leg.desc}")
    print()
    if failures:
        print(f"RESULT: FAIL — {failures}/{len(LEGS)} legs FAILED")
        return 1
    print(f"RESULT: PASS — {len(LEGS)} legs green")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
