# Approver Tracking — satellites

Plan: Satellites — kingdom-node start-time ensure (satellite-node processes started/managed by the ensemble main; first satellite-node = the public-views sidecar)
Artifact dir: .agents/shared/planning/satellites/ — plan.md (251 L / 44 KB) + decisions.md (204 L / 35 KB) + architecture-recommendation.md (209 L / 40 KB); deferred-design.md (986 L) fenced off.
Worktree: /home/nea/ensemble-src-wt-satellites-design @ feature/satellites-design
Commission type: DESIGN-ONLY (no code, no systemd changes, nothing live)

---

## Iteration 001 — 2026-12-19T~08:15Z — REJECTED

Mode: Plan Approval — 2 section-parallel workers, plan-approval each, FRESH cold-context instances; fan-in via todo_graph.
- w-design-core (8a71b82b-0992-49c2-a824-b47e61d45c7a) — plan.md — APPROVED, 0 blocking, 4 notes. (First turn ended on interim narration with no skill_feedback call and no report; revived once via continuation path, then called skill_feedback and delivered the formal report.)
- w-companion-consistency (14bb5df7-d709-4f77-a849-36137b22617c) — decisions.md + architecture-recommendation.md vs plan.md — REJECTED, 2 blocking, 12 notes.

### Aggregated verdict: REJECTED (2 blocking, both from w-companion-consistency; neither downgraded)

BLOCKING
1. [consistency / safety] Cutover sequence stated two mutually exclusive ways.
   - architecture-recommendation.md §1(e):16, §2(e):110–111, §3 O-1:129, §3 R12:141, §4:147: mask-first; step 1 `systemctl mask --now` + disable; unit-file removal deferred to step 4 (AFTER the promote).
   - plan.md §9:178–180, §10:195,:199, §13 Phase 2:229 + decisions.md D7:106–107: disable --now -> back up + remove unit file -> daemon-reload -> mask optional, only after removal. plan.md:179 states masking an existing unit file "fails loud — harmless but it stalls the operator".
   - decisions.md contradicts itself: D7:106 (disable-first) vs §4:184 ("cutover sequenced mask-first -> promote -> verify") and §4:188 ("must mask+stop in a window").
   - Step 2 named three ways: promote.sh (plan.md:180) vs restart.sh (decisions.md D7:107 and architect §2(e):112).
   - Required: ONE canonical, executable cutover order across all three docs (plan body + D7 form), with one named step-2 script and one mask-timing.

2. [consistency / correctness] decisions.md D5 step 3 (:79) records `holders = find_listener_holders(P, exclude_pid=self)`.
   - Real signature (daemon/services/port_holder.py:144): `find_listener_holders(proc_root="/proc", port=0, exclude_pid=None)`. The ledger's form binds the PORT to proc_root and leaves port=0 -> returns [] on every call.
   - plan.md §3 (:72) and architecture-recommendation.md §2(b) step 3 (:55) carry the correct `find_listener_holders("/proc", P, exclude_pid=self)`; decisions.md:199 itself calls the function "injectable proc_root" — ledger self-contradiction.
   - Consequence: the tri-state discriminator ("inodes present + holders empty => unresolvable occupant => REFUSE") fires on every occupied port; "terminate by port and start a new one" never executes. Fails closed + audited (no safety breach) but unimplementable as written.
   - Required: decisions.md:79 -> `find_listener_holders("/proc", P, exclude_pid=self)`.

