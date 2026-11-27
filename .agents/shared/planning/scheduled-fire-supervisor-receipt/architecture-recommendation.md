# DESIGN OF RECORD v5 — Scheduled-Fire Supervisor: False Terminalization Fix

**Artifact type:** design-of-record (analysis + design). NO production code, NO tests, NO commits.
**Author:** Architect (agents-ensemble)
**Revision:** **v5** — a MERGE of the structurally-intact v4 base document with the design gate's precise gap list (5 absent items, 2 internal inconsistencies, 6 partial items, 3 new verification findings) — **plus the DESIGN GATE #2 CLOSURES** (B1–B5 / DG-N1 / DG-N2 / DG-N4 / Q-c), applied to the body by the implementer's step 1 and recorded in §0.3.
**Base document merged:** `/tmp/architect-sched-supervisor-design-v4.md` — 82,729 B, 1,063 lines, sha256 `1363edb18d07365d64a1301e34620b85aba4185ed713300ec1d4f20614815077`, mtime 2026-11-27T01:13:10Z. Structurally intact (clean trailing newline; 48 fences anywhere / 44 at line-start, both even; ends on a complete Appendix B table). **Its content is kept, not re-derived** — §0.3 lists exactly what was kept and why.

## 0. PROVENANCE, TIP STATE, AND THE MERGE LEDGER

### 0.1 The observed tip — ⚠ IT MOVED TWICE SINCE v4 WAS CUT

```
cd /home/nea/ensemble-src-wt-sched-supervisor && git rev-parse origin/latest
→ 55c9d5a10aa3c5f4b747fb785d660a060d5a4e06   ← origin/latest AT THE MERGE (see the MEASURED NOTE below)
HEAD (fix/scheduled-fire-supervisor-receipt)
→ c76e77801bc036ae66711730f19a52356810a79c   ← the MERGE commit (parents 44853186e + 55c9d5a10)
merge-base HEAD origin/latest
→ 55c9d5a10aa3c5f4b747fb785d660a060d5a4e06
git log --oneline 44853186e..origin/latest | wc -l
→ 7
git log --oneline 44853186e..HEAD | wc -l
→ 8   (the 7 from origin/latest + the merge commit itself)
```

**The branch base WAS `44853186e`; the branch has since MERGED `origin/latest` `55c9d5a10`.** HEAD is now the **merge commit** `c76e77801…` (parents `44853186e` + `55c9d5a10`), so the branch base and the merge-base are now the same commit — the branch's divergence from `origin/latest` is **closed** (0 commits behind `55c9d5a10`; **8** commits ahead of the OLD base `44853186e`). `origin/latest` at `55c9d5a10` = `chore(release): bump version to v0.31.62` on top of the tool-usage digest merge `f9f17323e`.

> ⚠ **MEASURED NOTE (DG-N4) — the local `origin/latest` tracking ref has ADVANCED since this merge.** At the time of this re-stamp the local ref read **`4155e7d06e10bb9ea66198c3cc284d89194572a8`** (`chore(release): bump version to v0.31.63`), which is **27 commits past `55c9d5a10`** and IS a descendant of it (`git merge-base --is-ancestor 55c9d5a10 4155e7d06` ⇒ rc=0). **This lane did NOT fetch it and does NOT depend on it**: the branch merged `55c9d5a10` deliberately, the merge-base is `55c9d5a10`, and **every production line citation in this document was verified against `55c9d5a10`** (§9.7, Appendix B). The provenance block above therefore states the **merge-time** `origin/latest` (`55c9d5a10`) — the commit this branch actually merged and the commit the citations were re-verified against.

**Citation-drift assessment (measured, not assumed).** The lane surface was diffed between the two shas:

```
git diff --stat 44853186e 55c9d5a10 -- <lane surface>
→ .agents/tester/PACKS.md  |  17 +++-
→ scripts/upgrade/stage.sh | 237 +++++++++++++++++++++++++++++++++++++++++++++--
→ 2 files changed, 245 insertions(+), 9 deletions(-)
```

