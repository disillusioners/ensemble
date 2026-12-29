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
two-sample-proven).

THE TWO-LEG LEVEL MODEL (disk-cleanup-v2): next to the cap leg above
there is a CRITICAL leg — ``used_ratio >= relay_ratio`` sustained over
its OWN, shorter window ``critical_sustain_s`` (default 120 s vs the
cap leg's 300 s). The critical leg is INDEPENDENT of the cap leg: it can
fire while ``sustained`` is still False. ``level`` derives the highest
fired leg (``"critical"`` > ``"cap"`` > ``"none"``) and ``relay`` now
MEANS "the critical leg fired" (it used to mean relay-breach AND
cap-sustained). A critical verdict NEVER bypasses a fence: the fences
bind every dispatch regardless of severity.

THE OPERATOR OVERRIDE (the manual trigger's authorisation): the
Emperor's trigger matrix lets a manual run-now dispatch at ANY level
(rule 6 bypassed at the fence layer; the one-lane census still binds).
The evaluator stays the SOLE minting authority: ``mint_operator_override``
mints a one-shot token for a below-cap manual request, marked
``authorised_by="operator-override"``.

THE CAPABILITY MINT (K4(a) rule 5): a sustained verdict mints a
one-shot capability token into the evaluator's LIVE set (bounded, TTL
pruned). ``actuation.dispatch_reclaim_lane`` verifies the token — a
hand-built (forged) verdict cannot carry a token in the live set, a
stale token (past TTL) is refused. THE DAEMON EVALUATOR IS THE ONLY
AUTHORISER of a reclaim dispatch; the CLI detector is suppress-only.

THE WORK-DUE MINT (URGENT#6, M3b): a THIRD authorisation leg beside
the breach legs and the operator override. The timer path asks whether
WORK is due, and the answer is a MEASURED FACT — aged stage trees
(``>= 1`` past the 24 h floor) — never a caller's mood.
``mint_work_due`` mints a normal one-shot token bound to
``(kind, population)`` and marks the verdict ``authorised_by=
"work-due"`` / ``level="work-due"``; ``aged_trees < 1`` REFUSES
(``None``). The timer path NEVER mints an operator override.

NO MEASUREMENT IS A FIRST-CLASS VERDICT STATE: with no sample the
verdict carries ``used_ratio=None`` / ``avail_bytes=None`` — NEVER
0.0/0 (a zero reading is the SHAPE of a clean volume; house rule: a
zero sample is NO sample) — and a LOUD reason (the watchdog is BLIND).
The fail-closed dispatch posture is UNCHANGED: no samples ⇒ no breach
⇒ no token ⇒ no dispatch.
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

#: THE READING-STAMP MARKER — the wording a reason uses to name the
#: ABSOLUTE stamp of the sample a READING came from.  A measurement's
#: AGE is part of the fact, and an age is TIME-DEPENDENT: it is derived
#: at RENDER time from the stamp (an age is stale by definition — it
#: describes the moment the reading was taken, not the moment the reason
#: is read).  The stamp is the DURABLE fact, so a reason that carries a
#: READING names the STAMP and the CONSUMER derives the age from it.
READING_STAMP_MARKER = "reading stamped"


def _reading_stamp_fragment(stamp: str) -> str:
    """The stamp fragment for a reason that carries a READING.

    ``stamp`` is the sample's OWN naive-UTC ISO-8601 ``ts`` — the
    ABSOLUTE stamp of the reading the verdict carries.  The fragment
    NEVER renders an age: the age is derived downstream, at render time,
    from this very stamp.
    """
    return f"{READING_STAMP_MARKER} {stamp}"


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
    #: ``None`` means NOT MEASURED — the watchdog took no sample, so NO
    #: reading exists.  It NEVER means 0.0: a zero ratio is the SHAPE of
    #: a clean volume (house rule: a zero sample is NO sample, never a
    #: healthy zero).  A measured verdict carries the sampler's real
    #: reading.
    used_ratio: float | None
    #: ``None`` means NOT MEASURED (see ``used_ratio``) — never 0.
    avail_bytes: int | None
    cap_ratio: float
    relay_ratio: float
    caution_bytes: int
    sustain_s: int
    config_valid: bool
    reason: str = ""
    token: str = ""
    samples_considered: tuple = field(default_factory=tuple)
    #: disk-cleanup-v2 two-leg model: the CRITICAL leg fired
    #: (``used_ratio >= relay_ratio`` sustained over
    #: ``critical_sustain_s``), independent of ``sustained`` (the cap leg).
    critical: bool = False
    #: ``"none" | "cap" | "critical"`` — the highest fired leg;
    #: ``"below-cap"`` for the manual operator override and
    #: ``"work-due"`` for the timer path's measured work-due mint
    #: (M3b) — the existing values are unchanged.
    level: str = "none"
    #: ``"evaluator"`` for an evaluated verdict; ``"operator-override"``
    #: for the manual run-now mint at a non-breaching level;
    #: ``"work-due"`` for the timer path's measured work-due mint.
    authorised_by: str = "evaluator"
    #: WORK-DUE (URGENT#6, M3b): the verdict was authorised by a
    #: MEASURED fact — aged stage trees >= 1 — not by a disk breach and
    #: not by an operator override. The field is the explicit leg the
    #: ``authorised`` property reads (the marker alone is never enough).
    work_due: bool = False
    #: The ABSOLUTE stamp (the sample's own naive-UTC ISO-8601 ``ts``)
    #: of the reading THIS VERDICT CARRIES — never a pre-computed age
    #: (an age is stale by definition: it describes the moment it was
    #: taken, not the moment the verdict is read).  ``None`` means the
    #: verdict carries NO reading (the no-measurement state).  A
    #: measurement's AGE IS PART OF THE FACT: a consumer that prints
    #: the reading MUST derive the age from this stamp at render time
    #: (see ``disk_watchdog.alerts.derive_measurement_age``) — never a
    #: bare number that could be minutes or hours old.
    sampled_at: str | None = None

    @property
    def authorised(self) -> bool:
        """True ONLY when this verdict may open actuation: the
        evaluator judged a sustained (cap) or critical breach AND
        minted a token.

        The manual path's operator override carries no breach by
        construction (it exists for a below-cap run-now), so its
        ``authorised_by`` marker stands in for the breach legs: the
        token is still an evaluator mint, one-shot and bound.

        The TIMER path's WORK-DUE mint (M3b) is a third leg: the
        evaluator measured aged stage trees >= 1 and minted a token
        bound to ``(kind, population)`` for the stage-tree leg. It
        carries no breach (the disk may be fine) — the work-due FACT
        stands in for the breach legs, exactly as the operator override
        does, and the token is still a one-shot evaluator mint.
        """
        return bool(
            (
                self.sustained
                or self.critical
                or self.authorised_by == "operator-override"
                or self.work_due
            )
            and self.token
        )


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

        NO MEASUREMENT IS A LOUD STATE, NEVER A HEALTHY ZERO: with no
        sample the verdict carries ``used_ratio=None`` /
        ``avail_bytes=None`` (NOT 0.0/0 — zero is the SHAPE of a clean
        volume) and a reason that says the watchdog is BLIND. The
        fail-closed dispatch posture is UNCHANGED: no samples ⇒ no
        breach ⇒ no token ⇒ no dispatch.

        THE VERDICT CARRIES THE READING'S ABSOLUTE STAMP
        (``sampled_at`` — the newest sample's own naive-UTC ISO-8601
        ``ts``; no samples ⇒ None): a measurement's AGE is part of the
        fact, so the consumer that PRINTS the reading derives the age
        from this stamp at render time (never a pre-computed age — an
        age is stale by definition).  The stamp is NOT part of the
        token's digest: a measured mint stays byte-identical to the
        historical formula.

        THE REASON NAMES THE READING'S STAMP TOO: a reason that carries
        a READING (the no-breach reason and the sustained / critical
        reason) ends with the sample's OWN absolute stamp — the DURABLE
        fact.  A bare ``true ratio 0.6609`` reads as CURRENT, and it is
        not: the reason therefore DATES the reading by naming the stamp
        it was taken at, and the CONSUMER derives the age from that
        stamp at render time.  The reason NEVER pre-computes an age (an
        age is stale by definition — it describes the moment the reading
        was taken, not the moment the reason is read).  The
        no-MEASUREMENT reasons (the BLIND one and the config-degraded
        one) carry NO reading, so they stay byte for byte as they are.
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
                used_ratio=(samples[-1].used_ratio if samples else None),
                avail_bytes=(samples[-1].avail_bytes if samples else None),
                cap_ratio=cfg.cap_ratio,
                relay_ratio=cfg.relay_ratio,
                caution_bytes=cfg.caution_bytes,
                sustain_s=cfg.sustain_s,
                config_valid=False,
                critical=False,
                level="none",
                # The ABSOLUTE stamp of the reading this verdict carries
                # (the newest sample's own ``ts``) — no samples ⇒ None.
                sampled_at=(samples[-1].ts if samples else None),
                reason=(
                    "config degraded (NEUTRAL): destructive trigger "
                    "fail-closed; alert fail-open — "
                    + (cfg.invalid_reason or "unspecified")
                    + (
                        "; NO MEASUREMENT: the watchdog is BLIND — no "
                        "disk sample was taken, so there is no reading "
                        "(not a healthy zero)"
                        if not samples
                        else ""
                    )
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
        # disk-cleanup-v2: the CRITICAL leg is INDEPENDENT of the cap leg
        # and carries its OWN (shorter) sustain window. ``relay`` is now
        # this leg's outcome (leader ruling 4) — the old meaning (relay
        # breach AND cap-sustained) is superseded; the semantic change is
        # pinned by test.
        critical, critical_span = self._two_sample(
            samples,
            lambda s: s.used_ratio >= cfg.relay_ratio,
            sustain_s=cfg.critical_sustain_s,
        )
        last = samples[-1] if samples else None
        level = "critical" if critical else "cap" if sustained else "none"

        if sustained or critical:
            parts = []
            if critical:
                parts.append(
                    f"CRITICAL: used_ratio {last.used_ratio:.4f} >= relay "
                    f"{cfg.relay_ratio:.4f} sustained {critical_span:.0f}s"
                )
            if sustained:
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
            reason = (
                "SUSTAINED BREACH: " + "; ".join(parts)
                + f" ({_reading_stamp_fragment(last.ts)})"
            )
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
                f"unmet; {_reading_stamp_fragment(last.ts)})"
                if last
                else (
                    "NO MEASUREMENT: the watchdog is BLIND — no disk "
                    "sample was taken, so there is no reading to "
                    "evaluate (NOT a healthy zero; fail-closed: no "
                    "breach, no dispatch)"
                )
            )
            token = ""

        verdict = ReclaimVerdict(
            issued_at_epoch=self._clock(),
            kind=KIND_DISK_CLEANUP,
            population=self.population(),
            sustained=sustained,
            ratio_breach=ratio_breach,
            avail_breach=avail_breach,
            relay=bool(critical),
            used_ratio=last.used_ratio if last else None,
            avail_bytes=last.avail_bytes if last else None,
            cap_ratio=cfg.cap_ratio,
            relay_ratio=cfg.relay_ratio,
            caution_bytes=cfg.caution_bytes,
            sustain_s=cfg.sustain_s,
            config_valid=True,
            reason=reason,
            token=token,
            samples_considered=tuple(samples[-8:]),
            critical=bool(critical),
            level=level,
            # The ABSOLUTE stamp of the reading this verdict carries (the
            # newest sample's own ``ts``) — no samples ⇒ None.
            sampled_at=(last.ts if last else None),
        )
        self._last_verdict = verdict
        return verdict

    def mint_operator_override(
        self,
        *,
        used_ratio: float,
        avail_bytes: int,
        issued_at: float | None = None,
        sampled_at: str | None = None,
    ) -> ReclaimVerdict:
        """Mint the MANUAL trigger's operator-override authorisation.

        The Emperor's trigger matrix (disk-cleanup-v2 §0) lets a manual
        run-now dispatch at ANY level, including below the cap; the
        fence layer bypasses rule 6 for that mode while the one-lane
        census still binds. The evaluator stays the SOLE minting
        authority (K4(a)): this method mints a normal one-shot token
        bound to ``(KIND_DISK_CLEANUP, population)`` for a request whose
        live tick produced no sustained/critical breach, and marks the
        verdict ``authorised_by="operator-override"`` / ``level="below-cap"``.

        The verdict is NOT recorded as ``last_verdict``: an override is
        a per-request authorisation, not an evaluation outcome.

        THE MEASUREMENT IS MANDATORY (fail-closed): an override is a
        MEASURED authorisation, so a caller that hands in NO reading
        (``used_ratio``/``avail_bytes`` is None — the no-measurement
        state of the verdict path) gets a REFUSAL verdict: no token, not
        authorised, and a reason that SAYS SO.  It NEVER mints a token
        for a missing measurement and NEVER crashes the caller — a
        blind override must read as a blind override, never as a
        healthy zero and never as an authorisation.

        ``sampled_at`` is the ABSOLUTE stamp of the reading the caller
        hands in (the sample's own naive-UTC ISO-8601 ``ts``): it rides
        the minted verdict so a consumer can say HOW OLD the reading is
        (the age is derived at render time — never a snapshot age).  It
        is NOT part of the token's digest — a measured mint stays
        byte-identical to the historical formula.
        """
        cfg = self._config
        if used_ratio is None or avail_bytes is None:
            return ReclaimVerdict(
                issued_at_epoch=self._clock(),
                kind=KIND_DISK_CLEANUP,
                population=self.population(),
                sustained=False,
                ratio_breach=False,
                avail_breach=False,
                relay=False,
                used_ratio=None,
                avail_bytes=None,
                cap_ratio=cfg.cap_ratio,
                relay_ratio=cfg.relay_ratio,
                caution_bytes=cfg.caution_bytes,
                sustain_s=cfg.sustain_s,
                config_valid=True,
                reason=(
                    "operator override REFUSED: NO MEASUREMENT — the "
                    "override needs honest telemetry (fail-closed; no "
                    "token minted, no dispatch)"
                ),
                token="",
                critical=False,
                level="none",
                authorised_by="evaluator",
                sampled_at=sampled_at,
            )
        return ReclaimVerdict(
            issued_at_epoch=self._clock(),
            kind=KIND_DISK_CLEANUP,
            population=self.population(),
            sustained=False,
            ratio_breach=False,
            avail_breach=False,
            relay=False,
            used_ratio=used_ratio,
            avail_bytes=avail_bytes,
            cap_ratio=cfg.cap_ratio,
            relay_ratio=cfg.relay_ratio,
            caution_bytes=cfg.caution_bytes,
            sustain_s=cfg.sustain_s,
            config_valid=True,
            reason=(
                "operator override: run-now at a non-breaching level "
                "(Emperor trigger matrix: the request path bypasses rule 6; "
                "the one-lane census still binds)"
            ),
            token=self._mint(
                kind=KIND_DISK_CLEANUP,
                population=self.population(),
                used_ratio=used_ratio,
                issued_at=issued_at if issued_at is not None else self._clock(),
            ),
            critical=False,
            level="below-cap",
            authorised_by="operator-override",
            sampled_at=sampled_at,
        )

    def mint_work_due(
        self,
        *,
        kind: str,
        aged_trees: int,
        issued_at: float | None = None,
        census_error: str = "",
        used_ratio: float | None = None,
        avail_bytes: int | None = None,
        sampled_at: str | None = None,
    ) -> ReclaimVerdict | None:
        """Mint the TIMER path's WORK-DUE authorisation (URGENT#6, M3b).

        The timer path asks ONE question — is work due? — and the answer
        is a MEASURED FACT, never a caller's mood: the stage-tree census
        counted ``aged_trees`` DRAINABLE stage trees (eligibility == RETIRE,
        the close gate's own retire-eligible set — never age alone).  An
        all-KEEP/REFUSE aged set yields NO work-due (``aged_trees == 0``).

        ``aged_trees`` is the DRAINABLE count: only the close gate's
        RETIRE-eligible members.  ``aged_trees >= 1`` mints a one-shot
        token bound to ``(kind, population)`` (exactly like every other
        mint) and returns a verdict marked ``authorised_by="work-due"`` /
        ``level="work-due"`` / ``work_due=True``.

        ``aged_trees < 1`` REFUSES (``None``): work-due is a measured
        fact, so a caller can never talk the evaluator into a dispatch.
        The timer path then reports only — no mint, no anchor, no token,
        nothing dispatched.

        The disk telemetry rides along (the OBSERVED numbers the lane's
        commission prints) — the caller's last evaluation by default.
        THE FALLBACK MAY NOT FABRICATE A ZERO: the last verdict's
        reading is used ONLY when it is a REAL measurement.  A verdict
        taken with no sample carries None (never 0.0), so an ABSENT
        measurement stays ABSENT and rides the verdict as None — the
        work-due authorisation itself rests on its OWN measured fact
        (the aged stage trees), never on a disk reading.  A measured
        mint is byte-identical to before (same verdict, same token,
        same kind/population binding).

        The verdict is NOT recorded as ``last_verdict``: a work-due
        authorisation is a per-request authorisation, not an evaluation
        outcome (the same posture as the operator override).

        ``sampled_at`` is the ABSOLUTE stamp of the reading this mint
        carries (the sample's own naive-UTC ISO-8601 ``ts``): it rides
        the minted verdict so a consumer can say HOW OLD the reading is
        (the age is derived at render time — never a snapshot age).  It
        is NOT part of the token's digest — a measured mint stays
        byte-identical to the historical formula.
        """
        try:
            aged = int(aged_trees)
        except (TypeError, ValueError):
            return None
        if aged < 1:
            # REFUSED — work-due is a MEASURED fact (aged stage trees).
            return None
        cfg = self._config
        if used_ratio is None or avail_bytes is None:
            # THE FALLBACK MAY NOT FABRICATE A ZERO: take the last
            # verdict's reading ONLY when it IS a measurement.  A
            # no-sample verdict carries None — `or 0.0` here would turn
            # the ABSENCE into a healthy-looking zero (0.0 is the SHAPE
            # of a clean volume) and authorise on a fabricated reading.
            last = self._last_verdict
            if used_ratio is None:
                candidate = getattr(last, "used_ratio", None)
                used_ratio = (
                    float(candidate) if candidate is not None else None
                )
            if avail_bytes is None:
                candidate = getattr(last, "avail_bytes", None)
                avail_bytes = (
                    int(candidate) if candidate is not None else None
                )
        reason = (
            f"work due: {aged} aged stage tree(s) (>= 24 h floor) — the "
            "timer path's measured work-due authorisation (the disk "
            "breach legs are independent; rule 6 + spacing + backoff + "
            "the one-lane census still bind)"
        )
        if census_error:
            reason += f"; census error: {census_error}"
        if used_ratio is None or avail_bytes is None:
            # LOUD: the disk telemetry is ABSENT — the authorisation
            # rests on the aged stage trees alone (never on a reading).
            reason += (
                "; disk telemetry: NOT MEASURED (no disk reading — the "
                "work-due authorisation rests on the aged stage trees)"
            )
        return ReclaimVerdict(
            issued_at_epoch=self._clock(),
            kind=kind,
            population=self.population(),
            sustained=False,
            ratio_breach=False,
            avail_breach=False,
            relay=False,
            used_ratio=(float(used_ratio) if used_ratio is not None else None),
            avail_bytes=(int(avail_bytes) if avail_bytes is not None else None),
            cap_ratio=cfg.cap_ratio,
            relay_ratio=cfg.relay_ratio,
            caution_bytes=cfg.caution_bytes,
            sustain_s=cfg.sustain_s,
            config_valid=True,
            reason=reason,
            token=self._mint(
                kind=kind,
                population=self.population(),
                used_ratio=(
                    float(used_ratio) if used_ratio is not None else None
                ),
                issued_at=issued_at if issued_at is not None else self._clock(),
            ),
            critical=False,
            level="work-due",
            authorised_by="work-due",
            work_due=True,
            sampled_at=sampled_at,
        )

    def _mint(self, *, kind: str, population: str,
              used_ratio: float | None, issued_at: float) -> str:
        """Mint ONE one-shot capability token into the live set.

        The live map binds the token to ``(kind, population)`` — the
        authorisation check refuses a verdict that re-targets a mint
        to a different kind/population (fix-round 1).

        ``used_ratio`` may be ABSENT (None — the no-measurement state):
        the digest then carries the literal marker ``none``, NEVER a
        zero (0.0 is the SHAPE of a clean reading).  A MEASURED mint
        digests EXACTLY as before (the float formats identically), so
        every existing token is unchanged.
        """
        with self._lock:
            self._prune()
            ratio_part = f"{used_ratio:.6f}" if used_ratio is not None else "none"
            digest = hashlib.sha256(
                f"{self._secret}:{kind}:{population}:{ratio_part}:"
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
        *,
        sustain_s: float | None = None,
    ) -> tuple[bool, float]:
        """The MANDATORY two-sample rule.

        Returns ``(breached, span_seconds)``: breached only when >= 2
        samples ALL satisfy the predicate AND the epoch span between
        the FIRST and LAST breaching sample is >= the sustain window
        (``sustain_s``; None ⇒ ``cfg.sustain_s``, so the cap leg's
        behaviour is byte-identical to before the two-leg model).
        ONE spike (or two coincident stamps) never fires.
        """
        cfg = self._config
        window_s = float(cfg.sustain_s if sustain_s is None else sustain_s)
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
        if span < window_s:
            return False, span
        return True, span


# typing helpers (after the class body to keep the dataclass imports clean)

#: The typed lane kinds (the grammar ``^kind=[a-z][a-z-]*$`` values).
KIND_DISK_CLEANUP = "disk-cleanup"
KIND_WORKTREE_RECLAIM = "worktree-reclaim"
#: URGENT#6, M3b — the STAGE-TREE leg (the 24 h aged stage-tree rule).
#: Its target agent is ``giter`` (worktree surgery); the fallback is
#: ``ari`` (the existing shape). The lane runs the Stage-Tree Close
#: Gate S1-S6 (docs/runbooks/stage-tree-lifecycle.md).
KIND_STAGE_TREE = "stage-tree"
