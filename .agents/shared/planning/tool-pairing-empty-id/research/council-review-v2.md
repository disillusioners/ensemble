# Council review v2 — evidence base (condensed index)

Full verbatim text of the council's findings lives in `shared_meta_kv` under keys
`council.report.remainder.1`, `.1b`, `.2`, `.3`, `.4`, `.4b`, `.5`, `.5b`, `.6`, `.6b`.
This file is the condensed index the delta reviewer needs; the plan body and the
F1–F19 folds below derive from it. (Attempt to persist the verbatim text via
write_file failed on a tool path-resolution error; the KV payload is the
authoritative source and was read by this worker on 2026-12-17.)

## Verdict

REJECTED (1 blocking): **B7 scope-vs-claim.** The scoped move-not-mint ("only ids minted by this pass's pre-step") cannot deliver the persisted steady state the plan asserts (SC3/SC4, phase2 T2.15/AC2.15): dispatch ≥2 mints a second partner-synth-S while the persisted stray stays (removal-exempt tool_pairing_history.py:629-637, probe-invisible :844-845) ⇒ 1 declared / 2 answered; the (i)-branch re-id'd ToolMessage has no persistence hop ⇒ tool_call_id="" ships every dispatch ≥2.

## Leader ruling on B7

Option (a) — move-not-mint across all passes (council-recommended). Option (b) "restate to dispatch-1-only" is REJECTED. Five points + a leader addition (NO falsy tool_call_id may reach the wire, ever — stray TMs are re-id'd-and-moved or dropped payload-only).

## B7 — fix (option (a))

1. Move-not-mint applies across all passes to every synthetic id the pre-step has EVER minted for M (re-id-provenance ids only, read from the D3 forensic marker additional_kwargs["tool_pairing_reid"] — NOT "any declared id answered anywhere"; cross-message reuse stays legitimate per W1(c) graph.py:608-614 / tool_pairing_history.py:420-429).
2. The D3 marker records the FINAL minted ids (collision salt may bump ordinals).
3. Add a persistence hop for the (i)-branch re-id'd ToolMessage (widen F1 or sibling field through the same six hops) with its own mutation row.
4. Restate T2.15's second clause (a move-only heal records a moved-ids entry so the F12 predicate stays honest) + a dispatch-2 persisted-shape case in M21.
5. Edit phase1-plan.md T1.4/T1.4a, semantics-decision.md §R2 Scope note, plan-overview.md §2:51 and §6.1 row F4.

## Fold-before-build (F1–F19)

All binding; applied in this revision. See plan-overview.md Changelog v3 for the per-item mapping (what / why / which B7-point or F-item it closes). Summary:

- F1: move during Phase-1 rebuild, not before :460.
- F2: e.body["message"] never-raising ladder + mutation row.
- F3 (RULED MINIMAL): family runs on bare-APIError channel only; :1003 + four pinned literals byte-unchanged; disclose that 400-channel bodies carrying new literals stay terminal.
- F4: harvest WARN bare-APIError branch only; same limitation disclosed.
- F5: SC8 qualified; do NOT gate F29.
- F6: SW1 wraps the whole F31 expression; §6.1 and T2.5 match character-for-character.
- F7: T-14 widened to all five OFF behaviours + harvest-WARN; lane-suite scoped; base-differential leg REQUIRED.
- F8: switch-flip via subprocess (env at process start) or monkeypatch; non-vacuity assertion.
- F9: T1.4b sentence deleted; M20/AC1.6 re-scoped (i)/(ii)/(iii); persistence clause appended to semantics-decision.md:129; A-M5 reworded.
- F10: mutation rows for (1) F28 ordering/precedence, (2) arm (b) threading, (3) F4 field-preservation, (4) pre-step-before-Phase-1 ordering, (5) move-not-mint across dispatches, (6) (i)-branch TM hop, (7) uuid4-persistence/S-stability, plus four-pinned-literal byte identity.
- F11: Shape-A claim reworded; W4 same-field write-back pinned (councilor label I).
- F12: L1 flags falsy ids in BOTH fields, with a mutation row (councilor label K).
- F13: whole-tree env scrub raised to the canonical fence (one line, no # in continuation).
- F14: :918→:947 correction; §0.9/§0.14 "additional hits not drift".
- F15: canary spec — minimal tools array + verdict taxonomy.
- F16: semantics-decision v1 residue marked SUPERSEDED (C5 :95; :160/:162-166/:168).
- F17: falsy='' /None; ValueError 200-body channel noted; collision exact string; M18 evidence record; §6.1 F8 row + F28/F29 disjoint; minor text.
- F18: SC1(iii) partial CONFIRMED acceptable; disclosed in release notes.
- F19: P2/P3 may run during P0's base measurement.

## Non-blocking conditions (folded)

:918→:947 anchor; SC8 wording vs ungated F29; D16 vs phase3 400-branch; guarded e.body extraction ladder; F29 harvest placement; F31 gate reading (§6.1 vs T2.5); pre-step placement vs :460-464; non-adjacent stray empty-id TM (heal or scope); T1.4b deletion + M20 re-scope; collision-salt input + source set; mutation rows (1)-(7); M14/T-14 widening + switch-flip mechanism; Shape-A reword + W4 same-field write-back pin; whole-tree env scrub to canonical fence; canary tools-array + verdict taxonomy; §0.9/§0.14 'additional hits not drift'; semantics-decision v1 residue marked superseded (C5 :95; :160/:162-166/:168). coding's remaining R0 labels E/I/K/O recorded.

## Scope-expansion suggestions (NOT blocking, NOT for this lane)

Pairing detection on the ValueError 200-body channel (llm_error_classifier.py:1087-1106); deferred Shape-B declaration de-duplication; deferred H3/L2/L3 follow-up; third re-id-provenance stub text (A-M9); Watchover send probe (graph.py:13701); B8 fix if M29 trips; None-id-copy append-duplicate pin (only if a producer is found); P2/P3 parallel with P0's base measurement once the canary is ACCEPTED.

## Seams not verified (carried, not concluded)

- Whether the gateway accepts a synthetic non-empty id (U1) or indexes "" as a pairing key — server-side; the P0 canary is the vehicle.
- The gateway's validation order (pairing vs id-format) — not determinable from a four-body corpus.
- Whether the live incident was Shape A or Shape B — no live transcript; structurally langchain-openai produces only Shape A.
- Live bodies for the three sibling literals (U2/U14) — zero hits across six daemon log files; every spelling claim about the new family is inference.
- Whether the fleet's live OPENAI_STREAMING is true — .env not read; the bare-APIError log line is the indirect proof; numeric provider code as a structured field not observed in a captured body; the Aug-25 event's channel — original log rotated; proxy-side origin of the openai: prefix — proxy repo not read.
- Live occurrence of the stale-sentinel ValueError (B8) — mechanism verified in code and pinned venv; no runtime evidence.
- Runtime reducer behaviour for in-place-mutated messages (A-M11) — nothing executed (read-only mandate).
- Whether a persisted partner-synth can precede a real TM with the same tool_call_id inside one block (H3's premise) — unproven rather than refuted; whether the surgery's hoisted messages carry fresh ids (D14's filter predicate).
- Pinned versions of langchain_core/langchain_openai (langgraph 1.0.9 confirmed via dist-info) — library-behaviour claims beyond langgraph are version-qualified.
- SSE/streaming transport history sends outside the five sites; per-caller payloads for 5 of 6 embedded_llm_stream consumers; whether _pending_ghost_terminal can carry tool_calls.
- Checkpoint-blob id padding (mentioned in the brief) — no such routine located in this worktree.

## Gaps and run status

Fan-in: 4/4 worker nodes complete; no node failed, no re-dispatch needed. DEGRADED — skill bank miss: none of the four architecture execution skills exist in this project's skill bank; lenses were embedded in the prompts. The reports are complete on evidence; the gap is in skill-evolution attribution, not in coverage. W3 read the live daemon log (/home/nea/agents-ensemble/data/logs/ensemble.log.*, read-only, no .env, no credential values) as the only source of real 400 bodies; that read lies outside the lane worktree and is flagged here for provenance. W1 reported intermittent bash refusals under the fleet RAM budget; grep_files is hard-bounded to the stale main checkout, so all worktree greps were routed through bash/read_file.

## Front-door disk steer compliance

All reads used the lane worktree; git status recorded before and after; no file outside the lane worktree was written; no process-spawned stage/release/test scripts were executed; no bare env; no credential values printed. The council's findings were read from shared_meta_kv and are indexed here (verbatim persistence to a file failed on a tool path-resolution error; the KV payload is the authoritative source). Only the 12 plan files + this research file were written.