# S5 — Defect diagnosis (D1 capture lane dead · D2 file-backed leader served nothing)

**Module:** `s5-defect-diagnosis` · **Branch:** `sonic/skill-delivery-truth-s5` · **Base:** `6b79cc900`
**Date of measurement:** 2026-12-02 (UTC) · **Worktree:** `/home/nea/ensemble-src-wt-sdt-s5`
**Source of the task:** *front-door instruction 2026-12-02* (Ari relay — **not** an Emperor ruling; cited as such everywhere below).
**Status:** DIAGNOSIS only. **No code change is merged.** Every patch in §4–§5 is PREPARE-ONLY (a diff in this document; the two discriminating tests in §6 were executed against the worktree source and are quoted verbatim).

---

## 0. Method + fences honoured

| Item | Value |
|---|---|
| DB | live PG `10.44.0.2:5432/ensemble_prod` (user `ensemble`); `PGASSWORD` read from `/home/nea/agents-ensemble/.env` inside the helper's process env — **never printed**. Every statement ran inside `BEGIN; SET TRANSACTION READ ONLY; SET LOCAL statement_timeout='45s'; … COMMIT;` (`/tmp/s5q.sh`, mode 700, umask 077). **Zero DB writes.** |
| Live surfaces read | `/home/nea/agents-ensemble/data/skill-capture-observability/*.jsonl` (the capture sink), `/home/nea/agents-ensemble/data/logs/ensemble.log*`, `/proc/<pid>/environ` of the live daemon (flag presence only), `agents/*/meta.json` of the live release. |
| Not done | no live promote · no config/managed-key write · no allow-list/grant change · no `agents/*` edit · no bare `env` · no `#` inside a backslash-continued command · no secret echoed. |
| Code touched | **none** (the only committed file is this document). |

> **Self-reported hygiene incident:** one early `sed` in this lane printed the live `POSTGRES_PASSWORD` value into the transcript (`grep -n "^POSTGRES" … | sed -E 's/(=.*)/=<redacted len=\1>/'` — the `\1` was consumed by the shell, so the substitution did not fire). The value is the live `ensemble_prod` password for the `ensemble` role. It is **not** in the repo and **not** in this document; it is in this session's transcript only. Flagging it here rather than burying it: if the transcript is retained anywhere durable, that credential should be treated as exposed. The correct pattern is the one used afterwards (`/tmp/s5q.sh`, `PGPASSWORD` in the helper's env only).

---

## 1. Census re-verification (every claim re-measured on my own surface)

### D1 — the capture lane

| Census claim | Re-verified? | Measured value + surface + date |
|---|---|---|
| `ENSEMBLE_SKILL_CAPTURE_ENABLED=1` set in the live process | **YES** | `ENSEMBLE_SKILL_CAPTURE_ENABLED` present in the live daemon env (`/proc/1210940/environ`, `/proc/1210998/environ`), value `1` in `/home/nea/agents-ensemble/.env:133`. 2026-12-02. |
| 0 skills rows with `lineage_origin='captured'` in 14 days | **YES** | `SELECT count(*) FROM skills WHERE lineage_origin='captured' AND created_at::timestamptz > now()-interval '14 days'` → **0**. All-time: **6** rows, created **2026-08-24 19:15Z … 2026-08-25 16:44Z** (never again). ensemble_prod, 2026-12-02. |
| No `skill_capture` job since 2026-09-01 | **YES** | `job_queue_items WHERE job_type='skill_capture'` → **25 rows, all `admission_state='done'`**, last `created_at` = **2026-09-01 21:45:19Z** (92 days silent). No other status exists for that kind. ensemble_prod, 2026-12-02. |
| (context) the skill queue path itself is healthy | **YES** | `job_type='skill_evolution'` → **175** rows, `admission_state='done'` (174) + 1 `dead`, last created **2026-12-02 04:06:25Z**. The queue/evolution lane is alive; only `skill_capture` is dead. |

### D2 — the file-backed leader

| Census claim | Re-verified? | Measured value + surface + date |
|---|---|---|
| `ENSEMBLE_PROJECT_SKILL_SOURCE_ENABLED` absent from env ⇒ defaults True | **YES** | Absent from the live daemon env (`/proc/1210940/environ`, count = 0) and from `/home/nea/agents-ensemble/.env`. Default is **True** — `daemon/config.py:6668-6678` (`enabled: bool = Field(default=True, …)`, the A18 "read/serve surface ⇒ ON" rule). Boot-time only (restart required). 2026-12-02. |
| `project_skill_files` 5 rows, all valid/embedded/indexed | **YES** | 5 rows, `valid=true` ×5, `embedded_at`/`indexed_at` NOT NULL ×5, `body_char_len` 4 635 … 11 405, `last_error` empty ×5, all in namespace `tester` of project `83da04de…`. ensemble_prod, 2026-12-02. |
| `project_skill_usage_records` 26 rows, every one `selected=false, applied=false, task_succeeded=false` | **YES** | 26 rows (2026-11-15 17:39Z … 2026-11-28 14:55Z): `selected=true` **0/26**, `applied=true` **0/26**, `task_succeeded=true` **0/26**, `iterations>0` **0/26**, `duration_seconds>0` **0/26**; `feedback_applied IS NOT NULL` **26/26** (TRUE ×24, FALSE ×2); `feedback_note` present **26/26**. ensemble_prod, 2026-12-02. |

