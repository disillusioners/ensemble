# RESULTS: chat-bound instance lifecycle — `/new` supersession fence (scoped tester gate)

Date: 2026-12-14 (runs 07:44–07:5xZ)
Gate shape: **scoped legs only** (disk gate), no A/B mutation matrix, no throwaway trees.

## 0. Evidence base

| Item | Value |
|---|---|
| Worktree | `/home/nea/ensemble-src-wt-chat-bound-instance-lifecycle` |
| HEAD | `503311cea052fe7a9fa6f40924793871928211e9` (merge commit) |
| Parents | `a27331db23bd…` (feature tip, 2026-12-14 07:30:39Z) · `58e9528f44f2…` (origin/latest, 2026-12-14 07:29:09Z) |
| Merge base | `c06dedc20365…` |
| Working tree | CLEAN before and after every leg (`git status --porcelain` empty) |
| Disk | `/` ≈ 8.7 GB free (96.5% used) → whole-tree runs / trees / DBs DEFERRED |
| Interpreter | `/home/nea/ensemble-src/.venv/bin/pytest` (worktree has no `.venv`), `PYTHONPATH=$PWD`, `PYTHONDONTWRITEBYTECODE=1`, `-p no:cacheprovider` |
| Live contact | none. No daemon boot, no live/prod DB, port 8088 untouched. |

**Lane file-set correction (measured).** The lane's own file set is **103 files**, derived by
`git diff --name-only $(git merge-base HEAD^1 HEAD^2) HEAD^1` (equivalently `git diff --name-only HEAD^2 HEAD`
in the merge result: 103 files, subset-verified — 0 files unique to it). The brief's "19 files" is a
production-code subset, not the touched set; `HEAD^1 vs HEAD^2` is 149 files and includes 46
latest-side-only files. No conclusion in this report depends on the 19 figure.

## 1. Leg 1 — lane pack (the gate)

```
cd /home/nea/ensemble-src-wt-chat-bound-instance-lifecycle
timeout 300 bash test/packs/chat_bound_supersession_fence.sh
```

**PASS** — rc 0 · **passed 211 / collected 212 / deselected 1 / failed 0** · 44.13 s.
Deselected node: `tests/unit/test_supersession_model_ddl.py::TestPostgresJsonbRoundTrip::test_the_released_handles_jsonb_round_trips`
(the single `-m postgres` leg; repo addopts `-m "not integration and not postgres and not slow and not conformance"`).
12 files. Warnings: 15 (SQLAlchemy sqlite3 datetime `DeprecationWarning`, pre-existing, non-structural).

### Per-property presence (required list, each verified by node id)

| # | Property | Where | Evidence |
|---|---|---|---|
| a | Per-surface refusal pins + negative controls | `test_supersession_fence.py` | P-1 `TestP1TheTypedRefusal` (5 methods incl. parametrization over 11 surfaces G1/G2/G3/B2/B3/B6/B8/B9/B10/B11/B34) + `TestP1SiteSurfaceWiring` (8 surfaces) + `TestP1TheGatesBehaviourally` (g1/g3 + non-superseded negative control); P-2 `TestP2NegativeControlBaseline` (C1–C10) |
| b | N×`/new` budget | `test_supersession_fence.py` | P-9 `TestP9NegativeControls`: N-1 (notifier compensation + CAS claim shape, 2), N-2 (live-graph-task discriminator, 1), N-3 (claim gate excludes only paused+terminated, 2) |
| c | Roster invisibility | `test_supersession_release.py` | `TestPRosterInvisible::test_a_superseded_instance_renders_in_no_roster` (+ owner-membership retires with room) |
| d | Rolling one-shot + double-deferral fixture | `test_supersession_standing_duty.py` | P-7 `TestP7TheRollingOneShotFixture` (double-deferral lands on schedule row; R13 clears carrier; superseded target not reusable) |
| e | Read-lever pin | `test_supersession_kill_switch.py` | `TestPReadLever`: registry default fail-open; absent/unknown → fail-open; absent lets turn proceed + counts read error; fail-closed refuses with distinct token |

All five PRESENT. No property was absent.

## 2. Leg 2 — 13-file unit set (pack's 12 + census)

```
cd $WT && timeout 300 env <per-variable scrub> ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
  PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD" PYTEST_TIMEOUT=300 \
  /home/nea/ensemble-src/.venv/bin/pytest <13 files> -q -p no:cacheprovider \
  -p no:xdist -p no:randomly --timeout=300 -rfE
```

**PASS** — rc 0 · **passed 231 / collected 231 / deselected 1 / failed 0** · 44.76 s.
Pack's actual 12-file list matched the declared list exactly (order differs); census file is the 13th;
`tests/unit/_supersession_testkit.py` is a helper module, not collected.

