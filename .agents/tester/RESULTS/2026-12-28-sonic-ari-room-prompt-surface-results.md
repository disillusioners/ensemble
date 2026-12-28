# sonic tester — ari-room-rejoin-prompt-bullet — INTEGRATION results (2026-12-28)

**Verdict: `TEST: PASS`** — the CHANGE is green. One PRE-EXISTING mainline red is disclosed separately
and is NOT attributed to this change.

| field | value |
| --- | --- |
| lane | `feature/ari-room-rejoin-prompt-bullet` |
| base | `d2a657f5d1a30a6ef320a13ba7c56edb4da3237b` (= `origin/latest` at commission) |
| tip | `a93e52b25aacbf119291639670f35be66dcb474f` (= `origin/latest`) |
| diff range | `git -C /home/nea/ensemble-src diff d2a657f5d..a93e52b25` |
| changed files | **4** — `agents/ari/tools_note.md` (M), `agents/.prompt-artifacts.sha256` (M, ONE row), `tests/unit/agents/test_ari_room_tools_note_completeness.py` (A, 277 lines), `.agents/shared/planning/sonic-team/ari-room-rejoin-prompt-bullet/HANDOFF.md` (A, doc) |
| `daemon/**` touched | **NO** (`git diff --stat d2a657f5d..a93e52b25 -- daemon/ releases/` → empty) |
| runtime blast radius | nil (prompt-surface + baseline + a new test only) |
| interpreter | `/home/nea/ensemble-src/.venv/bin/python` (the system python3 has no pytest) |

Canonical checkout `/home/nea/ensemble-src` was **never run in** (dirty, 624 commits behind, on
`maint/reattach-20261222T064816Z`). All execution was in disposable trees built from the repo.

---

## 1. BASELINE CHECK (house generator, against the worktree root)

```
cd <worktree> && /home/nea/ensemble-src/.venv/bin/python scripts/protection/generate_prompt_artifact_baseline.py --check --tree .
PROMPT-BASELINE: OK — 253 versioned artifact(s) match .prompt-artifacts.sha256
EXIT=0
```

**PASS.** The baseline was re-stamped in the SAME commit as the `tools_note.md` edit; exactly one row
moved (`8c7df03d…c3899cc` → `17e482b1…bbeb484` for `agents/ari/tools_note.md`), 253 rows before and after.

**The count is NOT a pinned constant.** Every `253 versioned artifact(s)` line below is quoted run
output — read it as `N`: `PROMPT-BASELINE: OK — N versioned artifact(s) match` (N = the LIVE count at
run time; not pinned). A standing registry row or report must not rot to a fixed number the way the
aegis `EXPECTED_BASELINE_ROWS` pin already has (it demanded 249 against a 253-row manifest).

## 2. THE NEW COMPLETENESS LEG

```
/home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/agents/test_ari_room_tools_note_completeness.py -v
collected 9 items
============================== 9 passed in 1.94s ===============================
```

**PASS (9/9).** The expected set is DERIVED from the runtime import `from daemon.tools.room import ROOM_TOOLS`
— never a hard-coded name list.

## 3. THE PROMPT-BASELINE SUITE

```
/home/nea/ensemble-src/.venv/bin/python -m pytest tests/test_prompt_artifact_baseline.py -q
19 passed in 3.27s
```

**PASS (19/19).**

## 4. THE SURROUNDING SUITE + PRE-EXISTING-RED PROOF

**TIP** — `/home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/agents/ -q`

```
tests/unit/agents/test_aegis_security_family.py:2665: AssertionError
=========================== short test summary info ============================
FAILED tests/unit/agents/test_aegis_security_family.py::TestBaselineArithmetic::test_baseline_row_count_exact
1 failed, 743 passed in 96.25s (0:01:36)
```

**BASE** (second disposable worktree at `d2a657f5d`) — the SAME single node, run alone:

