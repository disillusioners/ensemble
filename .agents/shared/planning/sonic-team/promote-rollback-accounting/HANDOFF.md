# HANDOFF-v2 — promote-rollback-accounting

Commission: Emperor 2026-12-25 (Discord, ~21:0xZ) — "First, fix problem on the rollback count of promote. Also increase rollback limit to 12 per 24h".
Route: STANDARD sonic lane. Base: `origin/latest` @ `f9552a29c`. Integrated branch: `feature/promote-rollback-accounting` (worktree `/home/nea/ensemble-src-wt-promote-rollback-accounting`).
Release state: **MERGED + PUSHED to `origin/latest` — NO release cut, NO tag, NO stage, NO promote, NO flip.** This commission lands code on `origin/latest` only.

## Files touched across modules

Union over the five modules (disjoint by construction; per-module grouping preserved):

- **shell-vehicle** (slot 1, tip `d824715c9`): `scripts/upgrade/lib.sh`, `scripts/upgrade/rollback.sh`, NEW `tests/test_rollback_vehicle_direction.sh`, NEW `test/packs/rollback_vehicle_direction_provenance_unit_test.sh`
- **daemon-python** (slot 2, tip `db0fe483d`): `daemon/tools/upgrade_tools.py`, `daemon/tools/upgrade_journal.py`, NEW `tests/unit/tools/test_rollback_cap_parity.py`
- **promote-launcher** (slot 3, tip `2344c58d7`): `scripts/upgrade/promote.sh`, `launcher.sh`, NEW `tests/test_promote_operator_attested.sh`, NEW `test/packs/promote_operator_attested_unit_test.sh`
- **test-pins** (slot 4, tip `7512607e4`): `tests/test_release_journal.sh`, `test/packs/release_journal_unit_test.sh`, `test/packs/upgrade_alerting_unit_test.sh`, `test/drills/p21_upgrade_pipeline_drill.sh`, `tests/unit/tools/test_upgrade_tools.py`, `tests/unit/tools/test_upgrade_serving_green_closer.py`, `tests/unit/tools/test_journal_defer_kind_nonterminal_pins.py`, `tests/unit/test_watchdog_hold_event_kinds.py`, `tests/unit/services/test_post_restart_arm_notify_sweep.py`, `tests/unit/services/test_executor_reaper_classifier.py`, `tests/mocks/upgrade_tools_live_safety_mock.py`, `.agents/tester/PACKS.md`
- **docs-diagnosis** (slot 5, tip `71966a2b0`): `docs/runbooks/upgrade-drills.md`, `docs/runbooks/promote-handback-serving-green-closer.md`, NEW `.agents/shared/planning/sonic-team/promote-rollback-accounting/DIAGNOSIS.md`, NEW `.agents/shared/planning/sonic-team/promote-rollback-accounting/RELEASE-NOTE-FRAGMENT.md`
- **this handoff**: `.agents/shared/planning/sonic-team/promote-rollback-accounting/HANDOFF.md`

27 files of the commission's own change (`f9552a29c..` the five slots); the final tip additionally carries the 54-file trunk pull (adaptive-team + install-snapshot lanes) that moved during the lane.

## What changed

