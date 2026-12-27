# Empress_Love — Decisions Record

Companion to `plan.md` (Rev-3). D1–D10 from the plan §4 (Docs); D11–D18 are
implementation-time corrections.

- **D1 — Separate flags (C4).** `ENSEMBLE_ARI_MANAGING_EMPYREA_ENABLED` stays env-only,
  per-request, byte-for-byte for its narrow GET surface. `Empress_Love` is a different object:
  managed key `empress_love.enabled`, `env_var="Empress_Love"`, `config_path=None`. It is NOT in
  `SYSTEM_LOCKED_KEYS` (that chokepoint would refuse the operator's own ARM — C4-cond-2).
  Evidence: `daemon/services/ari_managing_empyrea.py:6-10,47,67`; `daemon/services/settings_service.py:345`.

- **D2 — `Empress_Love` outside the env allow-list (C2).** A flag that can arm itself is not
  a flag. Evidence: `daemon/services/empress_love.py` `ENV_ALLOWLIST` (Empress_Love absent);
  `daemon/tools/settings_tools.py` settings_env_set allow-list.

- **D3 — The attestation basis = the `--operator-attested` lane (Rev-2: Rev-1's
  `--f2-verified-closed` proposal DECLINED — R1, C1).** A nonce-less arm cannot hand promote.sh
  `--f2-verified-closed` (it would stamp `f2_verified_closed:true`, a fabrication). The Empress
  basis passes `--operator-attested` + `ENSEMBLE_UPGRADE_LIVE=1` through a new sibling helper
  `_attested_arm_extras`; `_verified_arm_extras` and `is_verified_arm` stay byte-identical and
  name-frozen. Evidence: `daemon/tools/upgrade_journal.py:4937-4952,5024-5041`;
  `daemon/tools/upgrade_tools.py:4199-4207,4759-4774`; `scripts/upgrade/promote.sh:104-113,171-173`.

- **D4 — `ensemble_workers_busy` binding + the fidelity loss VERBATIM (C3).** The condition
  binds the EXISTING gauge: `{"type":"metric","metric":"ensemble_workers_busy","op":"lt",
  "threshold":3,"on_no_data":"closed"}`. No new gauge. Verbatim: "live-but-idle instances do NOT
  count as busy; 3 = three concurrently-held tasks across the worker+chat pools, not three live
  agents." Evidence: `daemon/services/system_schedules/registry.py:339-377`;
  `daemon/services/metrics_query/wiring/w2.py:269-272`.

- **D5 — The row targets `ari`; the daemon does the sweep (firing-path fence).** The fired Ari
  instance calls `futurer_sweep_tick` once; the futurer consult profile is a narrowed read-only
  profile used by the sweep and is never dispatched directly. Evidence:
  `daemon/services/system_schedules/registry.py` (payload `agent="ari"`); `daemon/tools/futurer_sweep_tools.py`.

- **D6 — No boot-seed of the ARM flag into the DB.** `empress_love.py` never writes the DB
  tier; the module seeds nothing. Evidence: `daemon/services/empress_love.py` (no `boot_seed`);
  `daemon/api.py:1139-1156`.

- **D7 — Drop registry/provider/contract pack; re-introduce with the spine.** The sweep package
  drops `registry.py`, `contract_pack.py`, `_vendor/`, `flags.py`, `provider.py` from the dead
  lane and keeps writer/consult/subjects; delivery is re-derived. Evidence:
  `.agents/shared/planning/sonic-team/empress-love-wave-3/HANDOFF.md` §"What changed".

- **D8 — SUPERSEDED by C5/R3.** The restart gate IS relaxed under the flag (Part 3c); the
  default path is untouched (`authorize_by="provenance"` byte-identical). Evidence:
  `daemon/tools/upgrade_tools.py` system_restart Empress branch (inside `self_env == "live"`).

- **D9 — The seeder drift fight.** `enabled_resolver` on `SystemScheduleDef`; expected `enabled`
  is `bool(defn.enabled_resolver())` when a resolver exists, else `enabled_default`; the row
  stays disabled across boots. Evidence: `daemon/services/system_schedules/seeder.py`
  (`_expected_enabled`, `_RESOLVER_WARNED`); `daemon/services/system_schedules/registry.py`
  (`_empress_love_enabled_cached`).

- **D10 — The auth-off DB-ARM refusal is a BINDING CONDITION (C2).** `PUT /daemon/
  empress_love.enabled` is refused with 403 `EMPRESS_LOVE_AUTH_OFF_REFUSED` when auth is OFF;
  DISARM/DELETE allowed; the Emperor may relax it (§9.3 of the plan). Evidence:
  `daemon/routers/settings.py` (auth-off guard); `daemon/auth/decorators.py:81-92,108-114`.

- **D11 — Lock census is 47 managed / 15 locked.** The test name says "fourteen" but the
  hand-list holds 15 (prefix-derived `limits.disk_watchdog_`). Evidence:
  `daemon/services/settings_service.py` (`len(MANAGED_KEYS)==47`);
  `daemon/services/system_locked_settings.py` (`len(SYSTEM_LOCKED_KEYS)==15`).

- **D12 — POK call sites are PROJECT-gated.** The turn-1 Empress seam call sits at the TOP
  LEVEL of the turn-1 path (`context_messages.py`) so unscoped Ari receives exactly one block
  per assembly; the refresh branch keeps its call (returns early). Evidence:
  `daemon/services/context_messages.py:3203-3216`.

- **D13 — Restart drain stamps `ENSEMBLE_RESTART_LIVE=1` iff the LIVE authorization gate
  passed (wave-2 seam).** Evidence: `daemon/tools/upgrade_tools.py` system_restart
  (`ENSEMBLE_RESTART_LIVE` stamped only on gate pass).

- **D14 — `futurer_history_read` added to the frozen `KNOWN_TOOL_NAMES`.** Count pin
  283→285, then 286 with the tick tool. Evidence: `daemon/tools/_tool_registry.py`
  (`KNOWN_TOOL_NAMES`); `tests/unit/tools/test_pok_gate_tool_unit.py`.

- **D15 — The artifact regen absorbed pre-existing bundle staleness.** adaptive-* roster,
  `futurer[consult]`, 59→64 agents; house rule: bundle must equal generator output for the
  current tree. Evidence: `.agents/shared/planning/tool-usage-metrics-p1/allowlists.json`
  regen (`2ac3003af`).

- **D16 — The ON-text measured size is 1135/1167 bytes (supersedes the plan's 1,204/1,236).**
  ON body `render_on_text()` = 1135 bytes; wrapped ON block = 1167 bytes; OFF body = 83 bytes;
  cap 2048. Evidence: `daemon/services/empress_love.py` (`render_on_text`,
  `POLICY_BLOCKS`); `tests/unit/services/test_empress_love_context_block.py`
  (`test_byte_cap_on_block` asserts 1167).

- **D17 — The regen switch is a PATH, not `=1`.** `ENSEMBLE_REGENERATE_TOOL_CATEGORY_ARTIFACT`
  takes a scratch output path; `=1` alone regenerates nothing. Evidence:
  `tests/unit/tools/test_tool_category_artifact.py`; wave-3 handoff §"The category artifact".

- **D18 — Review terminal state.** Cap spent: c1 REVISE folded, c2 REVISE folded; council
  C1–C6 AWC; open objections 2, both dispositioned FOLDED. Evidence: plan §0 (REV-3 status);
  leader report.

- **D19 — Room delivery uses the public append_message API.** The sweep's room delivery calls the PUBLIC `RoomChatService.append_message(..., tagged_members=[…])` (`daemon/repositories/room/service.py:272`) and reads `svc._repo` for room resolution — the exact `rag_health_delivery` precedent; no room file edited.
  Evidence: `daemon/services/futurer_sweep/delivery.py`; `daemon/repositories/room/service.py:272`.

- **D20 — Subject universe is board-items only in this landing.** The sweep's SUBJECT universe is board-items only in this landing (`MissionSource`/`AnomalySource`/`LaneSource` are wired to empty readers — the slimmer re-derive); the futurer's own INPUTS still include plane tickets + board + own history via its tools.
  Evidence: `daemon/services/futurer_sweep/sweep.py` (sources list); `daemon/services/futurer_sweep/subjects.py`.

- **D21 — Review delta (wave 5).** The reconcile chain fix (transition-gated notify + single-flight reconcile), the post-rename truthfulness outcome (`env-write-applied-cleanup-failed`), the enforced block byte cap (trailing authorized bullets dropped, one warning), the ingest logging + DONE-filtered bounded SQL scan (LIMIT 500, newest-completed first), the unreadable supersede wording.
  Evidence: `daemon/services/futurer_sweep/sweep.py` (ingest logging + `list_done_by_project`); `daemon/repositories/job_queue/repository.py` (`JobRepository.list_done_by_project`).
