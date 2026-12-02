# S3 — Curate-or-Delete Candidates with a Ruled Basis (skills store, live prod)

**Module:** `s3-curation-candidates` (skill-delivery-truth lane, merge order 3)
**Surface:** live PostgreSQL `10.44.0.2:5432` db `ensemble_prod` user `ensemble` — **SELECT-only**
(`default_transaction_read_only=on`, `BEGIN READ ONLY`, `statement_timeout` 120–900 s).
**Measured:** 2026-12-02T07:18Z → 07:50Z UTC. Every number below cites this surface + date.
**Worktree / branch:** `/home/nea/ensemble-src-wt-sdt-s3` @ `sonic/skill-delivery-truth-s3`, base `6b79cc900`.
**Machine-readable twin:** `S3-curation-candidates.csv` (136 rows, 25 columns, one per candidate skill;
written by a single `\copy` so the doc and the CSV cannot drift).

## 0. Authority and scope — read this first

**This document proposes; it does not act.** It contains **ZERO mutations**. No skill, lineage,
A/B or usage row was deactivated, archived, renamed, deleted, or updated. No allow-list, grant,
managed-key or config write. No `agents/*` edit. Curator authority is required for every single
row below, and this lane does not hold it.

**Deliverable shape.** A candidate list with a ruled basis per row, drawn **only** from the house
vocabulary: `covered-by-surviving-row` / `relocated-to-routed-home` / `now-false` / `duplicate`.

**Basis is per-row mutually exclusive, and that exclusivity is the point.** A row that is both a
byte-identical duplicate *and* covered by a higher generation is counted **once**
(`duplicate`, the stronger claim) so the reclaim union is honest. The precedence is
`duplicate > covered-by-surviving-row > relocated-to-routed-home`.

**`now-false` is `0 asserted / UNKNOWN` — never a clean zero.** Content-falsity cannot be
established by a read-only SELECT — it requires reading a skill *body* and judging it against
current code. So the honest statement is *zero asserted, population UNKNOWN*, not *zero exist*.
Inventing a zero-verdict would be the cardinal sin of this module, so §5 says exactly that and
names what would settle it.

---

## 1. Measured state (re-measured, not re-derived)

The brief's bank numbers were a 2026-12-01 watch #22 census; they have moved. Re-measured here:

