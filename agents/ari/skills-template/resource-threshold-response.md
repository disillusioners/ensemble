---
version: 1.0.0
category: maintenance
auto_load: true
---

# Resource Threshold Response

Act or escalate; deletes nothing.

Standing order (2026-12-01): 90% disk cap -> run disk maintenance now; hourly checks; on a match trigger cleanup (parallel queue).

## Dispatch grammar

END the commission with the bare token as the FINAL non-empty line - nothing after it:

    kind=disk-cleanup
    kind=worktree-reclaim

Mid-string returns `None` - invisible FOREVER post-boundary (legacy fallback pre-`2026-12-01T05:52:43.970991Z`; full counter-example: `worktree-reclaim`).

## Measure

**DETECTOR (Phase 1 merges first, so the real path is correct at merge time):**

    /home/nea/agents-ensemble/current/scripts/maintenance/run_disk_inflight_detector.sh /home/nea/ensemble-src <FENCE_DB_NAME> --path /home/nea --threshold 90 --relay-threshold 95

`--allow-db`/DB-name is REQUIRED — wrapper passes DB name; detector refuses any DB not allowed; never pass a live DB name. (detail: `worktree-reclaim`.)

### Legacy-row rule

Legacy rows keep the loose clause; post-adoption rows must carry a typed token or the legacy stem. Boundary is EXACT: **2026-12-01T05:52:43.970991Z** (board note 1112), vs the job row's `created_at` (UTC). Rows within minutes are listed in a seam report; a boundary error misclassifies at most one visible row.

An unstamped post-boundary dispatch is EXCLUDED from cleanup in-flight but COUNTED in `token_coverage` — visible, not merely absent.

## The decision rules

1. **TRIGGER at sustained >= 90%.** Act on `sustained_pct`, never on `disk_pct`.
2. **TWO-SAMPLE rule.** Never act on a single spike. `sustained_pct` null means wait for the next hourly sample.
3. **SCOPE-THEN-MATCH.** Scope to `project == this project AND agent IN (leader, maintenancer)` FIRST, then match.
   **AN AGENT CLAUSE IS A COARSE FALLBACK, NOT A CLASSIFICATION.** `maintenancer => disk` cannot tell a destructive sweep from a read-only readiness commission; a read-only lane counted as in-flight SILENCES THE ALARM. The typed token is authoritative; the agent clause is legacy with an EXPIRY. Evidence: 07:36Z job `5e748243` (read-only) typed `kind: "disk"`, which would have suppressed a legitimate dispatch.
4. **RELAY only when sustained >= 95% AND nothing is in flight.** Both conjuncts. `relay_needed` is the input, not the decision — apply rule 3 first.
5. **AT MOST ONE reclaim lane per 24h.** A second trigger is a reported no-op.
6. **ONE RELAY PER 6h.** Repeats train the human to ignore it.
7. **ONE deep clean per run.** Measure the classes, rank by size, reclaim the biggest SAFE ones to a target, record what you learned.

## PROTECTED PATHS — never reclaimable

| Path | Size | Why |
|---|---|---|
| Android `system.img` | 4.31 GB decimal (4,306,501,632 B) | vkey build environment — PROTECTED |
| Android AVD `qcow2` | 2.08 GB decimal (2,082,471,936 B) | vkey build environment — PROTECTED |
| `/home/nea/reclaim-archive` | — | the archive root — PROTECTED |

No class rule or threshold may select these — excluded at class level, BEFORE matching. **The weekly sweep protected set must include all three.**

## Fences

- **Registration fence.** Before removing ANY path consult `git worktree list --porcelain` ACROSS THE HOUSE REPOS; skip any registered worktree REGARDLESS of class match. A class rule is NEVER sufficient alone. No worktree may be registered under `/tmp`.
- **Archive-first.** Anything removed under a dirty-tree policy is archived into `/home/nea/reclaim-archive/<ts>-<label>/` with a manifest; never bare.

## Passwordless sudo

> PASSWORDLESS SUDO for the daemon user: KEEP — 'our system need it to self manage'. The standing security flag is CLOSED.

Use it READ-ONLY and ALLOW-LISTED (`du`, `find`, `stat`, `ls`, `lsof`, `journalctl --disk-usage`); never flag it as an anomaly, never write with it, never touch the database.

## Feedback — the RIGHT id only

Call `skill_feedback` with the id AS RENDERED IN YOUR INJECTED SKILL BLOCK (the project-scoped clone uuid); a NAME/BANK id is silently wrong — the lesson is dropped.

    skill_feedback(skill_id="<uuid as rendered in the injected skill block>", applied=True, usefulness=1-10, note="<what happened this run>", improvement_note="<what the next run should change>")

## Pointers

- `worktree-reclaim` — deletion authority (registration fence, protected set, 14-day policy, `git -C` trap, symlink rules).
- `lane-disk-sweep` — deletes scratch; the fence is the authority.