**A — the rollback VEHICLE is direction-aware.** `rollback.sh` (the only working live flip lane on this host: run from the scripts-pin worktree) used to journal EVERY flip as event `rollback` and COUNT it, so three FORWARD flips (v0.32.142 / v0.32.145 / v0.32.147, 2026-12-24→25) exhausted the 3/24h cap and armed the halt (`promote refused until the window resets`). Now, under the lock and BEFORE the txn, the DISPLACED version is read from the FILESYSTEM (`current` symlink — never a journal field) and the direction classified (`forward` / `backward` / `unknown`; dot-numeric release shape, ≥3 fields, compared with the existing `_rollback_version_cmp`):
- **forward** (target newer) → history event **`promote`** ("forward flip via rollback vehicle → `<ver>` (displaced `<from>`; short re-gate green; NOT the commit ceremony — no soak, no nonce; window count unchanged N/12)"), the rollback window count is READ-ONLY (no `journal_count_rollback`, no cooldown), **no cap halt**, `current`/`previous` updated as before, retention eviction unchanged.
- **backward** (true rollback) → today's path unchanged: event `rollback`, counted, cap halt armed at the cap.
- **unknown** → conservative: the backward path (counted) + a loud `DIRECTION-UNKNOWN` warning and a `direction=unknown` marker in the row.
- **Both** kinds of row now carry a **PROVENANCE block** (21 named keys, every key always present): user, uid, sudo_user/sudo_uid, invocation_id, the systemd unit parsed from `/proc/self/cgroup`, tty/SSH_TTY, the exact argv, the scripts-repo HEAD + dirty flag, the timestamp, direction/target/displaced, the measured binary + launcher sha256 with their manifest receipts and match flags, and the `rollback_safe` receipt. An unavailable field is an explicit `<unavailable: reason>` token; a REQUIRED field (uid/argv/ts) that cannot be captured → refuse loudly (halt row, exit 78) BEFORE any stop or flip. **Fence: only the named fields are captured — the environment is never dumped** (the new suite plants a sentinel and asserts it never appears).
- The splice's additive door refuses a top-level `ts`, so history rows nest the block as `{"provenance": …}` (the txn stamp nests it internally).

**B — the cap is 12 per 24h on EVERY surface** (see the exact list below), and **it is NOT env-tunable**: all four sites are plain assignments with no settings/managed key and no env read (verified by grep). The sliding-window SEMANTICS are unchanged (window anchored at the LAST COUNTED rollback; a window_start ≥86400 s old reads 0) — only the number moved, and only counted rollbacks move the count.