Per-file collected counts (sum 231): fence 57 · enumeration 16 · refusal 20 · standing_duty 16 ·
model_ddl 10 (+1 deselected postgres) · record 10 · release 18 · reconcile 12 · new_race 7 ·
healer_isolation 20 · kill_switch 15 · metrics 10 · tools/test_supersession_census 20.

Tracked tree clean afterwards; no session scratch left behind (pre-existing `.pytest-scratch` dirs
carry timestamps outside this run's window).

## 3. Leg 3 — guideline pin suite: **3 reds, inherited**

```
timeout 300 ... pytest tests/unit/test_guideline_absent_config_neutral_pins.py -q -rfE
```

**FAIL (3)** — rc 1 (not 124) · **passed 51 / collected 54 / deselected 0 / failed 3** · 1.29 s pytest.

| Node | Assert site |
|---|---|
| `TestRealRegister::test_all_pins_resolve_green_against_the_real_tree` | `:758` |
| `TestRegisterMutationLegs::test_M4_unperturbed_register_is_green_control` | `:867` |
| `TestRegisterMutationLegs::test_R1_delete_one_pin_reds_then_restore_green` | `:963` |

All three, identical message:

```
daemon/services/ram_guard/guard.py:866 anchor not on that line (expected
'if not self._enabled or not self._admission_gate:'): … guard.py:866 :: if not self._enabled or not self._admission_gate:
```

### Inherited-red proof (inspection only — no base run; disk-deferred)

1. **One pin only.** The register carries exactly one `guard.py` line pin:
   `daemon/services/ram_guard/guard.py:866 :: if not self._enabled or not self._admission_gate:`
   (guideline md line 255 in HEAD^1; line 60 is prose, line 219 is a file-list mention).
2. **Anchor moved, pin did not.** `guard.py:879` now holds `if not self._enabled or not self._admission_gate:`
   — a 13-line shift (866 → 879).
3. **Rot present at BOTH parents by inspection** (zero-disk base leg, `git show`, no extraction):
   - guideline register at HEAD^2 `:253` and HEAD^1 `:255` → both say `guard.py:866`;
   - `guard.py` `_admission_gate` assignment at `:396` and the short-circuit at `:879` **in both parents**.
   ⇒ the three reds are red at base and at feature tip by construction.
4. **Neither file's rot source is the lane.** `guard.py` last touched by `99ac48780`
   (2026-12-13 00:31:47Z, "fix(ram-guard): rework — release-before-flag + structural sweep overlay");
   `git log HEAD^2..HEAD -- daemon/services/ram_guard/guard.py` → EMPTY.
5. **Disclosure — the pin FILE was touched by the lane (additive-only).**
   `git diff HEAD^2 HEAD -- tests/unit/test_guideline_absent_config_neutral_pins.py` bumps
   `EXPECTED_PIN_COUNT`/`MIN_PINS` `43→47`, token assertion `39→43`, comments, and adds guideline rows
   16–17 (the two supersession settings keys). The diff contains **no `866` and no `ram_guard/guard.py`**
   → the rotted pin line is neither removed, renumbered, nor rewritten. So the reds are inherited in
   substance; the brief's literal "pin file unchanged by this lane" premise is false (it was changed,
   additively, for legitimate pin-count reasons). Reported as a premise correction, not a lane defect.
6. **Q:** not quarantined before this gate (`QUARANTINE.md` grep → no match for this file).
   Recorded now as a deterministic pre-existing row (documentary for a non-pack file; the drawer
   must NOT be treated as fixed — the correct cure is a re-pin, §6 F1).

> Note: the leg-3 worker's narrative quoted `36→40 / 32→36`; the authoritative diff is `43→47 / 39→43`
> (adjudication leg, §3b). Qualitative claim (additive pin-count bump) is correct; the counts were misread.

### 3b. Adjudication of the diff-size / pin-file question (read-only)

- Parents confirmed: `HEAD^1=a27331db…` (feature), `HEAD^2=58e9528f…` (latest), merge-base `c06dedc2…`;
  both parents are ancestors of HEAD.
- `HEAD^2..HEAD` = 4 commits; `HEAD^1..HEAD` = 18 commits (the latest merge chain).
- 103-file set ⊂ 149-file symmetric set (0 unique to the 103; 46 latest-only) → **103 is the lane file set**.
- `git status --porcelain` empty after all legs.

## 4. Leg 4 — original symptom, end-to-end (seam level)

**PASS (seam-level)**, with the caveat stated explicitly below.

Harness: ad-hoc `/tmp` script (deleted after) on **in-memory SQLite + StaticPool** — no daemon, no
network, no LLM. Setup through the production seam `SourceRegistry._supersede_chat_binding`
(1 supersession row; predecessor → terminated; binding repointed to successor).

