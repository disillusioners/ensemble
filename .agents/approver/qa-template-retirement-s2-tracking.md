# Approver Tracking — qa-template-retirement-s2

Plan: Q&A template retirement — S2 | .agents/shared/planning/sonic-team/qa-more-detail-shell-default/S2-design.md (498 lines, uncommitted) + HANDOFF.md (commissioning context)
Slug: qa-template-retirement-s2
Mode: Plan Approval (1 sequential worker, plan-approval, cold context; no fan-in graph)
Tree: /home/nea/ensemble-src-wt-qa-template-retirement-s2 @ feature/qa-template-retirement-s2 (base origin/latest@fc54e7102 = v0.32.115)
Commissioning brief (front door): R1 token continuity (no mint / rotate only with proven rig / typed notice) · R2 host fallback (no black pages; link to same path on live_views.external_base_url; harness proof) · R3 lazy conversion at read time only · R4 idle-≥24h gate delays persisting, never rendering · gates i–iv mutation-proven · land on origin/latest only, no release/tag/stage, no live change · owed: PACKS.md row for test_shipped_live_views_mint_base.py, HANDOFF L15/42/50 drift annotation.

## Iteration 001 — 2026-12-21 — APPROVED (FINAL)

Worker: approve-worker-plan (0a1b1f49-4b5d-4b51-af88-e4c1fe116493), skill plan-approval (v1.2.0), FRESH instance, read-only against the named worktree only.
Worker verdict: APPROVE — 0 blocking, 7 non-blocking notes.
Evidence basis: HEAD/base verified (git rev-parse/status); ~80 file:line anchors independently re-derived via read-only bash (sed -n / grep -n / git show|log); requirement placement table R1–R4 + gates i–iv + constraints + both owed items checked; deletion-list completeness proven (every importer of render_interactive_page already in the die/rewrite table; _interactive_csp_value has exactly one production caller at routers/live_views.py:840); PACKS.md wildcard analysis confirmed (lv_unit at :5799 covers tests/unit/{routers,services,tools}/test_live_views_*.py + tests/unit/config/test_live_views_config.py — the mint-base file is outside it; its only other match is regression_unit_loose_s_z at :4700). Several plan citations were corrected by the worker (substance held — see Note 5).

### Blocking issues
none

### Notes carried (non-blocking — observations, not demands)
1. F1′ failure ⇒ guard-less stored bytes ⇒ residual black page on an origin whose entry.js 404s (D2.5 "any failure ⇒ fall back to F1 (stored bytes)"; a pre-S2 stored shell page has no boot guard). Not in D8's risk table. Suggested: state the bundle-availability check BEFORE F1′; when stored bytes lack the guard, fall to the F2 notice; or add the residual to D8.
2. D8 "mandatory checklist for one developer" (interface contract) omits the DB-side work: migration file, PG boot-ensure entry (manager.py:9631/:9887 pattern), three model fields, create_view(renderer=…) signature change, mark_lazy_converted / mark_lazy_pending, router seam rewrite, rotate classifier — all placed in D4/D6 but absent from the checklist table.
3. Serve-time extraction re-opens decisions.md:417 (option (b) previously rejected). The plan quotes the prior rationale, explains why the hash gate changes the risk class, routes the decision to the front door with an Emperor overrule path and a defined reduced scope (D8 Q1). Owned — flagged for the front door, not a gap.
4. Direct lane remains outside the guard (raw bytes, no nonce substitution ⇒ the guard's ORIGIN literal would be a SyntaxError there). Pre-existing; disclosed in D1.3/D2.5/D3.1/D6.6/D8 with operator note + release-note line. Keep the release-note line.
5. Cosmetic citation drift in the plan (substance correct in every case): qa-api.service.ts:40 → constants :38-39 / fetch options :151-152; app.component.ts:13-14 → the comment documenting the root-nonce read, not code; _fd_read call site :2828 → :2831; direct-lane raw response :4650-4658 → :4641-4648; publish return block :974-985 → :979-986.
6. Unverifiable under the fence: the live operator config.yaml external_base_url (HANDOFF:59/:100 say www.ensem.dev; S3/B-F1 says view.ensem.dev at :200-201). Design tolerates either — link renders iff ORIGIN set AND ≠ location.origin AND path is /views/public/. Release note should state the link conditionally ("iff the operator declared a non-self origin").
7. D7.3 legacyConversionLeg is claimed "desktop + mobile" but the browser harness is single-viewport; the R2 proof script (qa-app-host-fallback-proof.mjs) explicitly runs 1280×800 + 390×844. State which artifact carries the mobile leg.

### Taken on trust (worker-disclosed)
- Live population (11 rows: 8 template-era, 3 shell) and the live token↔hash verification (C4) — the plan's own open branch with per-view outcomes/fallbacks; S2 code unchanged either way.
- Measured bundle size / budget verdict (no build in a read-only lane; M8 posture: developer builds in-tree, reviewers in a temp copy).
- Whether Angular's builder preserves an authored nonce="__CSP_NONCE__" on a static inline script — failure mode anticipated with a named fallback; L2 structural pin catches duplicate/missing nonce either way.
- Next-release @angular/build autoCsp default flip (S2/F5) — forward-looking; the build-gate assertion goes RED before it ships.

### Approver aggregation
Single worker — nothing to dedup. All worker findings classified Notes by the worker; judgment band: no downgrade, no upgrade (upgrade not permitted), no new blocking introduced. Verdict = APPROVED (no blocking issues).
Fence disclosure: approver writes confined to .agents/approver/ (active.md pointer + this file; satellites pointer preserved byte-exact at active.md.displaced-20261221T0428Z-satellites). No source/config/data writes, no commits, no live access.
