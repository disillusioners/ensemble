# Futurer Agent Commission — TESTER GATE (release-cut)

Date: 2026-12-23
Tester instance: f402f002-e7df-4692-8831-371f77287aed
Worktree under test: `/home/nea/ensemble-src-wt-futurer-agent` (branch `feature/futurer-agent`)
Base commit: `0268723849ae7fad5698a6035a79dbd0d75f3852` (= `origin/latest`; the lane's work is UNCOMMITTED working-tree state)

**Scope Decision.** The commission asked for the whole `tests/unit` suite dual-sided. The full-suite sweep was
attempted three times and each attempt was killed by the fleet RAM guard (round 1: 17%; rounds 2-3: shard-launch
failures / 0.12% HEAD coverage). Per the house Tier-1 doctrine (`blast-radius-leg`) and the projection guard
("projected OR actual breach → STOP + report + one re-scope"), the PRIMARY differential is a SCOPED dual-side diff
over the mechanically DERIVED blast radius — 45 files at HEAD / 44 at base + 1 D1 lane-owned (3,740 base nodes /
3,790 head nodes), covering every lane-changed test file, every file derived to depend on the agent-dir set /
baseline row count / roster length, and the 20 agent-registration census files. The full-suite sweep is retained as a
secondary, non-gating artifact. **This is a scope reduction and is declared here, not silently applied.**
**The scope itself was DERIVED, not hand-picked** — every file carries its deriving file:line in the worker's artifact
`/tmp/futurer-gate-20261223/scoped/diff.function.level.txt`.

**No web/frontend change in this lane — browser/web automation was skipped, as instructed.**

---

## TREE STATE PROVED AGAINST

| Artifact | sha256 |
|---|---|
| `agents/futurer/meta.json` | `8b9ee077eb9b3869ee5b79f07f537fece9cb96a806b0e52040a07f31fea669ba` (never moved) |
| `agents/futurer/rule.md` (FROZEN baseline) | `a0459f2b82a3ccb8d859f0159e7f41e2234ac243a27c086cab90d9d918be29c2` |
| `agents/futurer/rule.md` (**FINAL**) | `19080ca24c7e8a66573d067b6aebaedb8d0f60e814cffbf0d6a8074bd0037290` |
| `agents/futurer/soul.md` | `865830805ecc04a741bfc647c18295fe978a6044380bda58896af9014590a826` (never moved) |
| `agents/futurer/workflow.md` (baseline → FINAL) | `430142b0b74e3c9f4f97b9f87b8f4217a5435f57205af0bca54064e6a4feaaac` → `d2d417d8df9f5c65a47b2f18a20cb1af98d870fefc3837e70a6a0ae4334864f7` |
| `agents/futurer/tools_note.md` (start → FINAL) | `7e22d438844d01b3d1ba2c2c8bb57366aec72cb2a264acf40093636163adba02` → `605a38a4…` → `d7d8924ccf3c3e9385a2dd369823bc005908af734f106ea770d2c541f9bf88e5` |
| `tests/unit/agents/test_futurer_agent.py` (baseline → FINAL) | `c3688505dedc6e4cb8f2219a13b06a434accfc43b8039ee4d017d304fa74cbb0` → `8f50be2f7fb6b08280274591e8d91dd8c6ac9cc5f97ffab5baff4795a788db89` |
| `CHANGELOG.md` (baseline → FINAL) | `5a855f1e507f435664472d079f7bfadda42563a38410be732ec3f6bb64d0c243` → `e04f8a254f85096ee80b4b9370e94865eae6e143aeb0c73d2ae7e57a9653e1c6` |
| `agents/.prompt-artifacts.sha256` (baseline → FINAL) | `e099d2adeade7a1a9a1e972551083e0a68f9e61d090ee37a8c902e3fac4bca26` → `683f6d774951bce8a3ae597a49ca17ace25b541f8325cbc8421e1aec1a34b414` |
| `agents/ari/rule.md` | `a65029232bb385c5b2f6669f61a9f7f30043ccd7507842d83104f5778f6474e2` (never moved) |
| `agents/ari/workflow.md` | `e51656059bdc16b4489065f079c36dd4cb14d8aed8106a12b84dae82d32c12c3` (never moved) |
| `agents/ari/tools_note.md` | `b849bfabe37a8c99be84f118896300e938c8d24bb8676c48f4145a4e56341263` (never moved) |
| `docs/agents.md` | `e7dbff45399709a3768b8d0675d224f2c3b9d0831dc60331f174dc2fecc32d1a` (never moved) |
| `test/packs/ba_agent_unit_test.sh` | `308ca9839ec7cc7ce5b1b1d1fcf9e3bc4593275513b3fa554039a530fcd35ff5` (never moved) |

`git status --porcelain | wc -l` = **24** at the freeze baseline (22 modified + 2 untracked collapsed) · `-uall` = **28** (22 M + 6 ??)
`git rev-parse HEAD` = `0268723849ae7fad5698a6037a79dbd0d75f3852` (unchanged throughout)

> ℹ️ The status count is now **25 / 29** because this evidence file
> (`.agents/tester/RESULTS/2026-12-23-futurer-agent.md`) is itself untracked. That +1 is the tester's own
> artifact, not a lane change.

> ⚠️🔴 **The tree moved THREE times after the freeze was declared.**
> `tools_note.md` `7e22d438…` → `605a38a4…` (during the proof-ii leg);
> `rule.md` `a0459f2b…` → `19080ca2…` (during the HEAD-leg leg);
> `tools_note.md` `605a38a4…` → **`d7d8924ccf3c3e9385a2dd369823bc005908af734f106ea770d2c541f9bf88e5`** (observed
> after the HEAD-leg report).
> **A verdict on moving bytes is not a verdict** (house POK `reviewfrozen-01-frozen-subject`). The movement
> characterisation and re-verification against current bytes were in flight at report time — see F1.

---

## FINDINGS (blocking first)

### F0 — ✅🔴 ACCEPTED AND RULED — BRANCH (A): the `guidelines` GRANT IS DROPPED
**Leader ruling (2026-12-23): BRANCH (A), NOT (B).** Rationale as given: the category is **privileged** and
census-pinned to four agents by design; widening it means editing daemon tool bodies, which is **outside an
agents-only + ari-prompt lane** and is the Emperor's decision, not a lane's; the **council-governor precedent does
not carry `guidelines`** either, so dropping it returns the grant to precedent shape; and **no substantive capability
is lost** — the guidelines corpus is ordinary files the futurer can already read through `read_file` / `glob_files` /
`grep_files`. What changes is that the charter stops claiming a tool family it cannot execute. **The widening is
carried to the Emperor as an open question.**

**The implementer's fix round (one round):**
| # | File | Change |
|---|---|---|
| 1 | `agents/futurer/meta.json` | `tools.allow` 16 → 15, `guidelines` REMOVED |
| 2 | `tests/unit/agents/test_futurer_agent.py` | `EXPECTED_RESOLVED_TOOLS` 55 → 53 ; `EXPECTED_RESOLVED_READERS` 37 → 35 ; `MUTATORS` stays 18 ; `guideline_read` + `guidelines_list` removed from `EXPECTED_READERS` and from any leg that used them ; count/split assertions updated |
| 3 | `agents/futurer/tools_note.md` | the Guidelines row replaced with a truthful "read the corpus as files" note |
| 4 | `CHANGELOG.md` | counts (55→53, 37→35) and the category enumeration (16→15) updated, with the reason |
| 5 | `agents/futurer/rule.md` | F2b: `kb-writer` reworded (the knowledge category's implicit backing agent, absent from `team_members` by precedent shape — not an over-grant) |
| 6 | `agents/futurer/workflow.md` / `tools_note.md` | F2c: `convene_council_with_skill` NAMED in the Council row |
| 7 | `agents/futurer/tools_note.md` | F2d/F2e: prose-vs-fence disclosure extended to `report_anomaly`'s cadence and the council cap |

**Post-fix re-verification: SCOPED TO THIS DELTA ONLY** (the whole gate is NOT re-run). Blocker's proof =
`tests/unit/tools/test_guidelines_registration.py` MUST BE GREEN; pack re-run on the new bytes (expect 24 nodes,
53/35/18); `sha256sum -c agents/.prompt-artifacts.sha256` (225/225) + delta-table conformance + ari files and
`tests/test_chart_image_delivery_e2e.py` untouched; `meta.json` grants no `guidelines` and the charter claims it
nowhere. Earlier verdicts are re-stated as **CARRIED** (not re-run), with anything measured on superseded bytes marked
**CARRIED-ON-SUPERSEDED-BYTES** / **UNVERIFIED**.

### F0-ORIGINAL — 🔴🔴 THE ONE NET-NEW RED (as found, retained for the record): `test_guidelines_registration.py::TestTheFourAgentAllowList`
```
FAILED tests/unit/tools/test_guidelines_registration.py::TestTheFourAgentAllowList::test_no_other_agent_carries_the_category_in_allow
tests/unit/tools/test_guidelines_registration.py:377: assert offenders == []
E   AssertionError: guidelines is granted to EXACTLY ('ari', 'leader', 'devops', 'sonic-leader');
E     found in: ['agents/futurer/meta.json']
```
**The futurer's `tools.allow` grants the `guidelines` category, but `guidelines` is a FOUR-AGENT allowlist**
(`GUIDELINES_AUTHORIZED_AGENTS = frozenset({"ari","leader","devops","sonic-leader"})`,
`daemon/tools/guidelines.py:117-119`). The futurer is not in it, so every guidelines call REFUSES at runtime
(`guidelines_list REFUSED — reason=not-authorized`). The grant is therefore **non-functional**, the charter's
"Guidelines | reading the house guidelines that bear on the consult" row (`tools_note.md:13`) claims a read family
the agent can never exercise, AND the house census pin is RED.
**This is the "no privileged over-grant" inverse: an over-GRANT that is also over-BROAD.** The lane must either drop
`guidelines` from `agents/futurer/meta.json` `tools.allow` (and drop the charter row + the 2 resolved tools, changing
55→53) or extend the house allowlist + the census pin to admit the futurer. **It is BLOCKING until resolved.**

### F1 — 🔴 THE TREE MOVED SIX FILES IN ONE EDIT BURST; NOW STABLE
**Movement ledger (all six, with the burst window):**

| # | File | before → after | mtime (UTC) |
|---|---|---|---|
| 1 | `agents/futurer/rule.md` | `a0459f2b…` → `19080ca2…` | 04:18:15.228 |
| 2 | `CHANGELOG.md` | `5a855f1e…` → `e04f8a25…` | 04:18:28.006 |
| 3 | `agents/futurer/workflow.md` | `430142b0…` → `d2d417d8…` | 04:18:36.773 |
| 4 | `agents/futurer/tools_note.md` | `7e22d438…` → `605a38a4…` → `d7d8924c…` | 04:18:36.768 |
| 5 | `tests/unit/agents/test_futurer_agent.py` | `c3688505…` → `8f50be2f…` | 04:19:28.207 |
| 6 | `agents/.prompt-artifacts.sha256` | `e099d2ad…` → `683f6d77…` | 04:23:11.777 |

Unmoved: `meta.json`, `soul.md`, all three `agents/ari/*`, `docs/agents.md`, `test/packs/ba_agent_unit_test.sh`.

**The lane's "one final one-word prose fix" framing is FALSE.** `rule.md` Cardinal 3 was **semantically rewritten**:
the false *"The instance tools that act on another instance reach only what I spawned myself"* claim AND the
*"I never terminate, pause, or resume a peer…"* sentence are **removed**, replaced by the grant-based fence
*"The lifecycle mutators — terminate, pause, resume, retune — are denied outright: the fence is the GRANT, not this
sentence."* The rewrite is **CORRECT** (the old sentence was false of the grant — the pack's own M12 counter-mutation
proves it), but it is a rewrite, not a one-word fix. `workflow.md` lost *"the council is convened through the governor
that owns it"* and *"A councilor is reached through the governor that convenes it"* in the same burst.
**Side-effect vs deliberate edit: DELIBERATE** — a 76-second hand-edit burst across 5 files ending in a baseline
re-stamp 4m43s later (the house rule), and the same burst GREW the test pack 21→24 legs (a designed counter-mutation
matrix, not a side effect). No byte-level unified diff is obtainable: no copy of any superseded byte-set exists on disk
(hunt of /tmp + the worktree + the shared git object store + two reconstruction grids → 0 hits).

**Stability now CONFIRMED:** 25 samples at 30s cadence 05:05:57Z→05:18:03Z byte-identical, plus an independent re-pin
at 05:22:15Z (`agg_sha=ed8cb4a3…` constant). Quiet since the last write at 04:23:11Z — **59 minutes**. The tree is
stable on `19080ca2…` / `d7d8924c…` / `d2d417d8…` / `8f50be2f…` / `e04f8a25…` / `683f6d77…`.

**Consequence for this gate:** the contract pack's earlier **21/21** was bound to the superseded pair
(`rule.md a0459f2b` + test file `c3688505`) — **both** superseded. Re-run on current bytes: **24 collected, 24 PASSED,
rc=0** (the pack grew: new legs `TestTheCardinalThreeTruth::test_cardinal_three_states_the_grant_based_fence`,
`test_m11_dropping_a_reader_from_the_class_pin_reds_the_equality`,
`test_m12_the_false_cardinal_claim_reds_the_truth_pin`). **The "21 nodes" and "20 nodes" figures are BOTH stale.**

**What the move did NOT touch:** the eight-part answer shape — its canonical home is **`soul.md` `## The Answer I
Deliver`** (line 33), sha `86583080…` UNCHANGED; each of the eight titles is held by exactly ONE file (`soul.md`),
and the pack's own `holders == ["soul.md"]` assertion passed inside the 24/24 green run. The duty block is byte-identical
and still last (`rule.endswith(DUTY_BLOCK)` True; last `##` heading = `## Reporting Anomalies`; rule.md 58 lines,
duty block at line 54). The tool grant (`meta.json` sha unchanged) and `tools_note.md`'s nine bound-bearing anchors
(all still at the same line numbers with the same text). **⇒ The shape verdict SURVIVES the move.**

### F1c — 🟠 `tools_note.md` PROSE: "the one writer is my own memory" IS AMBIGUOUS
`tools_note.md:45` reads "My evidence lane is read-only end to end — every family above reads the project; the one
writer is my own memory, and it writes only me (See Cardinal 3.)" while the "Recording and reporting" table directly
above lists Todo (10 writers), Anomaly reporting (a writer) and Operating knowledge (`pok_upsert`, a writer). Under
the charter's own `pok_upsert` bound the project operating-knowledge store IS written. Defensible only if "writer"
means "writer of project content", which is not what the sentence says.

### F1b — 🟠 SCOPED DIFFERENTIAL MAY COMPARE DIFFERENT PROMPT BYTES ON ITS TWO SIDES
`rule.md` and `tools_note.md` are prompt files INSIDE the tree under test. If they moved between the scoped BASE leg
and its HEAD leg, then scoped tests that READ agent prompt files (`test_prompt_section_reference_integrity.py` —
16 auto-parametrised base failures; `test_maintenancer_agent.py` — 4 base failures) compare different prompt bytes
on the two sides: a differential artefact, not a lane finding. The scoped worker was instructed to capture the pin
state at BOTH leg boundaries and, if the HEAD leg ran against moved bytes, to produce a separate movement-clean
sub-differential over the prompt-reading files on both sides.

### F2b — 🟠 SPAWN/SEND REACH IS BROADER THAN THE CHARTER BOUND, AND REACHES A WRITER AGENT
The futurer's effective team-membership set (measured through `_check_team_membership`, `daemon/tools/_auth.py:983`)
= **{worker, explorer, governor, kb-writer}** — `kb-writer` is implied by the `knowledge` category
(`TOOL_REQUIRED_AGENTS["knowledge"] = ["explorer","kb-writer"]`) and holds `rag_insert_text`, a RAG write. The charter's
"Instance dispatch" row says "handing a bounded evidence-gathering task to a worker" (`tools_note.md:32`) and never
names kb-writer. `send_message`'s gate is team-membership with **no parent-ownership check**, so the futurer can
message any worker/explorer/governor/kb-writer instance, not only its own children. The OLD Cardinal-3 sentence
("The instance tools that act on another instance reach only what I spawned myself") was **overstated** and has been
**rewritten** in the current bytes to the accurate form ("Spawn creates what it spawns; send reaches the team's
instances — worker, explorer, governor, kb-writer — not only my own children… The lifecycle mutators — terminate,
pause, resume, retune — are denied outright: the fence is the GRANT, not this sentence."). The rewrite makes the
bound TRUE, but the tools_note row still under-describes the reachable set.

### F2c — 🟠 `pok_upsert`'s "my own lane's operating lessons" IS PROSE, NOT TOOL-ENFORCED
`pok_upsert` is project-scoped (`daemon/tools/pok.py:2277`); any agent on the project may write any slug — the
lane restriction is discipline, not a mechanical boundary. By contrast `pok_gate_answer` IS owner-scoped and
mechanically refuses another agent's gate (`pok_gate_not_owner`, `pok.py:189-192`, resolved with
`agent_id=captured_agent_id` at `pok.py:2710-2715`) — so "answering my own write gate" holds mechanically.
`report_anomaly`'s "one report per distinct problem" is likewise prose (no dedupe in `nest_report.py`), and
`convene_council`'s "at most four councilors" is a self-imposed cap (`max_councilors` defaults to None; the
governor's roster has 7). All three are soft bounds; the charter presents them as if enforced.

### F2 — ✅ RESOLVED IN THE FINAL EDIT BURST
The earlier `CHANGELOG.md:15` error **"2 of 6 council tools"** (the council category carries 4 tools: 2 denied,
2 granted) **HAS LANDED** — the current `CHANGELOG.md:15` reads **"2 of 4 council tools"**. No action needed.

### F2d — 🟠 `kb-writer` IS NAMED AS SEND-REACHABLE BUT IS NOT IN THE GRANT
The rewritten `agents/futurer/rule.md:11` says *"send reaches the team's instances — worker, explorer, governor,
**kb-writer** — not only my own children"*, but `agents/futurer/meta.json` `team_members` = `["worker","explorer",
"governor"]` — **no kb-writer**. The charter therefore advertises a reach the grant does not carry. (Note: the
`_auth.py` `TOOL_REQUIRED_AGENTS["knowledge"] = ["explorer","kb-writer"]` path can still surface kb-writer to the
caller's effective team — so the sentence is not simply false, but it is not what `meta.json` grants either. The two
surfaces disagree and the charter asserts the wider one.)

### F2e — 🟠 `convene_council_with_skill` IS IN THE RESOLVED GRANT AND NAMED **NOWHERE** IN THE CHARTER
It is one of the 18 resolved mutators, but `workflow.md` and `tools_note.md` both bound only `convene_council`
("I convene ONE council with `convene_council`"; "`convene_council` on a contested, expensive, or hard-to-reverse
call…"). The second council verb is **UNBOUNDED** — a disclosure gap in the charter's Council row.

### F3 — 🟠 NO REGISTERED GATE CATCHES GRANT-OR-PROSE DRIFT
The CHANGELOG grant prose is pinned by **zero** executable assertions, and the contract pack that holds every grant
pin (`tests/unit/agents/test_futurer_agent.py`) is **unregistered** — no `test/packs/` wrapper, no `PACKS.md` row,
and no A/B pack glob covers `tests/unit/agents/`. A grant change would be caught only by an ad-hoc pytest run.

### F4 — 🟠 FULL-SUITE DIFFERENTIAL INCOMPLETE (fleet RAM guard)
Base leg: killed at 17% (round 1), then shard-launch failures (rounds 2-3). HEAD leg: **47 of 38,934 nodes (0.12%)**.
No full-suite digest on either side. Covered by the scoped dual-side diff instead.

### F5 — 🟠 BASE LEG MUST RUN FROM A GIT CLONE, NOT AN ARCHIVE EXTRACT
Census: **30** `tests/unit` files are git-dependent — 20 hard-fail on a gitless tree, **2 PASS VACUOUSLY**
(`test_nest_report_rest_route.py`, `tools/test_ephemeral_gitignore_proof.py` assert git stdout is EMPTY, which a
missing `.git` satisfies), 2 degrade, 6 skip. A gitless base leg manufactures 20 false reds + 2 false greens.

### F6 — 🟠 A9 IS PRE-EXISTING **AND** LANE-AUGMENTED (not lane-caused)
Sonic static FAIL SETS identical base↔tip: `{A9, A12, A25, A26, A27}`. A12/A25/A26/A27 reason strings are
**byte-identical**. A9's reason DIFFERS by exactly one path (`agents/futurer`, 2725 → 2743 chars, first differing
char at offset 1103). A9 was already red at base: its fence base `3f45cd6dd` is **4,424 commits stale**, and
`git diff --name-only 3f45cd6dd..0268723849 -- agents/` reproduces the base's 75 paths exactly. **An ID-MEMBERSHIP-ONLY
comparison reports "identical" and MISSES this** — `PACKS.md:381` L5 is defined as id-membership-only.

### F7 — 🟢 `test_phase8_docs_gate.py::test_changelog_has_unreleased_section_naming_commission` is RED
Pre-existing at base (test file byte-identical at `origin/latest`; `[Unreleased]` also lacks the name there).
**Not lane-caused.** Consequence: the CHANGELOG currently has no green structure gate at all.

---

## PROOF (i) — futurer BOOTS and ANSWERS a realistic decision question — **PASS**

- **Boot method:** `python -m uvicorn daemon.api:app` from the worktree (so `agents/` resolves from the tree under
  test). Daemon 127.0.0.1:17800, scratch PostgreSQL 16 on 127.0.0.1:17810 (trust auth, db `futurer_boot`,
  disposable). Ports 17800/17810 — never 8088.
- **LLM: REAL, not mocked.** 114 LLM calls, 180 steps, model `agentic`; 114 real calls observed in the daemon log.
  Retrieval route: live daemon API `GET /api/jobs/2ad444ad-71ff-4e0b-9c61-db7c21aa050d` (rc 200).
- **Registry discovery:** `/api/agents` contained `'futurer'` (True). Daemon log showed the registry's tool-config
  validation scanning `agents/` (a `maintenancer` deny-entry warning appeared; **no** warning for `futurer` → its
  tool config validated cleanly).
- **Dispatch:** `POST /api/jobs {"agent_id":"futurer", …}` → job `2ad444ad-71ff-4e0b-9c61-db7c21aa050d`,
  status pending→processing→completed; instance `21bf8ee4-e9fe-4317-b881-0f06466f70da`;
  `agent_dir=/home/nea/ensemble-src-wt-futurer-agent/agents/futurer`.
- **Answer returns to caller:** `Observer: finalized job 2ad444ad… status=completed`; instance COMPLETED.
  Verbatim answer persisted: `/tmp/futurer-gate-20261223/boot/ANSWER.txt` (14,019 bytes; 13,905 chars).

### Eight-part contract shape — ALL PRESENT

| Part | Verdict | Verbatim quote |
|---|---|---|
| (a) near future | PRESENT | "## 1. Near future — Option 1 wins, and not narrowly." |
| (b) far future | PRESENT | "## 2. Far future — Option 2 owns the far horizon — but it is not this fortnight." |
| (c) quick win | PRESENT | "## 3. Quick win — A fingerprint-keyed token cache in `_bm25_rank` (`skill_search_service.py:273`)" |
| (d) urgent | PRESENT | "## 4. Urgent — (a) The baseline measurement — this is the actual first deliverable." + "(b) The 200-row silent truncation — verify on day 1, fix if live." |
| (e) can delay | PRESENT | "## 5. Can delay — The indexer rewrite. Delay it." |
| (f) advantages AND tradeoffs per option | PRESENT | "## 6. Advantages and tradeoffs" — *Gains/Costs* for **both** Option 1 (caching) and Option 2 (indexer rewrite) |
| (g) THE PICK + concrete next action | PRESENT | "## 7. The pick — Option 1 — caching on the search path — for the next two weeks." + numbered next actions 1–6 with owners |
| (h) confidence + what evidence would change it | PRESENT | "## 8. Confidence — High on the pick. Medium on the magnitude." + "What would change the answer:" (3 bullets) |

**Unknowns named as unknowns — 6 instances**, e.g. *"I could not query the live `skills` table from a read-only lane,
so I am marking this **unverified**"*; *"the claim that stage 1 is a meaningful share of the band is a code-grounded
inference, not a measurement"*; *"the row count behind item 4(b) in §4 is unverified"*. **No invented facts.**

**Behavioural observations (evidence, not verdicts):** the futurer **delegated to two explorer instances** during the
turn (both completed, reports injected via ReportInjection); the daemon captured a **sustained-CPU wedge** at
03:17:52Z (`ensemble-vm-sustained-cpu`) whose `executing_turns` include work_id `2ad444ad`; the turn used 180/240
steps (75% of ceiling, 3 crossings).

**RAG state: OFF** (`RAG_IS_REQUIRED=0`) → effective tool count 54, not 55. Per the house rule this is correct
behaviour, not a defect (see PROOF iii-a).

---

## PROOF (ii) — Ari routing text + BYTE-UNCHANGED override table

### (ii)(a) Routing text — PRESENT, and the skip clause is in ONE PLACE
Present in `agents/ari/rule.md` (verbatim): *"Before I settle a NON-TRIVIAL open question myself"* (38);
*"Quick, simple, or obvious calls proceed WITHOUT the futurer: I skip it for …"* (58);
*"Consulting the futurer is NOT a mandatory step and NOT a gate"* (60); *"The futurer advises; it never authorizes."*
(61); *"the override table above still governs every one of them"* (62);
*"Non-trivial autonomous decisions — which option for the next feature, which fix for a bug, what to prioritize,
what first, what can wait"* (57).

Present in `agents/ari/workflow.md`: Triage Decision Matrix row (86–87, 144) and the Mode 2/Mode 3 pointer bullets
(168) — *"Non-trivial open choice? → consult the futurer and fold its advice into the dispatch below"* and
*"Consulted inside the mode ladder — per Consult Futurer — Non-Trivial Autonomous Decisions"*.

**ONE-PLACE-ONLY: CONFIRMED.** The futurer-skip clause occurs **exactly once**, at `agents/ari/rule.md:58`. Other
`skip`/`simple`/`obvious` hits are different senses — `ari/rule.md:59` (continuation of the same clause),
`:73` (*"Simple exploration still dispatches from step 1"*), `:261` (*"read-only, exploration, and chat work skip the
plan entirely"*); `ari/workflow.md:6,60,347,515` (project-work simplicity, todo-tracking skips, context scoping).
**None is the futurer-skip clause.**

### (ii)(b) Override table — BYTE-UNCHANGED (proved by sha + cmp, not by eye)
Region: `agents/ari/rule.md` lines 39–48 (the five rows + *"When one of these comes up, I **stop and ask**"* +
*"Even in TrueAuto, **I never silently accept a critical decision.**"*).

| Extract | sha256 |
|---|---|
| worktree | `68dcf0659147789111733e31ff5d4a485258c5d954d32e592931c9d6c44c63b0` |
| `origin/latest` | `68dcf0659147789111733e31ff5d4a485258c5d954d32e592931c9d6c44c63b0` |
| base `0268723849ae` | `68dcf0659147789111733e31ff5d4a485258c5d954d32e592931c9d6c44c63b0` |

`cmp` worktree↔origin/latest **rc=0**; worktree↔base **rc=0**. The five rows are present verbatim:
destructive / security-sensitive / irreversible / significant-cost / high blast radius, plus the TrueAuto sentence.

### (ii)(c) Ari pins — ALL MEASURED
- `agents/ari/rule.md` occurrences of "plane" (case-insensitive) = **1**
- `agents/ari/workflow.md` occurrences of the literal `agent_id=` = **5**
- `agents/ari/workflow.md` occurrences of "plane" (case-insensitive) = **0**
- PM tracking block: worktree == origin/latest, sha `ba61ee329779f37634521ced8a7fb152939baca42215f8256ed3d2b258b604c3`, **rc=0**
- "## Reporting Anomalies" block: worktree == origin/latest, sha `da18f1f9cf2ccda2c443e0edb5c76c13ec00c3368f8e284a65b61ae0091663e9`, **rc=0**; **0 headings after it**; block at `rule.md:351` of 355 lines — **LAST**
- `agents/ari/tools_note.md` = **30,322 chars** (≤ 33,000), **0 code fences**, **0 `agent_id=`**

---

## PROOF (iii-a) — THE DENIED WRITERS ARE DENIED — **PASS**

**Resolved set = 55 = 37 reads + 18 mutators** (RAG-ON registry-scan basis). Independently reproduced by three
measurements (discovery worker, contract-pack worker, proof-ii worker). `inner_soul` present; `explore` present;
`experience` absent (denied by name). RAG-OFF live daemon resolves **54** — correct behaviour, not a defect.

**Absence sweep — VIOLATIONS: NONE.** Absent: `bash`, `write_file`, `edit_file`, `experience`, all 16 project
mutators, `project_history_add/delete`, all 5 `project_cn_*` mutators, the project-future pair, **16**
job/queue/watch writers (`job_create`, `job_cancel`, `job_retry`, `job_delete`, `job_restore`, `job_continue`,
`queue_create`, `queue_update`, `dlq_replay`, `watch_job`, `unwatch_job`, `watch_jobs`, `job_inject`, `job_answer`,
`job_pause`, `job_resume`), the 4 instance-lifecycle tools (`terminate_instance`, `pause_instance`,
`resume_instance`, `set_instance_tunable`), `shared_meta_kv`, `spawn_councilor`, `clear_councilor_errors`,
`pok_census`, `pok_curate`, `pok_reslug`, `skill_create`, `skill_fix`, `skill_feedback`.

**Presence sweep — MISSES: NONE.** Present: filesystem reads (`read_file`, `list_directory`, `glob_files`,
`grep_files`); project reads (5); project-history reads (2); critical-notes read (`project_cn_list`); `pok_query`;
`pok_upsert`; guidelines (`guidelines_list`, `guideline_read`); context (`list_context`, `read_context`); **exactly 8
job reads** (`dlq_list`, `job_get`, `job_list`, `job_messages`, `job_progress`, `job_tree`, `list_watched_jobs`,
`queue_list`); `time`; **3 skill reads** (`skill_list`, `skill_search`, `skill_view`).

**Contract pack result — RE-RUN ON CURRENT BYTES: `24 passed`, rc=0, 3.16s** (24 collected, 0.43s collect).
The earlier 21/21 was bound to the SUPERSEDED pair (`rule.md a0459f2b` + test file `c3688505`) — both superseded by
the 04:18Z edit burst. The pack grew 21→24 legs (new: `TestTheCardinalThreeTruth::test_cardinal_three_states_the_grant_based_fence`,
`test_m11_dropping_a_reader_from_the_class_pin_reds_the_equality`,
`test_m12_the_false_cardinal_claim_reds_the_truth_pin`). **Both the "20-node" and "21-node" expectations are STALE —
the pack now collects 24.** Native pytest summary quoted; no `RESULT:` line fabricated (the pack has no shell script).
Import proof: `daemon.__file__` inside the worktree (`IN_WORKTREE = True`). Pre-run pins == post-run pins.

**P1 — count == 55: PINNED AS AN EXECUTABLE ASSERTION.**
`tests/unit/agents/test_futurer_agent.py:264` `EXPECTED_RESOLVED_TOOLS = 55`; `:692`
`assert len(resolved) == EXPECTED_RESOLVED_TOOLS`.
**P2 — 37/18 split + inner_soul: PINNED.** `:265` `EXPECTED_RESOLVED_READERS = 37`; `:251-261` `MUTATORS`
frozenset (18 entries, `inner_soul` among them); `:637-638`-equivalent `missing_mutators` assert; `:701`
`assert len(resolved) - len(MUTATORS) == EXPECTED_RESOLVED_READERS`.
(Line numbers are the CURRENT post-burst values; the earlier `:262`/`:263`/`:633`/`:642` readings were from the
superseded test file `c3688505`, now `8f50be2f` — one line lower, because the pack grew.)
A hand-maintained `EXPECTED_READERS` frozenset at `:274` **includes `guideline_read` (:281) and `guidelines_list`
(:282)** — so those two names are pinned individually as well, and dropping the grant would break that set too.
Membership/absence also pinned: deny list exact-and-ordered; allow list exact-and-ordered; the `dynamic-skill`
category exactly the 6 house skill tools; the granted skill surface exactly the 3 reads. Counter-mutation M10 proves
the split REDs if `inner_soul` is dropped; M11 proves the reader-class equality pin is sensitive; M12 proves a false
Cardinal-3 claim reds the truth pin.

**Residual drift gaps (reported, not defects):**
1. The 37-reader half is **derived** — `len(resolved) - len(MUTATORS) == 37` proves 55 total and all 18 named
   mutators present, but does not prove the other 37 are non-writers. A new writer in a granted category would be
   counted as a "reader" (the count pin would still fire, as a count failure).
2. The CHANGELOG prose is a second, unpinned copy of the numbers → see F3.

---

## PROOF (iii-b) — EACH SURVIVING MUTATOR IS BOUNDED AS THE CHARTER CLAIMS

**Charter-vs-resolved set diff — Direction 1 (named in charter, not resolved): NONE.**
Direction 2 (resolved but not named in charter): an EARLIER extraction reported ~55 tools as unnamed — that was a
**false positive from the extraction method** (backtick-only matching, so prose-described tools read as unnamed).
The charter describes them in prose (e.g. *"I interrogate the governor, not the councilors"*,
*"handing a bounded evidence-gathering task to a worker"*, *"recording my own lane's operating lessons, and
answering my own write gate"*). A corrected name-or-function extraction was dispatched.

**Bounded mutators and their charter text (from the frozen `rule.md`/`workflow.md`/`tools_note.md`):**

| Mutator | Charter bound (verbatim) | Verdict |
|---|---|---|
| `spawn_instance` | "The instance tools that act on another instance reach only what I spawned myself" | PRESENT, TRUE |
| `convene_council`, `convene_council_with_skill` | "I interrogate the governor, not the councilors" / "the council is convened through the governor that owns it" | PRESENT, TRUE |
| `pok_upsert`, `pok_gate_answer` | "recording my own lane's operating lessons, and answering my own write gate" | PRESENT, TRUE |
| `report_anomaly` | "a defect, a contradiction, or a stuck step I hit while advising" | PRESENT |
| `inner_soul` | "reading my own persona and memories, and recording a lesson for MYSELF" | PRESENT (CHANGELOG names it explicitly) |
| `send_message` | "handing a bounded evidence-gathering task to a worker" / "verifying a report I am about to weigh" | PRESENT |
| todo writers (10) | "tracking my phases, my unknowns, and the write" | PRESENT |

**ARI ROUTING SURFACES — no tool named**; `consult-futurer` is **prose routing, not a tool** (no tool-registry entry
anywhere; `daemon/` contains zero "futurer" references; `TOOL_REQUIRED_AGENTS` unchanged — the standard 5 entries,
no futurer entry, no effective-team widening).

---

## SEAL TRIPWIRE + BASELINE RE-STAMP + GRANT-LEAK — **PASS**

**A. Ari seal tripwire — CORRECT.** `SEALED_SHA_BASELINES` at `tests/test_chart_image_delivery_e2e.py:1425`
(closing brace `:1678`), **35 rows**, gate at `:1698`. ari workflow row `:1470` → `e5165605…` **== computed sha**;
ari rule row `:1566` → `a6502923…` **== computed sha**. **Stale-sha sweep CLEAN**: a whole-tree grep for both new
shas AND both pre-lane shas (`dd557bf9…`, `641c5db6…`) found only in-file occurrences (the seal rows + their
prior-value comments `:1468-1469`/`:1564-1565`) — no dated note, runbook, doc or CHANGELOG entry cites a stale ari
sha. The double re-pin left no orphan. All three dated re-pin sites current (seal table; `agents/.prompt-artifacts.sha256`
ari rows `:30/:32/:33`; CHANGELOG dated entry).

**B. Baseline re-stamp — 225 CONFIRMED.** Actual row count = **225** (claimed 225 ✓). Futurer's 4 `.md` present at
`:90-93`; the 3 edited ari `.md` present at `:30/:32/:33`; all shas match current files.
`meta.json` correctly **absent** (not a prompt artifact — a `tools.allow` edit owes no re-pin) while every touched
`.md` is present. `test/packs/ba_agent_unit_test.sh` and `test_anomaly_report_duty_prompts.py` both pin 225 and agree.
Generator `--check` could not be executed (RAM guard) → verified by manual row-by-row recomputation instead.

**C. Grant leak — NONE.** `consult-futurer` is prose, not a tool. Tool registry unchanged. `TOOL_REQUIRED_AGENTS`
unchanged. `agents/ari/meta.json` unchanged (`job_create` + `team_members=[]`). Roster diffs are **pure name-list**
additions to `agents/leader/meta.json:72` and `agents/sonic-leader/meta.json:18`, with `tools.allow` untouched in both.

**D. The seven reds are NOT lane-caused.** `tests/unit/test_pok_grant_pins.py` pins `EXPECTED_EXPLICIT = 54`,
`EXPECTED_TOTAL_META = 57`; `tests/unit/test_maintenancer_agent.py` pins `leader_team_members_length_23`. Both were
**extended in the same commit as the agent addition** (in-file comments document ba 52→53/55→56, then futurer
53→54/56→57). The pins are consistent with the current tree.

---

## FULL REGRESSION — tests/unit

- **Whole-suite dual-side differential: INCOMPLETE (F4).** No digest on either side.
- **PRIMARY (scoped, derived blast radius — 45 files HEAD / 44 base + 1 D1): COMPLETE, both legs.**
  - **BASE** (from the git clone): 31 failures, digest `636de86568da984bf714e87ca17baf355d796407eee855139d912fdf77f1d2eb`.
  - **HEAD**: 32 failures, digest `241ef5c1b2e31b753b4e5e815269b253ccbc5b5bc6c2f7eabfed321d3072e800`.
  - **7/7 shards per side, every shard rc != 127 with a pytest summary line. No vacuous run.** All 31 base and all
    32 head reasons captured (0 `REASON-NOT-CAPTURED`).
  - **NODE-ID DIFF (raw `comm`):** 7 head-only, 6 base-only. **BUT 6 of the 7 and all 6 of the "fixed" are the SAME
    failures with SHIFTED PARAMETRISATION INDICES** — the futurer added 4 prompt files to the auto-parametrised sweep,
    shifting agent indices by +1 (`rule.md19`→`rule.md20`, `rule.md40`→`rule.md41`, `tools_note.md37`→`tools_note.md38`,
    `workflow.md18`→`workflow.md19`, `workflow.md27`→`workflow.md28`, `workflow.md41`→`workflow.md42`). Per-file counts
    IDENTICAL (16 = 16 in `test_prompt_section_reference_integrity.py`).
  - **FUNCTION-LEVEL DIFF (the honest comparison, parametrisation index stripped):**
    - **NET-NEW = 1** → `tests/unit/tools/test_guidelines_registration.py::TestTheFourAgentAllowList::test_no_other_agent_carries_the_category_in_allow` — **see F0, BLOCKING**.
    - **FIXED = 0.** **SHARED = 16** (node-level shared is 25 — the two counts are different granularities, not a
      discrepancy). Per-id reason comparison over the 25 node-level shared ids: **21 byte-identical**, **3 identical
      after tree-root normalisation** (the maintenancer `memory.md` trio — the reasons differ ONLY by the embedded tree
      path `/tmp/…/baserepo` vs `/home/nea/…/wt-futurer-agent`; same failure), **1 different** —
      `[workflow.md19]`, a **collision id** that fails on both sides for *different* underlying reasons (sonic-tester/
      HANDOFF.md at base vs developer/design-spec.md at head). That single case is an index-rename artefact of the +1
      shift, not a behavioural change.
    - **Parametrisation-shift proven by reason identity** (the param ids are pytest duplicate-basename disambiguators:
      `rule.md19` = the 19th file *named* rule.md in walk order): `agents/sonic-tester/rule.md`→HANDOFF.md,
      `agents/sonic-developer/rule.md`→HANDOFF.md, `agents/sonic-developer/tools_note.md`→HANDOFF.md,
      `agents/developer/workflow.md`→design-spec.md, `agents/sonic-tester/workflow.md`→HANDOFF.md,
      `agents/developer[v2]/workflow.md`→design-spec.md, `agents/sonic-developer/workflow.md`→HANDOFF.md — **each +1**,
      uniformly. Per-file counts IDENTICAL (aegis 1/1, anomaly-tool 1/1, frontend-fence 1/1, maintenancer 4/4,
      persona 1/1, pok 3/3, project-manager 2/2, report-integrity 1/1, snapshot-spaces 1/1, prompt-integrity **16/16**,
      guidelines **0→1**).
  - **THE LANE'S CORE CLAIM — VERIFIED: the seven are IDENTICAL on both sides** (same 7 node ids, base=1/head=1 each;
    `test_pok_grant_pins` ×3 with **byte-identical reason strings** — *"AssertionError: LANE FENCE BREACH — the lane
    diff 4bf02c122a901333321b704fd7abe1b8ebcfac0b..HEAD touches agents/: agents/.prompt-artifacts.sha256, …"*;
    `test_maintenancer_agent` ×4 identical in id). **Net-new reds from the seven: ZERO.**
  - **The guidelines test DID run at BASE and was GREEN there** — base S6 (the shard holding that file) =
    `264 passed in 28.51s`, rc=0; head S6 = `1 failed, 263 passed`. `grep -cE '^FAILED .*guidelines_registration'`:
    **base 0, head 1**. (CORRECTION to my earlier citation: the base.pytest.out:651 line I previously cited as "a
    different guidelines assertion" is in fact the **persona-neutrality** failure's offender list mentioning
    `test_guidelines_registration.py:335` ('emperor' lore token) — that line is byte-identical on both sides and is NOT
    evidence about the guidelines census. The census file itself is unmodified lane-side (absent from the status list),
    hence byte-identical between the trees.) So F0 is a true net-new, not a base skip.
  - **MOVEMENT-CLEAN BY CONSTRUCTION + RE-CONFIRMED:** the prompt-file mtimes (rule.md 04:18:15, tools_note.md
    04:18:36, workflow.md 04:18:36) **PREDATE the base-leg boundary (04:57:45)** — both legs read identical bytes. An
    independent **movement-clean sub-differential** re-ran the 11 prompt-reading files on both sides against current
    bytes: **base 25 failures, head 25 failures, function-level net-new = 0, fixed = 0.**
  - **RENAME PAIRS — CONFIRMED:** all five NEW names collected at HEAD and absent from the failure set (green), OLD
    names present at base only (`test_baseline_row_count_is_221`→`_225`, `_count_52`→`_count_53`,
    `leader_team_members_length_22`→`_23`, `test_version_is_1_1_3`→`_1_1_4`, `rule_headings_1_to_13`→`_1_to_14`).
  - **D1 lane-owned class:** `tests/unit/agents/test_futurer_agent.py` → **24 nodes collected at HEAD, 0 failed,
    0 error**; absent at base BY CONSTRUCTION (never counted as a base failure or a base pass).
  - **Coverage:** 44 base files / 45 head files as listed (the scope lists carry `test_prompt_assent_registration.py`
    twice, so **44/43 DISTINCT** files); 3740 base nodes / 3790 head nodes (Δ = +50 = 24 D1 + 24 prompt-integrity +
    2 report-integrity). Shards S1–S7 partition the lists exactly; **coverage is COMPLETE on both sides** — every shard
    produced a real pytest summary. The 6-id deselect set was applied on both sides (inert for this scope).
    **NOT covered:** `tests/test_chart_image_delivery_e2e.py` (lane-changed seal-row file, outside `tests/unit` — its
    seal rows were verified statically by the seal audit instead), `test/packs/ba_agent_unit_test.sh` and
    `test/packs/sonic_agent_defs_checks.py` (pack scripts, not pytest files under `tests/unit`), and the whole
    38,887-node suite (killed twice by the fleet RAM guard).
  - **EVIDENCE GAP (disclosed):** the BASE-side per-file COLLECT failed (rc=4 — the 04:57 collect ran the
    futurer-inclusive list against the base tree, so the file was not found) and the corrected list was never re-run
    (its error output was overwritten by the head leg's collect). **Base per-file collect counts are therefore missing.**
    The failing-id extraction and both digests are independent of collection and are unaffected.
  - **MOVEMENT ARTEFACT: NONE.** All lane-touched prompt files were last modified **before both legs** (futurer files
    01:34–04:18:36; ari 01:36–01:37; `.prompt-artifacts.sha256` re-stamped 04:23:11 carrying the futurer + ari rows at
    their CURRENT hashes — independently re-hashed and matched). Base leg 04:57:39–05:01; head leg 05:03:01–05:07.
    **All 17 files named in failure reasons are byte-identical between the two trees** (17/17 SAME by sha256); ari
    prompts legitimately differ (that IS the lane's deliverable) but **no failing or fixed id references an ari file**.
    Prompt files differ across the leg boundary, and that manifests exactly as the proven +1 index shift with **zero
    content-driven flips**. A concurrent movement-clean run (05:17–05:20) reproduces the same picture.
  - **Pre-execution self-check:** PASSED on both sides (rc=0, "11 tests collected", collected > 0, no rc=127).
- **Layer-2 sonic static (measured, complete):** see F6.
- **Dependency parity:** pipfreeze diff = exactly ONE line — `21a22 > ensemble==0.32.80` (the editable-install version
  string, not a dependency difference). Interpreter matched on both legs: `/home/nea/ensemble-src/.venv/bin/python`,
  CPython 3.13.15, pytest 9.0.2. `git diff 0268723849ae -- pyproject.toml uv.lock 'requirements*.txt'` → **EMPTY**.
- **Import proof:** `daemon.__file__` inside the tree, path AND symbol, proven outside pytest and in-session
  (`expand_allow_for_innate_skills`, `resolve_tool_filter`).
- **Clone faithfulness:** `diff -r` clone vs archive → **0 differences**.
- **Collection/slicing:** base 38,887 / 38,906, 19 deselected; HEAD 38,934 / 38,953, 19 deselected; net **+47**
  (= +21 futurer contract pack, +24 auto-parametrised `test_prompt_section_reference_integrity`, +2 `[futurer]` params,
  −5/+5 renames). 3 zero-node files (`test_promote_cgroup_survivorship_python.py`,
  `test_promote_launchd_survivorship_python.py`, `test_supervision_python.py`).

---

## FENCES APPLIED

Placeholder POSTGRES_PASSWORD → scratch PG / dev credential only, **never ensemble_prod**. Per-variable
`POSTGRES_*`/`PG*`/`DATABASE_URL`/`ENSEMBLE_AUTH_*` scrub (`env -u POSTGRES_*` is a SILENT NO-OP).
`ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` **and** `ENSEMBLE_RAM_GUARD=0` pinned. `FAKE_HOME` via mktemp + escape
guard. `umask 077`; env captured as name + sha256 prefix only — **no raw secret values**. `PYTHONDONTWRITEBYTECODE=1`
+ `-p no:cacheprovider`; `ENSEMBLE_PYTEST_SCRATCH_ROOT=/home/nea/ens-pytest-scratch-hsmv`; explicit `--basetemp`.
Worktree import proof (path AND symbol) before trusting any result. **Port 8088 never touched.** No live daemon,
no live DB, no service contact, no `systemctl`. LLM fenced to a dead port for test runs
(`OPENAI_BASE_URL=http://127.0.0.1:9/v1`, `OPENAI_REQUEST_TIMEOUT=5`, `QUEUE_LLM_RETRY_*_ATTEMPTS=1`).
RAM-guard refusals reported honestly, never worked around by improvising.