| Assertion | Observed |
|---|---|
| (a) predecessor wake attempt via real `_prepare_enqueued_message` | raises `SupersededTargetRefused`, token `superseded-target-refused` (typed + loud). `message_queue 0→0`, `task 0→0` → **no wake, no turn, no Task claim** |
| (b) successor handles the message | `message_queue 0→1`, `task 0→1`, `ctx.task_id=1`, message id minted |
| (c) refusal surface | `refuse_if_superseded` re-raises the typed token |
| restart durability | covered by the lane's own `test_the_fence_survives_a_daemon_restart` (file-backed engine, same record survives a new engine) |

**Caveat (binding):** this is a **seam-level** proof — real prelude + real SQLite, but **not** a
browser/UI-crossing E2E and **not** a live-daemon run (no dev daemon listening on :8079; :8088 never
touched). It is not reported as a full E2E.

## 5. Leg 5 — PG lane

Scoped leg exists: the single `-m postgres` node (`test_supersession_model_ddl.py::TestPostgresJsonbRoundTrip`),
registered in PACKS.md; the fixture reads `DATABASE_URL → POSTGRES_DSN → POSTGRES_HOST/PORT/USER/PASSWORD/DB`,
creates the table inside a transaction and rolls back — no DB creation, no tree, ~0 disk.
Target verified DEV: `pg_isready` 127.0.0.1:5432 accepting; `current_database()` = `ensemble_dev`.

**RAN / PASS** — rc 0 · **passed 1 / collected 11 / deselected 10 / failed 0** · 1.11 s.

## 6. Findings

**F1 — inherited, not this lane (blocking for any gate that includes the guideline suite).**
`daemon/services/ram_guard/guard.py:866` anchor rot (anchor now at **879**): the guideline register pin
was written 2026-12-12 (`baf1b8116`) and `guard.py` was reworked 2026-12-13 (`99ac48780`) with a
13-line shift. Three nodes in `tests/unit/test_guideline_absent_config_neutral_pins.py` red at both
parents. Cure (separate test-debt commission — do NOT "fix" by deleting the pin): re-pin to
`guard.py:879`, or re-pin to a stable TOKEN instead of a line number (the rot class is exactly what
line pins invite).
Recorded in `QUARANTINE.md` as deterministic pre-existing (documentary for a non-pack file).

**F2 — report-accuracy, no product impact.** Leg 3's narrative misquoted the pin-count delta
(36→40 vs actual 43→47). Corrected above; no test/source impact.

**No lane defect found.** No test or source file was modified; no test was weakened; no quick fix was
applied (none was authorized).

## 7. Deferred by disk (named as blocked, NOT passed)

| Leg | Why deferred | What it would need |
|---|---|---|
| A/B mutation matrix (the 15-row lever matrix in PACKS.md §mutation, re-driven at this HEAD) | throwaway trees / concurrent full trees; ~8.7 GB free is below the safe margin | dedicated tree + ≥ ~20 GB free |
| Base-leg re-run of the lane pack at `a27331db` / `58e9528f` (dual-side FAILED-set diff) | would need a second checkout or `git archive` extraction tree | second checkout ≤ same commit, ~1–2 GB |
| Whole-tree Tier-2 regression (mechanical core-seam list — this lane touches `daemon/services/instance_messaging.py`, `daemon/services/task_processor.py`? verify at next gate) | whole-tree dual-side run; disk + time | ≥ 20 GB free, ≤ 90 min budget |
| Full non-integration suite (Release Gate) | same | same |
| Live-daemon / browser E2E of the symptom | no dev daemon on :8079; booting one costs a tree/DB/LLM budget | dev daemon + dev PG + LLM budget |
| Any e2e requiring a new DB | disk gate forbids DB creation | disposable DB |

## 8. VERDICT

**VERDICT: PASS** — for the scoped leg set actually run.

- Lane pack: 211/212/1/0 PASS; every required property present with node ids.
- 13-file set: 231/231/1/0 PASS; counts match the registered composition.
- PG leg: 1/11/10/0 PASS on dev PG (no DB creation).
- Original symptom: predecessor provably not woken after `/new` (0 queue rows, 0 tasks), successor
  owns the turn, typed loud refusal confirmed — **seam-level**.
- The only reds (3) are one inherited, base-identical stale line pin in `ram_guard/guard.py`
  (866 vs 879), untouched by this lane's code path; the lane's pin-file edit is additive-only and
  renumbers nothing.

**Not a full release gate.** The A/B mutation matrix, base-leg re-run, whole-tree regression and
live-daemon E2E are **deferred by disk**, not passed. If the promote decision requires any of those,
this report does not cover it.