NON-BLOCKING NOTES (merged/deduped from both workers)
- N1 Stale line anchors in architect (rev 2 @ 06:51 vs plan 07:49 / decisions 07:52): PD-3 cites plan.md:187 / decisions.md:112 (now "Window honesty (W4)"; rollback-ORDER text is at plan.md:189 / decisions.md:113); header line counts 248/203 vs actual 251/204; §9.1 (:206) flags a "@<self-env>" rationale no longer in decisions.md:42 / plan.md:99; §9.2 cites decisions.md:113 for an NC at :114.
- N2 decisions.md D2 lists physical-identity leg 3 and install-layout leg 4, but the physical leg is defined in terms of <self_root>/releases/<ver>; plan.md §6 (:160–164) and architect §2(c) (:79–83) order install-layout first. Body is right.
- N3 plan.md §6 leg 5 (:164) says only "Manifest row present"; decisions.md D2 leg 5 (:58) and architect §2(c) leg 5 (:83) require "row exists AND it is the armed one" (prose at plan.md:151 has it).
- N4 plan.md §4 "Double start" (:105) omits the best-effort `systemctl reset-failed` before start required by decisions.md D6 (:100) and architect §2(f) (:123, R4 -> upgrade_journal.py:6641-6660).
- N5 Phase-0 gates (plan.md §13 Phase 0 :227) lack PASS-iff predicates; exit criterion says "both rulings" while §14 lists five Emperor items. (worker A: appropriately flagged UNKNOWNs; worker B: give each a falsifiable PASS-iff line.)
- N6 Status label drift on C3: plan.md:8 records "C3 leader decision: v1 arms LIVE only" as folded, while plan.md:233, decisions.md:155, architect:181 list it pending for the Emperor.
- N7 MALLOC_ARENA_MAX=2 is in the views unit env but NOT in the wrapper's UNIT_OWNED_ENV_NAMES (scripts/systemd/ensemble-views:179–186); the manifest (plan.md:134–147) follows the wrapper, so the arena pin is dropped unless the shared .env carries it.
- N8 decisions.md D3 required-keys list (:63) omits `armed_deployments` though D3:64 and D2 leg 5 depend on it; plan.md §6 yaml (:151) and architect §2(d) (:99) carry it.
- N9 Probe false-negative (healthy-but-slow satellite > ~6 s classified NOT-LIVING, killed + replaced at every main start) is not in plan.md §10's consequence list.
- N10 NC numbering: plan.md §13 Phase 1 exit (:228) requires "NC1–NC13 green" then adds an unnumbered NC (first audit write on a fresh boot) required by decisions.md D8 (:119) and plan.md §8 (:172). Give it NC14.
- N11 _systemctl_guard.py anchor drift: plan.md:91 cites :2164–2169 + :502–507; decisions.md:95 cites :2167–2169; architect:75 cites :2160–2166 + :502–508. Pick one set (substance verified in code).
- N12 Per-environment port realized in v1 only as refusal-table data (deployments map); only the LIVE row is armed, so "dev should use another port" is modeled separation until C3 option (b) lands. plan.md §6 should say per-environment arming is deferred while per-environment port enforcement is live.
- N13 [worker A] plan.md §7 says the satellite audit table is created BEFORE the ensure task is scheduled, but the hook sits at api.py:1282 while the create_all pattern sits at :1644-1714 — make the ordering step explicit in §13 Phase 1.
- N14 [worker B, from Unverified Items] Phase-0 risk: systemd-run man page restricts --uid/--gid to privileged users, so the non-root User= mitigation may itself be refused; no alternative path is designed (fallback is start-refused + alarm). Complements N5.
- N15 guideline-live-views-standalone.md:62 says "18 names" while the wrapper has 19 (plan correctly says not edited here).

VERIFIED-IN-CODE (both workers, spot-checked against worktree): ~40 anchors incl. api.py:1282 / :8239-8262 / :3739-3742 / :3318-3321; __main__.py:1300-1303; port_holder.py:144,158-179,175-177,193-222,199-204,239-278; port_ownership.py:217-253; upgrade_tools.py:399-424,501-513,567-609,573-575; ensemble_config.py:676-680,694-699; standalone_public_app.py:169-217,691-730; views unit :14,:18,:30-31,:40,:78-153,:165; views wrapper :137-157,:178-186,:350-374,:433-437,:456-475; _systemctl_guard.py:202-209,212-217,502-507,2164-2169 (9850 present, satellite name absent); upgrade_journal.py:6920-6922,6930-6932; lib.sh:10055-10084,10577-10594,10940-11078,10979-11005,11066-11075,12439-12479,12704-12728; stop-ensemble.sh:11-25,35-42,53-59,483-530,745-763; restart.sh:527,582; stage.sh:36,1163-1204,1542-1609; boot_subprocess_sweep.py:31-40; linux_cgroup.py:113,134-138,934-945; config.py:6589-6599,718-719; standalone_mode.py:58-77; systemd-adoption.md:429-431; deployment.md:234-237; dev.sh:79-117,130,140; plane_workspace.py:547; api.py:1282 = await manager.initialize().

