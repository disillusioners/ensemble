# Promote / rollback accounting — DIAGNOSIS (Outcome C + D)

- **Commission:** promote-rollback-accounting · **Module:** docs-diagnosis (merge order 5 — last)
- **Citation base:** every `file:line` below is verified at `f9552a29c` in the module worktree
  `/home/nea/ensemble-src-wt-pra-docs-diagnosis` (branch `feature/pra-docs-diagnosis`). Where the brief
  quoted a different line, the measured line is given and the discrepancy is named.
- **Live evidence:** `/home/nea/agents-ensemble/releases/state.json` + `releases/journal-history/*.json`
  read READ-ONLY on 2026-12-25 ~22:00Z (no edit, no git). The scripts-pin worktree was read with
  `rev-parse` / `status --porcelain` only.
- **Scope of this document:** diagnosis + cure options. The `previous`-symlink finding (section 5) is
  DIAGNOSE-ONLY. Nothing in sections 4(b)-(d) or 5 is implemented by this module.

---

## (1) THE DEFECT — forward flips via the manual vehicle count toward the 3/24h rollback cap

### 1.1 The vehicle and its bookkeeping

The live flip lane since 2026-12-24 is the manual vehicle: `rollback.sh live --to <ver>`, run from the
scripts-pin worktree inside a `systemd-run` transient unit with `ENSEMBLE_UPGRADE_LIVE=1` (the lane the
v0.32.143 CHANGELOG entry prescribes — `CHANGELOG.md:60`). The vehicle's bookkeeping is
direction-blind:

| Site (base) | What it does |
|---|---|
| `scripts/upgrade/rollback.sh:428` | `OLD_CUR="$(_json_field "$J" current)"` — the displaced version (journal.current) |
| `scripts/upgrade/rollback.sh:438-439` | `journal_set_current "$TO_VERSION"` / `journal_set_previous "${OLD_CUR:-null}"` — same writes a forward commit would make |
| `scripts/upgrade/rollback.sh:440` | `NEW_COUNT="$(journal_count_rollback 0)"` — UNCONDITIONAL increment of `rollback_window_count.24h` on every vehicle run (arg `0` = do not arm cooldown) |
| `scripts/upgrade/rollback.sh:456` | `journal_history_append rollback "manual rollback → $TO_VERSION (re-gate green; window count $NEW_COUNT/$ROLLBACK_CAP_24H)"` — the history row is ALWAYS event `rollback`, whatever the direction |
| `scripts/upgrade/rollback.sh:457-459` | `if [ "$NEW_COUNT" -ge "$ROLLBACK_CAP_24H" ]` → `journal_history_append halt "rollback cap …/24h reached via manual rollback (count=…)"` (:458) + `_warn` (:459) |
| `scripts/upgrade/rollback.sh:466` | final `_log "rollback complete: … window count $NEW_COUNT/$ROLLBACK_CAP_24H"` |

The counter (`lib.sh:4654-4699 journal_count_rollback`) increments first and asks nothing about
direction: `:4667 new_cnt=$((cnt + 1))`; `:4671-4672` writes `{"24h": new_cnt, "window_start": now}`.
The cap constant is `lib.sh:382 ROLLBACK_CAP_24H=3`. The entry-side reader
`lib.sh:4703-4717 journal_rollback_count_24h` is what `promote_entry_check` consults
(`lib.sh:13939-13941`, refusal token `cap`, exit 78) — so three vehicle runs that each moved live
FORWARD armed the very halt that is meant to stop repeated backward recoveries.

### 1.2 Live evidence (read-only)

`/home/nea/agents-ensemble/releases/state.json` (65,454 B, mtime 2026-12-25 20:31):

```
current = v0.32.147   previous = v0.32.145   in_flight = null
rollback_window_count = {"24h": 3, "window_start": "2026-12-25T20:31:28Z"}
cooldown_until = "2026-12-21T06:16:35Z"   (past — NOT armed by the vehicle; see 1.4)
```

Last two history rows of the live journal:

```
2026-12-25T20:31:31Z  rollback  "manual rollback → v0.32.147 (re-gate green; window count 3/3)"
2026-12-25T20:31:31Z  halt      "rollback cap 3/24h reached via manual rollback (count=3) — promotes refused until the window resets"
```

### 1.3 The three forward flips (all in the live `state.json` history)

| # | ts | Row (verbatim) | Displaced | Forward? — evidence |
|---|---|---|---|---|
| 1 | 2026-12-24T17:36:41Z | `rollback "manual rollback → v0.32.142 (re-gate green; window count 1/3)"` | v0.32.139 | YES. The last `commit` row before the hand lane is `promote v0.32.139 committed (gate+soak green; previous=v0.32.131; …)` at 2026-12-23T07:54:27Z (archive `2026-12-24T10:46:15Z.000000.json`). v0.32.140 (`staged` 2026-12-23T23:26:52Z) and v0.32.141 (`staged` 2026-12-24T00:51:49Z) were staged but NEVER flipped — no `commit` / `rollback` / `intent_flip` row names either. |
| 2 | 2026-12-25T16:45:19Z | `rollback "manual rollback → v0.32.145 (re-gate green; window count 2/3)"` | v0.32.142 | YES. v0.32.143 (`staged` 2026-12-24T21:00:10Z) and v0.32.144 (`staged` 2026-12-25T12:25:31Z) were staged and never flipped. |
| 3 | 2026-12-25T20:31:31Z | `rollback "manual rollback → v0.32.147 (re-gate green; window count 3/3)"` | v0.32.145 | YES. v0.32.146 (`staged` 2026-12-25T17:59:34Z) was staged and never flipped. Live `previous=v0.32.145` is the `journal_set_previous` of THIS run (`rollback.sh:439`). |