**C — F2**: `--f2-verified-closed` attests that the unauthenticated loopback user-origin forge lane is closed; it is **open by design** (parked decision 2026-08-24; the user's direction is OAuth + a web confirm-gate) and the attestation **must never be fabricated** (CHANGELOG v0.32.143). The scripted promote DID complete flips here (journal `commit` rows v0.31.68 2026-11-29 → v0.32.139 2026-12-23; 28 distinct commit rows, 32 `nonce_consumed`) — the "never completed a flip" claim in the project metadata is wrong. Mechanically and safely: `promote.sh live --operator-attested` — an argv-only operator flag that satisfies the live gate **without claiming F2 closed**, keeps EVERY existing gate (ENSEMBLE_UPGRADE_LIVE=1, entry cap/cooldown/quarantine/in_flight/adopt, integrity, arm-time scripts floor, supervision, stop/swap/flip, livez/readyz/version, soak, auto-rollback, handback), and records the attestation truthfully on the txn (`operator_attested:true`, `f2_verified_closed:false`, `attestation_note:"operator-attested; F2 NOT claimed closed"`) plus the provenance block. The daemon tool lane still passes `--f2-verified-closed` from the 3-factor arm and never `--operator-attested`; passing BOTH is refused (`f2-not-verified`, "pass exactly ONE").

**D — the `previous` symlink**: DIAGNOSED, not implemented (see below).

## What is UNTESTED

- **The operator-attested STAMP path end-to-end**: no fixture promote reaches the stamp site (the fixtures stop at `target-not-staged`), so `promote.sh`'s calls to `_provenance_build` / `journal_mark_operator_attested` are exercised only at unit level (the helper) and by the real-splice nesting leg — NOT by a live promote. No live contact by design.
- **The LIVE lane**: no live flip, no live journal edit. The live window (count 3, `window_start` 2026-12-25T20:31:28Z) is now read against cap 12 and expires 2026-12-26T20:31:28Z absent new counts — asserted by construction, not by a live event.
- **p21 drill Phases F(completion)/G/H** — the drill was stopped after Phase F's first stage to land the commission; **G (mid-flip SIGKILL) and H (cross-writer sweep — the launcher's sweep-rollback, the one path that arms `SWEEP_ROLLBACK_CAP_24H`) were NOT RUN**, so the launcher sweep's cap-12 halt is proven by constant + prose only.
- **The daemon-side WAKE DELIVERY** for a `promote` row (the reader's membership is pinned; the delivery through `upgrade_journal_sweep` is not exercised).
- **Darwin/BSD paths** — this host is Linux/GNU only; the suite's window pins are red here for the pre-existing BSD `date -ju -v` fixture debt.
- **The `previous` symlink** — diagnose-only, not implemented.
- **The p21 drill from a plain shell** (the historical 96/96 reference) — this nest's runs happen inside a daemon exec unit; the sandbox stop path resolves the CALLER's transient unit, so the drill needs `ENSEMBLE_SUPERVISION=script` from a daemon-child shell (its stubs are script-lineage). Verified working in this lane.
- M5's 154 file:line citations were validated by its own validator (0 out-of-range); I spot-verified the cap/line references but did not re-validate all 154.

## Known risks

- **`promote` is terminal** for the promote reconcile and fires a promote-kind wake **run-id-blind** — exactly like `commit`. A `promote` row from an unrelated txn can close a stranger's pending op/wake (accepted by contract; identical exposure to `commit`). `_TERMINAL_EVENTS` grew 10 → 11 with every membership/length pin updated (serving_green_closer, defer pins, watchdog_hold, post_restart sweep, executor_reaper).
- **The direction rule is numeric**: a recovery to a NEWER version (the 2026-12-01 → v0.32.1 precedent) is a forward flip by the Emperor's definition (target newer ⇒ `promote`, not counted). There is no operator lever to force a forward flip to count as a rollback — a policy question, flagged, not decided here.
- `_release_version_shape` needs ≥3 dot-numeric fields: a 2-field version (`v1.2`) classifies `unknown` ⇒ conservatively counted as a rollback (never under-counts).
- Each flip row grows ~1 KB (provenance) ⇒ the journal's 98,304 B budget holds ~12 such rows.
- `journal_fail_loud` exits **1** (not 78) if the provenance capture fails — it fires BEFORE the stop (nothing flipped), but an operator reads rc 1 as "rolled back". It mirrors the existing F2 stamp-site discipline.
- The ambiguity refusal (both attestation flags) is scoped to `TARGET=live`; demo/sandbox keep the no-op.
- `promote` carries **no alert kind** — consistent with `commit` (a forward flip must never page "auto-rollback").
- **PACKS.md "Last run" is `PENDING — measured by the sonic tester on the merged tip`** by design (the sonic tester owns the measured column; the house pattern) — the three new packs are REGISTERED there.
- Pre-existing drill rot found and (test-side) fixed by the drill owner: the soak knob 4 s could never satisfy the adaptive soak's "3 consecutive greens @15 s cadence" (floor 60 s — the knob is a hard CEILING, so the drill's 4 s clamped the floor and every drill promote auto-rolled back); the drill's version tokens were not version-shaped (`vA1` → `captured_previous` refusal → open txn → every later entry "pipeline-busy"). The drill's stage path additionally needs an FE build + the `qa-app` bundle, and the annotated stage token / `--allow-stale-stage` are no-ops in a real tree. **The drill's Phase B/C/E expectations are STALE for an unrelated product change**: the auto-rollback target is now the flip-prep CAPTURED previous (the E4/N-2 fix), not the journal `previous` — not this commission's subject, and not fixed here.
- The shell suite times out on this host at base (900 s) and at the tip (1000 s) in pre-existing slow sections; its window pins are red at base and tip for the BSD-date debt.
- The one base red (`test_promote_shell_change_is_confined_to_the_two_sanctioned_hunks` — a committed-range check already off-list at base) is untouched.
- The `previous`-symlink option (M5) creates a new filesystem artifact in the live install layout; its consumer risk table is in DIAGNOSIS §5 — NOT implemented in this commission (diagnose-only, as briefed).