⇒ **Every lane-surface file except `scripts/upgrade/stage.sh` AND `.agents/tester/PACKS.md` is BYTE-IDENTICAL between `44853186e` and `55c9d5a10`**: `daemon/sources/adapters/scheduler.py`, `daemon/repositories/source/{repository,models}.py`, `daemon/services/scheduled_fire_supervisor.py`, `daemon/services/execution_receipt.py`, `daemon/manager.py`, `daemon/api.py`, `daemon/repositories/{task,job_queue,message_queue,instance,infra}/…`, the three test files, both pack scripts, `daemon/migrations/versions/…`. **Every PRODUCTION line citation in this document therefore holds at BOTH shas.** The two exceptions are both NON-production: `stage.sh` (the release script — §9.4) and `PACKS.md` (the tester's pack registry — the two lane pack rows MOVED from lines 317 and 318 (the OLD base `44853186e`) to `:329`/`:330` after the `origin/latest` merge `4155e7d06` (branch HEAD `84124b57a`), see B2). The `PACKS.md` row citations in this document are re-stamped to `:329`/`:330` (B2) — those are the numbers at the branch's HEAD `84124b57a`.

**Branch state:** `git status --porcelain --untracked-files=all` on the worktree → **one untracked file** — this document — and nothing else (the tree is otherwise clean at `c76e77801`). This document was landed by the implementer's **commit #1** of the series (§9.6).

### 0.2 The label-collision note (read before §1 and §10)

This document now carries **five** label families that collide by construction:

| Family | Where | What it means |
|---|---|---|
| **`R1`–`R8`** | §1.1 | **v3 CLAIM ids** (the refuted v3 claims). NOT ratifications. |
| **`R-A` / `R-B` / `R-C`** | §10 | **RATIFICATIONS** (the gate's three, verbatim). **These are the labels to quote.** |
| **`N1`–`N10`** | §6.7 (§8 of v4) | **"What this does NOT fix"** items (v4's own numbering, carried forward). ⚠ These are **§6.7's** N-list — **NOT** the Design Gate #2 closure ids below. |
| **`B1`–`B5` / `N1` / `N2` / `N4` / `Q-a` / `Q-c`** | §0.3 | **The DESIGN GATE #2 CLOSURE ids.** ⚠ **THEY COLLIDE BY CONSTRUCTION** with §6.7's v4 `N1`–`N10` (and with a third, pre-existing use of "N4" — the *marker-discipline* rule, renamed below). ⇒ **In the BODY the gate's ids are always cited with the `DG-` prefix** (`DG-N1`, `DG-N2`, `DG-N4`); §6.7's items are always cited as **`§6.7 N1`–`N10`**. The two families **never** share a meaning. |
| **"the marker-discipline rule"** (was: "the N4 marker discipline") | §2.4, §2.5 | The house rule that **each failure class gets its OWN marker** (never a shared literal). Renamed from "the N4 marker discipline" so that bare "N4" means **only** the §0.3 closure. |
| **`NV1` / `NV2` / `NV3`** | §0.4 | **The three NEW verification findings** of this merge (the commission's "N1/N2/N3"). Renamed `NV*` so they are never mistaken for the `N1`–`N10` list. |
| **`I1`–`I7`** | §2.0 | Invariants. **`INVARIANT R`** = §4. **`INVARIANT L`** = the legacy-`queued` bound (§6.1). **`INVARIANT V`** = the verdict ordering (§3.2). |

**The commission's N1/N2/N3 ⇒ this document's NV1/NV2/NV3.** The commission's "adding N3" (gate item 16) refers to the v4 **not-fixed** list's N3 (cancelled-vs-failed) and is honoured in §10.2.

### 0.3 ★ THE MERGE LEDGER — what changed from v4, and what was kept

**KEPT from v4 (unchanged, because it is already correct):**

| Kept | Why |
|---|---|
| The ENQUEUE-GRACE treatment (v4 §1.2 "(i)": "The deadline's verdict role is removed (it never was one). Its selection role is retained as the enqueue-grace"; v4 §9.1) | It is the single most important correction in the lineage and it is ratified (§10.4). |
| The "(i)+(iii)+(iv)-AS-ONE-UNIT" statement (v4 §1.4 L64; "(iii) is a PREREQUISITE") | Proven from three independent directions in v4; the gate requires (iii) and (iv) to ship together. |
| The terminalized-row exclusion as **"drop from the re-drive-eligible subset", NOT from the SELECT** (v4 §2.3 / §9.2) | Removing it from the SELECT freezes the lie — the heal is driven *from* the candidate loop. **v5 gives this an implementation:** the new `supervisor_terminalized_at` marker (§2.3). |
| The MessageQueue leg of the classifier (v4 §2.1 Change 1) | It is the counter-path-B signal the JobItem needle cannot see. |
| The approach comparison (A service-side probe rejected as the spine but its MessageQueue leg adopted; B guard-inside-the-claim accepted as the enforcement spine; C delivery-ledger column rejected for this release, right long-term shape) — Appendix A | The comparison is sound; v5 adds the C-shaped column only as the `supervisor_terminalized_at` marker, NOT as the attempt-stamp (which would cost a fire-path write). |
| Both follow-ups (the legacy `queued` rows; the `closed` flag lie at `execution_receipt.py:57`) | Both are carried forward verbatim in §6.1 and §6.7 (N2). |
| The migration filename `20261127_000001_add_schedule_execution_redrive_columns.sql` (sorts after `20261124_000001`) | Verified: `git ls-tree --name-only 44853186e daemon/migrations/versions/ \| sort \| tail -1` → `20261124_093000_add_pok_ledger_gate_chain_unique_index.sql`; `20261127_000001…` sorts last ⇒ it becomes the derived `KNOWN_SCHEMA_GEN` (§9.4). |
| v4's §8 "WHAT THIS DOES NOT FIX" table (N1–N10) | Carried as §6.7, with N3 additionally surfaced in the honesty section (§10.2) per gate item 16. |
| v4's §9 residual risks (R1–R8), §6 hazards (H1–H7), §6 fencing table, §2.5 log-demotion adjudication | All re-verified at the tip in this merge (Appendix B) and retained. |

**CHANGED / ADDED by this merge:**

| # | Gate item | Action | Lands in |
|---|---|---|---|
| A1 | The 19-item disposition table | **ADDED** | §5 |
| A2 | The verdict-aware write + the `fire_began` contract | **ADDED** (`fire_began` appeared 0× in v4) | §2.7 |
| A3 | The acceptance frame, verbatim | **ADDED** | §7 |
| A4 | The three ratifications R-A / R-B / R-C, verbatim (+ the enqueue-grace ratification + the ×3 multiplier left open) | **ADDED** | §10 |
| A5 | "WHAT YOU DID NOT VERIFY" | **ADDED** (v4's §8 is a DIFFERENT section — "WHAT THIS DOES NOT FIX") | §10.3 |
| F1 | `_RECEIPT_OPEN_STATES` "FOUR consumers" vs FIVE enumerated | **FIXED** (both occurrences: v4 L341 and v4 L401) | §2.2, §6.3, Appendix B |
| F2 | por_b4's 53 declared "unchanged" | **FIXED** — **BOTH** packs re-stamped | §8.3, §9.5 |
| P1 | Classifier states | **RECONCILED** to the gate's vocabulary + one documented sixth state (BEGAN) — **now RATIFIED** (B1) | §3.1, §3.2 |
| P2 | The three-source resolver | **SPELLED OUT** (`resolve_execution_delivery(execution_id, job_item_id=None)`) | §2.1 |
| P3 | The signature | **CHANGED** to keyword-only-with-default + the call-site ledger | §2.8 |
| P4 | The migration | **EXPANDED** to BOTH columns + the dual-driver header + the DOWN posture + both ALTERs + model/`to_dict` + ROLLBACK_SAFE + KNOWN_SCHEMA_GEN | §9 |
| P5 | The test list | **REPLACED** with the commission's FIVE-CLAUSE smallest test + the additions | §8 |
| P6 | Honesty | **SOFTENED** claims + N3 surfaced + the `674/day → ~1/fire` caveat | §10.2 |
| NV1 | The Task table is `task` (singular) | **FOLDED IN** — every SQL fragment says `task` | §2.1, Appendix B |
| NV2 | The receipt's `task_id` handle is never populated in production | **FOLDED IN** — `schedule_executions.task_id` is a DEAD END as a classifier signal | §2.1, §3.3 |
| NV3 | `record_execution_complete` is a THIRD unguarded status writer in the fire path | **FOLDED IN** — all three writers enumerated | §6.6 |

**CHANGED / ADDED by the DESIGN GATE #2 CLOSURES** (the gate re-read this document against the tip and returned **NINE** closures — the five **B1–B5**, plus **N1** (the attempt cap), **N2** (the malformed-JSON path), **N4** (the §0.1 provenance re-stamp) and **Q-c** (the §2.9 skip); each is now applied IN THE BODY, not just recorded here):

| # | Closure | What changed | Lands in |
|---|---|---|---|
| **B1** | The **six-state** classifier vocabulary (`LIVE` / `LANDED` / `DEAD` / `BEGAN` / `NO_DELIVERY` / `UNKNOWN`) | **RATIFIED by Design Gate #2.** `BEGAN` is no longer framed as a *disagreement with the gate* — it is the ratified sixth state, in the same vocabulary as the other five, with the disposition **SKIP**, counted as **`skipped_delivery_began`**, and the anti-second-delivery duty it carries (MQ terminal + Task/JobItem GC'd under `daemon/services/instance_lifecycle.py:5701`'s Task hard-delete). §11.1 is re-stamped from "the gate's list is INCOMPLETE" to "RATIFIED". | §2.1.1 (`LineageVerdict`), §3.1, §3.1.1, §3.2, §5 (P1), §8.3 (test (f)), §10.1, §11.1 |
| **B2** | The `PACKS.md` pack-row citations | **RE-STAMPED lines 317/318 → `:329`/`:330`** (verified at the branch HEAD `84124b57a`, i.e. after the `origin/latest` merge `4155e7d06` shifted the two rows by one line again; the rows were at **lines 317 and 318** at the OLD base `44853186e`). `.agents/tester/PACKS.md` is **carved OUT** of §0.1's blanket "every lane-surface file except `stage.sh` is BYTE-IDENTICAL" claim — it MOVED between the two shas (`git diff --stat 44853186e 55c9d5a10 -- .agents/tester/PACKS.md` → `1 file changed, 14 insertions(+), 3 deletions(-)`). | §0.1, §5 (item 8), §8.1, §8.3, §9.5, Appendix B |
| **B3** | The **false** base-vs-tip `stage.sh` contrast in §9.4 | **DELETED and replaced with the measured truth:** `scripts/upgrade/stage.sh:382-420` is **byte-identical** at `44853186e` and `55c9d5a10` (`diff` of the two ranges ⇒ rc=0) and the `exit 78` derive-refusal fires at **BOTH** (`:413`) unless `ENSEMBLE_ROLLBACK_SAFE` is set EXPLICITLY. The **tip-only** item is the `KNOWN_SCHEMA_GEN` **manifest stamp** line — `:1093` at the tip, `:884` at the base. The old text claimed that the base merely recorded the flag while the tip gated on it — **that claim was false**. | §9.4, Appendix B |
| **B4** | Leg (B)'s floor slack | **RATIFIED by Design Gate #2 (Q-a).** Leg (B)'s floor is `enqueued_at >= _naive_utc(lookback_cutoff) − timedelta(hours=1)` — a **1 h** slack, no longer a *recommendation*. The slack converts §11.2's edge-of-window hazard from "the implementer's call" to a pinned contract, and test (t) now pins the straddle. | §2.1.1 (leg B + the floors table), §8.3 (test (t)), §11.2 |
| **B5** | The implementer-facing gaps in the resolver | **FILLED IN:** leg (C) now `SELECT`s **`Task.created_at`** and orders by it (`col(Task.created_at).desc()`) so "the newest Task decides" (§3.2 STEP 1) is actually implementable; and **`_naive_utc`** and **`_LINEAGE_LIMIT`** are now **defined in the document** (helper body + constant value) so the implementer need not invent them. | §2.1.1 (leg C + the helper/constant definitions) |
| **N1** (`DG-N1`) | The attempt cap was checked in Python, not in the UPDATE | **MOVED INSIDE the atomic statement:** `claim_execution_redrive`'s `UPDATE` now carries `.where(col(ScheduleExecution.redrive_attempts) < max_redrive_attempts)` — the cap bound lives in the **WHERE clause of the same statement** that spends the stamp, so the decision and the bound commit as one atomic unit. | §2.4 |
| **N2** (`DG-N2`) | The `->>` JSON path can raise on SQLite | **THE PORTABLE PREDICATE IS NOW PRIMARY — ON BOTH ENGINES.** `CAST(metadata AS VARCHAR) LIKE '%<execution_id>%'` is the **primary** leg-(B) predicate on **both** engines (it parses no JSON, so it **cannot** raise); `->>` is **secondary / PG-only** (never evaluated on SQLite). A malformed-JSON `message_metadata` row on SQLite **MUST NEVER raise `OperationalError`** — the resolver would otherwise go `UNKNOWN` and the execution would be skipped forever. | §2.1.1 (leg B), §11.3 |
| **N4** (`DG-N4`) | §0.1's provenance block was stale | **RE-STAMPED** to the current state: HEAD = **`c76e77801…`** (the merge commit; parents `44853186e` + `55c9d5a10`), merge-base = **`55c9d5a10…`**, `origin/latest` at the merge = **`55c9d5a10…`**. The old "7 commits ahead" sentence is reworded to the truth (the branch base WAS `44853186e`; the branch has since merged `origin/latest` `55c9d5a10`; HEAD is that merge commit). | §0.1, Appendix B |
| **Q-c** | §2.9's optional `job_item_id` adoption | **RATIFIED: the adoption is SKIPPED.** `advance_execution_redrive_dispatched` keeps **`job_item_id=None`** — the re-drive path does **NOT** write the handle. Test (s) pins the **NULL** contract. §2.9, §2.8's call-site ledger, §5 item 19 and §9.6's commit series all say so. | §2.8, §2.9, §5 (item 19), §8.3 (test (s)), §9.6 |

### 0.4 The three new verification findings (NV1–NV3), quoted from the tip

**NV1 — the Task table is `task` (SINGULAR).** `daemon/repositories/task/models.py:171` → `__tablename__ = "task"`. **Every SQL fragment and table reference in this document says `task`, never `tasks`.** (Verified at `44853186e`; identical at `55c9d5a10`.)

**NV2 — ★★ the receipt's `task_id` handle is NEVER populated in production.** `daemon/sources/adapters/scheduler.py:1832-1840`:

```python
            task_id: str | None = None
            task_repo = getattr(self._manager, "_task_repo", None)
            if task_repo is not None and job_item_id:
                task = await self._call_repo(
                    getattr(task_repo, "get_by_work_id", None), job_item_id
                )
                tid = getattr(task, "id", None)
                if isinstance(tid, str):      # ← :1839  ALWAYS FALSE
                    task_id = tid
```

`Task.id` is an **INTEGER** primary key — `daemon/repositories/task/models.py:195` → `id: int | None = Field(default=None, primary_key=True)`. The `isinstance(tid, str)` guard at `:1839` therefore **never passes**, so `task_id` is always `None` and `schedule_executions.task_id` is **never written by the production path**. ⇒ **`schedule_executions.task_id` is a DEAD END as a classifier signal.** The classifier must key on the **delivery lineage** (the JobItem needle / the MessageQueue metadata / the Task by `work_id` + `instance_id`) and on **nothing** that depends on that handle. (The `job_item_id` handle IS alive — written at `repository.py:1411`, the sole writer.)

**NV3 — `record_execution_complete` IS A THIRD UNGUARDED STATUS WRITER IN THE FIRE PATH.** `daemon/repositories/source/repository.py:1292-1326`. Its write block (`:1318-1320`) sets `status` / `error_message` / `completed_at` and **NEVER `instance_id`**; its only guard is the legacy carve-out at `:1312-1316` (a generic `failed` must not clobber `failed-to-dispatch`). It joins `record_execution_failed_to_dispatch` (`:1455-1491`) and the supervisor's `terminalize_execution_redrive_failed` (`:1746-1763`) as a third path that can move a receipt row's `status` without a receipt-shaped allow-list. **All three are enumerated in §6.6** wherever this document reasons about which statuses can be written where.

---

## 1. WHAT CHANGED FROM v3 AND WHY; WHAT WAS KEPT FROM v4 AND WHY

### 1.1 Corrections traced to the refutation (v4 §1.1 — KEPT VERBATIM; the `R1`–`R8` are v3 CLAIM ids, NOT ratifications)

| # | v3 claim | Verdict | v4 correction | Evidence |
|---|---|---|---|---|
| **R1** | "A genuine `failed-to-dispatch` NEVER carries a `job_item_id`; the write can only happen BEFORE any dispatch receipt write and before any delivery exists." | **REFUTED — two ways** | The status has a **second production writer that keeps handles** (`terminalize_execution_redrive_failed`, `repository.py:1756`, callers `supervisor.py:578` and `:611`). And `enqueue_message_job` **commits the Task + MessageQueue at `instance_messaging.py:3119` BEFORE the JobItem enqueue at `:3750`**, so a raise there yields `failed-to-dispatch` **over a committed delivery**. | `repository.py:1746-1763`; `instance_messaging.py:3119` then `:3750`; `job_queue_service.py:1468/1488/1515/1529/1617/1642/1656` |
| **R2** | "The discriminator is sound in the positive direction: `job_item_id IS NOT NULL` ⇒ the fire began." | **SURVIVES, but is a WEAK test** | Retained as a fast path only. v4's authority is the **lineage verdict**, never the column. | `repository.py:1411` (sole `job_item_id` writer) |
| **R3** | "`job_item_id IS NULL` ⇒ the fire never began" (used as the never-began class) | **REFUTED** | `advance_execution_redrive_dispatched` (`:1686-1744`) **never writes `job_item_id`** ⇒ a successfully re-driven row is `dispatched` with a REAL delivery and a NULL handle. v4 removes the column from the classifier entirely. | `repository.py:1716-1743` — writes status/outcome/instance_id/completed_at only |
| **R4** | "The probe's lower bound must be the candidate's own `triggered_at`." | **REFUTED — it only DROPS evidence** | `{JobItem: created_at >= triggered_at}` is a strict subset of the current window ⇒ it can never recover evidence the current probe loses. v4 **removes the floor entirely**: the needle alone identifies the execution, the time bound is scan cost only. | `repository.py:1814`; `scheduler.py:3507` (fresh UUID4 per fire) |
| **R5** | v3's motivating scenario: "a >24h fire with a lost receipt write being re-driven." | **CANNOT ARISE** | A fire strictly older than the lookback is never selected (`:1610`). v4 drops the scenario. | `repository.py:1610` |
| **R6** | "`execution_id = str(uuid.uuid4())` (`scheduler.py:854`)" | **MISATTRIBUTED** | `:854` is `manual_trigger`. The SCHEDULED path mints at **`:3507`** (`_emit_scheduled_message`). | `scheduler.py:3507` vs `:854` |
| **R7** | "The fire's delivery lineage is findable by the JobItem needle." | **INCOMPLETE** | v4 adds the **MessageQueue row** — committed WITH the Task at `:3119`, so it **survives JobItem-creation failure** (counter-path B). | `instance_messaging.py:2766` (`message_metadata=metadata or {}`), `:2746` (`source=source` → `'scheduler'`) |
| **R8** | The 180 s deadline should be **kept as a candidate-scan bound** (v3 §9 decision 1). | **CONFIRMED, and STRENGTHENED** | v4 proves the age bound is **load-bearing** — it is the only thing standing between the classifier and the **in-flight-enqueue window** (§9.1). It is retained and **re-labelled the enqueue-grace**. | `scheduler.py:3007` (the `triggered` callback fires BEFORE the enqueue at `:3418`) + `daemon/sources/registry.py:604-618` (`loop.run_in_executor` at `:613` — ⚠ the v4 citation says `registry.py`; the correct file is **`daemon/sources/registry.py`**, re-verified at the tip) |

### 1.2 The commission's spec items, corrected

| Spec item | Verdict | Correction |
|---|---|---|
| **(i)** "REMOVE the flat 180 s staleness deadline (`:66`)" | **🔴 DANGEROUS AS WRITTEN** | The deadline's **verdict** role is removed (it never was one). Its **selection** role is retained as the **enqueue-grace**, because a `triggered` row can exist while its enqueue is still in flight. See §9.1 of v4 / §10.1 of this document — this is the single most important correction in the lineage. |
| **(iii)** "Widen the open-state gate … WITHOUT widening the resurrection guard at `:1407`" | **CONFIRMED** | Implemented as a **separate, narrower constant** `_RECEIPT_CORRECTABLE_STATES`. **All three fan-out approaches left (iii) undone** — and A's counter-path-A fix silently depends on it (§1.4). |
| **(iv)** "Sticky terminalization: guard the write and drop a terminalized row from the candidate set" | **AMENDED** | "Drop from the candidate set" is implemented as **drop from the RE-DRIVE-eligible subset**, NOT from the SELECT — because the probe that heals a falsely-terminalized row is driven *from the candidate loop*. Removing the row from the select would freeze the lie. **v5 makes this implementable** with the new `supervisor_terminalized_at` marker (§2.3). |
| **(ii)** Log demotion | **CONFIRMED + adjudicated per site** | §2.5. Two sites are NOT demoted (`:242`, `:708`) and two are (`:366`, `:664`), with reasons. |
| Cap accounting | **CONFIRMED** | The count moves to the **acceptance** point; a new `redrive_attempts` column bounds the refusal loop. §2.6. |

### 1.3 What I deliberately KEPT from v3

| Kept | Why |
|---|---|
| The shared `_RECEIPT_OPEN_STATES` must not be widened in place | `:1407` is a resurrection guard (verified fact 1). All three workers independently reached the same conclusion. |
| The probe's `execution_id` metadata needle as the lineage key | It is the only signal that survives every counter-path, and it is written on **every** scheduled enqueue (`scheduler.py:3038-3048`). |
| `'queued'` must never be added to the candidate select | Verified: `'queued'` is in **neither** status arm (`:1598-1605`) ⇒ the legacy 48-row population is structurally outside the re-drive path. |
| The residual guard's placement at the claim | B's independent derivation: `advance_execution_redrive_dispatched` is too late, the select is too early. |
| The cap-accounting departure | Confirmed by the commission and by B's amendment A5. |
| The (iii)+(iv) ordering constraint | **Re-derived from three independent directions** (§1.4). |

### 1.4 🔴 The finding none of the three workers supplied: (iii) is a PREREQUISITE, not a companion

All three approaches fix the **forward** case (never write the false verdict again) and leave the **correction** case undone. That is fatal for two reasons:

1. **A's own counter-path-A fix does not work without (iii).** A claims the `landed` branch → `_heal_landed_receipt` → "closes the receipt to executed". But the heal gate is:
   ```python
   # repository.py:1557
   if execution.status not in self._RECEIPT_OPEN_STATES:
       return execution
   ```
   and `failed-to-dispatch` is **not** in that tuple. The heal **REFUSES**; the row stays falsely failed. A's approach requires (iii) and does not know it.
2. **Tonight's damage is already on disk.** The 48 legacy rows were written *before* any forward fix. Only the closing seams can correct them. C states it plainly: *"pre-existing false `failed-to-dispatch` rows have NULL ledger ⇒ guard inert ⇒ the 48-row backfill remains an ops call."*

⇒ **v5 ships (i)+(iii)+(iv) as one unit.** (iv) alone hardens the lie; (i) alone cannot correct it.

---

## 2. THE CORRECTED DESIGN

### 2.0 The invariant set

| ID | Invariant | Enforced at |
|---|---|---|
| **I1** | Liveness is a property of the **fire's own delivery lineage**, never of the session instance's status. | `_process_candidate` step (0); `_DEAD_INSTANCE_STATUSES` |
| **I2** | A fire that **began** is never re-driven, and never terminalized `failed-to-dispatch`. | lineage verdict + the claim's `NOT EXISTS` guard |
| **I3** | A fire that **landed** is closed to `executed` — by the callback, the heal, or the supervisor's own verdict. | `_RECEIPT_CORRECTABLE_STATES` |
| **I4** | A **closed** receipt is never rewritten — not by the callback, not by the heal, not by the supervisor. | conditional UPDATEs + rowcount checks |
| **I5** | The **resurrection guard** at `:1407` is byte-identical. | `_RECEIPT_OPEN_STATES` untouched |
| **I6** | The re-drive budget is spent only by a re-drive that **happened**. | `redrive_count` at acceptance; `redrive_attempts` at claim |
| **I7** | The legacy `'queued'` + NULL-instance population can **never** enter the re-drive path. | the select's status predicate |
| **I8** | **Exactly one** counter moves per tick: an ACCEPTED re-drive moves `redrive_count`; a REFUSED re-drive moves `redrive_attempts`; a landed/in-flight candidate moves **neither**. | §2.6 |

### 2.1 (i) — Liveness on the fire's own lineage

#### 2.1.1 The three-source resolver (gate item 1 + P2)

**Change 1 — new repository method** (`daemon/repositories/source/repository.py`, after `:1832`). The gate's name and signature are adopted verbatim: **`resolve_execution_delivery(execution_id, job_item_id=None)`**. It returns a **VERDICT OBJECT**, not a bare dict, because the verdict object is the ONLY source of the `fire_began` bool (§2.7).

```python
#: The delivery-lineage verdict states — the SIX-STATE canonical vocabulary
#: (LIVE / LANDED / DEAD / BEGAN / NO_DELIVERY / UNKNOWN), **RATIFIED by
#: Design Gate #2 (B1)**. See §3.1 for the table and §3.1.1 for BEGAN's proof.
class LineageVerdict(str, enum.Enum):
    LIVE = "live"                   # an in-flight delivery exists
    LANDED = "landed"               # a delivery RESOLVED (outcome: completed|error)
    DEAD = "dead"                   # a delivery DIED (JobItem dead)
    BEGAN = "began"                 # evidence exists but nothing resolved yet
                                    #   (canonical shape: MQ terminal + Task/
                                    #   JobItem GC'd ⇒ SKIP, skipped_delivery_began)
    NO_DELIVERY = "no_delivery"     # none of the three sources exists
    UNKNOWN = "unknown"             # the resolver raised


@dataclass(frozen=True)
class DeliveryVerdict:
    """The verdict OBJECT. ``evidence_nonempty`` is the ONLY legal source of
    the ``fire_began`` bool — never a receipt column (see §2.7)."""

    state: LineageVerdict
    outcome: str | None = None          # 'completed' | 'error' (LANDED only)
    evidence_nonempty: bool = False     # ⇒ the fire_began signal
    job_items: tuple[dict[str, Any], ...] = ()
    messages: tuple[dict[str, Any], ...] = ()
    tasks: tuple[dict[str, Any], ...] = ()
```

```python
    def resolve_execution_delivery(
        self,
        execution_id: str,
        job_item_id: str | None = None,
        *,
        lookback_cutoff: str | None = None,
    ) -> DeliveryVerdict:
        """THE THREE-SOURCE DELIVERY RESOLVER (gate item 1).

        Three sources, one verdict:

          (A) ``job_queue_items`` — the JobItem evidence.
                (A1) exact handle: ``job_id = :job_item_id`` (the JobItem PK ==
                     Task.work_id). INDEXED (primary key). NO FLOOR.
                (A2) the metadata needle:
                     ``CAST(job_metadata AS VARCHAR) LIKE '%<execution_id>%'``
                     with ``source='scheduler'`` and ``deleted_at IS NULL``.
                     NO FLOOR (gate item 2 — a floor DROPS evidence; see below).

          (B) ``message_queue`` — the counter-path-B evidence.
                The DB column is named ``metadata``; the ORM attribute is
                ``message_metadata`` — ``daemon/repositories/message_queue/
                models.py:74-77``. The PREDICATE is the PORTABLE needle
                ``CAST(metadata AS VARCHAR) LIKE '%<execution_id>%'`` on BOTH
                engines (it never parses JSON, so a malformed payload can
                never make it raise); the exact JSON path
                ``metadata->'scheduler'->>'execution_id' = :execution_id`` is a
                SECONDARY, PG-ONLY narrowing — on SQLite it RAISES
                ``OperationalError`` on malformed JSON (B5/DG-N2).
                Floor = ``enqueued_at >= :lookback_cutoff - 1h`` ONLY
                (never ``triggered_at - 60s``; the 1h slack is RATIFIED —
                B4/Q-a).

          (C) ``task`` — the turn evidence.
                (C1) via the MessageQueue: ``task.message_id =
                     message_queue.message_id`` — BOTH sides are TEXT
                     (``daemon/repositories/task/models.py:207``; the MQ PK),
                     so the join is TYPE-CLEAN on PostgreSQL.
                (C2) via the JobItem: ``task.work_id =
                     job_queue_items.job_id`` — a VALUE equality at the
                     enqueue site, NOT a foreign key.
                The resolver orders leg (C) by ``Task.created_at`` DESC, so
                the NEWEST Task row is ``t_new`` (§3.2 STEP 1) — the Task
                decides the turn, and it must be the newest one (B5).

        WHY (A) HAS NO FLOOR: the receipt write is FIRE-AND-FORGET on a
        ThreadPoolExecutor (``daemon/sources/registry.py:604-618`` →
        ``loop.run_in_executor`` at ``:613``), so a ``JobItem.created_at`` can
        PRECEDE the receipt row's ``triggered_at``. A floor derived from
        ``triggered_at`` (or from the lookback) drops exactly the evidence
        that proves the fire began — the v3 claim that was refuted (R4).

        THE CLAIM'S ``NOT EXISTS`` MUST USE THESE SAME THREE SOURCES (§2.4).
        """
```

```python
        from datetime import datetime, timedelta, timezone

        from sqlalchemy import String, and_, cast, or_

        from daemon.repositories.job_queue.models import JobItem
        from daemon.repositories.message_queue.models import MessageQueue
        from daemon.repositories.task.models import Task

        needle = f"%{execution_id}%"
        with Session(self.engine) as session:
            # ── LEG A — job_queue_items ──────────────────────────────────
            a_clauses = []
            if job_item_id:
                a_clauses.append(col(JobItem.job_id) == job_item_id)
            a_clauses.append(
                and_(
                    col(JobItem.source) == "scheduler",
                    cast(JobItem.job_metadata, String).like(needle),
                )
            )
            job_rows = session.exec(
                select(
                    JobItem.job_id, JobItem.instance_id,
                    JobItem.admission_state, JobItem.terminal_reason,
                    JobItem.created_at,
                )
                .where(col(JobItem.deleted_at).is_(None))
                .where(or_(*a_clauses))
                .order_by(col(JobItem.created_at).desc())
                .limit(_LINEAGE_LIMIT)
            ).all()

            # ── LEG B — message_queue ────────────────────────────────────
            # DG-N2 (B5) — THE PORTABLE PREDICATE IS PRIMARY, ON BOTH ENGINES.
            # `CAST(metadata AS VARCHAR) LIKE '%<execution_id>%'` never parses
            # JSON, so it can NEVER raise on a malformed payload, and it is
            # dialect-portable by construction. The exact JSON path is kept
            # as a SECONDARY, PG-ONLY narrowing — on SQLite it RAISES
            # `OperationalError: malformed JSON`, and `message_metadata` is a
            # free-form JSON column written by many call sites.
            # ⚠ A malformed-JSON metadata row MUST NEVER raise
            # `OperationalError` out of this leg: the resolver would go
            # UNKNOWN ⇒ that execution is skipped FOREVER (§10.3 V3).
            b_stmt = select(
                MessageQueue.message_id, MessageQueue.instance_id,
                MessageQueue.status, MessageQueue.processing_task_id,
                MessageQueue.enqueued_at,
            ).where(col(MessageQueue.source) == "scheduler")
            if lookback_cutoff:
                # B4 (RATIFIED, Q-a) — THE 1h SLACK. The floor is
                # `lookback_cutoff − 1h`, NOT `lookback_cutoff`: the receipt
                # write is fire-and-forget on an executor, so an MQ row can be
                # enqueued just BEFORE the cutoff while its candidate still
                # belongs to this sweep. The scan window becomes 25 h.
                b_stmt = b_stmt.where(
                    col(MessageQueue.enqueued_at)
                    >= _naive_utc(lookback_cutoff) - timedelta(hours=1)
                )
            b_stmt = b_stmt.where(
                cast(MessageQueue.message_metadata, String).like(needle)
            )
            # The secondary exact-JSON refinement is applied ONLY on
            # PostgreSQL (`message_metadata` is JSONB there; SQLite renders
            # it as TEXT). It NARROWS the portable primary — it never
            # replaces it, and it is never evaluated on SQLite.
            if self.engine.dialect.name == "postgresql":
                b_stmt = b_stmt.where(
                    MessageQueue.message_metadata["scheduler"]["execution_id"]
                    .as_string() == execution_id
                )
            msg_rows = session.exec(
                b_stmt.order_by(col(MessageQueue.enqueued_at).desc())
                .limit(_LINEAGE_LIMIT)
            ).all()

            # ── LEG C — task ─────────────────────────────────────────────
            msg_ids = [r.message_id for r in msg_rows if r.message_id]
            work_ids = [r.job_id for r in job_rows if r.job_id]
            c_clauses = []
            if msg_ids:
                c_clauses.append(col(Task.message_id).in_(msg_ids))
            if work_ids:
                c_clauses.append(col(Task.work_id).in_(work_ids))
            task_rows = []
            if c_clauses:
                task_rows = session.exec(
                    select(
                        Task.id, Task.work_id, Task.instance_id,
                        Task.status, Task.created_at,   # ← B5: created_at
                    )
                    .where(or_(*c_clauses))
                    # B5 — THE NEWEST TASK DECIDES (§3.2 STEP 1). Without this
                    # ordering the resolver cannot tell `t_new` from an older
                    # Task row, and the Task's authority over the turn (R-B)
                    # would be decided by an arbitrary row.
                    .order_by(col(Task.created_at).desc())
                    .limit(_LINEAGE_LIMIT)
                ).all()

        return _classify_delivery(job_rows, msg_rows, task_rows)
```

**★ THE TWO MODULE-LEVEL SYMBOLS THE RESOLVER REFERENCES — DEFINED HERE, NOT LEFT TO THE IMPLEMENTER (B5):**

```python
#: The per-source row cap. A JUDGEMENT CALL, not a measurement: the resolver
#: only needs the NEWEST few rows per source to decide the ladder in §3.2,
#: and the cap bounds the scan cost per candidate. 100 is deliberately
#: generous (one execution's lineage is a handful of rows) while still
#: bounding the worst case (a needle that matches many rows).
_LINEAGE_LIMIT = 100


def _naive_utc(iso: str | datetime) -> datetime:
    """Convert an aware ISO-8601 string (or a datetime) to a NAIVE-UTC datetime.

    ``MessageQueue.enqueued_at`` is stored as naive-UTC
    (``daemon/repositories/message_queue/models.py:83-85``) while
    ``lookback_cutoff`` is an AWARE ISO string (``supervisor.py:402``). This
    helper converts ONCE, at the boundary, so the comparison is exact on BOTH
    engines (a SQLite text-affinity comparison of an ISO string carrying a
    ``T`` separator and a ``+00:00`` suffix against the stored
    ``'YYYY-MM-DD HH:MM:SS.ffffff'`` is otherwise off at the boundary second).

    THE BODY (implement it exactly this way — the module needs
    ``from datetime import datetime, timezone``):

        if isinstance(iso, datetime):
            dt = iso
        else:
            dt = datetime.fromisoformat(str(iso))
        if dt.tzinfo is None:
            # A naive input is ALREADY UTC by house convention
            # (``MessageQueue.enqueued_at`` is naive-UTC).
            return dt.replace(tzinfo=None)
        return dt.astimezone(timezone.utc).replace(tzinfo=None)

    ⇒ the return value is ALWAYS naive, ALWAYS UTC, and never raises on the
    two shapes the caller actually passes (an aware ISO string, or a naive-UTC
    datetime).
```

**The three legs' floors, stated once (gate item 2):**

| Leg | Predicate | Floor | Why |
|---|---|---|---|
| (A) JobItem | exact handle OR `CAST(job_metadata AS VARCHAR) LIKE '%E%'` (+ `source='scheduler'`, `deleted_at IS NULL`) | **NONE** | The fire-and-forget receipt write can land AFTER the enqueue ⇒ `created_at` can precede `triggered_at` ⇒ any floor drops live evidence. |
| (B) MessageQueue | **`CAST(metadata AS VARCHAR) LIKE '%E%'` — PRIMARY, portable, BOTH engines** (+ `source='scheduler'`); the exact `metadata->'scheduler'->>'execution_id' = :execution_id` is a **SECONDARY, PG-ONLY** narrowing (B5/DG-N2) | **`enqueued_at >= :lookback_cutoff − 1h`** — the 1 h slack is **RATIFIED** (B4 / Q-a), not recommended | The gate's spec plus the ratified slack. The `triggered_at − 60s` floor is **removed**. The portable needle never parses JSON ⇒ a malformed `metadata` payload **cannot** raise `OperationalError` on SQLite (B5/DG-N2). ⚠ The edge-of-window hazard the bare floor created is **CLOSED** by the 1 h slack — §11.2. |
| (C) Task | `task.message_id = message_queue.message_id` OR `task.work_id = job_queue_items.job_id` | **NONE** (inherits (B)'s window only through the MQ join) | Type-clean on PG (TEXT = TEXT). The base's alternative join (`message_queue.processing_task_id = task.id`) is an **INT-vs-TEXT** hazard on PostgreSQL and is **not** used — see §11.4. |

**The `enqueued_at` comparison is bound as a NAIVE-UTC `datetime`, never as an ISO string.** `MessageQueue.enqueued_at` is naive-UTC (`models.py:83-85`) while `lookback_cutoff` is an aware ISO string (`supervisor.py:402`) ⇒ the helper `_naive_utc(lookback_cutoff) - timedelta(hours=1)` (B4's ratified slack) converts once, at the boundary, so the comparison is exact on BOTH engines (SQLite text-affinity comparison of an ISO string with a `T` separator and a `+00:00` suffix against the stored `'YYYY-MM-DD HH:MM:SS.ffffff'` is otherwise off at the boundary second). **`_naive_utc`'s body and `_LINEAGE_LIMIT`'s value are given verbatim in the helper block above (B5)** — the implementer does not invent them.

#### 2.1.2 `find_live_by_id` — the new, delivery-scoped liveness (gate item 12)

```python
    def find_live_by_id(self, execution_id: str, job_item_id: str | None = None) -> bool:
        """True iff THIS execution has an in-flight delivery right now.

        The DELIVERY-scoped liveness signal (the three sources, LIVE legs
        only). It is NOT a replacement for ``find_running_by_instance``
        (``daemon/repositories/task/repository.py:837``, called by the
        supervisor at ``supervisor.py:563``) — see the answer to gate item 12
        in §5.
        """
```

**Gate item 12 — ANSWER: `find_running_by_instance` is KEPT, alongside `find_live_by_id`.** They are different scopes and both are needed:

| Signal | Scope | Protects against | Verdict |
|---|---|---|---|
| `find_running_by_instance(instance_id)` (`supervisor.py:563`, `task/repository.py:837`, matches `Task.status == 'running'` ONLY) | the **INSTANCE** | a slow start on a **shared** instance — the running task may belong to a DIFFERENT fire (the instance is shared across fires) | **KEEP** — a conservative veto that the delivery-scoped signal cannot express |
| `find_live_by_id(execution_id)` (**NEW**) | the **DELIVERY** | a second delivery for THIS fire | **ADD** — the primary liveness signal |

Neither replaces the other; both run. The lineage verdict is evaluated FIRST (it is the authority); the instance-scoped slow-start veto remains as the conservative backstop for the instance-bearing leg.

#### 2.1.3 The probe gate loses `not instance_id`; handle-first; the Task decides the turn

```python
# BEFORE (tip) — supervisor.py:507-509
if not instance_id and self._source_repo is not None and hasattr(
    self._source_repo, "find_scheduler_delivery_evidence"
):

# AFTER — EVERY candidate, no instance gate
if self._source_repo is not None and hasattr(
    self._source_repo, "resolve_execution_delivery"
):
```

The instance gate is **deleted**. That deletion is the direct fix for tonight's defect: counter-path A's row is instance-bearing, so the probe was skipped and the instance-status leg killed it.

**"HANDLE-FIRST" (the gate's safe-to-implement list).** The resolver consults the receipt's **alive** handle FIRST — `job_item_id` is the JobItem's primary key, so leg (A1) is an **exact indexed hit** with no scan — and only then falls back to the needle (A2) and the other two sources. The **dead** handle (`task_id`) is never consulted (NV2).

**The probe is FAIL-CLOSED** (v4's change; the base's fail-open probe is the bug that let a probe outage re-open the second-delivery window):

```python
        try:
            verdict = await asyncio.to_thread(
                self._source_repo.resolve_execution_delivery,
                execution_id,
                candidate.get("job_item_id"),
                lookback_cutoff=lookback_cutoff,
            )
        except Exception as exc:  # noqa: BLE001 — fail CLOSED
            result.errors += 1
            result.skipped_lineage_unavailable += 1
            logger.error(
                "[SCHEDULED_SUPERVISOR_LINEAGE_READ_FAILED] execution=%s — the "
                "delivery-lineage read FAILED (%s: %s); the candidate is "
                "SKIPPED (fail closed: without a lineage verdict a re-drive "
                "is an unguarded second delivery)",
                str(execution_id)[:8], type(exc).__name__, exc,
            )
            return
```

**The verdict object is then read in the canonical order (INVARIANT V, §3.2): LIVE → LANDED → DEAD → BEGAN → NO_DELIVERY.**

#### 2.1.4 `_process_candidate` step (0) — the rewritten leg

```python
        # (0) THE LINEAGE VERDICT — runs for EVERY candidate (i).
        #     Liveness is a property of the FIRE'S OWN delivery lineage, never
        #     of the session instance's status: 'completed' is the REUSABLE
        #     between-turns state (instance/models.py:26), so an instance
        #     sitting at 'completed' says NOTHING about whether its fire
        #     delivered. That conflation is what terminalized the 63-minute
        #     fire.
        verdict = await self._resolve_verdict(candidate, lookback_cutoff, result)
        if verdict is None:
            return                      # UNKNOWN — fail closed (above)

        state = verdict.state

        if state == LineageVerdict.LIVE:
            result.skipped_delivery_in_flight += 1
            logger.info(
                "[SCHEDULED_SUPERVISOR_DELIVERY_IN_FLIGHT] execution=%s — the "
                "lineage shows an in-flight delivery; NOT re-driven, NOT "
                "terminalized (never double-drive a live delivery)",
                str(execution_id)[:8],
            )
            return

        if state in (LineageVerdict.LANDED, LineageVerdict.DEAD):
            # (i) + (iii): the delivery RESOLVED. Close the receipt to the
            # truth. The outcome rides the house's closed two-value vocabulary
            # ('completed' | 'error') — a genuinely failed delivery is
            # 'executed' + outcome='error', NEVER 'failed-to-dispatch'.
            await self._heal_landed_receipt(
                execution_id,
                verdict.outcome or "error",
                _handle_from(verdict),
                result,
            )
            # A refused heal (A.1: no instance handle) leaves the row OPEN —
            # and the candidate is STILL never re-driven here, because the
            # delivery DID land. The next sweep re-examines it.
            return

        if state == LineageVerdict.BEGAN:
            # The fire began but has not resolved. Neither re-drive (a second
            # delivery) nor terminalize (a lie). Re-examined next sweep.
            result.skipped_delivery_began += 1
            logger.info(
                "[SCHEDULED_SUPERVISOR_DELIVERY_BEGAN] execution=%s — the "
                "lineage shows the fire BEGAN but has not resolved; neither "
                "re-driven nor terminalized (re-examined next sweep)",
                str(execution_id)[:8],
            )
            return

        # state == LineageVerdict.NO_DELIVERY — the recovery intent.
        # Fall through to the re-drive path.
```

⚠ **The pre-v4 fall-through defect this closes.** At the tip, `supervisor.py:548-553` is:

```python
                if landed:
                    healed = await self._heal_landed_receipt(execution_id, landed, result)
                    if healed:
                        return
```

⇒ **if the heal returns `False`** (healer absent, or the heal raised, or the row was `None`), the LANDED row **falls through into the re-drive path** — a second delivery of a fire that demonstrably delivered. Under v5 the LANDED/DEAD branch **returns unconditionally**, whatever the heal's outcome. (The heal's refusal and its failure are reported, but neither re-opens the re-drive path.)

#### 2.1.5 The dead-lineage leg loses `'completed'`

```python
# BEFORE (supervisor.py:73)
_TERMINAL_INSTANCE_STATUSES = ("terminated", "completed", "error", "failed")

# AFTER
#: GENUINELY dead instance states — a re-drive against one is wasted work.
#: 'completed' is DELIBERATELY ABSENT: it is the REUSABLE between-turns status
#: (daemon/repositories/instance/models.py:26 — "Active but no in-flight work"
#: is 'waiting'; 'completed' is the post-turn resting state an instance leaves
#: the moment its next turn starts). Its presence here is what terminalized a
#: legitimate 63-minute fire as 'failed-to-dispatch'.
_DEAD_INSTANCE_STATUSES = ("terminated", "error", "failed")
```

and `:575` reads `if inst_status in _DEAD_INSTANCE_STATUSES:`.

**This leg is now a RE-DRIVE VETO, not a liveness verdict** — it is reached only after the lineage says `NO_DELIVERY`, so it can never override a delivery that exists.

### 2.2 (iii) — The truth must land

**A separate, narrower constant. `_RECEIPT_OPEN_STATES` stays byte-identical.**

```python
    #: Transient dispatch-phase states that a durable-handle write may advance.
    #: (repository.py:1376-1381 — UNCHANGED, byte-identical.)
    _RECEIPT_OPEN_STATES = (
        ExecutionStatus.TRIGGERED.value,
        ExecutionStatus.QUEUED.value,
        ExecutionStatus.DISPATCHED.value,
    )

    #: States a RECEIPT-CLOSING seam may advance to ``executed``.
    #: = _RECEIPT_OPEN_STATES + the supervisor's FALSE verdict.
    #:
    #: DELIBERATELY SEPARATE from _RECEIPT_OPEN_STATES, which has FIVE
    #: consumers (repository.py:1377 def + :1407/:1440/:1478/:1517/:1557 —
    #: ``git grep -n "_RECEIPT_OPEN_STATES" origin/latest -- '*.py'`` returns
    #: exactly SIX lines, all in repository.py):
    #:   :1407  upsert_execution_dispatched — THE RESURRECTION GUARD. "a late
    #:          dispatch callback can never resurrect a closed receipt." Widening
    #:          it would let a late fire-path callback resurrect an executed row.
    #:          MUST NOT BE WIDENED.
    #:   :1440  record_execution_never_started — already carries its own broader
    #:          allow-list; unaffected.
    #:   :1478  record_execution_failed_to_dispatch — already carries its own
    #:          broader allow-list; unaffected.
    #:   :1517  record_execution_terminal_by_job — the delivery-completed callback.
    #:          WIDENED HERE.
    #:   :1557  heal_execution_receipt_executed — the heal seam. WIDENED HERE.
    #:
    #: ONLY the two closing seams consume this constant. The three other
    #: consumers keep reading _RECEIPT_OPEN_STATES, untouched.
    #:
    #: ``never-started`` is NOT here: the fire produced NOTHING, so no delivery can
    #: correct it (pin test_rearm_semaphore_timeout_rearm_leaves_a_truthful_receipt
    #: asserts a never-started row stays never-started).
    #: ``executed`` is NOT here: a closed receipt is never rewritten (I4).
    _RECEIPT_CORRECTABLE_STATES = _RECEIPT_OPEN_STATES + (
        ExecutionStatus.FAILED_TO_DISPATCH.value,
    )
```

> **F1 — FIXED.** v4 said "FOUR consumers" in two places (the constant's docstring and the double-count proof) while enumerating **FIVE**. The correct count is **FIVE**. Both occurrences are corrected here and in §6.3 and Appendix B.

#### 2.2.1 ⚠ WHY the widening is load-bearing (gate item 3)

If the closing seams do **not** admit `'failed-to-dispatch'`, then:

1. the delivery-completed callback (`:1493`) skips the falsely-terminalized row (its guard is `status in _RECEIPT_OPEN_STATES`),
2. the heal seam (`:1530`) skips it too (its guard is `status not in _RECEIPT_OPEN_STATES` ⇒ refuse),
3. ⇒ **the marker never lands**: the row keeps resting at `'failed-to-dispatch'`,
4. ⇒ the row is re-selected by the candidate select on **every** tick (24 h ÷ 300 s = **288 ticks**),
5. ⇒ the supervisor re-probes, re-claims and re-terminalizes it 288 times — the exact "re-probed every 300 s ≈ 288 ticks" churn the gate names.

⇒ The widening is **not** cosmetic: it is the mechanism by which truth lands at all. Test **(l)/(m)/(r)** in §8 pin it.

#### 2.2.2 Both closing seams become conditional UPDATEs

```python
# record_execution_terminal_by_job — BEFORE (:1510-1528)
#   execution = session.exec(select(...).where(job_item_id == job_item_id)).first()
#   if execution is None: return None
#   if execution.status in self._RECEIPT_OPEN_STATES:
#       if not execution.instance_id: return execution
#       execution.status = ExecutionStatus.EXECUTED.value
#       ...

# AFTER — ONE conditional statement, rowcount-checked (I4)
with Session(self.engine) as session:
    stmt = (
        update(ScheduleExecution)
        .where(col(ScheduleExecution.job_item_id) == job_item_id)
        .where(col(ScheduleExecution.status).in_(self._RECEIPT_CORRECTABLE_STATES))
        .where(col(ScheduleExecution.instance_id).is_not(None))   # A.1
        .values(
            status=ExecutionStatus.EXECUTED.value,
            outcome=outcome,
            error_message=error_message,
            completed_at=datetime.now(timezone.utc).isoformat(),
        )
    )
    res = session.exec(stmt)
    session.commit()
    if res.rowcount == 1:
        logger.info("[EXECUTION_RECEIPT] closed job=%s outcome=%s", ...)
    # Return the row as before (re-read); the rowcount only decides the log.
    return session.exec(
        select(ScheduleExecution).where(
            col(ScheduleExecution.job_item_id) == job_item_id)
    ).first()
```

`heal_execution_receipt_executed` gets the identical treatment, keyed by `execution_id`, with `status.in_(_RECEIPT_CORRECTABLE_STATES)` and the A.1 handle predicate `instance_id IS NOT NULL` (the method's `instance_id` argument may supply it — see the existing `:1567-1568` backfill).

#### 2.2.3 The never-started handle fix (gate item 13)

```python
# BEFORE — repository.py:1448
                execution.instance_id = instance_id

# AFTER — "preserve or receive; never invent, never erase"
                execution.instance_id = instance_id or execution.instance_id
```

`record_execution_never_started` is the ONLY fire-path writer that touches `instance_id` (all the other writers never set it — see §6.6). With the fix, a `never-started` write can neither **fabricate** a handle (it only takes the caller's real one) nor **erase** an existing one. The gate's classification — **"modified — receipt write, not a firing decision"** — is carried into the fencing table (§6.6): this is a receipt write, and it does not change WHEN a wake is delivered.

#### 2.2.4 Why the widening is safe — the double-count proof (hazard 3)

`_RECEIPT_OPEN_STATES` has exactly the **FIVE** consumers above and is **unchanged**, so `:1407`, `:1440` and `:1478` are byte-identical. The two widened seams are reachable only by:

- the callback (`execution_receipt.py:53`, ONE production caller) — keyed by `job_item_id`, which is written at exactly ONE place (`:1411`, the instance-bearing dispatch path). ⇒ a **genuine** `failed-to-dispatch` row (the adapter's enqueue failure) has a NULL `job_item_id` and is **unreachable by the callback at any gate width**. Its truth is untouched.
- the heal (`supervisor.py:328-330`, ONE production caller) — driven only by a lineage verdict of `LANDED`/`DEAD`, i.e. only for a fire that demonstrably delivered. Closing such a row to `executed` is the truth, not a corruption.

### 2.3 (iv) — Sticky terminalization

**The write gets a DB-level conditional guard** (verified fact 2 — `terminalize_execution_redrive_failed` has NO allow-list and re-stamps `completed_at` on every call):

```python
#: States the supervisor may terminalize. An 'executed' row is NEVER here:
#: a closed receipt is never rewritten (I4).
_REDRIVABLE_RECEIPT_STATES = (
    ExecutionStatus.NEVER_STARTED.value,
    ExecutionStatus.FAILED_TO_DISPATCH.value,
    ExecutionStatus.DISPATCHED.value,
    ExecutionStatus.TRIGGERED.value,
)
```

**The signature changes** (gate item P3 / §2.8): keyword-only `fire_began` with a default, and a **rowcount-returning** result so the supervisor can tell a write from a no-op:

```python
    def terminalize_execution_redrive_failed(
        self,
        execution_id: str,
        reason: str,
        *,
        fire_began: bool = False,
    ) -> tuple[ScheduleExecution | None, int]:
        """Cap-exhausted / dead-lineage terminal write with a LOUD reason.

        VERDICT-AWARE (v5): the write carries the classifier's verdict, so a
        caller that KNOWS the fire began can never write the false verdict.
        ``fire_began`` is a KEYWORD-ONLY bool with a DEFAULT of ``False``:
        a caller that does not know the verdict still binds and writes NO
        verdict (the legacy, status-guarded behaviour).  See §2.7.

        Returns ``(row, rowcount)``. ``rowcount == 1`` ⇒ this call WROTE the
        row; ``rowcount == 0`` ⇒ the row was already terminal (I4) and the
        write was refused. The supervisor uses the rowcount for the
        first-vs-repeat log decision (§2.5) and counts a terminalization
        ONLY on ``rowcount == 1``.
        """
        with Session(self.engine) as session:
            stmt = (
                update(ScheduleExecution)
                .where(col(ScheduleExecution.execution_id) == execution_id)
                .where(col(ScheduleExecution.status).in_(self._REDRIVABLE_RECEIPT_STATES))
                .values(
                    status=case(
                        (bindparam("fire_began", value=fire_began),
                         ExecutionStatus.DISPATCHED.value),
                        else_=ExecutionStatus.FAILED_TO_DISPATCH.value,
                    ),
                    redrive_reason=reason,
                    error_message=reason,
                    completed_at=datetime.now(timezone.utc).isoformat(),
                    # ── THE STICKY MARKER (v5, gate item 4 + R-C) ───────────
                    # Written ONLY by the supervisor's terminalization. It
                    # marks the row as supervisor-terminalized ⇒ the row is
                    # NEVER re-driven again (sticky-forever), while the
                    # heal/callback seams stay MARKER-UNGATED so truth can
                    # still land (§10, R-C).
                    supervisor_terminalized_at=datetime.now(timezone.utc).isoformat(),
                )
            )
            res = session.exec(stmt)
            session.commit()
            row = session.get(ScheduleExecution, execution_id)
            return row, res.rowcount
```

#### 2.3.1 "Drop a terminalized row from the candidate set" — implemented, concretely

**The mechanism (v5 addition):** the candidate **SELECT** is unchanged (the row must stay visible so the heal can reach it). The **re-drive-eligibility** is what excludes it, and it does so in the **SERVICE LAYER** (a skip), not as a SELECT predicate:

```python
# ── select_supervisor_candidates — the returned dict gains TWO fields ──────
        return [
            {
                "execution_id": r.execution_id,
                "schedule_id": r.schedule_id,
                "instance_id": r.instance_id,
                "task_id": r.task_id,          # ← the DEAD-END handle (NV2); carried, never trusted
                "job_item_id": r.job_item_id,
                "status": r.status,
                "triggered_at": r.triggered_at,
                "redrive_count": r.redrive_count or 0,
                "redrive_attempts": r.redrive_attempts or 0,          # NEW (§2.6)
                "supervisor_terminalized_at": r.supervisor_terminalized_at,  # NEW (§2.3)
            }
            for r in rows
        ]
```

```python
# ── supervisor._process_candidate — the SERVICE-LAYER SKIP ─────────────────
        # (0b) THE STICKY RULE (R-C): a row the SUPERVISOR terminalized is
        #      never re-driven again — not after an instance revival, not
        #      after a cap reset. The marker is checked AFTER the verdict, so
        #      a landed delivery can still be HEALED (the heal seam is
        #      marker-UNGATED: truth must still be able to land).
        if candidate.get("supervisor_terminalized_at"):
            result.skipped_supervisor_terminalized += 1
            logger.info(
                "[SCHEDULED_SUPERVISOR_ALREADY_TERMINALIZED] execution=%s — "
                "the supervisor already terminalized this row; NOT re-driven "
                "(sticky-forever; the heal seam stays marker-ungated)",
                str(execution_id)[:8],
            )
            return
```

The churn the commission targets is eliminated by three means, not one:

- the **verdict-aware write** — the supervisor no longer terminalizes a began fire at all, so the repeated-write churn on those rows disappears;
- the **`redrive_attempts` bound** (§2.6) — a row that has exhausted its attempt budget is dropped by the supervisor before the claim, so it stops consuming supervisor work;
- the **sticky marker** — a supervisor-terminalized row is dropped from the re-drive-eligible subset on the very next tick.

### 2.4 The claim becomes lineage-guarded (the residual invariant — §4)

`claim_execution_redrive` gains a `NOT EXISTS` guard over **the SAME three sources** the probe reads (gate item 1), **inside the same statement as the CAS**, so the decision and the stamp are one atomic unit:

```python
    def claim_execution_redrive(
        self,
        execution_id: str,
        tick_stamp: str,
        max_redrives: int,
        *,
        max_redrive_attempts: int | None = None,
    ) -> str:
        """CAS stamp for at-most-one-re-drive-per-reason, LINEAGE-GUARDED.

        Returns 'claimed' | 'cap-exceeded' | 'attempts-exceeded' |
        'lineage-exists' | 'lost'.

        THE GUARD (I2): the UPDATE carries a NOT EXISTS over THE SAME THREE
        SOURCES the probe reads — job_queue_items (A), message_queue (B) and
        task (C) — in its WHERE clause, so the decision and the stamp commit
        as ONE statement. A fire whose lineage shows a delivery is refused
        BEFORE the budget is spent. 'lineage-exists' is a DISTINCT verdict —
        never folded into 'lost', which would mislabel the failure class (the
        marker-discipline rule).

        THE ATTEMPT CAP IS ALSO INSIDE THE STATEMENT (DG-N1): the
        ``redrive_attempts < max_redrive_attempts`` bound is a WHERE clause
        of THIS SAME UPDATE — not a Python-side pre-check that a concurrent
        claim could slip past between the read and the write. The decision
        and the bound commit as ONE atomic unit. The Python pre-check below
        is a fast path (it avoids the round-trip); the WHERE clause is the
        AUTHORITY.

        ``max_redrive_attempts`` defaults to
        ``self._max_redrive_attempts(max_redrives)`` (the ×3 multiplier,
        §2.6) and is passed explicitly by the supervisor so the two sites
        cannot disagree.
        """
        if max_redrive_attempts is None:
            max_redrive_attempts = self._max_redrive_attempts(max_redrives)
        with Session(self.engine) as session:
            execution = session.get(ScheduleExecution, execution_id)
            if execution is None:
                return "lost"
            if execution.status not in self._REDRIVABLE_RECEIPT_STATES:
                return "lost"
            if (execution.redrive_count or 0) >= max_redrives:
                return "cap-exceeded"
            if (execution.redrive_attempts or 0) >= max_redrive_attempts:
                return "attempts-exceeded"
            prior = execution.redriven_at
            if prior is not None and prior >= tick_stamp:
                return "lost"

            needle = f"%{execution_id}%"
            stmt = (
                update(ScheduleExecution)
                .where(col(ScheduleExecution.execution_id) == execution_id)
                .where(col(ScheduleExecution.status).in_(self._REDRIVABLE_RECEIPT_STATES))
                .where(col(ScheduleExecution.redrive_count) < max_redrives)
                # ── DG-N1 — THE ATTEMPT CAP, INSIDE THE ATOMIC UPDATE ──────────
                # The refusal-loop bound is a WHERE clause of the SAME
                # statement that spends the stamp, so the decision and the
                # bound commit as one unit. Two concurrent sweeps cannot both
                # push the row past the cap: the loser's UPDATE matches 0
                # rows. The Python pre-check above is a fast path only.
                .where(col(ScheduleExecution.redrive_attempts) < max_redrive_attempts)
                .where(
                    (col(ScheduleExecution.redriven_at).is_(None))
                    | (col(ScheduleExecution.redriven_at) < tick_stamp)
                )
                # ── THE RESIDUAL GUARD (I2) — THE SAME THREE SOURCES ───────
                # (A) job_queue_items — the exact handle OR the needle.
                .where(
                    ~exists(
                        select(JobItem.job_id)
                        .where(col(JobItem.deleted_at).is_(None))
                        .where(
                            (col(JobItem.job_id) == execution.job_item_id)
                            | (
                                (col(JobItem.source) == "scheduler")
                                & cast(JobItem.job_metadata, String).like(needle)
                            )
                        )
                    )
                )
                # (B) message_queue — the exact scheduler.execution_id key.
                .where(
                    ~exists(
                        select(MessageQueue.message_id)
                        .where(col(MessageQueue.source) == "scheduler")
                        .where(
                            MessageQueue.message_metadata["scheduler"]["execution_id"]
                            .as_string() == execution_id
                        )
                    )
                )
                # (C) task — via the MQ's message_id OR the JobItem's work_id.
                .where(
                    ~exists(
                        select(Task.id)
                        .where(
                            (col(Task.message_id).in_(
                                select(MessageQueue.message_id)
                                .where(col(MessageQueue.source) == "scheduler")
                                .where(
                                    MessageQueue.message_metadata["scheduler"]
                                    ["execution_id"].as_string() == execution_id
                                )
                            ))
                            | (col(Task.work_id).in_(
                                select(JobItem.job_id)
                                .where(col(JobItem.deleted_at).is_(None))
                                .where(
                                    (col(JobItem.job_id) == execution.job_item_id)
                                    | (
                                        (col(JobItem.source) == "scheduler")
                                        & cast(JobItem.job_metadata, String).like(needle)
                                    )
                                )
                            ))
                        )
                    )
                )
                .values(
                    redriven_at=tick_stamp,
                    # COALESCE, never a Python `or`: a bare ``Column or 0``
                    # evaluates the COLUMN's truthiness (a Column is truthy), so
                    # the expression degrades to ``NULL + 1`` = NULL and the
                    # attempt counter would NEVER leave NULL on a fresh row.
                    redrive_attempts=func.coalesce(
                        ScheduleExecution.redrive_attempts, 0
                    ) + 1,
                    # redrive_count is NOT spent here — see §2.6 (I6, I8).
                )
            )
            res = session.exec(stmt)
            session.commit()
            if res.rowcount != 1:
                # The guard refused, OR the row moved under us. Distinguish by
                # re-reading — in THIS order, so the failure class stays
                # legible (the marker-discipline rule):
                #   a delivery present       ⇒ 'lineage-exists'
                #   the attempt cap reached  ⇒ 'attempts-exceeded'  (DG-N1: the
                #     cap bound lives INSIDE this UPDATE's WHERE, so a
                #     zero-rowcount here CAN BE the cap refusal)
                #   otherwise                ⇒ 'lost'
                if self._has_delivery_lineage(session, execution_id):
                    return "lineage-exists"
                row = session.get(ScheduleExecution, execution_id)
                if row is not None and (
                    row.redrive_attempts or 0
                ) >= max_redrive_attempts:
                    return "attempts-exceeded"
                return "lost"
            return "claimed"
```

**The claim's `NOT EXISTS` uses the same three sources as the probe — and matches a SUPERSET of the probe's evidence (the claim's legs carry NO time floor at all).** That is the gate's item 1 in one sentence, and it is what makes INVARIANT R a property of the **code path** rather than of the caller's discipline. (Precisely: each claim leg is a superset of the probe's matching set — the claim therefore refuses **at least** as often as the probe skips. That asymmetry is the SAFE direction: a floor in the claim could let a claim through that the probe had already skipped.)

**Imports and the two helpers the method references** (lazy, mirroring `find_scheduler_delivery_evidence` at `:1799-1801`):

```python
        from sqlalchemy import String, cast, exists, func

        from daemon.repositories.job_queue.models import JobItem
        from daemon.repositories.message_queue.models import MessageQueue
        from daemon.repositories.task.models import Task
```

```python
    #: The refusal-loop bound. ``redrive_count`` no longer bounds it (I6), so
    #: a row refused every tick would be re-attempted forever without this.
    #: A judgement call, not a measurement — tune after the first sweep (§10.4:
    #: the x3 multiplier stays OPEN for the implementer to tune).
    _REDRIVE_ATTEMPTS_MULTIPLIER = 3

    def _max_redrive_attempts(self, max_redrives: int) -> int:
        return max(1, max_redrives) * self._REDRIVE_ATTEMPTS_MULTIPLIER

    def _has_delivery_lineage(self, session, execution_id: str) -> bool:
        """True iff ANY durable delivery evidence exists for this execution.

        The SAME three sources as the claim's NOT EXISTS, evaluated on a fresh
        read — used ONLY to distinguish 'lineage-exists' from 'lost' after a
        zero-rowcount UPDATE. It is never the authority; the UPDATE is.
        """
```

### 2.5 (ii) — Log demotion, adjudicated per site

Nine `logger.error` sites. **The rule:** a terminalization is an expected, bounded disposition — WARNING on the first write for a row, INFO on a repeat. A **fault** stays ERROR.

| Site | Marker | Verdict | Reason |
|---|---|---|---|
| `:242` | `LOOP_ERROR` | **KEEP ERROR** | An exception escaped the whole sweep — a genuine fault. Not eliminated by (i)/(iii)/(iv). |
| `:256` | `_log_db_error` (8 paths) | **KEEP ERROR** | A database fault. Demoting would hide real outages behind the volume the fix already removes. |
| `:273` | `_log_cas_error` (1 path) | **KEEP ERROR** | Its own docstring says the CAS arm can fail for a *signature/logic* reason, and the marker exists precisely to keep that class distinct from a DB error. Demoting blurs the distinction the marker-discipline rule protects. |
| `:366` | `LANDED_DELIVERY_HEALED` | **🔴 DEMOTE → INFO** | Logs ERROR **on the SUCCESS path** (a heal). It is part of the false-error volume: every correctly-healed row emits an ERROR. Not eliminated by (i)/(iii)/(iv) — it is *created* by them. |
| `:438` | `REDRIVE_CANCELLED` | **KEEP ERROR** | An inner `CancelledError` escaped an `except Exception` net. The sweep continues, but the marker must stay loud or the anomaly is invisible. |
| `:586` | `DEAD_LINEAGE` | **🔴 DEMOTE → WARNING (first) / INFO (repeat)** | A terminalization. The rowcount from §2.3 distinguishes the two. |
| `:619` | `CAP_TERMINAL` | **🔴 DEMOTE → WARNING (first) / INFO (repeat)** | A terminalization. Same mechanism. |
| `:664` | `REDRIVE_REFUSED` | **🔴 DEMOTE → INFO** | A refusal is a **truthful, expected** outcome — the row keeps its prior status and re-arms. It is not an error, and it is not eliminated by (i)/(iii)/(iv). Note `silent_resume` reaches this branch **generically** (it is absent from `_REDRIVE_ACCEPTED_STATUSES` at `:88-97`), so the demotion must be by SITE, never by matching that literal. |
| `:708` | `ADVANCE_UNAVAILABLE` | **KEEP ERROR** | The source repo exposes no `advance_execution_redrive_dispatched` — a **wiring fault**. |

**The "first vs repeat" rule (v5, precise).** A write happened ⇔ `rowcount == 1`. It was a **REPEAT** ⇔ the candidate's prior status was already `'failed-to-dispatch'` (the candidate dict carries `status` — no extra read). Therefore:

| Condition | Log level | Counter |
|---|---|---|
| `rowcount == 0` (the row was already terminal — I4) | **INFO** (`…_TERMINALIZE_NOOP`) | no terminalization counted |
| `rowcount == 1` and the prior status was `'failed-to-dispatch'` | **INFO** (repeat) | **no** terminalization counted — **W5** (see the note below) |
| `rowcount == 1` and the prior status was NOT `'failed-to-dispatch'` | **WARNING** (first) | `terminal_dead_lineage` / `terminal_cap` **+1** |
| the write raised | **ERROR** (the existing `_log_db_error`) | `errors` **+1**; **no** terminalization counted |

⚠ **W5 (code-review closure) — the repeat row's COUNTER cell is SUPERSEDED; the LOG cell stands.** `terminalize_execution_redrive_failed` admits `'failed-to-dispatch'` in its WHERE, so a REPEAT terminalization also returns `rowcount == 1` — the rowcount alone cannot separate a first write from a repeat (the repository docstring now states that contract explicitly). The counter therefore advances ONLY on a first write (`prior_status != 'failed-to-dispatch'`); the repeat is still LOGGED at INFO — the §2.5 demotion above is unchanged — but counts NOTHING, so one terminalization event is counted exactly once.

⚠ **At the tip the counters increment even when the write RAISED** (`supervisor.py:585` and `:618` sit AFTER the `except` block) ⇒ a swallowed `TypeError` still counts as a terminalization. Under v5 the counter moves only on `rowcount == 1` (§2.8's signature change is what makes that possible).

**Two new markers** join the family (distinct markers per failure class — the marker-discipline rule): `SCHEDULED_SUPERVISOR_LINEAGE_READ_FAILED` (the fail-closed probe) and `SCHEDULED_SUPERVISOR_DELIVERY_BEGAN` (the began-but-unresolved skip). Plus `SCHEDULED_SUPERVISOR_ALREADY_TERMINALIZED` (the sticky skip) and `SCHEDULED_SUPERVISOR_LINEAGE_WIRING_FAULT` (the missing-resolver wiring fault — the OTHER error class). The benign non-`no_delivery` verdict skip carries its own marker, `SCHEDULED_SUPERVISOR_LINEAGE_VERDICT_NOT_NO_DELIVERY`, and its own counter `skipped_lineage_verdict_not_no_delivery` — the three lineage failure classes are never folded into one marker or one counter (the tidier-closure marker split), and the two ERROR classes are the only ones that bump `errors`.

### 2.6 Cap accounting — the budget is spent by a re-drive that HAPPENED

**The defect:** `redrive_count` is incremented at CLAIM (`repository.py:1677-1678`), strictly BEFORE the action (`supervisor.py:639`). A refusal therefore burns the budget, so `redrive_count` does not mean "re-drives" and the cap is not a cap on re-drives.

**The fix — two counters, one new column:**

| Column | Meaning | Incremented at | Bounds |
|---|---|---|---|
| `redrive_count` (existing, **semantics changed**) | **accepted** re-drives | `advance_execution_redrive_dispatched`, on its write path (called only from the acceptance branch at `supervisor.py:646`) | the re-drive budget (`max_redrives`, default 2) |
| `redrive_attempts` (**NEW**) | claims — the loop bound | `claim_execution_redrive` | the refusal loop (`max_redrives × 3`, §10.4 — the multiplier stays OPEN) |

`advance_execution_redrive_dispatched` appends, inside its existing write block:

```python
            execution.redrive_count = (execution.redrive_count or 0) + 1
```

**★ EXACTLY ONE COUNTER MOVES PER TICK (gate item 14, invariant I8).** The accounting matrix — every cell is exclusive:

| Tick outcome | `redrive_count` | `redrive_attempts` | `status` |
|---|---|---|---|
| LANDED / DEAD (healed) | **0** | **0** | → `executed` |
| LIVE / BEGAN (skipped) | **0** | **0** | unchanged |
| Re-drive **ACCEPTED** (`out_status ∈ _REDRIVE_ACCEPTED_STATUSES`) | **+1** | +1 (the claim) | → `dispatched` (or `executed` when the outcome is known) |
| Re-drive **REFUSED** (any other `out_status`) | **0** | +1 (the claim) | **unchanged** (the truthful prior status stands) |
| `cap-exceeded` | 0 | +1 (the claim) | → `failed-to-dispatch` (the terminal write) |
| `attempts-exceeded` | 0 | +1 (the claim) | unchanged; dropped in the service layer |
| `lineage-exists` / `lost` | 0 | 0 (the UPDATE matched 0 rows) | unchanged |

⇒ **NEVER both.** The two counters move in the same tick ONLY on an accepted re-drive — and there the acceptance is what spends the budget while the claim is what spent the attempt. A refusal moves `redrive_attempts` alone.

**Why the attempt bound is mandatory:** with the budget no longer spent at the claim, a row whose re-drive is refused every tick would be re-attempted forever. `redrive_attempts` is never refunded, so the loop terminates. The supervisor drops an attempts-exhausted candidate **in the service layer** (before the claim) — which requires `redrive_attempts` in the candidate dict (§2.3.1) — while the select's **signature** stays `(stale_before, lookback_cutoff, limit)`, so `test_lookback_bound_legacy_rows_untouched` (`:183-194`), which unpacks exactly three values, still holds.

**Refusal handling is GENERIC.** `"silent_resume"` does not exist in `supervisor.py` (grep 0); it originates at `manager.py:15954` and passes through `api.py:724-725` verbatim, and being absent from `_REDRIVE_ACCEPTED_STATUSES` it takes the generic refusal branch at `:662-669`. The fix is therefore at the **branch**, never by matching a literal.

### 2.7 ★ THE VERDICT-AWARE WRITE + THE `fire_began` CONTRACT (gate item 5)

#### 2.7.1 The definition

> **`fire_began` is a KEYWORD-ONLY boolean, derived ONLY from the CLASSIFIER VERDICT OBJECT's `evidence_nonempty` flag — NEVER from a receipt column.**
>
> ```python
> fire_began = verdict.evidence_nonempty
> ```
>
> where `verdict` is the `DeliveryVerdict` returned by `resolve_execution_delivery` (§2.1.1). `evidence_nonempty` is `True` iff **any** of the three sources produced a row for this execution.

**The forbidden derivation, stated once (and this is the asymmetry the gate asks to be stated once):**

- ✅ **The POSITIVE direction is sound:** *the lineage contains a delivery row ⇒ the fire began.* That is a fact about the durable delivery substrate, not about a receipt column.
- ❌ **The NEGATIVE direction is NOT sound:** *the receipt's `job_item_id` is NULL ⇒ the fire never began.* It is false, because `advance_execution_redrive_dispatched` (`:1686-1744`) never writes `job_item_id` ⇒ a successfully re-driven row is `dispatched` with a REAL delivery and a NULL handle (v4's R3). It is ALSO false because `record_execution_failed_to_dispatch`'s allow-list (`:1478-1484`) **admits `'dispatched'`** ⇒ the adapter's own failure writer can flip a `'dispatched'` row (a turn started) to `'failed-to-dispatch'` (a delivery never happened) **without clearing the handle** — the re-drive-path writer recorded at gate item 4.
- ⇒ **`fire_began` MUST NOT be derived from `job_item_id`, `task_id`, `status`, or any other column.** The `task_id` handle is doubly disqualified: it is never populated in production at all (NV2).

**The re-drive-path writer, recorded (gate item 4):** `redrive_execution` (`scheduler.py:3167`) → `_execute_run(execution_id, "scheduled", semaphore_held=True)` (`scheduler.py:3274`) re-uses the **SAME** `execution_id`, and the metadata builder stamps that same id (`scheduler.py:3038-3048`) ⇒ the re-drive's own new MQ + JobItem **share the needle** with the original fire. The re-drive path is therefore **IN SCOPE of the lineage** — but the **mint site** (`scheduler.py:3167`) is **OUT OF SCOPE for modification** (§6.6).

#### 2.7.2 The write

```python
# ── the verdict-aware status expression ────────────────────────────────────
status=case(
    (bindparam("fire_began", value=fire_began),
     ExecutionStatus.DISPATCHED.value),
    else_=ExecutionStatus.FAILED_TO_DISPATCH.value,
),
```

**The `THEN 'dispatched'` branch is DEFENCE-IN-DEPTH — UNREACHABLE via the supervisor flow.** The proof: the supervisor's step (0) returns for `LIVE`, `LANDED`, `DEAD` and `BEGAN` **before** any terminalize call site is reached (§2.1.4), and only `NO_DELIVERY` (⇒ `evidence_nonempty == False` ⇒ `fire_began == False`) can reach it. ⇒ In the supervisor flow the `THEN` arm can never fire.

**Why the arm exists anyway:** it makes the false verdict **unrepresentable** for any *other* caller — a future writer, a script, an operator tool. A caller that knows the fire began writes `'dispatched'` (an OPEN, CORRECTABLE state: `'dispatched' ∈ _RECEIPT_OPEN_STATES ⊂ _RECEIPT_CORRECTABLE_STATES`) instead of the false `'failed-to-dispatch'`; the next tick's heal closes it to `executed`. The arm converts a would-be LIE into a TRUTHFUL-OPEN row.

#### 2.7.3 The supervisor's call sites carry the verdict

```python
                await asyncio.to_thread(
                    self._source_repo.terminalize_execution_redrive_failed,
                    execution_id,
                    f"dead_lineage: instance {instance_id} is {inst_status}",
                    fire_began=fire_began,      # ← the verdict, by keyword
                )
```

`fire_began` is always `False` on this path (the verdict was `NO_DELIVERY`), and that is exactly what the arm is for: **if a future change lets a began-fire reach this write, the write CANNOT mint the false verdict.**

### 2.8 The signature change + the call-site ledger (gate item 6 / P3)

**The signature (v5, final):**

```python
    def terminalize_execution_redrive_failed(
        self,
        execution_id: str,
        reason: str,
        *,
        fire_began: bool = False,
    ) -> tuple[ScheduleExecution | None, int]:
```

**Why keyword-only WITH A DEFAULT:**

| Property | Consequence |
|---|---|
| **keyword-only** (`*,`) | A third positional argument can never be silently captured by a differently-ordered parameter. The verdict is a **named** input, not an extra slot. |
| **default `False`** | Every existing caller still binds — including the **real-substrate direct call** at `tests/unit/services/test_scheduled_fire_supervisor_pins.py:691` — and it "degrades to **no verdict written**": the write takes the `ELSE 'failed-to-dispatch'` arm exactly as the pre-fix (status-guarded) write does. |
| **a stale fake degrades, never a swallowed TypeError** | ⚠ See below — this is the precise failure mode the gate names. |

**⚠ The swallowed-`TypeError` hazard, stated concretely.** The supervisor's two production call sites wrap the write in `except Exception` → `_log_db_error(...)` → `result.errors += 1` — and **the terminalization counter increments anyway** (`supervisor.py:585` / `:618` sit AFTER the `except`). So a callee that does not accept `fire_began` would raise `TypeError: terminalize_execution_redrive_failed() got an unexpected keyword argument 'fire_began'`, that `TypeError` would be **swallowed and mislabelled as a database fault**, **and the sweep would still count a terminalization that never happened**. The gate's requirement — "a stale fake degrades to 'no verdict written', never a swallowed TypeError" — is met by making the two lane fakes accept the keyword **in the same commit** (edits #1 and #2 below), by making the parameter defaulted (so a *caller* that omits it still binds), and by making the counter move only on `rowcount == 1` (§2.5).

**★ THE CALL-SITE LEDGER — every call of `terminalize_execution_redrive_failed` at the tip** (`git grep -n "terminalize_execution_redrive_failed" 44853186e -- '*.py'` → six hits):

| # | Site | Kind | The edit |
|---|---|---|---|
| **1** | `daemon/repositories/source/repository.py:1746` | the definition | **the signature** — add `*, fire_began: bool = False`; return `(row, rowcount)`; the verdict-aware `case()`; the `supervisor_terminalized_at` marker (§2.3) |
| **2** | `tests/unit/services/test_scheduled_fire_supervisor_pins.py:53` | **fake** (`def terminalize_execution_redrive_failed(self, eid, reason):`) | accept the keyword: `def terminalize_execution_redrive_failed(self, eid, reason, *, fire_began=False):` and **record it** (`self.terminalized.append((eid, reason, fire_began))`) so a test can assert the verdict that was carried |
| **3** | `tests/unit/services/test_supervisor_riders_b4_pins.py:89` | **fake** (same shape) | the same edit |
| **4** | `daemon/services/scheduled_fire_supervisor.py:578` | **production call #1** (the dead-lineage leg) | pass `fire_began=fire_began` **by keyword**; consume the returned `(row, rowcount)`; move the counter on `rowcount == 1` |
| **5** | `daemon/services/scheduled_fire_supervisor.py:611` | **production call #2** (the cap leg) | the same edit |
| **6** | `tests/unit/services/test_scheduled_fire_supervisor_pins.py:691` | **real-substrate direct call** in a test | **no signature change needed** (the default binds ⇒ "no verdict written"); but if the test starts consuming the return value it must unpack `(row, rowcount)` |

> **⚠ CORRECTION TO THE GATE'S CITATION.** The gate names "the real call at `supervisor.py:691`". **At the tip there is NO terminalize call at `supervisor.py:691`** — that line is `execution_id = candidate.get("execution_id")` inside `_advance_to_dispatched`. The **real production call sites are `:578` and `:611`** (TWO of them), and `supervisor.py:691` is most likely the gate's transposition of **`tests/unit/services/test_scheduled_fire_supervisor_pins.py:691`** — the real-substrate direct call. **All six sites are enumerated above**, so the implementer has the complete set either way. (§11.6.)

**★ Q-c — THE ONE ADJACENT CALL SITE THAT DOES NOT CHANGE (RATIFIED).** This ledger is the ledger for `terminalize_execution_redrive_failed` ONLY. The **other** write in the same re-drive path — **`advance_execution_redrive_dispatched`** (the repository method the supervisor calls at `supervisor.py:646`) — is **UNCHANGED** under Q-c: it keeps **`job_item_id=None`** and its signature gains **no** `job_item_id` keyword. The re-drive's own JobItem handle is carried at `supervisor.py:702` but is **never written onto the row**. Test **(s)** in §8.3 pins the NULL contract. See §2.9 for the full decision.

### 2.9 (gate item 19) — ★ THE OPTIONAL ADOPTION IS **SKIPPED** (Q-c, RATIFIED)

**Status: SKIPPED — the amendment below is NOT ADOPTED.** `advance_execution_redrive_dispatched` keeps **`job_item_id=None`**; the re-drive path does **NOT** write the handle onto the row. (Q-c, RATIFIED by Design Gate #2.)

The supervisor already carries the re-drive's JobItem handle — `supervisor.py:702`: `job_item_id = outcome.get("job_item_id")` — but only uses it for `_delivered_outcome(job_item_id)`. The row's own `job_item_id` column is left stale (or NULL), which is what makes a re-driven row a "NULL-handle row" (v4's R3) and keeps the classifier's exact-handle fast path unavailable for it.

**The amendment that is NOT adopted (kept here so the decision is legible — DO NOT implement it):**

```python
    def advance_execution_redrive_dispatched(
        self,
        execution_id: str,
        instance_id: str | None,
        *,
        outcome: str | None = None,
        job_item_id: str | None = None,     # ← NOT ADOPTED (Q-c)
    ) -> ScheduleExecution | None:
        ...
            if job_item_id:
                execution.job_item_id = job_item_id
```

and at the supervisor: `advance, execution_id, instance_id, outcome=terminal_outcome, job_item_id=job_item_id`.

**WHY SKIPPING IS SAFE (and what it costs):** the classifier keys on the LINEAGE, not on the handle, so a re-driven row is still recognised as "began" — the re-drive's own MQ + JobItem carry the **SAME** needle (§2.7.1's re-drive-path writer; `redrive_execution` `:3167` → `:3274` re-uses the SAME `execution_id`). The only loss is the exact-handle fast path for re-driven rows, which is a **scan-cost** optimisation, never a correctness one. **⇒ `advance_execution_redrive_dispatched`'s signature is UNCHANGED** — no `job_item_id` keyword is added, and the supervisor's call site at `supervisor.py:646` is unchanged.

**★ THE PINNED CONTRACT (Q-c):** after an accepted re-drive, the row's `job_item_id` is **still NULL**. Test **(s)** in §8.3 asserts exactly that. **The pin IS the contract** — do not "helpfully" start writing the handle.

**It was explicitly NOT one of the commission's 19 required changes** — gate item 19 asked for it, and Q-c resolves the choice in the direction of NOT changing the write. §9.6's commit series therefore carries **NO** commit for it.

---

## 3. THE CLASSIFIER PREDICATE — stated precisely (three sources; the reconciled state vocabulary)

### 3.1 ★ THE RECONCILED STATE VOCABULARY (gate item P1)

The gate's vocabulary and v4's vocabulary are **the same set of observations under different names**, plus one state the gate's five do not cover. v5 adopts the **gate's names as canonical** and retires v4's names as aliases:

| v5 canonical state | v4's name | Definition (exact) | Disposition | Counted as |
|---|---|---|---|---|
| **`LIVE`** | `LIVE` | ∃ JobItem with `admission_state ∈ {queued, active}` **OR** ∃ Task with `status ∈ {pending, running, paused}` **OR** ∃ MessageQueue with `status ∈ {pending, ready, processing, retrying}` — resolved by the **priority ladder** in §3.2, in which **the Task decides first** | **SKIP** — never re-driven, never terminalized | `skipped_delivery_in_flight` |
| **`LANDED`** | `LANDED` / `LANDED_FAILED` | ∃ JobItem with `admission_state = 'done'` **OR** ∃ Task with `status ∈ {completed, failed, cancelled}` — **a TERMINAL Task is DECISIVE** (R-B: it outranks a live-looking JobItem; see §3.2's ladder) | **HEAL** → `status='executed'`, `outcome='completed'` if the terminal evidence says completed, else `outcome='error'` | `healed_receipt` — **only on a REAL heal** (the seam's `rowcount == 1`); a non-heal disposition counts `heal_already_closed` / `heal_not_healed` / `heal_vanished_row` |
| **`DEAD`** | (folded into v4's `LANDED_FAILED`) | ∃ JobItem with `admission_state = 'dead'` — reached only when the Task layer (§3.2, STEP 1) did not decide | **HEAL** → `status='executed'`, `outcome='error'` | `healed_receipt` (a REAL heal only — the same `rowcount == 1` gate as `LANDED`) |
| **`BEGAN`** | `BEGAN` | evidence exists (any of the three sources produced a row) **AND** not LIVE **AND** not LANDED **AND** not DEAD — the canonical shape is **MQ terminal + Task/JobItem GC'd** (`daemon/services/instance_lifecycle.py:5701`) | **SKIP** — neither re-driven nor terminalized; re-examined next sweep | `skipped_delivery_began` |
| **`NO_DELIVERY`** | `NEVER_BEGAN` | **none** of the three sources exists for this execution | fall through → the re-drive path | — |
| **`UNKNOWN`** | (the base's `lineage is None` branch) | **TWO sources**: (1) **the resolver RAISED** ⇒ the ERROR marker `_SCHEDULED_SUPERVISOR_LINEAGE_READ_FAILED` with `result.errors += 1`; (2) **the resolver RETURNED `UNKNOWN`** (e.g. an unparseable lookback cutoff — `[SOURCE_REPO_LINEAGE_CUTOFF_UNPARSEABLE]` — or any other verdict that is not `no_delivery`) ⇒ the benign INFO skip `_SCHEDULED_SUPERVISOR_LINEAGE_VERDICT_NOT_NO_DELIVERY` | **SKIP**, counted — never re-driven | (1) `skipped_lineage_unavailable` (ERROR class) · (2) `skipped_lineage_verdict_not_no_delivery` (benign — no error bump) |

**★ THE SIX-STATE VOCABULARY IS RATIFIED (B1, Design Gate #2).** The set `{LIVE, LANDED, DEAD, BEGAN, NO_DELIVERY, UNKNOWN}` is **the** canonical vocabulary — six states, one disposition each, and **no state is left in dispute**. `BEGAN` is no longer a *disagreement with the gate* (§11.1 is re-stamped); it is a **ratified member** of the vocabulary, with the disposition **SKIP** and the counter **`skipped_delivery_began`**. The `LineageVerdict` enum in §2.1.1 and the ladder in §3.2 use exactly these six names — **there is no second, competing state set anywhere in this document.**

**The v4 → v5 alias map, stated once (no competing state sets remain):**
`LANDED` + `LANDED_FAILED` ⇒ **`LANDED`** (with `outcome` distinguishing them) · `LANDED_FAILED`'s `dead` sub-case ⇒ **`DEAD`** (same disposition, distinct label) · `NEVER_BEGAN` ⇒ **`NO_DELIVERY`** · `LIVE` ⇒ **`LIVE`** · `BEGAN` ⇒ **`BEGAN`** · the base's `lineage is None` ⇒ **`UNKNOWN`**.

#### 3.1.1 ★ `BEGAN` is REQUIRED — the sixth state, **RATIFIED** (B1, Design Gate #2)

**STATUS: RATIFIED.** The gate originally listed five states (LIVE / LANDED / DEAD / NO_DELIVERY / UNKNOWN). **The residual class "evidence exists, none of it is live, none of it is terminal" had no home in that list**, and giving it `NO_DELIVERY` would be catastrophic: `NO_DELIVERY` ⇒ the row is re-driven ⇒ **a second delivery of a fire that demonstrably delivered**. **Design Gate #2 ratified `BEGAN` as the sixth state** — it is no longer framed as a disagreement with the gate (§11.1 carries the same ruling, re-stamped from "the gate's list is INCOMPLETE" to "RATIFIED").

The residual class is REAL, not theoretical:

- **A Task row is not durable.** `daemon/services/instance_lifecycle.py:5701` (`_terminate_instance_db_sync`) **hard-deletes** a terminal instance's Task rows (Task rows are lifecycle-scoped, not append-only). A Task that was `completed` can therefore VANISH, taking its only terminal signal with it.
- **The MessageQueue row is durable and can be terminal.** `MessageStatus` = `{pending, ready, processing, retrying, completed, failed}` (`daemon/repositories/message_queue/models.py:42-49`). A `completed` MQ row is **not** LIVE and — per the gate's own definitions — is **not** LANDED either (LANDED is defined on "JobItem done **OR** Task terminal"; neither exists).
- ⇒ the shape "MQ completed + Task GC'd + JobItem GC'd" is **evidence-present, non-live, non-terminal**. Under the gate's five, it would fall into the next bucket, and the only truthful bucket is `BEGAN`.

⇒ **`BEGAN` is the sixth state of the ratified vocabulary.** Its disposition (**SKIP**, counted as **`skipped_delivery_began`**) is the same as `LIVE`'s, and it is the anti-vacuity escape that lets the other five stay honest. **The `skipped_delivery_began` counter is what keeps the second delivery closed** under the Task hard-delete at `daemon/services/instance_lifecycle.py:5701`: a fire whose MQ row went terminal and whose Task/JobItem rows were GC'd is SKIPPED (never re-driven, never terminalized), and the count makes that skip VISIBLE rather than silent. **This is no longer a documented extension of the gate's list — it is the ratified design (§10.1, B1).**

### 3.2 The predicate (INVARIANT V — the order is load-bearing)

**Within the queue layer, LIVE-before-LANDED holds** (a `'queued'`/`'active'` JobItem is checked before a `'done'`/`'dead'` one). **Across layers, the Task decides first** — the R-B refinement, below.

For candidate row `R` with `execution_id = E`, over the evidence `L(E)` returned by `resolve_execution_delivery(E, R.job_item_id)`:

```
UNKNOWN      ⇔  the resolver RAISED (ERROR — `_LINEAGE_READ_FAILED`)      ⇒ SKIP, counted
             ⇔  or the resolver RETURNED UNKNOWN (benign INFO skip —      ⇒ SKIP, counted
                `_LINEAGE_VERDICT_NOT_NO_DELIVERY`)

STEP 1 — THE TASK IS THE TURN (authoritative — the NEWEST Task row decides):
    t_new := the newest Task row (created_at DESC)
    if t_new and t_new.status ∈ {pending, running, paused}          → LIVE
    if t_new and t_new.status ∈ {completed, failed, cancelled}      → LANDED
        outcome := 'completed' if t_new.status = 'completed' else 'error'
        ★ R-B: a TERMINAL Task is DECISIVE — it outranks a live-looking
          JobItem, so the dead-turn-under-a-live-looking-delivery class is
          NOT left silently open.

STEP 2 — THE JOBITEM IS THE QUEUE'S MIRROR OF THE TURN:
    j_new := the newest JobItem row (created_at DESC)
    if j_new and j_new.admission_state ∈ {queued, active}           → LIVE
    if j_new and j_new.admission_state = 'done'                     → LANDED
        outcome := 'completed' if j_new.terminal_reason = 'completed' else 'error'
    if j_new and j_new.admission_state = 'dead'                     → DEAD (outcome 'error')

STEP 3 — THE MESSAGEQUEUE IS THE ENQUEUE:
    m_new := the newest MessageQueue row (enqueued_at DESC)
    if m_new and m_new.status ∈ {pending, ready, processing, retrying} → LIVE
    if m_new (a TERMINAL MQ row)                                    → BEGAN (§3.1.1)

STEP 4 — ANY live Task row (a live Task that is not the newest)     → LIVE
STEP 5 — ANY evidence at all                                       → BEGAN
STEP 6 — none of the three sources exists                          → NO_DELIVERY
```

**INVARIANT V — the evaluation order, and WHY it is what it is:**

1. **THE TASK IS THE TURN, AND THE TASK DECIDES FIRST.** The Task row *is* the execution of the message; the JobItem is the queue's **mirror** of it, and the mirror lags (the queue's terminal write is release-last). Therefore:
   - a **terminal Task outranks a live-looking JobItem** — ★ **R-B's REQUIREMENT**: without this, a delivery whose JobItem still reads `'active'` while its turn is dead would rest open `'dispatched'` — TRUTHFUL BUT SILENT, which R-B forbids ("must not go quiet"). It is healed to `'executed'` + `outcome='error'` instead.
   - a **live Task outranks a terminal-looking JobItem** — the turn is still running, so the receipt must stay OPEN (case (ii) of the acceptance frame).
   ⇒ **the Task is authoritative for the turn's state in BOTH directions.**
2. **Within a layer, the NEWEST row decides** (the resolver orders each source newest-first): a re-drive's own newer Task/JobItem supersedes the original's older one.
3. **A terminal JobItem with `terminal_reason='completed'` ⇒ `outcome='completed'`; anything else ⇒ `outcome='error'`.** Cases (i) and (iii) of the acceptance frame are **NOT** collapsed — both are `'executed'`, distinguished by `outcome` (§7).
4. **LIVE ⇒ SKIP · LANDED/DEAD ⇒ HEAL · BEGAN ⇒ SKIP · NO_DELIVERY ⇒ the re-drive path.** There is no fifth path: a row that is not **provably delivery-free** is never re-driven.
5. ⚠ **This is a DELIBERATE CHANGE from v4**, whose rule was "LIVE outranks LANDED, evaluated across ALL evidence first". v4's rule was safe but **left R-B's class silent**. v5's ladder keeps v4's safety (a live Task still holds the receipt open) and closes the silence (a dead Task now lands the truth). The change is confined to the conflict case — the two layers disagree — and to that case the Task is the authority.

### 3.3 Why each signal is there — and which counter-path it survives

| Signal | Survives | Because |
|---|---|---|
| JobItem needle / exact handle | counter-path A | `job_metadata` carries `scheduler.execution_id` (`scheduler.py:3038-3048` → `:3756-3760`); the handle is `job_item_id` (`repository.py:1411`, the sole writer) |
| **MessageQueue row** | **counter-path B** | `message_metadata=metadata or {}` (`instance_messaging.py:2766`) and committed **with the Task** at `:3119` — i.e. **before** the JobItem enqueue at `:3750`. A `job_queue_service` `ValueError` therefore leaves the MQ row standing. |
| **Task row** | **counter-path B + the `pending`/`paused` gap** | reachable by `task.message_id = message_queue.message_id` (TEXT = TEXT, type-clean on PG) or by `task.work_id = job_queue_items.job_id` (a **value** equality at the enqueue site, NOT a foreign key). Its status set `{pending, running, paused}` closes the gap the pre-v4 guard had (`task/repository.py:863` matched `running` only). |

**Signals deliberately NOT used, with reasons:**

- **`job_item_id IS NULL`** — `advance_execution_redrive_dispatched` never writes it, so a re-driven row has a real delivery and a NULL handle (v4's R3). Retained only as a fast path (an OR-branch of leg A), never as an inference.
- **`task_id`** — **a DEAD END** (NV2): `scheduler.py:1838-1840` accepts only a `str` `task.id` while `Task.id` is an `int` (`task/models.py:195`), so the `isinstance(tid, str)` check **always fails** and `schedule_executions.task_id` is never populated in production. The candidate dict still CARRIES it (it is in the SELECT), but **nothing may branch on it**.
- **The instance row** — the mapper creates the instance **before** the enqueue (`scheduler.py:3340-3345`), so a failed fire has one too. It is not a "began" signal.
- **Logs** — not durable evidence.

**The one hazard this predicate does NOT have: a `triggered_at`-anchored floor.** No `created_at` / `enqueued_at` bound is derived from the candidate's `triggered_at` anywhere in the resolver. That removes, in one move, both the dropped-evidence hazard (v4's R4) **and** the naive/aware string-comparison hazard — `lookback_cutoff` is an aware ISO string (`supervisor.py:402`) while `MessageQueue.enqueued_at` is naive-UTC (`models.py:83-85`), so the only floor that exists (leg B) binds a **naive-UTC `datetime`** (§2.1.1) — at `lookback_cutoff − 1h`, B4's ratified slack.

---

## 4. THE RESIDUAL RE-DRIVABLE ANSWER — the designed invariant

> ### INVARIANT R
> **For any execution `E`, the re-drive path refuses to dispatch whenever `E`'s delivery lineage is non-empty.**
> The protection is a property of the **code path** — it is evaluated at the claim, inside the same statement that spends the re-drive stamp, and it is re-evaluated on every sweep. It does not depend on the instance's status, on a task happening to be done, or on any other incidental state.

**Where it is enforced — three layers, in order of authority:**

| Layer | Site | What it does |
|---|---|---|
| **L1 — the verdict** | `_process_candidate` step (0) | `LIVE`/`LANDED`/`DEAD`/`BEGAN` all **return before the claim**. A began fire never reaches the re-drive path at all, and never reaches the terminalize write. |
| **L2 — the claim guard** | `claim_execution_redrive`'s `NOT EXISTS` over **the same three sources** | The **atomic** backstop. Even if L1 is bypassed (a stale candidate dict, a probe regression, a direct caller), the UPDATE itself refuses. **This is the layer that makes the protection a property of the code path rather than of the caller's discipline.** |
| **L3 — the terminalize guard** | `terminalize_execution_redrive_failed`'s `status IN (_REDRIVABLE_RECEIPT_STATES)` | An `executed` row is never rewritten. This is what stops the false verdict from **overwriting a correction that already landed**. |

**Why it is designed, not incidental.** Tonight, the second delivery was prevented **only** because `resume_processing_job` returned `None` — the task happened to be done. That is an artifact of the task's state, not a check of the delivery. Under v5 the refusal is issued by an explicit lineage read that is part of the claim's own WHERE clause.

**Counter-path A — the row retains `job_item_id=J` and `instance_id=I`:**
- L1: the JobItem needle finds `J`'s row (`source='scheduler'`, `job_metadata LIKE %E%`). If it is `done`/`completed` → `LANDED` → the row is healed to `executed` and **returns before the claim**. The dead-lineage leg is never reached, so the false verdict is never written in the first place.
- L2: even on a later sweep where L1 is bypassed, the `NOT EXISTS` over `job_queue_items` refuses. **The guard reads the lineage table** — the handle is only one OR-branch of leg A, so a NULL handle cannot defeat it.
- L3: if a correction already landed (`executed`), the terminalize's status predicate refuses.

**Counter-path B — committed Task + MessageQueue, NO JobItem:**
- L1: the JobItem leg is empty, but the **MessageQueue leg is not** — `metadata.scheduler.execution_id` carries `E` and was committed at `:3119`. Verdict `LIVE` (the Task is `pending` and `_LIVE_TASK_STATUSES` includes `pending`) or `BEGAN`. Either way: **no re-drive, no terminalize.**
- L2: the `NOT EXISTS` over `message_queue` refuses. **This is the entire reason the MessageQueue leg exists** — a JobItem-only guard is structurally blind to counter-path B.
- When the Task later resolves, the verdict becomes `LANDED` and the row closes to `executed` — the truth lands for a fire that never had a JobItem.

**The re-driven row** (`advance_execution_redrive_dispatched` never writes `job_item_id`): keyed on the lineage, not the handle, so it is read as *began*. B's decisive detail: `redrive_execution(E)` calls `_execute_run(E, "scheduled", …)` at `scheduler.py:3274` with the **same** `execution_id`, and the metadata builder stamps that same id — so the re-drive's own new MQ+JobItem **share the needle**, and a stale re-driven row is refused on the next sweep. **No third delivery.**

**The stickiness (R-C) is L1's business, not L2's.** A row the supervisor terminalized carries `supervisor_terminalized_at` and is skipped in the service layer (§2.3.1) — but the heal/callback seams are **marker-ungated**, so truth can still land on it later.

---

## 5. ★ THE 19-ITEM DISPOSITION TABLE (gate item A1)

**The gate's 19 required changes, item by item, each with WHERE it is addressed in THIS document.** (⚠ This is NOT v4's §1.1 `R1`–`R8` claim-refutation table — that one is retained at §1.1 and is a different list.)

| # | Gate requirement | Addressed in | How (the mechanism, not a promise) |
|---|---|---|---|
| **1** | **Three-source evidence in the probe AND the claim's `NOT EXISTS`** | **§2.1.1** (the resolver), **§2.4** (the claim), **§3.3** | `resolve_execution_delivery(execution_id, job_item_id=None)` reads (A) `job_queue_items`, (B) `message_queue`, (C) `task`; the claim's UPDATE carries `NOT EXISTS` over **the same three sources with the same predicates**, inside the same statement as the CAS. Test **(o)** pins the claim's refusal. |
| **2** | **Remove the `triggered_at − 60s` floor (the needle floor is the sweep's `lookback_cutoff` ONLY)** | **§2.1.1** (the floors table), **§3.3** | No floor is derived from `triggered_at` anywhere. Leg (A) has **no** floor (a floor drops evidence — v4's R4); leg (B)'s only floor is **`enqueued_at >= lookback_cutoff − 1h`** (B4's **ratified** slack); leg (C) has none. Test **(p)** + the floor-direction test **(t)**. ⚠ The edge-of-window hazard leg (B)'s floor creates is **CLOSED by that 1 h slack** — §11.2. |
| **3** | **Admit `'failed-to-dispatch'` in the verdict-write guard (else the marker never lands and rows are re-probed every 300 s ≈ 288 ticks)** | **§2.2** (`_RECEIPT_CORRECTABLE_STATES`), **§2.2.1** (the 288-tick consequence, spelled out), **§2.2.2** (the two closing seams) | The NEW constant is consumed by **exactly two** seams (`:1517` the callback, `:1557` the heal); the `:1407` resurrection guard and the `:1440`/`:1478` gates stay byte-identical. Tests **(l)**/**(m)**/**(r)** pin the landing. |
| **4** | **Delete the "job_item_id absent ⇒ never began" inference; state the asymmetry ONCE; record the re-drive-path writer (`redrive_execution` `:3167` → `:3274`; `:1478` admits `'dispatched'` without clearing the handle)** | **§2.7.1** (the asymmetry, stated once), **§2.4** (the claim keys on the lineage), **§3.3** (signals not used), **§6.6** (the fencing table: the mint site is OUT OF SCOPE) | The positive direction (lineage ⇒ began) is sound and is the ONLY direction used. The negative direction is FALSE and is used nowhere. The `:1478` allow-list admitting `'dispatched'` is recorded as the reason a NULL-handle row is not proof of anything. |
| **5** | **The `fire_began` contract** | **§2.7.1** (the definition + the forbidden derivation), **§2.7.2** (the write), **§2.7.3** (the call sites) | `fire_began` = `verdict.evidence_nonempty` — derived ONLY from the classifier verdict object, NEVER from a column. The write's `THEN 'dispatched'` arm is **defence-in-depth and unreachable via the supervisor flow** (proved by the step-(0) return order). |
| **6** | **The three call-site edits** | **§2.8** (the call-site LEDGER — six sites, because the gate's citation of "the real call at `supervisor.py:691`" is a transposition; the real production calls are `:578` and `:611`, and `tests/…/test_scheduled_fire_supervisor_pins.py:691` is the real-substrate direct call) | The signature becomes `(self, execution_id, reason, *, fire_began: bool = False) -> tuple[row, rowcount]`. Both fakes accept the keyword in the same commit; both production calls pass it by keyword; the counters move only on `rowcount == 1`. |
| **7** | **The full migration spec** | **§9** (in full) | BOTH columns (`redrive_attempts INTEGER DEFAULT 0` AND `supervisor_terminalized_at VARCHAR`), the house dual-driver header, "ROLLBACK POSTURE: additive only", a `-- DOWN` that LEAVES the columns (no new `DROP` token), both `ADD COLUMN IF NOT EXISTS` lines in `_ensure_postgres_columns` after `manager.py:9375-9380`, BOTH fields on the model AND in `to_dict` (`source/models.py:175-225`), the explicit `rollback_safe=true` + the `ENSEMBLE_ROLLBACK_SAFE=1` consequence, and the deliberate `KNOWN_SCHEMA_GEN` choice. |
| **8** | **Re-stamp BOTH packs** | **§8.3** (the pack obligation), **§9.5** (the commit series) | `por_b3_receipt_supervisor_unit_test.sh:46` (`EXPECTED_NODES=34`) **and** `por_b4_stale_running_sweep_unit_test.sh:48` (`EXPECTED_NODES=53`) are **BOTH** re-derived with the pack's own `--collect-only` method **and re-stamped in `PACKS.md` (`:329` and `:330`) in the SAME commit as the tests. **v4's claim that por_b4 is "unchanged" is WRONG** (F2) — the heal-pin mirror lands in `test_supervisor_riders_b4_pins.py`, which por_b4 slices. ⚠ **B2 (Design Gate #2):** the two `PACKS.md` rows are at **`:329`/`:330`** at the branch HEAD `84124b57a` (the `origin/latest` merge `4155e7d06` shifted them by one line again) — they were at **lines 317 and 318** at the OLD base `44853186e`, and `PACKS.md` is one of the two NON-BYTE-IDENTICAL lane-surface exceptions (§0.1). |
| **9** | **The test fixes** | **§8** (the five-clause smallest test + the additions + the in-place inversion of `test_instance_bearing_rows_skip_the_gate`) | The five clauses (a)–(e) are the commission's; the additions are the floor-direction test, the JobItem-creation-failure shape at probe AND claim, the marker-lands-on-`'failed-to-dispatch'` test, the two-tick end-to-end, the re-drive-path adapter writer, and the legacy-`'queued'` vs the widened heal. Every test names the mutation that must redden it. |
| **10** | **The `'queued'`-strand as a designed bound WITH A NUMBER** | **§6.1** (H1), **§7** (the data-backfill split) | **The designed bound is 0**: the 48 legacy `'queued'` rows produce **0 candidates, 0 claims, 0 re-drives, 0 terminalizations per tick, forever** — structurally, because `'queued'` is in NEITHER status arm of the select (`:1598-1605`). The 15 queued/NULL receipts are **not** in the re-drive path either. |
| **11** | **State the mint site `scheduler.py:3167` OUT OF SCOPE** | **§6.6** (the fencing table), **§9.6** (the commit series) | `SchedulerAdapter.redrive_execution` is **UNMODIFIED** — the whole adapter file is unmodified. The re-drive path is IN SCOPE for the *lineage* (it shares the needle) and OUT OF SCOPE for *modification*. |
| **12** | **State whether `find_running_by_instance` (`:563`) is kept alongside `find_live_by_id`** | **§2.1.2** | **KEPT — both.** `find_running_by_instance` (instance-scoped slow-start veto, `supervisor.py:563` → `task/repository.py:837`) is NOT replaced by the new delivery-scoped `find_live_by_id`; they are different scopes and both run (§2.1.2's table). |
| **13** | **List the never-started handle fix (`repository.py:1448`) in the fencing table as "modified — receipt write, not a firing decision"** | **§2.2.3** (the fix), **§6.6** (the fencing table row, verbatim classification) | `execution.instance_id = instance_id or execution.instance_id` — preserve or receive; never invent, never erase. Classified as a **receipt write**, not a firing decision. |
| **14** | **EXACTLY ONE cap increment per tick (accept → `redrive_count`; refuse → `redrive_attempts`), NEVER both** | **§2.6** (the accounting matrix, invariant I8), **§8** (clauses (c) and (d)) | The matrix is exhaustive and mutually exclusive: a landed/in-flight candidate moves neither; an accepted re-drive moves `redrive_count` (+1) and `redrive_attempts` (+1, at the claim); a refused re-drive moves `redrive_attempts` alone. **Never both for one disposition.** |
| **15** | **The design-of-record lands in the branch** | **§9.6** (commit #1 of the series), **§0.1** | This document is written to `.agents/shared/planning/scheduled-fire-supervisor-receipt/architecture-recommendation.md` **inside the lane worktree** and is **committed as commit #1** (the architect's cut was uncommitted; the implementer's step 1 commits it, with the Design Gate #2 closures applied). `/tmp` is NOT durable. |
| **16** | **The honesty corrections** | **§10.2** | "No NEW `'failed-to-dispatch'`" is **softened** until the three-source evidence and the floor fix land; the **`674/day → ~1/fire`** claim is marked **FALSE for the `ftd` class** until the verdict-guard fix lands; **N3** (the cancelled-vs-failed distinction) is surfaced. |
| **17** | **The citation corrections** (`scheduler.py:854` → `:3507`; `job_queue/models.py:154-160` → `job_queue/repository.py:154`; archive twin `models.py:251-258`; `_RECEIPT_OPEN_STATES` **FIVE** consumers) | **§1.1 R6**, **§2.2**, **§6.3**, **§9.2**, **§9.7**, **Appendix B** | `scheduler.py:854` is `manual_trigger`; the SCHEDULED mint is `:3507` (re-verified). The `job_queue/models.py:154-160` pointer is corrected (§9.7 states what each cite actually contains at the tip). The archive twin's **column block** is `models.py:251-258` (the class is `:228`). `_RECEIPT_OPEN_STATES` has **FIVE** consumers, not four (F1 — both v4 occurrences fixed). |
| **18** | **Record the ratifications** | **§10.1** | **R-A / R-B / R-C verbatim**, plus the leader's enqueue-grace ratification, plus the ×3 multiplier left OPEN — with the collision note (§0.2). |
| **19** | **`advance_execution_redrive_dispatched` records the re-drive's `job_item_id` (carried at `supervisor.py:702`)** | **§2.9** | **Q-c (RATIFIED by Design Gate #2): the optional adoption is SKIPPED** — the method keeps `job_item_id=None`, its signature is UNCHANGED, and the supervisor's call site is unchanged. Test **(s)** pins the NULL contract. The design holds either way (the classifier keys on the lineage, not the handle). |

---

## 6. HAZARD ANSWERS

### 6.1 H1 — LEGACY ROW SWEEP (48 `'queued'` + NULL-instance rows)

**Proven: the legacy `'queued'` population can NEVER enter the re-drive path — structurally, by the select's status predicate.**

```python
# repository.py:1598-1605
open_terminal = (
    ExecutionStatus.NEVER_STARTED.value,        # 'never-started'
    ExecutionStatus.FAILED_TO_DISPATCH.value,   # 'failed-to-dispatch'
)
stale_dispatched = (
    ExecutionStatus.DISPATCHED.value,           # 'dispatched'
    ExecutionStatus.TRIGGERED.value,            # 'triggered'
)
```

`'queued'` appears in **neither** arm, and the `WHERE` is `status IN (open_terminal) OR (status IN (stale_dispatched) AND triggered_at < stale_before)`. A `'queued'` row fails both disjuncts ⇒ it is never returned ⇒ never probed ⇒ never claimed ⇒ never re-driven.

> ### INVARIANT L — the `'queued'`-strand's DESIGNED BOUND, WITH ITS NUMBER
> **The bound is 0, and it is structural.** The census (commission-measured, §7) puts the all-time `'queued'` population at **48 rows** and the queued/NULL **receipts** at **15**. Under v5 those 48 rows contribute **0 candidates, 0 claims, 0 re-drives, 0 terminalizations, 0 log lines — every tick, forever** (48 × 0 = 0). The `'queued'` arm is not merely rare; it is **unreachable** by the re-drive path. The only number that can move is the **heal** count, and nothing drives a heal for them either (below).
>
> **The residual is a DATA population, not a code path.** The 48 legacy `'queued'` rows and the 15 queued/NULL receipts are an **ops/Emperor DATA BACKFILL** (§7), not ours.

- **The callback cannot reach them at any gate width** — it is keyed by `job_item_id`, written at exactly ONE place (`:1411`, the instance-bearing dispatch path), and the A.1 `instance_id` guard at `:1518` is a second barrier. A NULL-instance row is unreachable.
- **The heal seam CAN reach them** (keyed by `execution_id`; its gate `_RECEIPT_OPEN_STATES` already includes `'queued'`) — **but nothing DRIVES it for them**, because they are not candidates. v5 does not change that: **it does not add `'queued'` to the candidate select**, because doing so would simultaneously make them re-drive-eligible — exactly what this hazard forbids. A probe/re-drive **split** that heals them is a **follow-up**, not this release.
- **The commission forbids backfills and manual dispositions.** v5 claims no closure over the 48 rows and performs no write against them. The design's forward guarantees are unaffected by their presence.
- **Disclosed:** the *legacy `'failed-to-dispatch'`* rows (as opposed to `'queued'`) **are** candidates and **are** healed by v5's step (0) — that is the (iii) correction path, and it is the mechanism that repairs tonight's damage without a backfill.

### 6.2 H2 — VACUOUS-HEAL

The predicate is §3. The anti-vacuity properties:

- **`LANDED` requires positive evidence** — a `done` JobItem or a terminal Task. An absent lineage is `NO_DELIVERY`, never `LANDED`. **The heal cannot fire on missing data.**
- **The Task decides the turn (§3.2's ladder)** — a live Task holds the receipt OPEN (case (ii) is never closed), and a terminal Task LANDS the truth even when the JobItem still reads `'active'` (R-B's class is not left silent). The landed-vs-live conflict is resolved by the **newest** row per layer.
- **`LANDED` carries an `outcome`** — `completed` ⇒ `outcome='completed'`; anything else ⇒ `outcome='error'`. So a genuinely failed delivery is never recorded as `failed-to-dispatch`, and never healed as `completed`.
- **`DEAD` is its own label** — a dead JobItem heals to `executed` + `error`, never to `completed`.
- **The heal refuses without an instance handle** (A.1, `:1559`) and the candidate is still never re-driven — the delivery did land.
- **`BEGAN` is the anti-vacuity escape for counter-path B**: a committed Task with no JobItem is neither "landed" (nothing resolved) nor "never began" (evidence exists). Without this state the predicate would be forced to lie in one direction or the other — and the lie it would be forced into is a **second delivery** (§3.1.1).
- **`UNKNOWN` is counted, never silently swallowed** — it has **TWO sources**: a resolver that **raises** ⇒ skip + `skipped_lineage_unavailable` + the ERROR marker `_SCHEDULED_SUPERVISOR_LINEAGE_READ_FAILED` (+ `errors`); a resolver that **returns** `UNKNOWN` (e.g. an unparseable lookback cutoff) ⇒ the benign INFO skip `_SCHEDULED_SUPERVISOR_LINEAGE_VERDICT_NOT_NO_DELIVERY` + `skipped_lineage_verdict_not_no_delivery` (no error bump). Either way it is never re-driven.

### 6.3 H3 — DOUBLE-COUNT

Every consumer of the constant I widen:

| Consumer | Constant | Change |
|---|---|---|
| `upsert_execution_dispatched` `:1407` | `_RECEIPT_OPEN_STATES` | **NONE — byte-identical.** This is the resurrection guard. |
| `record_execution_never_started` `:1440` | `_RECEIPT_OPEN_STATES` **+ its own broader allow-list** | **NONE** on the guard (byte-identical). The `:1448` handle line is modified (§2.2.3) — a write, not a gate. |
| `record_execution_failed_to_dispatch` `:1478` | `_RECEIPT_OPEN_STATES` **+ its own broader allow-list** | **NONE** — byte-identical. (Its allow-list admitting `'dispatched'` is RECORDED as a fact — gate item 4 — not changed.) |
| `record_execution_terminal_by_job` `:1517` | **`_RECEIPT_CORRECTABLE_STATES`** (new) | Widened by `'failed-to-dispatch'` **only**. |
| `heal_execution_receipt_executed` `:1557` | **`_RECEIPT_CORRECTABLE_STATES`** (new) | Widened by `'failed-to-dispatch'` **only**. |

`git grep -n "_RECEIPT_OPEN_STATES" origin/latest -- '*.py'` returns **exactly six lines**, all inside `repository.py` — the definition plus the **FIVE** uses tabulated above. No external consumer exists. (⚠ v4 said "FOUR" twice; **FIVE** is correct — F1.)

The two widened seams each have exactly ONE production caller (`execution_receipt.py:53` and `supervisor.py:328-330`). Their behaviour change is confined to rows that carry a `job_item_id` (callback) or a `LANDED`/`DEAD` lineage verdict (heal) — in both cases a row that demonstrably delivered. **No genuine `failed-to-dispatch` row changes behaviour**, because the adapter's writer never sets `job_item_id` and no delivery exists to produce a `LANDED` verdict.

### 6.4 H4 — CONCURRENCY

The supervisor ticks every 300 s; the callback fires independently. **Four DB-level guards, all conditional UPDATE + rowcount:**

| Guard | Statement | Why safe |
|---|---|---|
| `record_execution_terminal_by_job` | `UPDATE … WHERE job_item_id=? AND status IN (_RECEIPT_CORRECTABLE_STATES) AND instance_id IS NOT NULL` | A single statement evaluated against the current row version under MVCC. The read-then-write at `:1510-1528` is replaced, so there is no window in which a stale read overwrites a concurrent write. |
| `heal_execution_receipt_executed` | same shape, keyed by `execution_id` | Idempotent with the callback: both target `executed`; whichever commits first wins, the other's rowcount is 0. |
| `terminalize_execution_redrive_failed` | `UPDATE … WHERE execution_id=? AND status IN (_REDRIVABLE_RECEIPT_STATES)` | **The load-bearing one.** A callback that closed the row to `executed` between the supervisor's read and its write makes this UPDATE match zero rows ⇒ the correction is never overwritten. This is the concrete fix for verified fact 2. |
| `claim_execution_redrive` | `UPDATE … WHERE status IN (…) AND redrive_count < ? AND redrive_attempts < ? AND (redriven_at IS NULL OR redriven_at < ?) AND NOT EXISTS(A) AND NOT EXISTS(B) AND NOT EXISTS(C)` | Decision + stamp + **both** budget bounds in ONE statement. Two concurrent sweeps cannot both claim (the `redriven_at` predicate), neither can claim a row whose lineage is non-empty, and neither can push a row past the attempt cap (the `redrive_attempts < ?` bound — **N1**: the cap lives INSIDE the same WHERE clause, not in a Python-side pre-check a concurrent claim could slip past). |

**Disclosed residual:** the claim's lineage `NOT EXISTS` is evaluated against the statement's snapshot. A fire whose enqueue commits **after** that snapshot but **before** the re-drive's own enqueue can still produce two deliveries. This window is bounded by the ≥180 s enqueue-grace (the fire's enqueue settles in seconds) and is **not** provably zero — see R1.

### 6.5 H5 — ONE-TIME vs RECURRING

**Recurring fires carry no dispatch key** (`scheduler.py:3373-3386` — only `SCHEDULE_TYPE_ONE_TIME` sets `idempotency_key`; a constant key across recurring fires "would collapse the whole schedule into one JobItem → silent schedule death"). So the substrate's dedup is **not** an available at-most-once authority here.

**The proof that v5 cannot fire a recurring fire twice:**

1. `execution_id` is a fresh UUID4 per fire (`scheduler.py:3507`), so the lineage needle identifies exactly one fire.
2. INVARIANT R refuses a re-drive of `E` whenever `L(E) ≠ ∅`.
3. A second delivery for `E` requires a re-drive of `E` to reach the enqueue.
4. By (2), that requires `L(E) = ∅` — i.e. **no first delivery exists**.
5. ∴ a second delivery for `E` is possible only if the first never happened. **At-most-once per execution, by construction.**

The enqueue-grace (§10.1) closes the one hole in step 4: a fire whose enqueue is *in flight* has `L(E) = ∅` transiently. The ≥180 s grace means the supervisor cannot classify such a row `NO_DELIVERY` while its enqueue is still running.

**Additional, non-authoritative backstops** (defence in depth, not the authority): the adapter's execution semaphore (`scheduler.py:3259`) serialises a live fire against a re-drive, and `redrive_execution`'s step (2) refuses when the pinned caller is busy. Both are **in-process and in-memory** — they do not survive a restart and they do not cover the instance-bearing leg. Per the skill's corollary, they are not at-most-once guarantees.

### 6.6 H6 — THE FIRING-PATH FENCE + ★ THE THREE FIRE-PATH STATUS WRITERS (NV3)

**The fired path must not change when a wake is delivered.** v5 touches exactly three production files: `daemon/services/scheduled_fire_supervisor.py`, `daemon/repositories/source/repository.py` and `daemon/repositories/source/models.py` (plus `daemon/manager.py`'s DDL list and the migration).

**Named UNMODIFIED functions:**

| Function | File | Why it must not change |
|---|---|---|
| `SchedulerAdapter.redrive_execution` | `daemon/sources/adapters/scheduler.py:3167` | The re-drive's own guard chain (age cap, deferrable target, semaphore, `_execute_run`). **The whole adapter file is unmodified.** (Gate item 11: the MINT SITE is OUT OF SCOPE.) |
| `_emit_scheduled_message` / `_execute_run` / `_route_via_job_queue` | `daemon/sources/adapters/scheduler.py` | The fire path — the metadata builder, the enqueue, the receipt writes. |
| `_write_receipt_dispatched` / `_write_receipt_failed_to_dispatch` | `daemon/sources/adapters/scheduler.py:1824-1885` | The fire path's fail-soft receipt writers. (The `task_id` isinstance defect at `:1838-1840` is **reported, not fixed** — it is in the fenced file. NV2.) |
| `_make_scheduled_fire_redrive` | `daemon/api.py:646-757` | The re-drive callback — two legs (`resume_processing_job` / `redrive_execution`). Unmodified. |
| The supervisor wiring | `daemon/api.py:2450-2456` | `ScheduledFireSupervisor(manager, redrive_callback=…)`. Unmodified. |
| `InstanceManager.resume_processing_job` | `daemon/manager.py:15398` | The F2 make-claimable + wake entry. Unmodified. |
| `make_execution_receipt_callback` | `daemon/services/execution_receipt.py:36-77` | The callback's call site (`:53`). Unmodified. |
| `enqueue_message_job` / `_prepare_enqueued_message` | `daemon/services/instance_messaging.py` | The Task + MQ + JobItem commit chain. Unmodified. |
| `record_execution_start` / `record_execution_never_started` (the GATE at `:1440`) / `record_execution_failed_to_dispatch` / `upsert_execution_dispatched` | `daemon/repositories/source/repository.py:1261/1418/1455/1383` | The fire path's receipt writers — byte-identical, including `_RECEIPT_OPEN_STATES`. |

**★ THE ONE MODIFICATION TO A FIRE-PATH RECEIPT WRITE (gate item 13), with the gate's classification:**

| Site | File | Classification | Change |
|---|---|---|---|
| `record_execution_never_started` — the `execution.instance_id = instance_id` line at **`repository.py:1448`** | `daemon/repositories/source/repository.py` | **"modified — receipt write, not a firing decision"** | `execution.instance_id = instance_id or execution.instance_id` — preserve or receive; **never invent a handle, never erase one.** The row's STATUS and the wake timing are untouched. |

**★ THE THREE FIRE-PATH STATUS WRITERS (NV3) — the complete enumeration.** Wherever this document reasons about *which statuses can be written where*, these three are the answer:

| # | Writer | Site | Writes | Its guard | Writes `instance_id`? | `outcome`? | Under v5 |
|---|---|---|---|---|---|---|---|
| **W1** | `record_execution_complete` | `repository.py:1292-1326` (write block `:1318-1320`) | `status`, `error_message`, `completed_at` | **ONE carve-out only** (`:1312-1316`): a generic `failed` must not clobber `failed-to-dispatch`. **No allow-list.** | **NEVER** | **NEVER** | **UNCHANGED — out of scope** (the fire path's generic writer). ⚠ Its residual is disclosed below. |
| **W2** | `record_execution_failed_to_dispatch` | `repository.py:1455-1491` | `status`, `error_message`, `redrive_reason`, `completed_at` | `_RECEIPT_OPEN_STATES` ∪ `{never-started, failed-to-dispatch, failed, skipped, deferred}` (`:1478-1484`) | **NEVER** | **NEVER** | **UNCHANGED — byte-identical.** Its allow-list **admits `'dispatched'`** ⇒ it can flip a `'dispatched'` row to `'failed-to-dispatch'` **without clearing the handle** — the re-drive-path writer recorded in gate item 4 (§2.7.1). |
| **W3** | `terminalize_execution_redrive_failed` | `repository.py:1746-1763` | `status`, `redrive_reason`, `error_message`, `completed_at` | **NONE** (no allow-list at all) | **NEVER** | **NEVER** | **CHANGED — this is the fix.** Allow-list + rowcount + the `fire_began` verdict + the `supervisor_terminalized_at` marker (§2.3, §2.7, §2.8). |

**W1's residual — disclosed, NOT fixed by this lane.** `record_execution_complete`'s only guard protects `failed-to-dispatch` from a generic `failed`. It does **not** protect an **`executed`** row: a late generic `failed` (the adapter's `_record_execution_complete` helper at `scheduler.py:1791-1802`, used at `:1352` `skipped`, `:2045`/`:2550`/`:2576`/`:2632` `failed`, `:2364`/`:2678`/`:2879` `deferred`) **can overwrite an `executed` receipt with `failed`**. That is the same class as W3's defect, in the fire path.

**Decision: OUT OF SCOPE for this release** — it is the fire path's writer, the commission fences it, and none of the 19 required changes covers it. **It is recorded here so the release report can state it honestly.** If the implementer wants it closed, the minimal amendment is a two-line allow-list on W1 (`status NOT IN ('executed', 'dispatched', 'never-started')` ⇒ refuse), which changes no wake timing; §11.5 argues why it is tempting and why it is still not this lane.

**The tests that pin the unmodified path** (all four named by the commission, verified present at tip):

| Test | Node | What it pins |
|---|---|---|
| `test_blocker1_real_api_callback_drives_the_f2_entry` | `tests/unit/services/test_scheduled_fire_supervisor_pins.py:274` | The REAL `api.py` callback drives `resume_processing_job` with the REAL production signature. |
| `test_blocker1_no_task_found_is_a_truthful_refusal` | `…:332` | `resume_processing_job → None` surfaces as `{"status": "refused", "error": "no_task_found"}` — never a fake dispatch. |
| `test_rearm_claim_pin_next_fire_turn_and_receipt` | `tests/unit/services/test_execution_receipt_pins.py:396` | The re-arm leaves a receipt shaped `(dispatched|executed)` with `instance_id` and `job_item_id`. |
| `test_rearm_semaphore_timeout_rearm_leaves_a_truthful_receipt` | `…:464` | A saturated fire leaves `never-started` + NULL `instance_id` — **and this is the pin that forbids widening the correctable set to `never-started`.** |

**Additional pins that must stay green and do:** `test_addendum_a_closed_vocabulary_membership` (`…:150`) — v5 adds **no** `ExecutionStatus` member; `test_slow_start_task_processing_not_redriven` (`supervisor pins:141`) — the task-running leg is retained as a conservative veto (the instance is **shared** across fires, so a running task may belong to a different execution); `test_terminal_instance_failed_loud_no_resurrection` (`…:151`) — uses `"terminated"`, still in `_DEAD_INSTANCE_STATUSES`; `test_lookback_bound_legacy_rows_untouched` (`…:183`) — the select's signature is unchanged; `test_triggered_rows_join_the_stale_class` (`…:645`) — the enqueue-grace still bounds selection.

### 6.7 H7 — "WHAT THIS DOES NOT FIX" (v4's §8, carried forward)

⚠ **The `N1`–`N10` ids in the table below are v4's "what this does NOT fix" list — they are NOT the Design Gate #2 closure ids** (`DG-N1` / `DG-N2` / `DG-N4`, §0.3). The two families **never** share a meaning; cite this table's items as **`§6.7 N1`–`N10`**.

| # | Not fixed | Why |
|---|---|---|
| **N1** | **The 48 legacy `'queued'` + NULL-instance rows.** | They are not candidates (`'queued'` ∉ either status arm), so nothing drives a heal for them. The commission forbids backfills and manual dispositions. A probe/re-drive **split** that heals them is a follow-up — adding them to the select as-is would make them re-drive-eligible, which H1 forbids. |
| **N2** | **The `closed` flag lies on a refusal.** `execution_receipt.py:57` computes `closed = row is not None`, and the A.1 refusal at `:1518-1520` returns the **row** ⇒ `closed=True` for a receipt that was NOT closed. | Pre-existing; v5 does not change the return contract. Fixing it changes an observability payload other lanes consume. **OUT OF SCOPE, named as a follow-up.** |
| **N3** | **The cancelled-vs-failed distinction** in the receipt `outcome` (the house's closed two-value vocabulary). | The heal mirrors the callback rather than widening it — deliberate. A cancelled fire is recorded as `outcome='error'`. **Surfaced in the honesty section too (§10.2), per gate item 16.** |
| **N4** | **The counter-path B orphaned pending Task.** v5 refuses the second delivery but does not recover the committed MQ/Task. | That needs its own seam; recovering it here would couple two repairs. |
| **N5** | **Delivery lineage does not survive source-GC.** The archive writer enumerates columns explicitly (`repository.py:843-855`). | Identical to today for `task_id`/`job_item_id`/`outcome`/`redrive_*`. Disclosed, not introduced. |
| **N6** | **Fires whose evidence is GC'd or whose metadata is rewritten.** | A deleted JobItem (`deleted_at IS NOT NULL`) or a stripped `execution_id` blinds the probe. No retention policy exists today; if one is added, scheduler MQ rows must outlive the lookback. |
| **N7** | **The live in-flight TOCTOU window** (a fire committing after the claim's snapshot). | Bounded by the enqueue-grace, not provably zero. See R1. |
| **N8** | **Non-scheduler double-fire vectors.** | None known — the re-drive path is the only second-delivery minter. Out of scope by construction. |
| **N9** | **`record_execution_failed_to_dispatch` has zero test coverage** (v3's finding; still true — zero hits under `tests/`). | v5 adds no test for it; it is the fire path's writer and is fenced unmodified. |
| **N10** | **The 674 false-ERROR/day volume is reduced, not eliminated.** | (ii) demotes the terminalization and refusal sites; `:242`, `:256`, `:273`, `:438`, `:708` legitimately remain ERROR. **Plus the gate's honesty correction (§10.2): the `674/day → ~1/fire` figure is FALSE for the `ftd` class until the verdict-guard fix lands.** |

---

## 7. ★ THE ACCEPTANCE FRAME (gate item A3 — VERBATIM)

> THE FOUR RECEIPT CASES, which today are INDISTINGUISHABLE in the receipt surface (that indistinguishability IS the defect — the fix's acceptance is that they become distinguishable):
>   (i)   ran and SUCCEEDED           -> status='executed', outcome='completed'
>   (ii)  STILL RUNNING (in-flight)  -> status stays OPEN ('dispatched'); the supervisor SKIPS it; NEVER 'failed-to-dispatch'
>   (iii) failed for real             -> status='executed', outcome='error'
>   (iv)  delivery NEVER started      -> status='never-started' (or 'failed-to-dispatch' when the ENQUEUE/CLAIM path itself failed)
> The receipt's `status` is the DELIVERY state; the turn's result rides on `outcome`. (i) and (iii) are NOT collapsed — both are 'executed', distinguished by 'outcome'. Case (ii) is the one that produced the false verdict: the 2026-11-25 watch ran 22:00:00Z -> 23:03:34Z (63 min) and was written 'failed-to-dispatch' while still running.
> POST-CEREMONY BASELINE: 4 false 'failed-to-dispatch' rows all-time (every one on a done/completed delivery) · 19 false receipts (15 queued/NULL + 4 failed-to-dispatch) across 31 schedules · 674 false ERROR lines/day (562 DEAD_LINEAGE + 102 CAP_TERMINAL) — a LOWER BOUND, the module carries NINE further distinct ERROR markers · 33 distinct schedules carrying a false-looking receipt · this schedule's own 7-day status mix queued 24 / completed 7 / deferred 6 / failed-to-dispatch 4 / dispatched 1 · all-time schedule_executions census queued 48 / completed 11 / deferred 8 / failed-to-dispatch 4 / executed 1.
> MOVABLE BY THE PROMOTED RELEASE: no NEW 'failed-to-dispatch' rows on completed deliveries; no DEAD_LINEAGE/CAP_TERMINAL lines for delivered fires; this watch's own execution row reading a truthful terminal state; each per-fire receipt reading the state above; the ~674/day false-ERROR volume dropping to ~1/fire; the residual re-drivable vector closed as a DESIGNED property of the re-drive path.
> NOT MOVABLE — DATA, AND NOT OURS (the release must NEVER be reported as closing these): the 48 legacy 'queued'/NULL rows and the 15 queued/NULL receipts are a DATA BACKFILL (ops/Emperor call); the 4 all-time false 'failed-to-dispatch' rows are HISTORICAL (a code fix MAY heal some on a later tick — only those still inside the lookback window whose delivery is still resolvable — but there is NO backfill); the 33 false-looking-schedule count is HISTORICAL and will NOT drop without a backfill.

### 7.1 The movable-vs-data-backfill split — what the release report may and may not say

| The release MAY say | The release MUST NOT say |
|---|---|
| "no NEW `'failed-to-dispatch'` rows on completed deliveries" — **once the three-source evidence and the floor fix are live** (§10.2 softens this until then) | "the 4 all-time false `'failed-to-dispatch'` rows are closed" — they are HISTORICAL; a later tick MAY heal some (only those still inside the lookback window whose delivery is still resolvable) and there is **NO backfill** |
| "no DEAD_LINEAGE/CAP_TERMINAL lines for delivered fires" | "the 48 legacy `'queued'`/NULL rows are closed" — **DATA BACKFILL**, an ops/Emperor call |
| "this watch's own execution row reads a truthful terminal state" | "the 33 false-looking-schedule count dropped" — it is HISTORICAL and will **not** drop without a backfill |
| "each per-fire receipt reads the state above" (i)/(ii)/(iii)/(iv) | "the 15 queued/NULL receipts are closed" — **DATA BACKFILL** |
| "the residual re-drivable vector is closed as a DESIGNED property of the re-drive path" | "the false-ERROR volume is gone" — see §10.2: the `674/day → ~1/fire` figure is **FALSE for the `ftd` class** until the verdict-guard fix lands |
| "the ~674/day false-ERROR volume is reduced" (not "eliminated") | "the false-ERROR volume dropped to ~1/fire" — see §10.2 |

---

## 8. THE TEST LIST

### 8.1 Where the tests land — and the pack obligation (BOTH packs — F2 FIXED)

The tests split by **substrate**, and each file lands in a **different pack**:

| Substrate | File | Pack | Why here |
|---|---|---|---|
| **REAL substrate** (hermetic in-memory SQLite + the REAL `SQLModelSourceRepository`) | `tests/unit/services/test_supervisor_riders_b4_pins.py` — new class `TestReceiptTruthRealSubstrate`, **beside** `TestNit1RealSubstrate` (which already holds the heal pin to mirror: `test_healed_receipt_leaves_the_candidate_set`, `:470-492`, assertion `assert [c["execution_id"] for c in candidates] == []`) | **`por_b4_stale_running_sweep_unit_test.sh`** (`:48`, `EXPECTED_NODES=53`, slices this file at `:66`) | The heal-pin mirror lands **beside the pin it mirrors** — and this file's node count therefore MOVES. |
| **FAKE-repo flow** (drives the REAL `ScheduledFireSupervisor.sweep_once()`) + the real-substrate receipt tests | `tests/unit/services/test_scheduled_fire_supervisor_pins.py` — new class `TestReceiptTruthLane` (the file already imports `create_engine` / `SQLModel` / `SQLModelSourceRepository` at `:28-32` and already carries a real-substrate `receipt_repo` fixture used by `:645` and `:671`) | **`por_b3_receipt_supervisor_unit_test.sh`** (`:46`, `EXPECTED_NODES=34`, slices this file at `:62`) | The flow tests need the fake repo's `claimed` / `terminalized` / `healed` recorders — which the file already has. |

> ### F2 — FIXED: **BOTH** packs are re-stamped
> v4 claimed that `test_supervisor_riders_b4_pins.py` gets "ONE in-place edit and NO new nodes ⇒ the `por_b4` pack's `EXPECTED_NODES=53` is **unchanged** and needs **no** re-stamp." **That is WRONG.** The heal-pin mirror — clause (b), the two-tick end-to-end, and the real-substrate lineage/claim tests — **lands in `test_supervisor_riders_b4_pins.py`**, which `por_b4` slices at `:66`. ⇒ **BOTH** packs' `EXPECTED_NODES` change and **BOTH** `PACKS.md` rows (`:329` for por_b3, `:330` for por_b4) are re-stamped **in the same commit as the tests**. (⚠ **B2**: `:329`/`:330` are the row numbers at the branch HEAD `84124b57a` — the `origin/latest` merge `4155e7d06` shifted them by one line again; they were at **lines 317 and 318** at the OLD base `44853186e` — `PACKS.md` MOVED between the two shas.)

**⇒ THE PACK OBLIGATION (mandatory, same commit):**

1. Re-derive EACH count with the pack's **OWN** collect method — the slicing proof at `por_b3:86-101` / `por_b4:91-…`:
   ```
   pytest -p no:randomly -p no:xdist --collect-only -q --color=no \
     tests/unit/services/test_execution_receipt_pins.py \
     tests/unit/services/test_scheduled_fire_supervisor_pins.py
   ```
   and set `EXPECTED_NODES` to the `N tests collected` figure — **for por_b3 AND for por_b4** (por_b4's slice is `test_stale_running_sweep_pins.py` + `test_stale_running_sweep_rider_pins.py` + `test_supervisor_riders_b4_pins.py`).
2. **NEVER** derive it by grepping `def test_` — a parametrized fixture multiplies nodes. The **collected** number is authoritative.
3. Re-stamp the `PACKS.md` rows for `por_b3_receipt_supervisor_unit_test` (`:329`) **and** `por_b4_stale_running_sweep_unit_test` (`:330`) — **including the prose** (the per-file node breakdown and the census provenance), matching the house shape at `PACKS.md:329`.

### 8.2 ★ THE COMMISSION'S FIVE-CLAUSE SMALLEST TEST (gate item 9 / P5) — the one to write FIRST

v4's "smallest test" was the OLD heal pin (`test_healed_receipt_leaves_the_candidate_set` in isolation). **The commission's smallest test is the FIVE-CLAUSE test below** — it is the acceptance frame's four cases, expressed as one test's five assertions. It is written **hermetically** (in-memory SQLite + the REAL `SQLModelSourceRepository`), and the 63-minute case is **MODELLED, never slept**.

```python
class TestReceiptTruthRealSubstrate:
    """The five-clause smallest test — the commission's acceptance frame.

    House shape: hermetic in-memory SQLite + the REAL SQLModelSourceRepository
    (mirrors TestNit1RealSubstrate's fixtures).
    """

    def test_five_clause_receipt_truth(self, src_engine, repo):
        # A candidate whose delivery JobItem is done/completed.
        _seed_candidate(repo, "exec-A", status="failed-to-dispatch",
                        instance_id="inst-1", job_item_id="job-1")
        _seed_job_item(src_engine, "job-1", admission_state="done",
                       terminal_reason="completed")

        # (a) it must NOT be terminalized
        out = await _supervisor(repo).sweep_once()
        assert repo.terminalized == [], out            # (a) never terminalized

        # (b) it must NOT reappear in the next tick's candidate set
        candidates = repo.select_supervisor_candidates(
            "2026-11-24T12:00:00+00:00", "2026-11-23T00:00:00+00:00", 200)
        assert [c["execution_id"] for c in candidates] == []   # (b)

        # (c) it must NOT bump redrive_count
        row = repo.get_latest_execution("sched-1")
        assert row.redrive_count == 0                    # (c)
        assert row.redrive_attempts == 0                 # (c) — neither counter

    def test_refused_redrive_does_not_increment_the_cap(self, src_engine, repo):
        # (d) a REFUSED re-drive must NOT increment the cap
        _seed_candidate(repo, "exec-B", status="never-started")
        out = await _supervisor(repo, callback=_refusing_callback).sweep_once()
        row = repo.get_latest_execution("sched-1")
        assert row.redrive_count == 0                    # (d) the BUDGET is untouched
        assert row.redrive_attempts == 1                 # (d) only the ATTEMPT moved
        assert out.skipped_redrive_refused == 1, out

    def test_a_fire_longer_than_the_deadline_is_not_terminalized(self, src_engine, repo):
        # (e) a fire legitimately longer than the old flat deadline.
        #     MODELLED: the age is DATA (triggered_at = now - 63 min) and the
        #     liveness is the EVIDENCE row. The test NEVER sleeps 63 minutes.
        _seed_candidate(repo, "exec-C", status="dispatched",
                        triggered_at=(now - timedelta(minutes=63)).isoformat())
        _seed_job_item(src_engine, "job-C", admission_state="active")
        out = await _supervisor(repo).sweep_once()
        assert repo.terminalized == [], out              # (e) never terminalized
        assert repo.claimed == [], out                   # (e) never re-driven
```

**Non-vacuity for the five-clause test as a whole.** Each clause is red by a DIFFERENT mutation:

| Clause | The mutation that MUST redden it |
|---|---|
| (a) not terminalized | restore `'completed'` to `_DEAD_INSTANCE_STATUSES` (the pre-v4 dead-lineage tuple) ⇒ the row is terminalized ⇒ RED |
| (b) not in the next tick's candidate set | drop the heal (or the (iii) widening) ⇒ the row stays `'failed-to-dispatch'` ⇒ still selected ⇒ RED |
| (c) `redrive_count == 0` | reach the claim ⇒ `redrive_attempts` becomes 1 ⇒ RED |
| (d) refused ⇒ `redrive_count == 0` | restore the claim-time `redrive_count += 1` ⇒ RED |
| (e) 63-minute fire not terminalized | remove the `LIVE` branch (or the Task/JobItem live sets) ⇒ RED |

### 8.3 The rest of the test list — the commission's additions + v4's suite

**All in the two files of §8.1. Non-vacuity argument for the class as a whole:** every test drives the REAL `ScheduledFireSupervisor.sweep_once()` (or the REAL `SQLModelSourceRepository`) and asserts on OBSERVABLE WRITES (`repo.terminalized`, `repo.claimed`, `repo.healed`, the redrive-callback call list, the row's persisted status) — never on a log line or a mock's internal state. Each is paired with the mutation that must turn it RED.

| # | Test | Proves | Non-vacuity (the mutation that MUST redden it) |
|---|---|---|---|
| **(a)** | `test_five_clause_receipt_truth` | the commission's five clauses | see §8.2 |
| **(b)** | `test_healed_row_leaves_the_next_tick_candidate_set` | after the heal, the next `select_supervisor_candidates` returns `[]` for that execution — mirroring `TestNit1RealSubstrate::test_healed_receipt_leaves_the_candidate_set` (`:470-492`), verbatim assertion `assert [c["execution_id"] for c in candidates] == []` | drop the heal ⇒ the row stays `failed-to-dispatch` ⇒ still selected ⇒ RED |
| **(c)** | `test_landed_delivery_does_not_bump_the_redrive_budget` | `redrive_count == 0` **and** `redrive_attempts == 0` after a landed candidate is processed | reach the claim ⇒ `redrive_attempts` becomes 1 ⇒ RED |
| **(d)** | `test_refused_redrive_spends_no_budget` | a re-drive whose outcome is `{"status": "refused", …}` leaves `redrive_count == 0` (and `redrive_attempts == 1`) | restore the claim-time `redrive_count += 1` ⇒ RED |
| **(e)** | `test_sixty_three_minute_live_delivery_is_not_terminalized` | **MODELLED**, never slept | remove the `LIVE` branch ⇒ RED |
| **(f)** | `test_began_fire_with_no_jobitem_is_never_redriven` | **counter-path B**: a real-substrate row `failed-to-dispatch` + a committed `message_queue` row carrying `scheduler.execution_id` + a `pending` Task, **no JobItem**. The sweep performs ZERO re-drives and ZERO terminalizations. | remove the MessageQueue leg from the resolver ⇒ `NO_DELIVERY` ⇒ re-drive ⇒ RED |
| **(g)** | `test_false_terminalized_row_with_handles_mints_no_second_delivery` | **counter-path A**: a row `failed-to-dispatch` with `job_item_id=J` + `instance_id=I`, its JobItem `done`/`completed`. The sweep heals it to `executed` and the redrive callback is **never invoked** (`calls == []`). | remove the (iii) widening ⇒ the heal refuses ⇒ falls through ⇒ RED. **This is the test A's approach would have failed.** |
| **(h)** | `test_legacy_queued_null_instance_rows_never_enter_the_redrive_path` | 48 `'queued'` + NULL-instance rows over completed deliveries: the select returns **none** of them, the callback is never invoked, `redrive_count` stays 0. | add `'queued'` to `open_terminal` ⇒ RED |
| **(i)** | `test_probe_unavailable_fails_closed` | a lineage read that RAISES ⇒ the candidate is skipped, no claim, no terminalize, no re-drive; `skipped_lineage_unavailable == 1` | restore fail-open ⇒ RED |
| **(j)** | `test_dead_lineage_ignores_the_reusable_completed_status` | a `NO_DELIVERY` row whose instance is `'completed'` is **not** dead-lineage-terminalized; the same row with `'terminated'` **is**. | restore `'completed'` in the tuple ⇒ RED |
| **(k)** | `test_terminalize_refuses_to_flip_an_executed_row` | real substrate: `terminalize_execution_redrive_failed` on an `executed` row leaves it `executed` (**rowcount 0**). **The direct pin for verified fact 2.** | restore the unconditional write ⇒ RED |
| **(l)** | `test_callback_closes_a_falsely_terminalized_row` | **(iii)**: `record_execution_terminal_by_job(J, 'completed')` closes a `failed-to-dispatch` row that carries `J`. | revert to `_RECEIPT_OPEN_STATES` ⇒ RED |
| **(m)** | `test_heal_closes_a_falsely_terminalized_row` | **(iii)**: the heal seam closes a `failed-to-dispatch` row keyed by `execution_id`. | revert ⇒ RED. **This is the test A's approach would have failed.** |
| **(n)** | `test_resurrection_guard_is_not_widened` | **(iii)'s boundary**: `upsert_execution_dispatched` on an `executed` row leaves it `executed` — the `:1407` guard is intact. | widen `_RECEIPT_OPEN_STATES` instead of adding the new constant ⇒ RED |
| **(o)** | `test_claim_refuses_when_the_lineage_shows_a_delivery` | **INVARIANT R**: `claim_execution_redrive` on a row with a JobItem OR a MessageQueue OR a Task in its lineage returns `lineage-exists` and spends **no** budget. **All three sources, one test each** (the gate's item 1). | remove any one `NOT EXISTS` ⇒ RED |
| **(p)** | `test_lineage_probe_has_no_time_floor` | A JobItem whose `created_at` is **older** than `lookback_cutoff` is still found. **The direct pin for §1.1 R4.** | restore `created_at >= lookback_cutoff` ⇒ RED |
| **(q)** | `test_redrive_attempts_bounds_the_refusal_loop` | A row refused `max_attempts` times is dropped **before** the claim (service-layer skip); `redrive_count` stays 0 throughout. | remove the attempts bound ⇒ RED |
| **(r)** | ★ `test_marker_lands_on_a_failed_to_dispatch_row` | **Gate item 3**: the delivery-completed callback (and the heal) land the truth **on a row that already reads `'failed-to-dispatch'`** — the row becomes `'executed'`. Without this the marker never lands and the row is re-probed every 300 s (≈288 ticks). | revert either closing seam to `_RECEIPT_OPEN_STATES` ⇒ RED |
| **(s)** | ★ `test_the_re_drive_path_leaves_the_job_item_id_null` | **Gate item 19 — Q-c (RATIFIED): the optional adoption is SKIPPED.** After an accepted re-drive, the row's `job_item_id` is **still NULL** — the re-drive path does **NOT** write the handle. This is the pinned contract: the test asserts the NULL, and `advance_execution_redrive_dispatched`'s signature is unchanged. | write the handle (adopt §2.9's amendment) ⇒ RED (the pin is the contract) |
| **(t)** | ★ `test_the_floor_direction` | **Gate item 2 / the floor-direction test**: the floor is a **LOWER** bound on the sweep's `lookback_cutoff` ONLY — (i) evidence **newer** than the cutoff is always found; (ii) evidence **older** than the cutoff is found on leg (A) (the JobItem leg has **no** floor); (iii) leg (B)'s floor is **`enqueued_at >= lookback_cutoff − 1h`** (B4's ratified slack) and **never** `triggered_at − 60s` (a candidate whose `triggered_at` is 10 s NEWER than its MQ row's `enqueued_at` is still found — the fire-and-forget race); (iv) **★ THE STRADDLE (B4):** a message enqueued **up to 1 h BEFORE** the cutoff is **still found** by leg (B) — the slack is what makes the edge-of-window class unreachable, and the test must go RED if the slack is removed or narrowed. | re-anchor a floor on `triggered_at` ⇒ RED; **remove or narrow the 1 h slack ⇒ RED** |
| **(u)** | ★ `test_jobitem_creation_failure_shape_at_probe_and_claim` | **Gate item 1**: the counter-path-B shape (Task + MQ committed, **JobItem creation raised**) is detected at the **probe** (⇒ skip, no re-drive) **AND** at the **claim** (⇒ `lineage-exists`, no budget spent) — two assertions, two layers. | remove the MessageQueue leg from either layer ⇒ RED |
| **(v)** | ★ `test_two_tick_end_to_end` | **tick 1** heals the falsely-terminalized row to `executed`; **tick 2**'s candidate set **excludes** it (`[c["execution_id"] for c in candidates] == []`) and the sweep performs zero re-drives and zero terminalizations. | break the heal ⇒ tick 2 still selects it ⇒ RED |
| **(w)** | ★ `test_the_re_drive_path_writer` | **Gate item 4**: the re-drive path is a WRITER of the receipt surface — `redrive_execution(E)` (`scheduler.py:3167` → `:3274`) re-uses the SAME `execution_id`, so the re-drive's own MQ + JobItem share the needle ⇒ the row is recognised as **began** and is never re-driven a second time. **The adapter is UNMODIFIED** — the test drives the real adapter path or asserts the shared needle. | change the re-drive to mint a new `execution_id` ⇒ RED |
| **(x)** | ★ `test_legacy_queued_versus_the_widened_heal` | The widening admits `'failed-to-dispatch'` **only** — a legacy `'queued'` row is NOT healed by the widened seams (it is not a candidate and the seams are keyed by `job_item_id`/`execution_id`, and `'queued'` is never written by them), and it is NOT re-driven either. **The two populations are not conflated.** | widen the constant to include `'queued'` ⇒ RED |

**The one existing pin that MUST be updated** — `test_instance_bearing_rows_skip_the_gate` (`test_supervisor_riders_b4_pins.py:306-323`):

```python
# CURRENT (pins the BUGGY behaviour v5 (i) must relax)
async def test_instance_bearing_rows_skip_the_gate(self):
    """The gate is instance-less-only: an instance-bearing row
    never pays the probe (its slow-start + dead-lineage legs own it)."""
    repo = FakeSourceRepo([{ "execution_id": "exec-bearing", ..., "instance_id": "inst-1",
                             "status": "dispatched", "redrive_count": 0 }],
                         evidence=[{"admission_state": "done", "terminal_reason": "completed"}])
    out = await _supervisor(repo).sweep_once()
    assert repo.evidence_queries == [], out          # ← THE BUG, PINNED
    assert out.recovered + out.redriven >= 1, out
```

**Replacement — same node name (so the node count is unchanged by THIS edit), inverted expectation, and the subject moved from "the instance gate" to "the lineage verdict":**

```python
async def test_instance_bearing_rows_skip_the_gate(self):
    """v5 (i): the lineage verdict runs for EVERY candidate — an
    instance-bearing row whose delivery LANDED is healed, never
    terminalized and never re-driven. (Pre-v5 this asserted
    ``evidence_queries == []``, pinning the probe-skip that produced the
    false-terminalization incident.)"""
    repo = FakeSourceRepo([{ "execution_id": "exec-bearing", ..., "instance_id": "inst-1",
                             "status": "dispatched", "redrive_count": 0 }],
                         evidence=[{"admission_state": "done",
                                    "terminal_reason": "completed"}])
    out = await _supervisor(repo).sweep_once()
    assert repo.evidence_queries == ["exec-bearing"], out   # ← the probe IS paid
    assert repo.terminalized == [], out                     # ← never falsely terminalized
    assert repo.claimed == [], out                          # ← never re-driven
    assert out.recovered + out.redriven == 0, out
```

**⚠ THE FAKE REPO MUST ALSO LEARN THE NEW SURFACE.** `FakeSourceRepo` (both files) currently exposes `find_scheduler_delivery_evidence`; under v5 the supervisor calls **`resolve_execution_delivery(execution_id, job_item_id, lookback_cutoff=…)`** and reads a **verdict object**. The fake must implement the new method (returning a `DeliveryVerdict`) — and the two fakes' `terminalize_execution_redrive_failed` must take the keyword (§2.8). **A fake that still exposes only the old method makes the supervisor's `hasattr` check fail ⇒ the probe is skipped ⇒ the flow tests go GREEN FOR THE WRONG REASON.** ⇒ **The fake must raise on the old method's absence, and one test must assert the new method is the one that was called** (the `evidence_queries` list becomes `resolve_queries`, and the updated pin above asserts `resolve_queries == ["exec-bearing"]`). This is the non-vacuity guard for the whole flow class.

---

## 9. THE MIGRATION + BOTH PACKS + THE COMMIT SERIES

### 9.1 The migration file

`daemon/migrations/versions/20261127_000001_add_schedule_execution_redrive_columns.sql`:

```sql
-- Migration: add the supervisor's re-drive ATTEMPT counter and its
--             terminalization marker to schedule_executions
-- Created: 2026-11-27
-- Commission: scheduled-fire supervisor false-terminalization fix (v5).
--
-- TWO columns, both additive:
--   * redrive_attempts           — counts CLAIMS (the refusal-loop bound);
--                                  redrive_count now counts ACCEPTED
--                                  re-drives (the budget). Exactly one of the
--                                  two moves per tick.
--   * supervisor_terminalized_at — the supervisor's own terminalization
--                                  marker. A row carrying it is NEVER
--                                  re-driven again (sticky-forever), while the
--                                  heal/callback seams stay marker-UNGATED so
--                                  truth can still land on it.
--
-- DUAL-DRIVER:
--   - SQLite (this file): applied by the .sql runner (the applied-version
--     ledger gates it).
--   - PostgreSQL: the .sql runner is a NO-OP on PG; the schema comes from
--     SQLModel create_all (the ScheduleExecution SQLModel carries the fields)
--     plus the idempotent ALTERs in daemon/manager.py::_ensure_postgres_columns
--     (both lines, ADD COLUMN IF NOT EXISTS).
--   - All TEXT/INTEGER — same naive frame as the existing TEXT columns.
--
-- ROLLBACK POSTURE: additive only. DOWN leaves both columns in place (the
-- previous binary ignores them; the SQLite driver cannot remove a column
-- portably). This file introduces NO destructive-DDL token of its own.

-- UP

ALTER TABLE schedule_executions ADD COLUMN redrive_attempts INTEGER DEFAULT 0;
ALTER TABLE schedule_executions ADD COLUMN supervisor_terminalized_at VARCHAR;

-- DOWN
-- The two columns are LEFT IN PLACE (additive-only). The previous release
-- ignores them; the code that reads them is fenced by the lane's kill-switch.
```

**Naming note:** the file adds **TWO** columns, so the descriptive tail was **renamed pre-merge** to `20261127_000001_add_schedule_execution_redrive_columns.sql` (tidier M12 — the file adds two columns). The `20261127_000001` sort prefix is **UNCHANGED**, so the derived `KNOWN_SCHEMA_GEN` position (§9.4) is unchanged — the rename says what the file does; it does not move the date and it does not game the sort order (the §9.4 "LET IT DERIVE / do not rename to game the sort order" ruling still stands). The base document's "consider the rename" note is **RESOLVED — the rename landed**.

### 9.2 The model + `to_dict`

`daemon/repositories/source/models.py` — the `ScheduleExecution` class (`:175`) and its `to_dict` (`:209-225`):

```python
    #: Supervisor CAS stamp + bounded re-drive bookkeeping (A.4).
    redriven_at: str | None = None
    redrive_count: int = Field(default=0)
    #: v5 — the supervisor's ATTEMPT counter (the refusal-loop bound).
    #: ``redrive_count`` counts ACCEPTED re-drives; this counts CLAIMS.
    #: Exactly one of the two moves per tick (§2.6).
    redrive_attempts: int = Field(default=0)
    #: v5 — the supervisor's terminalization marker (sticky-forever).
    #: NULL until the supervisor terminalizes the row; a row carrying it is
    #: never re-driven again, while the heal/callback seams ignore it so
    #: truth can still land (§10, R-C).
    supervisor_terminalized_at: str | None = None
    #: Loud reason when a row terminalizes after exhausting its re-drive cap.
    redrive_reason: str | None = None
```

```python
    def to_dict(self) -> dict[str, Any]:
        """Serialize the receipt (all A.1 fields; read side derives display)."""
        return {
            "execution_id": self.execution_id,
            "schedule_id": self.schedule_id,
            "triggered_at": self.triggered_at,
            "instance_id": self.instance_id,
            "status": self.status,
            "error_message": self.error_message,
            "completed_at": self.completed_at,
            "task_id": self.task_id,
            "job_item_id": self.job_item_id,
            "outcome": self.outcome,
            "redriven_at": self.redriven_at,
            "redrive_count": self.redrive_count,
            "redrive_attempts": self.redrive_attempts,            # ← NEW
            "supervisor_terminalized_at": self.supervisor_terminalized_at,  # ← NEW
            "redrive_reason": self.redrive_reason,
        }
```

**The archive twin needs no change.** `ScheduleExecutionArchive` (class at `models.py:228`; its **column block is `models.py:251-258`**) is written by an **explicit** column enumeration (`repository.py:843-855`) — a new live column neither breaks archival nor is copied. This is identical to today, where `task_id` / `job_item_id` / `outcome` / `redrive_*` are already silently dropped. **Disclosed:** delivery lineage does not survive source-GC.

### 9.3 The PostgreSQL DDL path

`daemon/manager.py::_ensure_postgres_columns`, **after `:9380`** (the last existing `schedule_executions` ALTER):

```python
            # v5 — scheduled-fire supervisor receipt truth (scheduled-fire
            # supervisor false-terminalization fix). SQLite counterpart:
            # 20261127_000001_add_schedule_execution_redrive_columns.sql.
            "ALTER TABLE schedule_executions ADD COLUMN IF NOT EXISTS redrive_attempts INTEGER DEFAULT 0",
            "ALTER TABLE schedule_executions ADD COLUMN IF NOT EXISTS supervisor_terminalized_at VARCHAR",
```

**BOTH lines, both `IF NOT EXISTS`, both after `:9375-9380`** — the existing block is:

```
9375: "ALTER TABLE schedule_executions ADD COLUMN IF NOT EXISTS task_id VARCHAR",
9376: "ALTER TABLE schedule_executions ADD COLUMN IF NOT EXISTS job_item_id VARCHAR",
9377: "ALTER TABLE schedule_executions ADD COLUMN IF NOT EXISTS outcome VARCHAR",
9378: "ALTER TABLE schedule_executions ADD COLUMN IF NOT EXISTS redriven_at VARCHAR",
9379: "ALTER TABLE schedule_executions ADD COLUMN IF NOT EXISTS redrive_count INTEGER DEFAULT 0",
9380: "ALTER TABLE schedule_executions ADD COLUMN IF NOT EXISTS redrive_reason VARCHAR",
```

### 9.4 `rollback_safe` + `KNOWN_SCHEMA_GEN` — the two deliberate choices

**`rollback_safe=true` — and it MUST be an EXPLICIT operator choice.**

The stage gate derives `CONTAINS_CONTRACT_PHASE` from a **whole-directory** grep over `daemon/migrations/versions/*.sql` (`scripts/upgrade/stage.sh:384-385` at BOTH shas):

```bash
if grep -liE 'DROP[[:space:]]+TABLE|DROP[[:space:]]+COLUMN' \
     "$REPO_ROOT"/daemon/migrations/versions/*.sql >/dev/null 2>&1; then
    CONTAINS_CONTRACT_PHASE=true
```

⇒ **That grep ALREADY MATCHES HISTORY** — the precedent `20261124_000001_add_schedule_execution_receipt.sql` contains the literal token in its own DOWN comment (`:24` and `:36`: *"SQLite cannot DROP COLUMN easily"*). Our new file adds **no** destructive-DDL token of its own, so it changes nothing about that verdict.

**The consequence (⚠ B3 — this is the SAME at both shas, and the old text here was FALSE):**

- `scripts/upgrade/stage.sh:382-420` is **BYTE-IDENTICAL** at `44853186e` and at `55c9d5a10` (`diff <(git show 44853186e:scripts/upgrade/stage.sh | sed -n '382,420p') <(git show 55c9d5a10:scripts/upgrade/stage.sh | sed -n '382,420p')` ⇒ **rc=0**). The `CONTAINS_CONTRACT_PHASE` derive (`:384-385`) and the **`exit 78`** refusal (`:413`) are present at **BOTH** shas — `git show 44853186e:scripts/upgrade/stage.sh | grep -n 'exit 78'` and the same at `55c9d5a10` both list `:413` inside that range.
- ⇒ **The stage already exits 78 at the branch base too, unless the operator sets `ENSEMBLE_ROLLBACK_SAFE` EXPLICITLY.** The earlier text in this document — "at `44853186e` `stage.sh` merely recorded `CONTAINS_CONTRACT_PHASE` as an informational manifest field, and at `55c9d5a10` the same grep began to gate the derive" — was **WRONG** and is **DELETED** (B3). There is **no** base-vs-tip difference in the gate's behaviour.
- The gate body, at **both** shas (`stage.sh:394-420`):

```bash
ROLLBACK_SAFE_SRC="unset"
ROLLBACK_SAFE="${ENSEMBLE_ROLLBACK_SAFE:-}"
case "$ROLLBACK_SAFE" in
    1|true)  ROLLBACK_SAFE=true ; ROLLBACK_SAFE_SRC="explicit=true" ;;
    0|false) ROLLBACK_SAFE=false; ROLLBACK_SAFE_SRC="explicit=false" ;;
    "")
        if [ "$CONTAINS_CONTRACT_PHASE" = "true" ]; then
            _warn "destructive DDL detected in daemon/migrations/versions … refusing to derive rollback_safe silently … Re-run with an EXPLICIT choice: …"
            exit 78
        else
            ROLLBACK_SAFE=true ; ROLLBACK_SAFE_SRC="default=true"
        fi
        ;;
esac
```

⇒ **The stage exits 78 unless the operator sets `ENSEMBLE_ROLLBACK_SAFE` explicitly — at BOTH shas.** For this release the choice is **`ENSEMBLE_ROLLBACK_SAFE=1`** (⇒ `rollback_safe=true`, `source=explicit`), because the migration is **additive only**: two nullable/defaulted columns that the previous binary never reads, whose removal is not required for the previous binary to run.

⚠ **THE ONE TIP-ONLY ITEM IN `stage.sh` (B3) — the `KNOWN_SCHEMA_GEN` MANIFEST STAMP.** The manifest line `"known_schema_gen": "$KNOWN_SCHEMA_GEN",` sits at **`stage.sh:1093`** at the tip `55c9d5a10` and at **`stage.sh:884`** at the base `44853186e` — the stamp **moved** with the +231/−6 growth of the script (the derivation itself, `:382-383`, is identical at both shas). **⇒ Every `stage.sh` line number quoted in this document is sha-qualified**, and the manifest-stamp number is given for BOTH shas above.

⚠ **HONEST DISCLOSURE — the tension the operator owns.** The stage's own guidance text says `ENSEMBLE_ROLLBACK_SAFE=1` is legitimate "ONLY if the migration delta between the previous release tag and `$VERSION` is EMPTY (no schema drift introduced by `$VERSION` itself)". **This release DOES introduce a schema delta** (two columns). The house precedent is that an additive migration is still promoted with an explicit `ENSEMBLE_ROLLBACK_SAFE=1` (e.g. v0.29.0: `rollback_safe=true source=explicit (fix-loss-only)` with a NEW migration `121→122`; v0.29.15's argv carried `ENSEMBLE_ROLLBACK_SAFE=1`). **This is a decision for the ceremony, not for the design.** The design's position: the delta is additive-only and the previous binary ignores the new columns, so `rollback_safe=true` is technically correct; the stage's wording is stricter than the semantics. **It is listed in §10.3 as a decision-pending, not as a settled fact.**

**`KNOWN_SCHEMA_GEN` — the deliberate choice.** `stage.sh:382` derives it:

```bash
KNOWN_SCHEMA_GEN="$(ls "$REPO_ROOT/daemon/migrations/versions" 2>/dev/null | sort | tail -1)"
```

⇒ it is the **lexically-last** migration filename. At the branch base **and at the tip and the branch HEAD alike** (measured: `git ls-tree --name-only <sha> daemon/migrations/versions/ | sed 's|.*/||' | sort | tail -1` → `20261124_093000_add_pok_ledger_gate_chain_unique_index.sql` at `44853186e`, at `55c9d5a10` AND at `c76e77801`) that is `20261124_093000_add_pok_ledger_gate_chain_unique_index.sql`; with this release's file it becomes **`20261127_000001_add_schedule_execution_redrive_columns.sql`** — *unless another lane lands a later-dated migration first*. (The descriptive tail was renamed pre-merge — the file adds TWO columns — while the `20261127_000001` sort prefix is UNCHANGED, so the "let it derive / do not game the sort order" ruling below stands: the rename says what the file does, it does not move the date.)

**The choice: LET IT DERIVE. Do not pin it, do not rename to game the sort order, do not add a second migration file to make the name say more.** The field is **informational** — it is stamped into the release manifest (`stage.sh:1093`) and surfaced by the operator tooling (`daemon/tools/upgrade_tools.py:827/2567/3751`, `scripts/upgrade/lib.sh:3493`'s identity comment). It is **not** a gate and **not** compared against the previous release by any gate in the pipeline. The truthful value is "this release's schema generation" — which is exactly what the new file is. **Consequence to state in the release report:** `known_schema_gen` for this release reads `20261127_000001_add_schedule_execution_redrive_columns.sql`.

### 9.5 The pack re-stamps (BOTH) + the prose

See §8.1 — the obligation, the method, and the two `PACKS.md` rows (`:329`, `:330` — **B2**; they were at **lines 317 and 318** at the OLD base `44853186e`). **The pack prose is part of the re-stamp**: the per-file node breakdown (e.g. `test_supervisor_riders_b4_pins.py` (**22**) → the new count) and the census provenance (`N collected, RC=0, 0 collection errors` at the freeze sha).

### 9.6 The commit series (the deliverables are TASKS, not assumptions)

| # | Commit | Contents | Must land together |
|---|---|---|---|
| **1** | **the design-of-record** | `.agents/shared/planning/scheduled-fire-supervisor-receipt/architecture-recommendation.md` — **this document**. The architect's cut was written into the lane worktree UNCOMMITTED (`/tmp` is NOT durable); the implementer's **step 1** re-stamped it with the Design Gate #2 closures (§0.3) and **committed it as this commit**. | gate item 15 |
| **2** | **the schema trio** | the migration `.sql` + the `manager.py` ALTER lines + the `ScheduleExecution` model fields + `to_dict` | the `.sql` + the `manager.py` ALTER **in the SAME commit as the model change** |
| **3** | **the behavior** | the repository changes (the resolver + `find_live_by_id` + the classifier + the two closing seams + the claim's three-source guard + the terminalize's signature/verdict/marker + the never-started handle fix) + the supervisor changes (step (0), the sticky skip, the log demotions, the counters) | the repository + the supervisor in the SAME commit — they are one contract |
| **4** | **the tests + BOTH packs** | the new nodes in **both** test files + the in-place inversion of `test_instance_bearing_rows_skip_the_gate` + **both** `EXPECTED_NODES` re-stamps + **both** `PACKS.md` row re-stamps | **the pack re-stamp lands in the SAME commit as the new tests** |
| **5** | **— (DROPPED, Q-c)** | the §2.9 `job_item_id` amendment — **NOT ADOPTED** (Q-c: `advance_execution_redrive_dispatched` keeps `job_item_id=None`; its signature and the supervisor's call site are unchanged) | — |
| — | **the release** | stage + promote, with `ENSEMBLE_ROLLBACK_SAFE=1` (§9.4) | the operator's ceremony |

### 9.7 The citation corrections (gate item 17) — what each cite actually contains at the tip

| The claim | The corrected pointer | What is actually there at `44853186e` |
|---|---|---|
| The scheduled fire's `execution_id` mint | `scheduler.py:3507` (NOT `:854`) | `:3507` is `execution_id = str(uuid.uuid4())` inside `_emit_scheduled_message`; `:854` is `manual_trigger`'s mint |
| The `ACTIVE_ADMISSION_STATES` source of truth | `daemon/repositories/job_queue/models.py:56-58` (unchanged, re-verified) | `ACTIVE_ADMISSION_STATES: Final[frozenset[str]] = frozenset({AdmissionState.QUEUED.value, AdmissionState.ACTIVE.value})` |
| The pointer the gate corrects | `job_queue/models.py:154-160` → **`job_queue/repository.py:154`** | `job_queue/models.py:154-160` is the **`Decision` enum's docstring** (the `NO_RETRY`/`RETRY`/`DEAD_LETTER` terminal-transition vocabulary) — NOT the removed-column fact. `job_queue/repository.py:154` is `_REMOVED_JOB_COLUMNS: frozenset[str] = frozenset({...})` — the Phase-5 mirror-column removal list. **Both cites are re-verified here so the implementer copies neither blindly.** |
| The archive twin | class `models.py:228`; **column block `models.py:251-258`** | `:228` `class ScheduleExecutionArchive`; `:239` `__tablename__ = "schedule_executions_archive"`; `:251-258` the seven archived columns |
| `_RECEIPT_OPEN_STATES` consumers | **FIVE** (`:1407/:1440/:1478/:1517/:1557`) + the definition at `:1377` | **F1 FIXED** — v4 said "FOUR" twice |
| The Task table | `task` (**singular**) — `daemon/repositories/task/models.py:171` | **NV1** |
| The receipt's `task_id` handle | `scheduler.py:1832-1840` vs `task/models.py:195` | **NV2** — the `isinstance(tid, str)` check always fails |

---

## 10. ★ THE RATIFICATIONS (gate item A4 — VERBATIM) + THE HONESTY CORRECTIONS + WHAT YOU DID NOT VERIFY

### 10.1 THE THREE RATIFICATIONS (verbatim) + the two leader rulings

> R-A (CAP FORM): the ARCHITECT'S TWO-COUNTER FORM is ratified — `redrive_count` = ACCEPTED re-drives, `redrive_attempts` = ATTEMPTS, token-scoped, with exactly one increment per tick. The commission's literal "refund on refusal" form is UNSOUND and is NOT adopted: the claim increments at :1678 before the action, so refunding leaves the count at 0, `redrive_count >= max_redrives` at :1672-1673 NEVER fires, and the row is re-claimed every 300 s until the 24 h lookback (~288 ticks) — the cap's own promise (supervisor.py:26-28) is void. The two-counter form is sound and a refusal produces NO terminal write, which honours the commission's intent.
>
> R-B (R4 HEARTBEAT): RECORDED AS AN EXPLICIT RISK ACCEPTANCE, NOT SILENTLY DROPPED. Removing the flat 180 s deadline's VERDICT role leaves no detector for a delivery whose JobItem is 'active' but whose turn is genuinely dead: today such a row is FALSELY terminalized (a lie, but loud); under the fix it stays open 'dispatched' — TRUTHFUL BUT SILENT. The gate states this "must not go quiet." REQUIREMENT: the classifier's Task signal MUST treat a TERMINAL Task as LANDED (heal to executed+error) so the dead-turn-under-a-live-looking-delivery class is NOT left silently open. Only the genuinely-stuck-running-Task case remains, and THAT is the heartbeat lane's domain — NOT commissioned here; record it as a residual risk in the plan and in the release report.
>
> R-C (STICKY-FOREVER): ratified as intended — a dead-lineage-verdicted row is never re-driven even after instance revival (conservative); the healing seam stays MARKER-UNGATED so truth can still land via the callback. NOTE IT IN THE RELEASE REPORT.

> PLUS the leader ratification resolving the enqueue-grace decision: RETAIN THE 180 s BOUND AS THE ENQUEUE-GRACE. The alternative — a structural pre-enqueue attempt stamp — is REJECTED: it costs a write in the FIRING PATH and violates the commission's hardest fence (the firing path must not change WHEN a wake is delivered).
>
> **AND: the `redrive_attempts` multiplier (×3) stays OPEN for the implementer to tune after the first production sweep — state it that way, not as a hard constant.**

> **★ DESIGN GATE #2 RATIFICATION (B1) — THE SIX-STATE CLASSIFIER VOCABULARY.** The classifier's state set is **RATIFIED** as **`{LIVE, LANDED, DEAD, BEGAN, NO_DELIVERY, UNKNOWN}`** — six states, one disposition each. **`BEGAN` is a MEMBER, not a dispute**: a fire whose MQ row is terminal and whose Task/JobItem rows have been GC'd (`daemon/services/instance_lifecycle.py:5701`) is **SKIPPED** — never re-driven, never terminalized — and counted as **`skipped_delivery_began`**. §11.1's "the gate's list is INCOMPLETE" framing is **SUPERSEDED by this ratification**; the reasoning survives there as the state's justification, not as an open objection.

**How v5 discharges each ratification:**

| Ratification | Where it is discharged |
|---|---|
| **R-A** | §2.6 (the two counters + the accounting matrix + invariant I8) + the signature at §2.8 (the claim's count is NOT spent; the acceptance spends it) + §9.1 (`redrive_attempts` as the second column) |
| **R-B** | §3.2 — **the classifier's Task signal treats a TERMINAL Task as LANDED** (heal to `executed` + `error`), and the terminal Task **outranks** a live-looking JobItem, so the dead-turn-under-a-live-looking-delivery class is NOT left silently open. **The residual (the genuinely-stuck-`running` Task) is recorded as a residual risk** — see §10.2 and R-B's own words. |
| **R-C** | §2.3.1 (`supervisor_terminalized_at` ⇒ the service-layer skip) + §4 (the sticky rule is L1's business) + §7 ("NOTE IT IN THE RELEASE REPORT") |
| **The enqueue-grace** | §2.1.3 (the 180 s keeps its SELECTION role only) + §6.5 (the proof that the grace closes the in-flight-enqueue hole) + §10.2 (the residual risk it bounds) |
| **The ×3 multiplier stays OPEN** | §2.6 (`_REDRIVE_ATTEMPTS_MULTIPLIER = 3` is documented as a judgement call, not a constant) + §9.1's migration header does NOT bake a bound into the schema |
| **The six-state vocabulary (B1, Design Gate #2)** | §3.1 (the canonical table) + §3.1.1 (`BEGAN`'s proof, its SKIP disposition and the `skipped_delivery_began` counter) + §2.1.1 (`LineageVerdict`'s six members) + §3.2 (the ladder) + §11.1 (re-stamped as ratified, not as an objection) |

### 10.2 ★ THE HONESTY CORRECTIONS (gate item 16 / P6)

| The claim as it might be written | The HONEST version |
|---|---|
| "no NEW `'failed-to-dispatch'` rows on completed deliveries" | **SOFTENED:** *"the forward fix lands the truth on completed deliveries **once the three-source evidence and the floor fix are live** — the guard widening ((iii)) is what makes the marker land at all; until then a legacy `'failed-to-dispatch'` row is re-probed every 300 s (≈288 ticks) and its truth does not land."* **The claim is only true AFTER this release is promoted; it is NOT true of the code before it.** |
| "the ~674/day false-ERROR volume drops to ~1/fire" | **FALSE for the `ftd` class until the verdict-guard fix lands.** The `ftd` class is the `failed-to-dispatch` receipts: until (i)+(iii)+(iv) ship together, the FALSE verdict is still written for them. The `674/day` figure is a **LOWER BOUND** (the module carries NINE further distinct ERROR markers — §7). The honest statement: **the `DEAD_LINEAGE` + `CAP_TERMINAL` volume drops for delivered fires; the `ftd` class does not drop until the verdict-guard fix lands.** |
| "the cancelled-vs-failed distinction" (v4's **N3**) | **SURFACED (gate item 16):** the receipt `outcome` vocabulary is the house's CLOSED two-value set (`completed` \| `error`). A **cancelled** fire is recorded as `outcome='error'` — the heal mirrors the callback rather than widening the vocabulary, and `ExecutionStatus` gains **no** member (the closed-vocabulary pin `test_addendum_a_closed_vocabulary_membership` at `test_execution_receipt_pins.py:150` must stay green). A cancelled delivery is therefore indistinguishable from a failed one in `outcome` — **disclosed, not fixed.** |
| "the residual TOCTOU window is bounded" | **Disclosed, not claimed away** (R1): the claim's `NOT EXISTS` reads a statement snapshot; a fire committing after it but before the re-drive's enqueue can still double-deliver. Bounded by the ≥180 s enqueue-grace. |
| "the 674/day volume is eliminated" | **N10:** (ii) demotes the terminalization and refusal sites; `:242`, `:256`, `:273`, `:438`, `:708` legitimately remain ERROR. The volume is **reduced**, not eliminated. |
| "the release closes the false-`failed-to-dispatch` rows" | **§7's split:** the 4 all-time rows are HISTORICAL; a later tick MAY heal some (only those still inside the lookback window whose delivery is still resolvable); there is **NO backfill**. The 48 legacy `'queued'`/NULL rows and the 15 queued/NULL receipts are an **ops/Emperor DATA BACKFILL**. |

**The residual risk R-B asks to be recorded (its own words: "record it as a residual risk in the plan and in the release report"):**

> **RESIDUAL RISK — the genuinely-stuck-`running` Task.** A delivery whose Task row is `running` forever (the turn wedged) is classified `LIVE` and **skipped** — the receipt stays open `'dispatched'`, truthful but **silent**. Under the pre-v5 code such a row was FALSELY terminalized (a lie, but loud). **This class is NOT closed by this release**: it is the **heartbeat lane's** domain and is explicitly **NOT commissioned here**. It is recorded here and must be recorded in the release report. Mitigation in this release: none, by design — the false verdict is worse than a truthful silence.

### 10.3 ★ WHAT YOU DID NOT VERIFY (gate item A5)

**A real section, distinct from §6.7 ("WHAT THIS DOES NOT FIX" — that one is about the DESIGN's scope; this one is about the VERIFICATION that was actually performed).**

| # | Not verified | Why it matters | How a reviewer closes it |
|---|---|---|---|
| **V1** | **No code was executed.** No daemon run, no pytest, no pack run, no `--collect-only` census. The pack node counts in §8.1 are the **method**, not the numbers — the implementer MUST re-derive them. | the pack's `EXPECTED_NODES` values are the gate | run the two packs in the lane worktree |
| **V2** | **No PostgreSQL execution of the new SQL.** The resolver, the claim's three `NOT EXISTS` subqueries, the `case()` status expression and the `CAST(... AS VARCHAR)` needle were READ, not executed. The house has a precedent of a SQLite-green, PG-dead query in this very lane family (the b4 pack's "ORDER-BY alias resolution, selection dead on production PG", fixed at `1ab6cceae`). | the production engine is PG; the hermetic substrate is SQLite | add a PG-executed leg mirroring `por_b4_pg_selection_unit_test` (a new pack row), or at minimum run the two packs against the dev PG |
| **V3** | **The `->>` JSON path on SQLite was NOT executed** (the lane venv reports SQLite **3.53.1**, which supports `->>` since 3.38; PG supports it natively). The malformed-JSON failure mode of a JSON path on a TEXT column was not exercised. | a raise inside the MQ leg ⇒ `UNKNOWN` ⇒ a permanent skip for that execution | the implementer's first test run will exercise it; **B5/N2 removes the question entirely** — the portable `CAST(metadata AS VARCHAR) LIKE` is the **PRIMARY** predicate on BOTH engines and the `->>` path is **PG-only** (§11.3), so a malformed payload **cannot** raise `OperationalError` on SQLite |
| **V4** | **The census numbers were NOT re-measured**: the 48 legacy `'queued'` rows, the 15 queued/NULL receipts, the 4 all-time false `'failed-to-dispatch'` rows, the 33 false-looking schedules, the 674/day ERROR volume, the 7-day status mix, and the all-time `schedule_executions` census are all **the commission's measurements**, carried verbatim into §7 (as the acceptance frame demands). | the acceptance frame's baseline | the numbers are quoted, not derived — do not re-derive them in the release report |
| **V5** | **The 2026-11-25 63-minute incident was NOT re-read from the live DB.** The acceptance frame states the watch ran 22:00:00Z → 23:03:34Z and was written `'failed-to-dispatch'` while still running. | case (ii) is the incident | the incident is the acceptance frame; the fix is proved by the five-clause test, not by re-reading the row |
| **V6** | **The 4 historical false rows' current lineage resolvability was NOT checked** — i.e. whether a later tick could actually heal them (only those inside the lookback window whose delivery is still resolvable). | §7's "MAY heal some" | a read-only query over the 4 rows' execution ids |
| **V7** | **The `closed`-flag lie (`execution_receipt.py:57`) was NOT fixed and its downstream consumers were NOT enumerated** (a grep-level observation only). | it changes an observability payload other lanes consume | a consumer grep across the tree + the follow-up lane |
| **V8** | **No consumer of `schedule_executions.to_dict()` was enumerated.** Adding two keys to the dict is additive, but a consumer that does an exact-key comparison (not a subset test) would break. | the `to_dict` change | a grep for `to_dict()` consumers of the receipt |
| **V9** | **The live PG schema was NOT inspected** — the two `ADD COLUMN IF NOT EXISTS` lines are written to the house pattern but were not run against a live PG. | the DDL | the dev PG boot applies them; `IF NOT EXISTS` is idempotent |
| **V10** | **The `KNOWN_SCHEMA_GEN` value for the actual release cannot be predicted** — another lane may land a later-dated migration before the release is cut. | §9.4's stated consequence | read `stage.sh`'s derived value at release time |
| **V11** | **The `ENABLE`/kill-switch behaviour of the lane under the new columns was NOT exercised.** | the lane is default-ON | the lane's own knobs (`ENSEMBLE_SCHEDULED_FIRE_SUPERVISOR=0`) are unchanged |
| **V12** | **No worker fan-out was run for this merge.** v4's fan-out (3 workers, one skill, three approaches) is inherited; the 16 merge items were applied by the architect against the gate's list and the tip's code, not by a second competitive fan-out. | the merge's novelty is the GAP LIST, not the approach space | the approach comparison (Appendix A) is unchanged and the synthesis stands |

---

## 11. WHERE I DISAGREE WITH THE GATE (and with the base document)

**A well-argued dissent is worth more than compliance.** Six items, ordered by consequence.

### 11.1 The sixth state (`BEGAN`) — ★ **RATIFIED** by Design Gate #2 (B1); the objection is CLOSED

**STATUS: RATIFIED — this section is no longer an open objection.** Design Gate #2 adopted `BEGAN` as the sixth state of the classifier's vocabulary (§3.1, §3.1.1, §10.1). **The reasoning below is retained as the state's JUSTIFICATION** — why the sixth state is necessary and what it costs — not as a live disagreement with the gate.

**The gate (as it first spoke):** LIVE / LANDED / DEAD / NO_DELIVERY / UNKNOWN.
**My position (now the ratified design):** the residual class "evidence exists, none of it live, none of it terminal" has NO home in those five, and giving it `NO_DELIVERY` is **catastrophic**: `NO_DELIVERY` ⇒ re-drive ⇒ **a second delivery of a fire that demonstrably delivered** — the exact defect this lane exists to close.

**The proof the class is REAL (not theoretical):**
1. `MessageStatus` has terminal values (`completed`, `failed`) — `daemon/repositories/message_queue/models.py:42-49`.
2. **Task rows are NOT durable**: `daemon/services/instance_lifecycle.py:5701` (`_terminate_instance_db_sync`) hard-deletes a terminal instance's Task rows. A Task that was `completed` can VANISH, taking its only terminal signal with it.
3. ⇒ the shape "**MQ `completed` + Task GC'd + JobItem GC'd**" is evidence-present, non-live, non-terminal. The MQ row is durable; the Task and the JobItem are not.
4. Under the gate's five, that row has no truthful bucket. The only truthful one is `BEGAN` (skip).

**What I did (and the gate ADOPTED):** kept `BEGAN` as an explicitly-defined sixth state, with the same disposition as `LIVE` (skip + count) and the same anti-vacuity role v4 gave it (§3.1.1, §6.2). **Design Gate #2 ratified this (B1): `BEGAN` is a member of the canonical six-state vocabulary, its disposition is SKIP, and it is counted as `skipped_delivery_began`.** The counter also keeps the skip VISIBLE under `daemon/services/instance_lifecycle.py:5701`'s Task hard-delete — the GC of a Task row can no longer silently downgrade a began fire into a re-drive.

**What it costs:** one extra state in the classifier and one extra counter (`skipped_delivery_began`).

### 11.2 Leg (B)'s `lookback_cutoff` floor creates an edge-of-window hazard — ★ **CLOSED by the RATIFIED 1 h slack** (B4 / Q-a)

**STATUS: RATIFIED — the hazard is CLOSED by a pinned 1 h slack.** Design Gate #2 adopted the recommendation below as a **contract**, not as an implementer's choice: leg (B)'s floor is **`enqueued_at >= _naive_utc(lookback_cutoff) - timedelta(hours=1)`** (§2.1.1). The scan window is therefore **25 h instead of 24 h**.

**The gate (as it first spoke):** "message_queue by `metadata->'scheduler'->>'execution_id' = :execution_id`, floor = `enqueued_at >= lookback_cutoff` ONLY."

**My position (now the ratified design):** the letter is implemented, but the floor is **not harmless** and the gate's own `triggered_at − 60s` reasoning applies to it too:

- the receipt write is fire-and-forget on an executor (`daemon/sources/registry.py:604-618` → `:613`), so the receipt row's `triggered_at` can land **AFTER** the enqueue;
- ⇒ `MessageQueue.enqueued_at` can **precede** the candidate's `triggered_at`;
- ⇒ a candidate sitting within the executor's delay of the 24 h window edge has its MQ evidence **just outside** the floor;
- ⇒ the resolver sees NO evidence ⇒ `NO_DELIVERY` ⇒ **the re-drive path opens** ⇒ a second delivery of a fire that delivered 24 h ago. (The claim's `NOT EXISTS` over the same sources carries **no** time floor, so its matching set is a **superset** of the probe's — but a claim guard can only *refuse*; it cannot un-open a probe's `NO_DELIVERY`. **The slack is what fixes the probe.**)

**Severity:** 🟡 low probability (it needs a candidate within ~seconds of the 24 h edge), but the consequence is the class this lane exists to prevent.

**THE RATIFIED SLACK (B4 / Q-a):** leg (B) is floored at `lookback_cutoff − 1h`. The 1 h slack is ≥ the receipt-write executor delay, so a candidate sitting within that delay of the 24 h window edge still **FINDS** its MQ evidence ⇒ the resolver never sees `NO_DELIVERY` for a fire that delivered ⇒ **the re-drive path does not open**. The scan cost is negligible (one indexed range scan per candidate over 25 h instead of 24 h). **The slack is a one-line constant (`timedelta(hours=1)`) and it is PINNED — the implementer does not choose it, does not tune it, and does not remove it.** Test **(t)** in §8.3 pins the straddle.

### 11.3 The `->>` JSON path on the MessageQueue leg — ★ **THE PORTABLE NEEDLE IS NOW PRIMARY** (B5 / DG-N2, RATIFIED)

**STATUS: RATIFIED by Design Gate #2 (B5/DG-N2).** The portable needle is no longer "a fallback the implementer may prefer" — it is the **PRIMARY** leg-(B) predicate, and the `->>` JSON path is demoted to a **SECONDARY, PG-ONLY** narrowing.

**The gate (as it first spoke):** `metadata->'scheduler'->>'execution_id' = :execution_id`.
**Facts:** PG renders `JSONB` (`daemon/repositories/infra/types.py:69-71`); SQLite renders `JSON` (TEXT). SQLite supports `->>` since **3.38**; the lane venv is **3.53.1** ⇒ the operator exists on both engines.

**My concern (now the ratified constraint):** SQLite's JSON operators **raise on malformed JSON** ("malformed JSON"), and PG's `->>` on a `json` column likewise raises. `message_metadata` is a free-form JSON column written by many call sites; one malformed row would abort the MQ leg ⇒ the whole resolver raises ⇒ `UNKNOWN` ⇒ that execution is skipped **forever** (a truthful-but-silent open row) — the fail-closed direction, but a permanent one.

**The portable alternative** (already the in-file precedent at `repository.py:1815`): `CAST(message_metadata AS VARCHAR) LIKE '%<execution_id>%'`. It never raises, it is dialect-portable by construction, and a UUID4 needle cannot false-positive (the needle is the fire's own id).

**What I did — THE PINNED IMPLEMENTATION (B5/DG-N2):**

- **PRIMARY (BOTH engines):** `cast(MessageQueue.message_metadata, String).like(needle)` — the portable needle, applied to leg (B)'s WHERE on **every** engine. It parses no JSON, so it **cannot** raise.
- **SECONDARY (PG only):** the exact JSON path `MessageQueue.message_metadata["scheduler"]["execution_id"].as_string() == execution_id`, applied ONLY when `self.engine.dialect.name == "postgresql"`. It **NARROWS** the primary — it never replaces it, and it is **never evaluated on SQLite**, where it could raise.
- **★ THE HARD CONSTRAINT (DG-N2):** **a malformed-JSON `message_metadata` row on SQLite MUST NEVER raise `OperationalError` out of the MQ leg.** If it did, the resolver would go `UNKNOWN` and that execution would be skipped **forever** — a permanent, silent, truthful-but-open receipt. The portable primary makes that failure mode **unreachable by construction**; it is NOT left to a `try/except` wrapped around the whole resolver.
- **The two forms are never MIXED into one OR-predicate** — an `or_(LIKE, ->>)` would evaluate the raising arm on SQLite and reintroduce the defect.

### 11.4 The base document's Task join (`message_queue.processing_task_id` → `task.id`) is a PostgreSQL TYPE HAZARD — I use `task.message_id = message_queue.message_id`

**The facts:** `Task.id` is `int` (`task/models.py:195`); `MessageQueue.processing_task_id` is typed `str | None` (`message_queue/models.py:92`). On SQLite the comparison works by affinity coercion; **on PostgreSQL, `integer = text` is an operator error** ("operator does not exist: integer = text") unless one side is cast.

The gate's own specification — "`task.message_id = message_queue.message_id` (`task/models.py:207`)" — is **TEXT = TEXT** and therefore type-clean on both engines. **I adopt the gate's join as the primary**, keep `task.work_id = job_queue_items.job_id` (TEXT = TEXT) as the second, and **do not** use the `processing_task_id` join. (This is also why the gate's choice is better than v4's.)

### 11.5 `record_execution_complete`'s unguarded overwrite of an `executed` row — I DISCLOSE it and keep it OUT OF SCOPE, but I do not want it forgotten

**The facts:** W1 (`repository.py:1292-1326`) has exactly one guard — the legacy carve-out that a generic `failed` must not clobber `'failed-to-dispatch'` (`:1312-1316`). It has **no** allow-list, so a late generic `failed` (the adapter's `_record_execution_complete` helper, `scheduler.py:1791-1802`, used at `:1352`/`:2045`/`:2550`/`:2576`/`:2632`/`:2364`/`:2678`/`:2879`) **can overwrite an `executed` receipt with `failed`** — destroying the truth the heal just landed, and re-opening the row to the re-drive path (`'failed'` is not in `_REDRIVABLE_RECEIPT_STATES`, so the row would rest at `'failed'` — outside both the open and the correctable sets: a permanent orphan).

**Why I am not fixing it here:** it is the **fire path's** writer; the commission's hardest fence is that the firing path must not change; and none of the 19 required changes covers it. The minimal fix (a two-line allow-list on W1) touches only a receipt write — it does not change *when* a wake is delivered — so it is **technically inside the fence** if the leader chooses to widen it.

**My position:** it is a **separate, small, high-value lane** (it can undo the fix this lane lands). It is **disclosed** here and must be in the release report. **A dissent against the gate is not required** — the gate did not claim to cover it — but silence would be wrong.

### 11.6 The gate's "the real call at `supervisor.py:691`" is a transposition — I enumerate all six sites

**The gate:** "the three call-site edits: `test_scheduled_fire_supervisor_pins.py:53`, `test_supervisor_riders_b4_pins.py:89`, and the real call at `supervisor.py:691`."

**The facts:** `supervisor.py:691` is `execution_id = candidate.get("execution_id")` inside `_advance_to_dispatched` — **there is no terminalize call there**. The **production** call sites are `supervisor.py:578` (the dead-lineage leg) and `supervisor.py:611` (the cap leg) — **two**, not one. And `tests/unit/services/test_scheduled_fire_supervisor_pins.py:691` **is** a real-substrate direct call (`receipt_repo.terminalize_execution_redrive_failed(...)`) — the gate's line number is very likely transposed onto the wrong file.

**What I did:** §2.8 enumerates **all six** sites (the definition, two fakes, two production calls, one real-substrate test call) with the exact edit for each. The implementer needs no inference.

---

## Appendix A — the five-axis comparison (v4, unchanged; the synthesis stands)

| Approach | Complexity | Scalability | Maintainability | Risk | Cost | Recommendation |
|---|---|---|---|---|---|---|
| **A — service-side enriched probe** | **Low** — extends the existing NIT-1 gate; one new repo method | **Medium** — 2 queries per candidate, unbatched ⇒ O(candidates); ~800 reads/sweep worst case | **Medium** — the probe becomes a guard but stays **fail-open**, so a probe outage re-opens the window | **HIGH** — 🔴 its counter-path-A fix **does not work**: it relies on the heal, whose gate excludes `failed-to-dispatch`, and it declines (iii). Also misclassifies `MessageStatus.failed` as live (a failed delivery skipped forever) and re-introduces the unsafe `enqueued_at` floor. | Low | **Reject as the spine.** Adopt its MessageQueue leg and its conditional-terminalize amendment. |
| **B — guard inside the claim** | **Medium** — one new private helper + a claim signature change + a new verdict code | **Medium-High** — 1–2 queries per candidate at the claim; batchable to ~3/tick | **High** — the guard sits at the decision point; a distinct `lineage-exists` verdict keeps the failure class legible | **Medium** — honestly discloses the TOCTOU; 🔴 leaves (iii) undone ⇒ "trades a false verdict for a stuck-open receipt" (its own §11.5) | Medium | **Accept as the enforcement spine.** Adopt the in-claim `NOT EXISTS`, fail-closed, no-budget-on-refusal, and the TOCTOU disclosure. |
| **C — delivery-ledger column** | **High** — 2 columns + migration + `manager.py` DDL + a **new vocabulary** beside `ExecutionStatus` + a **fire-path write** | **High** — an in-row column read; zero probe queries on the hot path | **Medium** — A2's evidence-qualified attempt semantics are subtle; a second vocabulary invites drift | **Medium** — prevents the forward false-verdict *by construction* (the strongest property of the three); but 🔴 its A1 attempt stamp writes to `scheduler.py`, **violating the fencing constraint**, and it leaves the legacy rows unhealed | High | **Reject for this release; the right long-term shape.** Its attempt-stamp idea is captured by the retained enqueue-grace. |

**The synthesis (v5):** **B as the enforcement spine** + **A's MessageQueue leg** + **the verdict-aware disposition** + **(iii)**, which **none of the three supplied** and which A's own fix silently requires.

**★ v5's partial adoption of C's shape (and why it does NOT violate C's rejection):** v5 DOES add two columns (§9.1) — but **not** C's attempt-stamp-in-the-fire-path. `redrive_attempts` is written by the **claim** (the supervisor side, not the firing path) and `supervisor_terminalized_at` is written by the **supervisor's** terminalize. **Neither column is written on the firing path**, so the fencing constraint C violated is NOT violated. C's *long-term* idea — a delivery-ledger column that makes the verdict decidable from the row — remains the right long-term shape, and this release is a step toward it, not an adoption of it.

**Confidence: HIGH** on the forward guarantees (INVARIANT R holds in both counter-path shapes by construction, and each layer is independently testable). **MEDIUM** on the residual TOCTOU (R1) — bounded, not eliminated.

**The assumption that would flip the recommendation:** if `message_queue.source` were ever rewritten away from `'scheduler'` for scheduled fires, the MessageQueue leg would go blind and counter-path B would reopen. Verified at tip (`instance_messaging.py:2746`, `scheduler.py:3421`) — but it is an un-pinned invariant. **Test (f) pins it.**

---

## Appendix B — evidence index (all re-verified at `44853186e`; identical at `55c9d5a10` except where noted)

| claim | evidence |
|---|---|
| tip sha (branch HEAD, **DG-N4 re-stamped**) | `git rev-parse HEAD` → **`c76e77801bc036ae66711730f19a52356810a79c`** (branch `fix/scheduled-fire-supervisor-receipt`) — the MERGE commit; parents `44853186ef756dca4d60b9f6ef34d5715a58bd1d` + `55c9d5a10aa3c5f4b747fb785d660a060d5a4e06` |
| tip sha (`origin/latest` AT THE MERGE) | `git rev-parse origin/latest` → `55c9d5a10aa3c5f4b747fb785d660a060d5a4e06` (7 commits ahead of the OLD branch base `44853186e`; merge-base HEAD↔origin/latest = `55c9d5a10`) |
| merge-base HEAD origin/latest | `git merge-base HEAD origin/latest` → `55c9d5a10aa3c5f4b747fb785d660a060d5a4e06` (⇒ the branch's divergence from `origin/latest` is CLOSED) |
| the local `origin/latest` ref has since advanced (measured, disclosed) | `4155e7d06e10bb9ea66198c3cc284d89194572a8` (`chore(release): bump version to v0.31.63`), **27 commits past `55c9d5a10`**; `git merge-base --is-ancestor 55c9d5a10 4155e7d06` ⇒ rc=0. The lane did NOT fetch it and does not depend on it — all citations were verified against `55c9d5a10`. |
| lane surface across the two shas | `git diff --stat 44853186e 55c9d5a10 -- <lane surface>` → **TWO** files changed: `scripts/upgrade/stage.sh` (+231/−6) and `.agents/tester/PACKS.md` (+14/−3) ⇒ `2 files changed, 245 insertions(+), 9 deletions(-)`. Every other lane-surface file is byte-identical. |
| base artifact intact | 82,729 B / 1,063 lines / sha256 `1363edb18d07365d64a1301e34620b85aba4185ed713300ec1d4f20614815077`; 48 fences anywhere / 44 at line-start (both even); ends on a complete Appendix B table |
| `_RECEIPT_OPEN_STATES` = (triggered, queued, dispatched), **FIVE** consumers | `repository.py:1376-1381` (def at `:1377`); uses `:1407/:1440/:1478/:1517/:1557`; `git grep -n "_RECEIPT_OPEN_STATES" origin/latest -- '*.py'` → exactly 6 lines, all in `repository.py` |
| `:1407` is the resurrection guard | `repository.py:1394-1397` (docstring) + `:1407` |
| `:1411` is the sole `job_item_id` writer | `repository.py:1411` |
| the terminalize has NO allow-list and re-stamps `completed_at` | `repository.py:1746-1763` |
| the callback is keyed by `job_item_id`; A.1 guard at `:1518` | `repository.py:1511-1520`; the callback call site `execution_receipt.py:52-56` |
| the heal gate excludes `failed-to-dispatch` | `repository.py:1557` (and `:1559`'s handle refusal) |
| `claim_execution_redrive` consults NO JobItem; count spent at `:1677-1678` | `repository.py:1637-1684` |
| `advance_execution_redrive_dispatched` never writes `job_item_id` | `repository.py:1716-1743` (the write block `:1734-1740`) |
| the select's status arms exclude `'queued'`; no age gate on the terminal arm | `repository.py:1598-1617` (the WHERE at `:1609-1618`) |
| the probe's floor is `created_at >= lookback_cutoff` | `repository.py:1814` |
| the existing probe's needle is dialect-portable | `repository.py:1815` (`cast(JobItem.job_metadata, String).like(needle)`), the docstring at `:1786-1797` |
| **the `triggered` receipt write precedes the enqueue** | `scheduler.py:3007` (callback) → `:3418` (enqueue) |
| **the receipt write is fire-and-forget on an executor** | **`daemon/sources/registry.py:604-618`** → `loop.run_in_executor` at **`:613`** (⚠ the file is `daemon/sources/registry.py`, NOT `daemon/registry.py`) |
| **Task+MQ commit precedes the JobItem enqueue** | `instance_messaging.py:3119` → `:3750` |
| **the MQ row carries `scheduler.execution_id` and `source='scheduler'`** | `instance_messaging.py:2766` (`message_metadata=metadata or {}`), `:2746` (`source=source`); `scheduler.py:3038-3048`, `:3421` |
| the MQ metadata column is named `metadata` in SQL | `message_queue/models.py:74-77` (`sa_column=Column("metadata", JSONBType)`); `infra/types.py:35-71` (PG ⇒ JSONB, SQLite ⇒ JSON/TEXT) |
| JobQueueService raises inside enqueue | `job_queue_service.py:1468/1488/1515/1529/1617/1642/1656` |
| `execution_id` is fresh per fire (SCHEDULED path) | `scheduler.py:3507` (`:854` is `manual_trigger` — v3's misattribution) |
| recurring fires emit NO key | `scheduler.py:3373-3386` |
| the re-drive reuses the SAME `execution_id` | `scheduler.py:3167` → `:3274` `_execute_run(execution_id, "scheduled", …)` |
| `redrive_execution`'s guard chain / the semaphore | `scheduler.py:3167-3270`; the execution slot at `:3257-3262` |
| the instance is created BEFORE the enqueue | `scheduler.py:3338-3345` |
| `'completed'` is the reusable between-turns status | `instance/models.py:26` (the enum at `:20-30`) |
| the in-flight guard matches `running` ONLY | `task/repository.py:863` (the method at `:837`) |
| `ACTIVE_ADMISSION_STATES` = {queued, active} is the house's single source | `job_queue/models.py:56-58` |
| `JobItem.terminal_reason` vocabulary | `job_queue/models.py:384-402` |
| `TaskStatus` vocabulary | `task/models.py:72-87` |
| `MessageStatus` vocabulary | `message_queue/models.py:42-49` |
| **NV1 — the Task table is `task` (singular)** | `task/models.py:171` (`__tablename__ = "task"`) |
| **NV2 — `Task.id` is an int; the receipt's `task_id` is never populated** | `task/models.py:195` (`id: int | None = Field(..., primary_key=True)`) vs `scheduler.py:1838-1840` (`isinstance(tid, str)`) |
| **NV3 — W1 `record_execution_complete`** | `repository.py:1292-1326`; the write block `:1318-1320`; its only guard `:1312-1316`; its callers `scheduler.py:1352/1798/2045/2363/2548/2574/2630/2677/2878` |
| W2 `record_execution_failed_to_dispatch` (allow-list admits `'dispatched'`) | `repository.py:1455-1491`, the allow-list `:1478-1484` |
| W3 `terminalize_execution_redrive_failed` (no allow-list) | `repository.py:1746-1763` |
| `silent_resume` originates in manager.py, not supervisor.py | `manager.py:15954`; `api.py:724-725`; absent from `_REDRIVE_ACCEPTED_STATUSES` (`supervisor.py:88-97`) |
| the 9 `logger.error` sites | `supervisor.py:242, 256, 273, 366, 438, 586, 619, 664, 708` |
| the probe gate (instance-less only) + the fail-open probe | `supervisor.py:507-509` (gate), `:516-526` (fail-open) |
| the pre-v4 heal fall-through defect | `supervisor.py:548-553` |
| the dead-lineage leg / the terminal tuple | `supervisor.py:573-592`; `_TERMINAL_INSTANCE_STATUSES` at `:73` |
| the claim / the action / the advance / the re-drive's `job_item_id` | `supervisor.py:598-602` (claim), `:639` (action), `:646` (advance), `:671-724` (`_advance_to_dispatched`), **`:702`** (`job_item_id = outcome.get("job_item_id")`) |
| the migration precedent + the PG DDL site | `migrations/versions/20261124_000001_add_schedule_execution_receipt.sql:28-33` (its DOWN comment at `:24`/`:36` contains the literal "DROP COLUMN" ⇒ the whole-dir grep matches history); `manager.py:9371-9380` |
| the stage gate's whole-dir destructive-DDL grep | `scripts/upgrade/stage.sh:384-385` at BOTH shas; the derive-refusal at `stage.sh:394-420` at BOTH shas (**B3**: the range `:382-420` is byte-identical across `44853186e` and `55c9d5a10` — `diff` ⇒ rc=0 — and `exit 78` sits at `:413` at BOTH) |
| `KNOWN_SCHEMA_GEN` derivation + consumers | `stage.sh:382-383` (the derivation — identical at both shas); the **manifest stamp** `"known_schema_gen": "$KNOWN_SCHEMA_GEN",` at **`stage.sh:1093`** at the tip `55c9d5a10` and at **`stage.sh:884`** at the base `44853186e` (**B3**: the stamp MOVED with the script's growth); `upgrade_tools.py:827/2567/3751`; `lib.sh:3493` |
| the archive writer enumerates columns explicitly | `repository.py:843-855`; `source/models.py:228` (class), `:251-258` (columns) |
| `ScheduleExecution` model + `to_dict` | `source/models.py:175-207` (the fields), `:209-225` (`to_dict`) |
| the pack obligation | `test/packs/por_b3_receipt_supervisor_unit_test.sh:46` (`EXPECTED_NODES=34`), `:61-64` (the slice), `:86-101` (the slicing proof); `test/packs/por_b4_stale_running_sweep_unit_test.sh:48` (`EXPECTED_NODES=53`), `:63-67` (the slice incl. `test_supervisor_riders_b4_pins.py` at `:66`); `PACKS.md:329` (por_b3), `:330` (por_b4) — **B2: re-stamped**; **lines 317 and 318** at the OLD base `44853186e`; `git diff --stat 44853186e 55c9d5a10 -- .agents/tester/PACKS.md` → `1 file changed, 14 insertions(+), 3 deletions(-)` |
| the heal pin to mirror | `tests/unit/services/test_supervisor_riders_b4_pins.py:470-492` (assertion at `:492`) |
| the pin that pins the gate (must be updated) | `…/test_supervisor_riders_b4_pins.py:306-323` |
| the pin that forbids correcting `never-started` | `tests/unit/services/test_execution_receipt_pins.py:463-510` |
| the closed-vocabulary pin | `…/test_execution_receipt_pins.py:150-172` |
| the age-gate pin | `…/test_scheduled_fire_supervisor_pins.py:645-668` |
| the select-signature pin | `…/test_scheduled_fire_supervisor_pins.py:183-194` |
| the two lane fakes' terminalize signatures | `test_scheduled_fire_supervisor_pins.py:53`; `test_supervisor_riders_b4_pins.py:89` |
| the real-substrate direct terminalize call | `test_scheduled_fire_supervisor_pins.py:691` |
| the lane venv's SQLite version (the `->>` operator) | `.venv/bin/python -c "import sqlite3; print(sqlite3.sqlite_version)"` → **3.53.1** (`->>` supported since 3.38) |
| the lane's node census (commission-measured, not re-measured here) | receipt pins 13, supervisor pins 21, riders-b4 pins 22, adapter 96; base census 61 files / 1230 nodes / 0 flakes / 16 pre-existing reds, NONE in the lane surface |
