# Research Findings — PROMPT-EDIT + PIN-CEREMONY + GUIDELINE-CONVENTION map (ari room)

Worktree: /home/nea/ensemble-src-wt-ari-room-working-tags @ base 855d94cf75c7e21b8a8fac23e66e4d27f03ba09d.
All file:line anchors read directly from THIS worktree. No source edits made.

Method note (sha equality): no shell available in this lane, so byte-level sha256 was not executed.
Equality/mismatch of seal pins vs current bytes is PROVEN via the committed manifest
`agents/.prompt-artifacts.sha256` — the generator (scripts/protection/generate_prompt_artifact_baseline.py)
writes that file from the real tree bytes (docstring :19-27), and the byte-match gate
(test_anomaly_report_duty_prompts.py:571-595) is a designed-green invariant at base. Therefore:
manifest digest == real bytes digest, and seal == manifest ⇒ seal == bytes.

---

## 1. Verified anchors table

| # | Claim | File:line | Verdict |
|---|-------|-----------|---------|
| 1 | SEALED_SHA_BASELINES at ~:1425, 35 rows | tests/test_chart_image_delivery_e2e.py:1425 (dict opens; rows :1427-:1592; close `}` :1593) | CONFIRMED — exactly 35 rows (independently counted; duty_prompts :504 pins 35) |
| 2 | ari workflow.md seal row ~:1454 | tests/test_chart_image_delivery_e2e.py:1454 — `"agents/ari/workflow.md": "a0f5a382f6683c921e059ebde791363847ab824a20b2795ce5dd33b18f3a542b"` | CONFIRMED; re-pin note in comment :1445-1453 (prior 468f4f1c…, 2026-11-06 ari-pm-terminology-residual) |
| 3 | ari rule.md seal row ~:1506 | tests/test_chart_image_delivery_e2e.py:1506 — `"agents/ari/rule.md": "0a26133766e1d2208ba980a4eb7027ca106b06d22420baa91409803fdf0c509d"` | CONFIRMED; comment :1505 (prior e96f2d25…, 2026-11-14 fleet-surgery exception) |
| 4 | workflow.md current sha matches seal | manifest agents/.prompt-artifacts.sha256:33 = a0f5a382… == seal :1454 | MATCH (GREEN) — proven transitively via manifest==bytes (see method note) |
| 5 | rule.md current sha matches seal | manifest :30 = 0a261337… == seal :1506 | MATCH (GREEN) — same proof |
| 6 | tools_note.md NOT sealed | seal map rows :1427-1592 — NO `agents/ari/tools_note.md` row | CONFIRMED (baseline-only: manifest :32 pins it) |
| 7 | soul.md NOT sealed | seal map — NO `agents/ari/soul.md` row | CONFIRMED (baseline-only: manifest :31) |
| 8 | Consumer: e2e tripwire ~:1596/1613 | tests/test_chart_image_delivery_e2e.py:1596 class `TestPhaseDDoesNotModifySealedArtifacts`; test :1613 `test_phase_d_does_not_modify_sealed_artifacts` | CONFIRMED — sha256-hashes every sealed rel_path on the worktree; mismatch ⇒ pytest.fail listing baseline vs current (:1623-1645). On re-pin: update the row value in the same commit |
| 9 | Consumer: grant_pins _seal_map ~:199 + zero-stale ~:460 | tests/unit/test_anomaly_report_grant_pins.py:199 `_seal_map()` (AST-read of the dict, never imports the e2e module); :460 `test_the_seal_map_is_zero_stale` (hashes every row vs real bytes, HARD RED); :477 `test_the_grant_seal_row_moved` (charter/meta.json must differ from base e1034e1d… :180) | CONFIRMED — on ari re-pin: :460 goes green again when the row value matches new bytes; :477 unaffected |
| 10 | Consumer: duty_prompts ~:283 / :504/511/529/539 | tests/unit/test_anomaly_report_duty_prompts.py — `_seal_map()` :284 (AST reader); :504 seal map has exactly 35 rows; :511 every sealed row matches real bytes (0 stale); :529 repinned rows MOVED vs SEAL_REPINNED_BASE_VALUES; :539 untouched rows keep base VERBATIM (anti-blanket re-stamp); :550 repinned+untouched+charter/meta.json partition the map | CONFIRMED — ari rows are in SEAL_REPINNED_BASE_VALUES (:152 rule base 7b056aed…, :153 workflow base 26f68f44…) so a legitimate re-pin keeps :529 green and :539 does not cover ari rows |
| 11 | SEAL_REPINNED_BASE_VALUES :152-153 | test_anomaly_report_duty_prompts.py:152-153 | CONFIRMED verbatim |
| 12 | EXPECTED 217 :218 | test_anomaly_report_duty_prompts.py:217-218 — `BASELINE_FILE` :217, `BASELINE_EXPECTED_ENTRIES = 217` :218 | CONFIRMED — "PIN = GENERATOR OUTPUT COUNT" :216; a NEW versioned artifact is a silent-appearance RED |
| 13 | rule.md tail `## Reporting Anomalies` BYTE-PINNED :362-462 | duty DUTY_HEADER :63 = `"## Reporting Anomalies"`; DUTY_BLOCK constant :65-74; byte-identity class :361-395 (endswith DUTY_BLOCK :365, exactly-one header :369, last top-level section :374-385, block sha pinned da18f1f9… :387-395); forbidden-token legs :445-460 | CONFIRMED — rule.md :323-327 IS the byte-identical duty block (verified character-for-character against the constant); it is ari's LAST section; must never be touched or moved |
| 14 | aegis 217-row pin :2620 | tests/unit/agents/test_aegis_security_family.py — BASELINE_PATH :87; "exactly 217 rows" comment :2611-2619; EXPECTED_BASELINE_ROWS = 217 :2620; generator --check exit-0 expectation :2626 | CONFIRMED (note: file is tests/unit/agents/, not tests/unit/) |
| 15 | Manifest 217 rows, ari rows :30-33, format | agents/.prompt-artifacts.sha256 — 217 lines; :30 ari/rule.md 0a261337…; :31 ari/soul.md; :32 ari/tools_note.md; :33 ari/workflow.md a0f5a382…; format `<sha256>␣␣agents/<dir>/<file>` (two spaces, sha256sum -c compatible, sorted, no comments — generator docstring :26-27) | CONFIRMED |
| 16 | Generator: bare = regenerate; --tree/--check/--baseline; NO --generate | scripts/protection/generate_prompt_artifact_baseline.py — usage :18-25 (bare regenerates; `--check --tree <dir>` verifies; exit 0 = clean-or-absent / 1 = drift); args :73-99 (--tree, --check, --baseline override; NO --generate flag) | CONFIRMED |
| 17 | stage.sh drift leg ~:1303-1304 non-blocking | scripts/upgrade/stage.sh:1293-1319 — "NON-BLOCKING BY DESIGN (allow-stale policy…) drift is VISIBLE at stage — logged + journaled — and NEVER gates staging"; `prompt_artifact_drift_leg()` :1304 | CONFIRMED |
| 18 | workflow.md H2 map | agents/ari/workflow.md (520 lines) — `## Commission Open & Close — the Project Ledger Habit` :282; `## Session Open & Close — the Board Habit` :312 (runs :312-372); `---` :374; `## [JOB_EVENT] Notification Parsing` :376 | CONFIRMED (caller's "next H2 :376" exact) |
| 19 | rule.md section anchors | agents/ari/rule.md (327 lines) — `# Rules` :1; `## Must` :3; `## Must Not` :268; `## Core Principles` :312; `## Reporting Anomalies` :323 (tail :323-327 = byte-pinned duty block) | CONFIRMED all four |
| 20 | tools_note 1081 lines; Notify-User ~:822-864; Guidelines ~:989 | agents/ari/tools_note.md (1081 lines) — `## Notify-User` :822 (ends :861, `---` :863, next `##` :865); `## Guidelines` :989-997; `## Nest-Ops Fleet Surfaces` :1000 (### Reads :1008 / ### Acts :1021 / ### Guardrails :1036); `## Operating Knowledge — My Capture Duty (POK)` :1052 to EOF :1081 | CONFIRMED |
| 21 | Room tools already in tools_note? | grep `room|Room` over agents/ari/tools_note.md | ZERO hits — room tools NOT documented; no naming collision |
| 22 | consumers' re-pin behavior | see rows 8-10 | all three consumers re-read the SAME dict — ONE re-pin (edit row value at :1454/:1506) satisfies all three |
| 23 | sonic_agent_defs_checks.py :335/336 (+ --check) | NOT RE-LOCATED in this worktree (search bounded; file-count cap). Corroborated by the verified pin-fan-out exploration @ the same base 855d94c: "sonic checks A8 (incl. --check at :1611)… row-count pins 217 live at aegis :2620, sonic :332, duty :218" | UNVERIFIED-IN-PLACE (caller + experience-file corroborated) |
| 24 | sonic A9 fence base-red | pin-fan-out experience @ 855d94c: "Sonic A9 fence judges agents/ delta vs 3f45cd6dd and is base-red (45 residual paths) on any later branch" | UNVERIFIED-IN-PLACE (same corroboration) — treat as caller-asserted |
| 25 | README index convention | docs/guidelines/README.md — seed set = 3-column table :147-153 (File / Feature / Ships as); LATER additions = PROSE PARAGRAPH :155; lifecycle §4 :113-145; template/one-file-per-feature :100-107 | CONFIRMED |
| 26 | README misses wedge-notice-kill-switch | dir listing docs/guidelines/ has guideline-wedge-notice-kill-switch.md; README :147-155 lists only 6 slugs (3 seed + 3 prose) | CONFIRMED (pre-existing gap — note only, do not fix in this lane) |

---

## 2. Exact planned edit sites

### A1. agents/ari/workflow.md — "Ari Room" section
- **Insert between line :372** (last text line of `### Patrol loop`: "is the maintenancer's.") **and the `---` separator at :374** that precedes `## [JOB_EVENT] Notification Parsing` :376. I.e. new content lands after :372/:373(blank), and the section closes with the existing `---` :374 untouched, so `## [JOB_EVENT]` stays the next H2.
- Established pattern to follow: H2 titles of the form `## Name — tagline` (:282, :312), sections separated by `---` horizontal rules (:281, :374), H3 subsections inside a section (:319, :331, :344, :350, :359), first-person voice throughout ("My sessions are bookended…", "I do not perform the surgery myself…").
- Cross-reference form (writing-guide §3 v2, docs/agent-prompt-writing-guide.md:91-108): same-agent refs are `See <Section Name>` (workflow already uses `See Notify-User` :356/:368, `See Self-Alarm` :346, `See Board — Durable Cross-Instance Work Items` :314). NEVER a filename/path token — the `.md` closure grep (:106-108) must resolve to zero new hits.

### A2. agents/ari/rule.md — Must one-liner + Never-instance-tools reconciliation
- **Must insertion point**: inside `## Must` (:3), append a new `### <title>` subsection after the PM-interface paragraph ends at :264 and BEFORE the `---` at :266 (which precedes `## Must Not` :268). Shape reference: `### Chart Delivery on Chat Sources` :5-7 (H3 title + one bullet). Style: hard constraint, one bullet, no system internals.
- **Reconciliation target**: `### ❌ Never Use \`instance\` Tools` :292-308. Current bytes, quoted in full:

```
### ❌ Never Use `instance` Tools

I delegate via `job_*`, not `instance_*`. I do not spawn instances directly.

- **No `spawn_instance`** — Leader handles its own spawning
- **No direct instance messages** — I respond via `job_continue` when needed
  (job-system mediated)
- **No warm-start spawning either** — snapshot-based hot-starts
  (the `snapshot_id`-gated path of `spawn_instance`) happen at the
  agent level (warm-start targets today: tester, developer[v2];
  each version resolves to its own snapshot space — vsss),
  not in my job-routed flow; my jobs run cold by design.

**Exception (since 2026-11-14):** the audited fleet-surgery lane — finding
and stopping wedged/zombie instances anywhere in the fleet — is directly
mine. Spawning and messaging stay delegated; I still never spawn instances
or send direct instance messages.
```
- The plan must make "a ROOM post is not instance messaging" true in wording: either extend the exception sentence (as the 2026-11-14 fleet-surgery grant did, :305-308) or word the room rule so no reader can parse a room post as a direct instance message. Both edits move the rule.md sha — covered by ONE re-pin of :1506 — but must keep: exactly ONE case-insensitive "plane" (the backing note :261-264 is the one), and the duty tail :323-327 byte-identical, LAST, blank-line-separated.
- Note: rule.md :255-264 contains the sanctioned `Plane` backing note — do not reword it.

### A3. agents/ari/tools_note.md — room tools section
- **Append at EOF** (after :1081, end of the POK section). tools_note.md has NO byte-pinned tail and is NOT sealed; it is baseline-only (manifest :32).
- Format references (verified shapes):
  - `## Notify-User` :822-861 — intro paragraph naming the tool + its ONE-job framing; bolded operational paragraphs ("**When to speak and when to stay silent.**" :831, "**The bounds (enforced against the audit ledger, not by good intentions).**" :846, "**What is audited.**" :853, "**When there is no legal target.**" :858); one `raw` code-block signature example :842-844.
  - `## Nest-Ops Fleet Surfaces` :1000-1049 — `### Reads` :1008 / `### Acts` :1021 with bolded backticked tool names + one-line roles ("**`instance_list`** — the fleet census…"); `### Guardrails` :1036-1049 with refusal-codes-are-policy wording.
  - `## Guidelines` :989-997 — the tool-reference cross-ref style pointing at docs/guidelines/TEMPLATE.md :995.
- Tool naming: the tool NAME (e.g. `room_post`) is allowed and expected; PATH tokens are forbidden (writing-guide §1 :15-27; duty FORBIDDEN_TOKENS :122-135; instance_ops FORBIDDEN_TOKENS :26-37).
- Existing tool-name convention: lowercase snake_case tool names, backticked; sections grouped by surface with a "Which Tool to Use" H3 when a family has 2+ tools (:11, :397, :478).

---

## 3. PIN MATRIX — every test that goes red on an ari workflow/rule/tools_note edit

| Test (file:line) | What it pins | Action on the room edit |
|---|---|---|
| tests/test_chart_image_delivery_e2e.py:1613 (class :1596; map :1425) | 35 seal rows = real bytes, incl. ari workflow :1454 + ari rule :1506 | RE-PIN both ari rows to the new content-sha256, in the SAME commit, with prior-value + adjudication comment (house style :1445-1453, :1505). Do NOT touch the other 33 rows |
| tests/unit/test_anomaly_report_grant_pins.py:460 (map via :199) | zero-stale over the same map; :477 charter/meta.json still moved from base e1034e1d… | Satisfied by the same re-pin; never re-pin the grant row back |
| tests/unit/test_anomaly_report_duty_prompts.py:504 | seal map membership = exactly 35 rows | Add NO new seal rows (tools_note stays unsealed) |
| test_anomaly_report_duty_prompts.py:511 | 0 stale | Satisfied by the re-pin |
| test_anomaly_report_duty_prompts.py:529 (:152-153) | ari rows MOVED vs base values (7b056aed… / 26f68f44…) | Re-pin keeps this green (new ≠ base). A re-pin to the SAME value = cosmetic = RED |
| test_anomaly_report_duty_prompts.py:539 | untouched rows keep base VERBATIM (anti-blanket) | Regenerating the manifest is fine; re-STAMPING unrelated seal rows is RED |
| test_anomaly_report_duty_prompts.py:550 | repinned+untouched+grant partition the map | No membership change |
| test_anomaly_report_duty_prompts.py:571 + :218 | manifest = 217 rows AND every row matches real bytes | Run `python3 scripts/protection/generate_prompt_artifact_baseline.py` (bare = regenerate) in the SAME commit; row count MUST stay 217 |
| test_anomaly_report_duty_prompts.py:597 | baseline covers every duty file | Automatic after regeneration |
| test_anomaly_report_duty_prompts.py:362-395 (+ :63-74, :387-395) | rule.md ends with the byte-identical duty block, LAST, one header, block-sha da18f1f9… | DO NOT touch rule.md :323-327; keep blank line before it |
| test_anomaly_report_duty_prompts.py:445/:452 (:122-135 tokens) | duty block carries no forbidden token | No duty-block edits at all |
| test_anomaly_report_duty_prompts.py:324-345 | duty walk = 55 = 53 walk + 2 specials; v2 pairs byte-identical | No agent dirs added/removed; ari has no [v2] mirror |
| tests/unit/agents/test_aegis_security_family.py:2620 (:87, :2626) | baseline file exists + exactly 217 rows + generator --check exit 0 | Same manifest regeneration satisfies it |
| tests/unit/test_frontend_lane_agents_fence.py:168 | generator `--check --tree .` on the REAL tree, HARD RED on drift (OK token required :188) | Manifest regeneration in the same change-set is MANDATORY (byte edits without it = RED here first) |
| tests/unit/tools/test_mission_watch_prompts.py:115-118 | "wait on MISSIONS, not receipts" present in ari rule.md, tools_note.md, workflow.md | CONTENT pin — do not delete/reword those sentences |
| test_mission_watch_prompts.py:216-218 | "SNAPSHOT, not an error" in skill + ari rule.md + tools_note.md | CONTENT pin — preserve |
| test_mission_watch_prompts.py:223 | "watch_mission" present in the four ari files | CONTENT pin — preserve |
| tests/unit/test_instance_ops_prompt_layer.py:65 (+ :26-37, :42-45) | ari/workflow.md forbidden-token hits ≤ 5 (pre-existing `agent_id=` spawn examples) AND every hit is an `agent_id=` line | New room section must add ZERO hits: no `agent_id=`, `meta.json`, `tools.allow/deny`, `daemon/`, `_tool_registry`, `skill-set.yaml`, `seed_all`, `innate_skills`, `default_agent_versions` |
| test_instance_ops_prompt_layer.py:81 | the nest-ops patrol section is zero-hit | Same discipline for the new section |
| tests/unit/test_ari_agent.py:360-376 | rule.md contains 'TrueAuto' + 'triage' | CONTENT pin — preserve |
| test_ari_agent.py:380-401 | workflow.md defines Mode 1 + Mode 2 + job_create delegation | CONTENT pin — preserve |
| tests/test_chart_image_delivery_audit.py:471-481 (:46) | "Chat Delivery" prose exists in one of ari rule/soul/tools_note/workflow | CONTENT pin — preserve (currently satisfied; don't remove) |
| test_chart_image_delivery_audit.py:559-562 | ari/workflow.md carries pre-warm/deploy-step language + install-mermaid-cli skill reference | CONTENT pin — preserve |
| tests/unit/test_persona_neutrality.py:80-87 | lore-token sweep over daemon/, tests/, docs/guidelines/, scripts/, agents/, CHANGELOG.md | New workflow/rule/tools_note text AND the new docs/guidelines/guideline-ari-room.md are ALL scanned — no Empress/Emperor/Empyrea lore tokens; ALLOWED is file+token keyed (:93-101: ari/tools_note.md only for the actor-claim CONTRACT lines) |
| tests/unit/test_ari_pm_terminology_pins.py:89-91, :285-297 | whole-file gate: rule.md exactly 1 case-insensitive 'plane' (the :261-264 backing note), workflow.md 0, soul.md 0; M1-M7 mutations | Room text must not add 'Plane' to rule.md, workflow.md, or soul.md; generic vocabulary only ("the plan", "PM interface") |
| stage.sh:1293-1319 | prompt-artifact drift leg — read-only, journaled, NON-BLOCKING | No action needed; drift will be visible at stage |

Re-pin classification: tests 1-12 (seal/baseline family) are RE-PIN-ONLY (mechanical: regenerate manifest + update 2 seal rows). Tests 13-24 (mission_watch needles, instance_ops cap, ari_agent, chart audit, persona neutrality, pm terminology) are CONTENT pins — the planned TEXT itself must respect them; no pin value changes.

---

## 4. Guideline doc plan inputs (docs/guidelines/guideline-ari-room.md)

- **TEMPLATE.md** (docs/guidelines/TEMPLATE.md, 90 lines): copy → rename `guideline-ari-room.md`; fill every section IN ORDER, "none" when empty, never delete a section. The 10 headings, in order: `## 1. Purpose & doctrine`, `## 2. States`, `## 3. EXACT enablement steps`, `## 4. The rules that bite`, `## 5. Verification & probe`, `## 6. Evidence discipline`, `## 7. Rollback`, `## 8. First real use`, `## 9. Status`, `## 10. Source-of-truth pointers`. Header fields: `**Status:** draft | reviewed | canonical`, `**Feature:**` one line (what shipped, which release(s)), `**Audience:**` operator / agent / both.
- **README index convention** (docs/guidelines/README.md): the SEED set is the 3-column table (:149-153) — do NOT add a table row. LATER additions are a PROSE PARAGRAPH (:155, "Later additions (not part of the original seed set): …") — append guideline-ari-room.md as a sentence/clause in that paragraph with its era + owning lane, matching the existing style ("…, and `guideline-air-gapped-audit-lane.md` (draft, 2026-11-30) — …").
- **Existing slugs (7 files in docs/guidelines/)**: guideline-air-gapped-audit-lane.md, guideline-live-views-passcode.md, guideline-memoir-reflection-lane.md, guideline-notify-user-bounds.md, guideline-pok-durable-vs-rolling-state.md, guideline-prompt-reload-compact-note.md, guideline-wedge-notice-kill-switch.md. NO room guideline exists. README lists only 6 — **guideline-wedge-notice-kill-switch.md is missing from the README index** (pre-existing gap; note only, not this lane's fix).
- **Nearest relative — guideline-notify-user-bounds.md** (49 lines): doctrine "the board is the ALWAYS surface; notify is the MAY voice" (§1 :7); kill-switch + typed refusals are contract (§2, §4); env-key table discipline (§3). guideline-ari-room.md should CROSS-REF this doctrine (room surface vs board vs notify) and NOT duplicate the bounds; same refusal-codes-are-policy tone; same §3 env-key copy-verbatim discipline for any room env keys.
- The guideline corpus is itself scanned by persona-neutrality (SCANNED_TREES :80-87 includes docs/guidelines/) — keep the guideline lore-token-free.

---

## 5. Base-red baseline (pre-existing reds — disclose, do NOT "fix" in this lane)

1. **agents/leader/rule.md seal row STALE — PROVEN**: seal tests/test_chart_image_delivery_e2e.py:1541 = 6a225b9f… but manifest agents/.prompt-artifacts.sha256:119 = 9ee75e1f… (= current bytes, generator-written). ⇒ zero-stale gates (:460, :511, :1613) are RED on this row at base. MUST NOT be re-pinned by the room lane (other lane's adjudicated row; re-pinning without its adjudication legalizes drift — anti-blanket principle :539-548).
2. **daemon/sources/registry.py (:1466, 6eb22336…), daemon/sources/adapters/discord/adapter.py (:1473, a9f3a711…), daemon/constants.py (:1488, 5ce5a419…) — caller-asserted stale at base.** NOT independently provable here: the 217-row manifest covers agents/** versioned artifacts only, so no daemon row exists to compare. Corroboration: caller's fact base + these rows' last adjudications (11-07/11-10/11-12) predating later merges. Verify at implementation time with one run: `pytest tests/unit/test_anomaly_report_grant_pins.py::TestTheSealMapAfterTheGrant -q` — the failure message enumerates expected-vs-actual per row.
3. **canary duty-block RED — documented in-code**: test_anomaly_report_duty_prompts.py:100-102 "KNOWN PRE-EXISTING RED at base: agents/canary/rule.md carries NO duty block (byte-identity test REDs; … remediation is activation-day)." Not caller-known; surfaced here.
4. **Sonic A9 changed-agents fence base-red** (agents/ delta vs 3f45cd6dd, 45 residual paths): caller-asserted + pin-fan-out experience @ same base; sonic_agent_defs_checks.py not re-located in this worktree (search cap). Any ari prompt edit rides an already-red fence — disclose in the lane report; do not re-pin the A9 base.
5. Note: seal rows for the ari files themselves are GREEN at base (rows 4-5 of the anchors table), so the room lane's re-pin moves rows that were previously consistent — the clean, sanctioned pattern (cf. maintenancer comment :1546-1549: "the manifest row and the seal row move TOGETHER, or the 0-stale gate is a HARD RED").

---

## 6. Risks

1. **Duty-tail byte-pin**: the highest-blast-radius anchor in rule.md. Any touch of :323-327 (or inserting above it without the blank-line separation, :374-385) reds THREE legs at once (byte-identity :362, placement :374, block-sha :387) plus seal+baseline (M-P5-5). All rule.md edits go ABOVE :266 or inside :292-308.
2. **'Plane' count gate**: rule.md must keep EXACTLY ONE case-insensitive occurrence (currently the :261-264 backing note; M1/M5 mutations enforce). A room rule that mentions the product by name reds the whole-file gate.
3. **Forbidden-token closure in workflow.md**: instance_ops pins hits ≤ 5 and every surviving hit must be an `agent_id=` line — a single `daemon/…` or `meta.json` mention in the room section reds it. Same tokens are forbidden by the writing-guide §1 and the `.md` closure grep (§3 :106-108).
4. **Manifest/roster count pins (217)**: if the room feature tempts a NEW versioned artifact under agents/ari/ (VERSIONED_PROMPT_ARTIFACTS = soul/rule/workflow/tools_note/tools/skill/memory/growth.md per the generator's single source), the baseline row count grows and reds :218, aegis :2620, sonic :332 (217 pin). Do NOT add a new versioned .md; room content goes into EXISTING files + docs/guidelines/ (not scanned by the baseline generator).
5. **Anti-blanket re-stamp (:539) + partition (:550)**: regenerate the manifest (expected — bytes moved), but re-stamping any UNRELATED seal row is a RED; likewise updating SEAL_REPINNED_BASE_VALUES/SEAL_UNTOUCHED_BASE_VALUES sets is out of scope.
6. **Content pins are silent**: mission_watch needles, TrueAuto/triage, Chat Delivery + pre-warm prose must survive verbatim-by-meaning; a room edit that reflows surrounding paragraphs can break needle greps (`wait on MISSIONS, not receipts` etc.).
7. **Base-red noise**: the 4 stale seal rows + canary duty + sonic A9 will show red in the lane's test runs. They must be enumerated as pre-existing in the lane report — never silently "fixed" by re-pinning rows this lane doesn't own.
8. **tools_note DB-override dead key (informational)**: prior verified exploration @ this base (prompt-pipeline experience) recorded that a tools_note DB override composes under key `tools_note` while compose reads `tools` — overrides are dead; the FILE content is what composes. The room docs land via the file; no action, but don't expect a DB override path to carry the wording.
9. **Running instances**: composed prompt is baked at spawn (prompt_reload is ari-only); doc rollout timing is a runtime concern, not a docs-lane blocker — noted for the plan only.