SCOPE FENCE CONFIRMED: deferred-design.md (986 L) is fenced in §11; only 4 references across the three in-scope docs (plan.md:6,:204; decisions.md:6,:148), all as preserved-design pointers; no deferred class appears as in-scope work; the ruled trade-off ("supervision only while the kingdom-node is up") is not re-argued and no local workaround is added (no Restart=, no monitoring loop, exit-75 retry ladder retired per E5).

NEXT: iteration 002 — re-submission must close the 2 blocking issues above; note drift only.

---

## Iteration 002 — 2026-12-19 — APPROVED (FINAL)

Resubmission: plan.md 252 L / 45 KB; decisions.md 204 L / 36 KB; architecture-recommendation.md 219 L / 46 KB (675 in-scope lines).
Mode: Plan Approval — 2 section-parallel workers, plan-approval each, FRESH cold-context instances (zero prior findings in prompts); fan-in via todo_graph.
- w2-design-core (0faca7dd-17ce-4103-8eb0-02f180f18e09) — plan.md — APPROVED, 0 blocking, 8 notes. skill_feedback called; report delivered as final message.
- w2-companion-consistency (438e35f1-4211-4398-aaa2-4b8b12e82c1b) — decisions.md + architecture-recommendation.md vs plan.md — APPROVED, 0 blocking, 8 notes. skill_feedback called; report delivered as final message.

### Aggregated verdict: APPROVED — 0 blocking issues from either worker; nothing upgraded, nothing introduced by the approver.

BOTH ITERATION-001 BLOCKERS CONFIRMED CLOSED INDEPENDENTLY BY FRESH WORKERS:
- Cutover: worker B — "The cutover sequence (disable-first -> promote -> verify, no mask, satellite-first rollback) correctly resolves the PartOf propagation hazard and the pre-existing supervision-census halt, with delivery ordering (scripts-pin self-advance) and auto-rollback handling specified." Worker A independently verified each cutover anchor (lib.sh:10940-11005,:11066-11075 DUAL_FIGHT pre-txn halt + exit 78; stage.sh:1163-1204 scripts-pin advance; restart.sh:527,:582 delegation; promote.sh:1015 auto-unit head -1).
- Kill-path call form: worker B — "Cross-document predicate strings and call forms (find_listener_holders keyword form, derive_metrics_port, the six health shapes, containment normalisation) match character-for-character where load-bearing." Worker A — "find_listener_holders (port_holder.py:144) takes proc_root+exclude_pid as the plan's NC requires; degrade-to-[] at :175-177; EACCES swallow :199-204; listener_inodes_for_port genuinely absent (PROPOSED is honest)."