Each run also left its `handback_is_active_state` + `supervision_boot` rows (e.g. 2026-12-25T20:30:06Z /
20:31:14Z) and a `retention_pin_hold` row (e.g. 2026-12-25T16:45:35Z) — the vehicle's hand-back and
retention phases ran on every flip. The archives hold a fourth vehicle row,
2026-12-01T04:16:47Z `rollback "manual rollback → v0.32.1 (re-gate green; window count 1/3)"`
(archive `2026-12-04T23:31:52Z.000001.json`) — a RECOVERY of the halted v0.32.0 promote (`halt`
2026-12-01T03:15:22Z, `operator_recovery` 03:50:50Z). Note for the shell-vehicle module: that flip was
numerically FORWARD (the hand-back halt path writes no `journal_set_current` — `promote.sh:950-983` — so
journal.current was most likely still the pre-promote v0.31.68 unless the operator's manual recovery rewrote
it) yet a recovery by intent — a pure version-order direction test would label it a `promote`. It is the
one precedent the direction rule should be judged against.

### 1.4 Window semantics (unchanged by the cure)

`lib.sh:4641-4653` (the WINDOW ANCHOR comment) and the code at `:4663-4666`: the window is SLIDING and
anchored at the LAST counted rollback — `window_start` is re-stamped on every counted rollback
(`:4671-4672`), and a new count resets to 0 only when `now − window_start ≥ 86400` (`:4663-4666`).
Consequences on the live journal: the window opened at the v0.32.142 flip (2026-12-24T17:36Z) and was
re-anchored by each later flip; it is now anchored at 2026-12-25T20:31:28Z and EXPIRES at
**2026-12-26T20:31:28Z** absent a new counted rollback (`journal_rollback_count_24h` reads 0 from that
moment, `lib.sh:4711-4714`). `rollback.sh` passes `0` to `journal_count_rollback` (`:440`), so the
cooldown (`lib.sh:4673-4697`, only on `arm_cooldown=1`) is NOT armed by the vehicle; the live
`cooldown_until=2026-12-21T06:16:35Z` is the stale stamp of the v0.32.115 sweep-rollback
(`sweep_rollback` 2026-12-21T06:06:36Z) and is already in the past.

### 1.5 The fix (landed on the integration branch `feature/promote-rollback-accounting` @ `e12cf5e07` — not yet on origin/latest at write time; NOT at base f9552a29c)

The cure keeps the sliding-window semantics byte-for-byte and changes only WHAT counts: a vehicle flip
whose target is ahead of the displaced release is a `promote` row with a provenance block, not a
`rollback` row, and does not touch `rollback_window_count`; the cap rises 3 → 12 on every surface
(section 6). The brief's `lib.sh:105` for `PIPELINE_SCRIPTS_REV` is `lib.sh:108` at base. **Status (2026-12-26):** LANDED on the integration branch
`feature/promote-rollback-accounting` (all five slots merged at `e12cf5e07`; not yet on origin/latest at write time) — shell-vehicle (lib.sh cap 12,
direction-aware vehicle, provenance rows), daemon-python (cap 12 mirrors + the `promote` terminal event), promote-launcher (`promote.sh live
--operator-attested` + launcher cap 12), test-pins (the pins + the p21 drill Phase D/D2), and these docs. Verified read-only at `e12cf5e07`:
`scripts/upgrade/lib.sh:389 ROLLBACK_CAP_24H=12`, `daemon/tools/upgrade_tools.py:209` / `daemon/tools/upgrade_journal.py:159` /
`launcher.sh:87` = 12, `scripts/upgrade/promote.sh:104 --operator-attested` (line numbers at that tip, not at base).

---

## (2) F2 — what `--f2-verified-closed` attests, and why it is OPEN BY DESIGN

### 2.1 The forge lane (precise lines at base)

| Seam | Site (base) | Fact |
|---|---|---|
| `POST /api/jobs` body.source | `daemon/routers/jobs_crud.py:612` (`source=body.source,` into `service.enqueue`) | body.source is passed VERBATIM. The HTTP-boundary gates refuse only reserved prefixes/exact values (`:543-560`) and chat-channel prefixes (`:582-598`); the exact literal `"api"` is NOT refused. The comment block `:512-541` states it: "source omitted → Pydantic default "api" reaches the service (legacy contract preserved)". |
| Pydantic default | `daemon/routers/schemas.py:22` | `source: str = Field(default="api", min_length=1, …)` |
| `POST /api/messages` | `daemon/routers/messages.py:798` (`source="api"` on `manager.enqueue_message_job(...)`; `:792 founding_source="user_api"`), `:423` (`source="api"` label on the supersession probe) | stamps `source="api"` unconditionally |
| User-origin classifier | `daemon/tools/upgrade_journal.py:8842 classify_user_origin` — `:8820 _USER_ORIGIN_EXACT = frozenset({"api"})`, `:8857-8858 if source in _USER_ORIGIN_EXACT: return True, "exact:api"` | an unauthenticated loopback caller is classified USER-ORIGIN |
| Window stamp | `daemon/manager.py:13287` (`self.stamp_user_origin_window(instance_id, message_source, message_id)` at the top of `_process_message_with_tracking`, the single funnel `:13271-13287`; definition `:7023`) | stamps the per-turn window Factor 2 reads |
| Arm-time 3-factor gate | `daemon/tools/upgrade_tools.py:3845-3990+` (the `# ── armed ──` block at `:3845`): Factor 1 `user_confirmed` `:3852-3856`; Factor 2 user-origin window `:3857-3904` (reads `manager._user_origin_windows` `:3859-3861`, expiry fail-closed `:3896-3904`); Factors 1+3 nonce `:3906-3977` (`nonce-mismatch` `:3918`, `nonce-already-used` `:3923`, `nonce-instance-mismatch` `:3935`, `nonce-expired` `:3951`, `nonce-action-mismatch` `:3968`); Factor 3 human message content `:3978+` (MessageQueue row read by message_id) | The brief's `~:1910-1935` is NOT the gate — those lines are the pending-wake arm helper (`:1890-1921`). |

Factor 3 (the nonce echoed in a human message) is the only factor a loopback forger cannot mint from
the API alone without also controlling a chat surface — but Factors 1 and 2 are satisfiable by the
forge lane above, which is exactly the F2 residual the parked decision names.

### 2.2 What a verified arm builds (daemon-side), and what promote.sh enforces

- `daemon/tools/upgrade_journal.py:4929-4944 is_verified_arm` — 5 conjuncts (kind=promote ·
  nonce_consumed · confirmed_by_human · confirmed_source · env=live).
