# PROVISIONAL ledger — tool-pairing-empty-id family rules (P4, T4.9)

Source of truth for the OBSERVED/PROVISIONAL labels required by §2.3 of
`test-plan.md` and AC4.9. P0 recorded `U2 capture: NOT OBTAINED` (zero
hits across six daemon log files, Dec 15–16 window); until the §2.3
transition fires, every family rule ships **PROVISIONAL**.

## Labels

| Rule | Label | Evidence status | Cite |
|---|---|---|---|
| R1 — normalized family literals (bare-APIError body family strings) | **PROVISIONAL** | P0 U2: NOT OBTAINED (zero hits across six daemon log files, Dec 15–16 window) | plan-overview.md §10 U2; test-plan.md §2.3 |
| R2 — (second failure reraise / terminal re-raise) | **PROVISIONAL** | No verbatim provider body captured; replay not run on observed exception class | plan-overview.md §10 U2/U14 |
| R3 — (family match on envelope body) | **PROVISIONAL** | No verbatim provider body captured; replay not run on observed exception class | plan-overview.md §10 U2/U14 |
| R4 — (family match on empty/None body ladder) | **PROVISIONAL** | No verbatim provider body captured; replay not run on observed exception class | plan-overview.md §10 U2/U14 |

## §2.3 transition conditions (binding)

A family rule moves from PROVISIONAL to **verified-live** only when **all
three** hold:

1. a **verbatim** provider body is captured from a live log with
   `file:line` + timestamp (no paraphrase, no reconstruction from code);
2. the replay test runs on the **observed exception class** (bare
   `openai.APIError` with `body={"error":{…}}` — or `BadRequestError` if
   that is what was observed) and raises `ToolPairingInvalidError` with
   the expected signature;
3. the **second-failure reraise** is asserted (bounded retry, loud
   terminal).

Until then the rule ships with the PROVISIONAL label, the harvest WARN
live, and SW2 available. At stage time with no capture: ship PROVISIONAL;
do **not** gate the canary on it (the canary is what produces the body).

## Consequence for shipping

- All four family rules (R1–R4) ship **PROVISIONAL**.
- The harvest WARN (`[LLM] Tool-pairing harvest (unmatched tool-ish body):`)
  remains live and ungated.
- SW2 (`ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY`) remains available as the
  kill switch.
- The P0 canary is the vehicle that produces the verbatim body needed to
  close U2/U14; this ledger is re-evaluated only after a capture lands.