## How to verify

On the merged tree (per-variable scrub; `env -u POSTGRES_*` is a silent NO-OP — scrub one by one; `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` + `ENSEMBLE_RAM_GUARD=0` from a daemon-child shell; `PYTHONDONTWRITEBYTECODE=1`; `PYTHONPATH=<tree>`; pytest scratch OUTSIDE the tree; prove the import path first):

- Registered packs (`.agents/tester/PACKS.md`, newest-first block `pra-promote-rollback-accounting-20261226`): `rollback_vehicle_direction_provenance_unit_test` (`bash test/packs/rollback_vehicle_direction_provenance_unit_test.sh` — **measured: 123 passed / 0 failed, RESULT: PASS**), `promote_operator_attested_unit_test` (`bash test/packs/promote_operator_attested_unit_test.sh` — **51/0, RESULT: PASS**), `rollback_cap_parity` (`pytest tests/unit/tools/test_rollback_cap_parity.py` — the 4-surface equality + the literal 12), plus the re-scoped `release_journal_unit_test`, `upgrade_alerting_unit_test` (**72/0, RESULT: PASS**) and the p21 drill row.
- `pytest tests/unit/tools/test_rollback_cap_parity.py tests/unit/tools/test_upgrade_tools.py tests/unit/tools/test_upgrade_journal.py tests/unit/tools/test_upgrade_serving_green_closer.py tests/unit/tools/test_journal_defer_kind_nonterminal_pins.py tests/unit/test_watchdog_hold_event_kinds.py tests/unit/services/test_post_restart_arm_notify_sweep.py tests/unit/services/test_executor_reaper_classifier.py` → **1 failed / 573 passed / 1 skipped; the single failure is the BASE red; net-new by node id = 0**.
- `bash tests/test_release_journal.sh` → exit 124 (host timeout, pre-existing) with 6 FAIL labels vs 5 at base: one is the base pin RELABELLED (`count=3` → `count=12`) and one is the NEW `count=11` sibling — both red for the pre-existing BSD `date -ju -v` fixture debt; no base red was fixed, no red is attributable to this commission's code.
- p21 drill (needs an FE build + the `qa-app` bundle in the tree; from a daemon-child shell: `ENSEMBLE_SUPERVISION=script`): **45 PASS / 16 FAIL** — Phase 0 4/4, **Phase A 15/15** (two clean promotes, the 60 s soak green), **Phase D 10/10** (window pre-seeded to 11 → the promote is ADMITTED → one manual rollback to the displaced OLDER version is journaled `rollback` and COUNTED → **count = 12 → `halt`** → the next promote refuses 78 with `HALT-FOR-HUMAN`; i.e. the halt fires at the 12th and NOT at the 3rd), **Phase D2 11/11** (a forward flip through the vehicle exits 0, journals a `promote` row carrying the forward-flip provenance detail, adds NO `rollback` row, **leaves the count at 2**, arms no halt, moves `current`/`previous`/the on-disk pointer, and the following promote is NOT refused on cap); Phase B/C/E red = pre-existing drill rot (stale auto-rollback-target expectation, cascades); Phase F partial (1 stage PASS), G/H not run.
- `bash -n scripts/upgrade/lib.sh scripts/upgrade/rollback.sh scripts/upgrade/promote.sh launcher.sh` → clean. `python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree .` → OK (237 artifacts).
- Live-lane check (operator, later): the next forward flip through the vehicle must journal event `promote` (not `rollback`), leave `rollback_window_count.24h` unchanged, and carry the provenance block; a true rollback must still count and arm the halt at 12.

## Bash-raises used