- `daemon/tools/upgrade_journal.py:5016-5031 _verified_arm_extras` — returns
  `["--f2-verified-closed"]` and `{"ENSEMBLE_UPGRADE_LIVE": "1", "F2_VERIFIED_NOTE": "<confirmed_source>:<run_id>"}`.
- `scripts/upgrade/promote.sh:142-144` — live refuses `f2-not-verified` without the flag;
  `:684-685` stamps it on the open txn (`lib.sh:2701 journal_mark_f2_verified`).
- `promote.sh` itself is NONCE-FREE by design (ADR-017): its only mention of a nonce is the comment at
  `:207`; the attestation posture is stated at `upgrade_journal.py:4906-4912` ("the arm ceremony IS the
  F2-equivalent attestation for the TOOL LANE; ADR-017's tool-lane posture is superseded for VERIFIED
  ARMS ONLY").
- The daemon-side scripts floor (arm-time): `upgrade_tools.py:4932 PIPELINE_SCRIPTS_FLOOR_COMMIT =
  "31f2a63b…"` — the same sha as `lib.sh:108 PIPELINE_SCRIPTS_REV`; judged at `:4271-4275` via
  `scripts_dir_provenance_verdict` (`:4997`, ancestry check `:5153-5160`).

### 2.3 Why F2 is OPEN BY DESIGN

`docs/self-upgrade-live-rung-parked-decision.md` — `:3` Date 2026-08-24; `:12` "F2 closure + live-rung
enablement is PARKED as-is"; `:54` the forgery recipe confirmed via `POST /jobs` / `POST /messages`
(its cited lines `jobs_crud.py:275-278` / `messages.py:391` are the 2026-08 numbers — today those are
`:612` / `:798`); `:40-44` the user's direction — a proper OAuth platform with a human-confirmation
gate delivered via web URL, "chat = trigger surface; web = verified-human surface", because "the web-UI
`"api"` origin cannot be distinguished from a localhost forger under the current single-host trust
model"; `:58` "/jobs source trust + the FE origin selector = desired breakage: fixing F2 breaks the
web-UI live confirmation flow — this is the known trade-off"; `:92-94` Options A (minimal, kills web-UI
live confirmation) and C (OAuth + web confirm-gate — the user's preferred end-state).
`CHANGELOG.md:60` (v0.32.143, Ceremony notes (ii)): `promote.sh live` requires `--f2-verified-closed`
"whose precondition (F2 …) is OPEN BY DESIGN … — that attestation must NEVER be fabricated."

### 2.4 Did the scripted promote ever flip here? YES — the project-metadata claim "never completed a flip" is WRONG

Counted from the live `state.json` history (269 rows) merged with ALL 4,720 `journal-history/*.json`
archives (each archive is a JSON list of the dropped rows; 10,824 rows), 11,093 rows total, deduplicated
on `(ts, event, detail)` → 9,169 rows. The scripts-pin worktree and the live install were only read.

| Event | Raw | Distinct | Reading |
|---|---|---|---|
| `commit` ("promote vX committed (gate+soak green; previous=…; verify_elapsed_s=…)") | **29** | **28** | The v0.32.38 row (2026-12-08T01:34:57Z) is archived TWICE — `2026-12-08T13:48:21Z.000008.json` and `.000009.json`, the same rotation batch (`.000009`'s declared range ends at 01:34:57Z — the boundary second was written to both files). One event, two archive copies. |
| `nonce_consumed` ("nonce for run_id=… consumed by message … (kind=upgrade env=live target=…)") | **32** | **32** | every one `kind=upgrade env=live` |
| `promote-start` | 32 | 32 | 31 from `/home/nea/ensemble-src-wt-scripts-pin/scripts/upgrade`; 1 from `/home/nea/ensemble-rel-v0.32.49/scripts/upgrade` (2026-12-11T04:58:13Z) |
| `intent_flip` / `flip_pending_verdict` | 30 / 30 | — | flips that reached the symlink |
| `rollback` (vehicle) | 4 | 4 | 1 recovery (2026-12-01) + the 3 forward flips (1.3) |
| `sweep_rollback` | 1 | — | v0.32.115 (2026-12-21T06:06:36Z) |

Reconciliation: 32 promote-starts − 2 pre-txn `halt` rows (supervision DUAL_FIGHT, exit 78: v0.32.93
2026-12-19T10:35:59Z; v0.32.101 2026-12-19T18:56:23Z) = 30 flips; 30 − 2 post-flip `halt` rows
(v0.32.0 2026-12-01T03:15:22Z → vehicle recovery; v0.32.115 2026-12-21T06:04:20Z → `sweep_rollback`) =
28 commits. Two non-1:1 facts the counts hide: the v0.32.23 nonce (2026-12-05T08:35:00Z) has no
surviving `promote-start`/`intent_flip`/`commit` row — the v0.32.25 commit names `previous=v0.32.23`, so
v0.32.23 DID land; the live dir carries `state.json.pre-trim.20261205T112102Z.bak`, i.e. the journal was
trimmed that day. And the v0.32.49 promote-start ran from the release bundle with no nonce row.

**The scripted promote's `commit` rows run v0.31.68 (2026-11-29T18:01:58Z, archive
`2026-12-04T22:05:03Z.000001.json`) → v0.32.139 (2026-12-23T07:54:27Z, archive
`2026-12-24T10:46:15Z.000000.json`)** — 28 gate+soak-green flips on live via the nonce lane. The
hand-flip lane began with v0.32.142 on 2026-12-24 (no `commit`/`nonce_consumed`/`promote-start` row
exists after v0.32.139). Any project-metadata statement that the scripted promote "never completed a
flip" on this install is false on the journal's own evidence.

---

## (3) GATE MAP — `promote.sh live` (daemon-armed) VS the hand flip `rollback.sh live --to`

### 3.1 What `promote.sh live` applies (base lines)

| # | Gate | Site |
|---|---|---|
| 1 | `resolve_env` + `require_live_guard` (ENSEMBLE_UPGRADE_LIVE=1) + `require_demo_guard` | `promote.sh:128-130` (`lib.sh:1705`) |
| 2 | F2 / operator-attested flag gate — live refuses `f2-not-verified` without `--f2-verified-closed` | `promote.sh:142-144` |
| 3 | Executor self-detach (Darwin only) | `promote.sh:177-188` |
| 4 | Soak-knob input validation (>900 clamp) | `promote.sh:195-199` |
| 5 | Stop-script sibling probe — BEFORE lock/txn | `promote.sh:220-223` (`lib.sh:7514`) |
| 6 | Signal traps → `lock_acquire` (D5) → heartbeat | `promote.sh:234-242` (`lib.sh:4853`) |
| 7 | Live soak >300 s refusal | `promote.sh:252-258` |
| 8 | Mixed-generation watchdog-token check (D6-5) | `promote.sh:274-285` |
| 9 | Budgets: preflight 300 s, ceremony 900 s (`PROMOTE_TOTAL_DEADLINE_S`, `lib.sh:187`), `_enforce_deadline` at every phase boundary | `promote.sh:297`, `:328`, `:366/:853/:873/:905/:993/:1066/:1084/:1137/:1146/:1158` |
| 10 | python3 ≥ 3.7 floor probe; `JOURNAL_READ_STRICT=1` (size-guard refusal) | `promote.sh:348-360` |
| 11 | Staged-dir sanity (`not-staged`) → `journal_init` | `promote.sh:369-377` |
| 12 | `promote-start` row (stamp echo of `lib.sh:108 PIPELINE_SCRIPTS_REV`) → bounded journal read | `promote.sh:380-382` |
| 13 | Adopt-or-refuse stale `in_flight` (`adopt_stale_txn`, incl. the adopt sweep-rollback cap halt `lib.sh:14302-14306`) | `promote.sh:476` (`lib.sh:14031`) |
| 14 | `promote_entry_check` — cap (`lib.sh:13939-13941`), cooldown (`:13944-13947`), quarantine (`:13959+`), in_flight/adopt markers — ENTRY-side (D-FA4.2) | `promote.sh:496` (`lib.sh:13936+`) |
| 15 | `supervision_preflight` (unit classification, DUAL_FIGHT) | `promote.sh:503` (`lib.sh:12186`) |
| 16 | Watchdog probe + watchdog HOLD (timers stopped, restore transient minted first) | `promote.sh:508+`, `:793+` |
| 17 | Plugin staleness · config-compat | `promote.sh:553` (`lib.sh:6158`) · `:561` (`lib.sh:5975`) |
| 18 | Integrity of CURRENT (drift) + TARGET (manifest match) | `promote.sh:592`, `:604` (`lib.sh:6564 integrity_verify`) |
| 19 | `intent_flip` row (the boot-sweep's positive proof) → `journal_open_txn "promote"` (or resume re-stake) | `promote.sh:649-651`, `:660-676` (`lib.sh:2649`) |
| 20 | F2 attestation stamp on the txn · supervision stamp | `promote.sh:684-685` (`lib.sh:2701`) · `:691` |
| 21 | `captured_previous` persist + F6 symlink re-read | `promote.sh:770-786` (`lib.sh:2748`) |
| 22 | `stop_via_stop_script` (SIGTERM-bounded, unit-aware) | `promote.sh:833` (`lib.sh:7523`) |
| 23 | `launcher_swap "$VERSION"` — FATAL on failure | `promote.sh:859-868` (`lib.sh:7670`) |
| 24 | `atomic_flip "$VERSION"` | `promote.sh:889` (`lib.sh:7705`) |
| 25 | `journal_mark_flipped` + `flip_pending_verdict` row | `promote.sh:913`, `:928` |
| 26 | `restart_via_launcher` hand-back + verify block (new pid ≠ pre-stop, port-holder census) | `promote.sh:950`, `:1000-1060` (`lib.sh:9917`) |
| 27 | livez (≤180 s, `lib.sh:159`) → readyz (≤120 s, `:160`) → version verify → ADAPTIVE soak (60 s floor `lib.sh:323` / 120 s cap `:324` / 3 consecutive greens `:325` @ 15 s cadence `:326`; conservative 300 s via `ENSEMBLE_SOAK_CONSERVATIVE=1` `lib.sh:13062`, `SOAK_S_DEFAULT=300` `:308`) — inside the 900 s ceiling | `promote.sh:1075-1076`, `:1085`, `:1139`, `:1150` (`lib.sh:12976/:12977/:12984/:13048`) |
| 28 | Commit: `journal_set_current` → immediacy assertion → pointer-alias assert → `journal_set_previous` → `journal_close_txn` → `commit` row → `retention_evict` | `promote.sh:1198`, `:1213-1221`, `:1225`, `:1226-1227`, `:1238`, `:1241` |
| 29 | Satellites hand-back check | `promote.sh:1287` |
| 30 | Auto-rollback (gate fail): manifest gate on PREVIOUS first (no-previous / quarantined / missing / `rollback_safe`) → stop → `launcher_swap` → `atomic_flip` → restart → short re-gate → quarantine → `set_current` → previous normalization → `journal_count_rollback 1` (count + cooldown) → `rollback` rows → re-gate halt → cap halt → close → retention → exit 1 | `promote.sh:1406-1444`, `:1455`, `:1469-1470`, `:1479`, `:1486-1499`, `:1514-1515`, `:1522-1530`, `:1532`, `:1533/:1558`, `:1537-1543`, `:1548-1555`, `:1557`, `:1561`, `:1563` |
| 31 | The 3-factor nonce — DAEMON-side arm (`upgrade_tools.py:3845-3990+`) builds `--f2-verified-closed` + `ENSEMBLE_UPGRADE_LIVE=1` + `F2_VERIFIED_NOTE` from a confirmed op (`upgrade_journal.py:4929-4944`, `:5016-5031`); arm-time scripts floor `upgrade_tools.py:4271-4275` ↔ `PIPELINE_SCRIPTS_FLOOR_COMMIT :4932` = `lib.sh:108`; argv-syntax check (every flag must have a `case` in promote.sh) `:4230-4252`. `promote.sh` is nonce-free by design (ADR-017, section 2.2). | — |

### 3.2 What the hand flip bypasses

| Bypassed | Evidence (base) |
|---|---|
| No F2 / operator attestation of any kind | `rollback.sh:47-57` argv parser knows `demo`, `live`, `sandbox`, `--to`, `--force`, `-h` only; no `F2_VERIFIED` anywhere in the file |
| No entry cap / cooldown refusal (D-FA4.2) | header `rollback.sh:16-20` ("manual rollback is NOT subject to cooldown/cap entry refusal itself"); `promote_entry_check` is never called |
| No integrity check of CURRENT or TARGET | `integrity_verify` is absent from `rollback.sh` (grep) — the target manifest's `rollback_safe`/`binary_version` are read (`:240`, `:279`) but the release tree is not hashed |
| No scripts-floor check | `PIPELINE_SCRIPTS` is absent from `rollback.sh` (grep); the vehicle runs whatever `lib.sh` sits beside it |
| No soak | short re-gate only (`rollback.sh:410-423`, header `:8`) |
| No intent_flip / flip_pending_verdict / promote-start rows, no `captured_previous` persist (an env-supplied `CAPTURED_PREVIOUS` is merely read, `:88`), no F2 stamp, no watchdog hold | grep |
| No ceremony deadline / `_run_bounded_step` / `_enforce_deadline` | grep — none of the three symbols appears in `rollback.sh` |
| Launcher swap failure is NON-FATAL | `rollback.sh:359` (a `_warn` "launcher swap failed — keeping current launcher" and continue) vs `promote.sh:859-868` (fatal, txn left open) |
| No nonce (by construction — nothing daemon-side is involved) | — |

### 3.3 What the hand flip keeps

| Kept | Site (base) |
|---|---|
| `require_live_guard` (ENSEMBLE_UPGRADE_LIVE=1) + `require_demo_guard` | `rollback.sh:60-62` (`lib.sh:1705`) |
| python3 ≥ 3.7 floor probe | `rollback.sh:74-78` |
| Explicit-target contract (D-P1.3) + target-dir exists + journal drift audit (warn-only) | `rollback.sh:91-196`, `:193-196` |
| Stop-script sibling probe (before lock) | `rollback.sh:206-210` (`lib.sh:7514`) |
| `lock_acquire` + signal traps + heartbeat | `rollback.sh:212-220` |
| `supervision_preflight` (incl. DUAL_FIGHT) | `rollback.sh:226` (`lib.sh:12186`) |
| Manifest `rollback_safe` gate | `rollback.sh:240-246` |
| Quarantine gate — three-state read, `--force` override, UNKNOWN ⇒ halt | `rollback.sh:248-277` |
| Hand-back version fast-fail armed (`PROMOTE_EXPECTED_VERSION` = target `binary_version`) | `rollback.sh:283-292` |
| `journal_open_txn "rollback"` + supervision stamp | `rollback.sh:316`, `:334` |
| `stop_via_stop_script` → `atomic_flip` → `journal_mark_flipped` → `restart_via_launcher` + hand-back verifier | `rollback.sh:345`, `:360`, `:368`, `:382-407` |
| Short re-gate: livez + readyz + version (no soak) | `rollback.sh:410-423` |
| Journal bookkeeping `set_current` / `set_previous` / `close_txn`; re-gate-failure halt | `rollback.sh:438-441`, `:449-455` |
| Retention eviction + lock release | `rollback.sh:464-465` (`lib.sh:13519`) |
| After this commission: the direction-aware event (`promote` vs `rollback`) + provenance block | shell-vehicle module (not at base) |

---

## (4) RECOMMENDED CURE — options and trade-offs

| Option | What it is | Trade-off | Status |
|---|---|---|---|
| (a) **Operator-attested promote mode** | `promote.sh live --operator-attested <ver>` — every promote.sh gate kept (section 3.1 minus the nonce, which is daemon-side), the txn/journal record states "operator-attested, F2 NOT claimed closed" with a provenance block; nothing is fabricated | A NEW argv-only attestation surface on the live lane — an operator (or anything that can run the pin worktree's shell) can flip live without the 3-factor nonce. Strictly SAFER than today's vehicle: it adds the soak, integrity, scripts-floor parity (stamp), entry checks, intent_flip proof, deadlines and bounded steps the vehicle lacks, and it removes the false `rollback` rows | **LANDED on the integration branch `feature/promote-rollback-accounting` @ `e12cf5e07`** (promote-launcher: `promote.sh live --operator-attested` + launcher cap 12; not yet on origin/latest at write time; not at base f9552a29c) |
| (b) **Close F2 for real** | OAuth platform + web confirm-gate (user's direction, parked decision `:40-44`, Option C `:94`) | The parked decision. Breaks the web-UI live confirmation flow until redesigned (`:58`); multi-component (~10 seams, `:61`). After closure the 3-factor nonce lane is honest again and (a) can be retired | NOT implemented — user-owned design task |
| (c) **Keep the vehicle + the accounting fix** | Ship only the direction-aware event / cap 12 / provenance; keep flipping via `rollback.sh live --to` | Live flips keep NO soak, NO integrity check, NO scripts-floor check, NO deadlines (3.2); the journal would at least stop miscounting | The accounting half LANDED on the integration branch `feature/promote-rollback-accounting` @ `e12cf5e07` (shell-vehicle + daemon-python; not yet on origin/latest at write time); the vehicle's gate poverty remains |
| (d) **Re-label or bypass the nonce gate** | Anything that lets a daemon-armed promote mint `--f2-verified-closed` without F2 being closed, or that fabricates the attestation on the manual lane | Violates `CHANGELOG.md:60` ("that attestation must NEVER be fabricated") and the parked decision's premise | NOT implemented — policy call for the Emperor |

**Recommendation: (a) now, (b) as the standing destination, (c) only as the floor.** Rationale: (a) is
the only option that makes the live flip lane *more* gated than it is today without touching the
user-owned F2 design; it makes the journal truthful (a forward flip is a `promote` row that names its
attestation class), and it is reversible — once (b) lands, `--operator-attested` is simply removed.
(c) alone leaves the operator flipping live through a recovery tool that was never designed as a
promotion path. (d) is excluded on the record.

---

## (5) THE `previous` SYMLINK FINDING (defect #9 — DIAGNOSE ONLY, nothing implemented)

### 5.1 Finding

- **No code path creates a filesystem `previous` symlink.** `atomic_flip` (`lib.sh:7705-7760`)
  maintains `$INSTALL_DIR/current` (`:7720 ln -sfn "releases/$ver" "$INSTALL_DIR/current.new.$$"` →
  `:7723 mv`) and the pointer alias `$INSTALL_DIR/releases/current` (`:7738` → `:7744`) ONLY.
  Tree-wide at base: `git grep -n -I -E 'ln +-s[a-z]* .*previous'` (non-test/doc paths) → 0 hits;
  `git grep -n -I -E '(ln +-s|symlink|readlink).*previous'` → 0 hits outside tests/docs/.agents;
  `os.symlink(` in `daemon/`+`scripts/`+`launcher.sh` → only `daemon/satellites/ensure.py:2657`
  (satellites `current`) and `scripts/maintenance/stage_tree_retention.py:419` (stage-tree links) —
  neither names `previous`.
- **`journal.previous` IS maintained** — via `journal_set_previous` (`lib.sh:3560-3562`, the
  `set-previous` splice op) from `rollback.sh:439`, the promote commit `promote.sh:1226`, the 8b
  normalization `promote.sh:1529`, the adopt paths `lib.sh:14157`/`:14285`, and the launcher sweep's
  serving-green commit (`launcher.sh:4499`).
- **Live:** `ls -la /home/nea/agents-ensemble/previous /home/nea/agents-ensemble/releases/previous`
  → both ABSENT (`No such file or directory`), while `state.json previous=v0.32.145` is CORRECT for
  `current=v0.32.147` (it is the displaced release of the 20:31:31Z flip). `releases/current ->
  v0.32.147` exists (the relcur-m1 alias). → A **never-implemented artifact**, not a regression.

### 5.2 Options for M5 (NOT implemented) — and the consumers that must be proven not to break

Candidate: maintain `$INSTALL_DIR/previous -> releases/<journal.previous>` (relative, like `current`)
on every `journal_set_previous` / commit path. Two placements, very different risk:

| Consumer | Site (base) | How it enumerates | Risk if `previous` is INSIDE `releases/` | Risk if at `$INSTALL_DIR/previous` (top level) |
|---|---|---|---|---|
| Retention eviction walk | `lib.sh:13629-13637` | `for d in "$rel"/*/` with `[ -d "$d" ]` (follows symlinks); skips `current` (`:13632`) and `rollback.lock.d*` / `.staging.*` (`:13637`) only | HIGH — counted as a release (`total+1`), no `staged` row ⇒ oldest candidate ⇒ first eviction (`rm -rf` of a link is harmless to the target, but it evicts a protocol artifact and skews keep-N math). Would need a `previous` skip beside `:13632`. | none — walk is scoped to `releases/` |
| `status.sh` release listing | `scripts/upgrade/status.sh:75-76` (`for d in "$REL_DIR"/*/ "$REL_DIR"/.staging.*/` then `[ -d "$d" ]`); labels `rollback.lock.d*` / `.staging.*` at `:78-86` | `-d` follows symlinks | listed as a release `previous rollback_safe=?` (manifest lookup fails) | none |
| `ledger_check.py` / treecheck | `scripts/upgrade/ledger_check.py` (reads `state.json` only — `:6`, `:394`); `scripts/protection/ensemble-treecheck.sh` | journal-content consumers | none expected — PROVE by running the checker against a fixture carrying the link | none expected |
| Daemon release listing | `daemon/tools/upgrade_tools.py:779` `p.is_dir()` (follows symlinks); `_PROTOCOL_ARTIFACTS :213-217` labels only `rollback.lock.d`, `.staging.` | every dir-like entry is a release unless its NAME matches a protocol prefix | `previous` listed as a release with the TARGET's manifest (rollback_safe etc. of the wrong name). Would need a `_PROTOCOL_ARTIFACTS` entry — and that tuple is the "never read as releases" contract | none (scan is `rel_dir.iterdir()`) |
| Daemon rollback-target chain (R-DISK twin) | `daemon/services/rollback_target_chain.py:289` `p.is_dir()` | same | a non-version name `previous` enters the candidate ordering (`excluded` is version-keyed) | none |
| Launcher R-DISK inference | `launcher.sh:3787-3788` (`for d in "$rel"/*/` then `[ -d "$d" ]`) + readable `manifest.json` `:3794-3795` (`_js_rollback_disk_resolve`, def `:3780`); `_js_rollback_target_valid :3553-3561` uses `[ -d "$rel/$ver" ]` | `-d` follows symlinks | `previous` becomes a rollback candidate whose manifest is the target's (staged_at of another release) — a wrong-name rung in the LAST-resort resolver | none |
| Launcher `_path_version_gt` | `launcher.sh:358-365` | **NOT a release-dir scanner** — it compares nvm node version dirs (`…/node/vX.Y.Z`, used by `_path_nvm_bin :448+`). The brief's "release-dir scans launcher.sh:358-461" is a misread; the launcher's release-dir scans are the R-DISK loop above and the `-d "$install_dir/releases/$prev"` probes (`:4756`, `:4809`) | n/a | n/a |
| `atomic_flip` / pointer alias / retention pointer gate | `lib.sh:7720-7744`, `:13559+` | touch `current` only | none | none — but a dangling `previous` (target evicted) must be defined: retention pins `journal.previous` (`lib.sh:13529-13531` warns when its dir is missing), so the link's target is pinned by construction |
| `launcher_swap`, stage.sh `.staging.*` → release rename | `lib.sh:7670`, `stage.sh` | never look at `previous` | none | none |

Diagnosis verdict: the TOP-LEVEL placement (`$INSTALL_DIR/previous -> releases/<ver>`) is the only
low-risk shape; a `releases/previous` entry would be read as a release by at least four scanners
(retention, status.sh, the daemon listing, both R-DISK resolvers) and must not be created without
extending every skip list. Even top-level, the write must be atomic (`ln -sfn` + `mv`, the
`atomic_flip` discipline) and must be removed/null-ed when `journal.previous` is `null` (the
normalization paths `promote.sh:1529`, `lib.sh:14285`), or a stale link would contradict the journal.

---

## (6) CAP SURFACES (exact, at base) + straggler audit

### 6.1 Every cap surface

| Surface | Site (base) | Role |
|---|---|---|
| `ROLLBACK_CAP_24H=3` (THE shell constant) | `scripts/upgrade/lib.sh:382` | entry-side max per 24h window (ADR-005 D2) |
| used — entry refusal (`_refuse cap`) | `lib.sh:13939-13941` (`promote_entry_check`) | exit 78, journal `refusal reason=cap` |
| used — adopt sweep-rollback halt | `lib.sh:14302-14306` | `halt` row + exit 78 when the adopt recovery itself reaches the cap |
| Vehicle count + rows | `scripts/upgrade/rollback.sh:440`, `:456-459`, `:466` | the defect site (section 1) |
| Auto-rollback (8b) count + cap halt + rows | `scripts/upgrade/promote.sh:1532`, `:1548-1555`, `:1558`, `:1560` | counts a real auto-rollback, arms cooldown, halts at cap |
| Launcher sweep cap | `launcher.sh:87 SWEEP_ROLLBACK_CAP_24H=3`; used `:4878-4884`; notify `:4886-4887` (literal "3/24h cap" at `:4887`) | the daemon-side journal sweep's own mirror (launcher.sh never sources lib.sh) |
| Daemon cap (display parity) | `daemon/tools/upgrade_tools.py:209 ROLLBACK_CAP_24H = 3`; display `:864`; refusal `:3738-3742` (`rollback-cap-exceeded`); docstring `:4869` (literal "3/24h") | tool lane preflight + `release_info` |
| Daemon journal mirror | `daemon/tools/upgrade_journal.py:159 ROLLBACK_CAP_24H = 3` ("lib.sh ROLLBACK_CAP_24H") | protocol mirror |

**NOT env-tunable:** every site above is a plain assignment. Verified by grep for any
`${ROLLBACK_CAP…:-…}` / `${SWEEP_ROLLBACK_CAP…:-…}` / `os.environ.get("ROLLBACK_CAP…")` /
`getenv("ROLLBACK_CAP…")` across `scripts/upgrade/*.sh`, `launcher.sh`, `daemon/tools/upgrade_*.py`
→ 0 hits; `git grep -i "rollback_cap" / "rollback-cap" / "rollbacks_24h"` over `daemon/config.py`,
`daemon/services/settings_service.py`, `daemon/routers/settings.py`, `config.yaml` → 0 hits (no
settings/managed key). (Contrast: the adaptive-soak knobs ARE env-overridable, `lib.sh:323-326`.)

### 6.2 Tree-wide straggler audit at base

Command: `git grep -n -I -e '3/24h' -e 'ROLLBACK_CAP' -e 'count=3' -- scripts launcher.sh daemon test tests docs`
→ **240 lines** (daemon 10 · docs 6 · launcher.sh 7 · scripts 17 · test 8 · tests 192).

Semantic hits (`3/24h` or `ROLLBACK_CAP`) — 45 lines, 14 files — by owner:

| Owner | Files (hit count) |
|---|---|
| shell-vehicle | `scripts/upgrade/lib.sh` (6: `:382`, `:4651` comment, `:13940`, `:13941`, `:14302`, `:14303`), `scripts/upgrade/rollback.sh` (5: `:7`, `:456`, `:457`, `:458`, `:466`), `scripts/upgrade/promote.sh` (6: `:34` comment, `:1548`, `:1550`, `:1552`, `:1558`, `:1560`) |
| promote-launcher | `launcher.sh` (7: `:87`, `:127` comment, `:4878`, `:4880`, `:4883`, `:4884`, `:4887`) |
| daemon-python | `daemon/tools/upgrade_tools.py` (6: `:208` comment, `:209`, `:864`, `:3738`, `:3742`, `:4869`), `daemon/tools/upgrade_journal.py` (1: `:159`) |
| test-pins | `tests/test_release_journal.sh` (2: `:12` comment, `:3178`), `test/packs/release_journal_unit_test.sh` (1: `:7`), `test/packs/upgrade_alerting_unit_test.sh` (2: `:247`, `:567`), `test/drills/p21_upgrade_pipeline_drill.sh` (3: `:19`, `:229`, `:230`) |
| docs-diagnosis (me) | `docs/runbooks/upgrade-drills.md` (4: `:331`, `:445`, `:446`, `:529` — edited), `docs/runbooks/promote-handback-serving-green-closer.md` (1: `:84` — edited) |

Comment-only cap literals OUTSIDE the three grep patterns (same owners, listed for completeness):
`scripts/upgrade/lib.sh:4643` ("0-3 form"), `lib.sh:4649` ("capped at 3 regardless"), `launcher.sh:90`
("reaching 3 arms halt").

`count=3`-only hits that are SEMANTIC (cap-related): `docs/runbooks/upgrade-drills.md:437` (edited),
`:447` (**outside my brief's line range — NOT edited**, see section 9), `tests/test_release_journal.sh:1907`
(test-pins; an assertion label "cap boundary: count=3 in-window reads 3").

`count=3` hits OUTSIDE the owner file sets (reported, never edited):

| File | Lines | Nature |
|---|---|---|
| `tests/test_watchdog_watcher.sh` | `:341`, `:358` (fixture journals carrying `"rollback_window_count":{"24h":3 …}` and a fixture `halt` detail "rollback cap 3/24h reached (count=3) — …"), `:349` (`grep -q "rollback cap 3/24h reached"` on the watcher's echo of that fixture) | test-authored input + assertion on the same string — self-consistent; a cap bump does NOT break it, but it is a literal straggler outside the enumerated test-pins set (`tests/test_release_journal.sh`, `test/packs/*`, `test/drills/*`, `tests/unit/**`, `tests/mocks/**`) |
| `tests/benchmarks/fixtures/blueprints/real-matched-set.json` | 1 hit (`3/24h`) inside a blueprint text blob ("manual rollback counts toward 3/24h cap (no cooldown)") | a benchmark fixture — outside the enumerated test-pins set |
| `daemon/config.py:3913`, `daemon/constants.py:942`, `daemon/services/plane_sync_service.py:1414` | `attempt_count=3` backoff prose | NOISE — unrelated to the cap |
| `test/packs/disk_auto_mgmt_seam_probes.sh:253` | `per_tree_count=3` | NOISE |
| the remaining ~185 `tests/**` hits | `retry_count=3`, `denied_count=3`, `*_count=3` fixtures | NOISE (job retry / attestation / memoir etc.) |

---

## (7) OPERATOR FAST-PATH statement (how the fixes reach the live lane)

- **The live flip lane runs from the scripts-pin worktree.** `git -C /home/nea/ensemble-src-wt-scripts-pin
  rev-parse HEAD` → `f9552a29c5d8300e8818a69663c2f7e68883867b` (status clean) — the v0.32.147
  `source_commit`. The live `.env` carries the key `ENSEMBLE_UPGRADE_SCRIPTS_DIR` (presence checked by
  `grep -c`, count 1 — value not printed); every `promote-start` row names
  `scripts=/home/nea/ensemble-src-wt-scripts-pin/scripts/upgrade` and every `restart_audits.*.scripts_dir`
  names the same pin. The live journal shows `stage.sh`'s stage-time `stage-scripts-advance` moving the
  pin at EVERY stage (e.g. 2026-12-25T19:26:09Z `T_old=dac9308ba T_new=f9552a29c… floor=31f2a63b…`).
- **The SHELL fixes (`lib.sh`, `rollback.sh`, `promote.sh`, `launcher.sh`) take effect on the live
  vehicle lane as soon as that worktree is advanced to the integration tip (`feature/promote-rollback-accounting` @ `e12cf5e07` at write time — landed,
  not yet on origin/latest).** That happens automatically at
  the NEXT `stage.sh` (stage-time `stage-scripts-advance`), or the Emperor can advance it by hand:
  `git -C /home/nea/ensemble-src-wt-scripts-pin checkout --detach <merged tip>` — operator-owned; nobody
  in this lane runs it. Until then the vehicle at the pin still runs the base bookkeeping (every flip a
  counted `rollback`).
- **The DAEMON python fixes (cap display N/12, refusal at 12, `promote` event classification) ride the
  next release/promote** — they live in the installed daemon, not in the pin.
- **Scripts-floor interaction (does a hand-advanced pin AHEAD of the installed release trip
  `scripts-pin-drift` on the TOOL lane's arm path? NO):**
  - The arm-time reader is `scripts_dir_provenance_verdict` (`upgrade_tools.py:4271-4275`, def `:4997`).
    On a git dir it judges ONE thing: `git merge-base --is-ancestor <PIPELINE_SCRIPTS_FLOOR_COMMIT>
    HEAD` (`:5153-5155`); rc 0 ⇒ `"arm"` with `floor-ancestor-ok` (`:5156-5160`). A pin AHEAD of the
    floor still contains the floor as an ancestor ⇒ `arm`. The floor is `:4932
    PIPELINE_SCRIPTS_FLOOR_COMMIT = "31f2a63b…"` — it is compared to the pin's HEAD, never to the
    installed release's manifest.
  - The self-advance / `scripts-pin-drift` branch is entered ONLY when the verdict is `refuse` AND the
    dir is explicitly pinned (`:4316-4340`); `scripts_pin_self_advance` (`:5515`) returns
    `not-eligible` as soon as HEAD already contains the floor (`:5546-5551`), and the `drift` status
    (parity against the payload's `scripts_manifest`) is produced only inside the advance (`:5627-5640`, refused as `scripts-pin-drift` at `:4407-4414`),
    which never runs for an at-or-after-floor pin.
  - The manifest's `scripts_pin_commit` is NOT read anywhere in `daemon/` — it is only WRITTEN by
    `stage.sh:1322` (intent record). The self-advance uses `manifest.source_commit` (`:5558-5561`).
    So "ahead of the installed release's `scripts_pin_commit`" is not a gate input at all. (Today the
    point is moot: the live v0.32.147 manifest carries `scripts_pin_commit = source_commit =
    f9552a29c…` = the pin HEAD.)
  - Residual ways an ahead pin can still refuse the arm: a lib.sh whose `PIPELINE_SCRIPTS_REV` does not
    parse (`stamp-absent`, `:5135-5142`) or an unset floor (`floor-unset`, `:5144-5151`) — neither
    applies to a clean checkout of the merged tip; local edits only WARN (`dirty=yes`, `:5131`).
    Also the argv-syntax check (`:4230-4252`) requires every flag the verified arm appends to have a
    `case` in the pin's promote.sh — `--f2-verified-closed` is at `promote.sh:89` and stays.
  - The manual vehicle lane is unaffected entirely: `rollback.sh` never consults the floor (3.2).

---

## (8) RELEASE-NOTE-FRAGMENT

See `RELEASE-NOTE-FRAGMENT.md` beside this file (lift into CHANGELOG at the next cut).

## (9) Runbook pins edited by this module

`docs/runbooks/upgrade-drills.md` `:331`, `:334`, `:437`, `:445`, `:446`, `:529` and
`docs/runbooks/promote-handback-serving-green-closer.md` `:84` — cap literals 3 → 12 only (every other
byte identical). **Reconciled in the revive (2026-12-26):** `:447` → `count≥12` (one token), and the DRILL
PROCEDURE `:326-334` rewritten to the landed drill (`feature/pra-test-pins` @ `7512607e4`, merged at
`e12cf5e07`; line count preserved, so every `:NNN` above still resolves): clear cooldown → pre-seed
`{"24h":11}` → ONE true rollback → the 12th arms the halt → promote 78; Phase D2 re-seed `{"24h":2}` → a
vehicle forward flip → a `promote` row (not counted, no halt) → the next promote is not refused on cap. The
`ENSEMBLE_SUPERVISION=script` daemon-child-shell note is stated as the test-pins lane reported it — the drill
file at `7512607e4` carries no such line (its header documents the soak knob, the token shape, and the FE
build prerequisite only).
