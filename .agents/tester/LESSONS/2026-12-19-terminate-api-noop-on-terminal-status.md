# Terminating an already-`completed` instance is a NO-OP on status — build the `terminated` leg accordingly

Date: 2026-12-19 · Lane `fix/sidecar-notify-terminated-refusal` @ base `2b7556dd3`

## What bit us
The first official RED run drove a real chat-bound creator to `completed`, then terminated it via `DELETE /api/instances/{id}` (`daemon/routers/instances.py:608` → `manager.terminate_instance` → `instance_lifecycle.terminate_instance`). The row still read `status=completed` at the notify: the re-entrancy guard computes `skip_per_node_work = status in TERMINAL_STATUSES` and `completed` is terminal, so the status write never happens. The sidecar then logged `Reactivating terminal instance … (was completed)` — the run had exercised a COMPLETED creator, not the `terminated` shape the FRONT-DOOR RULING is about, and its T evidence was unusable.

## Rule
- To obtain a `terminated` row through the real API, terminate while the creator is NON-terminal: right after creation (idle/created) or mid-turn (held by the mock's `[[HOLD]]`).
- Never trust a leg's label: add a pre-notify setup gate (`T_row_is_terminated`) that reads the full row and fails the RIG LOUD if the status is not `terminated`, so a mis-shaped fixture cannot masquerade as ruling evidence.
- Production note: torn-down predecessors are `terminated` (`daemon/services/supersession_teardown.py:396`), so the door's refusal must key on the DB `status == terminated` — and a superseded+terminated creator must still answer `superseded` (G1 fence wins).

## Related
`T_never_woke` must derive from the WAKE WINDOW (no `running` observed by the poller, no LLM marker, row byte-identical) — a post-turn poll reads "never woke" even when the creator demonstrably woke (fixed in `2ecefd1cf`).