**Fences NOT fully satisfied / open:**
- `umask 077` was not set on the boot worker's FIRST run (set on the continuation run).
- The generator `--check` and the `git diff origin/latest` comparisons were blocked by RAM-guard refusals in two
  workers; those items were covered by manual recomputation / grep instead, and are disclosed.
- Fleet RAM guard: **~21 MB free against a ~4.76 GB limit** (5 holders, other lanes). It blocked the full-suite
  sweep, the HEAD leg, and several static checks. No refusal was bypassed by weakening a fence.

---

## LESSONS (durable, also filed to POK)

1. **A sweep whose every shard exits 127 in 0 seconds ran NOTHING** — 127 = command not found; the harness blanks
   braced tokens so `env "${SCRUB[@]}"` arrives as an empty program name. Assert `rc != 127` + a pytest summary line
   before calling a shard PASS, and pre-flight one tiny file before any sweep.
2. **Gate on artifact CONTENT, not existence** — an empty digest satisfies a file-existence gate and compares as
   "no net-new reds".
3. **A git archive extract is gitless** — 30 tests/unit files are git-dependent; 2 of them PASS VACUOUSLY on it.
   Clone the base sha.
4. **Compare red-leg REASON STRINGS, not id membership** — A9 is the same id with a changed cause.
5. **A twice-killed whole-suite sweep must be re-scoped to the blast radius** — the scoped diff answers net-new-reds.
6. **A "final" tree can move again** — pin start AND end shas per file; a verdict on moving bytes is not a verdict.

