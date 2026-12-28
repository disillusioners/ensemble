# HANDOFF — ari-room-rejoin-prompt-bullet (FROZEN [sonic-handoff-v2])

Commission: add the missing `room_rejoin` bullet to Ari's prompt surface, re-stamp the prompt-artifact
baseline in the SAME commit, and (preferred) add a completeness leg so the class cannot recur.

Base: `d2a657f5d1a30a6ef320a13ba7c56edb4da3237b` (= `origin/latest`; re-verified unmoved immediately
before the push — `git ls-remote origin refs/heads/latest`).
Integration branch: `feature/ari-room-rejoin-prompt-bullet`.
Modules (disjoint file sets, merged `--no-ff` in dependency order):

- **M1 `ari-room-rejoin-modA`** (slot 1) — branch `feature/ari-room-rejoin-modA`, tip
  `0c680dcb223a784a0fcbd4aa694f7e731e010ced`, merge commit `426ff0e52a34dbaeaded5d753cc43cf1a08080f8`.
  Files: `agents/ari/tools_note.md`, `agents/.prompt-artifacts.sha256` (ONE commit carries BOTH).
- **M2 `ari-room-rejoin-modB`** (slot 2) — branch `feature/ari-room-rejoin-modB`, tip
  `0e45d772d1091647feb1dd636d7eea21f4c82c0b`, merge commit `fab9f0b229da448a3c32d8a35f9f8b6eec9f3eb5`.
  Files: `tests/unit/agents/test_ari_room_tools_note_completeness.py` (NEW, 277 lines).

NO release tag, NO stage, NO promote, NO release cut, NO daemon restart, NO version bump, NO
live-DB/daemon change, NO seal re-pin (`tools_note.md` is UNSEALED — only the manifest moved),
NO change to `agents/ari/workflow.md` / `rule.md` / `soul.md`, NO CHANGELOG change, NO room
RUNTIME code change.

## Files touched across modules

Union at the FINAL tip: **3 files** (`git diff --name-only origin/latest..<tip>`), 295 insertions,
5 deletions.

- **M1 `ari-room-rejoin-modA`** (2 files) — `agents/ari/tools_note.md` (21 lines changed: 12 added
  bullets + 5 added prose lines − 4 replaced prose lines) and `agents/.prompt-artifacts.sha256`
  (ONE row changed; 253 rows before and after).
- **M2 `ari-room-rejoin-modB`** (1 file) — `tests/unit/agents/test_ari_room_tools_note_completeness.py`
  (NEW, 277 lines).

Nothing else: `daemon/**`, `agents/ari/workflow.md`, `agents/ari/rule.md`, `agents/ari/soul.md`,
`agents/ari/meta.json`, `agents/.prompt-artifacts.sha256`'s other 252 rows, `releases/**`, `.env`,
`tests/unit/tools/test_room_registration.py` and every other existing room test are UNTOUCHED.

## What changed

1. **Two `room_*` bullets added to the `## Room` block of `agents/ari/tools_note.md`** (the LAST
   `##` section; heading at line 500, block to EOF). The block documented only SIX of the EIGHT
   registered room verbs; `room_rejoin` AND `room_join` were both absent from the WHOLE `agents/`
   tree (`git grep -n "room_join" origin/latest -- agents/` → no hits; same for `room_rejoin`).
   The `room_rejoin` bullet, VERBATIM as commissioned:

   ```text
   - **`room_rejoin`** re-acquires MY OWN lost seat: a `LEFT` row is reactivated
     in place (my room name, read cursor, and role are KEPT); an `active` row
     is a NO-OP (no write, no event). It NEVER grants a seat — with no
     membership row I am refused `not-a-member` (membership is granted at
     spawn). `room_id` is optional (omitted = my system Ari room). Refusals:
     `room-not-found`, `room-closed`, `cross-tree`, `member-cap`, `room-cap`,
     `room-service-unavailable`.
   ```

   The `room_join` bullet (see "Known risks" — scope expansion, with the evidence):

   ```text
   - **`room_join`** REGISTERS me for a channel: the default channel (omit
     `channel`) GRANTS my seat there — the ONE grant path, for a seat I
     never had — while a named channel joins it (or creates it, audited) in
     my tree. The default channel is SILENT (nothing nudges me there): I read
     it with `room_read`, and an `@tag` is what interrupts.
   ```

