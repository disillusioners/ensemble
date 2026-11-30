# Proposed corrected wording — pok-frontdoor-audit-lane HANDOFF residuals 2/3/4

> **Delivery rule.** These are PROPOSED wordings only. The developer is authoring
> the FROZEN handoff at `.agents/shared/planning/sonic-team/pok-frontdoor-audit-lane/HANDOFF.md`
> on the integration branch; this file must NOT be merged into that handoff verbatim
> without review. Each block quotes the CURRENT text (as it stands on the integration
> branch at base `ddf17db23`) and gives the proposed replacement. Nothing here edits
> `HANDOFF.md` itself.

## Residual 2 — `HANDOFF.md:116` quoted refusal message names the wrong leg

**Current text (line 116):**

```
HTTPS_PROXY=http://127.0.0.1:9 HTTP_PROXY=http://127.0.0.1:9 ALL_PROXY=http://127.0.0.1:9 bash scripts/security-audit/mirror-refresh.sh ; echo "exit=$?"   # exit 3 — REFUSAL (no egress); nothing swapped or stamped
```

**Why it is wrong.** `mirror-refresh.sh` runs the trivy DB refresh FIRST (leg 1, lines 106-116 of the script) and the OSV download SECOND (leg 2, line 118+). Under a dead proxy the trivy leg fires first, so the message that actually prints is the trivy-leg one, not the OSV "no egress" text. Developer-verified: with a dead proxy the script exits 3 printing exactly:

```
trivy DB refresh failed — no network, or the registry is unreachable. State unchanged; nothing stamped.
```

**Proposed replacement (line 116):**

```
HTTPS_PROXY=http://127.0.0.1:9 HTTP_PROXY=http://127.0.0.1:9 ALL_PROXY=http://127.0.0.1:9 bash scripts/security-audit/mirror-refresh.sh ; echo "exit=$?"   # exit 3 — REFUSAL (trivy DB refresh failed — no network, or the registry is unreachable. State unchanged; nothing stamped.)
```

(Only the trailing comment changes: "REFUSAL (no egress)" → "REFUSAL (trivy DB refresh failed — no network, or the registry is unreachable. State unchanged; nothing stamped.)".)

## Residual 3 — `HANDOFF.md:112` heading over-claims "no egress from any lane"

**Current text (line 112):**

```
**Hermetic smoke (no egress from any lane):**
```

**Why it is wrong.** The heading covers the block below it, which includes the
`mirror-refresh.sh` invocation. `mirror-refresh.sh` is a HOST-side script that
needs egress BY DESIGN (it downloads the OSV bundle and refreshes the trivy DB).
The hermetic no-egress claim applies only to the LANE-side scripts
(`provision.sh probe`, `precondition.sh`, `scan-offline.sh`).

**Proposed replacement (split structure):**

```
**Hermetic smoke — lane-side (no egress granted to the lane):**
```
```
bash scripts/security-audit/provision.sh probe ; echo "exit=$?"     # exit 0 — READY (4 checks passed)
bash scripts/security-audit/precondition.sh ; echo "exit=$?"        # exit 1 — NOT READY (6 passed, 1 unmet)
```
```
**Host-side smoke (HOST egress required — mirror-refresh.sh):**
```
```
HTTPS_PROXY=http://127.0.0.1:9 HTTP_PROXY=http://127.0.0.1:9 ALL_PROXY=http://127.0.0.1:9 bash scripts/security-audit/mirror-refresh.sh ; echo "exit=$?"   # exit 3 — REFUSAL (trivy DB refresh failed — no network, or the registry is unreachable. State unchanged; nothing stamped.)
```

The no-egress claim is retained for the lane-side scripts only; the host-side
script sits under its own heading that states it needs HOST egress. The
`mirror-refresh.sh` refusal line is updated per Residual 2.

## Residual 4 — `HANDOFF.md:43` and `:88` over-claim the unparseable case

**Current text (line 43):**

```
- `scripts/security-audit/precondition.sh` (+39): the trivy-DB check now reads `NextUpdate` from `db/metadata.json`; a missing field, an unparseable value or a past timestamp FAILS the probe (exit 1) naming the expiry and the cure
```

**Why it is wrong (pre-fix).** Before the fix in this lane, the assignment
`_ctd_epoch="$(rfc3339_epoch "$_ctd_next")"` aborted under `set -euo pipefail`
with rc=1 and ZERO output — the `-z` check below it was unreachable, so the
unparseable case was SILENT, not a named failure. The `|| true` guard inside the
substitution (house style per `scripts/upgrade/stage.sh:218` and
`boot_smoke.sh:240`) is what makes the "names the value" behaviour true.

**Proposed replacement (line 43):**

```
- `scripts/security-audit/precondition.sh` (+39): the trivy-DB check now reads `NextUpdate` from `db/metadata.json`; a missing field, an unparseable value or a past timestamp FAILS the probe (exit 1) naming the expiry and the cure. (The unparseable case is reported, not silent, ONLY because of the `|| true` guard inside the `rfc3339_epoch` substitution — house style per `scripts/upgrade/stage.sh:218` and `boot_smoke.sh:240`; pre-fix the assignment aborted under `set -euo pipefail` with rc=1 and no output.)
```

**Current text (line 88):**

```
- **The expiry check depends on the local `date`**: GNU `date -d` first, BSD `date -j -f` fallback; a timestamp in a third format would fail closed (unparseable → NOT READY / die 3), never open.
```

**Why it is wrong (pre-fix).** Same root cause: the "fail closed (unparseable →
NOT READY / die 3)" claim holds only after the `|| true` guard; pre-fix the
assignment aborted silently.

**Proposed replacement (line 88):**

```
- **The expiry check depends on the local `date`**: GNU `date -d` first, BSD `date -j -f` fallback; a timestamp in a third format fails closed (unparseable → NOT READY / die 3), never open — but only because the `rfc3339_epoch` assignment is guarded with `|| true` (house style per `scripts/upgrade/stage.sh:218` and `boot_smoke.sh:240`); pre-fix the unguarded assignment aborted under `set -euo pipefail` with rc=1 and no output, so the "names the value" behaviour did not hold.
```