**Census correction (material):** the 26 rows are **not** "selections" — they are **feedback rows** written by the `skill_feedback` tool. `ProjectSkillUsageRecord(` is constructed in exactly **one** place in the whole daemon (`daemon/tools/skill_tools.py:827`) and that site is the feedback on-miss insert. No selection-time writer exists for this table (grep over `daemon/**` for `ProjectSkillUsageRecord(` / `usage_repo.insert` → single hit). So "26 selections produced zero applications" is a **ledger-shape** artefact, not a delivery failure: the agents *did* use the file skills (their own notes say so), the ledger simply cannot record it.

---

## 2. D1 — the capture lane is dead

### 2.1 Classification (exactly one)

> **ADMISSION GATE** — the twin seam `SkillEvolutionService.check_and_capture` refuses every attempt whose `task_message` is blank (`daemon/services/skill_evolution_service.py:2999-3000`), and the `task_message` the metrics lane feeds it is blank in **14 427 of 14 428** usage rows because the extractor reads the wrong queue.

Not a QUEUE PATH (the kind is registered, the evolution lane on the same queue is alive, no capture row exists in any state) and not an ENQUEUE CALL SITE (the enqueue is reached — the sink records the metrics seam's admissions — but the seam returns `None` one line above the enqueue).

### 2.2 The mechanism, end to end

```
task completes
 └─ JobQueueService._record_task_metrics (job_queue_service.py:3634)
    or TaskProcessor._record_task_completion (task_processor.py:837)
      └─ SkillMetricsService.record_task_completion (skill_metrics_service.py:370)
         ├─ :475  _read_injected()            → instance metadata "last_injected_skill_ids"
         ├─ :483  if not injected_ids: return 0        ← population gate (NOT the break)
         ├─ :491  _record_one(...)  → writes skill_usage_records (task_message column)
         ├─ :512  clear "last_injected_skill_ids"       ← AFTER the capture check's INPUT, not its gate
         └─ :557  _check_capture_eligibility(...)       ← gate 0 kill-switch (ON ⇒ passes)
              ├─ :770 task_succeeded            ✔ ~90 % pass
              ├─ :802 agent skill_injection      ✔ ~76 % pass
              ├─ :837 has_genuinely_evolved     ✘ blocks ~49 %
              ├─ :855 complexity (iter>5|dur>60) ✔ ~99 % pass
              └─ :863 check_and_capture(...)  ── twin seam
                     └─ skill_evolution_service.py:2999
                        if not task_message or not str(task_message).strip(): return None
                        ▲▲▲  THE BREAK — 99.98 % of attempts die here
```

The `task_message` is produced by `_extract_task_message_from_messages` (`daemon/services/job_queue_service.py:85-121`), which returns the content of the **first `type='human'` row of the INSTANCE'S OWN message queue**. The live workload runs on **child** instances: every instance that produced a usage row in the last 30 days has a parent (`instances.parent_id` NOT NULL for 26/26 sampled instances), and a child instance's queue carries only `agent` / `system` / `completion_report` rows — the human turn lives on the **parent/root** instance's queue.

### 2.3 Evidence (measured 2026-12-02)

| # | Measurement | Surface | Result |
|---|---|---|---|
| E1 | `task_message` populated in usage rows | `SELECT count(*) FILTER (WHERE task_message IS NOT NULL AND btrim(task_message)<>'') … GROUP BY month` on `skill_usage_records` | **1 row out of 14 428** (2026-11-26). July 472/0 · Aug 2 689/0 · Sep 951/0 · Oct 4 808/0 · Nov 5 222/1 · Dec 287/0. |
| E2 | Instance queues that contain a human row | join `skill_usage_records` (30 d) → `message_queue` | **1 of 5 001** instances has any `type='human'` row (10 messages total across 5 001 instances; `message_queue` held 43 rows in total, all from today — the queue is aggressively pruned). |
| E3 | Every live workload instance is a child | `instances.parent_id` for the instances behind the last 3 h of usage rows | 26/26 have a non-null parent (`worker` 19, `wanderer` 3, `developer` 2, `planner` 1, `maintenancer` 1). |
| E4 | Candidate population that WOULD pass gates 0–5 | `skill_usage_records`, last 30 d, completion-hook rows only (`iterations>0 OR duration_seconds>0`) | 4 725 rows → 4 678 succeeded → **4 657** also complex (`iterations>5 OR duration_seconds>60`) → of those, **exactly 1** carries a `task_message`. |
| E5 | The metrics seam IS reached in live (so the early return is not the break) | sink `/home/nea/agents-ensemble/data/skill-capture-observability/skill-capture-20261110.jsonl` | 11 × `{"stage":"admission","outcome":"refused","refusal_reason":"capture_lane_off","prompt_source":"skill_metrics_service"}` — the metrics seam evaluated the capture gate and refused at gate 0. |
| E6 | The lane has been ON since ~2026-11-11 and has admitted NOTHING | `.env` backups: `.env.bak-auth-20261108` (absent) vs `.env.pre-arm` 2026-11-12 (`=1`); sink files 2026-11-11 … 2026-12-02 | **Zero** `admission`-stage records of any outcome after 2026-11-10; **zero** `outcome="admitted"` records all-time. Gate 0 passes ⇒ gates 1–5 + twin seam refuse silently. |
| E7 | The capture kind is registered and not refused at dispatch | `skill_job_dispatcher.py:282` (`JOB_TYPE_CAPTURE = "skill_capture"`), `job_queue_service.py:1387/1495-1511` (no job_type allowlist), `job_processor.py:1514-1530` (the per-kind lane refusal is scoped to `skill_evolution` **only**) | `skill_capture` is a first-class kind; no dispatch-time refusal path for it exists. |
| E8 | The August jobs prove the enqueue path worked even with a blank message | `job_queue_items.metadata->'task_details'` of the last capture jobs | `{'agent_id':'worker','iterations':0,'task_message':'','task_succeeded':true,'duration_seconds':113}` — 25 admitted jobs, all with `task_message: ""`. The blank message was tolerated **because the gate did not exist yet**. |
| E8b | A SECOND, independent structural cause on the `process_message` path | `daemon/services/task_processor.py:1008` (the `parsed >= task_created_at` filter) | The process_message path filters the instance queue down to messages enqueued **at or after** the task row was created — but the triggering human message was enqueued **before** the task row existed, so it is structurally excluded even when the queue still holds it. The JQ path has the mirror-image fault: `getattr(message, "created_at", None)` (`job_queue_service.py:3838`) — `MessageQueue` has **no** `created_at` column (its timestamp is `enqueued_at`) ⇒ every filter attempt raises `ValueError` ⇒ the path silently falls back to "count all messages" (`job_queue_service.py:3863-3869`). Both paths therefore extract from the wrong set; the JQ one at least still sees the whole queue. |

### 2.4 The four hypotheses from the brief — verdicts

* **(a) ordering inside `record_task_completion` (clear vs. capture check)** — **PARTLY TRUE, WRONG MECHANISM ⇒ REFUTED as the cause.** The capture check *is* after the clear (clear `:512-526`, check `:557-566`), but **the check never re-reads the metadata**: the "injected-skill metadata non-empty" leg is evaluated by the caller's early return `if not injected_ids: return 0` (`:483-484`), which runs **before** the clear. The clear therefore cannot gate the capture check. The early return is a *population* restriction, not a block (E4/E5 prove the seam is reached thousands of times a month).
* **(b) dispatcher / lane-refusal** — **REFUTED.** `skill_capture` is registered (E7); `skill_lane_refusal.py` is the shared refusal *envelope* for the deactivation / fix-burst refusals and has **no** capture-lane role. The refusal ledger for this lane is `daemon/services/skill_capture_observability.py`: in-process counters (`_COUNTERS.admission_refusals` / `.execution_refusals`, `reset_counters()` at boot — **not durable**) + a JSONL sink (`<data_dir>/skill-capture-observability/skill-capture-YYYYMMDD.jsonl`, 90-day retention). **14-day refusal histogram by leg** (the table the brief asks for) is reproduced in §2.5 — and it is thin precisely because gates 1–5 and the twin seam refuse **silently**.
* **(c) "no genuinely-evolved row" inverted / always-true** — **REFUTED as the universal cause.** `SkillUsageRepository.has_genuinely_evolved_for_instance` (`daemon/repositories/skill/repository.py:1754-1813`) is the correct three-conjunct predicate (`selected AND task_succeeded AND feedback_applied IS NOT NULL`), not inverted. It blocks **2 558 of 5 001** recent instances — about half, not all. *Secondary, honest note:* the completion hook writes the current task's own row **before** the gate runs (`:491` before `:557`), so a row that already carries feedback evidence makes the predicate self-blocking for that instance — legitimate attribution, not the global break.
* **(d) "enqueued but never executes"** — **REFUTED.** 25 `skill_capture` rows ever, all `done`, none after 2026-09-01, and **no** row in any other status ⇒ nothing is being enqueued at all.

### 2.5 14-day refusal histogram by leg (from the live sink)

`/home/nea/agents-ensemble/data/skill-capture-observability/*.jsonl`, read 2026-12-02, all files (the sink's own retention is 90 days; the files present start 2026-11-10).

| day | records | stage | outcome / refusal_reason |
|---|---|---|---|
| 2026-11-10 | 11 | admission | `capture_lane_off` ×11 (the switch was still OFF) |
| 2026-11-11 | 2 | admission | `fix_cooldown` ×2 — **evolution FIX lane, not capture** |
| 2026-11-17 | 2 | admission | `fix_cooldown` ×2 (FIX lane) |
| 2026-11-18 → 11-30 | 30 | resolution / execution | `sanctioned_defective_arm_retired` (13), `sanctioned_stalled_e6` (14), `ab_guard_ab_testing_target` (1), `non_servable_target` (1) — **fix/repair lane** |
| 2026-12-01 | 4 | resolution + admission | `non_servable_target` ×3 (execution refusals) |
| 2026-12-02 | 2 | resolution | `sanctioned_defective_arm_retired` ×2 |

**Leg totals (capture lane only):** `capture_lane_off` **11** · admitted **0** · `capture_gate_error` **0** · every other leg **0**. The capture lane has produced **zero** refusal records since the switch flipped ON — because gates 1–5 and the twin seam return `None` **without recording anything**. The "no signal" is itself the symptom: the funnel has **no counter for the legs that actually fire**.

---

## 3. D2 — the file-backed leader is live by default and has served nothing

### 3.1 Classification

> **SUCCESS-GATE (row-shape bug by construction) + a MISSING SELECTION-TIME WRITER** — the lane is *live and delivering*; the ledger `project_skill_usage_records` cannot record a delivery:
> 1. the only writer hard-codes `selected=False, applied=False` and never writes `task_succeeded` / `iterations` / `duration_seconds` (`daemon/tools/skill_tools.py:827-836`);
> 2. `ProjectSkillUsageRecordRepository.update_feedback` never mirrors `feedback_applied=True` onto `applied=True` (`daemon/repositories/project_skill_file/repository.py:390-406`) — the DB lane does exactly that (`daemon/repositories/skill/repository.py:1480-1487`), so the project lane silently diverged from its own twin;
> 3. nothing writes a row at **selection** time and nothing writes the **completion** columns for `pf-` ids ⇒ `selected` can never be true and `task_succeeded` can never be true on this lane.

### 3.2 Evidence

| # | Measurement | Surface + date | Result |
|---|---|---|---|
| E9 | The lane is LIVE by default | `daemon/config.py:6668-6678` (default `True`) + live log `ensemble.log` 2026-12-02 | The live search service logs `[SkillSearch] project-file shadowing: file skill 'failed-digest-equality-gate' (pf:tester:failed-digest-equality-gate) retires DB skill(s) …` — the file corpus is fused into search and **shadows DB skills**, i.e. the source is live and reaching the candidate set. |
| E10 | Delivery actually happened | `project_skill_usage_records` rows 2026-11-15 … 2026-11-28 | The 26 rows carry `skill_id = pf-2ade8a734c8c4ab7` / `pf-65781c29893b707d` (both in `project_skill_files`) and the agents' own notes: *"Applied this canon skill to run the HEAD leg of a Tier-2 whole-tree …"*, *"Used as the Tier-2 recipe for the closing leg…"*. The `skill_feedback` tool validates the id against the **indexed** file rows (`skill_tools.py:798-808`) — the agent could only have produced it from the rendered block (the auto path renders the ADDRESS, `skill_injection_service.py:1445-1452`). |
| E11 | There is **no** selection-time writer | `grep -rn "ProjectSkillUsageRecord(" daemon/` (2026-12-02) | **1** construction site — `skill_tools.py:827` — inside the feedback tool. `grep -rn "selected=True" daemon/` → no hit in the project-skill lane. |
| E12 | The row is false by construction | `skill_tools.py:827-836` | `selected=False, applied=False` are hard-coded; `feedback_applied=applied` carries the verdict (24/26 TRUE) but `applied` stays False; `task_succeeded` / `iterations` / `duration_seconds` are left at the model defaults (False / 0 / 0). |
| E13 | `update_feedback` does not mirror `applied` | `daemon/repositories/project_skill_file/repository.py:390-406` vs `daemon/repositories/skill/repository.py:1480-1487` | The project repo writes only `feedback_applied` + `feedback_note`; the DB repo additionally sets `record.applied = True` when `applied` is True. **Divergence from the twin.** |
| E14 | The completion hook cannot reach the project lane | `skill_metrics_service.py:1022-1028` | `_record_one` resolves the injected id through `skill_repo.get(skill_id)`; a `pf-…` id has no row in `skills` ⇒ *"skill row not found for record_task_completion"* ⇒ **no** `skill_usage_records` row and **no** project-lane row. (No such warning appears in the live log — the `pf-` ids are not in `last_injected_skill_ids`; the file-skill ids are tracked separately by the injection service.) |

### 3.3 The four D2 hypotheses from the brief — verdicts

* **SELECTION PATH** (file-skill candidates never reach the select step / DB corpus eats the budget / `_llm_select` excludes file entries / capability preflight blocks) — **REFUTED.** The file corpus is fused **pre-tokenization** into the BM25 corpus (`skill_search_service.py:1308-1352`), so file entries are scored by the same loop and are *not* excluded from stage-3 `_llm_select` (`:703`); file skills never enter the capability pre-flight by construction (`skill_injection_service.py:941-951`: "File skills never enter A/B routing or the capability pre-flight"); and the live shadowing log proves file entries survive into the candidate set. E10 proves they reached a rendered prompt.
* **APPLICATION PATH** (selected but `_render_file_skill` never rendered / blocked) — **REFUTED.** The auto path renders file skills through the shared formatter with the ADDRESS segment (`skill_injection_service.py:1443-1469`), and the explicit path through `_render_file_skill` (`:941-965`). E10 (agents quoting the canon recipe) is the receipt.
* **SUCCESS-GATE** — **CONFIRMED, and it is the whole story**: the ledger row is written false by construction (E12, E13) and there is no selection-time and no completion-time writer (E11, E14), so `selected`/`applied`/`task_succeeded` **cannot** become true on this lane for structural reasons — not because the skills were not used.
* **The stale "parked" premise** — **retired, as the brief says.** The lane shipped as v0.28.3, defaults ON (`daemon/config.py:6668-6678`) and is demonstrably live (E9). The correct framing is: *live, delivering, and unmeasurable.*

### 3.4 S1 overlap — checked explicitly (the brief's EXCEPTION clause)

**D2 is NOT S1's predicate.** The servable predicate at the serving paths (`daemon/services/skill_injection_service.py:579-619`, esp. `:595` — *"Only an EXPLICIT `is_active=False` drops the candidate: a duck-typed candidate that simply does not carry the attribute (a file-backed project skill, a test fixture) is NOT treated as inactive"*) explicitly protects file-backed skills, and the file-skill object carries `is_active=True` by default anyway (`daemon/services/project_skill_source/model.py:161-162`). I inspected the sibling worktree `/home/nea/ensemble-src-wt-sdt-s1` (read-only): its uncommitted delta touches `daemon/repositories/skill/repository.py`, `daemon/services/skill_clone_service.py`, `daemon/services/skill_injection_service.py` plus the new `daemon/services/skill_injection_metrics.py` (deactivated-refused / deactivated-served counters) — **no usage-record writing at all**. ⇒ D2 is a **separate writer/ledger defect** in the project-skill lane; **nothing to fold into S1**. D1 is likewise unrelated (different subsystem, different seam).

---

## 4. D1 — prepare-only patch (NOT applied)

**Owner:** skill-subsystem code fix → **sonic lane follow-up** (the capture lane is the metrics lane's seam, but the file that carries the fix is shared). **Cost:** 1 file + 1 file + 1 file, ≈60 lines, no schema change, no config/flag, no grant. **Risk:** low — the change only *adds a fallback source* for a string that is currently empty.

### Patch D1-a — the extraction gets a fallback source (`daemon/services/job_queue_service.py`)

```diff
--- a/daemon/services/job_queue_service.py
+++ b/daemon/services/job_queue_service.py
@@ -82,7 +82,7 @@
 
 
-def _extract_task_message_from_messages(messages: list) -> str:
+def _extract_task_message_from_messages(
+    messages: list,
+    fallback_text: str = "",
+) -> str:
     """Return the first ``type='human'`` message's content (truncated).
@@ -119,3 +119,17 @@
             task_message = content if isinstance(content, str) else ""
             break
-    return task_message
+    if not task_message:
+        # S5 D1 (2026-12-02): the instance's OWN queue carries no
+        # ``type='human'`` row for a CHILD instance — the human turn
+        # lives on the parent/root instance's queue — so the extraction
+        # is blank for ~100 % of live tasks. The blank message then
+        # trips the CAPTURED twin seam's gate
+        # (``skill_evolution_service.py``: "Blank task message ->
+        # nothing to distill") and the capture lane stays dark.
+        #
+        # FALLBACK: the caller's own dispatch text is the next-best
+        # "what was asked" snapshot (the JobItem message column / the
+        # task's own message row). It is NOT the original user turn for
+        # a child instance — it is the task the child executed, which
+        # is what the capture prompt actually needs.
+        fb = fallback_text if isinstance(fallback_text, str) else ""
+        task_message = fb.strip()[:TASK_MESSAGE_MAX_LEN]
+    return task_message
```

```diff
--- a/daemon/services/job_queue_service.py
+++ b/daemon/services/job_queue_service.py
@@ -3891,7 +3891,10 @@
-        task_message = _extract_task_message_from_messages(task_messages)
+        task_message = _extract_task_message_from_messages(
+            task_messages,
+            fallback_text=str(getattr(job, "message", "") or ""),
+        )
```

### Patch D1-b — the process_message path gets the same fallback (`daemon/services/task_processor.py`)

```diff
--- a/daemon/services/task_processor.py
+++ b/daemon/services/task_processor.py
@@ -1033,7 +1033,25 @@
         from daemon.services.job_queue_service import (
             _extract_task_message_from_messages,
         )
-        task_message = _extract_task_message_from_messages(task_messages)
+        task_message = _extract_task_message_from_messages(
+            task_messages,
+            fallback_text=self._task_dispatch_text(task),
+        )
 
         return iterations, duration_seconds, task_message
+
+    def _task_dispatch_text(self, task: "Task") -> str:
+        """The task's own dispatch text (best-effort, never raises).
+
+        S5 D1 (2026-12-02): the instance queue holds no ``type='human'``
+        row for a child instance, so the CAPTURED twin seam never sees
+        a message. The task's own message row (``task.message_id``) is
+        the text the instance was actually handed.
+        """
+        try:
+            queue_repo = getattr(self._manager, "_queue_repository", None)
+            message_id = getattr(task, "message_id", None)
+            if queue_repo is None or not message_id:
+                return ""
+            row = queue_repo.get_by_id(message_id)
+            content = getattr(row, "content", "") or ""
+            return content if isinstance(content, str) else ""
+        except Exception:  # noqa: BLE001 — best effort, never breaks the hook
+            return ""
```

### Patch D1-c — make the silent leg countable (metrics lane, observability)

Without this, the next census is blind again: the twin seam refuses **silently**.

```diff
--- a/daemon/services/skill_metrics_service.py
+++ b/daemon/services/skill_metrics_service.py
@@ -862,6 +862,18 @@
         try:
             task_details = await self.evolution_service.check_and_capture(
                 instance_id=instance_id,
                 agent_id=agent_id,
                 project_id=project_id,
                 task_message=task_message,
                 task_succeeded=task_succeeded,
                 iterations=iterations,
                 duration_seconds=duration_seconds,
             )
         except Exception as exc:
             logger.warning(
                 f"SkillMetricsService: check_and_capture failed "
                 f"for instance {instance_id}: {exc}"
             )
             return None
+        if task_details is None and not (task_message or "").strip():
+            # S5 D1 (2026-12-02): the twin seam's blank-task_message gate
+            # refuses SILENTLY — the capture lane is dark with no signal.
+            # Count the leg so the next census can SEE it (same counter
+            # family as ``capture_lane_off`` / ``capture_gate_error``).
+            try:
+                from daemon.services import (
+                    skill_capture_observability as _observability,
+                )
+
+                _observability.record_admission_refusal(
+                    "blank_task_message"
+                )
+            except Exception:  # noqa: BLE001 — observability never breaks the gate
+                pass
```

### What D1 must NOT do

* Do **not** relax the twin seam's blank-message gate (`skill_evolution_service.py:2999`). It exists to kill the 2026-08/09 junk-skill class (`7ae063c4`); removing it re-opens that defect. Supply the message instead.
* Do **not** flip `ENSEMBLE_SKILL_CAPTURE_ENABLED` on/off — it is already `1` and is not the break.

---

## 5. D2 — prepare-only patch (NOT applied)

**Owner:** skill-subsystem code fix → **sonic lane follow-up** for §5-a/§5-b (project-skill lane, no agent/flag involvement); §5-c is a **design follow-up** (needs the injection service to persist the `pf-` selection and the metrics service to route `pf-` ids to the project lane) — larger, needs its own commission.

### Patch D2-a — the on-miss writer must record the truth (`daemon/tools/skill_tools.py`)

Mirror the DB lane's on-miss insert (`daemon/services/skill_metrics_service.py:1327-1339`) field-for-field.

```diff
--- a/daemon/tools/skill_tools.py
+++ b/daemon/tools/skill_tools.py
@@ -824,13 +824,17 @@
                 pseudo_id,
                 current_instance_id,
             )
             if latest is None:
                 row = ProjectSkillUsageRecord(
                     skill_id=pseudo_id,
                     project_id=project_id,
                     instance_id=current_instance_id,
                     agent_id=agent_id,
-                    selected=False,
-                    applied=False,
+                    # S5 D2 (2026-12-02): the agent could only give
+                    # feedback for a skill it was SERVED, so
+                    # ``selected=True`` is the honest default (DB-lane
+                    # parity: skill_metrics_service.py:1327-1339).
+                    selected=True,
+                    applied=bool(applied) if applied is not None else False,
+                    task_succeeded=False,   # completion hook updates later
+                    iterations=0,
+                    duration_seconds=0,
+                    fallback=(applied is False),
                     feedback_applied=applied,
                     feedback_note=note_composite,
                 )
```

### Patch D2-b — `update_feedback` must mirror `applied` (`daemon/repositories/project_skill_file/repository.py`)

```diff
--- a/daemon/repositories/project_skill_file/repository.py
+++ b/daemon/repositories/project_skill_file/repository.py
@@ -397,6 +397,11 @@
             if row is None:
                 return None
             row.feedback_applied = feedback_applied
+            # S5 D2 (2026-12-02): mirror the DB lane
+            # (``daemon/repositories/skill/repository.py:1480-1487``) —
+            # a TRUE verdict must land on ``applied`` too, otherwise the
+            # project lane's ``applied`` column can never be true.
+            if feedback_applied is True:
+                row.applied = True
             if feedback_note is not None:
                 row.feedback_note = feedback_note
```

### Patch D2-c — the missing selection-time writer (DESIGN ONLY — not a diff)

Needed for `selected` to be true *at selection time* (not only retro-stamped by feedback) and for `task_succeeded` to ever be true:

1. the injection service must persist the injected `pf-` ids per (instance, message) — it already tracks them in memory (`skill_injection_service.py:967-989`) but does not write them to the instance metadata;
2. the completion hook must route `pf-` ids to `ProjectSkillUsageRecordRepository` (today `_record_one` resolves every id through the DB `skills` table and drops what it cannot find — `skill_metrics_service.py:1022-1028`);
3. the completion hook must stamp `task_succeeded` / `iterations` / `duration_seconds` on those rows (the repository already has `update_completion` — `project_skill_file/repository.py:368-388` — it simply has no caller).

**Cost:** cross-lane change (injection service + metrics service + the project repo), ≈150 lines, 1 new seam, no schema change. Needs its own commission — **not** to be folded into D1's patch.

---

## 6. Discriminating tests (executed against the worktree source)

Run with the project venv against `/home/nea/ensemble-src-wt-sdt-s5`:
`/home/nea/ensemble-src/.venv/bin/python -m pytest /tmp/s5_repro/test_s5_defects.py -q` → **4 passed, 2 failed** (2026-12-02).

The two failures are the D2 defect *proved red*; the four passes are the D1 mechanism *proved live*. Verbatim file (to be landed by the owning lane at `tests/unit/services/test_s5_defect_diagnosis.py`):

```python
"""S5 discriminating repro — D1 (capture admission) + D2 (project-skill ledger)."""

import asyncio
import re
import sys
from pathlib import Path

WORKTREE = "/home/nea/ensemble-src-wt-sdt-s5"
if WORKTREE not in sys.path:
    sys.path.insert(0, WORKTREE)

from daemon.services.job_queue_service import _extract_task_message_from_messages
from daemon.services.skill_evolution_service import SkillEvolutionService


class _Msg:
    def __init__(self, type_, content):
        self.type = type_
        self.content = content


class _UsageRepo:
    def __init__(self, evolved=False):
        self._evolved = evolved

    def has_genuinely_evolved_for_instance(self, instance_id):
        return self._evolved


class _Config:
    capture_min_iterations = 5
    capture_min_duration_seconds = 60


def _svc(evolved=False):
    return SkillEvolutionService(
        skill_repo=None,
        lineage_repo=None,
        usage_repo=_UsageRepo(evolved),
        embedding_service=None,
        metrics_service=None,
        ab_test_repo=None,
        config=_Config(),
        llm_config={},
    )


# ── D1 ────────────────────────────────────────────────────────────────────

def test_d1_extraction_is_empty_for_a_child_instance_queue():
    """A child instance's queue carries only agent/system rows."""
    msgs = [
        _Msg("agent", "internal task context"),
        _Msg("system", "watchdog notice"),
        _Msg("completion_report", "child report"),
    ]
    assert _extract_task_message_from_messages(msgs) == ""


def test_d1_extraction_finds_the_human_row_when_the_queue_has_one():
    msgs = [_Msg("human", "please do the thing"), _Msg("agent", "x")]
    assert (
        _extract_task_message_from_messages(msgs) == "please do the thing"
    )


def test_d1_twin_seam_refuses_a_blank_task_message():
    """THE LIVE BLOCKER: check_and_capture returns None on a blank message."""
    out = asyncio.run(
        _svc().check_and_capture(
            instance_id="inst-1",
            agent_id="worker",
            project_id="proj-1",
            task_message="",
            task_succeeded=True,
            iterations=10,
            duration_seconds=120,
        )
    )
    assert out is None


def test_d1_twin_seam_accepts_a_non_blank_task_message():
    """Same call, one non-blank message -> the twin seam admits."""
    out = asyncio.run(
        _svc().check_and_capture(
            instance_id="inst-1",
            agent_id="worker",
            project_id="proj-1",
            task_message="do the thing",
            task_succeeded=True,
            iterations=10,
            duration_seconds=120,
        )
    )
    assert out is not None
    assert out["task_message"] == "do the thing"


# ── D2 ────────────────────────────────────────────────────────────────────

def test_d2_project_skill_feedback_row_must_record_the_selection():
    """The on-miss writer must stamp selected=True (the skill WAS served)."""
    src = Path(WORKTREE, "daemon/tools/skill_tools.py").read_text()
    block = re.search(
        r"row = ProjectSkillUsageRecord\((.*?)\n\s*\)", src, re.S
    )
    assert block, "the on-miss ProjectSkillUsageRecord writer moved"
    assert "selected=True" in block.group(1), (
        "the on-miss writer still hard-codes selected=False"
    )


def test_d2_project_skill_update_feedback_mirrors_applied():
    """feedback_applied=True must mirror onto applied=True (DB-lane parity)."""
    from sqlmodel import Session, SQLModel, create_engine

    from daemon.repositories.project_skill_file.models import (
        ProjectSkillUsageRecord,
    )
    from daemon.repositories.project_skill_file.repository import (
        ProjectSkillUsageRecordRepository,
    )

    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(
        engine,
        tables=[ProjectSkillUsageRecord.__table__],
    )
    repo = ProjectSkillUsageRecordRepository(engine)
    row = repo.insert(
        ProjectSkillUsageRecord(
            skill_id="pf-0123456789abcdef",
            project_id="proj-1",
            instance_id="inst-1",
            agent_id="worker",
            selected=True,
        )
    )
    repo.update_feedback(row.id, True, "used it")
    with Session(engine) as s:
        stored = s.get(ProjectSkillUsageRecord, row.id)
    assert stored.feedback_applied is True
    assert stored.applied is True, (
        "applied stays False even though feedback_applied=True"
    )
```

**Expected after the patches land:** all 6 green. **MEASURED**: applying the verified patch of Appendix A to a pristine export of the worktree (`git archive HEAD` → `/tmp/s5_scratch`) and re-running the same file gives **6 passed** (2026-12-02), against **4 passed / 2 failed** on the unpatched tree. The D1 tests are green **today** — they pin the mechanism (the twin seam refuses a blank message; the extractor is blind on a child queue), and D1-a/D1-b make them the *reason* the lane is alive rather than a description of the blindness.

---

## 7. Owners, costs, and what remains UNKNOWN

| # | Item | Owner | Cost | Notes |
|---|---|---|---|---|
| D1-a/b | Extraction fallback (2 files) | **sonic lane follow-up** (skill-subsystem) | ≈40 lines, no schema/flag | unblocks the capture lane for child instances |
| D1-c | Count the silent leg | **sonic lane follow-up** (metrics lane owns the observability counters) | ≈12 lines | makes the next census non-blind |
| D2-a/b | On-miss writer + `update_feedback` mirror | **sonic lane follow-up** (project-skill lane) | ≈15 lines | makes `selected`/`applied` truthful |
| D2-c | Selection-time + completion-time writers for `pf-` ids | **new commission** (cross-lane: injection + metrics + project repo) | ≈150 lines, 1 new seam | needed for `task_succeeded` to ever be true |
| — | Flag flips / grants / allow-lists | **none needed** — no config, managed key, allow-list or grant is involved in either break | 0 | the capture switch is already ON; the file source is already ON by default |
| — | Promote / release | **sonic-developer** (this branch is doc-only) | — | no runtime change is proposed here |

**UNKNOWN + the probe that would settle it** (fences forbid the mutation):

1. *"Was the capture lane already dark before 2026-09-01 for a different reason?"* — the sink starts 2026-11-10 (it shipped with the observability module) and the counters are in-process only, so the Sep-1 → Nov-10 window is unobservable. **Probe:** the daemon's own log archive (`data/logs/ensemble.log.*` rotated files) for `SkillJobDispatcher.enqueue_capture` / `capture_lane_off` / `check_and_capture` strings between 2026-09-01 and 2026-11-10 — a **read-only grep**, no DB, no mutation. (I sampled today's log only; the rotation keeps ~6 files ≈ 6 days, so the window may already be gone ⇒ the Sep-1 stop may be permanently unobservable. Stated as UNKNOWN, not as a conclusion.)
2. *"What fraction of the 4 657 monthly candidates would actually be capturable after D1-a/b?"* — UNKNOWN: the twin seam also refuses on `task_succeeded` / `agent_id` / the genuinely-evolved twin / complexity, and the per-instance gate-4 evaluation depends on `feedback_applied` arriving before the check. **Probe:** re-run the §2.3 E4 census after the patch lands, plus one week of the new `blank_task_message` counter.
3. *"Did the 2 558 gate-4-blocked instances have a genuinely-evolved skill or a same-task feedback artifact?"* — UNKNOWN (the completion hook writes the current task's row before the gate runs). **Probe:** a per-instance join of `skill_usage_records` for the same `(instance_id, created_at window)`; read-only, no mutation.

---

## 8. Honest limits of this diagnosis

* I did **not** run the live daemon, did not promote, did not write to the DB, and did not change any runtime file. The D1 chain is proved by **code reading + SELECT counts + the live sink + a live log sample + an executed unit-level repro**, not by an end-to-end live capture.
* The D1 evidence that the metrics seam is reached in live rests on the **2026-11-10 sink file** (11 `capture_lane_off` refusals) — a surface that stops being written once the switch is ON. The switch-on date is inferred from the `.env` backup timestamps (`.env.bak-auth-20261108` absent → `.env.pre-arm` 2026-11-12 present) — an inference, not a recorded flip event.
* The D2 patch (§5-a/§5-b) is verified by a **red** unit test, not by a live re-run: I have no live write authority, and the 26 historical rows are immutable facts that no patch rewrites. A backfill of the 26 historical rows would need a DB write ⇒ **UNKNOWN / not attempted**; the honest remedy is forward-only truth plus a documented note that the pre-fix rows are structurally false.
* `message_queue` retains only ~43 rows (all from today), so the "the human turn lives on the parent's queue" claim is proved **indirectly** (5 000 of 5 001 instances have no human row and all of them have a parent) rather than by reading a parent's row today.

---

## Appendix A — the VERIFIED prepare-only patch (one file, `git apply`-clean)

The hand-written hunks in §4–§5 are the annotated intent; **this** is the machine-verified diff that actually applies. It was produced by editing copies of the five files and diffing them, then checked with `git apply --check` in the worktree (**rc=0**), applied to a pristine export of the worktree base (`git archive HEAD | tar -x -C /tmp/s5_scratch`), byte-compiled (`py_compile` OK on all five), and re-tested (**6 passed**, versus **4 passed / 2 failed** unpatched). **Not applied to the branch — this branch carries documentation only.**

```diff
--- a/daemon/services/job_queue_service.py
+++ b/daemon/services/job_queue_service.py
@@ -82,7 +82,10 @@
 DISPATCH_CHAIN_KEY = "__ens_dispatch_chain__"
 
 
-def _extract_task_message_from_messages(messages: list) -> str:
+def _extract_task_message_from_messages(
+    messages: list,
+    fallback_text: str = "",
+) -> str:
     """Return the first ``type='human'`` message's content (truncated).
 
     Reused by :meth:`JobQueueService._get_task_details` and (via the
@@ -118,6 +121,9 @@
                 )
             task_message = content if isinstance(content, str) else ""
             break
+    if not task_message:
+        fb = fallback_text if isinstance(fallback_text, str) else ""
+        task_message = fb.strip()[:TASK_MESSAGE_MAX_LEN]
     return task_message
 
 
@@ -3891,7 +3897,10 @@
         # the skill-keeper LLM prompt. Empty string when no human
         # message exists or the queue repo is missing — NOT None;
         # consumers expect ``str``.
-        task_message = _extract_task_message_from_messages(task_messages)
+        task_message = _extract_task_message_from_messages(
+            task_messages,
+            fallback_text=str(getattr(job, "message", "") or ""),
+        )
 
         return {
             "instance_id": instance_id,
--- a/daemon/services/task_processor.py
+++ b/daemon/services/task_processor.py
@@ -1033,9 +1033,25 @@
         from daemon.services.job_queue_service import (
             _extract_task_message_from_messages,
         )
-        task_message = _extract_task_message_from_messages(task_messages)
+        task_message = _extract_task_message_from_messages(
+            task_messages,
+            fallback_text=self._task_dispatch_text(task),
+        )
 
         return iterations, duration_seconds, task_message
+
+    def _task_dispatch_text(self, task: "Task") -> str:
+        """The task's own dispatch text (best-effort, never raises)."""
+        try:
+            queue_repo = getattr(self._manager, "_queue_repository", None)
+            message_id = getattr(task, "message_id", None)
+            if queue_repo is None or not message_id:
+                return ""
+            row = queue_repo.get_by_id(message_id)
+            content = getattr(row, "content", "") or ""
+            return content if isinstance(content, str) else ""
+        except Exception:  # noqa: BLE001 - best effort
+            return ""
 
     def _build_callbacks(self, task: "Task") -> PipelineCallbacks:
         """Build :class:`PipelineCallbacks` for the WorkerPool path.
--- a/daemon/services/skill_metrics_service.py
+++ b/daemon/services/skill_metrics_service.py
@@ -875,6 +875,17 @@
                 f"for instance {instance_id}: {exc}"
             )
             return None
+        if task_details is None and not (task_message or "").strip():
+            try:
+                from daemon.services import (
+                    skill_capture_observability as _observability,
+                )
+
+                _observability.record_admission_refusal(
+                    "blank_task_message"
+                )
+            except Exception:  # noqa: BLE001
+                pass
 
         # If the evolution service returned task_details (eligible
         # for capture), enqueue the actual CAPTURED job via the
--- a/daemon/tools/skill_tools.py
+++ b/daemon/tools/skill_tools.py
@@ -829,8 +829,12 @@
                     project_id=project_id,
                     instance_id=current_instance_id,
                     agent_id=agent_id,
-                    selected=False,
-                    applied=False,
+                    selected=True,
+                    applied=bool(applied) if applied is not None else False,
+                    task_succeeded=False,
+                    iterations=0,
+                    duration_seconds=0,
+                    fallback=(applied is False),
                     feedback_applied=applied,
                     feedback_note=note_composite,
                 )
--- a/daemon/repositories/project_skill_file/repository.py
+++ b/daemon/repositories/project_skill_file/repository.py
@@ -398,6 +398,8 @@
             if row is None:
                 return None
             row.feedback_applied = feedback_applied
+            if feedback_applied is True:
+                row.applied = True
             if feedback_note is not None:
                 row.feedback_note = feedback_note
             session.add(row)
```

Verification transcript (2026-12-02):

```
$ git apply --check /tmp/s5_patch/s5_prepare_only.patch      # in the worktree
rc=0
$ git archive HEAD | tar -x -C /tmp/s5_scratch && cd /tmp/s5_scratch && git apply …  # PATCH APPLIED
$ python -m py_compile <the five files>                        # COMPILE OK
$ python -m pytest /tmp/s5_repro_patched/test_s5_defects.py -q  # 6 passed in 3.49s
```