2. **Two minimum prose edits** (commission correction, "coherence"), each with its one-line reason:

   - Block opening: `` `room_*` is my team-room surface: one predefined Ari Room for the whole fleet, ``
     → `` `room_*` is my team-room surface: the predefined Ari Room for the whole fleet, `` +
     `` plus any named topic channel I join, where I post milestones and reach `` +
     `` teammates by what they are working on. ``
     — REASON: the new `room_join` bullet documents named topic channels that can be joined or
     created, so "one predefined Ari Room for the whole fleet" is no longer true of the surface.
   - `room_post` bullet closer: `The room is the one I joined at spawn.` → `The room is my system Ari
     room unless I name another one I belong to.`
     — REASON: `room_post` takes an OPTIONAL `room_id` (`daemon/tools/room.py` — "Omit to use your
     system Ari room (Ari agents only)"), so a post can target another room the caller belongs to;
     and with the rebuild the default-channel seat may come from the `room_join` grant path rather
     than from spawn.

   NOT edited, deliberately: the Guardrails bullet's "ONE predefined Ari Room, system-provisioned
   under a durable marker — I never create a room to shadow it." — judged TRUE as written (exactly
   one predefined Ari Room exists; the shadow-room / reserved-name fence still holds; a named topic
   channel is a different thing) and NOT directly contradicted by either new bullet. The
   `feature-disabled` token was NOT duplicated into the new bullets — the Guardrails bullet already
   carries it.

3. **Prompt-artifact baseline re-stamped** by the house generator
   (`scripts/protection/generate_prompt_artifact_baseline.py`, venv-free) in the SAME commit as the
   `tools_note.md` edit. `agents/ari/tools_note.md` row:
   `8c7df03dc653f4a0fa39d7003d38351fa676946be37078c1f70c1e1e8c3899cc` →
   `17e482b17759edc3bb1a0feb2a93670e022ec5d46c661fc295fdee9bfbbeb484`. Exactly ONE row changed;
   253 rows before and after; `--check` → `PROMPT-BASELINE: OK — 253 versioned artifact(s) match`.
   No seal re-pin was owed or performed (`tools_note.md` is baseline-only / UNSEALED).

4. **NEW completeness leg** — `tests/unit/agents/test_ari_room_tools_note_completeness.py`
   (277 lines). Asserts that EVERY name in `daemon.tools.room.ROOM_TOOLS` appears in the `## Room`
   SECTION of `agents/ari/tools_note.md` (heading → next `## ` heading / EOF). The expected set is
   DERIVED FROM THE IMPORT at runtime — never hard-coded — so a ninth registered verb lands RED
   until the prompt surface catches up. The repo root is resolved from the test file's own location
   (`pathlib.Path(__file__).resolve().parents[3]`), never a host path. It carries its own synthetic
   mutation matrix (absent heading → RED; empty section → RED; ANY ONE verb dropped → RED naming
   that verb; a verb named only OUTSIDE the section → still RED; complete section → GREEN), so a
   green result means "the surface is complete AND the check can tell a broken surface from a
   working one". It does NOT duplicate the registry-side check, which already exists at
   `tests/unit/tools/test_room_registration.py:183-217` (untouched) and answers a different question.

## What is UNTESTED

- **The LIVE prompt surface is unchanged.** Ari's prompt artifacts are DB-versioned and move through
  a human-session-only approval lane (cn 09e1e8c6a); this commission is the REPO side only. No
  live-DB copy was altered or attempted. Until that lane promotes this file, the LIVE Ari still
  lacks both bullets — the repo change is necessary but not sufficient.