**none** — no bash raise was consumed. Every long run went to `proc` (background) with its own timeout: the shell suite `timeout 1000`, the p21 drill `timeout 2400`, the pytest sets `timeout 900`/in-suite `--timeout=120`; the tool's default ≤600 s per command was respected on the foreground calls.

## Complexity self-assessment

**MEDIUM** — the band assessed at plan-open (before any dispatch), unchanged by the work: five core files, but every change bounded (two constants ×4 surfaces, one direction branch at a known bookkeeping site, one argv flag, one event classification + its pins); no architectural change; the semantics were specified by the Emperor; the file sets partitioned cleanly (zero merge conflicts across five slots). No handover was raised and no override applies. Two unplanned additions were absorbed as test-side work, not scope growth: the drill's soak knob + version-shaped tokens (the drill owner, test-only) and the M5 doc reconciliation.

## F2 diagnosis + cure options

Full evidence with file:line citations: **`.agents/shared/planning/sonic-team/promote-rollback-accounting/DIAGNOSIS.md`** (9 sections, 154 citations) — what `--f2-verified-closed` attests, why F2 is open by design (and that the attestation must never be fabricated), the 31-gate map of `promote.sh live` vs what the hand flip bypasses/keeps, the live-journal reconciliation (28 distinct commits, 32 nonces — the scripted promote DID flip here), the cure options (a) operator-attested mode — **implemented here**; (b) close F2 for real (OAuth + web confirm-gate; breaks the web-UI live confirmation flow until redesigned); (c) keep the vehicle + the accounting fix (no soak/nonce on live flips); (d) anything re-labelling or bypassing the nonce gate — **NOT implemented, policy call for the Emperor** — and the cap census + the operator fast-path.

## The `previous` symlink finding

Confirmed by grep: **NO code path ever creates a filesystem `previous` symlink** — `atomic_flip` (`scripts/upgrade/lib.sh:7705-7760`) maintains `current` + `releases/current` only; `journal.previous` is a JOURNAL field (`journal_set_previous`; `rollback.sh:439`, promote.sh bookkeeping) and the live `state.json` `previous=v0.32.145` is CORRECT while `/home/nea/agents-ensemble/previous` and `releases/previous` are ABSENT (read-only `ls`). So this is a **never-implemented artifact, not a hand-flip regression**. M5 (diagnose-only, as briefed) records the option — maintain `$INSTALL_DIR/previous -> releases/<journal.previous>` on every `journal_set_previous`/commit path — together with the consumer risk table (retention eviction walk, `status.sh` release listing, `scripts/upgrade/ledger_check.py`, the daemon's `_PROTOCOL_ARTIFACTS`, and the launcher's release-dir scans, where a `previous` symlink inside `releases/` could read as a release). **Not implemented here**: it creates a new live-install artifact whose consumer surface is broader than this urgent window, and the Emperor marked it optional.

## The cap surfaces (exact list — all now 12)

| Surface | Site at base | Role |
|---|---|---|
| `scripts/upgrade/lib.sh` | `:382` → `:389` at tip | entry-side cap (used by the entry refusal and the adopt-sweep halt) + the counting window |
| `scripts/upgrade/rollback.sh` | `:456-459` | the manual-vehicle event + its cap halt |
| `scripts/upgrade/promote.sh` | `:1548-1552` | the auto-rollback's cap halt |
| `launcher.sh` | `:87` (used `:4878-4884`) | the boot-sweep rollback cap (a separate constant, same value) |
| `daemon/tools/upgrade_tools.py` | `:209` (`:864` display, `:3738-3742` refusal, `:4869` docstring) | the tool layer's cap + the `rollback-cap-exceeded` refusal |
| `daemon/tools/upgrade_journal.py` | `:159` | the daemon-side mirror constant |