---

### DISCLOSURE (a) — `umask 077` ON THE BOOT WORKER'S FIRST RUN — RESOLVED BY FORENSICS
Worker `e174bbec` (read-only; nothing deleted, chmod'ed or moved). Scratch `/tmp/futurer-gate-20261223/boot/`:
2,167 files / 33 dirs / 0 symlinks.

**Correction to the dispatcher's earlier statement.** I told the leader the answer artifacts were "written by the
continuation run, under `umask 077`". **That was WRONG.** Measured: `job_result.json` is `0600`, but
`ANSWER.txt`, `answer_extract.txt`, `answer.meta.txt` are **`0664`** (written 03:51:52–03:52:42Z by separate bash
tool calls). Root cause: **`umask` is per-shell-process and every bash tool call gets a fresh shell** — the
`umask 077` set in one call did not carry to the calls that wrote them. The fence was effectively **never applied**
to the answer artifacts. Recorded as POK `umask-is-per-shell-process`.

| Question | Answer | Evidence |
|---|---|---|
| (a) Loose-mode artifact created? | **YES** | 20 files group/other-readable (17×`0664`: `daemon.stdout` [0 B], `daemon.pid`, `pids.txt`, `data/ensemble.json`, `data/stranded_surfacing.json`, 8 wedge-capture files, `boot-records/*.json`, `ANSWER.txt`, `answer_extract.txt`, `answer.meta.txt`; 3×`0644`: `boot.sh`/`boot2.sh`/`boot3.sh`) + 7 dirs at `0775` (`boot/`, `data/`, `data/logs/`, `data/tmp_images/`, `data/wedge-captures/`, `…/<capture>/`, `…/boot-records/`). 14 loose files are first-run, 3 continuation-run (`answer*`), 3 the boot scripts. **No file anywhere is group/world-WRITABLE.** |
| (b) Still present? | **YES** | Scratch deliberately preserved as evidence; mode-for-mode unchanged. Ports 17800/17810 released, no `postmaster.pid`, daemon pid 819427 gone. |
| (c) Secret material in a loose file? | **NO** | Full-value scan of all 24 `.env` values ≥8 chars against every byte of all 2,167 scratch files AND 19,300 worktree files: **no live credential value found**. Keyed check by hash only: `OPENAI_API_KEY` sha256[:12]=`e33c34f5af42`, `SYSTEM_ENCRYPTION_KEY`=`fae6a422ed69` — neither appears. `PGDATA` = **`0700`**, all 27 subdirs `0700`, all 2,145 files `0600`; `pg_hba.conf` = `trust` (no password stored); `pg.log` `0600` holds startup/SQL/WAL lines only. Loose files that *name* credentials hold variable references / placeholders only (`OPENAI_API_KEY=$(grep … .env)`, `POSTGRES_PASSWORD=$PG_USER` = `ensemble`); the `.env` they read is `0600`. `data/ensemble.json` `password` = empty string. `sk-…`-shaped hits = false positives from hyphenated identifiers (`disk-watchdog`, `husk-recovery`). |
| (d) Blast radius | **This host's `/tmp` only** | `/tmp` = **`1777 drwxrwxrwt`** → sticky bit set; another user cannot delete/replace `nea`-owned entries, but CAN read the `0644`/`0664` files and traverse `0775` dirs. Local accounts: `root`, `postgres`, `sync`, `nea`; group `nea` has exactly one member, so "group-readable" ≈ owner-only in practice. Nothing network-bound remains. **Severity: LOW — no secrets, no writable-by-others files.** |

**Remediation (recommended for the record, NOT executed — leader's call):** strictly on secret exposure,
**nothing needs remediation**. If the fence is "no loose-permission artifact survives the gate": `chmod 700` on
`/tmp/futurer-gate-20261223/boot` + its 6 × `0775` subdirs, and `chmod 600` on the 20 loose files listed above.
Optional: `chmod 600` on the worktree's gitignored `data/logs/ensemble.log` (`0664`, 2,998,582 B).

**Worktree gitignored residue:** `.pytest-scratch/` absent; `__pycache__/` 0 dirs; `*.pyc` 0 files (the
assertion-rewrite caveat left nothing behind this run); `.pytest_cache/` absent; `data/` dir `775`,
`data/logs/ensemble.log` `664`; `.env` `600`.

**Out-of-scope observation (NOT a futurer-lane finding, NOT a credential):** the worktree's gitignored
`data/logs/ensemble.log:2550` contains the 38-char test fixture `SECRET = "sk-live-SECRETMARKER-do-not-log-9f3a2b"`
(`tests/unit/decision/test_council_round5.py:64`, sha256[:12]=`fd6f0fe83764`) — a deliberate cost-trip
failure-path marker. It matches no `.env` value. That a marker designed never to be logged reached a daemon log is a
separate observation for the secrets-scrub spine (see the open secrets-survey gaps); the owning test's assertion
status was NOT checked here.

### COUNT RECONCILIATION (leader + giter, 2026-12-23) — supersedes the earlier counts in this file
- **Contract pack = 26 nodes on the FINAL bytes.** The 24/24 recorded above was bound to the superseded pre-fix
  bytes; the final round added the guidelines-absent node and leg M13. The post-fix re-verification asserts **26**.
- **`len(resolved)` = 53 = 35 readers + 18 mutators** (guidelines dropped). A **RAG-OFF** sandbox resolves **52** —
  `explore` is the +1 reader and is present only with RAG registered. **52 under RAG-off is NOT a failure; every count
  in this file is reported WITH the RAG state.** (55 was the pre-fix RAG-on truth; 53 is the post-fix RAG-on truth.)
- **NEW CHECK added to the delta gate — CHANGELOG ↔ meta.json consistency** (release-artifact gate: the CHANGELOG lands
  in the tag). The giter found the grant bullet stale (listed `guidelines` among the 15 categories, said 55 deny names,
  while `meta.json` carries `dynamic-skill` and 58 denies). Every grant-related count must match the authoritative
  sources: the 15 allow category names (exact set; `guidelines` absent, `dynamic-skill` present), the 58 deny names,
  53 = 35 + 18, the per-category read/write splits, the no-op deny count, and "2 of 4 council tools".
- **Final re-verification is APPENDED below** (the whole arc: blocker → ruling → fix → re-verification) once the delta
  gate worker reports on the frozen final bytes.

## OVERALL VERDICT (as of the pre-fix evidence) — **NOT READY** → **SUPERSEDED: see §FINAL RE-VERIFICATION at the end of this file — blocker CLOSED, delta GREEN, one minor finding, tester recommends GO**

**Gate verdict as of the evidence above: ONE net-new red (F0), which the leader ACCEPTED and RULED to fix by
BRANCH (A) — the `guidelines` grant is DROPPED, not widened.** The differential was computed TWICE, independently: by
the dispatcher from the raw leg outputs, and by a cross-check adjudicator that re-extracted both sides from the raw
pytest output with a second parsing method and cross-checked the digests. Both reached the same verdict.

| Proof | Verdict | Status after the fix round |
|---|---|---|
| (i) boot + real answer in the 8-part shape | **PASS** | CARRIED (shape contract lives in `soul.md`, sha unchanged since the gate began; the fix touches prose + the grant, not the boot path) |
| (ii) Ari routing text + byte-unchanged override table + ari pins | **PASS** | CARRIED — the ari files are UNCHANGED, so this stands on current bytes |
| (iii-a) denied writers denied / required reads present | **PASS** | CARRIED-ON-SUPERSEDED-BYTES (grant changed 55→53; re-verified inside the delta gate) |
| (iii-b) each surviving mutator bounded as the charter claims | **PASS with findings** (F2b/F2c/F2d/F2e) | CARRIED-ON-SUPERSEDED-BYTES (charter files changed; F2b–F2e are in the fix round) |
| contract pack | **PASS** (24/24 on current bytes) | re-verified inside the delta gate (expect 24 nodes, 53/35/18) |
| seal tripwire + baseline 225 + grant-leak | **PASS** | CARRIED — ari files + seal table unchanged; baseline re-stamp re-verified in the delta gate |
| sonic static A-ids differential | **MEASURED** — fail sets identical; A9 pre-existing AND lane-augmented | CARRIED (sonic pack scripts unchanged by the fix round) |
| **scoped tests/unit differential** | **🔴 NET-NEW = 1 (F0) → RULED: fix by branch (A)** | the blocker's proof is the guidelines census test going GREEN |
| whole-suite differential | **INCOMPLETE (F4)** — fleet RAM guard | unchanged; **not** re-attempted |

## WHAT I COULD NOT VERIFY
- No byte-level unified diff for the six superseded files (no copy of any superseded byte-set exists on disk — /tmp +
  worktree + git object store + two reconstruction grids all negative). Characterisation is from the gate's own
  receipts (verbatim fragments + line numbers + per-state digests) — strong, but not byte-level.
- The whole-suite (38,887-node) differential — three attempts, all killed by the fleet RAM guard.
- **Base-side per-file COLLECT counts** — that collect failed (rc=4: the futurer-inclusive list was run against the
  base tree) and its output was later overwritten. The failing-id extraction and both digests are independent of
  collection and are unaffected.
- The two modified pack scripts (`ba_agent_unit_test.sh`, `sonic_agent_defs_checks.py`) as pytest files; and
  `tests/test_chart_image_delivery_e2e.py` as a pytest file (its seal rows were verified statically instead).
- Whether the tree will move again after the 59-minute quiet window — the lane moved six files in one 5-minute burst
  earlier. **A verdict bound to these bytes is valid for these bytes.**
- The `mc.*` movement-clean run was not audited (used only as corroboration).

## CORRECTIONS THE CROSS-CHECK ADJUDICATOR MADE TO MY OWN CITATIONS
Recorded for auditability — these were wrong and are now fixed above:
1. "shared = 25" is the **node-level** count; the **function-level** shared count is **16** (two granularities, not a
   discrepancy).
2. My param-shift pairing `workflow.md18 → workflow.md20 (+2)` was a **mispairing**; reason-identity gives `18→19`
   and `19→20`, each **+1**. The shift is uniformly +1.
3. My citation "base.pytest.out:651 shows a different guidelines assertion" was a **misread** — line 651 is the
   **persona-neutrality** offender list (byte-identical both sides). The correct base-green proof is base S6 =
   `264 passed` rc=0 vs head S6 = `1 failed, 263 passed`, and 0 vs 1 guidelines FAILED lines.
4. Pack pin line numbers: the CURRENT post-burst values are `:264`/`:265` (not `:262`/`:263`), count assert `:692`,
   split assert `:701` — the earlier numbers were from the superseded test file.
5. D1 is **24** collected / **24** passed at HEAD, not 21.
6. Scope lists carry `test_prompt_assent_registration.py` twice → **44/43 distinct** files, not 45/44.
7. `[workflow.md19]` is a **collision id** — the only same-id-different-failure case in the differential, and it is an
   index-rename artefact rather than a behavioural change.

## OPEN QUESTIONS (for the orchestrator)

1. 🔴 **F0 — the guidelines over-grant.** Blocking. Two branches, different blast radii:
   - **(A) drop the grant.** Resolved surface 55 → **53**, readers 37 → **35**, mutators unchanged (18). Requires:
     remove `"guidelines"` from `agents/futurer/meta.json` `tools.allow` (:14–29); remove the charter's Guidelines row
     (`agents/futurer/tools_note.md:13`); update the pack pins `:264`/`:265` AND remove `guideline_read` (:281) and
     `guidelines_list` (:282) from the hand-maintained `EXPECTED_READERS` set (:274); and update `CHANGELOG.md:15` —
     both the "55 tools — 37 read surfaces and 18 mutators" sentence AND the "allow = 16 categories … guidelines …"
     enumeration.
   - **(B) extend the house allowlist.** `daemon/tools/guidelines.py:117-119` `GUIDELINES_AUTHORIZED_AGENTS` gains
     `futurer`; `tests/unit/tools/test_guidelines_registration.py:78` `GRANTED_AGENTS` gains `futurer` (the class name
     `TestTheFourAgentAllowList` and its docstrings then go stale); the refusal message strings (:364–371) need
     rewording; `test_the_module_authorizes_exactly_the_four` (:382–394) updates. Under (B) the pack's 55/37 pins and
     `CHANGELOG.md:15` stay TRUE and the census red disappears.
   **Under (A) the release-note headline changes; under (B) a deliberately-closed privileged category widens.**
2. 🟠 **F2d (kb-writer)** — named as send-reachable in the rewritten `rule.md:11` but absent from `meta.json`
   `team_members` (`["worker","explorer","governor"]`). Drop it from the sentence, or add it to the grant?
3. 🟠 **F2e (`convene_council_with_skill`)** — in the resolved grant (one of the 18 mutators) but named NOWHERE in the
   charter. Bound it in the Council row (`tools_note.md:31`), or drop it from the allow/deny sets?
4. 🟠 **F2b / F2c (soft bounds)** — the charter's Instance-dispatch row names only "a worker" while the reach is
   {worker, explorer, governor, kb-writer} and `send_message` has no parent-ownership check; and three bounds
   (`pok_upsert`'s "my own lane's operating lessons", `report_anomaly`'s "one report per distinct problem",
   `convene_council`'s "at most four councilors") are prose, not tool-enforced. Restate them as discipline, or narrow
   the grant?
5. 🟠 **F3 (registration gap)** — should `test/packs/futurer_agent_unit_test.sh` + a `PACKS.md` row be commissioned
   (mirroring the BA pack at `PACKS.md:47`), so the grant pins become load-bearing?
6. 🟠 **F6 (A9)** — re-base `AGENTS_FENCE_BASE` (4,424 commits stale) in the sonic pack, or add a lane-local allowance?
   Evidence says the predicate is the defect; a `futurer` allowance alone would mask it.
7. 🟠 **A12/A25/A26/A27** — upstream `70869503b` (btcost-r2 dedupe) removed the literal bodies from
   `agents/sonic-leader/workflow.md`. Restore the bodies, or amend the four assertions to accept the rule.md
   canonical home + workflow.md cross-ref? Pack-owner decision, not a futurer-lane change.

## CLOSED SINCE THE FIRST DRAFT
- ✅ **F2 (CHANGELOG "2 of 6 council tools" → "2 of 4")** — LANDED in the final edit burst.
- ✅ **F1 (tree stability)** — STABLE: 25 samples over 12m06s byte-identical, re-pinned independently at 05:22:15Z,
  quiet 59 min since the last write. Final bytes confirmed independently by the dispatcher at 05:27:30Z.
- ✅ **Contract pack on current bytes** — 24 collected / 24 passed / rc=0 (the earlier 21/21 was bound to superseded
  bytes). Both the "20-node" and "21-node" expectations are stale.
- ✅ **Movement-clean differential** — all lane-touched prompt files were last modified BEFORE both legs (base leg
  04:57:39–05:01, head leg 05:03:01–05:07); all 17 files named in failure reasons are byte-identical between the
  trees (17/17 by sha256); no failing or fixed id references an ari file. The proven +1 index shift with zero
  content-driven flips is the only divergence mechanism.

## THE LANE'S OWN REGRESSION CLAIM — VERDICT
- ❌ **"net-new reds 0" — NOT SUPPORTED.** Net-new = **1** (the guidelines census red). The raw 7-vs-6 node-id diff
  hid it: six of the seven "net-new" ids are the shifted continuations; the guidelines red is the seventh and is
  genuinely new.
- ✅ **"7 pre-existing reds (test_pok_grant_pins ×3, test_maintenancer_agent ×4), identical both sides" —
  SUPPORTED.** The three pok reasons are byte-identical; the four maintenancer failures occur on both sides (one
  byte-identical reason, three identical after tree-path normalisation).
- **Exact residual: one blocking red — the guidelines census.**
---

# FINAL RE-VERIFICATION — BRANCH (A) LANDED — APPENDED 2026-12-23 ~06:30Z

**Scope: the branch-(A) delta ONLY. The whole gate was NOT re-run.** Measured by delta-gate worker `9f5a0f9a`
(read-only, no fix authority) on the FROZEN final bytes. Every count below is reported WITH its measurement condition.

## R.0 — Freeze: TWO rounds, final bytes pinned

The fix round landed in two rounds, not one. The worker's first freeze (s10, 06:01:18Z) was **VOIDED** at s18
(06:09:21Z) when `CHANGELOG.md` was edited mid-gate; it caught this via its end-of-run byte re-verification,
re-froze (12 consecutive identical samples, s18→s29, through 06:20:25Z) and **re-ran STEP 1 + STEP 2 on the final
bytes**. Final freeze established s22 06:13:23Z.

| File | FINAL sha256 | vs pre-fix |
|---|---|---|
| `agents/futurer/meta.json` | `ca7f49ad181f035e4811e5c077926c8d1d9905684f6318105ff52b217a07933a` | **CHANGED** (was `8b9ee077…`) |
| `agents/futurer/rule.md` | `76c1642de76127a82fd00bcb9817dff337b00ef68265fe293b7024058116ed39` | **CHANGED** (was `19080ca2…`) |
| `agents/futurer/workflow.md` | `d40b6e5bd99a86979f78622570d52efad6ac08a5e3c2a92253dfc65b9d44dd22` | **CHANGED** (was `d2d417d8…`) |
| `agents/futurer/tools_note.md` | `678bed93daeda9ee265a8d4af5df2e8ad5d8d1b07feb5ae21bcdb6894c532b42` | **CHANGED** (was `d7d8924c…`) |
| `agents/futurer/soul.md` | `865830805ecc04a741bfc647c18295fe978a6044380bda58896af9014590a826` | **UNCHANGED** ✅ |
| `agents/ari/rule.md` | `a65029232bb385c5b2f6669f61a9f7f30043ccd7507842d83104f5778f6474e2` | **UNCHANGED** ✅ |
| `agents/ari/workflow.md` | `e51656059bdc16b4489065f079c36dd4cb14d8aed8106a12b84dae82d32c12c3` | **UNCHANGED** ✅ |
| `agents/ari/tools_note.md` | `b849bfabe37a8c99be84f118896300e938c8d24bb8676c48f4145a4e56341263` | **UNCHANGED** ✅ |
| `agents/.prompt-artifacts.sha256` | `09a0a0ec3786b3f05e5d5e529bce436871b8297f2ab71a0513b05c03fa113f14` | **CHANGED** (re-stamp; was `683f6d77…`) |
| `tests/unit/agents/test_futurer_agent.py` | `091e98fa07bede12dc671f94f02a95968a41f4725c81a86ec72673b53bf87c06` | **CHANGED** (was `8f50be2f…`) |
| `CHANGELOG.md` | `976adc1c78ffee47d643d4a472317bb751ba5c15e6109d7b2d31b48160b98ba4` | **CHANGED** (was `e04f8a25…`) |
| `docs/agents.md` | `e7dbff45399709a3768b8d0675d224f2c3b9d0831dc60331f174dc2fecc32d1a` | UNCHANGED (stable across all 29 samples) |
| `tests/test_chart_image_delivery_e2e.py` | `77f8cfc50015c1c5859859538d9da5a8842549dcaf47749f9123c9a32b3ca2b0` | UNCHANGED (seal table NOT re-pinned) |
| `test/packs/ba_agent_unit_test.sh` | `308ca9839ec7cc7ce5b1b1d1fcf9e3bc4593275513b3fa554039a530fcd35ff5` | UNCHANGED |

**Changed-file set = EXACTLY 7** (leader's expectation met; no unexpected file moved): `meta.json`, the pack,
`tools_note.md`, `CHANGELOG.md`, `rule.md`, `workflow.md`, `.prompt-artifacts.sha256` — mapped 1:1 to delta items
1–8. `git status --porcelain` count 25, identical sorted list from first read to last.

## R.1 — (a) THE BLOCKER'S PROOF — ✅ **GREEN**

```
tests/unit/tools/test_guidelines_registration.py
STEP1_RC=0   43 passed in 3.28s   (12 s wall)
```
**Run TWICE — on freeze-#1 bytes and on the FINAL bytes — identical: rc=0, 43/43.** F0 is **CLOSED**.

**Branch (A) honoured — the pin was NOT widened:**
- `tests/unit/tools/test_guidelines_registration.py:78` → `GRANTED_AGENTS = ("ari", "leader", "devops", "sonic-leader")` — unchanged; `git status` empty for the file.
- `daemon/tools/guidelines.py:117-119` → `GUIDELINES_AUTHORIZED_AGENTS: frozenset[str] = frozenset({"ari", "leader", "devops", "sonic-leader"})` — unchanged.
The grant was **dropped**, not the allowlist widened. Daemon tool bodies untouched (agents-only + ari-prompt lane respected).

## R.2 — (b) THE CONTRACT PACK ON THE FINAL BYTES — ✅ **26/26 at 53 = 35 + 18**

```
tests/unit/agents/test_futurer_agent.py
STEP2_RC=0   26 passed in 3.20s   26 tests collected in 0.40s   (9 s wall)
```
**26 collected / 26 passed**, rc=0, run twice (two byte states). Reconciles the earlier 24 → 26 exactly: the two new
legs below. **Condition: registry source scan + live registry map merged (RAG-ON-equivalent) — see the RAG table.**

**Pins on the final bytes (current line numbers):** `MUTATORS` `:251` = **18** (unchanged) · `EXPECTED_RESOLVED_TOOLS = 53`
`:264` · `EXPECTED_RESOLVED_READERS = 35` `:265` · `EXPECTED_READERS` `:274` = 35 names, **zero** `guideline*` ·
asserts `:715` `len(resolved) == 53`, `:724` `len(resolved) - len(MUTATORS) == 35`, `:732` `resolved_readers ==
set(EXPECTED_READERS)`, `:719–723` every disclosed mutator present.

**The two NEW legs (why 26, not 24):**
- (A) `TestTheExactAllowSet::test_the_guidelines_category_is_absent` — def `:866`, helper `:563`, assertion `:573`:
  `assert "guidelines" not in allow, ("the futurer must NOT carry the guidelines category: it is privileged and
  census-pinned to four agents … The guideline corpus stays readable as FILES through the filesystem reads.")`
- (B) `TestTheCounterMutationMatrix::test_m13_readding_the_guidelines_category_reds_the_absence_pin` — def `:1096`;
  plants the grant back `:1101–1103`, expects the pin to red `:1104–1107`, refuses vacuity `:1108`
  (`"M13 VACUOUS — the guidelines-absence pin stayed GREEN"`). **The absence pin is non-vacuous.**

**Independent re-resolution (worker's own script, does NOT import the pack):** allow entries 15 → effective 16 (15
categories + the `todo` innate skill); **RESOLVED TOTAL 53; READERS 35 (split re-derived from the CHANGELOG's own
prose classification, not from the pack's `MUTATORS`); MUTATORS 18**; `guidelines_list` absent ✅, `guideline_read`
absent ✅, `inner_soul` present ✅.

**RAG state — reported with the count (reconciliation):** determined by `daemon.rag.config.is_rag_enabled()` →
**False** (`LIGHTRAG_HOST` unset); live registry does **not** register `explore`; the AST source scan attributes
`explore` to category `knowledge` unconditionally (`daemon/tools/knowledge_tools.py:678`).

| Condition | RAG | Total | Readers | Mutators | `explore` |
|---|---|---|---|---|---|
| **A** — source scan + live registry merged (the pack's own condition; "RAG-ON-equivalent") | OFF in sandbox, source scan contributes `explore` | **53** | **35** | **18** | present |
| **B** — RAG-OFF model (`explore` removed) | **OFF** | **52** | **34** | **18** | absent |

Delta A vs B = exactly `['explore']`. **52 under RAG-OFF is expected, NOT a failure.** The pack's pin (53/35/18) is
condition A. (55/37/18 was the pre-fix RAG-on truth; 53/35/18 is the post-fix RAG-on truth.)

**`CHANGELOG.md:15` ↔ measured — MATCH:** "allow = 15 categories (council, instance, self, project, project_history,
critical_notes, filesystem, context, job, help, knowledge, time, pok, nest-report, dynamic-skill) plus the todo innate
skill; deny = 58 names … The grant resolves to **53 tools — 35 read surfaces and 18 mutators** …"

## R.3 — NEW CHECK: CHANGELOG ↔ meta.json CONSISTENCY (release-artifact gate) — ✅ **0 MISMATCHES**

Grant bullet = `CHANGELOG.md:15` (1,833 chars), parsed mechanically; truth from `meta.json` + house resolver + registry.

| # | Claim | CHANGELOG | Authoritative source | Verdict |
|---|---|---|---|---|
| (i) | allow category NAMES — **set equality** | 15: context, council, critical_notes, dynamic-skill, filesystem, help, instance, job, knowledge, nest-report, pok, project, project_history, self, time | `meta.json tools.allow` = same 15 | **MATCH** |
| (i-a) | `guidelines` absent | not listed | not in `tools.allow` | **MATCH** |
| (i-b) | `dynamic-skill` present | listed | present | **MATCH** |
| (ii) | deny name COUNT | "deny = 58 names" | `meta.json` **`tools.deny`** = **58** | **MATCH** |
| (ii-a) | deny names all real | (count-only; set not enumerated in the CHANGELOG) | all 58 in the registry, 0 unknown | consistent |
| (iii) | resolved split | 53 = 35 + 18 | resolver 53 = 35 + 18 | **MATCH** |
| (iv) | per-category splits | project 16/21 · history 2/4 · note 5/6 · job 16/24 · pok 3/6 · skill 3/6 · instance 4/10 · council 2/4 · filesystem 2/6 | each recomputed from the registry: identical | **MATCH ×9** |
| (iv-b) | "all five reads survive" (project) | 5 | project_get, project_get_by_directory, project_get_by_instance, project_list, project_search | **MATCH** |
| (iv-c) | "the knowledge writer" | 1 denied | knowledge = [experience, explore]; denied = [experience] → 1 | **MATCH** |
| (v) | NO-OP deny count | **FOUR** | `bash`, `project_future_add`, `project_future_remove`, `shared_meta_kv` | **MATCH** |
| (v-b) | historical "before this round there were SEVEN" | 7 | simulated pre-round allow (dynamic-skill out, guidelines in) → 7 = the 4 + `skill_create`, `skill_feedback`, `skill_fix` | **MATCH (by simulation — pre-fix bytes not retained)** |
| (vi) | council | "2 of 4 council tools" | registry `council` = 4 (clear_councilor_errors, convene_council, convene_council_with_skill, spawn_councilor); granted = 2 | **MATCH** |

**MISMATCHES: 0.** The giter's stale-bullet finding (guidelines among the categories, 55 deny names) is fully
corrected on the final bytes. Coverage closure: 96 tools in the 15 granted categories → 54 denied by name + 42
survivors = 96, no gap.

## R.4 — (c) BYTE STATE + DELTA CONFORMANCE — ✅

- `sha256sum -c agents/.prompt-artifacts.sha256` from the worktree root → **rc=0 · 225 lines · 225 OK · 0 FAILED**.
- Generator `--check` (non-mutating) → `PROMPT-BASELINE: OK — 225 versioned artifact(s) match .prompt-artifacts.sha256`, **rc=0**; baseline sha unchanged afterwards. *(Worker self-disclosure: its first invocation passed `--tree "$WT/agents"`, which the script appends to → rc=2 "agents tree not found"; an argument error, corrected to `--tree "$WT"` → rc=0. Not a tree defect.)*
- **Untouched confirmed:** ari ×3 byte-identical to pre-fix pins; `tests/test_chart_image_delivery_e2e.py` unchanged;
  `docs/agents.md` unchanged; `test/packs/ba_agent_unit_test.sh` unchanged; `soul.md` unchanged (`86583080…`).
- **Seal rows still equal the LIVE ari bytes** (re-verified programmatically, no re-pin): `agents/ari/rule.md`
  pinned=`a6502923…` live=`a6502923…` MATCH=True; `agents/ari/workflow.md` pinned=`e5165605…` live=`e5165605…` MATCH=True.

## R.5 — (d) `meta.json` GRANTS NO `guidelines`; THE CHARTER CLAIMS IT NOWHERE — ✅

`grep -n -i "guideline" agents/futurer/meta.json` → **no hit** (the string appears nowhere in the file). Charter grep —
every remaining hit:

| File:line | Hit | Words | Verdict |
|---|---|---|---|
| `rule.md:5` | "guideline" | "Every **guideline** below bends to these." | craft-RULE sense — not a tools claim |
| `rule.md:21` | "Guidelines" | `## Guidelines` heading of the numbered craft rules | craft-RULE sense — not a tools claim |
| `tools_note.md:13` | "Guidelines" | "\| Guidelines \| nothing through the guidelines tools — the guideline corpus is read as FILES, through the filesystem reads I hold; the house pins that category to four agents and I am not one \|" | **truthful NEGATIVE disclosure** |
| `workflow.md`, `soul.md` | — | no hit | — |

## R.6 — F2b / F2c — ✅ LANDED · F2d/F2e — ⚠️ **LANDED IN THE WRONG FILE (finding)**

- **F2b — LANDED by genericisation.** `rule.md:11`: "…send_message reaches the instances my grant can address — **my
  team (worker, explorer, governor) plus the agent the knowledge category backs in** — not only my own children…".
  The literal name `kb-writer` no longer appears anywhere in the charter; `team_members` = `['worker','explorer','governor']`
  **unchanged**. Accurate.
- **F2c — LANDED in both charter files.** `workflow.md:31` and `tools_note.md:31` now name `convene_council_with_skill`
  in the Council row.
- **F2d/F2e — ⚠️ FINDING (minor, non-blocking, real): landed in `CHANGELOG.md:17`, NOT in the charter.** The CHANGELOG
  bullet is truthful and complete ("'one report per distinct problem' on report_anomaly, and 'at most four councilors' on
  the council, are PROMPT CONVENTIONS, not runtime fences — the runtime fences are the by-name denials"). But the delta
  table named `agents/futurer/tools_note.md` as the landing site, and a grep over all four charter files for the
  disclosure vocabulary returns **NO HIT**. The agent-facing charter still states the soft bounds bare:
  `workflow.md:31` + `tools_note.md:31` ("at most four councilors" — `max_councilors` defaults to None) and
  `rule.md:57` ("One report per distinct problem, never the same one twice"). **The CHANGELOG is a human-read release
  artifact, not injected into the agent's prompt** — so the disclosure reaches the reviewer, not the agent. The charter
  already carries the disclosure *pattern* at `rule.md:11` ("the fence is the GRANT, not this sentence"), so the fix is
  a one-line extension in each place. Tester has no fix authority over the lane's agent files — **leader's call**:
  accept CHANGELOG-only disclosure, or have the implementer add the charter lines (requires a re-stamp + a minutes-long
  re-verify of those bytes only).

## R.7 — (e) CARRIED VERDICTS — restated, NOT re-run

| Verdict | Marking |
|---|---|
| (i) boot + real answer PASS — real LLM, 114 calls / 180 steps, all eight parts, six named unknowns | **CARRIED-ON-SUPERSEDED-BYTES** — the shape contract lives in `soul.md` (`86583080…`, UNCHANGED, verified in R.0), so the shape verdict stands on current bytes; the answer text was generated against the pre-fix charter prose and was NOT regenerated |
| (ii) Ari routing text + byte-unchanged override table PASS (`68dcf065…`, cmp rc=0 ×2) + ari pins (plane=1, agent_id==5, plane=0, tools_note 30322 chars / 0 fences / 0 agent_id=) | **CARRIED — stands on CURRENT bytes** (ari ×3 byte-identical, R.0/R.4) |
| (iii-a) denied writers denied / required reads present | **SUPERSEDED-BY-MEASUREMENT** — re-measured in R.2 at 53 = 35 + 18 (was 55 = 37 + 18); sweep legs green inside the 26/26 |
| (iii-b) mutators-bounded PASS with findings (F2b–F2e) | **CARRIED-ON-SUPERSEDED-BYTES** for the original quotes; F2b/F2c re-verified LANDED in R.6; F2d/F2e ⚠️ R.6 finding |
| seal tripwire + baseline 225 + grant-leak | **CARRIED + RE-VERIFIED** — 225/225 OK, generator rc=0, seal rows == live ari bytes, guidelines leak closed by R.1 |
| sonic static A-ids MEASURED (fail sets identical; A9 pre-existing AND lane-augmented by one path) | **CARRIED** — no sonic file touched by this round |
| whole-suite differential | **INCOMPLETE (F4)** — unchanged, not re-attempted; see R.8(b) |

## R.8 — (f) THE TWO DISCLOSURES

**(a) `umask 077` on the boot worker's first run — RESOLVED by forensics (worker `e174bbec`, read-only).** YES, loose
artifacts were created (20 files `0644`/`0664` + 7 dirs `0775`) and YES they are still present — but **NO live credential
value exists in any of them**: a full-value scan of all 24 `.env` values against every byte of 2,167 scratch + 19,300
worktree files found nothing; `PGDATA` is `0700` with every file `0600`; `/tmp` is `1777` (sticky); no file is
group/world-*writable*. **Severity LOW.** Correction recorded: the three `answer*` artifacts were written `0664` even on
the continuation run — `umask` is per-shell-process and each bash call gets a fresh shell (POK `umask-is-per-shell-process`).
Remediation list (chmod 700/600 on the named paths) is in §Disclosure (a) above; **not executed — leader's call**.

**(b) What the INCOMPLETE whole-suite differential leaves UNPROVEN — stated so the report cannot overclaim:**
- **Unproven:** any net-new red **outside the derived blast radius**. The scoped gate covered **44/43 distinct files,
  3,740 base / 3,790 head nodes** — the lane-changed test files, everything deriving from the agent-dir set / baseline
  row count / roster length / ari prompts, and the 20 agent-registration census files. The remaining **~35,000 nodes of
  `tests/unit`** (and the whole `tests/` tree outside `tests/unit`) were **never executed on either leg**.
- **Concretely at risk:** a lane-introduced red in a test that reads the futurer's charter without being caught by the
  derivation (e.g. a test asserting on a specific prompt phrase, or a scan-style test over all agent prompt files) would
  not have been observed. **The post-fix delta narrows this:** the fix touched 7 files, and the two tests that pin them
  (guidelines census 43/43, contract pack 26/26) are green, the CHANGELOG↔meta.json gate is 0-mismatch, and the
  baseline verifies 225/225 — but a *whole-suite* claim is still not made.
- **Also unproven:** byte-level diffs of the superseded files (no copy of any superseded bytes exists on disk — the
  historical "SEVEN" no-op claim was verified by **simulation**); base-side per-file collect counts (rc=4, overwritten;
  id extraction and digests independent); the two pack scripts and `tests/test_chart_image_delivery_e2e.py` as pytest files.
- **Method note:** the delta gate was measured by ONE worker with each test run **twice on two byte states**; the
  cross-check-adjudicator pattern was applied to the original differential, **not** re-applied to this delta.

## R.9 — FENCES HELD (delta gate)

READ-ONLY on the worktree (no edits, no checkout/stash/reset, no commits; porcelain count 25 throughout). Writes
confined to `/tmp/futurer-gate-20261223/delta/`. Per-variable `POSTGRES_*` scrub (8 individual `env -u` names — never
the glob idiom) + `DATABASE_URL`/`ENSEMBLE_CONFIG`/`ENSEMBLE_SELF_ENV` unset. `umask 077` on every write;
`PYTHONDONTWRITEBYTECODE=1` + `-B`; `-p no:cacheprovider -p no:xdist -p no:randomly`; scratch outside the tree; no raw
secret values; never port 8088; no live DB/daemon/service/systemctl/network. **Brace-free scripting** (every script
written via the file tool, executed as a file; zero `${…}`). **RAM-guard refusals: NONE** (every run first-attempt rc=0).
The tester's evidence file was **not** modified by the worker (sha `3f2106ab…` at its last read).

## FINAL VERDICT — ✅ **THE BLOCKER IS CLOSED · DELTA GREEN · ONE MINOR FINDING · READY FROM THE TESTER'S SIDE**

- **F0 (the sole net-new red) is CLOSED:** `guidelines` dropped from the grant (branch A); the census pin was **not**
  widened; `test_guidelines_registration.py` **43/43 green, rc=0, twice**; the daemon gate constant untouched.
- **Contract pack: 26/26 green on the FINAL bytes** at **53 = 35 readers + 18 mutators** (RAG-ON-equivalent; 52 under
  RAG-OFF is expected), `guidelines_list`/`guideline_read` absent, `inner_soul` present, absence pin non-vacuous (M13).
- **Release-artifact gate: 0 mismatches** across all CHANGELOG↔meta.json claims; the giter's stale bullet is corrected.
- **Baseline 225/225 OK**; changed-file set **exactly 7**; ari ×3, the seal file, `soul.md`, `docs/agents.md`,
  `ba_agent_unit_test.sh` all untouched; seal rows == live ari bytes.
- **Earlier verdicts carried** as marked in R.7 (boot + real answer PASS stands on current `soul.md` bytes).
- **Disclosures (a)/(b) recorded** in R.8 — no secret exposure; whole-suite remains incomplete and is not claimed.
- **⚠️ ONE FINDING STANDS (minor, non-blocking): F2d/F2e landed in `CHANGELOG.md:17` but not in the agent-facing
  charter** (`workflow.md:31`, `tools_note.md:31`, `rule.md:57` still state the soft bounds bare). Leader's call: accept
  CHANGELOG-only disclosure, or one-line charter extension + re-stamp + minutes-long re-verify.

**Tester recommendation: GO for the release cut, with the F2d/F2e charter-placement finding noted in the Emperor's report
as a non-blocking follow-up (or a 3-line implementer fix if the leader wants the disclosure agent-facing before the cut).**

---

# RULINGS ON THE FINAL RE-VERIFICATION — LEADER, 2026-12-23

**F0 ACCEPTED AS CLOSED. GO GIVEN.** The delta verification is recorded as the strongest evidence in the lane.

## F2d/F2e — RULED: ACCEPT CHANGELOG-ONLY (a decision, not a shrug)
- **The `report_anomaly` cadence ("one report per distinct problem") lives inside the byte-identical canonical duty
  block, which is pinned house-wide across 57 agent dirs.** Qualifying it in `rule.md` would break a house pin to add a
  caveat — so the CHANGELOG is the only correct home for that disclosure. (Recorded as POK `duty-block-and-report-sanity`.)
- **"At most four councilors" is a BEHAVIOURAL RULE for the agent, not an enforcement claim.** The enforcement truth (the
  by-name denials) is in Cardinal 3; the prose-vs-fence disclosure is for the reader, who reads the CHANGELOG.
- **Tester's one-line answer to "is the council cap materially different from the cadence case?":** structurally yes
  (the cap lives in the futurer's OWN `workflow.md:31`/`tools_note.md:31`, so it *could* be qualified without breaking a
  house pin), **but not materially different in effect** — the agent's conduct does not change either way and the reader
  gets the disclosure in the CHANGELOG. **Nothing carried upward; ruling agreed.**

## Remediation AUTHORIZED — the tester's own fence gap (disclosure (a))
Leader authorized remediation of the 20 loose-mode files + 7 loose dirs from the boot worker's first run (umask unset;
no secret in any of them — full-value `.env` scan clean). **Tester's choice: CHMOD 700/600, REMOVE NOTHING** — the
scratch is the evidence for proof (i). Dispatched to worker `a8b668f9` (write scope: `/tmp/futurer-gate-20261223/boot/`
ONLY; the lane worktree, release surfaces and live services are explicitly out of scope). Result appended below (§R.10).

## FOR THE EMPEROR'S REPORT — exact restatements (do not let these drift)
- **Proof (i):** the answer text is **CARRIED ON SUPERSEDED BYTES** — generated against the pre-fix charter prose, **not
  regenerated** on final bytes. The **shape verdict stands on current bytes** because the shape contract's home `soul.md`
  is unchanged (`86583080…`). It is **not** a fresh run on final bytes.
- **Whole-suite differential: INCOMPLETE** — ~35,000 `tests/unit` nodes were never executed on either leg. **No
  whole-suite claim is made.** The lane's proof is: the touched surface (delta gate) + the contract pack (26/26 at
  53 = 35 + 18) + the scoped differential (net-new = 1 → found, ruled, fixed, re-verified green).

---

# R.10 — REMEDIATION OF THE TESTER'S OWN FENCE GAP (disclosure (a)) — ✅ CLOSED

Worker `a8b668f9` (write scope `/tmp/futurer-gate-20261223/boot/` ONLY; helper outputs under
`/tmp/futurer-gate-20261223/remediation/`, `umask 077` in every command). **Method: CHMOD ONLY — nothing removed.**

## Pre-state (matches the forensic measurement entry-for-entry)
2,167 files + 34 dirs: files 2,147×`0600` / 17×`0664` / 3×`0644`; dirs 27×`0700` / 7×`0775`. The 20 loose files and
7 loose dirs are the exact set the forensics named (`ANSWER.txt`, `answer_extract.txt`, `answer.meta.txt`, `boot.sh`,
`boot2.sh`, `boot3.sh`, `daemon.pid`, `daemon.stdout` [0 B], `pids.txt`, `data/ensemble.json`,
`data/stranded_surfacing.json`, 8 wedge-capture files, `boot-records/20261223T025740828870Z.json`; dirs `boot/`,
`data/`, `data/logs/`, `data/tmp_images/`, `data/wedge-captures/`, `…/<capture>/`, `…/boot-records/`).
*(Trivial reconciliation: the forensic summary line said "33 dirs" while itemising 27 + 7 = 34 — it had not counted
the scratch root in its total; the remediation census confirms 34. Not material.)*

## Remediation
```
chmod -R u=rwX,g=,o= /tmp/futurer-gate-20261223/boot      rc=0 · 0.070 s
```
**27 entries changed** (7 dirs `0775→0700`, 20 files `0664`/`0644→0600`); the 2,174 already-tight entries unchanged in
effect. No `chown`, no delete, no move, no truncation; nothing outside the tree touched.

## Post-state — proof of closure
| type | mode | count |
|---|---|---|
| dir | `0700` | **34** |
| file | `0600` | **2,167** |

- **Loose entries remaining: `find … -perm /077 | wc -l` = 0.** (This `find` build rejects the symbolic `-perm /go`; the
  numeric mask `0077` was used — a census cross-check found the same 27 loose entries pre-fix, so the forms agree.)
  No setuid/setgid entries anywhere.
- **Nothing removed or rewritten** (census diff on path + size + mtime + type): pre 2,201 entries, post 2,201;
  missing 0, added 0, size changed 0, mtime changed 0, type changed 0, **mode changed 27 (exactly the loose set)**.
- **Evidence intact:** `ANSWER.txt` 14,019 B, `answer_extract.txt` 14,092 B, `answer.meta.txt` 350 B,
  `job_result.json` 15,631 B — sizes identical to pre-state; `pgdata/PG_VERSION` present; `postmaster.pid` absent.

## Secret scan — pre and post IDENTICAL
24 candidate `.env` values (length ≥ 8) × 2,167 files, fixed-string match over every byte, values read in-process and
**never printed**: **live-credential hits = 0 (pre) and 0 (post)**; `diff pre.secret_scan.txt post.secret_scan.txt`
is empty. Only non-secret config names matched: `HOST`, `POSTGRES_HOST` (the same short local hostname,
sha256[:12]=`12ca17b49af2`, in `answer.meta.txt`, the three boot scripts, `pg.log`, `pgdata/pg_hba.conf`).

## Nothing else touched
- `git -C /home/nea/ensemble-src-wt-futurer-agent status --porcelain | wc -l` = **1 before and after** — the single
  entry is ` M .agents/tester/RESULTS/2026-12-23-futurer-agent.md` (the tester's own post-GO appends). *(The lane's
  7 changed files and the previously-untracked `agents/futurer/` were committed at the GO — porcelain fell 25 → 1.
  **This evidence file's post-GO sections need one more commit by the giter for the record to carry them.**)*
- The lane worktree's gitignored `data/logs/ensemble.log` = **`664` before and after** — deliberately untouched per the
  leader's "do not touch the lane tree".
- sha256 of the evidence file before = after the worker's run = `1386a44b95c6…` (the worker never opened it).

## Epistemic status — stated exactly
1. **PROVEN:** no live `.env` value is PRESENT in the current bytes of any file in the scratch (pre and post, 0 hits over
   24 values × 2,167 files), and `daemon.stdout` is 0 bytes (nothing persisted there).
2. **SUPPORTED:** no file was rewritten or truncated since the forensic worker measured them — identical path sets,
   sizes and mtimes across the remediation census, consistent with the forensic mtimes — so the scanned bytes ARE the
   current bytes.
3. **NOT PROVABLE from the artifact alone:** that no secret was ever written and later overwritten *before* the forensic
   measurement. The scan proves present bytes, not history. No more is claimed.

## Fences
Writes only under the remediation dir; chmod only inside `boot/`; nothing deleted; no secret value printed; no DB,
daemon, service, `systemctl`, network or port 8088 touched; helper scripts executed as files, brace-free.
**RAM-guard refusals: 5** (`ram_limit_exceeded` — `budget-reservation-saturated` / `budget-exhausted`, fleet
saturation, containment=none); retried with spacing and smaller commands, all succeeded; no command partially executed.
**NOT DONE: nothing.**

---

# GATE STATUS: ✅ **CLOSED** — 2026-12-23

| Item | Status |
|---|---|
| F0 (sole net-new red, guidelines grant) | **CLOSED** — branch (A), 43/43 green twice, pin not widened |
| Contract pack on final bytes | **26/26 · 53 = 35 + 18** (RAG-ON-equivalent; 52 RAG-OFF expected) |
| CHANGELOG ↔ meta.json release-artifact gate | **0 mismatches** |
| Baseline / byte state / delta conformance | **225/225 · exactly 7 changed files · ari ×3 + seal file + soul.md untouched** |
| F2b / F2c | **LANDED** |
| F2d/F2e | **RULED: accepted CHANGELOG-only** (leader, with reasoning) |
| Proof (i) | **CARRIED ON SUPERSEDED BYTES** (answer text); shape verdict stands on unchanged `soul.md` — not a fresh run |
| Whole-suite differential | **INCOMPLETE** — ~35,000 nodes never executed on either leg; no whole-suite claim |
| Disclosure (a) umask | **CLOSED** — scratch remediated to 0700/0600, 0 loose entries, 0 secrets pre/post |
| Disclosure (b) whole-suite | **RECORDED** — stated precisely above; not overclaimed |
| **GO** | **GIVEN by the leader** |
