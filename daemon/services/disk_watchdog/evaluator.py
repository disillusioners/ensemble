"""``disk_watchdog.evaluator`` — the two-sample evaluator + capability mint.

Decides on the TRUE ratio (``used/size`` — root-reserved-inclusive)
AND on available bytes. NEVER a df-style ceiling: the commission's
counter-example is pinned by test (a mount where df reads 92% but the
true used/size is 90.8% must NOT fire a 91% rule).

THE TWO-SAMPLE RULE IS MANDATORY: a sustained breach requires >= 2
samples ALL >= threshold, spanning >= ``sustain_s`` seconds. ONE spike
never fires. The rule applies to BOTH breach dimensions independently:

* ``ratio_breach``  — ``used_ratio >= cap_ratio`` sustained
* ``avail_breach``  — ``avail_bytes <= caution_bytes`` sustained

``sustained = ratio_breach OR avail_breach`` (each leg already
two-sample-proven). ``ratio >= relay_ratio`` (sustained) escalates
severity to relay/critical — it NEVER bypasses a fence: the fences
bind every dispatch regardless of severity.

THE CAPABILITY MINT (K4(a) rule 5): a sustained verdict mints a
one-shot capability token into the evaluator's LIVE set (bounded, TTL
pruned). ``actuation.dispatch_reclaim_lane`` verifies the token — a
hand-built (forged) verdict cannot carry a token in the live set, a
stale token (past TTL) is refused. THE DAEMON EVALUATOR IS THE ONLY
AUTHORISER of a reclaim dispatch; the CLI detector is suppress-only.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Sequence

from .config import WatchdogConfig
from .sampler import Sample

logger = logging.getLogger(__name__)

#: Verdict TTL (seconds): a token older than this is STALE and refused.
#: Generous vs the sampler cadence (60 s default) — a verdict minted on
#: one tick must survive the fences + dispatch on the same or the next
#: tick, but never live long enough to authorise a fire long after the
#: breach cleared.
VERDICT_TTL_S = 600.0

#: The live mint set bound (one-shot tokens; the oldest is pruned).
LIVE_TOKEN_CAP = 8


@dataclass(frozen=True)
class ReclaimVerdict:
    """The evaluator's verdict — the ONLY authorisation carrier.

    ``token`` is minted by the evaluator into its live set. A verdict
    constructed by hand (forged) has either no token or a token that
    is not in the live set → actuation refuses.
    """

    issued_at_epoch: float
    kind: str
    population: str
    sustained: bool
    ratio_breach: bool
    avail_breach: bool
    relay: bool
    used_ratio: float
    avail_bytes: int
    cap_ratio: float
    relay_ratio: float
    caution_bytes: int
    sustain_s: int
    config_valid: bool
    reason: str = ""
    token: str = ""
    samples_considered: tuple = field(default_factory=tuple)

    @property
    def authorised(self) -> bool:
        """True ONLY when this verdict may open actuation: the
        evaluator judged a sustained breach AND minted a token."""
        return bool(self.sustained and self.token)


class Evaluator:
    """The two-sample evaluator with the one-shot capability mint."""

    def __init__(
        self,
        config: WatchdogConfig,
        *,
        clock: Callable[[], float] = time.time,  # type: ignore[valid-type]
    ) -> None:
        self._config = config
        self._clock = clock
        # The process-local mint secret — never persisted, never shared.
        self._secret = secrets.token_hex(16)
        # token → (issued_at_epoch, kind, population) — the BINDING:
        # a token authorises ONLY its own (kind, population), so a
        # dataclass ``replace(verdict, kind=...)`` cannot re-target a
        # minted token at a different lane family (fix-round 1).
        self._live_tokens: dict[str, tuple[float, str, str]] = {}
        # B1/R1: tokens BURNED by a dispatch that was then CANCELLED —
        # kept (bounded) so ``release_token`` can re-arm exactly those,
        # never a caller-invented string.
        self._consumed_tokens: dict[str, tuple[float, str, str]] = {}
        # Guards _mint/_prune/verify_token/consume_token: the sampler
        # thread and the arm()'s to_thread boot tick can call
        # evaluate() CONCURRENTLY (fix-round 1) — an unguarded dict
        # raced "dict changed size during iteration" in _prune.
        # RLock: consume_token nests verify_token under one lock.
        self._lock = threading.RLock()
        self._last_verdict: ReclaimVerdict | None = None

    # ── introspection ───────────────────────────────────────────────────

    @property
    def config(self) -> WatchdogConfig:
        return self._config

    @property
    def last_verdict(self) -> ReclaimVerdict | None:
        return self._last_verdict

    def live_token_count(self) -> int:
        with self._lock:
            self._prune()
            return len(self._live_tokens)

    # ── the evaluation ──────────────────────────────────────────────────

    def evaluate(self, samples: Sequence[Sample]) -> ReclaimVerdict:
        """Evaluate the recent samples (oldest-first) into a verdict.

        The two-sample rule needs at least TWO samples; the span
        (newest − oldest among the BREACHING samples) must be >=
        ``sustain_s``. The config-invalid posture is NEUTRAL: nothing
        is sustained (the destructive trigger fail-closes) and the
        reason says so.
        """
        cfg = self._config
        if not cfg.valid:
            verdict = ReclaimVerdict(
                issued_at_epoch=self._clock(),
                kind=KIND_DISK_CLEANUP,
                population=self.population(),
                sustained=False,
                ratio_breach=False,
                avail_breach=False,
                relay=False,
                used_ratio=(
                    samples[-1].used_ratio if samples else 0.0
                ),
                avail_bytes=(samples[-1].avail_bytes if samples else 0),
                cap_ratio=cfg.cap_ratio,
                relay_ratio=cfg.relay_ratio,
                caution_bytes=cfg.caution_bytes,
                sustain_s=cfg.sustain_s,
                config_valid=False,
                reason=(
                    "config degraded (NEUTRAL): destructive trigger "
                    "fail-closed; alert fail-open — "
                    + (cfg.invalid_reason or "unspecified")
                ),
            )
            self._last_verdict = verdict
            return verdict

        ratio_breach, ratio_span = self._two_sample(
            samples,
            lambda s: s.used_ratio >= cfg.cap_ratio,
        )
        avail_breach, avail_span = self._two_sample(
            samples,
            lambda s: s.avail_bytes <= cfg.caution_bytes,
        )
        sustained = bool(ratio_breach or avail_breach)
        relay_breach, _ = self._two_sample(
            samples,
            lambda s: s.used_ratio >= cfg.relay_ratio,
        )
        last = samples[-1] if samples else None

        if sustained:
            parts = []
            if ratio_breach:
                parts.append(
                    f"used_ratio {last.used_ratio:.4f} >= cap "
                    f"{cfg.cap_ratio:.4f} sustained {ratio_span:.0f}s"
                )
            if avail_breach:
                parts.append(
                    f"avail {last.avail_bytes}B <= caution "
                    f"{cfg.caution_bytes}B sustained {avail_span:.0f}s"
                )
            reason = "SUSTAINED BREACH: " + "; ".join(parts)
            token = self._mint(
                kind=KIND_DISK_CLEANUP,
                population=self.population(),
                used_ratio=last.used_ratio,
                issued_at=self._clock(),
            )
        else:
            reason = (
                f"no sustained breach (true ratio {last.used_ratio:.4f} "
                f"vs cap {cfg.cap_ratio:.4f}; avail {last.avail_bytes}B "
                f"vs caution {cfg.caution_bytes}B; two-sample rule "
                "unmet)"
                if last
                else "no samples yet — nothing to evaluate"
            )
            token = ""

        verdict = ReclaimVerdict(
            issued_at_epoch=self._clock(),
            kind=KIND_DISK_CLEANUP,
            population=self.population(),
            sustained=sustained,
            ratio_breach=ratio_breach,
            avail_breach=avail_breach,
            relay=bool(relay_breach and sustained),
            used_ratio=last.used_ratio if last else 0.0,
            avail_bytes=last.avail_bytes if last else 0,
            cap_ratio=cfg.cap_ratio,
            relay_ratio=cfg.relay_ratio,
            caution_bytes=cfg.caution_bytes,
            sustain_s=cfg.sustain_s,
            config_valid=True,
            reason=reason,
            token=token,
            samples_considered=tuple(samples[-8:]),
        )
        self._last_verdict = verdict
        return verdict

    # ── the capability mint (rule 5) ────────────────────────────────────

    def _mint(self, *, kind: str, population: str, used_ratio: float,
              issued_at: float) -> str:
        """Mint ONE one-shot capability token into the live set.

        The live map binds the token to ``(kind, population)`` — the
        authorisation check refuses a verdict that re-targets a mint
        to a different kind/population (fix-round 1).
        """
        with self._lock:
            self._prune()
            digest = hashlib.sha256(
                f"{self._secret}:{kind}:{population}:{used_ratio:.6f}:"
                f"{issued_at:.6f}".encode("utf-8")
            ).hexdigest()
            if len(self._live_tokens) >= LIVE_TOKEN_CAP:
                for stale_token, _ in sorted(
                    self._live_tokens.items(), key=lambda kv: kv[1][0]
                )[: len(self._live_tokens) - LIVE_TOKEN_CAP + 1]:
                    self._live_tokens.pop(stale_token, None)
            self._live_tokens[digest] = (issued_at, kind, population)
            return digest

    def verify_token(
        self, token: str, *, kind: str, population: str
    ) -> bool:
        """THE AUTHORISATION CHECK — evaluator-issued ∧ fresh ∧ BOUND.

        A forged verdict's token is not in the live mint set; a stale
        token (older than ``VERDICT_TTL_S``) is refused and EVICTED;
        a token minted for a DIFFERENT ``kind`` or ``population`` is
        refused (fix-round 1 — ``replace(verdict, kind=...)`` can no
        longer re-target a capability). The binding context is
        REQUIRED: an unbound verification would silently drop this
        fence.
        """
        if not token:
            return False
        with self._lock:
            self._prune()
            bound = self._live_tokens.get(token)
            if bound is None:
                return False
            issued_at, bound_kind, bound_population = bound
            if bound_kind != kind or bound_population != population:
                return False
            if (self._clock() - issued_at) > VERDICT_TTL_S:
                self._live_tokens.pop(token, None)
                return False
            return True

    def consume_token(
        self, token: str, *, kind: str, population: str
    ) -> bool:
        """Verify AND burn (one-shot) — the dispatch-time check.

        B1/R1: the consumed binding is REMEMBERED (bounded) so a
        dispatch CANCELLED after the burn can be compensated by
        ``release_token`` — only a token this method actually burned is
        in the map, so a hand-built string can never be re-armed.
        """
        with self._lock:
            if not self.verify_token(token, kind=kind, population=population):
                return False
            bound = self._live_tokens.pop(token, None)
            if bound is not None:
                self._consumed_tokens[token] = bound
                if len(self._consumed_tokens) > LIVE_TOKEN_CAP:
                    for stale_token, _ in sorted(
                        self._consumed_tokens.items(), key=lambda kv: kv[1][0]
                    )[: len(self._consumed_tokens) - LIVE_TOKEN_CAP]:
                        self._consumed_tokens.pop(stale_token, None)
            return True

    def release_token(
        self, token: str, *, kind: str, population: str
    ) -> bool:
        """B1/R1 compensation: RE-ARM a token whose dispatch was
        CANCELLED after the burn but before any lane existed.

        Only a token ``consume_token`` actually burned is restorable
        (the consumed map is the proof). The restored entry keeps its
        original (kind, population) BINDING with a FRESH ``issued_at``,
        so the retry is not blocked by the cancelled attempt's TTL
        clock. Cancellation is never converted into an authorisation:
        the token is the SAME evaluator mint, identically bound.
        """
        if not token:
            return False
        with self._lock:
            bound = self._consumed_tokens.pop(token, None)
            if bound is None:
                return False
            _issued_at, bound_kind, bound_population = bound
            if bound_kind != kind or bound_population != population:
                return False
            self._live_tokens[token] = (
                self._clock(),
                bound_kind,
                bound_population,
            )
            return True

    def _prune(self) -> None:
        now = self._clock()
        stale = [
            t for t, at in self._live_tokens.items()
            if (now - at[0]) > VERDICT_TTL_S
        ]
        for t in stale:
            self._live_tokens.pop(t, None)

    # ── helpers ─────────────────────────────────────────────────────────

    def population(self) -> str:
        """The rule-6 population identity: the lane's target population.

        Default: ``host:{mount}`` — the fenced unit is the FILESYSTEM,
        so one lane per mount per 24 h. A future lane family may
        narrow the population (e.g. per-class); the anchor row carries
        whatever this returns.
        """
        return f"host:{self._config.mount}"

    def _two_sample(
        self,
        samples: Sequence[Sample],
        predicate: Callable[[Sample], bool],  # type: ignore[valid-type]
    ) -> tuple[bool, float]:
        """The MANDATORY two-sample rule.

        Returns ``(breached, span_seconds)``: breached only when >= 2
        samples ALL satisfy the predicate AND the epoch span between
        the FIRST and LAST breaching sample is >= ``sustain_s``.
        ONE spike (or two coincident stamps) never fires.
        """
        cfg = self._config
        breaching = [s for s in samples if predicate(s)]
        if len(breaching) < 2:
            return False, 0.0
        # Contiguity from the newest sample backwards: the breach must
        # be CURRENT — a breach that ended 20 samples ago is history,
        # not a live condition. Walk back while every sample breaches.
        streak: list[Sample] = []
        for sample in reversed(samples):
            if predicate(sample):
                streak.append(sample)
            else:
                break
        if len(streak) < 2:
            return False, 0.0
        # streak is NEWEST-first (walked back from the newest); the span
        # is newest − oldest (streak[0] − streak[-1]).
        # FAIL-CLOSED (fix-round 1): an unparseable stamp (epoch None)
        # cannot PROVE the span — treat it as insufficient, never let a
        # garbage stamp inflate the span into a false sustained breach.
        newest_epoch, oldest_epoch = streak[0].epoch, streak[-1].epoch
        if newest_epoch is None or oldest_epoch is None:
            return False, 0.0
        span = newest_epoch - oldest_epoch
        if span < float(cfg.sustain_s):
            return False, span
        return True, span


# typing helpers (after the class body to keep the dataclass imports clean)

#: The typed lane kinds (the grammar ``^kind=[a-z][a-z-]*$`` values).
KIND_DISK_CLEANUP = "disk-cleanup"
KIND_WORKTREE_RECLAIM = "worktree-reclaim"