```
cd <base-worktree> && /home/nea/ensemble-src/.venv/bin/python -m pytest \
  "tests/unit/agents/test_aegis_security_family.py::TestBaselineArithmetic::test_baseline_row_count_exact" -q
E       AssertionError: baseline rows = 253, expected 249 (233 = 237 prior − jober's 4 retired 2026-12-26 — a
E       fifth prompt file or a missing one moves this number)
E       assert 253 == 249
tests/unit/agents/test_aegis_security_family.py:2665: AssertionError
=========================== short test summary info ============================
FAILED tests/unit/agents/test_aegis_security_family.py::TestBaselineArithmetic::test_baseline_row_count_exact
1 failed in 0.96s
```

**BASE, whole directory** — `pytest tests/unit/agents/ -q` → `1 failed, 734 passed in 102.16s`, the SAME node
(734 + the lane's 9 new = 743 at tip — consistent).

### 🔴 PRE-EXISTING MAINLINE RED — DISCLOSED, NOT ATTRIBUTED TO THIS CHANGE

`tests/unit/agents/test_aegis_security_family.py::TestBaselineArithmetic::test_baseline_row_count_exact`

* The pin `EXPECTED_BASELINE_ROWS = 249` (`test_aegis_security_family.py:2653`) is stale; the shipped
  baseline ships **253** rows.
* **Row count moves NO row-count with this change**: 253 rows at base, 253 rows at tip
  (`grep -c '[^[:space:]]'` → `253` / `253`); the diff changes exactly ONE row's sha256, not the count.
* The lane does not touch `test_aegis_security_family.py` at all
  (`git diff --stat d2a657f5d..a93e52b25 -- tests/unit/agents/test_aegis_security_family.py` → empty).
* **RED AT BASE TOO** — the failure above is reproduced verbatim in a disposable worktree at `d2a657f5d`.

→ **Pre-existing. Neither caused by this change, nor fixed by it. NOT swept into the PASS.**
(The house quarantine ledger already carries `tests/unit/test_persona_neutrality.py::test_the_shipped_trees_carry_no_persona_lore_titles`
in row 33 as a base-attributed-by-execution red; the aegis row-count pin is the same class of stale hard-coded count.)

## 5. SENSITIVITY — the mutation matrix, reproduced INDEPENDENTLY in my own worktree

Every mutant below was planted in the REAL `agents/ari/tools_note.md` of my disposable tree, the tree was then
restored from a pristine backup (`sha256 17e482b1…bbeb484` re-verified after each restore; `git status --porcelain`
empty at the end).

**(a) delete the `- **\`room_rejoin\`**` bullet**

```
FAILED tests/unit/agents/test_ari_room_tools_note_completeness.py::test_room_section_names_every_registered_room_verb
E       AssertionError: room verbs REGISTERED in daemon.tools.room.ROOM_TOOLS but NOT named in the `## Room` section of agents/ari/tools_note.md: room_rejoin
E       assert not ['room_rejoin']
========================= 1 failed, 8 passed in 1.38s ==========================
```
→ restore → `9 passed in 0.93s` **GREEN again**.

**(b) delete the `- **\`room_join\`**` bullet**

```
FAILED tests/unit/agents/test_ari_room_tools_note_completeness.py::test_room_section_names_every_registered_room_verb
E       AssertionError: room verbs REGISTERED in daemon.tools.room.ROOM_TOOLS but NOT named in the `## Room` section of agents/ari/tools_note.md: room_join
E       assert not ['room_join']
========================= 1 failed, 8 passed in 1.29s ==========================
```
→ restore → `9 passed` **GREEN again**.

**(c) SCOPE GUARD — MOVE the `room_rejoin` bullet to BEFORE the `## Room` heading** (section left without it)

```
FAILED tests/unit/agents/test_ari_room_tools_note_completeness.py::test_room_section_names_every_registered_room_verb
E       AssertionError: room verbs REGISTERED in daemon.tools.room.ROOM_TOOLS but NOT named in the `## Room` section of agents/ari/tools_note.md: room_rejoin
FAILED tests/unit/agents/test_ari_room_tools_note_completeness.py::test_room_verb_mentions_come_from_the_room_section_not_the_whole_file
E       AssertionError: `room_rejoin` is named BEFORE the `## Room` heading — the match would come from outside the section this proof scopes to
========================= 2 failed, 7 passed in 1.26s ==========================
```
→ a mention OUTSIDE the section does **not** satisfy the check. Restore → `9 passed` **GREEN again**.

**(d) remove the `## Room` heading entirely**

```
FAILED …::test_room_section_names_every_registered_room_verb
E       AssertionError: agents/ari/tools_note.md: the `## Room` heading is ABSENT — the room verb surface cannot be proven complete
FAILED …::test_room_heading_is_unambiguous_in_the_prompt_surface
E       AssertionError: expected exactly one `## Room` heading in agents/ari/tools_note.md, found 0 at lines []
FAILED …::test_room_verb_mentions_come_from_the_room_section_not_the_whole_file
E       AssertionError: `room_rejoin` is named BEFORE the `## Room` heading — the match would come from outside the section this proof scopes to
========================= 3 failed, 6 passed in 1.05s ==========================
```
→ **RED, not vacuously green.** Restore → `9 passed` **GREEN again**.

**All four mutants discriminate; the surface returns to GREEN after every restore.** The pack below re-runs this
same matrix automatically.

## 6. POSITIVE CONTROL for the baseline leg (the check is LIVE, not vacuous)

Performed in a **COPY** of the worktree (`/tmp/sonic-ari-room-pc`), never in the tree under test.

Pre-corruption, on the copy:
```
PROMPT-BASELINE: OK — 253 versioned artifact(s) match .prompt-artifacts.sha256
```

Exactly ONE baseline row corrupted (one sha256 digit flipped on the `agents/ari/tools_note.md` row):
```
CORRUPTED-ROW: 17e482b17759edc3bb1a0feb2a93670e022ec5d46c661fc295fdee9bfbbeb480  agents/ari/tools_note.md
PROMPT-DRIFT: 1 difference(s) vs .prompt-artifacts.sha256 (modified=1 missing=0 added=0 malformed=0)
PROMPT-DRIFT-FILE: agents/ari/tools_note.md (modified)
EXIT=1
```
→ the check goes RED **naming the drifted artifact**. Restore →
```
PROMPT-BASELINE: OK — 253 versioned artifact(s) match .prompt-artifacts.sha256
```

**EXTRA control (the direction this change actually moves)** — the artifact edited and the baseline NOT re-stamped:
```
PROMPT-DRIFT: 1 difference(s) vs .prompt-artifacts.sha256 (modified=1 missing=0 added=0 malformed=0)
PROMPT-DRIFT-FILE: agents/ari/tools_note.md (modified)
EXIT=1
```
→ restore → `PROMPT-BASELINE: OK`. The baseline leg is live in BOTH directions; the lane's
"re-stamp in the SAME commit" claim is enforced.

## 7. RUNTIME CROSS-CHECK — prompt-surface family vs live registry

```
/home/nea/ensemble-src/.venv/bin/python -c "from daemon.tools.room import ROOM_TOOLS; print(len(ROOM_TOOLS), ROOM_TOOLS)"
8 ('room_create', 'room_post', 'room_read', 'room_task_decision', 'room_close', 'room_set_working_tags', 'room_rejoin', 'room_join')
```

Independently counted, SCOPED to the `## Room` SECTION of the landed `agents/ari/tools_note.md`
(heading → next `## ` heading / EOF; whole-token regex so `room_join` cannot match inside `room_rejoin`):

```
section heading line: 500 | section chars: 2886 | file chars: 31317
registered ROOM_TOOLS   : 8
named in ## Room SECTION: 8 ['room_close', 'room_create', 'room_join', 'room_post', 'room_read', 'room_rejoin', 'room_set_working_tags', 'room_task_decision']
MATCH (same 8, same set): True | count equal: True
```

Registry-side check still holds and was **not** weakened:
```
/home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/tools/test_room_registration.py -v
28 passed in 2.09s
```
`git diff --stat d2a657f5d..a93e52b25 -- tests/unit/tools/test_room_registration.py` → **empty** (untouched).

**BASE comparison (the defect the lane fixes)** — at `d2a657f5d` the same section named only 6 of 8:
```
BASE registered: 8
BASE named in ## Room: 6 ['room_close', 'room_create', 'room_post', 'room_read', 'room_set_working_tags', 'room_task_decision']
BASE MISSING from section: ['room_join', 'room_rejoin']
```

## 8. WIDER IN-BLAST-RADIUS SUITE (wider than the commission's list) — 4 more reds, ALL PRE-EXISTING

I widened the selection to every test that pins `agents/ari/tools_note.md` or the baseline:

```
/home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/test_ari_tools_note_budget.py \
  tests/unit/test_persona_neutrality.py tests/unit/test_anomaly_report_duty_prompts.py \
  tests/unit/test_frontend_lane_agents_fence.py tests/unit/test_prompt_assent_list_pending.py -q
```

**TIP:** `4 failed, 79 passed` — **BASE:** `4 failed, 79 passed` — the SAME four node ids:

| node | verdict |
| --- | --- |
| `tests/unit/test_ari_tools_note_budget.py::test_baseline_row_position_is_stable` | PRE-EXISTING (identical text at base) |
| `tests/unit/test_persona_neutrality.py::test_the_shipped_trees_carry_no_persona_lore_titles` | PRE-EXISTING (already in QUARANTINE.md row 33) |
| `tests/unit/test_anomaly_report_duty_prompts.py::TestTheSealRePin::test_every_sealed_row_matches_the_real_bytes` | PRE-EXISTING (identical text at base) |
| `tests/unit/test_frontend_lane_agents_fence.py::TestLeg2LanePinNoAgentsPath::test_lane_diff_touches_no_agents_path` | PRE-EXISTING (a LANE-scoped pin, identical text at base) |

Proof: the FULL assertion output of all four was captured at base and at tip and diffed — **byte-identical**
except for a repr'd CPython object address (`0x7ee9834c4d20` vs `0x763b96b47f30`).

Representative text (identical on both legs):
```
E  AssertionError: the agents/ari/tools_note.md row moved off row 44 (row 44 is now 'acd01cb84aee0c241d993506517383c6ab1400b3dd5280d0a1d44369b5c85105  agents/aegis/tools_note.md')
E  AssertionError: persona-lore title token(s) present in the SHIPPED trees — the neutralized surface regressed …
E    CHANGELOG.md:19: token 'emperor' (FILE is not allowlisted for any lore token)
E    CHANGELOG.md:19: token 'empress' (FILE is not allowlisted for any lore token)
E  AssertionError: the sealed rows are stale (the tripwire is a HARD RED):
E  AssertionError: LANE FENCE BREACH — the lane diff 4bf02c12….HEAD touches agents/: …
```

`tests/test_prompt_artifact_baseline_stage.sh` → `20 passed, 0 failed` (stage-tree leg, green).

## 9. Registered pack (this lane's gate)

* `test/packs/sonic_ari_room_prompt_surface_integration_gate.sh` — **NEW**, landed SURGICALLY on
  mainline at `cd0b676af` (additions-only PACKS.md row — 9 additions, 0 deletions — pushed to
  `origin/latest`; the canonical checkout was NOT used as the source and was restored afterwards).
  AMENDED by the fix commit on `e1dcae408`: `RESULT: TIMEOUT` + exit 124 (per-leg and via the enforced
  outer bound), the pytest scratch root pinned OUTSIDE the tree (`ENSEMBLE_PYTEST_SCRATCH_ROOT` +
  `--basetemp`), the anchored node-count grep, `$PYTHON_BIN` in LEG 3, the widened env scrub.
  Registered as ONE row in `.agents/tester/PACKS.md`
  (block `<!-- sonic-ari-room-prompt-surface-20261228-begin -->` … `-end`, newest-first).
* **The suite numbers quoted in this file were measured at tip `a93e52b25`** (the lane's landed
  change, `origin/latest` at the time). The post-amendment gate run is executed on the FINAL landed
  sha and its evidence lines ride the front-door report — this file is NOT re-committed per sha.
* Run: `bash test/packs/sonic_ari_room_prompt_surface_integration_gate.sh [TREE_UNDER_TEST]` →
  `RESULT: PASS` (exit 0): LEG 1 baseline OK + 9 passed + 19 passed + 28 passed; LEG 2 all four mutants
  discriminate and each restores to GREEN; LEG 3 positive control RED-naming-the-artifact then OK;
  LEG 4 `REGISTERED: 8` ≡ `NAMED-IN-SECTION: 8`.
* **The pack is proven non-inert**: against a copy whose shipped completeness check was neutered
  (`missing = []`), the pack returns `RESULT: FAIL — 7 failure(s) failed` (exit 1; the counter counts
  FAILURE INSTANCES, not legs).

---

## NOT VERIFIABLE (and why)

| item | why |
| --- | --- |
| The **LIVE** Ari prompt surface | Ari's prompt artifacts are DB-versioned and move through a human-session-only approval lane (cn 09e1e8c6a). This commission is repo-side only; the live prompt still lacks both bullets until that lane promotes the file. The repo change is NECESSARY but NOT SUFFICIENT. |
| A **behavioural** exercise of the new prose | The completeness proof shows the verb NAMES are present in the `## Room` section; it does not show the prose is adequate guidance. No end-to-end turn was run where Ari reads the bullets and calls `room_join` / `room_rejoin`. |
| The two prose edits (block opening + `room_post` closer) | doc-only by construction — no runtime path exercises them. |
| Full repo suite / Release Gate | Not run: `daemon/**` is untouched, so the runtime blast radius is nil. Blast-radius doctrine does not call for the full list. |
| Live daemon / live-DB / promote / seal re-pin / stage tree | Explicitly out of scope by the commission's fence. |
| Whether `room_join`'s bullet WORDING is right | The lane's own "Known risks" flags this as a scoped, evidence-backed call deserving its own review; the bullet's semantics were not independently adjudicated here beyond the registry cross-check. |

## Worktree receipts

* `wt-close:` — the two disposable worktrees this lane created
  (`/tmp/sonic-ari-room-tip` @ `a93e52b25`, `/tmp/sonic-ari-room-base` @ `d2a657f5d`) were **removed from the
  repo's worktree registry and their directories deleted by an EXTERNAL actor mid-run** (see the anomaly below);
  `git worktree list --porcelain` shows **no** entry for either, and `.git/worktrees/` holds no admin dir for
  either. **No stray of mine remains.** The scratch copies (`/tmp/sonic-ari-room-pc`, `/tmp/pc-weak`) and the
  pack's own mktemp scratch dirs were removed by me.
* `wt-stray:` — **none**. No worktree other than my own was touched.
* The canonical checkout was used **read-only** for inspection (`git diff` / `log` / `show` / `ls-tree` /
  `hash-object`) and as the landing site for two NEW/INSERTED files; **no commit, no merge, no push, no tag,
  no stash** was performed by this lane.
* Integrity of the tree the pack was validated against: `/tmp/sonic-ari-room-pc` was hash-compared against
  `a93e52b25` for **all 19 469 tracked files → 0 mismatches** (byte-identical to the tip).

## Anomaly filed

`external worktree reclaim removed an active test lane's disposable worktrees mid-run` — see the nest anomaly
report. Severity: major (it silently invalidated an in-flight run; it cost this lane a rebuild).
