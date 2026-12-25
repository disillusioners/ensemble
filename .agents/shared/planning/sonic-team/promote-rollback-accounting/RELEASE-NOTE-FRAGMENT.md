# Release-note fragment — promote-rollback-accounting (lift into CHANGELOG at the next cut)

- **Rollback-cap accounting fix (ADR-005 D2, direction-aware).** A live flip through the manual vehicle
  (`rollback.sh live --to <ver>`) that moves live FORWARD is now journaled as a `promote` row with a
  provenance block naming the lane — never as a counted `rollback`. Only genuine recoveries (target at or
  below the displaced release) increment `rollback_window_count`. The sliding-window semantics are
  unchanged (window anchored at the last counted rollback, 24h). Heals the 2026-12-25 live halt where
  three forward flips (v0.32.142, v0.32.145, v0.32.147) armed "rollback cap 3/24h reached".
- **Rollback cap 3 → 12 per 24h on every surface** — `lib.sh ROLLBACK_CAP_24H`, the launcher sweep
  (`SWEEP_ROLLBACK_CAP_24H`), and the daemon mirrors (`upgrade_tools.py` / `upgrade_journal.py`): display
  `N/12`, refusal at 12 (`rollback-cap-exceeded`). NOT env-tunable and not a settings key (plain
  constants, as before).
- **`promote.sh live --operator-attested`** — a new live-lane mode that keeps EVERY promote gate (entry
  cap/cooldown/quarantine, CURRENT+TARGET integrity, supervision preflight, stop-script probe, lock+txn,
  launcher swap, atomic flip, livez/readyz/version, adaptive soak, commit/auto-rollback bookkeeping) and
  records "operator-attested, F2 NOT claimed closed" with a provenance block. It never fabricates the
  `--f2-verified-closed` attestation; F2 stays OPEN BY DESIGN (parked decision 2026-08-24).
- **Provenance block** on live flip rows (`promote` and `rollback` alike): lane, operator attestation
  class, displaced → target. No journal schema change — additive history `detail` text only.
- **No migration; rollback-safe.** Shell/daemon constants and journaling text only; no DB, no schema, no
  journal-shape change. The live journal's current `rollback_window_count={"24h":3}` simply reads as 3/12
  after the daemon fix rides the next promote (no reset needed; the window still expires 24h after its
  last counted rollback).
- **Cut-lane note:** re-pin `PIPELINE_SCRIPTS_REV` (lib.sh) and `PIPELINE_SCRIPTS_FLOOR_COMMIT`
  (upgrade_tools.py) to the merge commit as usual — the pair travels together. The scripts-pin worktree is
  advanced at the next stage (`stage-scripts-advance`); until then the live vehicle lane runs the old
  bookkeeping.