**NOT env-tunable** on any of the six: plain assignments, no settings/managed key, no env read (grep-verified). The parity test `tests/unit/tools/test_rollback_cap_parity.py` reads the two shell constants and asserts equality with the two python constants AND the literal 12 — RED on drift and RED if the number reverts to 3. The restart anti-flap budget (`system_restart` 3/24h, the cooldown, the min-uptime) and the instance-terminate budget were NOT touched; `COOLDOWN_S` unchanged.

## Operator fast-path statement

The live flip lane runs from the **scripts-pin worktree** (`/home/nea/ensemble-src-wt-scripts-pin`, today at `f9552a29c`, clean; `ENSEMBLE_UPGRADE_SCRIPTS_DIR` names it in the live `.env`). Therefore:
- The **shell fixes** (`lib.sh`, `rollback.sh`, `promote.sh`, `launcher.sh`) take effect on the live lane as soon as that worktree is advanced to the merged tip. `stage.sh`'s stage-time `stage-scripts-advance` does it automatically at the NEXT stage; or the Emperor can advance it by hand (`git -C /home/nea/ensemble-src-wt-scripts-pin checkout --detach <merged tip>` — operator-owned; nobody in this lane ran it).
- The **daemon-side python fixes** (the `N/12` display, the refusal at 12, the `promote` event classification) only ride the next release/promote.
- The scripts-floor interaction: a hand-advanced pin AHEAD does **not** trip `scripts-pin-drift` on the tool lane's arm path — `scripts_dir_provenance_verdict` judges only `git merge-base --is-ancestor <PIPELINE_SCRIPTS_FLOOR_COMMIT> HEAD` (the floor check is ancestor-based), the self-advance/drift branch runs only on a `refuse` verdict, and the manifest's `scripts_pin_commit` is never read in `daemon/`. The manual vehicle lane has no floor check at all.

## Merge + landing ledger

- Merge order (all `--no-ff`, **zero conflicts**): slot 1 `5c9dfa38c` shell-vehicle → slot 2 `ac0b2c33a` daemon-python → slot 3 `a842ae554` promote-launcher → slot 4 `310902670` test-pins → slot 5 `e12cf5e07` docs-diagnosis → slot 5 re-merge `17b6c9def` (the docs reconciliation) → trunk pull `8dd002664`.
- **The ONE hand-resolved conflict**: `.agents/tester/PACKS.md` (both sides added a newest-first registry block). Resolved the house way (`284dfa126`): KEEP BOTH blocks — origin/latest's `install-snapshot-scope-step1` + `adaptive-agents-team` blocks first, then this commission's `promote-rollback-accounting` block; every block byte-identical to its owner (verified by `cmp`); the shared tail untouched. It is a registry doc, not source.
- Bounces to the owning coders (each resolved in its own module branch): **promote-launcher** — the provenance block must be NESTED (`{"provenance": …}`) because the splice refuses a top-level `ts` (a real post-flip failure found at integration; the fix carries a real-splice refusal/landing leg); **test-pins** — the drill's soak knob (4 s → 60 s, with the arithmetic) + the version-shaped drill tokens (a 5th blocker); **docs-diagnosis** — `upgrade-drills.md:447` (`count≥3` → `count≥12`) and the `:326` drill procedure (now the landed drill's pre-seed procedure), plus the DIAGNOSIS status.
- One instance failure: shell-vehicle attempt-1 (`c56d9a60`) wedged on a `bash` tool call with no process and no file change for 38 min (terminated; anomaly `dd39390b`); the replacement (`e1ffd947`) delivered the module.
- Final tip: `8dd002664` (15 commits over `origin/latest`; 27 files of this commission's own change).
- Pushed as `origin feature/promote-rollback-accounting:latest` — **no tag, no stage, no promote, no flip.** The release-cut lane lifts `RELEASE-NOTE-FRAGMENT.md` and re-pins `PIPELINE_SCRIPTS_REV` / `PIPELINE_SCRIPTS_FLOOR_COMMIT` as usual.