| Metric | 2026-12-01 (watch #22, cited) | **2026-12-02T07:18Z (this lane)** | Δ |
|---|---|---|---|
| `skills` rows | 941 | **948** | +7 |
| `is_active = false` | 79 | **81** | +2 |
| `status <> 'active'` | 129 | **133** | +4 |
| union (`is_active=false OR status<>'active'`) | 130 | **134** | +4 |
| both conditions | — | **80** | — |
| `status='active'` | — | 815 | — |
| `status='inactive'` | — | 79 | — |
| `status='ab_testing'` | — | 54 | — |

**Crosstab `(is_active, status)` — both desync classes still present** (SK-6 verdict **DEAD**
re-confirmed on a fresh surface):

| `is_active` | `status` | rows |
|---|---|---|
| `f` | `ab_testing` | 1 |
| `f` | `active` | **1** ← desync class 1 |
| `f` | `inactive` | 79 |
| `t` | `ab_testing` | 53 |
| `t` | `active` | 814 |

> The `(f, ab_testing)` and `(f, active)` rows are exactly the two desync classes the truth table
> (SK-6) declared present. **Neither is cosmetic**: the injection resolver has been shown to
> return generation 0 and ignore `is_active` entirely (SK-3, retired fork root `357d3c12` served
> 77×/24 h), so an `(f, active)` row is a row whose "inactive" flag buys nothing.

**27 stranded A/B pairs — reproduced, with one correction.** Grouping by `ab_test_group` over
active rows yields **27 groups / 54 active rows / 26 distinct names**. Reproducing R4
(`decisions.md` L707) line by line:

| R4 claim (2026-11-26 census) | Re-measured 2026-12-02T07:18Z | Note |
|---|---|---|
| 27 families | **27 groups** | ✅ |
| 54 active rows | **54 active rows** | ✅ |
| 26 distinct names | **26 distinct names** | ✅ |
| 26 of 27 carry a LIVE unresolved `skill_ab_tests` row | **26 of 27** | ✅ |
| 32 within-identity-key divergence | **32 families** (`(name, project_id)` with `>1` active row) | ✅ different measure, same count |
| **21 served to both variants** | **17** (both arms carry usage rows, any age) / **16** (both arms `applied=true`) / **10** (both arms in 7 d) | ❌ **NOT REPRODUCED — see below** |
| 2 families with IDENTICAL content | **1** among active rows (`staged-binary-boot-smoke`); **2** when inactive siblings are included (`dev-strategy` too) | ⚠️ definition-sensitive |

**Correction (report-grade).** The "21 served to both variants" number **does not reproduce** on
2026-12-02. Six definitions were tried (§8 q28): usage-any-age on ≥2 distinct arms = **18**;
`duration_seconds>0` on both = **4**; `applied IS TRUE` on both = **17**; selected on both = **18**;
≥2 arms within 30 d = **14**; within 7 d = **10**. **None yields 21.** Either the 2026-11-26 run
used a definition none of these six capture, or the store moved. I will not restate 21 as live.

**One R4 group is degenerate and is excluded from the "27 real pairs".** `ab_test_group` is the
**empty string** on two rows (`test-pack-execution` `54debc61` g1, `pinned-clone-for-contaminated-gate-reruns` g0). Empty-string grouping inflates 27 by one phantom pair: the real
population is **26 groups / 52 rows**, and no `skill_ab_tests` row matches `''`. Those two rows are
still candidates (they are `is_active=true` and land in the pair-arm population) but their basis
must not rest on "A/B pair" — the clustering is an artifact of a non-NULL empty string.

---

## 2. Candidate population (exactly what the brief asked for, plus its union)

| Population | Definition | Rows |
|---|---|---|
| Union | `is_active=false OR status<>'active'` | **134** |
| A/B pair rows | active rows in an `ab_test_group` shared by ≥2 active rows | **54** |
| — of which already in the union | | 2 |
| — of which net-new | (`is_active=true`, `status='active'/'ab_testing'`, not in union) | **2** |
| **Candidate superset** | union ∪ pair rows, de-duplicated | **136** |
| `population = both` | in union **and** in a pair | 52 |
| `population = union-only` | union only | 82 |
| `population = pair-arm` | pair only | 2 |

De-duplication matters: **52 of the 54 pair rows are already inside the union** (they are
`status='ab_testing'`, hence `status<>'active'`). The superset is **136, not 188**. The brief's
"union (134)" and "27 pairs (54)" sum is not the covered set.

---

## 3. Ruled basis per row — counts and the reclaim union

Precedence: `duplicate` > `covered-by-surviving-row` > `relocated-to-routed-home`. Every claim is
verified by byte-exact content equality (`sha256` of the body, 16-hex prefix recorded per row).

| Basis | Rows | What establishes it | Reclaim if the curator rules |
|---|---|---|---|
| `duplicate` | **4** | a **surviving** same-key (`name`,`project_id`) active row is **byte-identical** to this one | safe retire, zero information loss |
| `covered-by-surviving-row` | **53** | a **surviving** (non-candidate) active row exists at a **higher `generation`**: **52 name-scoped** + **1 lineage-scoped** | retire, subject to §4 caveat |
| `relocated-to-routed-home` | **5** | the body is **byte-identical** in a different store: `skill_bank` and/or `project_skill_files` | retire from `skills`; the fact survives in the routed home |
| `now-false` | **0 asserted / UNKNOWN** | — **UNPROVEN BY DESIGN**: content falsity needs a curator's body read against live code; a read-only SELECT cannot supply it (§5) | — (a non-zero count here would be an invented claim) |
| **none-of-the-four** | **74** | no surviving higher-generation row (name- **or** lineage-scoped), no byte-identical home, no falsity evidence | **NOT a reclaim candidate** — needs another ruling |
| **Total** | **136** | = 4 + 53 + 5 + 74; **`now-false` contributes 0 rows to this total** because none was adjudicated (it is UNKNOWN, not zero-false) | |

> **Reading the `now-false` row.** `0 asserted / UNKNOWN` is a *status*, not a row count, and it is
> deliberately excluded from the Total arithmetic above. Rendering it as a bare `0` would read as
> "we checked and none are false" — which is precisely the claim this module must never make from a
> read-only pass.

**The `+1` in `covered` is a real finding, not a rounding fix.** My first pass scoped "surviving
row" by `(name, project_id)`. **Lineage coverage crosses name changes** — a lineage edge can point
at a descendant whose `name` was rewritten during evolution. Adding lineage-scoped coverage moves
exactly one row (`staged-binary-boot-smoke-rejected-2026-10-21-gen1`, `e487158e`, g1) from
`none-of-the-four` into `covered` (its surviving descendant is `staged-binary-boot-smoke` g3/g5).
**A name-scoped basis silently under-detects.** The `basis_scope` column says which scope proved
each row (`name-scoped` 52 / `lineage-scoped` 1 / `byte-identical` 4 / `routed-home` 5).

### The reclaim union (no double counting)

The three predicates **overlap in the raw data** — which is exactly why precedence is applied
before counting. Raw predicate overlap over the 136 (not precedence-collapsed, measured
2026-12-02):

| raw predicate | rows |
|---|---|
| `duplicate` (byte-identical surviving same-key row) | 4 |
| `covered` (surviving non-candidate active row at higher generation, name- or lineage-scoped) | **57** |
| `relocated-to-routed-home` (body byte-identical in `skill_bank` / `project_skill_files`) | **8** |
| `duplicate` ∧ `covered` | **4** (all four duplicates are also higher-generation) |
| `covered` ∧ `relocated` | **3** |
| `duplicate` ∧ `relocated` | 1 |
| all three | 1 |

After precedence (`duplicate > covered > relocated`) the union is **62**, each row exactly once:

- **`duplicate` 4** — `dev-strategy` g1, and three `staged-binary-boot-smoke` generations
  (g0, g1, g2) all byte-identical to the surviving g3.
- **`covered-by-surviving-row` 53** = 57 raw-covered minus the 4 filed `duplicate`.
- **`relocated-to-routed-home` 5** = 8 raw-relocated **minus 1 filed `duplicate`**
  (`dev-strategy` g1 — the single all-three row) **minus 2 filed `covered`**
  (`git-commit` g0 and `test-pack-execution` g0, the other two `covered ∧ relocated` rows).

**4 + 53 + 5 = 62.** The naive sum of the raw predicates would be 69; the 7-row overshoot
(4 `dup∧cov` + 1 `dup∧rel` + 3 `cov∧rel` − 1 all-three counted twice) is what precedence
collapses. Cross-check: 4+57+8 = 69 raw slots for 62 distinct rows ⇒ 7 duplicate slots. ✅

**So: 62 of 136 candidates carry a house-vocabulary basis; 74 do not.**

### Guard overlay — the reclaimable subset, honestly narrowed

`DS-44` (Ruling B) is binding: an unresolved-A/B pair member is a **REFUSED SET**. `E4` must
*refuse* it, not flip it. Applying that here:

| | `guard = ab-unresolved-arm` | `guard = none` |
|---|---|---|
| `covered-by-surviving-row` | 0 | **53** |
| `duplicate` | 1 | **3** |
| `relocated-to-routed-home` | 4 | **1** |
| **with a basis, reclaimable now** | **5** | **57** |
| `none-of-the-four` | 48 | 26 |

- **57 rows could be retired today** (basis **and** unguarded).
- **5 rows carry a basis but sit on a live unresolved A/B arm** → **refused by DS-44**. Four of the
  five are `relocated-to-routed-home` (a bank copy exists, but the row is an active test arm),
  one is `duplicate` (`staged-binary-boot-smoke` g1, byte-identical to the surviving g3 **and**
  an unresolved arm of `dcaca9a1` with `comparisons=1`). Retiring an arm before its test closes
  is the exact inversion defect the `resolved_at IS NOT NULL` guards exist to prevent —
  `skill_evolution_service.py:2181` (forced winner), `:2322` (Path 2 threshold met),
  `:2348` (Path 3 max extensions), `:2375` (Path 4 extend), `:2645` (sanctioned resolver).
- **48 of the 74 "none-of-the-four" rows are also A/B-guarded** — they are the live pair arms
  the E-6 winner decision owns. **They are NOT this module's to reclaim** and are listed only so
  the board sees the full population.

### The conditional frame — 32 more rows become `covered` only if E-6 crowns their descendant

This is the sharpest structural finding of the module, and it is *not* a reclaim count.

**32 of the 74 `none-of-the-four` rows already have an active higher-generation descendant in the
lineage — but that descendant is itself a candidate or a live A/B arm.** They are covered by a row
that has not yet *survived*. The chain terminates in a live, non-surviving row: **28 distinct chain
heads — 27 at `status='ab_testing'` and 1 at `status='active'`** (measured 2026-12-02).

| | `guard = none` | `guard = ab-unresolved-arm` |
|---|---|---|
| would become `covered` **iff** the E-6 winner is crowned and survives | **10** | **22** |

- **10 unguarded rows** would move to `covered-by-surviving-row` the moment their chain head is
  crowned: `branch-vs-base-failing-set-diff` g0, `evidence-commit-from-sibling-lane-worktree` g1,
  `fe-ship-gate-tsc-vitest-vite` g0, `independent-staged-release-integrity-verification` g0,
  `mutation-verified-regression-pins` g4, `pinned-clone-for-contaminated-gate-reruns` g0/g1/g2,
  `regression-ab-partition-run` g0, and `test-pack-execution` g0.
- **22 guarded rows** would too, but their own arm blocks them regardless.

**So the E-6 winner decision is worth 10 additional reclaimable rows, not 0.** The CSV carries this
in `conditional_basis` / `conditional_note`, and the `basis` column is the *today* frame only.
**I did not merge the conditional 32 into the reclaim union** — a row covered by a not-yet-crowned
candidate is not covered, and inflating the number would be exactly the false-claim failure this
module exists to avoid.

**The honest headline: 74 = 48 live A/B arms (no basis) + 26 unguarded (10 E-6-conditional, 16 with
no basis and no conditional path). And 57 rows are reclaimable on a house basis today.**

**Chain-head measurement, stated precisely.** 28 heads: 27 `ab_testing`, **1 `active`**
(`test-pack-execution` g1 / `b878a8a2`, project `54debc61` — the live row with 89 usage rows
flagged in §6). The
distinction is load-bearing: an `ab_testing` head is blocked by its own unresolved test; an
**`active` head is blocked by nothing**, so the 10 unguarded conditional rows do not all wait on
the same gate. The single `active`-headed chain becomes reclaimable when a serving-truth ruling
retires or re-arms `b878a8a2` — not when E-6 crowns anything.

---

## 4. Caveat on `covered-by-surviving-row` — recorded, not papered over

The carry-over gate (`skill_evolution_service.py:3882` `_gate_evolved_content`) requires every
parent `##`/`###` header to survive into the child **unless the direction names that section for
removal**. That is a *code* invariant on the FIX/DERIVED path only; nothing in the store records
whether it held for a given pair. I measured it directly on the covered rows whose proving survivor is a **name-scoped surviving child** (52 of the 53; the one `lineage-scoped` row has no same-name child to compare headers against, and is marked `n/a`):

| Header relationship to the highest-gen surviving child | Rows |
|---|---|
| every parent `##` header present in the child | **32** |
| ≥1 parent `##` header absent from the child | **20** |
| candidate has no `##` headers at all | 0 |

**Reading.** 32 of 52 are cleanly "covered": the child carries every section. **20 of 52 are not
provable from the store** — a dropped header may be a gate-sanctioned removal (the direction named
the section) or an unrecorded content loss. For those 20 the basis is **directionally right but
unproven**; a curator retiring them is relying on the generation ladder, not on evidence that the
body survived. The CSV carries this per row in `coverage_corroboration`, so the 20 can be
quarantined without re-deriving anything.

**This is the same class of defect the lane was told to look for: a stamp that is not written where
the merged row is created.** I do not upgrade `covered-by-surviving-row` to a verified claim.

---

## 5. `now-false` — `0 asserted / UNKNOWN`, and here is the reason

House rule (POK archive bases, Ari ruling 2026-11-23): `now-false` is legitimate **only** when
falsity is **source-disproven or fixed in live code**, verified by a curator against live code,
and the citations reviewed. A read-only SELECT can show:

- the row exists, its generation, its content hash, whether a surviving sibling exists;
- whether the body is byte-identical to a copy in another store;
- its counters and usage.

It **cannot** show that the body's *claims* are wrong. Establishing `now-false` requires reading
the skill body and adjudicating it against the current code — a curator act with review, exactly as
`now-false` is defined. **Zero rows are asserted `now-false`, and the population is UNKNOWN — not
zero.** (A measured `0` here means *nothing was adjudicated*, never *nothing is false*.)

**The `now-false` worklist, stated by predicate rather than by a headline count** (a bare number
here is itself a clean-zero trap): every candidate with **no surviving higher-generation row
(name- or lineage-scoped), no active lineage descendant at any depth, and no byte-identical copy in
`skill_bank` / `project_skill_files`** satisfies it — **42 of the 136** (2026-12-02). That set is a
*worklist for a curator's body read*, never a defect list: it includes every live unresolved A/B arm
(whose content no one has asked a question about yet) as well as the 16 unguarded residue of §6.
**None of the 42 is a finding.**

---

## 6. The 74 `none-of-the-four` rows — what they are and are not

- **48** are live unresolved A/B arms (`status='ab_testing'`, `guard=ab-unresolved-arm`) — the
  E-6 winner decision's material. Not reclaimable here, by ruling.
- **26** are unguarded and still have no basis **today**. They split cleanly:
  - **10 are E-6-dependent** (§3 conditional frame) — a higher-generation active descendant exists
    but is itself a live A/B arm, so they are neither reclaimable nor orphans.
  - **16 have no basis and no conditional path at all.** These are the honest residue, and they
    need their own ruling:

| id | name | status | gen | origin | usage rows | bucket |
|---|---|---|---|---|---|---|
| `9570a0a3…` | blueprint-drift-analysis | inactive | 0 | captured | 0 | inert hygiene |
| `0b0f0a0a…` | contract-diff-verification | inactive | 0 | captured | 0 | inert hygiene |
| `16abb218…` | empty-task-handler | inactive | 0 | captured | 0 | inert hygiene |
| `4d8fcd70…` | explore-for-incremental | inactive | 0 | captured | 0 | inert hygiene |
| `6c52f57b…` | instance-cache-ram-audit | inactive | 0 | imported | 0 | inert hygiene |
| `23807a08…` | insufficient-input-no-task-to-distill | inactive | 0 | captured | 0 | inert hygiene |
| `ffb29adf…` | read-only-evidence-recon | inactive | 0 | captured | 0 | inert hygiene |
| `66444bd3…` | …-rejected-2026-10-20 | inactive | 2 | evolved | 0 | already retired |
| `84ea2779…` | …-rejected-2026-10-20-gen3 | inactive | 3 | evolved | 0 | already retired |
| `c7ecd5db…` | …-rejected-2026-10-21 | inactive | 3 | evolved | 0 | already retired |
| `9770443c…` | base-head-failing-set-parity | inactive | **90** | evolved | 0 | **needs ruling** |
| `10ca5fbf…` | binary-embedded-sql-census-and-prefix-trap | inactive | 1 | evolved | 1 | **needs ruling** |
| `d8359c50…` | group-chat-room-surface-pg-probe-harness | inactive | 1 | evolved | 0 | **needs ruling** |
| `38bad026…` | marker-keyed-lane-drift-sanction-rescope | inactive | 1 | evolved | 0 | **needs ruling** |
| `b878a8a2…` | test-pack-execution | **active** | 1 | evolved | **89** | **needs ruling — live** |
| `7491409a…` | test-pack-execution | inactive | 2 | evolved | 3 | **needs ruling** |

**7 are generation-0 `captured`/`imported`, already inactive** — a hygiene no-op, not a reclaim.
**3 are `-rejected-` and already correctly retired.** **6 genuinely need a curator ruling**, and one
of them is a live serving hazard: `test-pack-execution` `b878a8a2` is `is_active=true`,
`status='active'`, **89 usage rows**, generation 1, in a **3-generation family in project
`54debc61`** — indistinguishable from a healthy skill by any predicate this module may apply. Its
lineage is `4574aebc` g0 (inactive) → **`b878a8a2` g1 (live)** → `7491409a` g2 (inactive): the live
tip of its family, with no surviving successor and no active descendant. **Do not confuse it with
the six-generation `test-pack-execution` line in project `83da04de`** (`357d3c12` g0 →
`ddf2e9e4` g1 → `64bbd50c` g2 → `5d6531a4` g3 → `83ba090a` g4 → `f86a11ec` g5, with g4/g5 the live
A/B arms and g2 `64bbd50c` an active row that is NOT a candidate) — same name, different project,
different family. **`base-head-failing-set-parity` g90** is the other anomaly:
`generation=90` with zero descendants is not an evolution ladder, it is a corrupted counter.

**(The 11th former orphan, `e487158e` — `…-rejected-2026-10-21-gen1` — has two ACTIVE descendants
at depth 2 (`97fabf77` g3, `49d0a25a` g5 of `staged-binary-boot-smoke`) reached across a NAME
CHANGE. It is therefore `covered-by-surviving-row` in this deliverable, `basis_scope=lineage-scoped`,
NOT an orphan and NOT in the table above. Its 3 usage rows (all 2026-10-20, last `applied=true`)
corroborate that it was live and then superseded by the renamed lineage. This is the row that
proved a name-scoped basis under-detects.)**

**None of these needs a `now-false` verdict; most need only a hygiene ruling, which is not mine.**

**One row is a live desync hazard the basis vocabulary cannot express, and I flag it rather than
filing it.** `f1f81682` (`pinned-clone-for-contaminated-gate-reruns`, `generation=1`,
`is_active=false`, `status='active'` — **this is the single `(f, active)` desync row of the store
crosstab**) sits in a family with five rows:

| id | gen | `is_active` | `status` | selections / applied |
|---|---|---|---|---|
| `475e5ceb` | 0 | **t** | active | 5 / 5 |
| **`f1f81682`** | **1** | **f** | **active** | 1 / 0 |
| `b743dcb8` | 2 | f | inactive | 0 / 0 |
| `421c5a83` | 3 | **t** | ab_testing | 5 / 5 |
| `c7d1b360` | 4 | **t** | ab_testing | 0 / 0 |

It is not `duplicate`, not `covered-by-surviving-row` **today** (no *surviving* row — active and
outside the candidate set — sits at a higher generation; `b743dcb8` g2 is itself inactive and the
g3/g4 rows are the live A/B arms), not `relocated`, not `now-false`. It is therefore filed
`none-of-the-four` **and flagged `conditional_basis=covered-by-surviving-row`** — it becomes covered
the instant E-6 crowns g4. It **must not be quieted**, and it must not be counted twice either: it
is one of the 11 unguarded conditional rows in §3, not a 12th. Its
`is_active=false` + `status='active'` combination is precisely the desync class SK-6 declared
present, and SK-3's finding that name resolution returns generation 0 while ignoring `is_active`
means its servability cannot be inferred from these columns at all. It needs a **serving-truth**
ruling; no curation basis can retire it without that.

---

## 7. SCOPE ADDITION — the skill-side "verified/applied" stamp audit

**Source: front-door instruction 2026-12-02** (Ari relay, **not** Emperor verbatim — recorded as
instruction, never as a ruling).

### 7.1 Finding: **there is no honest verification stamp on the skill side.** Full stop.

**No verification column exists anywhere in the skill subsystem.** `information_schema.columns`
for `skills` (21 columns), `skill_lineage`, `skill_ab_tests`, `skill_usage_records`, `skill_bank`,
`project_skill_files`, `project_skill_usage_records`, `skill_triggers`, `skill_embeddings`
(2026-12-02), filtered on `verif|valid|confirm|approv|checked|promot`, returns **exactly one hit**:
`project_skill_files.valid` — and that is a **file-parse validity boolean** written by the
indexer (`service.py:1453-1472` `meta_to_row`, `valid=meta.valid`), i.e. "the manifest parsed",
not "a human or a gate verified the fact".

There is no `verify_count`, no `last_verified`, no `verified_at`. The only `last_verified` in the
whole daemon belongs to **POK** (`20261107_110001_create_project_operating_knowledge.sql:74`).

### 7.2 The two candidate stamps, and what each actually means

**(a) `SkillUsageRecord.applied` — a MIRROR, non-discriminating. Confirmed in source.**
`daemon/repositories/skill/repository.py:1478-1487`:

```python
record.feedback_applied = applied
...
# Mirror feedback_applied=True onto the ``applied`` column so
# ``get_stats_filtered`` (which aggregates ``applied``) computes
# ``applied_rate`` correctly. ... Monotonic — never reset to False.
if applied:
    record.applied = True
```

`applied` is set to `True` by the **feedback** path when `feedback_applied` goes true. It is a
derived copy for a rate calculation, **not an independent observation that a skill was applied or
verified**. Truth table SK-4 already ruled this PARTIAL for the same reason. A row whose
`applied=true` proves only that *someone filed feedback with `applied=true`*.

**(b) `skills.total_applied` — a counter gated on the same signal.**
`daemon/services/skill_metrics_service.py:1455-1481` bumps `total_applied` only on the
`False→True` **transition** of the *mirrored* `applied` flag (`if applied_bool is True and not
prev_applied`). It inherits (a)'s non-discrimination. It is an **application-count proxy**, not a
verification.

### 7.3 Does the merge / evolution path WRITE a stamp? **No.**

Every row-creating writer on the evolution path was read; **none writes a verification stamp**:

| Path | File:line | What it writes |
|---|---|---|
| `_evolve_fix` | `skill_evolution_service.py:1109` (call) / `:1117-1120` (fields) | `create(..., lineage_origin="evolved", generation=skill.generation+1, ab_test_group, status="ab_testing", is_active=True)` |
| `_evolve_fix_corrective` | `:1271` / `:1277-1280` | `create(..., lineage_origin="evolved", generation=skill.generation+1, status="active", is_active=True)` — **note: `active`, not `ab_testing`** |
| `_evolve_derived` | `:1370` / `:1376-1377` | `create(..., lineage_origin="evolved", generation=0)` |
| `_evolve_captured` | `:1736` / `:1742-1744` | `create(..., lineage_origin="captured", generation=0, status="active")` |
| A/B resolution (THE merge act) | `repository.py:2391-2509` `resolve_atomic` | `resolved_at`, `winner_skill_id` on the test row; `is_active=False, status='inactive'` on the loser; `ab_test_group=None, status='active', is_active=True` on the winner — **no stamp on either skill row** |
| `SkillRepository.create` | `repository.py:177-232` | name/description/content/project/category/lineage_origin/generation + `**kwargs` — **no stamp** |

The A/B resolution is the skill-side analogue of a POK merge: it *crowns* a winner. It writes
`resolved_at` on the **test** row, and nothing on the skill row asserting the crowned body was
verified. **`resolved_at` is the closest thing to a stamp and it lives one table away, describing
the contest, not the content.**

### 7.4 The durability test the POK lesson predicts, and the result

The POK lesson: *a stamp written on the merge path is the only one that survives the merge.* Its
absence on skills produces the same failure shape, measured:

- **74 `skill_ab_tests` rows are resolved; in 21 of them the crowned `winner_skill_id` is NOT an
  active skill row** (2026-12-02). The resolution says "this body won" while the store says
  "that body is retired". A stamp that had been carried to the winner row would have made that
  contradiction impossible to reach silently.
- **The two resolution outcomes are not equivalent.** Unresolved pairs are the *live* problem
  (53 of 136 candidates); resolved pairs leave a *retired winner* trail (21/74) that no surface
  reconciles.

### 7.5 `verification_proven` — the per-row column the scope addition requires

Values: `yes` | `no` | `no-stamp-exists`. **The correct value on every skill row is one of the
last two; `yes` is unreachable, because the stamp does not exist.**

| `verification_proven` | Rows of 136 | Row class | Evidence |
|---|---|---|---|
| `no-stamp-exists` | **7** | no evolution/lineage/A-B involvement at all — planted rows, nothing to verify against | `skills` 21 cols, none verification-ish (`information_schema`, 2026-12-02); `SkillRepository.create` `repository.py:177-232` writes no stamp |
| `no` | **129** | on an evolution path — `generation>0` OR `lineage_origin='evolved'` OR an edge in `skill_lineage` OR an `skill_ab_tests` row on its group | the writers in §7.3 write no stamp; therefore verification is **UNPROVEN** by construction |
| `yes` | **0** | — | would require a stamp that does not exist |

Per-row `verification_proven` + its `file:line` evidence string are both in the CSV. **The 129
`no` rows split 53 / 5 / 4 / 67 across covered / relocated / duplicate / none-of-the-four — i.e.
the audit does not discriminate within the candidate set; it invalidates the whole set's
"verified" pretence equally.** That is the finding: *every* evolution-born skill in this store
carries an unproven verification claim, whether or not it is a reclaim candidate.

### 7.6 What this means for `covered-by-surviving-row`

The 53 "covered" rows are covered **by generation order**, not by a verified carry-over record
(§4: 20 of 52 drop headers). **The basis stands as a generation fact; it does not stand as a
verification claim.** A curator ruling on these rows must not treat "a higher generation exists" as
"the higher generation is verified better".

---

## 8. Method, reproducibility, fences

**Every number is produced by a single re-runnable SELECT.** The CSV is written by one `\copy`,
so the doc and the CSV cannot drift: the counts in §3 come from `collections.Counter` over the CSV
itself, not from a hand-typed table.

Reproduction recipe (SELECT-only, read-only txn):

```sql
SET default_transaction_read_only = on;
SET statement_timeout = '600s';
BEGIN READ ONLY;
-- population
WITH pairpop AS (
  SELECT ab_test_group FROM skills
  WHERE is_active AND ab_test_group IS NOT NULL
  GROUP BY 1 HAVING count(*) >= 2)
SELECT ... -- the exact producing \copy is reproduced in S3-curation-candidates.csv's header set and in the lane note below
COMMIT;
```

**Production note.** The CSV's 25 columns are `id, name, project_id, is_active, status, generation,
lineage_origin, ab_test_group, in_union, in_pair, population, basis, basis_scope, basis_evidence,
coverage_corroboration, conditional_basis, conditional_note, verification_proven,
verification_evidence, guard, total_selections, total_applied, use_ever, content_sha16, content_len`.
`basis_scope` records WHICH predicate proved the basis; `conditional_basis` records the E-6-dependent
future basis without polluting the today-frame; `guard` records the DS-44 refusal.

Identity keys: `coalesce(project_id,'')` so a NULL project does not fragment a family; content
identity: `left(encode(sha256(convert_to(content,'UTF8')),'hex'),16)`; `ab_test_group`: NULL and
`''` are both "no group", with `''` flagged explicitly as the degenerate 27th cluster.

**Fences held — all of them:**
- **STAGED only**, no live promote. **DB was SELECT-only** (`SET default_transaction_read_only = on`
  + `BEGIN READ ONLY`); **zero writes of any kind** to any skill/A-B/lineage/usage row.
- No config or managed-key writes, no allow-list or grant changes, no `agents/*` edits
  (the two deliverables live under `.agents/shared/planning/`).
- `umask 077`; `PGPASSWORD` loaded inside a subshell from `/home/nea/agents-ensemble/.env` and
  **never printed**; no secret appears in any output, this doc, or the CSV.
- **Never bare `env`** — no `env` invocation at all; ambient `POSTGRES_*` scrubbed per-variable.
- **No `#` inside a backslash continuation** — the SQL files carry no `\` continuations.
- Bash ≤600 s (one 900 s **pre-authorized** read-only SELECT census raise consumed, §9).

---

## 9. What the curator/Emperor gets

1. **57 rows** with a ruled house basis and **no A/B guard** → reclaimable now (53 covered,
   3 duplicate, 1 relocated).
2. **5 rows** with a basis but **blocked by DS-44** (live unresolved A/B arm) — 4 relocated,
   1 duplicate. Blocked, not refused forever: they unblock when their test resolves.
3. **10 rows** with no basis *today* that become `covered-by-surviving-row` the moment E-6 crowns
   their higher-generation descendant (§3 conditional frame) — unguarded, so only the crown is
   missing.
4. **16 unguarded rows with NO basis and NO conditional path** — 7 already-inactive gen-0
   `captured`/`imported` (hygiene no-op), 3 `-rejected-` already correctly retired, and **6 that
   need their own ruling**: `base-head-failing-set-parity` g90, `binary-embedded-sql-census-and-prefix-trap` g1,
   `group-chat-room-surface-pg-probe-harness` g1, `marker-keyed-lane-drift-sanction-rescope` g1,
   `test-pack-execution` g1 (**`is_active=true`, 89 usage rows — the live tip of the 3-generation
   `54debc61` family**), and `test-pack-execution` g2 (`7491409a`, that family's inactive tip).
5. **48 rows** that are live A/B arms with no basis (22 of which are E-6-conditional as well) —
   **the E-6 winner decision's material**, not a curation target.
6. **`now-false`: 0 asserted / UNKNOWN** — the only honest answer from a read-only pass, because
   the falsity of a body cannot be measured without a curator's read against live code.
7. **The stamp finding**: the skill subsystem has **no verification column at all**, so every
   evolution-born row's "verified" is decoration — the exact POK-on-merge lesson, one layer down,
   with **21 of 74 resolved tests crowning a winner that is no longer an active skill row** as the
   measured consequence.

## 10. Corrections this lane issues against its own inputs

| Claim | Source | Status |
|---|---|---|
| "21 served to both variants" | R4 census, `decisions.md:707` | **NOT REPRODUCED** on 2026-12-02 — best of six definitions is 18. Do not restate as live. |
| "27 stranded A/B pairs" | R4 / C-6 | **26 real + 1 empty-string phantom cluster.** Population is 26 groups / 52 rows. |
| "2 identical-content families" | R4 | **1** among active rows; 2 only if inactive siblings count. |
| "941 rows / 79 / 129/130" | watch #22, 2026-12-01 | moved to **948 / 81 / 133 / union 134**. |

**And six corrections against my OWN first pass**, recorded because a self-correction that is not
written down is a reproducibility hazard:

| My first-pass claim | Corrected | Why it was wrong |
|---|---|---|
| `covered-by-surviving-row` = 52 | **53** | I scoped "surviving row" by `(name, project_id)`; lineage coverage crosses name changes (`e487158e`). |
| reclaim union = 61; 56 unguarded | **62; 57 unguarded** | follows from the `+1`. |
| "none of the 11 orphans has an active descendant" | **10 of 11** | `e487158e` has 2 active descendants at depth 2, across a name change. |
| "22 chain heads, every one `ab_testing`" | **28 heads: 27 `ab_testing` + 1 `active`** | I counted only the heads the conditional rows could reach and then over-generalised. |
| `test-pack-execution` g1 sits in a "6-generation family" | **3-generation family, project `54debc61`** | I grouped the 13 same-NAME rows across projects; `(name, project_id)` is the identity key. |
| `_evolve_fix_corrective` writes `status="ab_testing"` | **`status="active"`** | I said "same shape" without reading its field block. |
| `in_union` derived from `status <> 'active'` only | derived from `is_active=false OR status<>'active'` | the first form missed the single `(f, active)` desync row. |