REQUIREMENT SATISFACTION (worker A's table, all verified in worktree at base f77f3bec8 == worktree HEAD):
- Start-time only: api.py:1282 = await manager.initialize(); create-task-on-app.state + cancel pattern (:1408, :3739-3742); readyz cached composite (:8239-8262).
- Liveness via HTTP: six shapes verbatim at standalone_public_app.py:169-217; resolve_health :691-730 precedence + codes match; /views/livez :147.
- Terminate by port: port_holder.py:144 signature; degrade-to-[]; EACCES swallow; attribution walk-to-launcher.sh :239-278; resolve_self_install_dir BY ENV NAME (port_ownership.py:217-246).
- Start new: transient-service precedent (upgrade_journal.py:64-75; --scope rejected :6583-6592; v0.18.0 live-proven :6594-6613); system-bus ROOT default :6920-6922; uid/gid pin only under _layer1_service_shape() :6930-6932 (C2 load-bearing).
- Survival: boot_subprocess_sweep.py:31-40 exact cgroup equality; RAM-guard selects only ensemble-exec-* (linux_cgroup.py:113,:934-945); stop tiers verified (stop-ensemble.sh:11-25,:35-42, _classify :483-530, lib.sh:10055-10084).
- Per-environment port: deployments map + strict parse; dev.sh:140 PORT=8079, :130 DATA_DIR; deployment.md:234-237; metrics refusal leg (metrics_listener.py:79,:97-118; api.py:3318-3321).
- Manifest replaces env lines: wrapper 19 ALLOWED_ENV_NAMES (:137-157), 6 UNIT_OWNED (:178-185), precedence unit > .env (:271-272,:295-309), F-1 refusal (:350-374); pins unit :46,:48-60.
- Unit retirement: PartOf :14, WantedBy :165, Restart=on-failure :30-31, TimeoutStopSec=90 :40.
- Deferred fences: §11 lists all five + more; no Restart=, no loop, no verbs; deferred-design.md self-declares "NOT FOR THIS CHANGE".

NON-BLOCKING NOTES CARRIED (16, merged/deduped; none blocks the build)
- [A1] plan.md §3 cites `lsof -ti:<port>` at stop-ensemble.sh:745-763 as a "portable fallback" — that range is _unit_stopped() where lsof is a port-FREE poll, not a kill precedent; the header (:11-25) says it never selects by port. Keep §3's closing rule (kills are by pid from listener rows) authoritative; re-word the cite.
- [A2] §4/§15 systemd-adoption cite: @-legal family regex is at docs/runbooks/systemd-adoption.md:435 (charset :444-445), not :429-431 (action-id list).
- [A3] §15 anchor-index typo: `daemon/tools/upgrade_tools.py:2314-2350`;, `` `:10055-10084` `` — stray fragment separating later lib.sh ranges from their scripts/upgrade/ prefix.
- [A4] §6 value duplication: live bind host/port exist in the deployments row AND env_unit_owned (conscious deferral, option (b)); add one runbook line that a bind change touches both when the E11 port column lands.
- [A5] §3(i) refuse predicate bounds MY port to 1024..65535 + deny-list but not the ephemeral band 32768–60999; optional hardening.
- [A6] §9 cutover window = public-surface downtime; runbook should say "views down for the window" explicitly (covered by W4).
- [A7] W8 dangerous class wider than stated — e.g. a live-row port typo landing on a dev main; the recommended default's containment pre-check refuses exactly this. Name the example when the Emperor decision is presented.
- [A8] C2 cannot reuse the existing executor branch as-is — on the live host (pre-Layer-1, User=nea) upgrade_journal.py:6930's --uid/--gid pin does not fire; satellite path needs its own pin + the Phase-0 User=self proof (already mandated).
- [B1] NC13 tolerance `±N s` unspecified — pin N (suggest deriving from the Emperor-set 120 s boot SLO) so the gate is falsifiable; the blackhole-listener clause is falsifiable as written.
- [B2] LIVING branch has no attribution check — a foreign/masquerading satellite answering with our six shapes on our port would keep ours from ever starting; name it or add attribution on that branch.
- [B3] NC11–NC13 labelled "proposed" in arch §6 but treated as finalized in plan.md §13 and decisions.md §3 — reconcile the label.
- [B4] NC1–NC9 provenance wording (plan §1 line 5) understates that arch §6 already carries NC10–NC14.
- [B5] Memoised identity vs per-call env re-read (decisions.md D2): identity memoised at lifespan start, _self_env_marker() re-reads os.environ per call; state the caveat for a future second invocation.
- [B6] Audit-table pre-initialize ordering (decisions.md D8 / plan §7 / NC14) is a build-time ordering task gated by NC14 — verify registration lands before the task is scheduled.
- [B7] Phase-0 "per-directive sandbox acceptance" (arch §7 / decisions.md §3) needs a per-directive pass/fail matrix.
- [B8] Port-not-listening occupant: inode parse targets LISTEN rows only; a non-LISTEN holder yields "inodes empty => skip kill => start => EADDRINUSE => started:lost-race" — loud and audited, worth naming as a residual.

UNVERIFIED (design-only/external, correctly carried as Phase-0 UNKNOWNs): non-root User=self via StartTransientUnit on systemd 255 (fallback start-refused:<reason> + D8 alarm); polkit StartTransientUnit coverage; per-directive sandbox acceptance; SIGTERM teardown duration; pid-scoped stop-tier carve-out feasibility; live-host state claims (satellite argv/cgroup, unit mtime vs promote commit, no listeners on 9851/9852).
DIVERGENCE RECORDED (does not affect the verdict): worker A verified that stage.sh:1542-1609 DOES stage the SELF_ENV marker; worker B listed the same range as UNVERIFIED. The plan's audit records explicit/derived either way.

APPROVAL SCOPE: design only — no code, no systemd changes, nothing live. The 16 notes are observations, not demands.