- **No behavioural exercise of the new prose.** The completeness test proves the verb NAMES are
  present in the `## Room` section; it does NOT prove the prose is adequate guidance. No end-to-end
  turn was run where an Ari reads the new bullets and actually calls `room_join` / `room_rejoin`.
- **The two prose edits are doc-only** — no runtime path exercises them, by construction.
- **The full repo test suite was NOT run.** Exercised: `tests/unit/agents/` (743 passed, 1 failed
  — the pre-existing failure below) and `tests/test_prompt_artifact_baseline.py` (19 passed).
  `daemon/**` is untouched, so the runtime blast radius is nil, but the wider suite was not
  exercised end to end.
- **No live-daemon / live-DB / promote verification** — explicitly out of scope (fence).
- **No seal / stage-tree / release-tree verification** — no tag, no stage, no promote by design.

## Known risks

- **SCOPE EXPANSION (deliberate, evidence-backed) — the second bullet.** The commission's Module A
  said "ADD ONE bullet for `room_rejoin`" and named `ROOM_TOOLS` "the canonical SEVEN-name tuple".
  At the base, `ROOM_TOOLS` holds **EIGHT** names (`daemon/tools/room.py:207-216`): `room_join`
  entered in commit `fe9d2dabd` ("feat(ari-room): M3 delivery-tools", the 2026-12-27 Ari-room
  rebuild); the module docstring at `daemon/tools/room.py:3` reads "the `room` category (8 tools)";
  `room.py:183` already documents `room_join` in `CATEGORY_DOC`. The commission's own PREFERRED
  Module B — "assert that EVERY registered `room_*` tool appears in the `## Room` block", sourced
  from `ROOM_TOOLS` — CANNOT pass with one bullet, and a test scoped to a hand-picked subset would
  leave `room_join` unprotected (the class stays live). Adding both bullets is therefore the only
  resolution that keeps the completeness leg honest. A reviewer expecting exactly one bullet should
  read the second as a scoped, evidence-backed call, not a slip. A follow-up lane may still want to
  review the `room_join` bullet's wording on its own merits.
- **PRE-EXISTING FAILURE — NOT caused by this change.**
  `tests/unit/agents/test_aegis_security_family.py::TestBaselineArithmetic::test_baseline_row_count_exact`
  pins `EXPECTED_BASELINE_ROWS` (249) while the shipped baseline has **253** rows. Measured at the
  pristine base: 253 rows; at this tip: 253 rows — my diff moves no row count and does NOT touch
  that file. It is the ONLY failure in `tests/unit/agents/` and a reviewer running the suite will
  see it; it must not be attributed to this change. (Coder filed anomaly `2d6872e4`; the stale
  hard-coded pin is a separate debt.)
- **A stale count propagated through the plan chain.** The commission, the PM adjudication
  (ENSEMBLE-68, "6 of 7 verbs") and the `explore()` knowledge read all carried "seven"; the source
  of truth is eight. Any downstream artifact repeating "seven" is wrong. The `explore()` read
  answered from a stale snapshot (it cited `ROOM_TOOLS` at "line 171" with 7 names); the house
  already carries `explorer-01-stale-canonical-checkout` for that failure mode.
- **The completeness test is PROMPT-SIDE only, by design.** The registry-side completeness check
  already exists (`tests/unit/tools/test_room_registration.py:183-217`) and was deliberately NOT
  duplicated or touched; the two checks answer different questions (registered-vs-registered vs
  registered-vs-prompt-surface).
- **The test's scope probe watches the concrete verb `room_rejoin`** (fenced by an assertion that it
  IS a registered verb) for the "named only outside the section" leg; the EXPECTED SET itself is
  fully import-derived, so a future ninth verb is still covered by the completeness assertion.
- **Module B's tip is RED BY DESIGN** — its live proof is the pre-fix state and turns GREEN only
  once Module A merges. It is GREEN on the integrated tree (9 passed).
