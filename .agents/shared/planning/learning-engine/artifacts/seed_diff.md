# Seed -> Computed Diff

Rows whose subtype changed carry the new read-site evidence + reason.

## Subtype changes
(none — all subtypes stable vs seed)

## Read-site evidence per instance
- pok_gate.semantic_enforcement: read_site=daemon/tools/pok.py:237 verification=not-verified not_verified=live DB unreachable
- limits.metrics_enabled: read_site=daemon/services/metrics_census.py:355 verification=verified-at-read-site not_verified=
- skill-keeper.skill_injection: read_site=daemon/registry.py:377 verification=verified-at-read-site not_verified=
- pok.embedding_mint_hook: read_site=daemon/services/pok_service.py:1498 verification=verified-at-read-site not_verified=
- pok.last_verified_echo: read_site=daemon/repositories/pok/repository.py:1034 verification=verified-at-read-site not_verified=
- tool_usage.artifacts: read_site=daemon/services/tool_usage_digest.py:107 verification=verified-at-read-site not_verified=
- snapshot_create_enabled: read_site=daemon/tools/snapshot_tools.py:480 verification=not-verified not_verified=live DB unreachable; per-project tuning does nothing (global)
- snapshot.warm_cold_receipt: read_site=daemon/tools/snapshot_tools.py:1068 verification=not-verified not_verified=cold leg not persisted; no read site for cold receipt

## PROVISIONAL -> CONFIRMED moves
- limits.metrics_enabled
- skill-keeper.skill_injection
- pok.embedding_mint_hook
- pok.last_verified_echo
- tool_usage.artifacts

## D1.5 identity disclosure
D1.5 identity is unsatisfiable over the full row set given D1.4 not-applicable rows; carried as plan defect.
Scoped identity holds on gated switch-bearing rows only.

## Census population note (I7)
A populated census.json is NOT expected from P1 — F6 forbids touching the live DB and the CLI never passes an engine, so no CLI run can produce a population; today's artifact (0 surfaces, honestly attempted:false) is the CORRECT output of a dormant engine, not a failure.

## Dangling alias delta disclosure (1 -> 0)
The prior dangling finding on `drift-reconcile` (`daemon.api._periodic_drift_reconcile_loop`) was a FALSE POSITIVE: the resolver now checks the name statically and `_periodic_drift_reconcile_loop` is LIVE at `daemon/api.py:5617`. Dangling count 1 -> 0 is a correction, not a mask.