- **Merge-order / amend coupling.** Module A's commit was AMENDED (not added to) after the
  commission's coherence correction, so it stays ONE commit carrying BOTH files with the baseline
  stamped against the FINAL content. The integration branch was reset to the base and re-merged
  accordingly; the pre-amend merge commit is unreferenced. Both merges were conflict-free.

## How to verify

Run from the task worktree (`/home/nea/ensemble-src-wt-ari-room-rejoin`) or any checkout at this tip:

```bash
# 1. the baseline is clean and stamped against the FINAL content
python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree .
#    → PROMPT-BASELINE: OK — 253 versioned artifact(s) match .prompt-artifacts.sha256

# 2. the diff touches ONLY the three expected files
git diff --stat origin/latest..HEAD
#    → agents/.prompt-artifacts.sha256 | 2 +-
#      agents/ari/tools_note.md           | 21 ++-
#      tests/unit/agents/test_ari_room_tools_note_completeness.py | 277 +++++++++

# 3. the completeness leg is GREEN on the merged surface
/home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/agents/test_ari_room_tools_note_completeness.py -v
#    → 9 passed

# 4. the block names ALL EIGHT registered verbs, and the tuple really is eight
awk '/^## Room$/{f=1} f' agents/ari/tools_note.md \
  | grep -o '\*\*`room_[a-z_]*`\*\*' | tr -d '*`' | sort -u | wc -l          # → 8
git show origin/latest:daemon/tools/room.py | sed -n '207,216p'             # → the 8-name tuple

# 5. the surrounding suite (1 pre-existing failure — see Known risks)
/home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/agents/ -q
#    → 1 failed, 743 passed
/home/nea/ensemble-src/.venv/bin/python -m pytest tests/test_prompt_artifact_baseline.py -q
#    → 19 passed

# 6. RE-PROVE THE SENSITIVITY (mutation) — drop one verb, watch it go RED, restore
#    edit agents/ari/tools_note.md: delete the `- **\`room_rejoin\`** ...` bullet from the
#    `## Room` block, then:
/home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/agents/test_ari_room_tools_note_completeness.py -v
#    → 1 failed, 8 passed
#    AssertionError: room verbs REGISTERED in daemon.tools.room.ROOM_TOOLS but NOT named in the
#    `## Room` section of agents/ari/tools_note.md: room_rejoin
#    restore the bullet → 9 passed again
```

## Bash-raises used

**none.** No raise was consumed — every command ran under the default ≤600 s ceiling (the longest
was `pytest tests/unit/agents/ -q` at ~96 s). No `proc` background process was needed.

## Complexity self-assessment

**medium** — and the verdict was never softened.

Reasons from the plan (not from the file paths):

1. The commission's family-size premise was WRONG ("canonical SEVEN-name tuple") and had to be
   re-derived from the source at plan-open, then propagated into both module briefs; the same stale
   figure had reached the PM adjudication and the `explore()` read.
2. Module A carries a generator-driven SAME-COMMIT baseline re-stamp (never a hand-edit) and needed a
   SECOND revision cycle — the coherence correction — which had to be AMENDED into the existing
   commit to preserve the commission's "ONE commit carrying BOTH of its files" invariant; that in
   turn required re-doing an unpushed merge, so the integration ordering was rewritten once.
3. Module B carries a genuine cross-module content dependency (its live proof is RED at its own tip
   by design and only turns GREEN after Module A merges) plus a required mutation-sensitivity proof.
4. The scope expansion (two bullets, not one) was a judgment call with a real reviewer-surprise
   cost, made on the evidence rather than on the brief's letter.

Not higher, because: no runtime code changed, no release machinery was involved, no live daemon or
DB was contacted, and the change is three files. Not lower, because of (1)–(4).
Handover was NOT raised — the complexity was assessed as `medium` at plan-open, which routes to
proceed, and no override was involved.
