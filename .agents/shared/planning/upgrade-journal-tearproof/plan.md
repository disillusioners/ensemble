# Phase A — Upgrade-journal tear-proof + torn-journal-tolerant rollback

- Worktree: `/home/nea/ensemble-src-wt-journal-tearproof` · branch `feature/upgrade-journal-tearproof` @ `5e48123c7` (**the code is FINAL**; base `2a734280b` = `origin/latest`)
- Scope: **Phase A only (D1–D5).** No Phase B content of any kind.
- Status: **PLAN v4.11 (markdown only; THE REVIEW ROUND RECORDED — the code is FINAL at `5e48123c7`)** — **the INDEPENDENT RE-REVIEW of the fix rounds returned APPROVE-WITH-NOTES: N-1 and N-3 are FIXED, W-9 is PULLED FORWARD and FIXED, W-7 is PINNED, N-2 carries an EXPLICIT WAIVER (the SC3 red is OURS), W-14 is CONSTRAINT-BOUND (not optional), and W-2 is a SCOPED cross-family divergence carrying the reviewer's four conditions; the re-tidy's remaining nits are recorded as DEFERRED (§8.3); the degraded arm's residual COST is documented for operators (§8.2 A9 + `docs/runbooks/upgrade-drills.md` §B); the lane's FINAL STATE is recorded (§9.1c — the MEASURED chain, the final pin inventory, the 3 pre-existing census failures, the implementer's flagged items resolved).** **v4.10 = RECONCILED WITH THE FIX ROUNDS (the code was frozen at `c368bc1d8`) — the INDEPENDENT CODE REVIEW returned NEEDS-REVISION and the QUALITY PASS returned CHANGES-REQUESTED; the fix rounds then landed as 18 commits on top of the merge `7d8161262` (measured by `git log 7d8161262..c368bc1d8`; the commission groups them as "thirteen"), and this pass reconciles the plan's BODY with the code as it NOW stands — the lane's own doctrine: a plan whose body disagrees with its ledger is itself a defect, and v4.9a's lesson was *"a corrected table with an uncorrected narrative"*.** Amendments: **D5-2 RE-SCOPED** — with a torn journal and a **BOOTABLE** daemon the closer **RESOLVES** the correct target from the sidecar and **RECORDS** the out-of-band rollback request (`closure{requested:"rollback", resolved_target}`); **NO executor lands it in this slice** (the daemon never repoints — the landing is **slice 2c**); **RESIDUAL 3 EXTENDED** to the bootable torn-journal case; **the fixed behaviours are described** (the rotation archive's uniquified + exclusively-claimed name, the contiguous keep set, the audit-row reservation in the entry ceiling, the validate-before-archive order; the shell publisher's `null`; the three-engine quarantine contract; the rc-3 cause token; the archive-facts grammar + its reference oracle; `LC_ALL=C`; the promote-shell guard; the dirty-surface guard; the `journal_read` census invariant); **the lane's pin inventory is recorded** (§5.3-1); **the fix-round chain is recorded** (§9.1b); **PART 2 — the DEFERRED LEDGER is recorded** (§8.1: items A–K, every open item with its disposition — W-2 scoped, the reviewer's optionals, the anchoring class, the TAB quirk, the SC3 red, the pre-existing reds, the drill gaps, the open §5.4 extension, the tester-owned PACKS letters, the addressed nits N27–N41; plus the ONE-CELL correction in `promote-db-preflight-validation/phase1-plan.md:250`). **v4.9 = the LAST plan pass before integration (slice 2b landed at `569da21e8`).** Corrections: GC rule 3 — the resolver applies **NO run-id rule** (identity on the unreadable path is pointer + age; the run-id rule lives only in `sidecar_is_stale(journal_run_id=)`); the archive carries **HISTORY ROWS ONLY** (`quarantined` underivable ⇒ UNKNOWN ⇒ fail closed, never `[]`); C-3 S3 — a **version tie is UNBREAKABLE ⇒ HALT** (no lexicographic fallback). Rulings recorded: **§9.1 the 13-commit chain is kept as-is** (`ae8f2548c` clobber is inert superseded history; a rewrite would break the evidence-trail SHAs and the giter's merge recon); **§9.2 RESIDUAL 3 ACCEPTED** (a torn journal + an unbootable daemon still halts for a human, loudly; slice 2c recommended, not built). As-landed: the six record gates are degradations (`rollback.sh:105/:103-106/:169-181/:224-231/:246-262/:286-301/:407-418`), the TARGET gates untouched; `promote.sh` changed in **exactly two hunks** (`:1276`, `:1473`); the parity pack's mutation legs run in a throwaway copy with a byte-identity gate on every exit path; **F-6 remains deliberately excluded** (`promote.sh:1473-1507` still exits — needs its own slice). v4.8 = — **record-keeping pass on the implementation's findings (slice 1 committed 9252be0a9; slice 2a committed ae655b635).** Corrections: the trigger row is **index 72** (`sweep`, 239 chars, 1 `[` / 0 `]`) and its **string is CLOSED** (index 71 is the complete, balanced `executor_exit` row) ⇒ a string-aware scanner fixes that class, and the EOF-in-a-string class is **separate**; the blind extent is **172 937** chars; §3.3 predicate 2 rewritten as **two legs** (not-shorter narrowed to the history value + exempt on rotation; key-set superset on every writer); the audit row is **built inside the candidate** (not an append call); the §3.4 trim-failure contradiction resolved in favour of **N4**; §3.2 row 11's site recorded (`daemon/api.py:3943-3961`); the launcher's read-once helper line refs corrected; the launcher archive-durability ruling recorded; plus the lane-posture divergence and the protection predicate as implemented. **Two earlier edits had been LOST before this pass (the C1 carve-out and the §3.2 row-11 call site) — both are restored here.** v4.7 = — v4.5 = iteration-001 (one trim number; FIX 8 ratified; T1–T8; four citations; `journal_warn_loud`). v4.6 = iteration-002 (index-vs-count; the FIX 1–8 family mapped; `SidecarTorn` derives from `JournalTorn`; the audit-row mechanism named; archive-failure aborts the trim; `journal_warn_loud`'s contract). **v4.7 = the LEADER'S FINAL RULING (iteration-003, escalated): the trim's audit row is INSIDE the kept set** ⇒ **§3.4.2 now carries a DERIVATION block** (pins + rule + arithmetic) that every pinned number follows from: **candidate 626 → 242 kept history rows + 1 audit row = 243 entries in the file at 65 503 B; 384 rows rotated to a 109 062 B archive; newest entry = the AUDIT ROW**; the **±1 history is explained** (two unpinned axes: candidate basis 625-vs-626 and audit-row placement inside-vs-outside). v3 → v4 is a **plan amendment**: the forensic lane has since proven the corruption byte-for-byte, so §0/§1 are rewritten, §2 gains a brief-level falsification table, §3 gains the FIX family (**FIX 1–4** already live in §3.1–§3.4; **FIX 5–FIX 8** sit in §3.3b), G9 is re-ruled, and the three binding additions (closing-state, ceiling reconciliation, quarantine consistency) are folded in. Everything v3 already had — the sidecar, rulings C-1…C-6, the reader replacement, T1–T7, F1/F2, the fsync path list, bounded history, the write-time abort, the un-parked recovery paths, the D5 legs, the resolver parity pack, the record-vs-target split, the false-invariant comment fix and the guard rails — is **carried forward**, not rewritten.
- Live install `/home/nea/agents-ensemble`: READ ONLY for this investigation (cat/head/tail/wc/stat/sha256sum/python3 read). No writes, no systemctl, no launcher/promote/rollback invocation from the install.

> **THE ROOT DEFECT IS D0 — a SANCTIONED writer produced the malformed file.** It is not D1 (atomicity) and not D2 (the size guard). See §1 / §2.

> **THE CENTRAL SENTENCE (binding, v4):** *the outage was caused by the **RECOVERY PATH**, not by the failure — the promote's external trigger was a wallet, but the 35 minutes were **OURS**: the launcher's recovery-path writer corrupted the ledger **56 s after the promote halted**, which **disabled the only automatic rollback path** while the size guard had already **declined the launcher's rollback branch**.*

---

## 0. Incident timeline (corrected 2026-12-01, v4)

| Time (UTC) | Event | Tag | Source (evidence pointer) |
| --- | --- | --- | --- |
| 03:04:24Z | promote run `r-20261201-030424-643a` armed | PROVEN | run-log name `data/upgrade/live/r-20261201-030424-643a.log` |
| **03:08:33Z** | **systemd starts the ceremony unit** `ensemble-upgrade-r-20261201-030424-643a.service` — ExecStart `/usr/bin/bash /home/nea/ensemble-src-wt-scripts-pin/scripts/upgrade/promote.sh live --version v0.32.0 --f2-verified-closed` | PROVEN | `journalctl -u ensemble-upgrade-r-20261201-030424-643a.service` — **the unit's own command line names the RUNNING TREE** |
| 03:08:34Z | ceremony resolved the env; **pipeline-scripts rev=`50921ed65222764492fff60055b3f1ceda1c6ed5`** | PROVEN | narrative `:226-227` |
| 03:08:35Z | **preflight journal-read SUCCEEDED** (`phase=promote:preflight step=journal-read elapsed=1s`) | PROVEN | narrative `:230` |
| 03:08:55Z | promote txn opened (`in_flight.kind=promote`, target v0.32.0) | PROVEN | journal `in_flight.started_at` |
| 03:10:12Z | flip: `current -> releases/v0.32.0` | PROVEN | narrative `:252` |
| 03:10:13Z | hand-back to `ensemble-main.service` (UNIT_MANAGED) | PROVEN | narrative `:254` |
| 03:11:25Z → 04:14:36Z | **30 boots fail-closed** at the RAG gate (`RAG_IS_REQUIRED is set but RAG auto-test failed after 2 attempts. Last error: LightRAG error 500`) ⇒ the hand-back triple never confirmed | PROVEN | `data/logs/ensemble.log` (30 hits) |
| 03:15:22Z | **the hand-back VERIFY budget expired** (301 s > 300 s `HANDBACK_VERIFY_BUDGET_S`): *"the BUDGET expired, not a daemon-health verdict"* — **this is the VERIFY phase's outcome; it is NOT the exit's class** | PROVEN (the expiry) | narrative `:256-257` |
| **03:15:23Z** | **unit hand-back FAILURE ⇒ `exit 1` — THE ABORT** (`promote.sh:949-983`, **RUNNING tree `50921ed65`**: `restart_via_launcher` failure → `journal_history_append halt "promote aborted post-flip: unit hand-back failed" \|\| true` (`:981`) → `exit 1` (`:982`)) | PROVEN | **`journalctl -u ensemble-upgrade-r-20261201-030424-643a.service` ⇒ `Main process exited, code=exited, status=1/FAILURE` at `2026-12-01T03:15:23+00:00`** (+ `Failed with result 'exit-code'`) + narrative `:258` |
| **03:16:15Z** | **the launcher's SIZE GUARD DECLINED the launcher's ROLLBACK branch** — `WARN: journal sweep: journal is 173562B ≥ 98304B (the launcher-side size guard) — CONSERVATIVE DEFER (never a rollback in this regime; the daemon-side closer parses in-process and is the only automatic rollback path)` — **THREE SECONDS BEFORE the corruption** | PROVEN | journald, `launcher.sh[1589925]` @ `2026-12-01T03:16:15+00:00` |
| **03:16:18.246276745Z** | **the launcher's OWN in-shell journal writer appended its `sweep_deferred` row and wrote a WRONG DOCUMENT** (174 350 B) — **the write SUCCEEDED; it was not a torn write** | PROVEN | §1.1 / §1.4; journald `launcher.sh[1589925]` @ `03:16:18` |
| 03:16:18Z → 03:17:50Z | the launcher's own validator then refused every further write; the daemon's `journal_read` raised `JournalTorn` (refusing to read **or** write) ⇒ **the daemon-side closer — the ONLY automatic rollback path — was disabled** | PROVEN | §1.5 |
| 03:16:18Z → 03:50Z | **~34 min dark.** No rollback ever ran. | PROVEN | §1.6 / §2.1(d) |
| 03:50:49-50Z | operator SSH; `cp -p` copies taken | PROVEN | `.bak` name |
| 03:51:20Z → 04:13:39Z | **11 further fail-closed boots** ⇒ the running daemon never saw a false `RAG_IS_REQUIRED` | PROVEN | `ensemble.log` |
| 04:15:32Z → 04:16:50Z | **operator's MANUAL flip** — the only `rollback.sh` invocation on this host; it exited cleanly | PROVEN | journal rows `2026-12-01T04:16:35Z` / `:04:16:47Z` / `:04:16:50Z` |

> **⛔ CITATION-TREE DISCIPLINE (new in v4 — every citation in this plan names its tree).**
> - **RUNNING TREE** = `/home/nea/ensemble-src-wt-scripts-pin` @ `50921ed65` — the scripts that executed the promote (`pipeline-scripts rev=50921ed65`, narrative 03:08:34Z; the tree path is in the narrative's 03:09:01Z stop line).
> - **FIX TREE** = `origin/latest` @ `2a734280b` — the base of this worktree. **Its `promote.sh` numbering is IDENTICAL to the running tree** (abort site `:950` / `:981` / `:983`), because `50921ed65` is `2a734280b`'s grandparent on the same line.
> - **STALE DEV CHECKOUT** = `/home/nea/ensemble-src` — a **detached `bf4bfde6e` (2026-11-14)**, a *different, shorter* `promote.sh` (1 036 lines vs 1 514). The same abort construct lives there at **`:639-644`**, and `:660-663` / `:770` are **comment blocks** in that file but **live code** in the running tree (`:660` = a `journal_open_txn` guard, `:770` = a pre-flip halt append). **Any citation of the form `promote.sh:6xx` refers to the stale checkout and MUST say so.**
> - ⛔ **The maintainancer lane's OWN first-pass abort-site citation was a DEV-CHECKOUT number.** It quoted `promote.sh:639-644` and asserted a **"+38 line shift"** between the scripts-pin tree and the dev checkout. **Both are wrong for the running tree:** `:639-644` is the **stale dev checkout's** numbering, and the two trees differ by **+311** in that region and are **structurally different** (1 036 vs 1 514 lines) — **not a constant shift**. **TWO lanes (the maintainancer's first pass, and the delta note that quoted the same numbers) quoted dev-checkout line numbers for a scripts-pin-tree run.** This plan pins every number to its tree and says which tree each came from.

### 0.2 THE WALLET TRIGGERED IT; THE HAND-BACK FAILURE ABORTED IT — two DIFFERENT events

| # | event | class | receipt | effect |
| --- | --- | --- | --- | --- |
| 1 | **the wallet** — the remote LightRAG provider returned HTTP 500 on `/query/data` | **EXTERNAL TRIGGER** | `ensemble.log` (30 fail-closed boots) | every v0.32.0 boot died at the RAG gate ⇒ the hand-back triple never confirmed |
| 2 | **the hand-back VERIFY budget expiry** (301 s > 300 s) | **a VERIFY-PHASE outcome** | narrative `:256` | the verifier stopped waiting |
| 3 | **the hand-back FAILURE** (`restart_via_launcher` returned non-zero) | **THE ABORT** | **`status=1/FAILURE` at 03:15:23** (systemd) + `promote.sh:949-983` (running tree `50921ed65`) | `exit 1`; txn left OPEN |

⇒ **The operator's recovery note called it BOTH "unit hand-back failed" AND "hand-back budget expired (not a health verdict)". The SECOND HALF IS CONTRADICTED by `status=1/FAILURE` — a hand-back FAILURE.** The halt was a **hand-back FAILURE**; the budget-expiry wording is **the operator's characterisation** (accurate about the verify phase, but not the exit's own class). **PROVEN** (systemd receipt); the "budget expiry is the cause of the exit" reading is **REFUTED**.

**⇒ (H) TWO BEATS OF THE SAME RECOVERY PATH — 03:16:15 → 03:16:18, three seconds apart.** The size guard declined the launcher's rollback branch at **03:16:15**, and the same recovery path's append wrote the wrong document at **03:16:18**. **That adjacency is the strongest evidence for the central sentence:** the recovery path both **refused to recover** and **destroyed the record** any other recovery would have needed. **The park was PRE-EXISTING** (the journal was already 173 988 B ≥ 98 304 B) — **it did not cause the tear; it made the tear FATAL** (§1.7).

> ⛔ **ANTI-REGRESSION (binding): no amendment may reintroduce `rollback.sh` as the failing site.** `rollback.sh` was **NEVER INVOKED** in this run (narrative `grep -ci rollback` ⇒ **0**); the abort is the **RUNNING tree's `promote.sh:949-983`**, and the receipt is systemd's `status=1/FAILURE` at 03:15:23. Any text naming `rollback.sh:91` as *the* abort site is wrong and must be corrected on sight (§1.6).

> **CONSEQUENCE FOR THE DESIGN (binding):** a budget expiry and a hand-back failure are **DIFFERENT events** and must be treated as **DISTINCT** — in the plan (§3.5.1 park table, §4 **G3**) and in the drill legs (§6 **D5-3** vs **D5-3b**). A **budget expiry** halts **for a human** with the txn **OPEN**; a **hand-back failure** is an **abort**.

### 0.1 LIVE POSTURE (measured 2026-12-01 ~08:40Z, read-only)

| item | measured value |
| --- | --- |
| `current` | **v0.32.1** (`releases/current` alias resolves) |
| journal `current` / `previous` | **v0.32.1 / v0.32.0** |
| journal `in_flight` / `pending_op` | **null / null** |
| journal history entries | **47** (the torn prefix's last 40 + 7) |
| `rollback_window_count.24h` | **1** (of the 3/24h cap) |
| `quarantined` | **`['v0.28.5','v0.31.8']`** |
| pipeline lock | free |
| RAG | recovered ~05:19Z |
| journal file size | 21 422 B |

> **BOUNDARY:** this lane changes **CODE ONLY**. It ships with the **next release** and **nothing in this plan is live until it is promoted**. The measurements above are read-only observations of the live install, not actions on it.

---

## 1. Confirmed mechanism (v4 — rewritten; v3's §1.5 reconstruction narrative is REPLACED)

> **EVIDENCE TAGS (v4.1) — every finding in this plan carries ONE tag plus its evidence pointer.**
>
> | tag | meaning | what it MUST carry |
> |---|---|---|
> | **PROVEN** | byte-verified, cited, or measured | the **source** — file:line, command, log line, or measurement |
> | **HYPOTHESIS** | plausible, **not verified** | **what would verify it** |
> | **REFUTED** | a claim that was **tested** and did **not** hold | **the test** that refuted it |
>
> **RULE: a HYPOTHESIS may never be stated as a finding.** Where the plan says *it is X*, X is **PROVEN**; where it says *it may be X*, it is a **HYPOTHESIS** and the verifying step is named. **DESIGN items (§3–§6) are proposals, not findings, and carry no tag** — but the evidence they rest on is cited and tagged.
>
> **Why this exists:** the store is full of exactly this trap — the next reader must be able to tell a PROVEN fact from a HYPOTHESIS **without re-running the investigation**.

### 1.1 ORIGIN — the launcher's OWN in-shell journal writers, at `2026-12-01T03:16:18.246276745Z`, running as `nea:nea`

Four **independent** facts fix the origin (no single-line fingerprint is load-bearing). **All four are PROVEN** — each carries its evidence pointer:

| # | fact | Tag | evidence pointer |
| --- | --- | --- | --- |
| 1 | the writer's **message text is byte-identical** to the launcher's own `03:16:18` journald line | **PROVEN** | journald `launcher.sh[1589925]` @ `2026-12-01T03:16:18+00:00` |
| 2 | the file's **last write is `03:16:18.246Z`** | **PROVEN** | `stat` of `releases/state.json.pre-repair.20261201T035050Z.bak` |
| 3 | the torn file was **`nea:nea`** — a *root* promote write would leave `root:root` (`journal_splice.py::_atomic_write` uses `os.replace` with **no chown/copystat**) | **PROVEN** | file ownership vs the promote's root context |
| 4 | the **replay reproduces the file exactly** — `(out + "\n") == observed` is **True**, against a faithful port of the LIVE `releases/v0.32.0/launcher.sh` (sha256 `d052758b3b04249963f825d50cc1bac765022034ffd29ac1252bd40188bb9f3c` — byte-identical to the `v0.32.1` copy and to the repo copy) | **PROVEN** | the replay itself (byte comparison) |

⇒ **This is not a corruption by an out-of-discipline actor.** It is a corruption by the house's own recovery-path writer.

### 1.2 MECHANISM — four defects, ALL in the launcher's write path

| # | defect | Tag | site (LIVE `releases/v0.32.0/launcher.sh`) | what it does |
| --- | --- | --- | --- | --- |
| **1** | **string-blind extent scan** (a *deliberately preserved* quirk) | **PROVEN** | `launcher.sh:819-823` — *"bracket depth counts EVERY `{ } [ ]` — string context is NOT tracked, exactly like the replaced loop (a brace inside a string value still terminates the extraction — **quirk preserved deliberately, pinned by the tests**; changing it would CHANGE verdicts on existing journals)"*; the awk program at `:904-919` | the extractor cannot tell a bracket **inside a string** from a structural bracket |
| **2** | **THE TRIGGER** — a history row whose **string is CLOSED but whose CONTENT was cut so a `[` inside it never closes** | **PROVEN** | history **index 72** (`ts=2026-11-20T16:29:03Z`, `event=sweep`, detail **239 chars**, **one `[` and zero `]`**) | the row's **string IS closed** — its content was cut so the `[` inside it never closes ⇒ **a string-aware scanner DOES fix this class**; the EOF-inside-a-string class is **SEPARATE**. **Index 71 is the COMPLETE `executor_exit` row** (1 387 chars, **balanced** `argv=['bash', …]`, 9 `[` / 9 `]`) — **not** the trigger. **165 brackets** sit inside quoted strings in that array; the **first blind-vs-string-aware divergence is at absolute offset 20930** (a `}` — blind depth 2 vs string-aware depth 1). The blind depth therefore **never returns to 0** ⇒ the extraction of `"history"` ran **past the array's real `]`** to the **document's FINAL `}`** (returning **172 937 chars** — the closer is NOT included; v4.8 correction, off by one) |
| **3** | **the tail scanner is blind too** | **PROVEN** | `launcher.sh:1154-1169` | the tail comes back **empty** ⇒ `${hist%]}` strips **nothing** ⇒ the row lands **AFTER** the document's closing `}` **plus a stray `]`** ⇒ written atomically (`printf '%s\n' > "$jp.tmp.$$"` + `mv -f`, `launcher.sh:1034-1046`) — **THE WRITE DID NOT FAIL; IT WROTE THE WRONG DOCUMENT** |
| **4** | **the size guard covers the wrong write, measured in the wrong unit** | **PROVEN** | `launcher.sh:3560-3592` (guard), `:145` (`SWEEP_JOURNAL_SIZE_GUARD_BYTES:=98304`), `:2867` (the append path → `_js_history_append`), `jsize="${#json}"` at **`launcher.sh:3551`** | **RECEIPT (PROVEN):** at **03:16:15Z** — **THREE SECONDS BEFORE the corruption** — the guard logged `WARN: journal sweep: journal is 173562B ≥ 98304B (the launcher-side size guard) — CONSERVATIVE DEFER (never a rollback in this regime; the daemon-side closer parses in-process and is the only automatic rollback path)` (journald, `launcher.sh[1589925]`). ⇒ **the guard was NOT a bystander: it stood between a broken state and an automatic recovery, and then the recovery-path write corrupted the ledger anyway.** It **declined the rollback** but **NOT the append** (the append path was never covered). And the number it compared is a **CHARACTER** count (`${#json}` = **173 562**) against a **BYTE** threshold: the file was actually **173 988 bytes** ⇒ the guard **under-reports by 426 B** (the byte−char delta at this composition) ⇒ the effective byte threshold is **≈ 98 730 B** — **composition-dependent, NOT a constant** **under a label that says "B"**. **A guard that computes its limit in CHARACTERS against a file measured in BYTES is a guard with a WRONG THRESHOLD.** |

### 1.3 THE TRIGGER ROW — shape, count, and why a naive fixture would miss it

| measurement | value | Tag | how |
| --- | --- | --- | --- |
| history entries whose `detail` contains a bracket | **39** | **PROVEN** | string scan over the parsed `history[]` of the torn file |
| **the TRIGGER row** (the one with an unclosed `[`) | **index 72**, `ts=2026-11-20T16:29:03Z`, `event=sweep`, detail **239 chars**, **1 `[` / 0 `]`** | **PROVEN** | direct read + a scan for any detail whose `[`/`]` counts differ (exactly one row matches) |
| the row **before** it (NOT the trigger) | **index 71**, `executor_exit`, detail **1 387 chars**, **9 `[` / 9 `]` — BALANCED** | **PROVEN** | direct read |
| its `detail` (truncated) | `run_id=r-20261120-161938-1355 pid=570745 exit_code=-1 argv=['bash', '/home/nea/ensemble-src-wt-scripts-pin/scripts/upgrade/promote.sh', 'live', '--version', 'v0.31.17', '--f2-verified-closed'] upgrade.log tail: 2026-11-2…` | **PROVEN** | direct read |
| brackets inside quoted strings within the history array | **165** | **PROVEN** | string-aware scan of the history value |
| first blind-vs-string-aware depth divergence | **char offset 20930** (a `}`: blind depth 2, string-aware depth 1) | **PROVEN** | dual walk over the same buffer |

**⇒ the real trigger is a row persisted TRUNCATED MID-STRING, leaving an unclosed `[` inside a quoted string.** A naive "braces inside strings" fixture may **NOT** catch it. See **FIX 7**.

### 1.4 BYTE ADJUDICATION (supersedes v3's §7 prediction #5 and **REFUTES** the forensics lane's "byte-identical duplicate span" claim)

> **That claim is WRONG.** The authoring lane's **POSITION** was right and its **INTERPRETATION of the 8 143-B region** was wrong. The 8 143-B region (the tail fields between the history array's close and the document's root close) is **not** a copy and **not** an overrun — it is the **genuine tail fields** of the document.
>
> **Tag: PROVEN** — every byte offset and count below is computed from the file itself; the "not a duplicate" ruling is the 120-byte-window scan plus the `"db_preflight"` occurrence count, both reproducible.

| region | bytes | content |
| --- | --- | --- |
| valid document | `0 .. 173 987` (parse end byte **173 988** / char **173 563**) | 625 history entries; `current=v0.31.68`, `previous=v0.31.67`, `in_flight={kind:promote, target:v0.32.0, flipped:true, displaced_version:v0.31.68, f2_verified_closed:true, supervision:UNIT_MANAGED}` |
| separator | `173 988 .. 173 989` | `", "` |
| appended row | `173 990 .. 174 347` (**358 B**) | `{"ts":"2026-12-01T03:16:17Z","event":"sweep_deferred","detail":"…"}` |
| stray closer | `174 348` | `"]"` — the **first negative depth (-1)** |
| newline | `174 349` | `"\n"` |
| **file total** | **174 350 B** (173 919 chars) | |

**Measured corroboration of the "not a duplicate" ruling:**

| check | measured |
| --- | --- |
| bytes between the history close (byte **165 843**) and the document's final `}` (byte **173 987**) | **8 143 B** of tail-field content (bytes 165 844 … 173 986) — **8 144 B** if the history array's closing `]` at byte 165 843 is counted. Content = the **genuine tail fields**: `],"pending_op":{…}` … `,"db_preflight":{…,"verdict":"validated"}` |
| `"db_preflight"` occurrences inside that region | **2** — `pending_op`'s **nested** `"db_preflight":null` plus the **top-level** field. **No duplicated top-level key.** |
| repeated 120-byte windows inside that region | **0** ⇒ not a copied span |
| does that region's first 200 B occur elsewhere in the file? | **no** (count = 1, the region itself) |
| whole-file `"ts":"` count | **626 = 625 + 1** (exactly the one appended row) |
| duplicate top-level key / overrun / pre-existing anomaly | **none** |

⇒ **The precise statement is: the extraction ran to the document's final `}`.** Do **NOT** describe the 8 143-B region as an "overrun" or a "duplicate".

### 1.5 READABILITY WINDOW — no pre-existing tear, and the flip did **not** create it

| boundary | measured |
| --- | --- |
| **earliest provable TORN** | `03:16:18.246276745Z` |
| **last provable READABLE read** | `03:15:14Z` |
| **first provable UNREADABLE read** | `03:17:50Z` |
| **the pre-write file** | **VALID** — 173 988 B / 173 563 chars / **625** entries / **zero trailing bytes** |

⇒ **NO pre-existing tear.** The flip did **not** create it; the **launcher's own recovery-path write** did.
>
> **Tag: PROVEN** — the pre-write document was reconstructed and parsed (§1.5, §7 row 6); the readability boundaries are journald timestamps (`launcher.sh[1589925]` 03:16:18 and the daemon's first `JournalTorn` read at 03:17:50).

### 1.6 THE ABORT SITE — v4 CORRECTION (v3's `rollback.sh:91` attribution was wrong)

| claim | verdict |
| --- | --- |
| `rollback.sh:91` (`J="$(journal_read)" \|\| { _warn "journal unreadable/TORN — halt-for-human"; exit 78; }`) | the site **exists** (running tree `50921ed65`, `scripts/upgrade/rollback.sh:90-91`; also `:171`) but was **NEVER REACHED** — **`rollback.sh` was never invoked in this run.** The promote narrative contains **zero** occurrences of `rollback` (`grep -ci rollback r-20261201-030424-643a.log` ⇒ **0**). The **only** `rollback.sh` invocation on this host is the operator's **manual** flip at `04:15:32Z`, which exited cleanly at `04:16:50Z`. |
| the promote's preflight journal-read | **SUCCEEDED** — narrative `03:08:35Z phase=promote:preflight step=journal-read elapsed=1s`. The journal was **readable** at the start of the ceremony. |
| **THE ACTUAL abort site** | **`promote.sh:949-983`** (running tree `50921ed65`; identical numbering at `origin/latest` `2a734280b`): `if ! restart_via_launcher; then` (**:950**) → `_warn "unit hand-back FAILED — halting promote (txn left open for sweep recovery; NO nohup fallback, never a false success)"` (**:951**) → `journal_history_append halt "promote aborted post-flip: unit hand-back failed for $VERSION — …"` (**:981**) → **`exit 1`** (**:982**). ⇒ matches the unit's `2026-12-01T03:15:23Z exit=1/FAILURE` — **56 s BEFORE the corruption.** |
| **THE FOUR-TREE MEASUREMENT (C6 — settled by direct read, not by argument)** | see the table below. **v4.2's claim that "the `exit 1` is `:982`, v3's `:983` is off by one" was BACKWARDS and is WITHDRAWN.** v3's `:983` was **right**; `:982` is the `\|\| true` continuation line. **The error was mine** — I read the continuation as the `exit`. |
| v3's inference (the part that still stands) | v3's *"the abort was at the first WRITE"* framing pointed at a *read* gate. The abort is at the **first WRITE** of the halt row, and it is a **RECORD gate, not a safety gate**. That part is correct and stands. |

**ⓘ All four citation corrections in this pass (`:949-983`, `:659-661`, `:769-771`, `:1464`) are measured in the SAME TREE as the rest of §0's citation discipline — the worktree @ `2a734280b`, whose `promote.sh` numbering is byte-identical to the running tree `50921ed65` and to the live payload.** No cross-tree mixing.

**THE FOUR-TREE ABORT-SITE MEASUREMENT (read-only; the only way to settle a three-way dispute):**

| # | tree | lines | (a) `if ! restart_via_launcher` | (b) `journal_history_append halt "promote aborted post-flip…"` | (c) `exit 1` | (d) what `:639-644` is |
| --- | --- | --- | --- | --- | --- | --- |
| **1** | **dev checkout** `/home/nea/ensemble-src` @ **`bf4bfde6e`** | 1 036 | **`:639`** | **`:641`** | **`:643`** | **the ABORT BLOCK itself** |
| **2** | **worktree** @ **`2a734280b`** (= `origin/latest`, the FIX tree) | 1 514 | **`:950`** | **`:981`** | **`:983`** | the **`intent_flip` COMMENT BLOCK** |
| **3** | **LIVE release payload** `releases/v0.32.0/scripts/upgrade/promote.sh` | 1 514 | **`:950`** | **`:981`** | **`:983`** | the **`intent_flip` COMMENT BLOCK** |
| **4** | **scripts-pin RUNNING tree** @ **`50921ed65`** (the tree that executed the promote) | 1 514 | **`:950`** | **`:981`** | **`:983`** | the **`intent_flip` COMMENT BLOCK** |

⇒ **`:949-983` is the abort site in ALL THREE current trees** (they are byte-identical at this construct). **`:639-644` is the abort site ONLY in the stale dev checkout** — in every current tree it is the `intent_flip` comment block, exactly as the reviewer read it. **`:982` is the `\|\| true` continuation; `:983` is the `exit 1`.** Every citation in this plan now carries **`:949-983`**.

> **Tag: PROVEN** — the abort site is corroborated by the **systemd receipt** (`Main process exited, code=exited, status=1/FAILURE` @ `2026-12-01T03:15:23+00:00`, unit `ensemble-upgrade-r-20261201-030424-643a.service`, whose ExecStart names the running tree) **and** by the code at `promote.sh:949-983` in that same tree. The "no rollback ran" half is PROVEN by the narrative's `grep -ci rollback` ⇒ **0**.

> **`:949` vs `:950` — stated once:** the abort **BLOCK** is **`:949-983`**, where **`:949`** is the enclosing `if _promote_resume_mutation_ok; then` and **`:950`** is the `if ! restart_via_launcher; then` that actually fails. Both readings are correct at different granularity; this plan cites the **block** as `:949-983`.

> ⛔ **The stale dev checkout** (`bf4bfde6e`) carries the same construct at **`:639-644`** — that is the number the delta quoted. It is **not** the running tree's number (`:950`/`:981`/`:983`), and in every current tree `:639-644` is the **`intent_flip` comment block**. The running tree's `:660` is a `journal_open_txn` guard (not a comment block) and `:770` is a pre-flip halt append (not a comment block). **Cite `:950-982` for the running/fix tree.**

### 1.7 TRIGGER CHAIN (the corrected narrative — this is the causal spine of Phase A)

```
LightRAG POST /query/data 500  +  RAG_IS_REQUIRED=true
   ⇒ every v0.32.0 boot died at the RAG gate (RAGRequiredError → SystemExit: 1
     → "Application startup failed. Exiting.")  — 30 boots, 03:11:25 → 04:14:36
   ⇒ the promote's hand-back triple (new MainPID + port 9797 serving + /livez
     answering) NEVER confirmed
   ⇒ 300 s budget expiry at 03:15:22Z  ("handback-budget-exhausted … the BUDGET
     expired, not a daemon-health verdict")  → halt, txn left OPEN
   ⇒ 03:15:23Z unit hand-back FAILURE → exit 1   (promote.sh:949-983)
   ⇒ 56 s LATER (03:16:18.246Z) the LAUNCHER'S SWEEP appended its deferral row
     and CORRUPTED THE JOURNAL (a wrong document, written atomically)
   ⇒ the launcher's own validator then refused every further write, AND the
     daemon's journal_read raised JournalTorn (refusing to read OR write)
   ⇒ THE DAEMON-SIDE CLOSER — THE ONLY AUTOMATIC ROLLBACK PATH — WAS DISABLED
   ⇒ the stale flipped txn stayed OPEN and the journal stayed torn AND
     unwritable for ~34 min  ⇒ NO ROLLBACK EVER RAN
   ⇒ operator SSH 03:50:49-50 (cp -p copies) ⇒ manual flip 04:15:32 → 04:16:50
```

**⇒ the outage was caused by the RECOVERY PATH, not by the failure.**

**Tags, link by link:** every link above is **PROVEN** with a receipt (narrative line, journald line, or systemd line) **except the first** — the remote LightRAG provider's billing state is **HYPOTHESIS / ACCEPTED AS REPORTED**: the 500s and their `error_id`s are **PROVEN** (the `ensemble.log` lines), the *billing* cause behind them is **not observable from the daemon's seat**. *What would verify it:* the provider's own billing/account state at 03:04–03:15Z on 2026-12-01.

### 1.8 REFUTED (kept as falsification rows — §2.2)

**Tag: REFUTED** — each row below names the **test** that refuted it.

| hypothesis | Tag | verdict | evidence (the test) |
| --- | --- | --- | --- |
| **ENOSPC** tore the journal | **REFUTED** | **REFUTED** | **the mechanism refutes it outright — every writer aborts BEFORE the rename and unlinks the tmp** (`launcher.sh:1037-1040`, `lib.sh:1757-1765`, `journal_splice.py:331-347`, `upgrade_journal.py:723-735`) ⇒ the live journal stays byte-identical (§2.2 **E-1**). Corroboration: **no literal ENOSPC errno** appears in `ensemble.log` in the 03:04–03:55Z window (the single `ENOSPC` token in the whole log is **prose inside a self-alarm message**, line 15394, not an error); the journal, `releases/`, the repo checkout and the worktree all share **one filesystem** (`/dev/sda1` ext4 mounted at `/`, options `rw,relatime,discard,errors=remount-ro,commit=30` — no nested mounts, no tmpfs/overlay/nfs). **Note:** the "~17 GB free at 03:04Z" figure is *reported, not verified* here; the **measured** figure at amendment time is **94 G avail** (`df -h /` ⇒ `/dev/sda1 230G 137G 94G 60% /`). |
| **power loss** tore the journal | **REFUTED** | **REFUTED** | a systemd **unit restart** is not a **host reboot** — **measured:** `uptime -s` ⇒ host boot **2026-11-23T16:39:43Z**, up **7 d 16 h** at 09:01Z on 2026-12-01 (§2.2 **E-2**). |
| **`RAG_IS_REQUIRED` was flipped to false** (as the `operator_recovery` journal row asserts) | **REFUTED** | **REFUTED** | **UNSUPPORTED — the row backdates the rebuild ts by ~26 min**

### 1.9 The `"history": [` marker — CORROBORATING, NOT LOAD-BEARING (preserved from v3)

| writer | call site | separators | emitted shape |
| --- | --- | --- | --- |
| daemon journal writer | `daemon/tools/upgrade_journal.py:722` — the **only** journal-writing `json.dumps` in the module | `separators=(",", ":")` | **compact** ⇒ `"history":[` |
| python splice helper | `scripts/upgrade/journal_splice.py:329` | `separators=(",", ":")` | **compact** ⇒ `"history":[` |
| daemon tool-lane report (**not** a writer) | `daemon/tools/upgrade_tools.py:2556` — `json.dumps(journal, indent=2, …)` | default | a **read-side tool report**, not a journal write |

⇒ both python writers use compact separators, so neither produces `"history": [`; only the launcher's `out="$head: $raw$tail"` does. The marker survives, but its exact meaning is narrow: **"the last writer of this file was the launcher"**. **Corroborating only** — the origin rests on §1.1's four independent facts.

**Tag: PROVEN** (the separator facts are code-cited) — but its **evidentiary weight is CORROBORATING ONLY**, which is itself a statement about the marker, not about the finding.

### 1.10 A FALSE INVARIANT in the code that would suppress the next investigation (preserved from v3 §1.7)

`scripts/upgrade/lib.sh:1721-1729` (at `origin/latest` `2a734280b`) claims:

> *“…our writers never touch the target in place (temp-file + mv is atomic), so a torn state.json **can only come from an OUT-of-discipline writer** — and it is caught by (a) the empty-file check and (b) the brace/bracket-balance scan below, which rejects truncated JSON.”*

**Tag: PROVEN** that the comment exists and says this (cited above); **REFUTED** that the claim is true (§1.2 is the counter-example, and the refuting test is the §1.4 byte adjudication).

**The claim is WRONG**, and §1.2 is the counter-example: a **sanctioned** writer produced the malformed file. The balance scan cannot catch it either — the orphan's own `]` leaves the file with one unmatched closer, while the *prefix* is perfectly balanced, so a reader that only checks whole-file balance sees "unbalanced" for the wrong reason and a reader that checks the *prefix* sees "clean". ⇒ **Fix (§3.6): comment-only correction**, with the measured date of the claim in §10.

⇒ **The full provenance chain lives in §10.2** — including the two facts this section must not contradict: **NO pre-incident POK record of this hazard exists** (the knowledge was never in the operating-knowledge store), and **BOTH fixes are needed** — the write-time validation gate (§3.3) *and* the removal of this false invariant (§3.6), because a false invariant is a **standing instruction to future readers to stop looking**.

---

## 2. Falsification tables

### 2.1 BRIEF-LEVEL falsification table (new in v4 — every claim in the original commission brief)

| # | brief claim | Tag | verdict | evidence |
| --- | --- | --- | --- | --- |
| **(a)** | promote run `r-20261201-030424-643a` flipped at 03:10Z | **PROVEN** | **CONFIRMED** | narrative `:252` — `current -> releases/v0.32.0 (atomic flip)` at `03:10:12Z` |
| **(b)** | 03:15Z gate halted on LightRAG `/query/data` HTTP 500 + `RAG_IS_REQUIRED=true` fail-closed | **PROVEN** | **CONFIRMED** — but the halt was a **unit hand-back FAILURE (03:15:23Z, `status=1/FAILURE`)**, following a **verify-budget expiry (03:15:22Z)**, and **NOT a health verdict** | narrative `:256` (`handback-budget-exhausted … the BUDGET expired, not a daemon-health verdict`), `:257-258`; **`promote.sh:949-983` in the RUNNING tree `50921ed65`**; systemd receipt `Main process exited, code=exited, status=1/FAILURE` @ `2026-12-01T03:15:23+00:00`. **The operator's "budget expired" characterisation is contradicted by the exit's own class (§0.2).** |
| **(c)** | root cause = external OpenAI billing failure at the remote LightRAG provider | **HYPOTHESIS (external — ACCEPTED AS REPORTED)** | **ACCEPTED AS REPORTED** — **OUT OF SCOPE** (external; not independently verifiable from the daemon's seat) | `ensemble.log` shows the 500s and the `error_id`s; the provider's billing state is not observable here. Phase A does **not** adjudicate it. |
| **(d)** | "the AUTO-ROLLBACK then FAILED" | **REFUTED** | **no rollback ever ran** — `rollback.sh` was **never invoked** (narrative `grep -ci rollback` ⇒ **0**); the recovery machinery was **DISABLED by our own corrupting writer** (§1.7) | |
| **(e)** | the journal grew to ~174 KB | **PROVEN** | **CONFIRMED** | **174 350 B** (173 919 chars) |
| **(f)** | the journal carried a torn write fragment after the JSON | **PROVEN** | **CONFIRMED and NAMED** | the appended `sweep_deferred` row (bytes 173 990–174 347, 358 B) **+ a stray `]`** at byte 174 348, after the document's `}` — §1.4 |
| **(g)** | "the rollback aborted on it" | **REFUTED** | the abort site is **`promote.sh:949-983` in the RUNNING tree `50921ed65`** (`/home/nea/ensemble-src-wt-scripts-pin`) — `restart_via_launcher` failure → `journal_history_append halt "promote aborted post-flip: unit hand-back failed" \|\| true` (`:981`) → `exit 1` (`:982`); receipt **`status=1/FAILURE` at 03:15:23** (systemd) — **56 s BEFORE** the corruption; **no rollback invocation** (`grep -ci rollback` on the narrative ⇒ 0) (§1.6). **The `:639-644` figure circulating elsewhere is the STALE DEV CHECKOUT's numbering, not the running tree's.** | |
| **(h)** | daemon down ~35 min until manual DevOps recovery at 03:50Z | **PROVEN (REVISED)** | **REVISED** | the journal **WAS rebuilt** — the daemon's `03:51:20Z` read requires a **readable** journal (the torn prefix's `current` was `v0.31.68` while that read reported `v0.32.0`); the **surviving** file is the **`04:16:50` replacement** (47 rows = the torn prefix's last 40 + 7, measured §0.1); and the operator's journal row **backdates the rebuild ts by ~26 min** and asserts a `.env` action **no artefact supports** (§1.8) |
| **(i)** | **D1** — journal writes are not atomic | **REFUTED (as stated) + PROVEN (in spirit)** | a **sanctioned** writer **did** produce a torn file; the cause is a **string-naive extractor**, **not** a non-atomic write and **not** an out-of-discipline actor (§1.1) | |
| **(j)** | **D2** — the size guard tears the file (trim/rotation left a fragment after the JSON); the journal reached 174 KB despite a 98 304-byte guard | **REFUTED** | the guard **never writes**; **no trim/rotation exists**; 174 KB is **unbounded append-only growth**; and the guard **PARKED the recovery at 03:16:15** while **never covering the append path** (§1.2 defect 4) | |
| **(k)** | **D3** — the rollback treats an unreadable ledger as a reason to abort | **PROVEN (conclusion) + REFUTED (mechanism as stated)** | **CONFIRMED in conclusion, mechanism corrected** | the abort is at the **first WRITE**, not the read; it is a **RECORD gate, not a safety gate** (§1.6) |
| **(l)** | **D4 / D5** — crash-injection tests + a sandbox drill | **DESIGN (carried forward)** | **carried forward** | §5 and §6 |

### 2.2 Defect-class falsification table (v3's table, preserved and corrected)

| brief claim | Tag | verdict | evidence |
| --- | --- | --- | --- |
| **D0** — *(the real defect)* a sanctioned writer produced a malformed document | **PROVEN (PRIMARY DEFECT)** | **CONFIRMED — PRIMARY DEFECT** | `launcher.sh:819-823` (string-blind counter) + `launcher.sh:1154-1169` (blind tail scanner) + `launcher.sh:1034-1046` (atomic write of the wrong document, **no validation gate**). Reproduction: **174 350 B**, byte-identical except the row's `ts`. Trigger: history **index 71** (a row persisted **truncated mid-string**), **165** in-string brackets, **first divergence at offset 20930** (§1.2/§1.3). |
| **D1** — "journal writes are not atomic (no temp+fsync+rename+dir-fsync)" | **REFUTED (as stated) + PROVEN (in spirit)** | Atomicity holds on every path: `lib.sh:1752-1768`, `journal_splice.py:319-347`, `launcher.sh:1034-1046`, `upgrade_journal.py:695-735`. No in-place write, no `>>`, no `sed -i`, no `O_WRONLY` without `O_TRUNC` on the journal path. **The surviving D1 substance is the fsync ASYMMETRY**: the daemon path fsyncs (`upgrade_journal.py:728`); the shell and splice paths do **not** ⇒ §3.2, labelled **hygiene**. | |
| **D2** — "the size guard tears the file" | **REFUTED** | the guard **never writes**: `lib.sh:1701` only *refuses a read*; `launcher.sh:3567-3593` only *declines an action*. **No general trim/rotation exists** (the only trim is `daemon/mcp/init_guard.py:578`, MCP-class, atomic). 174 KB is **unbounded append-only growth**. **Real defects instead:** (i) unbounded growth ⇒ §3.4; (ii) the guard **parked the recovery** ⇒ §3.5; (iii) **the guard does not cover the append path and compares characters to a byte threshold** ⇒ **FIX 5**. | |
| **crash mid-write** | **REFUTED** | earliest-provable-torn = **03:16:18.246Z**, produced by the launcher's own **complete, successful** write. The pre-write file was **valid** (§1.5). | |
| **"a pre-existing condition carried forward"** | **REFUTED** | the pre-write file parsed cleanly at **173 988 B / 625 entries**, zero trailing bytes (§1.5). | |
| **D3** — "the rollback treats an unreadable ledger as a reason to abort" | **PROVEN (conclusion, mechanism corrected)** | **CONFIRMED, mechanism corrected** | `rollback.sh:91` was **never reached**; the real abort is `promote.sh:949-983` — **56 s before** the corruption, and it is a **RECORD** gate. **Standing — re-scoped by the binding rulings (§3.5.2):** the ledger is a **RECORD, not a safety precondition**; an already-decided rollback must execute even when the ledger will not parse, and the **target** comes from the sidecar / on-disk state. **Exception that must survive:** *ambiguity of the rollback TARGET* is a genuine safety precondition (§3.5.2). |
| **D4** — crash-injection tests at every byte offset + a fixture shaped like the real torn journal | **DESIGN (standing requirement — see §5; the *defect* it covers is PROVEN)** | **CONFIRMED — STANDING** | with the **real shape** pinned (§1.4) and the **tear-class generator** required (§5.2); **fixture upgraded per FIX 7**. |
| **D5** — a sandbox drill proving post-flip-gate failure → auto-rollback **without** human intervention | **DESIGN (standing requirement — see §6; the *incident's* negative result is PROVEN)** | **CONFIRMED — STANDING** | §6 — and §6.1 states the ONE thing the incident proved it does **not**. |
| *(implicit)* "the flip created the tear" | **REFUTED** | the pre-write file had zero trailing bytes; the tear was created at 03:16:18.246Z by the **recovery path** (§1.5). | |
| *(implicit)* "the ledger is a safety precondition" | **REFUTED (design ruling for Phase A)** | a torn/unreadable ledger must never be the reason a **decided** rollback does not execute. **Exception that must survive:** *ambiguity of the rollback TARGET* is a genuine safety precondition (§3.5.2). | |

---

## 3. Fix surface (Phase A)

> **Invariance:** the code changes below ship identically whether the hinge lands as "created by the 03:16:18Z write" or "carried forward from a pre-existing condition". Only the **label** of D1/D2 moves (hygiene vs root cause). The load-bearing changes under either hinge are **§3.3 (validate-before-promote)** and **§3.1 (the reader)**. **v4:** the hinge is now **settled** — the 03:16:18Z write created it — so FIX 5–FIX 8 (§3.3b) are **in scope as written**, not merely "invariant".

### 3.1 (i) THE READER — one AGREED VERDICT across both families

**Problem — CORRECTED (C5; an earlier draft of this paragraph was FALSE).**

> ⚠ **The python reader is ALREADY string- and escape-aware.** `scripts/upgrade/journal_read.py:149` reads *"verb 1: verify — **string-AWARE** balance scan"*; `:155-158` states *"a quote toggles string state; braces/brackets are counted only outside a string"*; `:161-183` is an `in_str`/`esc` state machine, and its docstring (`:153-159`) says it is a byte-level port of `lib.sh`'s state machine, reproduced term for term. **So the claim that `_balance_scan` "cannot tell a brace inside a string literal from a structural brace" is WRONG and is withdrawn.**

**The two lanes' real gaps are DIFFERENT, and the fix is therefore sized differently per lane:**

| lane | what is actually wrong | what the fix is |
| --- | --- | --- |
| **python lane** (`journal_read.py`, `upgrade_journal.py:275 journal_read`, `journal_splice.py:269`) | **NOT string-awareness** — it has that. Its gaps are: **(a)** it cannot distinguish **truncated** from **complete-with-trailing-garbage** (it never parses); **(b)** it has **no verdict vocabulary** — it returns a bool/rc, not a token | **the real JSON parse of the longest valid prefix + the shared verdict vocabulary.** **No new string-awareness is needed** — that would be redundant work. |
| **launcher lane** (`launcher.sh:804 _js_json_sub`, `:949 _js_journal_read`, `:1119` tail scanner, `:648 _js_json_field`) | **GENUINELY string-blind** — `launcher.sh:819-823` says so in its own source (*"string context is NOT tracked … quirk preserved deliberately"*), and the awk at `:904-919` counts every bracket | **the extractor replacement** — string-aware **and** EOF-inside-a-string ⇒ refuse (X1, §3.3). |

⇒ **Re-sized:** the python lane needs the **parse + the vocabulary**; the launcher lane needs the **extractor replacement**. **The launcher's twin diagnosis stands** (`launcher.sh:939-943` documents the cross-family asymmetry; `journal_read.py:27-33` the python side).

> **REUSE, DO NOT AUTHOR (C5).** The launcher **already contains** the exact escape-aware POSIX-awk idiom: **`launcher.sh:969-973`** (*"strings are escape-aware (an escaped quote toggles nothing, an escaped backslash consumes the next char …) — the vectorized form decides each boundary quote by the **PARITY of the backslash run** immediately before it (odd = escaped), which is provably the same state machine"*) and **`:991-1025`** (the program). **The fix reuses that idiom** — it does **not** author a new per-character state machine.
> **AND IT MUST STAY VECTORIZED:** the current extractor is O(n) by construction (`launcher.sh:807-813` — *"~tens of ms @ 455 KB"*), and the **§13f perf gate** (`tests/test_launcher.sh:2429-2440`, ~250 KB validates well inside 2 s) pins that. **A per-character rewrite would blow the gate.**

**HARD CONSTRAINT — the launcher is self-contained BY DESIGN.**

- `launcher.sh` **does not source `lib.sh`** and has **ZERO python3 dependency** — its own policy comment (`launcher.sh:1864-1882`, R-08): *"DO NOT add a python3 dep here — launcher purity is a hard constraint (R-08)."*
- **Verified today:** `launcher.sh` invokes **python/python3 NOWHERE in executable text** — all 5 token occurrences (`:1867`, `:1879`, `:1885`, `:1922`, `:2279`) are **comments**. The policy is **statically pinned**: P-31 in `tests/packs/promote_handback_halt_serving_green_test.sh:876-912` strips comments before matching.
- ⇒ **The launcher-side fix is PURE POSIX `awk`** (its sanctioned seam — `awk` is used 80× and is already a hard dependency via `_js_awk_bounded`). **No python journal helper may ever enter the boot-critical path.**

**THE SHARED VERDICT VOCABULARY (both families must return the SAME token for the SAME bytes):**

| verdict | meaning | write allowed? |
| --- | --- | --- |
| `ok` | the document parses completely; no trailing bytes | yes |
| `ok-with-trailing-bytes` | a complete JSON value was parsed and **trailing bytes follow** (the F1 class) — **tolerated with a LOUD warning** | **NO** — never a write target |
| `truncated` | no complete JSON value could be parsed; the content ends mid-document | NO |
| `unbalanced` | structural imbalance detected by the fallback counter (which skips string literals + escapes) | NO |
| `unavailable` | the validator could not run (interpreter missing / timed out) ⇒ verdict **UNKNOWN**; never reported as a content verdict | NO |

⇒ **Never a wrong target; never a silent accept.** `ok-with-trailing-bytes` is the tolerated class: the **valid prefix is used**, the trailing bytes are **reported** (count + first/last bytes), and the reader says **which check** it ran.

> ## ⚠ (C3) THE PRECEDENCE — ONE RULE, AND **EOF-IN-STRING LIVES INSIDE IT**
>
> An earlier draft said *"Primary: a REAL JSON parse … Fallback only: the bracket counter"* while the T-table expected **T2 → `ok-with-trailing-bytes`** and **T3 → `unbalanced`**. **Under that "primary" rule BOTH resolve to `ok-with-trailing-bytes`** — and the **EOF-in-string ⇒ REFUSE** rule had **no defined token** at all (it could have been `truncated`, `unbalanced`, or `unavailable`). **With no precedence, pin 3 ("a family that disagrees is a FAIL") fails on the plan's own matrix.** ⇒ **THE PRECEDENCE, binding, in this order:**
>
> | # | check (in this order — first match wins) | fires ⇒ verdict |
> | --- | --- | --- |
> | **P1** | **AVAILABILITY** — the validator cannot run (interpreter missing / watchdog fired / timeout) | **`unavailable`** — verdict **UNKNOWN**; never reported as a content verdict |
> | **P2** | **REAL JSON PARSE of the longest valid prefix** — a complete value is found | **`ok`** (zero trailing bytes) · **`ok-with-trailing-bytes`** (trailing bytes present — count + first/last bytes reported) |
> | **P3** | no complete parse ⇒ **EOF WHILE INSIDE A STRING LITERAL** | **`truncated`** — *an unterminated string is a truncation, whatever its bracket count says* (**the X1 rule lives HERE**) |
> | **P4** | no complete parse ⇒ **string-aware structural imbalance** (unclosed opener / unmatched closer) | **`unbalanced`** |
> | **P5** | no complete parse, structurally balanced, but not a document | **`truncated`** |
>
> **Consequences, stated:** (i) **the parse decides `ok` / `ok-with-trailing-bytes`**; (ii) **the string-aware scan classifies only the NO-COMPLETE-PARSE case** — so it can never override a successful parse; (iii) **EOF-inside-a-string is `truncated`, by rule, inside the table** — not beside it; (iv) **`unbalanced` survives** for the unmatched-closer-with-no-parse case (P4) and is **not** retired.
>
> **THE TOKEN, NOT THE rc, IS THE PARITY SURFACE (C3).** The five tokens have **no transport** across the launcher's **3-value rc** (`launcher.sh:676-686`: `0` = ran + success, `1` = ran + content verdict, `2` = validator **unavailable**; normalised at `:759-762`) or the python exit codes (`journal_splice.py:30-33`: `0` / `1` / `78` / `2`). ⇒ **each lane must emit the TOKEN** (on stdout, or via an explicit token-mapping function); the rc stays a coarse transport. **The cross-family pin asserts TOKEN equality, never rc equality.**

**Replacement — two lanes, one vocabulary:**

| lane | sites | replacement |
| --- | --- | --- |
| **python readers** (daemon family + the shell lane's python helper) | `scripts/upgrade/journal_read.py` (`_balance_scan:150`, `cmd_verify:187`), `daemon/tools/upgrade_journal.py:275 journal_read`, `scripts/upgrade/journal_splice.py:269 _read_journal` | **Primary: a REAL JSON parse of the longest valid prefix** — add `import json`; scan backwards for the last position yielding a complete parse; **ignore trailing bytes** but **report** them. **Fallback only:** the bracket counter, **string-literal- and escape-aware**, still distinguishing "truncated" from "trailing garbage". |
| **shell lane — the ENTIRE `lib.sh` reader CHAIN (C4 — all three were ABSENT from this table)** | **`journal_read` (`lib.sh:1730`) → `_journal_read_fallback` (`:1697`) → `_journal_read_legacy` (`:1656-1694`)** — the third is a **per-character bash walk**; the second is the size-guarded dispatcher (`:1699` `wc -c`, `:1701` the guard); the first is the public entry. **They return rc/stdout, NOT a token.** | **must adopt the shared verdict vocabulary OR be retired.** It is a **balance-scan reader** with the **same string-naive blindness**; leaving it unfixed leaves a **second, unpatched verdict path that disagrees with the first** — i.e. the exact cross-family disagreement §3.1 exists to eliminate. *(The O(N) helper's absence is a real path: `lib.sh:1703` refuses outright when the journal is ≥ the guard and the helper is unavailable; below the guard it runs `_journal_read_legacy` under a bounded budget, `lib.sh:1705-1710`.)* |
| **launcher reader** (NO python) | `launcher.sh:804 _js_json_sub`, `launcher.sh:1119` (tail scanner), `launcher.sh:949 _js_journal_read` | **Pure-awk string-aware extraction** (quote-state machine; unescaped `"` toggles; `\\` consumes the next char) so brackets inside string literals do **not** affect depth. The launcher can never do a full JSON parse — its guarantee is **structural** (balanced + string-aware + no trailing bytes), stated as such. |

**THE FIXTURES THAT MUST PASS (v4.1 — the class, not "braces in strings"):**
- **F1** — the real torn shape (a complete valid JSON prefix **+** an orphaned `, {row}]` tail) ⇒ every reader returns `ok-with-trailing-bytes` with the same valid prefix, and **every writer refuses to promote a candidate of that shape** (§3.3).
- **F2 — RECLASSIFIED: the defect class is "an UNCLOSED bracket inside a quoted string."** The suite MUST carry:
  - **F2-a — ROW 72's ACTUAL BYTES** — the history row whose **string is CLOSED but whose content was cut so the `[` inside it never closes** (239 chars, 1 `[` / 0 `]`; 165 bracket-bearing strings in that array; **39** bracket-bearing details; first divergence at **offset 20930**). **A string-aware scanner fixes this class.**
  - **F2-b — a SYNTHETIC VARIANT OF THE EOF-IN-A-STRING CLASS** — a truncation that **ALSO removes the string's closing quote**, so a string-aware scanner stays inside the string to EOF. **This class needs the EOF-in-string rule (§3.3 X1) and is NOT covered by F2-a.**
  - ⇒ **F2 is NOT a "braces inside string values" case.** That case is **RETAINED ONLY as a separate, non-substitute regression** exercising a **DIFFERENT property** (string-literal awareness — a bracket inside a string must not change the depth) and is **explicitly labelled as such**.

> **WHY A BRACES-IN-STRINGS FIXTURE WOULD HAVE PASSED AGAINST THE BROKEN WRITER (the more useful half):** a **CLOSED** bracket inside a string leaves the depth **BALANCED** ⇒ the blind counter **continues** ⇒ the extracted document comes out **VALID** ⇒ that fixture is **GREEN against the broken writer** ⇒ **VACUOUS for this defect class.** The defect needs an **UNCLOSED** bracket inside a quoted string (or a truncation that removes the string's **closing quote**) so the depth **never returns to zero** and the extent **overruns**. ⇒ **a green braces-in-strings test proves nothing about this defect**; only **F2-a** and **F2-b** can.

### 3.2 (ii) THE DURABILITY GAP — the fsync asymmetry

**Rule (every writer path):** `write tmp → verify byte count → fsync(tmp) → rename → fsync(dir)`. On any failure: unlink the tmp, leave the target **byte-identical**, return non-zero.

**Receipts — every writer path touched, one line each (path-by-path, not a summary):**

| # | path | file:line of the fsync / rename |
| --- | --- | --- |
| 1 | shell `journal_write` | `scripts/upgrade/lib.sh:1752` — `tmp="$jp.tmp.$$"` (`:1756`) → `printf > tmp` (`:1757`) → **`fsync(tmp)` before** `mv -f "$tmp" "$jp"` (`:1762`) → **`fsync(dir)` after** the rename (dir = `$(dirname "$jp")`) |
| 2 | shell `journal_write` short-write check | `scripts/upgrade/lib.sh:1757` — verify bytes written == intended length (today only the exit status is checked) |
| 3 | python splice `_atomic_write` | `scripts/upgrade/journal_splice.py:319` — `open(tmp,"w")` (`:331`) → **add `os.fsync(fh.fileno())` before** `os.replace(tmp, jp)` (`:341`) → **add `os.fsync(dirfd)` after** the rename (the docstring at `:41`/`:320` currently says "NO fsync") |
| 4 | python splice short-write check | `scripts/upgrade/journal_splice.py:329-333` — verify `len(serialized.encode())` == bytes written |
| 5 | launcher `_js_journal_write` | `launcher.sh:1034` — `tmp="$jp.tmp.$$"` (`:1036`) → `printf > tmp` (`:1037`) → `mv -f "$tmp" "$jp"` (`:1041`). **RULED (2026-12-01, re-ruled v4 — see the ruling note below): NO fsync here.** |
| 6 | launcher short-write check | `launcher.sh:1037` — verify the byte count (pure shell, no new binary) |
| 7 | daemon `journal_write` | `daemon/tools/upgrade_journal.py:695` — file fsync already present (`:728`) → **add the directory fsync after** `os.replace(tmp, jp)` (`:729`); keep the file fsync |
| 8 | daemon short-write check | `daemon/tools/upgrade_journal.py:724-728` — `fh.write` + `os.fsync` already; add an explicit length check on the serialised payload |
| 9 | tmp-name uniqueness | `scripts/upgrade/lib.sh:1756`, `launcher.sh:1036` — `tmp="$jp.tmp.$$"` → `tmp="$jp.tmp.$$.$BASHPID.$RANDOM"` (the `$$`-in-subshell collision hazard) |
| 10 | **the sidecar** (§3.5.1b) | new file — the same discipline as (1): tmp → byte-count → fsync(tmp) → rename → fsync(dir) |
| 11 | **daemon boot fsyncing rewrite** (below) | `daemon/tools/upgrade_journal.py:695 journal_write` — the daemon lane performs **one fsyncing whole-document rewrite per boot**, making the launcher's boot row durable. **✅ (v4.8) THE SITE NOW EXISTS (slice 2a): `daemon/api.py:3943-3961` — the lifespan boot block calls `fsync_journal_boot(upgrade_install_dir)` ONCE PER BOOT, try/except-wrapped** (a boot-time failure must not stop the boot). **(N2) IT MUST RUN INSIDE THE DAEMON PROCESS, AFTER the launcher row exists:** the launcher writes its row at `launcher.sh:4645`, before `resolve_binary` (`:4648`) and before any daemon exists, so the daemon-side rewrite is the **first** writer that can fsync it. |

**LAUNCHER-FSYNC RULING (binding; re-ruled 2026-12-01, corrected in v4) — do NOT add `sync` or `dd conv=fsync` to `launcher.sh`.**

> ⛔ **THE BUDGET REASON IS WITHDRAWN (v4 correction).** An earlier wording in this plan argued the launcher's journal write risks the **120 s boot SLO**. **That is imprecise and is withdrawn.** The launcher's journal write runs at **`launcher.sh:4645`** — **BEFORE `resolve_binary` (`:4648`)** and **before the daemon process exists** — while `boot_epoch` is captured by the **daemon** (`daemon/api.py:1172-1174`, `daemon/manager.py:1608-1611`). ⇒ **it spends NO budget of the 120 s boot SLO** (`daemon/constants.py:228 READINESS_BOOT_WARM_WINDOW_S: float = 120.0`, with the Emperor's rationale at `:192-227`; `config.yaml:600-602`; pinned by `tests/unit/services/test_readiness_boot_window.py:100-104`). It spends only the **launcher's pre-boot wall clock**, which the harness counts solely as an explicitly-labelled **UPPER BOUND** (`scripts/soak/engine_pilot_orphan_soak.py:808-816`).

**The SURVIVING reasons for "no `sync`, no `dd conv=fsync`"** are therefore, exactly and only:
1. **launcher purity** (R-08 / the P-31 static pin at `tests/packs/promote_handback_halt_serving_green_test.sh:876-912`) — P-31 stays green with **NO baseline relaxation**;
2. **`sync` flushes the whole filesystem** as a global side effect on a **co-tenant host**;
3. **the residual is already bounded by ext4/ordered** (see G9, §4).

⇒ **The launcher keeps atomic rename + validate-before-promote and stays fsync-free and python-free.** The durability of the launcher's boot row is delivered by the **next fsyncing writer** — the daemon lane performs **one fsyncing whole-document rewrite per boot** (row 11) so that row becomes durable.

**Note on the shell fsync (rows 1-2):** the shell paths live in `lib.sh`, which **already requires python3 ≥ 3.7** for the write path (`lib.sh:1900 _splice_python_path`; the `promote.sh` floor probe) ⇒ the fsync helper may be a small stdlib-python helper, **not** a new shell idiom. This does **not** touch the launcher, which never sources `lib.sh`.

### 3.3 (iii) VALIDATE-BEFORE-PROMOTE — the invariant that would have prevented this outright

> **INVARIANT (applies to EVERY writer path, not just the launcher):** a candidate journal document is promoted over the live journal **only if it passes validation**. A candidate that fails validation **leaves the previous good journal untouched** and **must never be promoted**.

**Validation predicates** *(the FINAL set, amended by X1, is restated below with predicate 4 added — read the X1 block first)*:
1. **It parses as JSON** (full parse for the python writers; for the launcher the §3.1 **structural** equivalent: string-aware balance, the extracted value ends with its matching closer, and **no trailing bytes after the root close**).
2. **It is not structurally worse than the live one — TWO SEPARATE LEGS, with different scopes (v4.8, as implemented; the old single clause was REFUTED by slice 2a):**
   - **Leg 2a — NOT SHORTER, narrowed to the HISTORY VALUE, and EXEMPT on rotation.** The candidate's **history value** must not be shorter than the live journal's history value (a sudden collapse ⇒ a truncated extraction). **⛔ It is EXEMPT when §3.4 rotated rows out** (otherwise every launcher candidate after the first trim is materially shorter ⇒ the launcher refuses EVERY write forever ⇒ the journal freezes). **⚠ WHY THE OLD WORDING WAS REFUTED:** *"the candidate must not be shorter than the live journal's **parsed extent**"* breaks on **legitimate `in_flight → null` clears** — `launcher.sh:3307` / `:3607` / `:3669` / `:3749` / `:4487` and the daemon twin — which legitimately shrink the whole document. **As implemented: the not-shorter leg is narrowed to the history value and exempt on rotation.** ⓘ *(The C1 exemption clause was lost in the v4.6 edit and is restored here.)*
   - **Leg 2b — KEY-SET SUPERSET, applies on EVERY writer, NO exemption.** The candidate's top-level key set must be a **superset** of the live journal's (a dropped field ⇒ a bad splice). **This leg is NOT exempt** — a dropped field is still a bad splice, and a legitimate `in_flight → null` **keeps the key** (it nulls the value), so 2b is unaffected by the clears that broke 2a.
3. **The D0 signature is caught**: the extracted `history` value must end with `]` — and, in the launcher lane, the extractor must be string-aware so the overrun cannot occur at all.

| site | change shape |
| --- | --- |
| `scripts/upgrade/lib.sh:1752` | validate the candidate **before** `mv -f`; refuse ⇒ target untouched, loud refusal |
| `scripts/upgrade/journal_splice.py:319` | validate the serialised candidate (`json.loads`) before `os.replace` |
| `launcher.sh:1034` | validate the candidate **before** `mv -f` — **pure shell/awk** (string-aware structural check + "no trailing bytes" + **leg 2a** "not shorter than the live **history value**" (exempt on rotation) **+ leg 2b "the candidate's top-level key set is a SUPERSET of the live journal's" — leg 2b applies on EVERY writer and has NO exemption**) |
| `daemon/tools/upgrade_journal.py:695` | validate the candidate before `os.replace` |
| **the launcher's write-once / defer helpers (v4.8 line refs, post-slice-1): `_js_history_has_event_for_target` at `launcher.sh:2267` and `_js_history_has_defer_reason` at `launcher.sh:2388`** (they were `:1537` / `:1629` pre-slice-1) | these are the helpers behind the defer decision the size guard takes; a change to the candidate-validation path must not change **what** they decide — but **their line numbers moved**, so any plan citation to the old lines is stale |
| `launcher.sh:1189 _js_history_append` + `:804 _js_json_sub` | **D0 root-cause fix — and BOTH halves are required (X1):** **(a)** `_js_json_sub` becomes **string-aware** (pure awk: skips literals and escapes) so in-string brackets cannot move the depth; **AND (b) the EXPLICIT RULE:** **EOF WHILE INSIDE A STRING ⇒ the candidate is TRUNCATED ⇒ REFUSE the promotion** — *never* extend the extent to EOF, *never* emit a close after the document's close. **String-awareness alone is NOT sufficient** (see the X1 block below). **(c)** `_js_history_append` must **verify** the extracted `hist` ends with `]` before the `${hist%]}` strip — if not, **refuse the append**; **(d)** the extracted `hist` must be **structurally closed** — see **FIX 6**. ⛔ **(LIVE ITEM) THE `%]` GUARD ALONE IS INSUFFICIENT:** a **prefix+fragment slice may itself end with `]`** (the fragment's own closer!) ⇒ the guard would pass. **The guarantee is a CONJUNCTION, never one guard:** **(string-aware extractor) ∧ (`%]` guard) ∧ (whole-document validation)**. Stated as a conjunction everywhere it is cited. |
| `scripts/upgrade/journal_splice.py:269` / `daemon/.../upgrade_journal.py:275` | a torn input must **refuse the write** (already true: exit 78 / `JournalTorn`) — keep, and name the **trailing-bytes** shape in the verdict vocabulary. **⚠ (v4.8) THE DOCUMENTED DIVERGENCE BETWEEN THE LANES IS INTENTIONAL — a POSTURE difference, not a bug:** the **splice lane REFUSES** on torn input (**ceremony posture** — a ceremony must never write over a ledger it cannot read), while the **daemon lane WARNS and PROCEEDS** (**repair posture** — the daemon's job is to make progress on a damaged ledger, and refusing to write would leave the damage unrepaired). **Both postures are recorded so the divergence is not "fixed" as if it were an inconsistency.** |

> ## ⚠ (C1) THE ORDERING — **TRIM → VALIDATE → RENAME**, ON ALL FOUR WRITER PATHS
>
> The carve-out above is meaningless without a stated order. **Binding, for every writer path:**
>
> | # | writer path | order |
> | --- | --- | --- |
> | 1 | **shell** (`lib.sh journal_write` `:1752`) | **trim** (§3.4 rotation, archive-first) → **validate** (§3.3, with the carve-out) → **rename** (`mv -f` `:1762`) |
> | 2 | **python splice** (`journal_splice.py _atomic_write` `:319`) | trim → validate (`json.loads` on the candidate) → `os.replace` (`:341`) |
> | 3 | **launcher** (`launcher.sh _js_journal_write` `:1034`) | trim → validate (**pure shell/awk**) → `mv -f` (`:1041`) |
> | 4 | **daemon** (`upgrade_journal.py journal_write` `:695`) | trim → validate → `os.replace` (`:729`) |
>
> **THE SEAM (no extra boot-path read, no TOCTOU):** the comparison is made against **the live document the launcher has ALREADY read** — `launcher.sh:1192` (`json="$(_js_journal_read "$jp")" || rc=$?`). **No second read is added to the boot path**, and there is **no window** between the read and the comparison. **On the FIRST write** (no live document yet) the comparison is **skipped**.
>
> **THE REFUSAL EXCEPTION MUST BE A `JournalTorn` SUBCLASS (C1).** The closer's `except` clauses are **narrow**: `except (uj.JournalTorn, OSError, KeyError) as write_err:` at **`upgrade_journal_sweep.py:2771`** and **`:2909`**. A refusal raised as a **bare `Exception`** (or a new unrelated class) would **escape both** ⇒ the **`journal_write_failed` disposition** and the **M5 latch** would be **lost**, and the closer would crash instead of deferring. ⇒ **the refusal type MUST derive from `JournalTorn`** (e.g. `class JournalCandidateRefused(JournalTorn)`), so it fits the existing narrow handlers with **no change to the closer's `except` lines**.

**Acceptance:** a write that would produce a malformed document leaves the previous journal **byte-identical**, produces **no** partial file in the journal’s place, and emits a loud refusal. **This makes the tear class impossible going forward, regardless of which writer or extractor bug is involved.**

> ## ⚠ (G) X1 — THE SINGLE MOST LOAD-BEARING RE-READ: **STRING-AWARENESS ALONE DOES *NOT* FIX THE OVERRUN.**
>
> **An earlier draft promised only *"becomes string-aware … so it cannot overrun"*. That is INSUFFICIENT for the corrected mechanism.**
>
> **THE HOLE:** if a truncation removes the string's **CLOSING QUOTE**, a **string-aware** scanner stays **"inside a string" all the way to EOF** and overruns **IDENTICALLY** — it simply never sees the quote that would end the literal. The string-awareness fixes *in-string brackets*; it does **not** fix *unterminated strings*.
>
> **⇒ BOTH are required, and the second is an EXPLICIT RULE, not a property:**
>
> | # | requirement | why it is needed |
> | --- | --- | --- |
> | **(a)** | the extractor/scanner is **string-aware** — it skips literals and escapes | fixes the **in-string bracket** case (the 165 brackets, offset **20930**) |
> | **(b)** | **EOF WHILE INSIDE A STRING ⇒ the candidate is TRUNCATED ⇒ REFUSE the promotion.** **Never extend the extent to EOF; never emit a close after the document's close.** | fixes the **unterminated string** case — a truncation that removes the closing quote. **Without (b), (a) alone overruns the same way.** |
>
> **AND the validate-before-promote gate must ALSO reject a candidate whose PARSE ENDS INSIDE A STRING** (predicate 4, added below) — the gate is the second net, not a substitute for the extractor rule.
>
> **ASSERT IT AT THE NATURAL BOUNDARY:** the pin must exercise **the first blind-vs-string-aware divergence at absolute offset 20930** in the real fixture **F2-a** (ROW 71's actual bytes) — *and* a **synthetic variant whose string's closing quote is removed** (F2-b), because only the second proves (b) is actually implemented rather than assumed.

**Validation predicates (amended by X1 — predicate 4 is NEW):**
1. **It parses as JSON** (full parse for the python writers; for the launcher the §3.1 **structural** equivalent: string-aware balance, the extracted value ends with its matching closer, and **no trailing bytes after the root close**).
2. **It is not structurally worse than the live one — TWO SEPARATE LEGS, with different scopes (v4.8, as implemented; the old single clause was REFUTED by slice 2a):**
   - **Leg 2a — NOT SHORTER, narrowed to the HISTORY VALUE, and EXEMPT on rotation.** The candidate's **history value** must not be shorter than the live journal's history value (a sudden collapse ⇒ a truncated extraction). **⛔ It is EXEMPT when §3.4 rotated rows out** (otherwise every launcher candidate after the first trim is materially shorter ⇒ the launcher refuses EVERY write forever ⇒ the journal freezes). **⚠ WHY THE OLD WORDING WAS REFUTED:** *"the candidate must not be shorter than the live journal's **parsed extent**"* breaks on **legitimate `in_flight → null` clears** — `launcher.sh:3307` / `:3607` / `:3669` / `:3749` / `:4487` and the daemon twin — which legitimately shrink the whole document. **As implemented: the not-shorter leg is narrowed to the history value and exempt on rotation.** ⓘ *(The C1 exemption clause was lost in the v4.6 edit and is restored here.)*
   - **Leg 2b — KEY-SET SUPERSET, applies on EVERY writer, NO exemption.** The candidate's top-level key set must be a **superset** of the live journal's (a dropped field ⇒ a bad splice). **This leg is NOT exempt** — a dropped field is still a bad splice, and a legitimate `in_flight → null` **keeps the key** (it nulls the value), so 2b is unaffected by the clears that broke 2a.
3. **The D0 signature is caught**: the extracted `history` value must end with `]` — and, in the launcher lane, the extractor must be string-aware **and** EOF-inside-a-string must refuse (X1).
4. **(X1, NEW) The candidate's parse must NOT end inside a string literal** — a parse that ends mid-string is a **truncated** candidate, whatever its bracket balance says. **REFUSE the promotion.**

**Acceptance (restated with X1):** a candidate whose parse ends inside a string **must never be promoted** — in either lane, at any writer. **The 03:16:18.246Z shape must be unreachable by construction, not by luck.**

### 3.3b (new in v4) FIX 5 – FIX 8 — the four fixes the byte adjudication makes mandatory

> **THE FIX FAMILY, MAPPED (N1 — nothing is renumbered):** **FIX 1** = the reader replacement (**§3.1**) · **FIX 2** = fsync temp+dir on every writer path (**§3.2**) · **FIX 3** = validate-before-promote (**§3.3**) · **FIX 4** = bounded history + rotation (**§3.4**) · **FIX 5–FIX 8** = this section. The family is FIX 1–8; only 5–8 needed their own enumeration.

| id | fix | site | change shape | why (measured) |
| --- | --- | --- | --- | --- |
| **FIX 5** | **the size guard must cover the history-APPEND path, and must compare BYTES** | `launcher.sh:3560-3592` (the guard) + `:2867` (the append path → `_js_history_append`); `jsize="${#json}"` at **`launcher.sh:3551`** | the guard currently covers **only the rollback path** — the exact write it exists to prevent. Extend it to the append path, and compare **`wc -c`** (bytes) instead of `${#json}` (characters). Fix the **wrong `"B"` label** (the current message prints a *character* count under a byte label). **PLUS the binding: A SIZE GUARD MUST NEVER BE THE REASON A RECOVERY PATH DECLINES** (§3.5.1). | §1.2 defect 4 + the **03:16:15Z receipt** (journald `launcher.sh[1589925]`): the guard **declined the launcher's ROLLBACK branch three seconds before the corruption**; the append path it never covered then wrote the wrong document; and the number it compared was a **character** count (**173 562**) for a **173 988-byte** file ⇒ **under-report = 426 B (byte−char delta at this composition)** ⇒ effective threshold **≈ 98 730 B** — **composition-dependent, NOT a constant**. |
| **FIX 6** | **never emit an array/object close after the document's existing close** | `launcher.sh:1189 _js_history_append` (the `new="${hist%]}, {…}]"` construction) + `launcher.sh:1034 _js_journal_write` | a **structural guard on the candidate**: the candidate must contain **no closer after the document's root close** (the stray `]` at byte **174 348** is the observed instance). Today the write **succeeds** with that stray closer and the file's depth only goes negative at the very end — which is why every *prefix*-shaped reader saw "clean". | §1.4: the stray `]` is the **first negative depth (-1)**; it is the **signature** of the D0 defect and is detectable without a full parse. |
| **FIX 7** | **the regression fixture must be the DEFECT CLASS — an UNCLOSED bracket inside a quoted string** | `tests/test_launcher.sh` (`:524-544` sweep-defer contract) + the new `tests/packs/journal_tear_injection_unit_test.sh` (§5.4) | the suite MUST carry **(a) ROW 72's ACTUAL BYTES** — the history row whose **string is CLOSED but whose content was cut so the `[` inside it never closes** (239 chars, 1 `[` / 0 `]`; 165 bracket-bearing strings in that array; the real case has **39** bracket-bearing details; first blind-vs-string-aware divergence at **absolute offset 20930**) — **and (b) a SYNTHETIC VARIANT OF THE EOF-IN-A-STRING CLASS** (a truncation that ALSO removes the string's **closing quote**, so a string-aware scanner stays inside the string to EOF). ⚠ **v4.8 (slice 1 refuted the earlier framing):** (a) and (b) are **DIFFERENT CLASSES** — a string-aware scanner **fixes (a)** (the string is closed; only its content was cut), while **(b) needs the EOF-in-string rule**. **Both are required, and neither substitutes for the other.** **NOT a braces-in-strings case.** **A CLOSED bracket inside a string leaves the depth BALANCED ⇒ the blind counter continues ⇒ the extracted document comes out VALID ⇒ a braces-in-strings fixture is GREEN AGAINST THE BROKEN WRITER and therefore VACUOUS for this defect class.** A braces-in-strings case is retained ONLY as a **separate, non-substitute** regression for string-literal awareness, and is labelled as such. | §1.3 + §3.1: 39 bracket-bearing details; 165 in-string brackets; first divergence at offset 20930. A fixture with *balanced* in-string brackets **passes** the old counter and reproduces nothing. |
| **FIX 8** | **the trigger row was persisted TRUNCATED mid-string — a DATA-side defect** | the **writer** that persists `executor_exit` rows (the `argv=[…]` material) — `daemon/services/upgrade_journal_sweep.py` row class / the launcher twin that emits it | **✅ RATIFIED (v4.5 — a DECISION, not a recommendation):** the trigger row's truncated-mid-string persistence is closed by **(I) the validate-before-promote PREDICATE** (§3.3 predicate 4 — a candidate whose parse **ends inside a string** is **REFUSED, never promoted**) **PLUS (II) the string-aware extractor with the EOF-in-string rule** (§3.3 X1). ⇒ **NO separate data-side migration is required in this lane**, and **no "the writer must not persist a truncated detail" work item is carried** out of this plan. *Why this is sufficient:* the failure was that a malformed row could (a) steer an extractor and (b) land a wrong document — **both are guaranteed impossible at the writer/validator layer**, which is exactly where the failure occurred. *A `detail_truncated: true` marker remains a legitimate FUTURE option; it is **not required** and is **not** in §9.* | §1.3 + the trigger chain: the row was written **before** the incident (2026-11-20) and lay dormant for **11 days** until the sweep's blind extractor met it. Both the *producer* and the *consumer* were wrong. |

> **HOUSE PRECEDENT — the character-vs-byte class, searched (the brief asked for it; here is the honest answer).**
>
> **Searched:** every `${#var}` in the repo's shell (`scripts/`) and in `launcher.sh`, filtered against byte-denominated constants, plus every digest path in the repository.
>
> **FOUND — two sites, BOTH in the launcher, and BOTH the same defect:** `launcher.sh:3551` (`jsize="${#json}"` vs `SWEEP_JOURNAL_SIZE_GUARD_BYTES`) and `launcher.sh:4134` (`local pjsize="${#json}" pjguard="${SWEEP_JOURNAL_SIZE_GUARD_BYTES}"`). **These are the ONLY character-count-vs-byte-threshold comparisons in the repository.**
>
> **THE CORRECT PATTERN ALREADY EXISTS — ONE FILE OVER:** the shell lane's own size guard measures **BYTES** — `scripts/upgrade/lib.sh:1699` `size="$(wc -c < "$jp" …)"`, compared at **`lib.sh:1701`** against the **SAME constant** `JOURNAL_SIZE_GUARD_BYTES` (**`lib.sh:1587`** = 98 304). ⇒ **the two lanes of the same house implement the same threshold against the same constant in DIFFERENT UNITS** — the shell lane byte-correct, the launcher character-based. **That contrast is the in-repo precedent to cite.**
>
> **NO digest-tooling precedent exists.** Every digest path in the repository is byte-exact by construction — `hashlib.sha256(path.read_bytes())` (`daemon/repositories/pok/repository.py:144`, `scripts/pok_gate_prompt_mutations.py:90`, `scripts/pok_librarian_mutations.py:149`, `daemon/plugin_subsystem/sync_runner.py:1209`, `daemon/plugin_subsystem/sole_writer_gate.py:309`) and `hashlib.sha256(intended_bytes)` (`daemon/tools/filesystem.py:2898`). **No digest in this repository compares a character count against a byte limit.** *Stated plainly rather than inventing a precedent.*

### 3.4 (iv) BOUNDED HISTORY — **THE TRIM MUST ROTATE, NOT TRUNCATE** (binding rotation — Ari, 2026-12-01 08:55Z)

> **THE ROTATION BINDING (replaces every earlier "drop/truncate" wording in §3.4, §3.4.1 and §3.4.2).**
>
> **Every trim — the first and every later one — writes the DROPPED rows to a dated, atomically-written ARCHIVE file BEFORE removing them from the live document.**
>
> | element | value |
> | --- | --- |
> | **archive path** | **`releases/journal-history/<UTC-ts>.<NNNNNN>.json`** — **UNIQUIFIED + CLAIMED EXCLUSIVELY** (v4.10: `daemon/tools/upgrade_journal.py:1031` builds `{ts}.{seq:06d}.json` and `:1034` claims it with `O_CREAT \| O_EXCL`; the launcher twin uses `noclobber` — `launcher.sh:1796-1805`. **The fixed-width suffix keeps the "newest by name" selectors' PURE LEXICAL ordering** — `:1018-1021`) |
> | **write discipline** | **the SAME as the journal** — temp + **fsync(temp)** + **rename** + **fsync(dir)** (§3.2 row 10) |
> | **per-file size (MEASURED, first archive)** | **109 062 B (≈ 106.5 KiB)** — **measured, not estimated:** the **384** rotated entries serialised as a compact JSON array = sum-of-entries **108 677 B** + **383** separators + **2** brackets |
> > **(Opt 4) THE "~220 KB" FIGURE IS A LEGACY-WALK *TIME* CLIFF, NOT A BYTE GATE — CITED from the source comments, not re-derived by measurement.** `launcher.sh:956` (*"25.2 s measured @ 37 KB, **~31 min extrapolated @ 215 KB**"*) and `lib.sh:1551` (*"the 2026-10-28 preflight called `journal_read` on a **455,783-byte** journal and burned **37 min** of 100 % CPU"*) are **quadratic-time** measurements of the **legacy per-character walk**. **The only BYTE cliff in the system is 98 304 B** (`lib.sh:1587`, `launcher.sh:145`). ⇒ **the legacy-walk cost is the reason the legacy path must GO, not be re-labelled.**

| **per-file size (LATER trims)** | **bounded by the byte ceiling** — each later trim carries **the OVERFLOW past 65 536 B, not the whole journal** ⇒ tens of KB, never 100 KB again at the observed write rate |
> | **retention default** | **KEEP THEM.** The archives **ARE** the audit trail. **The Emperor may rule otherwise, but the default must not be "discard".** |
> | **recovery rung** | **AFTER the sidecar, never before it** — the rollback resolution may consult the **NEWEST archive** **only** when the journal is torn **and** the sidecar is absent/unusable (§3.5.2 rung table: **R-ARCH**, last before R-DISK). **⚠ (v4.9, slice 2b) THE ARCHIVE CARRIES HISTORY ROWS ONLY — NOT `in_flight` facts.** The rollback facts are **DERIVED** from those rows (the newest `sweep`/`rollback`/`promote` rows name the target and the displaced version). **And `quarantined` is UNDERIVABLE from an archive ⇒ it is UNKNOWN** — which **MUST FAIL CLOSED**, and **must NEVER be laundered to `[]`** (an empty quarantine set would let the resolver roll back ONTO a quarantined release). |
>
> **THE FOUR CONSEQUENCES (binding, all four stated):**
>
> **(a)** the **live ceiling stays at 65 536 B** — **far below the launcher's ~220 KB scan cliff**, which is the **generator's enabling condition** — and the **400-entry ceiling is the SECONDARY guard**, **exactly as measured** (§3.4.1).
> **(b)** the trim's own **audit row** — **a journal history entry (`history_rotated`) that is INSIDE the kept set**, written last, ts = the trim instant — records the **ARCHIVE PATH**, the **row count**, the **date range** and the **reason** ⇒ **the audit trail records its own ROTATION, not its own truncation.** **The final document (kept rows + the audit row) must be within BOTH ceilings in ONE write** (§3.4.2's derivation).
> **(c)** the archives are **read-only artifacts with their own retention rule** — **DEFAULT: KEEP THEM** (they ARE the audit trail); the Emperor may rule otherwise, but the default must not be "discard".
> **(c′) LAUNCHER ARCHIVE DURABILITY — RESOLVED BY RULING (v4.8):** the **launcher** cannot fsync its own archive (R-08 purity, P-31). **The launcher's archive durability is delivered by the DAEMON'S PER-BOOT FSYNCING REWRITE** (`daemon/api.py:3943-3961` → `fsync_journal_boot(upgrade_install_dir)`, §3.2 row 11). **The residual window is therefore: TRIM → NEXT DAEMON BOOT** (bounded by the daemon's restart interval, not by the launcher's write). **Recorded in G9 as well.**
> **(d)** the archive must be **RECOVERABLE BY THE ROLLBACK PATH if the journal is torn** — the rollback resolution may consult the **NEWEST archive** **as a LAST RUNG AFTER the sidecar, never before it**. **⚠ (v4.9) THE ARCHIVE CARRIES HISTORY ROWS ONLY — the rollback facts are DERIVED from those rows, and `quarantined` is UNDERIVABLE ⇒ UNKNOWN ⇒ FAIL CLOSED (never laundered to `[]`).** *(The earlier phrasing "consult the NEWEST archive for the `in_flight` facts" is **WITHDRAWN** — the archive does not carry `in_flight` facts.)*

**THE RETENTION (binding numbers — the Emperor's ruling is requested on the audit-trail change, flagged below):**

| knob | value | rationale |
| --- | --- | --- |
| **entry ceiling** | **400** history entries | the incident file held **625**; 400 keeps the full ceremony evidence of the current + previous ceremonies while bounding the file. **SECONDARY guard — the byte ceiling binds first (§3.4.1).** |
| **byte ceiling** | **65 536 B (64 KiB)** of the whole document | deliberately **below** `JOURNAL_SIZE_GUARD_BYTES` (98 304 B, `lib.sh:1587`) so the launcher's size-guard branch (§3.5.1) never trips on a journal we control. **PRIMARY guard.** |
| **row-class cap** | `executor_exit` log tail **4 096 B → 1 024 B** | `daemon/services/upgrade_journal_sweep.py:208 _LOG_TAIL_MAX_BYTES`. ⚠ **(Opt 2) THE EARLIER RATIONALE ("the largest row class") IS FALSE — measured on the incident file:** `executor_exit` is **1 row / 1 394 B (0.8 %)**. **The largest class by bytes is `mcp_server_state` — 160 rows / 22 982 B.** **The largest per-row is `watchdog_probe` — 18 rows × ~1 161 B (20 900 B).** ⇒ **this one row-class lever moves the projection by ZERO entries.** It is kept as **hygiene**, not as a sizing lever; **a `watchdog_probe` tail cap is the lever that would actually move the number** (18 × ~1 161 B → a 1 024 B cap saves ~2.5 KB). |

#### 3.4.1 RECONCILE THE TWO CEILINGS — which binds first (binding addition 2)

**Measured on the incident file** (the pre-write document: 625 entries, 173 988 B; **non-history overhead = 8 758 B** — the compact re-serialisation with the history field omitted; *the raw file reads 8 770 B because its non-value slice still carries the `"history":` key (10 B) + its space (1 B) + its comma (1 B) = the **12 B** delta*; history value **165 218 B** (raw); **measured** mean entry size **263.3 B** compact):

| ceiling | kept entries | resulting document size | verdict |
| --- | --- | --- | --- |
| **byte ceiling 65 536 B** | **243 entries in the file** = 242 history + 1 audit | **65 502 B** (+1 newline = 65 503 B) | **BINDS FIRST** |
| **entry ceiling 400** | **399 history + 1 audit = 400 entries in the file** (v4.10: the as-landed ceiling **RESERVES the audit row** — `trial_rows + 1 <= JOURNAL_ENTRY_CEILING`; this row previously read 400 + 1 = **401** entries) | **105 648 B** (MEASURED at the pre-fix **401-entry** form — **NOT re-measured** at 399 + 1) | **60 % OVER the byte ceiling** ⇒ the entry ceiling can never be reached before the byte ceiling trips |

> **(Opt 3) THE 98 304 B DEPENDENCY, STATED EXPLICITLY:** at the **entry ceiling** (400 entries as settled — **399 history + 1 audit**; the figure below was measured at the **pre-fix 401-entry** form) the document is **105 648 B** by the pinned method (audit row included) (**105 569 B** as-written on the raw slice — the ~150 B delta is the same formatting variance as the overhead clause) — i.e. **ABOVE the 98 304 B launcher guard**. **That outcome is avoided ONLY because the byte ceiling binds first.** If the entry ceiling were ever raised, or the byte ceiling lowered, the 400-entry document would **cross the guard** and re-park the launcher's recovery path (G13). **The two ceilings are not independent — the byte ceiling is what keeps the entry ceiling safe.** (This is also the I7 finding.)

⇒ **The byte ceiling binds first; the entry ceiling is a SECONDARY guard.** The plan therefore states **one** effective retention, not two numbers implying different retentions:
**EFFECTIVE RETENTION = the newest entries that fit in 65 536 B **including the trim's own audit row** — measured at **243 entries in the file** = **242 history rows + 1 audit row** for the incident file's entry-size distribution (the audit row's 216 B is reserved before the keep is computed — §3.4.2's derivation).
**Is that "generous" against observed write volume?** The incident file accumulated **625 entries over 12.963 days** (oldest kept-back row `2026-11-18T04:08:22Z` → newest `2026-12-01T03:15:22Z`) ⇒ **48.2 entries/day**, i.e. **2.01 entries/hour**. A 243-entry window covers **≈ 5.0 days** of observed write volume — i.e. it retains the current + previous ceremonies plus a working week, and **trims roughly every 5 days** at the observed rate. **That is generous against observed volume and bounded against unbounded growth.** *(Entry-count rate is the honest measure here; byte growth is dominated by the `executor_exit` row class, which FIX 8's writer-side marker and the row-class cap (4 096 → 1 024 B) reduce.)*

**THE FIRST-WRITE TRIM MUST BE A VISIBLE, DELIBERATE ACT — AND IT ROTATES.** The trim itself leaves an **audit row** recording:
- **the ARCHIVE PATH** (`releases/journal-history/<UTC-ts>.<NNNNNN>.json`) the dropped rows were written to,
- **how many entries it rotated out**,
- **the date range they covered** (oldest dropped ts → newest dropped ts),
- **the reason** (the ceiling that bound).

⇒ **the audit trail records its own ROTATION** — nothing is silently lost: every dropped row is **archived first**, then removed.

#### 3.4.2 MEASURED — exactly how much the FIRST write after the fix trims (measured, not estimated)

> ## ⛭ THE DERIVATION — **DERIVE, DO NOT RESTATE.** Every pinned number below is re-derivable from these inputs, this rule and this arithmetic. **An implementer can build from this block without asking.**
>
> **THE TWO PINS (both fixed BEFORE the write — this is what makes the audit row non-circular):**
>
> | pin | value | why it is fixed before the write |
> | --- | --- | --- |
> | **PIN-A — the candidate** | **626 rows** = the 625 existing history rows **+ the row already appended** | the ceremony **APPENDS first, then trims** (one write, one candidate) |
> | **PIN-B — the audit row's SIZE BUDGET** | **216 B** (worst case: `dropped=` ≤ 3 digits, a full 20-char ts range, the full archive path, the full reason) | the audit row's **size** is reserved before the keep is computed, so the keep never depends on the not-yet-known content |
>
> **THE RULE (one write, one candidate):**
>
> ```
> 1. FIX the trim instant T = UTC now  →  archive path = releases/journal-history/<T>.<NNNNNN>.json
>    (T is the TRIM INSTANT, NOT the write's completion time — else the row is circular)
> 2. BUILD the candidate          : 626 rows  (PIN-A)
> 3. RESERVE the audit row         : 216 B + 1 separator  (PIN-B)
> 4. KEEP newest-first             :  keep e while  doc_bytes([e]+kept) + 1 + 216 <= 65536
>                                    → KEPT HISTORY ROWS = 242   (candidate idx 384..625)
>                                    → ROTATED              = 384   (candidate idx 0..383)
> 5. FILL the audit row            :  ts=T, event=history_rotated,
>                                    detail="dropped=384; range=<oldest rotated ts>..<newest rotated ts>;
>                                            archive=releases/journal-history/<T>.<NNNNNN>.json; reason=byte-ceiling(65536)"
>                                    → size 216 B  ≤ the 216 B reserved  ✔
> 6. WRITE the archive             :  the 384 ROTATED rows, compact array
>                                    → 108 677 (rows) + 383 (separators) + 2 (brackets) = 109 062 B
>                                    → IF THE ARCHIVE WRITE FAILS: ABORT THE TRIM, leave the live
>                                      document BYTE-IDENTICAL (never remove rows whose archive did not land)
> 7. WRITE the final document ONCE  :  242 kept history rows + THE AUDIT ROW (written LAST ⇒ it is the
>                                    newest entry in the file)   → 243 entries in the file
>                                    → 65 502 B  (+1 newline = 65 503 B)  ≤ 65 536  ✔
> ```
>
> **THE ARITHMETIC, IN ONE LINE EACH:**
>
> | quantity | derivation | value |
> | --- | --- | --- |
> | kept history rows | step 4 | **242** |
> | audit rows in the file | step 5 (one, written last) | **1** |
> | **entries in the final file** | 242 + 1 | **243** |
> | **ROTATED (archived)** | 626 − 242 | **384** |
> | **final document bytes** | step 7 | **65 502 B** (+1 = **65 503 B**) |
> | **archive bytes** | 108 677 + **383** separators + 2 brackets | **109 062 B** |
> | rotated range | candidate idx 0 → 383 | `2026-11-18T04:08:22Z … 2026-11-26T00:59:14Z` |
> | oldest KEPT history row | candidate idx 384 | `2026-11-26T00:59:55Z` |
> | **newest entry in the file** | the **AUDIT ROW** (written last; ts = T) | `history_rotated` @ `2026-12-01T03:16:17Z` |
> | the ceiling that binds first | 65 503 ≤ 65 536 ✔, while the entry-ceiling variant (400 entries as settled — 399 + 1; 105 648 B measured at the 401-entry form) is ✘ | **byte ceiling** |
>
> ⚠ **SEPARATORS ARE N−1, NOT N.** An array of **384** elements has **383** separators — the Leader's ruling phrasing *"384 rows + 384 separators + 2 brackets"* is **off by one**; the true archive size is **109 062 B** (108 677 + 383 + 2), not 109 063. **Stated rather than adopted** — this is exactly the ±1 class this block exists to kill.
>
> **⏱ THE ±1 HISTORY (N7) — why the number moved, so the next reader sees it:**
>
> | measurement | candidate basis | audit-row placement | kept history / entries in file / rotated |
> | --- | --- | --- | --- |
> | v4.2–v4.6 (this plan's earlier numbers) | **626** (append-then-trim) | **OUTSIDE** the kept set | 243 / 243 / **383** |
> | the approver's **244/381** | **625** (trim-then-append) | **INSIDE** the kept set | 243 / **244** / 381 |
> | **v4.7 (this block, ruled)** | **626** (append-then-trim) | **INSIDE** the kept set | **242 / 243 / 384** |
>
> ⇒ **the ±1 spread was never arithmetic error — it was TWO unpinned axes: the CANDIDATE BASIS (625 vs 626) and the AUDIT-ROW PLACEMENT (inside vs outside).** v4.7 pins **both**; every number above follows from the pins. **No future pass may change a pinned number without changing a pin here.**

**THE 625-row reference variant (trim-then-append), under the SAME rule — for comparison only:** kept history **243** · entries in file **244** · rotated **382** · document **65 525 B** (+1 = 65 526) · archive **382 rows / 108 680 B** · range `2026-11-18T04:08:22Z … 2026-11-26T00:59:13Z`. **The live path is the 626-row candidate; this row exists only to show the axis that caused the ±1.**

> **(C7) THE METHOD, PINNED IN ONE SENTENCE** — *"entries re-serialised compactly (`separators=(",", ":")`); **overhead = the non-history fields re-serialised COMPACTLY too (8 758 B — the as-written raw slice reads 8 770 B, the 12 B delta being the `"history":` key + space + comma)**; the candidate is built with the new row **ALREADY APPENDED**."* **This is the Emperor's ruling number and it must be reproducible, not approximate.** (Three earlier measurements disagreed by ±1 — 243/382, 244/381, 242/383 — because they mixed the raw slice's `", "` separators (~626 B) with re-serialised entry sizes, and because the first write **APPENDS BEFORE IT TRIMS**: the candidate is **626** rows, not 625.)

Against the **real** pre-write document (**625** entries) **plus the appended row** — the **626-row candidate** — the first write under the new bound produces:

| quantity | MEASURED value |
| --- | --- |
| **overhead** (non-history fields, as written) | **8 758 B** |
| **candidate entries** | **626** (PIN-A: 625 + the appended row) |
| **kept HISTORY rows** | **242** (candidate idx 384..625) |
| **audit rows in the file** | **1** (PIN-B: 216 B reserved; written LAST ⇒ newest entry) |
| **entries in the final file** | **243** (242 + 1) |
| entries **ROTATED OUT (archived, not discarded)** | **384** → written to `releases/journal-history/<UTC-ts>.<NNNNNN>.json` **before** removal |
| resulting document size | **65 502 B** (65 503 B with the trailing newline) |
| **oldest rotated entry** | `2026-11-18T04:08:22Z` (candidate idx 0) |
| **newest rotated entry** | `2026-11-26T00:59:14Z` (candidate idx **383**) |
| **oldest KEPT history entry** | `2026-11-26T00:59:55Z` (candidate idx **384**) |
| **newest entry in the file** | **THE AUDIT ROW** — `history_rotated` @ `2026-12-01T03:16:17Z` (the trim instant), written last |
| *(reference: the 625-row candidate — trim BEFORE append)* | *kept history 243 / entries in file 244 / rotated **382** / **65 525 B** — the OTHER axis of the ±1; see the ±1-history table* |
| **open-txn protection** (`ts >= in_flight.started_at` = `2026-12-01T03:08:55Z`) | **5** protected entries — **all inside the kept window** ⇒ the protection rule **does not change** this outcome |
| the **archive file** the trim writes | `releases/journal-history/<UTC-ts>.<NNNNNN>.json` — **384 rows**, **109 062 B (≈ 106.5 KiB)** measured (compact array: **108 677 B** of rows + **383** separators + **2** brackets), written **BEFORE** removal, journal-grade atomicity |
| the **audit row** the trim leaves | **INSIDE the kept set** — a journal history entry, event **`history_rotated`**, ts = the **trim instant**, detail = `dropped=384; range=2026-11-18T04:08:22Z..2026-11-26T00:59:14Z; archive=releases/journal-history/<UTC-ts>.<NNNNNN>.json; reason=byte-ceiling(65536)` — written **LAST** in the candidate, so it is the file's newest entry. **(N11) CITED, NOT RE-DERIVED:** the ordinary append path (`journal_history_append`, `lib.sh:1889`) performs **no trim of its own** — the only journal trim in the tree today is `daemon/mcp/init_guard.py:578` (per-server keep-last-N) — and `journal_history_append` touches `quarantined[]` **zero** times (measured by source read). **§3.4's rotation is therefore a NEW behaviour at that site, not a description of existing behaviour.** |

> ⚑ **THIS IS A CHANGE TO THE EMPEROR'S LEDGER — but it is a ROTATION, not a loss: the **384** rows are ARCHIVED to `releases/journal-history/<UTC-ts>.<NNNNNN>.json` before removal, and the archive is the audit trail's durable home.** The live file stays bounded at 65 536 B; nothing is discarded. The number above is measured from the real file and is put forward for the ruling **on the retention default** (KEEP vs prune). (The plan does **not** decide it.)

**ROTATION RULE (rotate-oldest-out, archive-first):**
- entries are rotated **oldest-first** only;
- **the archive is written and fsynced BEFORE any entry is removed from the live document** — so a crash mid-trim leaves the live file **byte-identical** and the archive **complete** (never the reverse);
- **entries referenced by an OPEN `in_flight` txn are NEVER rotated out** — i.e. every entry with `ts >= in_flight.started_at`, plus the most recent 50 entries regardless. **⚠ (v4.8) THE PROTECTION PREDICATE AS IMPLEMENTED — a ts floor plus the newest-50 blanket; the `run_id` IDENTITY IS NOT MATCHED.** The protection is therefore **time-based**, not **identity-based**: it keeps the entries at-or-after the txn's start ts, plus the newest 50, but does **not** verify that a given row belongs to that `run_id`. **This is documented at three sites** in the implementation, and the plan records it as the implemented behaviour rather than the identity-based reading it used to imply.
- the cap is enforced **INSIDE the atomic write path** (after the candidate is built, before the rename) — **never an in-place edit**;
- ⛔ **THE CONTRADICTION RESOLVED (v4.8):** an earlier draft said *"a trim failure must never fail the append"* (mirroring `init_guard.py:626-633`) **while** N4 says *"on failure the live document is left byte-identical"* — **the two cannot coexist**, and the implementation sides with **N4**. **AS IMPLEMENTED: an ARCHIVE-WRITE FAILURE REFUSES THE WHOLE WRITE and leaves the live document BYTE-IDENTICAL** (no partial append, no rotated rows without their archive). **The "trim failure must never fail the append" clause is WITHDRAWN** — superseded by N4's stronger invariant. The `init_guard.py:626-633` hygiene pattern still applies to *its* scope (a per-server trim failure inside an MCP-class append must not fail that append); it does **not** extend to the archive write.
- **(N3) THE AUDIT ROW'S MECHANISM — named, not a possibility (v4.8 correction):** the audit row is **BUILT INSIDE THE CANDIDATE** — the writer constructs the `history_rotated` entry (**`dropped=`**, **`range=`**, **`archive=`**, **`reason=`**) **as part of the candidate's history array**, appending it last, and writes the whole candidate **in ONE write**. ⚠ **It is NOT a `journal_history_append` CALL** — a separate append call would be a **second write** and would break §3.4.2 step 7's one-write requirement (and would race the rotation). The mechanism is therefore **"build the row inside the candidate"**, not "append a row".
- **(N4) ARCHIVE-WRITE FAILURE ABORTS THE TRIM:** if the archive write fails at **any** of temp / fsync(tmp) / rename / fsync(dir), the **trim is ABORTED** and the live document is left **byte-identical** — **never remove rows whose archive did not land.** This is the failure-rule form of *"the archive is written BEFORE removal"*.
- the trim inherits §3.2 + §3.3 ⇒ **atomic + durable + crash-safe + validated** — and so does the **archive** (same discipline).
- **(Opt 10) PRECEDENCE vs `init_guard.py:578`:** `daemon/mcp/init_guard.py:578 _trim_mcp_journal_history` runs a **per-server keep-last-N** trim over the **`mcp_server_state` class**, which owns **~25 % of the rows** (160 / 625 measured). **§3.4's global rotate-oldest-out WINS** — it is the outer bound and runs **last**, on the whole candidate. **Both honour the same 65 536 B ceiling**: `init_guard` narrows one class, §3.4 bounds the document. **Neither may push the document over the ceiling**, and §3.4's audit row records the **total** rotated (its own + what `init_guard` already dropped), so the audit trail is not split across two unlogged trims.

**TESTABILITY:** a test that writes past the bound and asserts the file **always parses to a complete entry** (last entry complete, no orphaned tail), with the entry count and the byte size within the bound, with the open-txn entries still present, **and with the trim's audit row present and correct** (count + range + reason).

#### 3.4.3 (v4.10) AS-LANDED ROTATION MECHANICS — the four fixes the fix round made (`373fa670d`)

> **WHAT CHANGED IN THE CODE (this plan's body must describe the code as it NOW is).** Four defects in the rotation path were found after v4.9a and fixed in **`373fa670d`** (FIX 1/3/4/5). The rules below are **as landed**. **The derivation block above is UNCHANGED** — the **byte-ceiling** axis (the BINDING one) did not move; the **entry-ceiling** axis did (§3.4.3's closing note).

| # | the defect | the as-landed rule | site |
| --- | --- | --- | --- |
| **FIX 1** | **two rotations in the SAME second could REPLACE each other's archive** — the name was `<UTC-ts>.json`, so a second rotation in the same second landed on the same path | the archive name is **UNIQUIFIED and CLAIMED EXCLUSIVELY**: `<UTC-ts>.<NNNNNN>.json` — a fixed-width zero-padded sequence, claimed with `O_CREAT \| O_EXCL` (a mere \"does it exist?\" probe is a **race**: two lanes would both see it absent and both write it); the loser simply takes the next sequence number. **The launcher twin uses `noclobber`.** | `daemon/tools/upgrade_journal.py:1031` (name) / `:1034` (exclusive create) / `launcher.sh:1796-1805` |
| **FIX 3** | **the keep set could SKIP a row** — the oldest-first walk kept every row that fit, so a row that did not fit could be rotated while an **older but smaller** row was kept ⇒ the rotated set was **not contiguous** and the audit row's `range=oldest..newest` was **FALSE** | the **`rotating` flag**: once one row is rotated, **EVERY older row is rotated too** ⇒ the keep set is the newest **CONTIGUOUS** run, \"drop-oldest only\" holds, the rotated set is contiguous, and the audit row's range is **TRUE** | `daemon/tools/upgrade_journal.py:1139` (flag) / `:1151` / `:1178` |
| **FIX 4** | **the entry ceiling did NOT reserve the audit row** ⇒ the settled document landed at **401 entries** (400 history + 1 audit) and **EVERY later write re-ran the rotation** (one row per write — a churn that was also the archive-name collision mechanism) | **the ceiling test RESERVES the audit row**: `trial_rows + 1 <= JOURNAL_ENTRY_CEILING` ⇒ the settled document is **400 entries** (399 history + 1 audit) | `daemon/tools/upgrade_journal.py:1172` / `scripts/upgrade/journal_splice.py:645` (`JOURNAL_ENTRY_CEILING = 400`) |
| **FIX 5** | **the archive could be written BEFORE the candidate was validated** ⇒ a refused candidate still left an **orphan archive** whose rows were still live | the order is **plan the rotation → build the candidate → VALIDATE → write the archive → rename**. A refusal **never lands an archive**; an archive failure leaves the live document **BYTE-IDENTICAL** (the rename never runs) | `daemon/tools/upgrade_journal.py` `journal_write`: `_apply_rotation` → `_compact_json` → `_validate_candidate` (`:1535`) → `_write_archive` → `_write_bytes_durably` |

**THE MEASURED PROOF (the fix's own evidence):** two rotations inside the same second ⇒ **2 archives, 384 + 390 rows, union 774, lost 0** — before the fix, one archive replaced the other.

**PIN-B IS NOW A FLOOR, NOT A CONSTANT (v4.10 — the derivation block's 216 B survives as the floor):** `audit_reserve = max(JOURNAL_AUDIT_RESERVE_BYTES, _compact_bytes(probe))` (`daemon/tools/upgrade_journal.py:1353-1355`; the constant is `216` in both lanes — `:996` and `scripts/upgrade/journal_splice.py:489`). The probe row is built with the **REAL** archive path — now **7 B longer** with the `.NNNNNN` suffix — so the longer name is **reserved**, not assumed. **The block's numbers (242 kept + 1 audit = 243 entries at 65 503 B) are the byte-ceiling axis and are UNCHANGED.**

**THE ENTRY-CEILING AXIS MOVED — THE BINDING AXIS DID NOT (v4.10):** the derivation block's entry-ceiling figures are the **pre-fix (401-entry) form** — 400 history + 1 audit at 105 648 B. **As landed, the settled entry-ceiling document is 400 entries** (399 history + 1 audit). **The verdict is unchanged:** the entry ceiling still **cannot be reached before the byte ceiling trips** ⇒ it remains the **SECONDARY** guard, and the two ceilings remain coupled (the byte ceiling is what keeps the entry ceiling safe). **The 105 648 B figure was MEASURED at the 401-entry form and is NOT re-measured at 399 + 1** — stated, not approximated.


### 3.5 (v) PARKED RECOVERY PATHS + **THE SIDECAR** + D3’s substrate (binding rulings)

#### 3.5.1 The parks and their minimal un-parking

| park | site | minimal change |
| --- | --- | --- |
| launcher declines to act because the journal is ≥ the size guard | `launcher.sh:4134-4144` (and the second guard at `:3567-3593`) | the size guard must **not** veto *recovery*. It may bound *how much* is read; it must not refuse the disposition. **v4: the guard must also stop measuring the append path in characters (FIX 5) — but un-parking is unchanged.** |
| **THE SIZE GUARD — as the incident's STANDING RECEIPT (binding)** | `launcher.sh:3567-3593` (the guard that fired) | **RECEIPT (PROVEN):** the guard **declined the launcher's ROLLBACK branch at 03:16:15Z** — journald `launcher.sh[1589925]`: *"journal is 173562B ≥ 98304B … CONSERVATIVE DEFER (never a rollback in this regime; the daemon-side closer parses in-process and is the only automatic rollback path)"* — **THREE SECONDS BEFORE** the 03:16:18.246Z corruption. ⇒ **BINDING (stated, because the receipt makes it a rule and not a preference): A SIZE GUARD MUST NEVER BE THE REASON A RECOVERY PATH DECLINES.** The guard may bound **how much is read** and it may refuse **a write that would exceed the bound** — it may **never** refuse a **disposition** (a rollback, a commit-and-continue, a deferral recorded out-of-band). In this incident the guard parked the launcher's rollback branch **and the daemon-side closer then had no journal to work with** — the two facts together are why nothing moved. |
| **THE SIZE GUARD — the WRONG THRESHOLD (the same receipt, second lesson)** | `launcher.sh:3551` (`jsize="${#json}"`) vs `:145` / `launcher.sh:4134` | the guard compares a **CHARACTER** count against a **BYTE** threshold: the 03:16:15 receipt reports **173 562 "B"** for a file that was actually **173 988 bytes** ⇒ **under-report = the file’s byte−char delta = 426 B at this composition** (**173 988 B vs 173 562 chars**) ⇒ effective threshold **≈ 98 730 B** — **composition-dependent, NOT a constant** instead of 98 304 B. **FIX 5** makes the guard measure **bytes** (`wc -c`) and fixes the **wrong `"B"` label**. |
| launcher declines to act because the journal is torn | `launcher.sh:3902-3908` | with §3.1/§3.3 the journal can no longer become torn from inside; **additionally**, a torn ledger must hand off to the daemon closer (which owns the health verdict) rather than silently booting on the broken `current`. |
| daemon closer cannot act (ledger torn, or health unobservable) | `upgrade_journal_sweep.py:2352`, `:2417` | a torn ledger must not disable the closer’s *request* path: the closer may record a rollback request **out-of-band** even when the journal cannot be written. |
| in-ceremony rollback cannot record its bookkeeping | `promote.sh:1269` (unchecked read), **`:1464`** (`journal_quarantine` → `journal_fail_loud` — *the approver's `:1463` is **off by one**: `:1463` is the preceding comment line, the call is **`:1464`** — measured in the same tree as the rest of §0* lib.sh:2666 ⇒ `exit 1`) | per D3: the ledger is a RECORD. An **already-decided** rollback completes (stop → repoint → hand-back) even if the journal cannot be written; the disposition is recorded **out-of-band** (§3.5.1b sidecar) and reconciled on the next boot. |

#### 3.5.1b **THE SIDECAR** — a small atomic file carrying ONLY the rollback facts

> **Binding decision (2026-12-01):** a **small atomic sidecar** carries **only** the rollback facts. **NOT a full journal copy** (unacceptable write cost — it would double the write path).

**FILE:** `$INSTALL_DIR/releases/rollback.facts.json`
*(chosen: explicit, inside `releases/` next to the journal, and **not** matched by any `releases/*.json` glob — verified: no such glob exists in `scripts/`, `daemon/`, `launcher.sh`.)*

**CONTENT (bounded, fixed schema — the rollback FACTS only):**

```json
{"captured_previous":"<ver>|null","displaced_version":"<ver>|null",
 "target":"<ver>|null","run_id":"<str>|null","started_at":"<iso>|null",
 "quarantined":["<ver>",...] | null,
 "closure": null | {"closed_at":"<iso>","actor":"<module.function>",
                    "verdict":"green"|"unhealthy"|"unobserved"|"unflipped",
                    "resolved_target":"<ver>|null,
                    "requested":"rollback"|"none"}}
```

| field | source | bound |
| --- | --- | --- |
| `captured_previous` | the flip-prep filesystem capture (`promote.sh:730` `readlink "$INSTALL_DIR/current"`), persisted **before the flip** | 1 version string |
| `displaced_version` | `in_flight.displaced_version` (`lib.sh:2007-2013`) | 1 version string |
| `target` | the promote target (`in_flight.target`) | 1 version string |
| `run_id` | the txn run id (the pipeline lock’s `run_id`, `lib.sh:2966`) | 1 string |
| `started_at` | `in_flight.started_at` | 1 ISO string |
| `quarantined` | the journal’s quarantine set (`journal_quarantine` → `quarantined[]`, `lib.sh:2471`) — **ruling C-1** | **bounded list of version strings** (cap it, e.g. 64 entries, drop-oldest) |

> ⚠ **(v4.10, AS LANDED — `4782d82ae` FIX 2) `quarantined` IS REQUIRED AS A KEY, BUT ITS VALUE MAY BE `null`.** `null` means the quarantine state is **UNKNOWN** — the **shell publisher renders UNKNOWN as `null`, NEVER `[]`** (`scripts/upgrade/lib.sh:3680-3694 _journal_facts_reset`: the reset IS \"UNKNOWN\" — `_JF_QUARANTINED_KNOWN=0`; only a LOADED sidecar or an explicit `quarantined` argument sets it back). **Every reader treats a `null` exactly as an absent key ⇒ \"unknown\" ⇒ halt `sidecar_unknown`** (the closer halts when `quarantined` is **not a list**). **Coercing `null` to `[]` would launder UNKNOWN into \"not quarantined\" — the fail-OPEN direction.** ⇒ **the fail-open laundering is CLOSED.**
>
> ⚑ **(v4.10, AS LANDED) `closure` is OPTIONAL (absent ≡ null) and its key set is FIXED** (`ROLLBACK_FACTS_CLOSURE_KEYS = {closed_at, actor, verdict, resolved_target, requested}` — schema-strict on write). **`requested ∈ {"rollback", "none"}` — and the daemon NEVER repoints** (that is the constant's own docstring, `daemon/tools/upgrade_journal.py`): the closer **RESOLVES** the target and **RECORDS** the request; **it does not execute a rollback** (§3.5.1c (ii), D5-2, §9.2).

**WRITE PATH (which functions write it, and where in the sequence):**

| # | writer | where | what it publishes |
| --- | --- | --- | --- |
| S1 | **pre-flip** — `promote.sh` at the flip-prep capture | immediately **before the flip** (next to `journal_mark_captured_previous`, `promote.sh:769-771` → `lib.sh:2081`) | `captured_previous` + `displaced_version` + `target` + `run_id` + `started_at` |
| S2 | `journal_open_txn` (`lib.sh:1993`; the **ceremony-side call** is **`promote.sh:659-661`** — `:659` the `[ fresh ]` test, `:660` the call, `:661` the warn) | **before the `journal_update` INSIDE** `journal_open_txn` | the new txn’s `target`/`run_id`/`started_at` |
| S3 | `journal_mark_captured_previous` (`lib.sh:2081`) | **before** the journal write | the captured facts |
| S4 | `journal_mark_flipped` (`lib.sh:2018`) / `journal_mark_f2_verified` (`lib.sh:2037`) | **before** the journal write | the refreshed in_flight block |
| S5 | `journal_quarantine` (`lib.sh:2471`) | **before** the journal write | the refreshed `quarantined` set (**ruling C-1**) |
| S6 | `journal_close_txn` (`lib.sh:2381`) and the daemon closer’s `journal_update_field(install_dir, "in_flight", None)` (`upgrade_journal_sweep.py:2763`) | **after** the txn closes | **remove the sidecar** (GC — see below) |

⇒ One shared helper (shell: `lib.sh`; python: `daemon/tools/upgrade_journal.py`) implements the publish/remove semantics so both lanes agree.

> ⚠ **(LIVE ITEM) THESE ARE 5 DISTINCT FUNCTIONS, NOT 6 SITES.** **S1 and S3 are CO-LOCATED** — both run at the flip-prep capture (`promote.sh:769-771` → `lib.sh:2081`), so they are one publishing act, not two. **S2 (`journal_open_txn`, `lib.sh:1993`) IS ITSELF the journal write**, so *"before the journal write"* means **"before the `journal_update` INSIDE it"** — not before the function call. Corrected count: **S1+S3 (one site) · S2 · S4 · S5 · S6 = five distinct functions.**

> ⛔ **(B) CRITICAL 1 — THE SIDECAR MUST BE SPECIFIED WHERE IT IS USED.** An earlier draft specified the sidecar as a **shell helper (`lib.sh`) + a python helper (`daemon/tools/upgrade_journal.py`)**, but the closer that must resolve a **TORN**-journal txn is **DAEMON-SIDE code** — and S6's closer path (`journal_update_field(install_dir, "in_flight", None)`, `upgrade_journal_sweep.py:2763`) **closes the JOURNAL, not the sidecar**. So the artifact whose entire raison d'être is *"resolve and close the txn **WITHOUT** the journal parsing"* was specified only where it **cannot be used**. **FIX — the daemon-side sidecar API, in the module the closer already imports (`daemon/tools/upgrade_journal.py`), with the same atomicity contract:**

| function | signature | contract |
| --- | --- | --- |
| **`read_rollback_facts(install_dir: Path) -> dict \| None`** | reads `releases/rollback.facts.json` | returns the parsed dict, or **`None`** when the file is **absent**; raises **`SidecarTorn`** when present-but-unparseable. **NEVER** raises on absence (absence is a *state*, not an error). **(N2) `SidecarTorn` DERIVES FROM `JournalTorn`** — so the closer's narrow `except (uj.JournalTorn, OSError, KeyError)` at `upgrade_journal_sweep.py:2771`/`:2909` **catches it**, preserving the `journal_write_failed` disposition and the M5 latch. If a `SidecarTorn` escapes that catch (a caller outside those two blocks), §3.5.1c **case (iii)** applies: **halt-for-human**, loud and named. |
| **`write_rollback_facts(install_dir: Path, facts: dict) -> None`** | publishes the bounded schema (§3.5.1b CONTENT) | **temp + `os.fsync(fh.fileno())` + `os.replace` + dir-fsync** — the same discipline as `journal_write` (`:695`/`:728`/`:729`). Validates the schema before replace (bounded lists, 1-version-string fields). |
| **`clear_rollback_facts(install_dir: Path) -> None`** | GC on txn close (S6) | idempotent unlink; **absent = success**. |
| **`sidecar_is_stale(facts: dict, *, now) -> bool`** | staleness predicate | implements the identity rules in §3.5.1d **(i)** — **including the on-disk-pointer rule that works WITHOUT a parseable journal.** |

**THE CLOSER'S SEQUENCE (binding, in order):**
1. **read the sidecar** — `read_rollback_facts(install_dir)`;
2. **resolve the target** — §3.5.2 rung order (SIDE → R-ARCH → R-DISK), with the **stale rules** of §3.5.1d applied **before** the target is trusted;
3. **close the txn OUT-OF-BAND** — `write_rollback_facts(...)` (or a `cleared` marker) so the closure is recorded **without the journal**;
4. **attempt the journal close only if the journal parses** — `journal_update_field(install_dir, "in_flight", None)`; on `JournalTorn`, **skip it** — the out-of-band closure already stands, and the next successful journal write reconciles.

> ⚠ **(v4.10, AS LANDED — the closer's out-of-band branch, `daemon/services/upgrade_journal_sweep.py` `_closer_close_out_of_band`):** the landed order is **read → identity → verdict → RESOLVE → RECORD**:
> 1. **read** — `read_rollback_facts(install_dir)`; **absent ⇒ `sidecar_missing`**, **torn ⇒ `sidecar_torn`** (both the loud halt);
> 2. **identity** — the on-disk `current` pointer vs the sidecar's `target`; **age ⇒ `sidecar_stale`**, **pointer / run-id ⇒ `sidecar_foreign`**; **`quarantined` not a list ⇒ `sidecar_unknown`** (fail closed);
> 3. **verdict** — **only a FLIPPED txn whose health verdict is `unhealthy` asks for a rollback** (`requested="rollback"`); an **UNFLIPPED** txn records `verdict="unflipped"` and `requested="none"`; the verdict comes from `_closer_health_verdict`, **never** from the unreadable journal;
> 4. **RESOLVE** — `rtc.resolve(..., journal_readable=False, sidecar=facts)` over the rung order (SIDE → R-ARCH → R-DISK); **anything other than `kind == "resolve"` ⇒ the loud halt** (`no_previous_release`, or the rung's own reason) ⇒ **`resolved_target = res.value`**;
> 5. **RECORD** — the sidecar is rewritten with `closure{closed_at, actor, verdict, resolved_target, requested}` ⇒ **`requested="rollback"` is a REQUEST, and NO executor lands it in this slice** — the daemon never repoints; the landing is **slice 2c** (§9.2, D5-2).

⇒ **The sidecar is now specified in the lane that must use it, in named functions, with the same atomicity contract as the journal.**

**ATOMICITY CONTRACT:** the sidecar is **always a complete, parseable JSON document** — it is written with **temp file + fsync(tmp) + rename + fsync(dir)** (the same discipline as §3.2 row 10). It is **never** spliced in place and **never** partially written. A crash leaves the previous sidecar intact.

**GARBAGE-COLLECTION RULE (it must not outlive the txn it describes):**
1. **Removed when the txn closes** (S6) — the sidecar is deleted (unlink) or atomically replaced with a `{"closed":…}` marker; either way it no longer describes a live txn.
2. **Overwritten when a new txn opens** (S2) — the sidecar always describes **at most one** txn.
3. **Stale detection on read — CORRECTED (v4.9, slice 2b):** **the RESOLVER applies NO run-id rule at all.** Identity on the unreadable path is **POINTER + AGE** (§3.5.1d (i): the sidecar's `target` must be consistent with the on-disk `current` pointer; plus the age bound). **The run-id rule lives ONLY in `sidecar_is_stale(journal_run_id=…)`** — `daemon/tools/upgrade_journal.py:2192-2198`, whose signature is `sidecar_is_stale(facts, *, now=None, live_target=None, journal_run_id=None)` — and it is a **predicate helper**, not a resolver rung. **When the journal is readable, its `in_flight`/`run_id` may be passed INTO that helper; the resolver itself never applies a run-id test.**
4. **Age expiry:** a sidecar older than the txn-window (e.g. `started_at` older than 24 h) ⇒ discarded.
5. **Never** consulted while the journal parses (see the READ POLICY).

**READ POLICY (binding):** the sidecar is read **ONLY as a fallback when the journal is unreadable**. **While the journal parses it remains THE RECORD** — the sidecar is not even read. If the sidecar is **missing**, **torn**, or **DISAGREES with a parseable journal** ⇒ **HALT for a human, exactly as today** (ruling C-2). If the sidecar is present but its **quarantine state is UNKNOWN** while the journal is unreadable ⇒ **HALT (fail closed)** — never roll back into a possibly-quarantined release (ruling C-1).

#### 3.5.1c **THE CLOSABLE-STATE INVARIANT** (binding addition 1 — Ari, 2026-12-01 07:36Z)

> **INVARIANT: NO OPEN TXN MAY DEPEND ON A JOURNAL THAT CANNOT BE PARSED.**

**The rule the refusal path must satisfy.** A writer that **refuses** to write (because the candidate failed validation, or because the journal is torn) must **not** leave behind a transaction that only the journal could close. Concretely:

| # | case | **WHO CLOSES THE TXN (the ACTOR, NAMED)** | how |
| --- | --- | --- | --- |
| **(i)** | **journal PARSEABLE + the write SUCCEEDS** | **the WRITER** — the shell writer (`lib.sh journal_close_txn`, `:2381`) or the daemon writer (`upgrade_journal.py journal_update_field`, `:2763`) | the normal path: the writer closes via **`journal_close_txn`** (shell) / `journal_update_field(install_dir, "in_flight", None)` (daemon). **No sidecar involvement.** |
| **(ii)** | **journal UNPARSEABLE + sidecar VALID** | **THE DAEMON CLOSER** — `daemon/services/upgrade_journal_sweep.py` → `sweep_serving_green_closer` (`:2352`) is the **VERDICT** path; the **CLOSE** path is its out-of-band branch, using **`daemon/tools/upgrade_journal.py`** → `read_rollback_facts()` / `write_rollback_facts()` / `clear_rollback_facts()` (**(B)**) | read sidecar → resolve target (§3.5.2 SIDE → R-ARCH → R-DISK) → **record the closure OUT-OF-BAND** (`clear_rollback_facts` / a `cleared` marker) → **attempt** the journal close only if it parses; on `JournalTorn`, **skip it** and let the next successful write reconcile. **⚠ (v4.10, RE-SCOPED) WHAT THIS ROW DELIVERS IS A RECORD, NOT AN EXECUTION:** the closer **RESOLVES** the correct target from the sidecar and **RECORDS** the out-of-band request (`closure{requested:"rollback", resolved_target}`); **NO executor lands it in this slice** — the daemon never repoints, and the landing is **slice 2c** (§9.2, D5-2). |
| **(iii)** | **journal UNPARSEABLE + sidecar MISSING/TORN** | **A HUMAN** — **HALT FOR A HUMAN**, named and loud | the fallback is the **CURRENT behaviour**: a loud, human-visible halt. **Never a silent "assume no txn".** The halt names the journal state, the sidecar state, and the recovery step. |
| **(iv)** | **the plan cannot make the refusal path closable** | **THE GATE ITSELF** | **the gate closes the txn itself and records the refusal** — using the sidecar write path (or, failing that, the loud halt of (iii)). This is the **escape clause**, and it is a **hard requirement, not a preference**. |

**THE GATE SPLIT — stated explicitly (so the closer is not stuck behind a health check it does not need):**

- **`readyz` / serving-green is NOT a gate on the CLOSER'S CLOSE PATH.** The incident's trap was exactly that: health was unobservable (the daemon could not boot) **and** the journal was unreadable, and the two together disabled the only automatic path.
- **The gate at `upgrade_journal_sweep.py:2352` (`sweep_serving_green_closer`) is the VERDICT path** — deciding **commit-close vs rollback-request**. It **still applies to the VERDICT**: a rollback *request* still needs an observed health verdict.
- **It must be BYPASSED for the CLOSE.** Closing a txn that has **already been decided** (or whose out-of-band closure is the only way to make the state consistent) **does not require** serving-green, because a close is a **record**, not a **verdict**.

**THE CLOSER'S SIDECAR READ PATH (named — the daemon-side helper from (B)):** `daemon/tools/upgrade_journal.py` → **`read_rollback_facts(install_dir)`** (returns `None` on absence, raises `SidecarTorn` on present-but-unparseable), then **`sidecar_is_stale(facts, now=…)`**, then resolve. **No shell helper, no journal parse.**

**Constraints on the design:**

- The sidecar carries the **quarantined txn facts** so the closer can resolve and close the txn **without** the journal parsing. The closer's **readiness condition must be satisfied by that path** — **`readyz green` must NOT become a second gate on the closer.** (This is the trap the incident fell into: health was unobservable because the daemon could not boot, and the journal was unreadable, and the two together disabled the only automatic path.)
- The **next successful journal write replaces the quarantined document and clears the quarantine** — a quarantined document is a *pending* state, never a permanent one.
- **If the sidecar is ALSO missing or torn**, the fallback is the **CURRENT behaviour: halt-for-human** — **loud and human-visible, not silent**. (Never a silent "assume no txn".)
- **If the plan cannot make the refusal path closable, then the gate must close the txn itself and record the refusal.** That is the escape clause; it is a hard requirement, not a preference.

#### 3.5.1c-1 **THE BINDING INVARIANT — VERBATIM (cite this line in reviews and tests)**

> ## **NO OPEN TXN MAY DEPEND ON A JOURNAL THAT CANNOT BE PARSED.**

**Scope of the assertion (binding):** every refusal path, every writer, every closer pass. **A refusal that leaves an unclosable txn is a defect of the same class as the tear itself** — it converts a recoverable state into a human-required one, silently.

**How it is satisfied, mechanically:** (i) the **sidecar** carries the quarantined txn facts (§3.5.1b, daemon-side API in **(B)**); (ii) the **closer's close path** is **not** gated on `readyz`/serving-green (§3.5.1c, gate split); (iii) the **next successful journal write** replaces the quarantined document and clears the quarantine (§3.5.1d **(ii)**); (iv) the fallback when the sidecar is **also** missing/torn is a **loud, human-visible halt** — never a silent assumption.

#### 3.5.1d **SIDECAR / JOURNAL QUARANTINE CONSISTENCY** (binding addition 3 — Ari, 2026-12-01 07:36Z)

**The precedence, stated:**

| situation | who wins | rule |
| --- | --- | --- |
| the **sidecar says quarantined** and the **journal parses cleanly** | **the JOURNAL wins** (it is the record; the sidecar is a fallback-only artefact) | but the disagreement is **NOT silent**: it is a **conflict** ⇒ per the READ POLICY, **HALT for a human** (ruling C-2). The journal's `quarantined[]` is authoritative *only* because the journal parses; the sidecar is then **discarded as stale** (GC rule 3). |
| the **journal is torn/unreadable** and the **sidecar parses** | the **sidecar** supplies the facts (C-1) | including `quarantined[]`; if the sidecar's quarantine state is **unknown** ⇒ **HALT (fail closed)**. |
| **both** are unusable | **HALT for a human** | loud, human-visible. |

**The conflict rule:** a sidecar whose `quarantined[]` differs from a parseable journal's `quarantined[]` ⇒ **HALT for a human** (ruling C-2, generalised). It must never be resolved by "prefer whichever is larger" or "prefer the newer mtime" — that would let a stale artefact silently widen or narrow the quarantine.

**The staleness rule (hard) — **(D)(i)** — and it must work WITHOUT a parseable journal.** An earlier draft's staleness test was `sidecar.run_id ≠ journal.in_flight.run_id` — which **requires a parseable journal**, i.e. it is **inert in exactly the case the sidecar exists for**: a **TORN journal + a STALE sidecar could resolve a DIFFERENT target than the sidecar last recorded.** **THE ADDED RULE (journal-independent):**

| test | rule | outcome on failure |
| --- | --- | --- |
| **ON-DISK POINTER CONSISTENCY** | the sidecar's **`target`** must be consistent with the **ON-DISK live pointer** (`releases/current` → the version it resolves to; `atomic_flip`, `lib.sh:5783`). **If `sidecar.target ≠` the live `current` target, the sidecar describes a DIFFERENT txn** | **NOT authoritative ⇒ HALT for a human.** **Never resolve a different target silently.** |
| **AGE BOUND** | the sidecar's `started_at` older than the txn window (**24 h**, GC rule 4) | **discard** (never a target source) |
| **run_id (when the journal parses)** | unchanged — `run_id` mismatch ⇒ stale ⇒ discard | discard |

⇒ **the pointer-consistency test is the one that survives a torn journal**, because it reads the **filesystem**, not the ledger. *(Rationale: a sidecar written before a flip points at the pre-flip `current`; if `current` has since moved, that sidecar's facts are about a txn that is no longer the one in flight — trusting it would repoint to the wrong release.)*

**The staleness rule (hard), restated as the invariant:** **a torn journal plus a STALE sidecar must NEVER be able to resolve a DIFFERENT target than the one the sidecar last recorded.** Concretely: the sidecar's `run_id` + `started_at` are the **binding identity** of the txn it describes. A sidecar whose `run_id` does not match the txn the resolver is acting on, or whose `started_at` is older than the txn-window (24 h, GC rule 4), is **discarded — it must not be used as a target source at all**. A resolver that finds a torn journal and a stale sidecar resolves **nothing** ⇒ **HALT** (it must not fall through to a *different* sidecar, a *different* run's facts, or R-DISK on the strength of stale facts).

**The expiry rule (hard) — **(D)(ii)** — the quarantine set is refreshed on EVERY successful journal write, not only "overwritten on a new txn".** The quarantine set lives in **two** places (the journal's `quarantined[]` and the sidecar); a marker can go stale in either. **THE REFRESH (binding):**

| when | **WHO (the ACTOR, NAMED)** | what happens |
| --- | --- | --- |
| **every successful journal write** | **THE NAMED WRITER-SIDE HOOK (Opt 7):** **`journal_history_append` (`lib.sh:1889`)** for the shell lane and **`upgrade_journal.py journal_write` (`:695`)** for the daemon lane — **both under the pipeline lock** | the sidecar's `quarantined[]` is **refreshed FROM the journal's `quarantined[]`**. ⚠ **Measured: `journal_history_append` today touches `quarantin` ZERO times**, and neither `journal_quarantine` (`:2471`) nor `journal_close_txn` (`:2381`) runs on an **ordinary append** — so **this refresh is NEW behaviour at those two sites**, not a description of existing behaviour. Without it, a marker the journal no longer carries **never expires**. |
| **txn close** (S6) | the closing writer (shell `journal_close_txn` / daemon `journal_update_field`) | `clear_rollback_facts()` → the sidecar is removed entirely |
| **new txn open** (S2) | `journal_open_txn` | the sidecar is overwritten (it describes at most one txn) |

**THE FALLBACK when the journal stays unparseable (binding):** the **age bound** and the **pointer bound** (§3.5.1d (i)) still apply — *(the run-id comparison lives in `sidecar_is_stale(journal_run_id=)`, **not** in the resolver — v4.9)* —, so **a stale marker must never block a legitimate rollback forever.** Concretely: a sidecar older than the txn window is **discarded** (not trusted, not blocking); and a sidecar whose `target` disagrees with the live pointer **halts for a human** rather than blocking silently. **No marker may persist as a permanent veto.**

**The expiry rule (hard), restated:** a **stale quarantine marker must not leave the install permanently marked quarantined.**
- **HOW it expires:** the quarantine marker lives in the **sidecar** (a bounded file) and in the journal's `quarantined[]`. The sidecar is **removed on txn close** (GC rule 1) and **overwritten when a new txn opens** (GC rule 2). The journal's `quarantined[]` is rewritten by `journal_quarantine`/`journal_close_txn` on every successful journal write (§3.5.1b S5/S6) — so **the next successful journal write replaces the quarantined document and clears the quarantine**, exactly as the closable-state invariant requires.
- Therefore: a quarantine marker **cannot outlive the next successful journal write**. If the journal can never be written again, the install is quarantined until an operator acts — which is the **intended fail-closed** behaviour (ruling C-1), and it is **loud** (the marker is reported in `readyz`/status), **not silent**.
- **Corollary for the drill (D5-8):** the quarantine-unknown case must be distinguished from the quarantine-stale case, and the drill must prove the *stale* marker expires (a successful write clears it) while the *unknown* marker halts.

#### 3.5.1d-1 (v4.10) THE THREE ENGINES AGREE — UNKNOWN IS NEVER LAUNDERED INTO EMPTY (as landed, `acc90e320` + `dd743ee6f`)

> **THE CONTRACT (binding):** the quarantine state is **THREE-valued, not two-valued** — **UNKNOWN** (we do not know) · **EMPTY** (we know: nothing is quarantined) · **SET** (we know: these versions are). **UNKNOWN ≠ EMPTY.** Collapsing them is the **fail-OPEN** direction — it would let the resolver roll back **ONTO** a quarantined release. **All three engines must agree — the python resolver, the shell pair, and the publisher — and the agreement is now PINNED IN BOTH DIRECTIONS** (2 TSV rows).

| engine | site | as-landed behaviour |
| --- | --- | --- |
| **python resolver** | `daemon/services/rollback_target_chain.py` | the **quarantine-unknown** gate is a **GATE-level token** (`HALT_QUARANTINE_UNKNOWN = "quarantine_unknown"`), **distinct** from the **sidecar** tokens (`HALT_SIDECAR_UNKNOWN = "sidecar_unknown"`); the sidecar-unknown path halts with `sidecar_unknown` |
| **the shell pair** | `scripts/upgrade/lib.sh` + `launcher.sh` | **the pair LAUNDERED UNKNOWN into EMPTY** ⇒ it raised a **FALSE `sidecar_conflict`** against a journal whose quarantine set was merely unknown. **As landed, the pair MATCHES the python engine** (`acc90e320`): UNKNOWN is never rendered as EMPTY |
| **the publisher** | `scripts/upgrade/lib.sh:3680-3694` (`_journal_facts_reset`) | the publisher's default state is **UNKNOWN** ⇒ it renders `"quarantined": null`, **never `[]`** (`4782d82ae`) |

**THE rc-3 GATE NAMES ITS CAUSE (`dd743ee6f`):** the quarantine gate's **rc 3** now **publishes WHICH cause it is** — **`JQUARANTINE_UNKNOWN_REASON`** (`scripts/upgrade/lib.sh:4018-4043`, consumed by the operator-facing warning at `scripts/upgrade/rollback.sh:247/266`), with the causes named: **(a)** the journal **PARSED** but its `quarantined[]` is **not a list**; **(b)** the journal is **UNREADABLE** and the sidecar could **not** be read (absent or unreadable); **(c)** the journal is **UNREADABLE** and the sidecar carries **no** `quarantined[]` list (absent, or null). **The rc values are unchanged (0 / 1 / 3)** — only the **cause** is now observable. ⇒ **an operator reading the refusal can act; before, the cause was invisible.**


#### 3.5.2 D3 — the rollback TARGET: binding rulings C-1 … C-6

**Principle.** The journal is the **record** of what happened and may legitimately be unreadable. It is consulted for **intent**, **never** as a precondition.

**C-2 RUNG ORDER (supersedes the earlier precedence):**

| rung | source | consulted when |
| --- | --- | --- |
| **R0** | in-memory `captured_previous` (this run’s flip-prep capture) — survives a torn journal | always available in-ceremony |
| **R1** | the `rollback_requested` row’s `to=` | journal readable |
| **R2** | `journal.current` | journal readable |
| **R3** | `in_flight.displaced_version` | journal readable |
| **R4** | `journal.previous` — ⚠ **(Opt 9) CARVED OUT of the MANUAL supply set.** It remains a **hint** for the journal-readable case only (recorded, never silently followed — D-P1.3), and it is **NOT** a supply source when the journal is unreadable | journal readable — **hint only, never a silent fallback** |
| **SIDE** | the **sidecar** (§3.5.1b) | **journal UNREADABLE only** |
| **R-ARCH** | the **NEWEST journal-history archive** (`releases/journal-history/<UTC-ts>.<NNNNNN>.json`, §3.4) — **HISTORY ROWS ONLY** (the rollback facts are **derived** from them; **`quarantined` is UNDERIVABLE ⇒ UNKNOWN ⇒ FAIL CLOSED, never `[]`**) | **journal unreadable AND sidecar absent/unusable — AFTER the sidecar, NEVER before it** |
| **R-DISK** | on-disk inference (§3.5.2 C-3) | **journal unreadable AND sidecar absent AND no usable archive** |

⇒ **Journal intent wins whenever the journal is READABLE** — the existing 5-rung chain is the intent ladder and **must not be disturbed**. The **sidecar is the journal-INDEPENDENT rung**, consulted **only** when the journal is unreadable. The **on-disk rule does NOT compete when the journal is readable** — it is only the fallback path.

**Conflict handling (binding):**
- **Sidecar vs a parseable journal ⇒ HALT** (for a human). *(v4: extended by §3.5.1d — including a `quarantined[]` disagreement.)*
- **R0 (in-memory) vs sidecar ⇒ HALT** (for a human).
- **A journal HINT (R2/R3/R4) disagreeing with a higher rung ⇒ RECORDED, not a halt** (the journal is a record; a stale record must not block a recovery).
- **R0 vs on-disk (R-DISK) disagreement ⇒ HALT** (two independent sources naming different releases).
- **v4 (stale sidecar):** a sidecar that is stale per the identity rules (§3.5.1d) is **never** used as a target source — it cannot "resolve a different target than the one it last recorded".

**C-3 R-DISK — the LAST rung, not a peer.** Consulted **only** when the journal is unreadable **AND** the sidecar is absent, and **only** when the eligible set is **UNAMBIGUOUS**:

| step | rule |
| --- | --- |
| **S0 eligible** | every `releases/<v>/` with a readable `manifest.json` (`manifest_path` `lib.sh:3501`, `manifest_field` `lib.sh:3505-3511`) |
| **S1 exclusions** | the live `current` target; the flip target; **quarantined versions** (reuse `_rollback_target_valid` `lib.sh:2205-2213` / the python `_valid()` in `daemon/services/rollback_target_chain.py`) |
| **S2 ordering** | manifest `staged_at` → epoch DESC (`_iso_to_epoch`, `lib.sh:10666-10670`; dir-mtime fallback `lib.sh:10678-10685`) |
| **S3 tie-break** | version string DESC, **numeric-aware** — **and then STOP.** **⚠ (v4.9, slice 2b) THERE IS NO LEXICOGRAPHIC FALLBACK.** A **version tie is UNBREAKABLE ⇒ HALT `rollback_target_ambiguous`** (`daemon/services/rollback_target_chain.py:99` `HALT_AMBIGUOUS = "rollback_target_ambiguous"`, returned at `:461`/`:479`/`:594`/`:597`). The earlier *"then dir name lexicographic DESC"* clause is **WITHDRAWN** — it would have silently broken a tie the code deliberately refuses to break. |
| **S4** | the first candidate is N-1 |
| **S5** | zero candidates ⇒ **HALT `no_previous_release`** (the existing token — `daemon/services/rollback_target_chain.py:54 HALT_NO_PREVIOUS`) |
| **S6** | a tie surviving every tie-break ⇒ **HALT `rollback_target_ambiguous`** (token pinned in `tests/test_upgrade_refusal_vocabulary_census.py`) |

**CRITICAL — R-DISK MUST NOT FILTER CANDIDATES ON `rollback_safe`.** *Resolution ≠ permissibility:* if the resolved N-1 is `rollback_safe=false`, the correct outcome is the **manifest-gate HALT** (`rollback.sh:174-178`), **never** a silent slide to N-2 (N-2 was never live — a different and wrong operation). This is precisely why the **sidecar (which records the FACT) is primary and inference is last**: `staged_at` is **REFRESHED on re-stage** (`stage.sh:943-946`), so it orders by **stage** time, not promote time.

**C-4 THE BUSY GATE IS A JOURNAL INFERENCE.** `rollback.sh:215-217` ("in_flight open ⇒ pipeline-busy") **must NOT fire when the journal is unreadable** — `in_flight` is then UNKNOWN, and absence of evidence is not evidence of a live txn. The live-owner question is answered from the **on-disk lock dir** (`releases/rollback.lock.d` + the lock’s `owner` pid / heartbeat — `lib.sh:2951 lock_acquire`, `lib.sh:3087 lock_heartbeat`), or the txn is left untouched and the rollback proceeds against the resolved on-disk target.

**C-5 GATE SPLIT — record gates become DEGRADATIONS; target gates SURVIVE.**

| site | class | treatment |
| --- | --- | --- |
| **`rollback.sh:105`** — `journal_init \|\| exit 1` | RECORD | **DEGRADED (v4.9, slice 2b — as landed)** — an uncreatable journal is "no record", not an error |
| **`rollback.sh:103-106`** — `J="$(journal_read)" \|\| { … }` | RECORD | **DEGRADE (the central change)** — downgrade the journal rungs to ABSENT and fall through; the message changes from a halt to a **degraded-mode warning naming the rule in use** and stating plainly that **journal intent is unavailable**. **(v4: this site was NEVER REACHED in the incident — §1.6 — but the ruling stands as the general contract.)** |
| **`rollback.sh:169-181`** — the under-lock re-read detects DRIFT | RECORD | **DEGRADE** — a torn journal is **not** a drift verdict; if drift was its only purpose, say so |
| **`rollback.sh:286-301`** — `journal_fail_loud` after an already-committed repoint | RECORD | **DEGRADE** — must **not** abort; record the divergence **ON DISK** (the sidecar / a divergence sidecar) and stay loud — **loud ≠ fatal**. ⛔ **(LIVE ITEM) `journal_fail_loud` ITSELF EXITS** — `lib.sh:2666-2672` ends in **`exit "$rc"`** ⇒ **a call-site change cannot degrade it.** The plan therefore adds a **non-exiting sibling `journal_warn_loud`**, whose **CONTRACT (N5)** is: **`journal_warn_loud(msg)` logs to stderr AND appends a best-effort history entry (never raising), then RETURNS non-zero — it NEVER exits.** Contrast in one clause: **`journal_fail_loud`** (`lib.sh:2666-2672`) **EXITS** with `$rc`. That difference is what makes the `:317-320` degradation implementable. `:317-320` uses **`journal_warn_loud`**. Without it, "DEGRADE" is unimplementable at this site. |
| `rollback.sh:108-115` — target supply | **TARGET** | **SURVIVES** — ⛔ **the widening is CONDITIONED on journal READABILITY: it applies ONLY when the journal is UNREADABLE.** **When the journal parses, the supply set is UNCHANGED** (journal intent wins — C-2). An **unconditioned** widening would contradict the plan's own *"journal intent wins whenever the journal is READABLE"* and would let a sidecar compete with a live ledger. The supply set **widens** to: (a) caller `--to` / `VERSION=` / `ROLLBACK_TARGET=`, (b) journal intent rungs **when readable**, (c) the **sidecar** — *journal unreadable only*, (d) **R-DISK** — *journal unreadable AND sidecar absent AND no usable archive*. The refusal text **names the new supply path** and **keeps** the D-P1.3 property that `journal.previous` is **NEVER a silent fallback** (it can be stale — the N-2 walk bug) |
| `rollback.sh:135-137` — dir existence | **TARGET** | **SURVIVES untouched** |
| `rollback.sh:174-178` — manifest gate (`rollback_safe`) | **TARGET** | **SURVIVES untouched** — reads the target’s **own** manifest on disk, journal-independent |
| **`rollback.sh:246-262`** — quarantine (**the 3-state gate**) | **TARGET** | **SURVIVES** — with the sidecar’s bounded `quarantined` set (C-1) supplying the fact when the journal is unreadable, and with §3.5.1d’s precedence/conflict/staleness rules. **(Opt 11) THE NAMED VARIANT:** `journal_is_quarantined` (`lib.sh:2647`) **returns *not-quarantined* on a torn journal** (`journal_read` fails ⇒ `return 1` ⇒ the caller reads “not quarantined”) ⇒ **D5-8 is unimplementable as written.** ⇒ **a SIDECAR-AWARE variant is required — `journal_is_quarantined_or_unknown(ver)`** — returning **three** states: **quarantined / not-quarantined / UNKNOWN**, where UNKNOWN (journal torn **and** sidecar missing or its quarantine state absent) ⇒ **HALT (fail closed)**, never “not quarantined”. |
| **`rollback.sh:407-418`** — the post-repoint bookkeeping | RECORD | **DEGRADED → `journal_warn_loud`** (the non-exiting sibling, §3.5.1) |
| `rollback.sh:232-244` / `:247-253` / `:269-293` — stop / repoint / hand-back | **TARGET** | **SURVIVE untouched** |

> **✅ (v4.9, slice 2b — AS LANDED) THE SIX RECORD GATES ARE NOW DEGRADATIONS** in `rollback.sh`: **`:105`** (`journal_init`), **`:103-106`** (the journal read), **`:169-181`** (the under-lock drift re-read), **`:224-231`**, **`:246-262`** (the **3-state quarantine gate**), **`:286-301`**, **`:407-418`** (→ `journal_warn_loud`). **The TARGET gates are UNTOUCHED.**

**C-6 ON-DISK FACTS (verified against source):**
- `current` symlink written by `atomic_flip` (`lib.sh:5783`) via temp + `mv -T -f` (GNU) / `mv -h -f` (BSD) — dispatch at `lib.sh:5786-5795` ⇒ **rename-atomic**; the alias mirror `releases/current` (`lib.sh:5816-5828`) fails LOUDLY but **never** fails the flip; `pointer_alias_assert_commit` (`lib.sh:5832+`) asserts both agree at commit.
- **The release dir name IS the version** (`stage.sh:631`).
- The manifest is read straight from disk (`manifest_path` `lib.sh:3501`; `manifest_field` `lib.sh:3505-3511`): `version`, `binary_version`, `staged_at`, `source_commit`, `scripts_pin_commit`, `pipeline_scripts_floor_commit`, `pipeline_scripts_rev`, `known_schema_gen`, `contains_contract_phase`, `rollback_safe`, `launcher_sha256`, `binary_sha256`, `config_sha256`, + per-tree sha256/manifest maps.
- `rollback_safe` is written at **STAGE** time (`stage.sh:1095`, derived `stage.sh:399-417`; destructive DDL forces an explicit operator choice).
- **NO promote-time on-disk stamp exists today** (grep for `promoted_at|promoted.json|\.promoted|promote_time` across `scripts/ daemon/ launcher.sh` ⇒ **0 hits**) and **NO flip-prep sidecar exists today** — `OLD_CUR` is **in-memory only** (`promote.sh:883`) and the filesystem capture `journal_mark_captured_previous` (`promote.sh:769-771` → `lib.sh:2068`) lands **INSIDE the journal**, which is why it tore with it. **The sidecar in §3.5.1b is the first on-disk promote-time stamp.**
- Retention/eviction is **promote-time**, its pin set is **journal-derived** (`lib.sh:10660-10666`), and it **REFUSES on a torn journal** ⇒ a torn journal **protects** the release dirs ⇒ **N-1 survived**.

#### 3.5.2-1 (v4.10) ONE ARCHIVE-FACTS GRAMMAR — AND HOW THE AGREEMENT IS CHECKED (as landed, `f69b9101e` + `853cf076f`)

> **THE DEFECT:** the LIVE shell derivation and its **python twin** (`_derive_archive_facts`, on **no production path**) had **DIVERGED grammars** — the shell's `v` was **mandatory** where the python's was optional; the shell **excluded** a `+` where the python allowed it; the shell **anchored** where the python did not; the shell compared with **one space** where the python allowed `\s+`. **The plan's old text asserted that the two lanes must agree — a bare assertion with NOTHING comparing them.**

> **THE RULING (the shell's stricter grammar WINS):** the shell's form is the **LIVE** behaviour, and tightening it further **could halt a rollback that previously proceeded** ⇒ **the LIVE shell derivation stays UNANCHORED by ruling.** The python twin is aligned to it **entirely** and bannered as the **REFERENCE ORACLE** — it is **not** a producer, and **no new producer is wired into the closer path** (§3.5.1b's closer sequence is unchanged).

**AGREEMENT IS NOW CHECKABLE, NOT ASSERTED:** the fixture `tests/fixtures/rollback_target_chain_cases.tsv` carries **9 `# @derive-arch` rows**, and the parity pack runs them through a **`RDP_ONLY=derive`** leg that **executes BOTH derivations on the SAME row and compares them** (`tests/packs/rollback_target_chain_parity_test.sh:176` and `:215-218`). **Previously NOTHING compared them** — the divergence was invisible to every test in the tree.

**THE COMPARATOR'S LOCALE (`853cf076f`, B3):** the launcher's rollback version comparator's awk pass now pins **`LC_ALL=C`**. **Measured:** the default `gawk` compares **bytewise** regardless of locale — the real surfaces are **`length()` (chars vs bytes)** and **POSIX collation** — so the pin makes \"cannot drift\" **true**, not aspirational.

**THE NEW ROW COUNTS (v4.10):** **9** `@derive-arch` rows and **2** B2 quarantine rows (both directions) — see §5.3-1.


### 3.6 The false invariant (comment correction — v4 framing corrected)

**The corrected truth, stated precisely (v4):** the shell lane does **not** "not parse" — **it splices BYTES with a string-naive extent scan.** A mis-computed extent yields **prefix + fragment**, and that malformed document **lands CLEANLY through the atomic rename**: the write **SUCCEEDS** and **the DOCUMENT IS WRONG** — it is **not** "torn" in the crash sense (no partial write, no non-atomic rename). The live launcher comment is the counter-example to the `lib.sh:1721-1729` claim: `launcher.sh:819-823` states the counter's own limitation in the function that did the damage — *"bracket depth counts EVERY `{ } [ ]` — string context is NOT tracked … a brace inside a string value still terminates the extraction — **quirk preserved deliberately, pinned by the tests**; changing it would CHANGE verdicts on existing journals"* — and the awk program at `:904-919` is the blind walk.

⇒ **Fix (comment-only):** replace the claim at `scripts/upgrade/lib.sh:1721-1729` with the corrected statement — *"the shell lane splices bytes with a string-naive extent scan; a mis-computed extent can land a malformed document through the atomic rename, so a torn `state.json` can come from a **SANCTIONED** writer (counter-example: the 2026-12-01T03:16:18.246Z launcher write, `launcher.sh:2867 → :1189 → :1154-1169 → :804 → :1034-1046`). Torn detection must therefore be a PARSE of the longest valid prefix plus a trailing-bytes report, not a whole-file balance scan."* Cite §1.1–§1.4. **This is a comment correction only — no behavioural change.**

⇒ **The class, named (§10):** *a comment asserting "this can never happen" that suppresses the next investigation is itself a defect.*

> **⚖ SCOPE RULING (Ari — applied): the identical false invariant at `lib.sh:3754-3757` is IN SCOPE, comment-only.** The source reads: *"The write is ATOMIC: tmp file in the same dir + mv -f (same discipline as journal_write) — **a torn sidecar can only come from an out-of-discipline writer**, and the verifier's provenance-malformed gate catches that class."* **Same class, same cost (one comment), same standing-instruction hazard on a sibling artifact.** ⇒ **corrected in this lane as `comment-only, NO semantic change`** — it touches **no** promote/flip semantics and is **not** a behavioural edit. *(Without the ruling it would be left in place and would teach the next reader the same wrong lesson about the sidecar we are building.)*

---

## 4. GUARD RAILS — explicit acceptance checks

| id | check |
| --- | --- |
| **G1 (i) — FROZEN, byte-unchanged** | **the gates, `atomic_flip`, the soak, the F2 attestation, and the auto-rollback trigger are byte-unchanged.** `promote.sh`'s flip/stop/swap/hand-back **sequencing** is unchanged. |
| **G1 (ii) — THE CHANGES, NAMED (previously G1 declared frozen exactly what §3.5.1/§3.5.1c change)** | the in-ceremony rollback **bookkeeping DEGRADES** per §3.5.1/§3.5.1c — **⚠ (v4.9, slice 2b — AS LANDED, reviewer-verified) `promote.sh` CHANGED IN EXACTLY TWO HUNKS (G1(ii) only):** **`:1276`** — the **unchecked journal read now DEGRADES**; **`:1473`** — **`journal_quarantine` → `journal_warn_loud`** (the non-exiting sibling). **Everything else in `promote.sh` is untouched.** ⚠ **(v4.10) THAT CLAIM IS NOW ENFORCED, NOT ASSERTED (`b65405f22`, B7):** the pin is **`tests/unit/tools/test_upgrade_tools.py:4082 test_promote_shell_change_is_confined_to_the_two_sanctioned_hunks`** — **RENAMED** — the **OLD** name was `test_promote_shell_untouched_by_this_lane` (that name asserted the **opposite** of what the test does: the lane's two sanctioned hunks are **behavioural**, so "untouched by this lane" was false). **As landed:** the allowlist matches the **EXACT FORM** (sign + full line — an added line carrying `journal_fail_loud` is always off-list); the base is the **COMMIT sha `2a734280b`** (so the pin **runs** in the detached canonical checkout, where a *branch-name* base would skip); **comment lines added AND removed are exempt**; **any residual skip is `pytest.fail`** — never a silent skip; **six mutation legs** on scratch repos prove the pin **refuses** a mutated hunk. *(The earlier draft's three-site list — `:769-771` / `:1269` / `:1464` — is superseded: the flip-prep sidecar publish landed on the daemon side, not as a `promote.sh` edit.)* |
| **G1 (iii) — the diff enumeration, completed** | the diff touches: the journal writers/readers (`lib.sh`, `journal_splice.py`, `upgrade_journal.py`, `journal_read.py`), the **launcher** extractor/reader/writer, **the sidecar** (new), the rollback target-resolution + bookkeeping path (`rollback.sh`, `rollback_target_chain.py`), the launcher sweep's refusal branches, the tests — **PLUS two items an earlier G1 omitted: the §3.6 comment change(s) and the §3.3 refusal-EXCEPTION type** (`JournalCandidateRefused(JournalTorn)`). |
| **G2** | **`RAG_IS_REQUIRED` default unchanged.** The RAG auto-test / fail-closed boot path (`daemon/rag/config.py`; the **03:15:23Z abort** (the daemon-side fail-closed boots run 03:11:25 → 04:14:36)) is **out of scope** and byte-unchanged. Phase A does not make the daemon degrade gracefully; it makes the **journal** survive. |
| **G3** | **A deadline/hand-back BREACH stays halt-for-human — and the two hand-over events are DISTINCT.** `lib.sh:562 _enforce_deadline` → `exit 78` and the **verify-budget** branch of `promote.sh:949-983` remain **halt-for-human**, txn left OPEN. **No auto-rollback on an unprovable verdict.** The only auto-rollback trigger remains `gate_fail_reason` (`promote.sh:1253`). **The 03:15Z semantics must survive this fix** — and §6.1 (**D5-3**) is the leg that proves it. ⛔ **BUT the 03:15:23Z event was a HAND-BACK FAILURE (`status=1/FAILURE`), not a budget expiry** (§0.2) — so the drill carries **D5-3 (budget expiry ⇒ halt-for-human, txn OPEN)** and **D5-3b (hand-back failure ⇒ ABORT)** as **two distinct legs**. The fix must not collapse them, and must not "fix" the incident by turning a **failure** into a silent rollback. |
| **G13** | **A size guard must NEVER be the reason a recovery path declines.** The guard may bound **how much is read** and may refuse **a write that would exceed the bound**; it may **never** refuse a **disposition**. Receipt: the guard **declined the launcher's rollback branch at 03:16:15Z**, three seconds before the corruption (§3.5.1). |
| **G14** | **A size threshold must be measured in the unit it is denominated in.** `launcher.sh:3551` compares a **CHARACTER** count against a **BYTE** threshold (98 304 B) ⇒ **under-report = the file’s byte−char delta = 426 B at this composition** (**173 988 B vs 173 562 chars**) ⇒ effective threshold **≈ 98 730 B** — **composition-dependent, NOT a constant**, under a label that says "B". FIX 5 measures **`wc -c`** and fixes the label. The correct pattern already exists at `lib.sh:1699`/`:1701` (bytes) against the same constant. |
| **G3′** | **Ambiguity of the rollback TARGET halts for a human** (C-3 S6; sidecar-vs-journal and R0-vs-sidecar disagreements) — a genuine **safety** precondition, unlike the ledger; the halting is correct and must not be removed by the D3 loosening. |
| **G4** | **Nothing destructive on the live host.** No `systemctl`, no launcher/promote/rollback invocation from `/home/nea/agents-ensemble`, no write under the install, no removal of release dirs. The live journal is read-only. |
| **G5** | **Tests are fenced.** `mktemp` FAKE_HOME + an escape guard (never resolve a live-shaped path — the 2026-10-12 live-install-deletion class); per-variable `env -u POSTGRES_*` scrubbing (never the `env -u POSTGRES_*` glob — bash does not glob env names); `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` **pinned explicitly** in any command run from a daemon-child shell; every boot smoke runs against a throwaway install root. |
| **G6** | **No secret material in the repo or in this plan.** Only key names, sizes, hashes, timestamps, run ids and synthetic fixtures. **The D4 fixture is SYNTHETIC** with the same structural shape; no real journal content, no real detail strings. |
| **G7** | **Every journal write is atomic + durable + validated** before it is promoted (§3.2 + §3.3). No in-place write, no partial file in the journal’s place, ever. |
| **G8** | **Launcher purity is preserved (R-08) — stated PRECISELY.** `launcher.sh` gains **NO python dependency** and does **not** source `lib.sh`; the reader/writer changes add **no new external binary**. ⚠ **"pure POSIX shell + awk" was imprecise:** the `$$.$BASHPID.$RANDOM` tmp-name change (§3.2 row 9) uses **bash builtins** — which is fine, because `launcher.sh` runs under **bash** and `$BASHPID` is a bash builtin, **not an external command**. **The actual constraint is: no python, no new external binary, no new process substitution.** **P-31 stays green with NO baseline relaxation** (no `sync`, no `dd`). |
| **G9** | **The launcher-durability residual — measured, stated exactly, and NOT hidden (re-ruled in v4).** |
| **G9-a** | **The measured filesystem (this host) — CITED, not re-derived by this plan's rules** (read via `findmnt`/`stat` on the host; the plan's own arithmetic does not produce them). The journal path is **`/dev/sda1` ext4 mounted at `/`**, options **`rw,relatime,discard,errors=remount-ro,commit=30`**. **`data=` is NOT an explicit mount option ⇒ ext4's DEFAULT `data=ordered` applies.** The journal, `releases/`, **every** release dir, the repo checkout and the worktree **all share that ONE filesystem** (no nested mounts, no tmpfs/overlay/nfs) ⇒ the temp file is **same-fs** and **`rename(2)` is atomic**. |
| **G9-b** | **The residual, stated exactly.** `commit=30` ⇒ the ordered-mode **data-before-metadata** flush can lag the rename by **up to 30 s**, so the exposure window is **bounded by the fs commit interval, not zero** — and **only because the fs is ext4/ordered**. **Without fsync, after a HOST crash the promoted file's on-disk content is NOT guaranteed to equal the bytes validated before the rename** — the write-time validation gate proves the temp file parsed **AT THE TIME OF THE CHECK** and **CANNOT cover the post-crash window**. On ext4 with `data=ordered` the rename's metadata commit flushes the data first, so the **PRACTICAL exposure is a LOST LAST ROW** (the rename is lost ⇒ the previous, valid, document remains) — but that is a **FILESYSTEM guarantee, not a code guarantee**, and it would **not** hold on `data=writeback` or on a non-ext4 filesystem. **The gate therefore REDUCES but cannot ELIMINATE the window on this path.** |
| **G9-c** | **The launcher's own write stays fsync-free — for the reasons that actually survive.** **NO `sync`, NO `dd conv=fsync` in `launcher.sh`**: launcher **purity** (R-08; the **P-31** static pin at `tests/packs/promote_handback_halt_serving_green_test.sh:876-912`) **stays green with NO baseline relaxation**; `sync`'s whole-filesystem flush is a **global side effect on a co-tenant host**; and the residual is **already bounded by ext4/ordered** (G9-b). **The durability of the launcher's boot row is delivered by the NEXT FSYNCING WRITER** — the daemon lane performs **one fsyncing whole-document rewrite per boot** (§3.2 row 11). |
| **G9-c′** | **LAUNCHER ARCHIVE DURABILITY — RESOLVED BY RULING (v4.8):** the launcher cannot fsync its archive (R-08); the **daemon's per-boot fsyncing rewrite** (`daemon/api.py:3943-3961`, §3.2 row 11) delivers it. **Residual window = TRIM → NEXT DAEMON BOOT** — bounded by the daemon's restart interval, and the same window G9-b already names for the launcher's boot row. **This is a RESIDUAL, not a gap.** |
| **G9-d** | **The withdrawn reason (v4).** The **boot-SLO-budget argument is WITHDRAWN** — it was imprecise. The launcher's journal write runs at `launcher.sh:4645`, **before `resolve_binary` (`:4648`)** and **before the daemon process exists**, while `boot_epoch` is captured by the **daemon** (`daemon/api.py:1172-1174`, `daemon/manager.py:1608-1611`) ⇒ **it spends NO budget of the 120 s boot SLO** (`daemon/constants.py:228`, pinned by `tests/unit/services/test_readiness_boot_window.py:100-104`). It spends only the launcher's pre-boot wall clock, which the harness counts solely as an explicitly-labelled **UPPER BOUND** (`scripts/soak/engine_pilot_orphan_soak.py:808-816`). |
| **G10** | **No open txn may depend on a journal that cannot be parsed** (§3.5.1c). The refusal path must be **closable**: the sidecar carries the quarantined txn facts, the closer's readiness condition is satisfied by that path, **`readyz green` is NOT a second gate on the closer**, the next successful write clears the quarantine, and the fallback when the sidecar is also missing/torn is the **current loud halt-for-human**. |
| **G11** | **The trim is a visible, deliberate act** (§3.4.1/§3.4.2). The first write under the new bound **rotates out 384 entries** (derived in §3.4.2 — 626-row candidate, audit row inside the kept set) covering `2026-11-18T04:08:22Z … 2026-11-26T00:59:14Z`, leaving **243 entries in the file** (242 history + 1 audit) at **65 503 B**, and **leaves an audit row** recording the count, the date range and the reason. The audit trail must record **its own truncation**. **⚠ (v4.10, as landed — `373fa670d`) FOUR MORE PROPERTIES OF THE TRIM ARE NOW GUARANTEED:** the archive name is **uniquified and claimed EXCLUSIVELY** (two same-second rotations cannot replace each other — measured: 2 archives, 384 + 390 rows, union 774, **lost 0**); the keep set is the newest **CONTIGUOUS** run (so the audit row's `range` is **TRUE**); the **entry ceiling RESERVES the audit row** (the settled document is **400 entries** — it was **401**); and the archive is written **AFTER** the candidate validates (a refusal never lands an orphan archive). §3.4.3. |
| **G12** | **A stale sidecar can never resolve a different target than the one it last recorded**, and a stale quarantine marker **expires on the next successful journal write** (§3.5.1d). |

---

## 5. D4 — test matrix

### 5.1 Crash-injection at every byte offset

- **Small journal** (synthetic, ~2 KB): for **every byte offset** of the serialised candidate, simulate a crash (a) between `write` and `rename`, and (b) between `rename` and `return`.
  - (a) ⇒ the target is **byte-identical to the pre-write state**; an orphan `state.json.tmp.*` may exist and is **harmless**.
  - (b) ⇒ the target is the **complete new document** — never a partial.
- **Large journal** (synthetic, at/over the size bound): the **boundary offsets** — 0, the exact byte length, length−1, and offsets around each history-entry boundary (sampled) — with the same two crash points.
- **Real SIGKILL**, not just simulation: a child signals itself deterministically between write and rename for a representative subset (≥ 20 offsets, incl. both crash points); the target must always remain the previous good journal.

### 5.2 Tear-class GENERATOR (the test must CREATE each class, not merely replay observed bytes)

A generator takes a valid synthetic document + a class and emits the torn bytes:

**RE-DERIVED UNDER THE §3.1 PRECEDENCE (C3) — every row re-derived, two changed:**

| class | construction | precedence step | expected verdict (both families) |
| --- | --- | --- | --- |
| **T1 truncated** | cut the document at byte *N* | P3 if the cut is inside a string, else P5 | **`truncated`** |
| **T2 balanced trailing fragment** (the real shape, F1) | append `, {row}]` after the root close | P2 | **`ok-with-trailing-bytes`** |
| **T3 unbalanced trailing fragment** | append `}` (or `]`) only | **P2** | **`ok-with-trailing-bytes`** — ⚠ **CHANGED** (was `unbalanced`: the prefix parses, so P2 wins; the stray closer is *trailing bytes*, reported loudly) |
| **T4 head-of-newer** | append the first *M* bytes of a newer document | P2 | **`ok-with-trailing-bytes`** |
| **T5 NUL byte** | inject a NUL at byte *N* | P1 if the reader cannot process NULs, else P3/P5 | **`truncated`** (or **`unavailable`** — **the one row where two tokens are legitimate**, and the test must accept exactly the token the lane documents) |
| **T6 split UTF-8** | cut inside a multi-byte sequence | P3 (the cut is inside a string) | **`truncated`** |
| **T7 valid** | a complete document + a trailing newline | P2 — **a single trailing newline is NOT "trailing bytes"** | **`ok`** |
| **T8 (NEW) EOF-inside-a-string** | a string whose **closing quote is removed** (the X1 case — **a DIFFERENT class from F2-a**: F2-a's string is CLOSED, its content merely cut) | **P3 — the rule's own row** | **`truncated`** — *and the writer REFUSES the promotion* (§3.3 predicate 4) |

> **Why T3 changed and T2 did not:** both have a parseable prefix, so **P2 wins for both** — the difference is only in the *reported* trailing bytes. **`unbalanced` is not retired**: it is the P4 verdict for a document with **no complete parse** and an unmatched closer (e.g. a file containing only `}`).
>
> ⚠ **THE CORPUS BEARING (C2/C3, one grep):** `tests/fixtures/journal/CORPUS.md:25` pins **`11-invalid-utf8`** — *"invalid UTF-8 bytes: bash tolerates them, a `json.loads` helper would refuse"*. **That is the D1-1 byte-domain boundary, and it bites C3 directly:** making the python lane a **real `json.loads` parse** would REFUSE row 11 where the bash scanner ACCEPTS ⇒ **a guaranteed cross-family parity break on the plan's own corpus.** ⇒ the python lane's P2 must be a **byte-tolerant longest-valid-prefix parse** (decode with `surrogateescape`, or parse on the decoded prefix) — **not** a naive `json.loads` on the raw bytes. **Pinned as a test row.**

**F1 = T2** (the real torn bytes, synthetic content) and **F2** stay as explicit fixtures — **F2 upgraded per FIX 7** (§5.4). Every class is generated at **multiple offsets**, not one.

### 5.3 Pins

1. **Target never partially written** — every reader sees either the old or the new document, never a mix.
2. **Orphan tmp is harmless** — a leftover `state.json.tmp.*` never changes any reader’s verdict and is never mistaken for the journal.
3. **ONE AGREED VERDICT ACROSS BOTH FAMILIES** ⚠ **(v4.10 — SCOPED to the PINNED input classes, NOT universal: the launcher's structural check answers `ok` where both python families answer `truncated` for a balanced-but-not-a-document input — the W-2 cross-family divergence, §8.1 A)** — for every generated class (**T1–T8**), the **shell lane** (`lib.sh` + `journal_read.py`) and the **daemon lane** (`upgrade_journal.py` + `journal_splice.py`) **must return the SAME verdict token** from the shared vocabulary (§3.1), and the **launcher lane** must return the structurally equivalent token. **Tolerated with a loud warning** (`ok-with-trailing-bytes`); **never a wrong target**; **never a silent accept**. The test asserts **both families** return it — a family that disagrees is a FAIL, not a skip.
4. **Validate-before-promote** — a candidate that does not parse (or is structurally worse than the live document) is never promoted; the previous journal stays byte-identical; the refusal is loud and greppable.
5. **The bound is enforced and testable** — writing past the bound yields a file that **always parses to a complete entry**, with the open-txn entries still present, **and the resulting document — INCLUDING the trim's audit row — is within the entry and byte ceilings, IN A SINGLE WRITE.** The test must assert the ceiling holds **with the audit row present** (it is part of the kept set, not an extra row): for the incident's distribution, **243 entries in the file** (242 history + 1 audit) at **≤ 65 503 B**, with **384** rows rotated to `releases/journal-history/<UTC-ts>.<NNNNNN>.json` and the audit row carrying `dropped=` / `range=` / `archive=` / `reason=`.
6. **On-disk target rule** — with a torn ledger and an absent sidecar, R-DISK resolves the on-disk candidate; with an empty or ambiguous candidate set it **halts for a human** (G3′).
7. **Sidecar semantics** — the sidecar is always a complete parseable document; it is **removed on txn close**; it is **discarded as stale** when its `run_id` ≠ the journal’s `in_flight.run_id`; it is **not consulted** while the journal parses; a torn/absent sidecar with an unreadable journal **halts**.
8. **Launcher purity** — G8: P-31 stays green; the launcher’s reader/writer tests run with **no python on PATH** (assert the launcher path works with python stripped from `PATH`).
9. **FIX 6 — no closer after the root close** — a candidate carrying a stray `]`/`}` after the document's root close is **never promoted** (the incident's byte-174348 signature), in **both** lanes.
10. **FIX 5 — the guard covers the append path and measures bytes** — a journal at/over the threshold must (i) **decline the rollback** (unchanged) **and** (ii) **refuse the append** rather than writing a document it cannot later read; the size reported in the refusal must be a **byte** count.
11. **FIX 8 — the truncated-mid-string row** — a `detail` persisted **truncated mid-string** (unclosed `[` inside a quoted string) must (a) not steer any extractor (string-aware extraction returns the correct extent) and (b) either be written with an explicit truncation marker or not at all.
12. **G10 — closable refusal** — after a refusing write, the txn is closable **without** parsing the journal; the sidecar carries the facts; `readyz` being unobservable does **not** block the closer.
13. **G12 — stale sidecar** — a stale sidecar (mismatched `run_id`, or older than the txn window) **cannot** be used as a target source, and cannot resolve a target different from the one it last recorded.
14. **FIX 7 — the fixture is the DEFECT CLASS** — the suite MUST fail against the broken writer on **F2-a** (ROW 72's actual bytes: a CLOSED string whose content was cut so the `[` inside it never closes) **and** **F2-b** (a synthetic variant of the **EOF-in-a-string** class: a truncation that also removes the closing quote). **Two DIFFERENT classes; both required.** **A test that is GREEN against the broken writer is VACUOUS for this class** — the suite MUST assert that the broken writer is **RED** on F2-a/F2-b before the fix is accepted. The braces-in-strings case is a **separate, non-substitute** regression for string-literal awareness and MUST be labelled as such (it may legitimately be green before the fix).
15. **G13 — a size guard never declines a recovery path** — see §3.5.1 / §4.
16. **(F) D-P1.3 PIN — `journal.previous` is NEVER a silent fallback.** D-P1.3 is currently **PROSE-ONLY with no pin**, while the resolver **admits R4** and `rollback.sh:83-89` / `:108-116` **deliberately do not**. ⇒ **ADD A PIN: a test that FAILS if R4 (`journal.previous`) ever becomes a DEFAULT source** — i.e. it asserts that, with the journal readable and **no** caller-supplied target, **no** `--to`/`VERSION=`/`ROLLBACK_TARGET=`, **no** `rollback_requested` row and **no** valid `displaced_version`, the resolver **HALTS** rather than silently repointing to `journal.previous`. It must assert the **negative** (a halt, with the token named), not merely that a good target is sometimes found.

### 5.3-1 (v4.10) THE LANE'S PIN INVENTORY — AS LANDED

> **THE INVENTORY (this plan records the pins that EXIST, not the pins it wishes existed).** Every row below is a **landed** pin in the tree at **`c368bc1d8`**.

| kind | count | where | what it pins |
| --- | --- | --- | --- |
| **python pins** | **4** | `tests/unit/tools/test_upgrade_journal_write_hardening.py` | **(FIX 1)** two rotations inside the **SAME second** **lose no rows**; **(FIX 3)** the keep set is the newest **CONTIGUOUS** run and the audit row's range is **truthful**; **(FIX 4)** the **SETTLED** document — **including the trim's audit row** — stays within **both** ceilings; **(x2b)** FIX 1's **cross-lane** pin — **BOTH python lanes** name the rotation archive `<UTC-ts>.<NNNNNN>.json` and a second rotation never overwrites the first one's archive. **That module is 17 tests over 15 pin ids** |
| **launcher legs** | **3** | `tests/packs/journal_launcher_rotation_unit_test.sh` | **(fix1-launcher)**, **(fix3-launcher)**, **(fix4-launcher)** — the launcher lane's counterparts of FIX 1 / 3 / 4 (the exclusive archive claim, the contiguous keep set, the settled-document ceilings) |
| **sidecar leg** | **1** | `tests/packs/journal_sidecar_unit_test.sh` | **(fix2-sh)** — the **shell** publisher renders UNKNOWN as **`null`**, never `[]` (`4782d82ae`) |
| **B7 legs** | **6** | `tests/unit/tools/test_upgrade_tools.py:4082` | the promote-shell pin **refuses** each of **six** mutations of the two sanctioned hunks (scratch repos) — exact-form allowlist, base = the **COMMIT sha** `2a734280b`, renamed test, no silent skip (§4 G1(ii)) |
| **`@derive-arch` rows** | **9** | `tests/fixtures/rollback_target_chain_cases.tsv` + `tests/packs/rollback_target_chain_parity_test.sh` | the **derive-arch** rows run through the **`RDP_ONLY=derive`** leg, which executes **BOTH** derivations — the **live shell** derivation and the **python reference oracle** `_derive_archive_facts` — on the **SAME** row and compares them. **Previously NOTHING compared them** (§3.5.2-1) |
| **B2 rows** | **2** | `tests/fixtures/rollback_target_chain_cases.tsv` | the quarantine **EMPTY-vs-UNKNOWN** rows, **both directions** — the shell pair and the python engine must agree (§3.5.1d-1) |

**THE REGISTERED PACK:** **`tests/test_journal_verdict_shell_lane.sh`** — the lane's shell-verdict smoke, **registered** in `.agents/tester/PACKS.md` (`713cb140e`) with the tester's **measured cells** pasted and **labelled with the sha measured at**.

**⚠ DISCLOSED LAG — the R2-a letters (v4.10):** PACKS.md's **`journal_write_hardening`** row (`:2385`) does **not** carry the **four R2-a legs** — **FIX 1** (two same-second rotations lose no rows) · **FIX 2** (the publisher's `null`) · **FIX 3** (the contiguous keep set) · **FIX 4** (the settled document stays within both ceilings). **The python pack's own docstring says so** (*\"The three R2-a review-fix pins (NOT yet lettered in PACKS.md's row)\"*). **Left to the tester's registration — NOT fixed here**: the tester's row is not this lane's file to edit.

**THE INVENTORY'S OWN TRUTHFULNESS RULE (`c368bc1d8`):** the inventory is enumerated **in the test module's docstring** (not only here), and it states that the **x2 pins compare the LANES TO EACH OTHER, never to the plan's numbers** — *a lane that disagreed with the plan but agreed with the other lane would still pass them.*


### 5.4 Existing tests to extend

| target | extension |
| --- | --- |
| `tests/test_release_journal.sh` §5 (`:988-1001`; torn = truncated only) | the tear-class generator (**T1–T8**), the cross-family verdict pin, validate-before-promote, the bound pin, the trim's audit row |
| `tests/test_journal_splice.sh` §4 (`:334-350`; torn refusal exit 78) | T1–T5 + the "candidate must parse before replace" pin |
| `tests/packs/preflight_journal_parity_test.sh` (27-fixture verdict/stdout parity) | add **T1–T8** to the corpus so shell-vs-helper parity covers every class |
| `tests/unit/tools/test_upgrade_journal.py` | `journal_write` crash/ENOSPC; candidate-validation gate; the longest-valid-prefix read; the verdict vocabulary |
| `tests/unit/tools/test_upgrade_journal_sweep_liveness.py` | closer parked on a torn ledger ⇒ the **out-of-band request** path fires. **⚠ (v4.10, `f7d37608c`, B8) THE PIN NOW PINS THE REAL BEHAVIOUR:** the old pin guarded a **fallback that NEVER EXISTED**. **As landed it pins `_executor_alive_recent`:** a **stale heartbeat + a LIVE pid ⇒ alive** (via signal 2) · a **stale heartbeat + a DEAD pid ⇒ false, EVEN WITH a fresh `owner_heartbeat_at`** (`owner_heartbeat_at` has **ZERO writers** — the freshness that matters is the shell `in_flight.last_heartbeat`). **Proven by a copy-only plant.** |
| `tests/test_launcher.sh` (`:524-544` sweep-defer contract) | **F1 as the launcher's input ⇒ the launcher must not write a malformed document** (root-cause pin on `_js_json_sub` + the `${hist%]}` strip) — **pure shell, no python**. **v4.1 — FIX 7: the fixture must be the DEFECT CLASS — (a) ROW 71's ACTUAL BYTES (truncated mid-string, unclosed `[` inside a quoted string) and (b) a SYNTHETIC VARIANT of the same class.** A fixture whose in-string brackets are *balanced* **passes** the old blind counter and reproduces nothing — it is **GREEN against the broken writer** and **not** an acceptable substitute. The braces-in-strings case is kept ONLY as a **separate, non-substitute** regression for string-literal awareness, labelled as such. |
| `tests/packs/promote_handback_halt_serving_green_test.sh` (P-31, `:876-912`) | the purity scan stays green **without** a baseline relaxation (G8) |
| `tests/test_atomic_flip.sh` (extend) | **⚠ (v4.10, RE-SCOPED) NOT LANDED IN THIS SLICE.** With a torn ledger the closer now **RESOLVES** the target and **RECORDS** the out-of-band disposition on disk (`closure{requested, resolved_target}`) — **the `current` → N-1 repoint is NOT performed by this slice** (no executor lands it; the daemon never repoints). The journal is untouched either way. **The repoint half is slice 2c** (D5-2, §9.2) |
| **✅ (v4.9, slice 2b — AS LANDED) the parity pack's MUTATION LEGS now run in a THROWAWAY COPY pinned to the committed baseline** | with a **post-run byte-identity gate on every exit path** (`EXIT`/`ERR`/`INT`/`TERM`) **and an entry guard on a dirty surface** — the Leader's binding is satisfied, and the hazard (`wt.hazard.journal-tearproof.pack-mutation-in-shared-worktree`) is closed at the tooling level. **⚠ (v4.10, `e798011b6`, G) THE DIRTY-SURFACE GUARD WAS A TAUTOLOGY — and it now REFUSES:** the pre-fix guard copied `git show HEAD:<file>` and asserted the copy equalled HEAD ⇒ it **could never fail**. **As landed it runs `git diff --quiet HEAD -- <path>` PER PATH and REFUSES with exit 78, NAMING the paths.** Proven in a scratch clone (**full pack 277/0** there) |
| **`tests/packs/rollback_target_chain_parity_test.sh` + `tests/fixtures/rollback_target_chain_cases.tsv`** | **RESOLVER PARITY PACK** — three resolvers: `lib.sh _rollback_target_resolve` (`:2236`), `launcher.sh _js_rollback_target_resolve` (`:2487`), python `rtc.resolve` (`daemon/services/rollback_target_chain.py:120`). The **sidecar + R-DISK add rungs** ⇒ the TSV gains **a case PER RUNG** (the current table has 55 lines with columns `name target live capture to current displaced previous expect_kind expect_value expect`; extend it with the **sidecar facts** and the **on-disk release set** as additional inputs) and **all three resolvers must agree on every case**. New cases: sidecar-present-and-valid; sidecar-vs-journal-disagreement (⇒ halt); sidecar-**stale** (⇒ discarded, never a target source); R-DISK with one eligible candidate; R-DISK with zero (⇒ `no_previous_release`); R-DISK with a tie surviving the tie-breaks (⇒ `rollback_target_ambiguous`); R-DISK where the resolved candidate is `rollback_safe=false` (⇒ **the manifest-gate halt**, never a silent slide to N-2). |
| **new** `tests/packs/journal_tear_injection_unit_test.sh` | the §5.1 crash-injection matrix |
| **new** `tests/packs/journal_sidecar_unit_test.sh` | the §5.3 pin-7 sidecar semantics (atomicity, GC, staleness, read policy) **+ pin-12 (closable refusal) + pin-13 (stale sidecar)** |
| **(C2-a) `tests/test_launcher.sh:2422-2427` (§13e) — INVERT, DO NOT BREAK** | **this pin currently asserts the OPPOSITE of the fix:** *"13e quirk preserved: brace-in-string terminates walk"* expects `'{"x":"y}rc=0'` from `_jsf_sub '{"a":{"x":"y}z"},"b":1}' a` — i.e. it pins the string-blind truncation as correct. `launcher.sh:819-823` says so in the source (*"quirk preserved deliberately, **pinned by the tests**; changing it would CHANGE verdicts on existing journals"*). ⇒ **the pin must be INVERTED, not deleted:** it becomes *"the extractor REFUSES a truncated-mid-string candidate (row 71's shape)"* — **RED before the fix, GREEN after.** A deleted pin is a lost regression; an inverted pin is the F2 regression. |
| **(C2-b) `tests/helpers/preflight_pack_common.sh:142-149` — RE-CUT OR NARROW THE BASE ORACLE** | the parity pack's `pf_base_oracle` extracts the **BASE** bodies verbatim from `git show "$PF_BASE_REV:scripts/upgrade/lib.sh"` (`PF_BASE_REV=b1183a637649f94c23b94dfc745df44381dc54ab`) and compares **OLD ≡ NEW by rc + stdout SHA**. **`cmp_verify` cannot assert NEW ≡ BASE on rows whose semantics the plan deliberately changes** (T3's verdict move is the concrete case: BASE says `unbalanced`, NEW says `ok-with-trailing-bytes`). ⇒ **re-cut the oracle's expectations for the changed rows (an explicit `expect_new` column), or narrow the BASE comparison to the UNAFFECTED corpus rows and pin the affected ones separately.** Leaving it as-is turns the fix red on its own parity pack for the *right* reason and the *wrong* signal. |
| **F2 fixtures are ADJACENT to `tests/fixtures/journal/09-braces-inside-string.json`, NOT a replacement** | that fixture **already exists** (12 B; `CORPUS.md:25` — *"string-awareness: braces/brackets inside a value are not counted; ACCEPT"*) and it is the **CLOSED-bracket** case. **F2-a/F2-b are new, adjacent fixtures** (the **UNCLOSED**/truncated-mid-string class) and are **added alongside** row 09 — which stays green as the separate string-literal-awareness regression (§3.1). |
| `.agents/tester/PACKS.md` | register the two new packs + update the `release_journal_unit_test` row (`:3890`/`:4357`), the `preflight_journal_parity` row (`:2383`) and the `rollback_target_chain_parity` row (`:2087`) with the new legs. Invocation shape: `timeout 300 bash tests/packs/<name>_unit_test.sh`, wrapped in the house fence — per-variable `env -u POSTGRES_*` scrub, `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pinned explicitly, `ENSEMBLE_SELF_ENV=dev`. **⚠ (v4.10) the lane ALSO registered `tests/test_journal_verdict_shell_lane.sh`** (`713cb140e`), with the tester's measured cells pasted and labelled with the sha measured at — **and the R2-a letters lag on the `journal_write_hardening` row is DISCLOSED, not fixed** (§5.3-1). |

---

## 6. D5 — sandbox drill legs (never live)

Sandbox only: throwaway install root under `mktemp -d`, FAKE_HOME + escape guard, fake unit/binaries, no systemctl, no live install, `ENSEMBLE_SELF_ENV=dev`.

### 6.1 THE ONE THING THE DRILL MUST PROVE — and the ONE thing the incident proved it does NOT

> **THE INCIDENT PROVED THE NEGATIVE.** On 2026-12-01 the system had **a torn ledger AND an open txn** — the exact pair this drill is built for — and the outcome was **~34 minutes of dark and NO rollback at all**. The incident proves that this pair **does not** produce a rollback. It proves the *opposite* of what the drill is for.

> **THE ONE THING THE DRILL MUST PROVE:** *a **torn ledger plus an open txn** must still yield an **UNATTENDED rollback to N-1**.* Not a human-visible alert; not a "the operator can read the sidecar" — an **unattended** rollback **that lands the install on N-1** with no operator present, driven by the **out-of-band** path (the sidecar + R-DISK), while the journal is unreadable and unwritable. That is the contract D3 and the sidecar exist to satisfy, and it is **the one thing the incident demonstrated the system does NOT do**.

> **⚠ (v4.10) WHAT THIS SLICE PROVES vs WHAT IT DEFERS — the drill's GOAL is unchanged; its SCOPE is not.** The goal above is the lane's contract and it stands. **What the code as landed delivers is the RECORDING half; the EXECUTING half is slice 2c.**

| half | who | as landed | where |
| --- | --- | --- | --- |
| **RESOLVE** | the daemon closer | with a torn journal and a **BOOTABLE** daemon, the closer resolves the **correct** target from the sidecar (`rtc.resolve(..., journal_readable=False, sidecar=facts)`) ⇒ `resolved_target` | §3.5.1c (ii); §3.5.1b's closer sequence |
| **RECORD** | the daemon closer | it writes the request **out-of-band**: `closure{requested:"rollback", resolved_target}` — a **REQUEST**, recorded in the sidecar | `upgrade_journal_sweep.py` `_closer_close_out_of_band` |
| **EXECUTE** | **nobody in this slice** | **NO executor lands it** — the daemon **never repoints**; the launcher-side executor is **slice 2c** | §9.2 RESIDUAL 3 |

⇒ **D5-2 in this slice asserts RESOLVE + RECORD. It does NOT assert a landing.**

> **THE SEMANTIC GUARD (do not "fix" this by rolling back on an unprovable verdict).** **D5-3 is the NEGATIVE leg and it is load-bearing.** The tempting shortcut after this incident is *"if the journal is unreadable, just roll back"* — that is **exactly** the failure the brief's claim (d)/(g) already collapsed: it would turn an **unreadable ledger** into an **automatic mutation** of the live install on no evidence at all. **D5-3 pins the opposite semantic: a hand-back budget expiry — the 03:15Z semantics — remains HALT-FOR-HUMAN**, exit 78, txn OPEN, **no** repoint, **no** auto-rollback, and **a torn ledger does not change that.** The distinction is: **a torn ledger must never *block* a rollback that has already been DECIDED on evidence; it must never *author* one.**

| leg | setup | assertion |
| --- | --- | --- |
| **D5-1 (positive)** | post-flip **gate verdict** (`gate_fail_reason` set — e.g. a stub `/readyz` → 500 so the readyz gate fails) | **auto-rollback completes with NO human intervention**: `current` → N-1; stop/repoint/hand-back all ran; the journal is **consistent** (`current` = N-1, txn closed, `previous` normalised); the `rollback` history row lands; the rollback counter/cooldown armed |
| **D5-2 (torn ledger)** | same as D5-1, but the journal is **torn** (F1) at the moment the rollback decides to act, **with a valid sidecar**. **⚠ SCOPE (v4.9, §9.2): this leg assumes a BOOTABLE daemon** — the daemon-side closer is the actor. **A torn journal PLUS an unbootable daemon is the ACCEPTED RESIDUAL (§9.2) and is NOT covered by this leg** — it halts for a human, loudly. | **the closer RESOLVES the correct target from the sidecar and RECORDS the out-of-band rollback request — `closure{requested:"rollback", resolved_target}` — and NO executor lands it in this slice** (the daemon never repoints; the landing is slice 2c, §9.2); the disposition is recorded **out-of-band** via **`write_rollback_facts(install_dir, …)`** (the daemon-side API from **(B)**, followed by `clear_rollback_facts()` when the closure is confirmed) — **the function is NAMED, not paraphrased**; the journal is left **byte-unchanged**; the next boot reconciles |
| **D5-3 (NEGATIVE — guard rail G3) — BUDGET EXPIRY** | a gate whose **hand-back VERIFY budget expires** (`promote.sh:949-983` / `lib.sh:562 _enforce_deadline`) | **halt-for-human preserved**: **NO** auto-rollback, **NO** repoint, the txn stays OPEN, exit 78 — and a torn ledger does **not** change this. **This is the D5-3 that must survive the fix** (§6.1). |
| **D5-3b (NEW — DISTINCT from D5-3) — HAND-BACK FAILURE** | the **hand-back itself FAILS** (`restart_via_launcher` returns non-zero — the 03:15:23Z event: systemd `status=1/FAILURE`, `promote.sh:949-983` in the running tree) | **an ABORT, not a budget halt**: the promote exits non-zero with the txn left OPEN — **NOT** exit 78, **NOT** the D5-3 semantics. **The two events are DISTINCT and the drill must prove they behave differently** (§0.2). A budget expiry = *the verifier stopped waiting* ⇒ halt-for-human; a hand-back failure = *the hand-back did not happen* ⇒ abort. |
| **D5-4 (size-guard park)** | journal at/over the size bound, stale flipped txn | the launcher does **not** decline recovery because of size; the daemon closer is reachable |
| **D5-5 (validate-before-promote)** | a writer whose candidate does not parse (F1 shape) | the previous journal is **byte-identical** afterwards; no partial file promoted; a loud refusal is emitted |
| **D5-6 (target ambiguity — G3′)** | two candidate releases with the **same** `staged_at`, ledger torn, sidecar absent | the rollback **halts for a human** (no arbitrary pick) |
| **D5-7 (sidecar absent + torn ledger)** | torn journal **and** no sidecar, with **exactly one** eligible on-disk candidate | **⚠ (v4.10) RE-SCOPED — this leg asserts the RESOLUTION, not a landing.** R-DISK is the resolver's **last rung** (exercised by the parity pack's TSV rows), but the as-landed closer path **requires a VALID sidecar** — **absent ⇒ the loud `sidecar_missing` halt** (§3.5.1c (iii)) — so the **landing on N-1 is slice 2c**, not this slice |
| **D5-8 (quarantine unknown vs quarantine stale — G12)** | (a) torn journal **and** a sidecar whose `quarantined` state is unknown/absent → **HALT (fail closed)**; (b) torn journal **and** a sidecar whose `run_id`/age marks it **stale** → it is **discarded** and can **never** resolve a target different from the one it last recorded; (c) after a **successful** journal write, the quarantine marker is **cleared** (the install is not left permanently quarantined) | all three branches distinguishable, each with its own loud token |
| **D5-9 (NEW — closable refusal — G10)** | a writer refuses (candidate fails validation) while a txn is OPEN, and the journal is then unreadable | the txn is **closable without parsing the journal** (the sidecar carries the facts); the closer's readiness is **not** gated on `readyz` being green; a successful later write clears the quarantine; if the sidecar is **also** missing/torn the outcome is the **current loud halt-for-human** (never silent) |
| **D5-10 (NEW — the D0 shape end-to-end)** | a synthetic journal containing a **truncated-mid-string** history row (the FIX 7 fixture) at/over the size threshold, with the launcher sweep about to append | the launcher **refuses the append** (FIX 5), the candidate is **never promoted** (FIX 6), and the journal is left **byte-identical** — the 03:16:18.246Z outcome cannot recur |

**Non-goal for D5:** no live-host promotion, no real unit, no real daemon, no real PG.

---

## 7. Cross-check against the independent maintainancer lane

The maintainancer lane produced an **independent byte read of the same file**; a second forensic lane then produced a **byte-for-byte reproduction** (§1.1). The v3 predictions are recorded here so the reads can be compared in one pass. **Any divergence is to be flagged to the Emperor/leader — not silently resolved.**

| # | quantity | v3 prediction | v4 MEASURED | basis |
| --- | --- | --- | --- | --- |
| 1 | valid-prefix end offset | **byte 173 988** (char 173 563) | **byte 173 988** (char 173 563) | `json.JSONDecoder().raw_decode` on the whole file |
| 2 | fragment length | **362 bytes** (356 chars) | **362 bytes** | 174 350 − 173 988 |
| 3 | fragment first bytes | `, {"ts":"2026-12-01T03:16:17Z","event":"swee` | **identical** | direct read of `F[173988:174032]` |
| 4 | fragment last bytes | `launcher never rolls back in this regime"}]\n` | **identical** | direct read of `F[174306:174350]` |
| 5 | is the fragment a slice of the file's **own** earlier content? | **NO** — the fragment is **new** content | **CONFIRMED — NO** | its `ts` occurs once in the file; the prefix contains 3 earlier `sweep_deferred` rows, none with this ts |
| 6 | the pre-write file | **173 988 bytes**, parses cleanly, **zero** trailing bytes, **625** entries, last row `2026-12-01T03:15:22Z watchdog_restore`, `current=v0.31.68`, `in_flight.flipped=true` | **CONFIRMED** — valid, 625 entries, last row `2026-12-01T03:15:22Z` | §1.5 |
| 7 | the `"history": [` space marker | present (both python writers use compact separators ⇒ only the launcher produces the space) | **CONFIRMED — corroborating only** | §1.9 |
| 8 | the reproduction | the launcher’s own `_js_history_append` yields **174 350 bytes**, identical except the row’s `ts` | **CONFIRMED** — `(out+"\n") == observed` is **True** against a faithful port of the LIVE `releases/v0.32.0/launcher.sh` (sha256 `d052758b…`) | §1.1 |
| **9 (NEW)** | **the 8 143-B region between the history close and the document's final `}`** | *(v3 did not predict this — the second forensic lane claimed a "byte-identical duplicate span")* | **REFUTED — it is NOT a duplicate.** The region is the **genuine tail fields** (`pending_op` … `db_preflight`); **0** repeated 120-byte windows inside it; `"db_preflight"` appears **twice** only because `pending_op` carries a **nested** `"db_preflight":null` plus the **top-level** field; **no** duplicated top-level key; whole-file `"ts":"` count = **626 = 625 + 1** | §1.4 |
| **10 (NEW)** | **the trigger's in-string bracket census** | *(v3 did not predict this)* | **165** brackets inside quoted strings in the history array; **first blind-vs-string-aware divergence at absolute offset 20930**; **39** history entries whose `detail` contains a bracket — **first at index 71 (the COMPLETE, balanced `executor_exit` row)**; **the trigger itself is index 72** (`sweep`, 239 chars, 1 `[` / 0 `]`), and it is the **ONLY** row in the file whose `[`/`]` counts differ | §1.3 |
| **11 (NEW)** | **the abort site** | *(v3 said `rollback.sh:91`)* | **CORRECTED — `promote.sh:949-983`** (running tree `50921ed65`); `rollback.sh` **never invoked**; narrative `grep -ci rollback` ⇒ **0** | §1.6 |

**⚑ DIVERGENCE FLAG (escalate, do not resolve silently):** if any independent read reports a different prefix end offset, a different fragment length, a fragment that IS a slice of earlier content, a pre-write reconstruction that does **not** parse cleanly, **or a duplicate span in the 8 143-B region**, then §1.4's byte adjudication and the D0 attribution are in question and the divergence must be escalated before implementation.

---

## 8. Open items / contingencies (evidence-limited)

**Tag column: PROVEN / HYPOTHESIS / REFUTED (per the §1 legend) — §8 is where the unproven largely lives, and it is labelled as such.**

| item | Tag | status |
| --- | --- | --- |
| **Why did the launcher’s `_js_json_sub` overrun at 03:16:17Z but not at earlier boots?** | **PROVEN** (the mechanism) / **HYPOTHESIS** (why *this* boot) | The overrun needs a `detail` whose in-string brackets drive the naive depth off — and the **only** such row in the file is **index 72** (`sweep`, 239 chars, 1 `[` / 0 `]`; **index 71 is the COMPLETE, balanced** `executor_exit` row). The hazard has existed since then, but the wrong document materialises only when the **`${hist%]}` strip is a no-op** *and* the malformed candidate is promoted. **Contingent:** the D4 root-cause pin (FIX 7's truncated-mid-string fixture + the T-classes) pins the *general* rule, not the specific trigger. |
| **Did the pre-03:16:18Z journal ever carry a fragment?** | **PROVEN** — NO | **Answered — NO.** The pre-write file has **zero** trailing bytes (§1.5). |
| **Was python3 on PATH for the launcher at those boots?** | **HYPOTHESIS** (not determinable; **not load-bearing**) | **Not determinable** from the artefacts — but **not load-bearing**: the tear was produced by the launcher’s own **shell** writer, which uses no python. Independently: the launcher has **no** python dependency today (§3.1). |
| **The launcher’s own stdout for 03:16:17Z** | **PROVEN** (not preserved — attribution rests elsewhere) | not preserved ⇒ the origin is attributed by **four independent facts + byte-level reproduction**, not by a matching log line (§1.1). |
| **Launcher durability** | **PROVEN** (the residual is a measured bound — G9-b) | **RESIDUAL (G9) — re-ruled with the measured filesystem.** The exposure window is bounded by the fs **commit interval (30 s)** on ext4/`data=ordered`, **not zero**, and the bound is a **filesystem** guarantee, **not a code** guarantee (§4 G9-a/G9-b). |
| **Quarantine cannot be honoured from on-disk state today** | **PROVEN** (journal-only) + **DESIGN** (the sidecar) | journal-only (`lib.sh:2471`); the **sidecar** (§3.5.1b, ruling C-1) is the mechanism that makes it available on the fallback path. If the sidecar is missing/torn or its quarantine state is unknown while the journal is unreadable ⇒ **HALT (fail closed)**; a **stale** sidecar is discarded and can never resolve a different target (§3.5.1d). |
| **`daemon/mcp/init_guard.py:578` trim interaction** | **HYPOTHESIS** (the interaction is unverified — no test exists yet) | it runs *after* an MCP-class append and re-writes the whole document atomically; with §3.4 it must also honour the bound (it uses `journal_write`, so it inherits §3.2 + §3.3). |
| **The `$$` tmp-name collision** | **HYPOTHESIS** (latent; **no observed instance**) | latent, not the cause; hardened under §3.2 row 9. |
| **Citation drift in the binding rulings** | **PROVEN** | the ruling cites `_rollback_target_valid` at `lib.sh:2236-2245`; the **actual** definition is `lib.sh:2205-2213` (`:2236` is `_rollback_target_resolve`). This plan uses the accurate line. |
| **F-6 — DELIBERATELY EXCLUDED (v4.9): `promote.sh:1473-1507`'s post-repoint bookkeeping still EXITS via `journal_fail_loud`** | **OPEN FOLLOW-UP (out of this lane's scope)** | G1(ii) names only two `promote.sh` hunks, so extending the degrade to the post-repoint bookkeeping **requires a plan amendment + its own slice**. **Recorded here so it is not mistaken for an oversight**, and so the next slice does not have to rediscover it. |
| **The FOUR trees** | **PROVEN** (four-tree direct read, §1.6) | the RUNNING tree (`50921ed65`, scripts-pin), the FIX tree (`origin/latest` `2a734280b`) and the **LIVE release payload** are **byte-identical** at this construct and share the numbering (`:950`/`:981`/**`:983`**); only the STALE dev checkout (`bf4bfde6e`) has the same construct at `:639-644` and **comment blocks** at `:660-663`/`:770` where the running tree has **live code**. **Every citation must name its tree** (§0). |
| **The incident-time disk figure** | **HYPOTHESIS** (reported, not verified) | the "~17 GB free at 03:04Z" figure is **reported, not verified** here; the measured figure at amendment time is **94 G avail**. The ENOSPC refutation does not depend on it (no ENOSPC errno; one filesystem; temp+rename cannot tear). |
| **The `operator_recovery` journal row** | **PROVEN** (the row asserts it) + **REFUTED** (the asserted `.env` action) | asserts a `.env` action **no artefact supports** and backdates the rebuild ts by ~26 min (§1.8). **The row is not evidence.** The `.env.pre-ragflag.20261201T035050Z.bak` copy (mtime 2026-11-30 20:12:55, byte-identical, 62 keys, `RAG_IS_REQUIRED=true` on line 44 in both) is the evidence. |

### 8.1 (v4.10, PART 2) THE DEFERRED LEDGER — every open item, with its disposition

> **THE RULE FOR THIS LEDGER:** every row here was **OPEN at the start of this commit**; the **disposition** column says what — if anything — this commit did. **Only row J was closed by it.** **Where Part 3's re-review changed a disposition, the row says so (`SUPERSEDED by §8.2 …`)** — **nothing below may be read as fixed unless its disposition says so.** **Rows marked "in flight" are the CURRENT disposition, not final.**

| # | item | what is true (the facts) | disposition |
| --- | --- | --- | --- |
| **A** | **W-2 — a SCOPED cross-family divergence** (the reviewer's optional; **NOT fixed by leader ruling**) | the launcher's structural check answers **`ok`** where **BOTH python families answer `truncated`** for a **balanced-but-not-a-document** input (e.g. `{"a":1,}`, `{'a':1}`); **the pinned parity set has no such row.** **The python families are AUTHORITATIVE for the daemon's read** (`journal_read` ⇒ refuse ⇒ `JournalTorn`); **the launcher's write gate is defence-in-depth on its OWN well-formed output, which never produces that shape.** ⇒ **§5.3's "one agreed verdict" is SCOPED to the PINNED input classes, not universal** (pin 3 now says so) | **SUPERSEDED by §8.2 A6** (the re-review landed **APPROVE-WITH-NOTES**): the divergence's four conditions — **DIRECTION / CONSEQUENCE / REASON / PIN** — are recorded there, and it is now a **pinned tear-class row** (still **NOT** a parity-asserted row). **The follow-up stands:** align the launcher's structural check to the python families' `truncated` verdict, then promote the row to an asserted one |
| **B** | **the reviewer's remaining optionals** | one line each — the table below | **DEFERRED** (each with its own reason) |
| **C** | **the anchoring divergence class** (leader ruling) | the LIVE shell's archive-facts derivation stays **UNANCHORED**: the python oracle now mirrors it and the 9 `@derive-arch` rows pin the agreement (§3.5.2-1); **tightening the live lane could reject a row it accepts today and HALT a rollback that previously proceeded — the incident's own failure mode** | **NOT FIXED by ruling** — a tightening is **its own slice with its own drill** |
| **D** | **the TAB-munging quirk** | the shell's `${matched##* }` (`scripts/upgrade/lib.sh:4117`, `:4140`) assumes a **SPACE** between a key and its token — a **TAB** makes the shell keep `target<TAB>v1` | **REPORTED, NOT FIXED** (a shell behaviour change) |
| **E** | **the SC3 lane red** | `_journal_quarantine_items` (`scripts/upgrade/lib.sh:3466`; called at `:3175` / `:3506`) — the char-stepping walk — is a **lane-added** function whose rewrite is its own slice | **SUPERSEDED by §8.2 A1** — the re-review **PROVED** the red is **OUR lane's** ⇒ an **EXPLICIT, DOCUMENTED WAIVER** (a **KNOWN, WAIVED** red, never an unknown one); the census pack carries the annotation; the follow-up (rewrite as an awk pass + mirror in the launcher twin) is **its own slice** |
| **F** | **the pre-existing reds — ATTRIBUTED, NOT OURS** | (i) `promote_handback_halt_serving_green_test.sh` **136/4** — identical at the merge-base; (ii) the refusal-vocabulary census's **inherited wrong `spec_line` pointers**; (iii) **3 base scanner violations in `scripts/upgrade/stage.sh`**; (iv) `tests/test_rollback_target.sh` **C6** (the sweep's adopt path — identical at the pre-turn tip); (v) the preflight census's **brittle-red history at the base** ("want 26" vs found 37) | **ATTRIBUTED** — proven pre-existing at the base; **not churned** (the lane's attribution rule: attribute first, fix only our diff). **The 3 census failures are listed in §9.1c** — attributed, identical at `2f2d8a7f3` in a clone |
| **G** | **the two declared drill gaps** | (i) **no whole-ceremony promote exercise** — the components D5-1 / D5-3b are covered, and a new D5-8 leg is being added to the sandbox re-run; (ii) **D5-7's R-DISK rung is absent from the tester's fixture** but **pinned by the parity TSV** | **DECLARED GAPS** — (i) in progress on the tester's side; (ii) covered by the TSV; the fixture row is **not added** here |
| **H** | **the `tests/test_atomic_flip.sh` extension (§5.4)** | re-scoped in v4.10 Part 1 — the torn-ledger **repoint** is slice 2c; the closer **records** | **OPEN — NOT LANDED** |
| **I** | **PACKS.md's R2-a letters** | the four R2-a legs (FIX 1 / 2 / 3 / 4) across two packs are not lettered in the `journal_write_hardening` row (§5.3-1) | **TESTER-OWNED** — not this lane's file |
| **J** | **the `phase1-plan.md:250` cell** | `.agents/shared/planning/promote-db-preflight-validation/phase1-plan.md:250` cited the OLD, since-renamed test name `test_promote_shell_untouched_by_this_lane` | **CLOSED BY THIS COMMIT** — that one cell now cites `test_promote_shell_change_is_confined_to_the_two_sanctioned_hunks`; **nothing else in that file changed** |
| **K** | **the tidier's nits — ADDRESSED (N27–N41)** | the addressed table below | **RECORDED**; **any nit the re-tidy still reports open is appended in a PART 3** (on the leader's next dispatch) — not pre-filled, not guessed |

**B — the reviewer's remaining optionals, one line each, ALL DEFERRED:**

| id | the fact | why it is deferred / the follow-up |
| --- | --- | --- |
| **W-4** | the out-of-band closure write is **not serialized against the journal lock** — **last-writer-wins, not a wrong target** | DEFERRED — **bounded** (the exposure is a lost *record* race, never a wrong target) |
| **W-5** | `fsync_journal_boot` (`daemon/api.py:3953`) is an **unlocked read-modify-write at boot** | DEFERRED — **bounded** (a boot-window read-modify-write) |
| **W-6** | R-DISK's exclusion set is only **{live, target}** when the journal is unreadable; **the outcome is a halt, not a wrong rollback** | DEFERRED — **fail-closed** (the outcome is a halt, not a wrong rollback) |
| **W-7** | a valid **in-memory R0 does not short-circuit** on the unreadable path | DEFERRED |
| **W-8** | the closer's info-log tuple **omits `closed_out_of_band`** (`upgrade_journal_sweep.py:2607-2612`) | DEFERRED — **log-only**; the disposition itself is still recorded, and the halt stays **loud** |
| **W-9** | `journal_warn_loud`'s documented **PIN is false for `promote.sh`'s `\|\|`-fallback call shape under `set -e`** — **harmless today because `promote.sh` is `set -u` only**; fixing it needs `\|\| true` at `promote.sh:1276` / `:1473`, which **would alter the two sanctioned hunks and re-pin B7's exact-form allowlist** | **PULLED FORWARD and FIXED** (§8.2 A5) — the `\|\| true` landed **inside** the two sanctioned hunks (their count did not change); **the residual is only the doc's overclaim** (**T2**, §8.3) |
| **W-10** | the closer's **write-refusal arms don't take the out-of-band close** | DEFERRED — **fail-closed** (a refused write does not close) |
| **W-11** | the sidecar hook's refresh **writes back facts read before the journal write** | DEFERRED — **bounded** (the next write refreshes the facts) |
| **W-13** | R-DISK's ordering fallback uses the **directory mtime** (`daemon/services/rollback_target_chain.py:309`) | DEFERRED — **bounded** (the mtime is a fallback ordering only) |
| **W-14** | **F-6** — three post-repoint record gates still `journal_fail_loud`; **the plan's deliberate exclusion** (the F-6 row in §8's table above) | **DELIBERATELY EXCLUDED** — needs a plan amendment + its own slice |
| **W-15** | the archive-write **failure token differs between lanes**; **behaviour correct** | DEFERRED — **loud** in both lanes; the **behaviour is correct** (the token text is the only difference) |

**K — the tidier's nits ADDRESSED across the three commits (recorded so they are not re-reported):**

| commit | nits closed |
| --- | --- |
| `6bc30426f` | **N27** (folded into B10 — `journal_splice.py`'s contract) · **N28** (`lib.sh`'s fallback comment split per trigger) |
| `5910f5a9e` | **N30** (the third rotation impl's x2 cross-reference) · **N31** (the MIRROR note widened) · **N39** (the rc-2 contract moved onto its producer) · **N40 / N41** (the sweep docstring, the dead argparse import, the rc table) |
| `c368bc1d8` | **N32** (the write-hardening docstring now names pin_d4 / pin_d6) · **N33** (the unread EXPECTED literal deleted) · **N34** (the stale `:1590` pointers replaced by the symbol) · **N35** (11 dead launcher locals) · **N36 / N37** (`test_journal_splice.sh`'s orphan comment + import alias) · **N38** (the unused `expected` bindings — the pins compare the lanes to EACH OTHER) |

⇒ **N27–N41 are closed AS LANDED** (they are in the frozen code, not deferred). **Any nit the re-tidy still reports open is appended here in a PART 3.**

### 8.2 (v4.11, PART 3) THE INDEPENDENT RE-REVIEW'S ITEMS — APPROVE-WITH-NOTES on the fix rounds

> **THE VERDICT:** the re-review of the fix rounds returned **APPROVE-WITH-NOTES**. Every note is recorded here **with its disposition**. **Two items are FIXED** (N-1, N-3), **one is PULLED FORWARD and FIXED** (W-9), **one is PINNED** (W-7), **one carries an EXPLICIT WAIVER** (N-2), **one is CONSTRAINT-BOUND** (W-14), **one is a SCOPED divergence carrying the reviewer's four conditions** (W-2).

| # | item | the facts | disposition |
| --- | --- | --- | --- |
| **A1** | **N-2 — the SC3 red is OURS: an EXPLICIT WAIVER** | the re-review **PROVED** `preflight_census_test`'s **SC3** (a char-stepping loop in `_journal_quarantine_items`, `scripts/upgrade/lib.sh:3466`, mirrored at `launcher.sh:3615`) is **RED at the fix tip AND at the merged tip**, but **GREEN at the merge-base** ⇒ **our lane owns it** | **⚠ AN EXPLICIT, DOCUMENTED WAIVER — A KNOWN, WAIVED RED, NEVER AN UNKNOWN ONE.** **THE RATIONALE (leader ruling):** SC3 is a **SHAPE** rule (char-stepping in shell); the function is **functionally verified** (the three rc-3 causes; the sidecar parity 83/0); and **rewriting a safety-critical quarantine reader at hour 45 of the lane is a worse risk than a recorded shape deviation**. **FOLLOW-UP (its own slice):** rewrite `_journal_quarantine_items` as an **awk pass** and **mirror it in the launcher twin**. The census pack already carries the annotation (*"KNOWN LANE RED (NOT part of this accounting)…"*, `tests/packs/preflight_census_test.sh:168`) |
| **A2** | **N-1 — the archive-reservation leak is FIXED, with the artifact named** | **BOTH python lanes now RELEASE the archive reservation on the `if not rotated` early return** (`daemon/tools/upgrade_journal.py:1362`, `scripts/upgrade/journal_splice.py:828`). Previously a **0-byte, unparseable** archive was left behind, and because `newest_archive_facts` picks **newest-by-name**, it **MASKED older real archives** and silently defeated the R-ARCH rung (a fail-closed fall-through — never a wrong target) | **FIXED.** **THE PROOF (the artifact):** the **pre-fix** clone left a **0-byte** archive beside the real one, `newest_archive_facts` returned `None`, and the daemon logged *"UNREADABLE/UNPARSEABLE … the rung falls through"*; **post-fix no 0-byte file remains and the REAL archive resolves** (`target: vOld`, `captured_previous: vPrev`). **THE PIN THAT DRIVES BOTH LANES:** `test_pin_n1_no_rotation_releases_the_archive_reservation` (`tests/unit/tools/test_upgrade_journal_write_hardening.py:865`) |
| **A3** | **N-3 — the DERIVE-ARCH grammar leg is now in the DEFAULT gate** | the leg used to run **only** under `RDP_ONLY=derive`, so a grammar regression could escape the standard gate | **FIXED.** **MEASURED:** the default run **223 s → 262 s (+39 s, +17.5 %)**, **PASS 282 → 301**, **FAIL = 0**, with its **own section header** and **isolation intact** (own `mktemp` scratch; the 9 `@derive-arch` rows are **not** resolver cases). **A grammar regression can no longer escape the standard gate** |
| **A4** | **W-7 — PINNED** | one TSV row: a **valid in-memory R0** while the sidecar names a **foreign release** ⇒ **`halt sidecar_conflict`** | **PINNED** — the row is **`sidecar-foreign-release-conflicts-with-valid-r0`** (`tests/fixtures/rollback_target_chain_cases.tsv:116`). **THE IMPLEMENTER'S SHAPE (recorded so the next reader does not "fix" it):** the sidecar names **`vZ`** — the fixture's **deliberately ABSENT** release — because an **existing-but-different** release is already pinned by **`sidecar-r-conflict-halt`** (row 102); the **stronger** case is that an **absent** release named by the sidecar is a **CONFLICT, never a candidate to fall through to**. **THE DISCRIMINATION (the row is not vacuous):** rename the sidecar's release to the capture ⇒ the outcome **flips to `resolve vD captured`** across **all three engines**. **LEADER CONFIRMS THE SHAPE** |
| **A5** | **W-9 — PULLED FORWARD and FIXED** | `\|\| true` after `journal_warn_loud` at **`promote.sh:1276`** and **`:1473`** — **INSIDE the existing sanctioned hunks** (the two-hunk gate was **measured 2 BEFORE** the commit, and the implementer's script would have **restored `promote.sh` to HEAD and stopped** had it been 3); `lib.sh`'s **false PIN** corrected to what is actually true (*"the caller SURVIVES only when it HANDLES that rc"*); **B7's exact-form allowlist re-pinned**, with the re-pin recorded; the `set -e` shape **measured old = non-zero, new = exit 0** | **PULLED FORWARD — FIXED.** **IT IS A SHAPE-ONLY CHANGE:** `promote.sh` is **`set -u` only today**, so it **changes nothing now** and removes a future **`set -e`** abort. (The residual — the doc's overclaim — is **T2**, §8.3) |
| **A6** | **W-2 — the SCOPED cross-family divergence, with the reviewer's four conditions** | **DIRECTION:** the launcher is **MORE PERMISSIVE** than **both** python families on the balanced-but-not-a-document class (`{"a":1,}`, `{'a':1}`) — the launcher answers **`ok`**, the shell's `journal_read` **refuses with rc 1**, the daemon answers **`truncated`**. **CONSEQUENCE:** the launcher may **re-promote a document the daemon refuses**, and the daemon then takes the **out-of-band close path** — **never a wrong target; every reader is fail-closed and loud**. **REASON:** the launcher is **python-free (P-31)** and has **no JSON parser**, so agreeing would mean **writing a real parse in awk**. **PIN:** the divergence is recorded as a **documented tear-class row** ⇒ a **pinned fact, not a free-floating comment** | **SCOPED DIVERGENCE — recorded, not aligned.** ⚠ **FOR THE RECORD: it is NOT a parity-ASSERTED row** — the parity pack asserts **three-engine AGREEMENT**, and a **permanent divergence cannot satisfy that**. **THE FOLLOW-UP:** align the launcher's structural check to the python families' `truncated` verdict and **then promote the row to an asserted one**. **§5.3's "one agreed verdict" stays SCOPED to the pinned input classes, not universal** (pin 3 says so) |
| **A7** | **W-14 — CONSTRAINT-BOUND, not optional** | the **three post-repoint record gates** in `promote.sh` (**`:1474`**, **`:1488`**, **`:1491`**) still `journal_fail_loud` (**exit**): on an unwritable journal the **failed version is NOT quarantined** and the **anti-flap counter is NOT credited** | **DEFERRED BY CONSTRAINT, NOT BY CHOICE — and it is NOT an optional item.** It is deferred **ONLY because the two-hunk rule forbids touching those lines** (G1(ii) sanctions exactly two hunks in `promote.sh`; W-9 landed *inside* them **without changing their count**). **Said explicitly so it is not inherited as an optional** |
| **A8** | **the remaining deferrable items** | W-4, W-5, W-6, W-8, W-10, W-11, W-13, W-15 — **already in §8.1** | **CROSS-REFERENCED, with the reviewer's one-line reasoning appended to each in §8.1** (**fail-closed** / **loud** / **bounded**) |
| **A9** | **the degraded arm's residual COST (the re-tidy's ASK)** | after a **failed stop/repoint**, the **degraded sidecar names `TO_VERSION`** while **`current` may still be the OLD release** ⇒ the next degraded resolve can still take **`halt sidecar_foreign`** | **DOCUMENTED, NOT REMOVED — a ≤24h operator-burden window.** Recorded **in this plan** and **in the operator runbook** (`docs/runbooks/upgrade-drills.md` **§B**) so an operator **inherits the cost knowingly**. The window is bounded by the sidecar's **24 h age bound**; the cost is a **named halt, never a wrong target** |

### 8.3 (v4.11, PART 3) THE RE-TIDY'S REMAINING NITS — DEFERRED / SCHEDULED (they do not block the land)

| id | the nit | disposition |
| --- | --- | --- |
| **T1** | the parity pack's mutation legs' `*) _pass` **credits any engine failure as a flip** | DEFERRED — the legs are a mutation harness, not a verdict oracle |
| **T2** | `journal_warn_loud`'s `set -e` PIN **overclaims** | **PARTIALLY CLOSED by W-9** (§8.2 A5): the `set -e` abort is gone; **the residual is the doc's overclaim** (the caller survives only when it HANDLES that rc) — DEFERRED, cosmetic |
| **T3** | the 30-row expected-verdict table is **duplicated in two packs** | SCHEDULED — de-duplication is a maintenance pass, not a behaviour change |
| **T5** | `test_launcher.sh` asserts verdict tokens **individually** (no set-equality) | DEFERRED — the weaker assertion is still an assertion |
| **T6** | the pack's exit is `FAIL>0 → 1`, so a **mutation-refusal SKIP exits green** (the HEAD-blob-missing half) | DEFERRED — **the dirty-surface half is now a hard exit 78** (§5.4, `e798011b6`); only the HEAD-blob-missing half remains |
| **C1** | the closer's `reason` docstring **enumerates a closed vocabulary the code exceeds** | DEFERRED — doc drift |
| **C5** | the refresh hook's `\|\| return 0` arms are **silent** against its warn-only doc | DEFERRED |
| **C6** | the `"run_id"` staleness arm is **unreachable at that call site** | DEFERRED |
| **D1** | `HALT_QUARANTINE_UNKNOWN` has **zero readers** and **contradicts the module docstring** | DEFERRED — doc/vocabulary |
| **H1–H7** | stale size-rationale headers · function-level imports · the byte-ceiling literal **×10** vs the named constants · two ISO parsers without a cross-reference · two fixtures without a trailing newline · `#!/bin/bash` in **5 of 6** new packs | DEFERRED — hygiene, one slice |
| **V2** | the launcher has **no `_js_rollback_notice` helper**, so a **NEW launcher notice can forget the marker** | DEFERRED — a new-notice foot-gun, not a live defect |
| **K1** | `rollback.sh`'s `CAPTURED_PREVIOUS` env hook has **no in-repo writer** | DEFERRED — an unused hook, not a broken path |

---

## 9. Deliverables

1. This plan (markdown only) — **v4.10 at this amendment** (markdown only; the code is frozen at `c368bc1d8`).
2. Implementation, in this order, each gated on the previous:
   - **§3.1 the reader — FIRST (N4, reordered)** — python lane: real JSON parse of the longest valid prefix + string-aware fallback; launcher lane: pure-awk string-aware extraction, **no python**, reusing the escape-aware idiom at `launcher.sh:969-973`/`:991-1025` and staying vectorized (the §13f perf gate) — with **one agreed verdict vocabulary** across both families. **WHY FIRST:** §3.3's validation predicates are stated in terms of §3.1's verdict tokens and in terms of the extractor this work produces; landing the gate before the extractor would leave the gate asserting a verdict the code cannot yet produce;
   - **§3.3 validate-before-promote** + the **D0** root-cause fix (string-aware `_js_json_sub` + the `${hist%]}` guard) + **FIX 5/FIX 6** — the change that would have prevented this incident;
   - **FIX 7** — the regression fixture in TWO classes: **F2-a = ROW 72's actual bytes** (a CLOSED string whose content was cut so the `[` inside it never closes — fixed by the string-aware extractor) **and F2-b = the synthetic EOF-in-a-string variant** (a truncation that also removes the closing quote — needs the §3.3 X1 rule);
   - **FIX 8 (RATIFIED — see §3.3b)** — closed by **§3.3 predicate 4** (a parse ending inside a string is REFUSED) **+** the string-aware extractor with the EOF-in-string rule. **No data-side migration in this lane; no `detail_truncated` marker required.**;
   - **§3.6 the false-invariant comment correction — PLACED AFTER §3.1** (it asserts a **reader behaviour that only exists after §3.1**; landing it earlier would leave a comment describing behaviour the code does not yet have) **and its `lib.sh:3754-3757` sibling** (scope ruling, comment-only);
   - **§3.5.1b the sidecar** + the **C-1…C-6** ruling set (sidecar rung, R-DISK last-rung, the busy gate, the record/target gate split) + **§3.5.1c the closable-state invariant** + **§3.5.1d the quarantine-consistency rules**;
   - **§3.5.1 un-park the recovery paths** — with D3, G3 and G3′ intact — **and the non-exiting `journal_warn_loud` sibling** (required because **`journal_fail_loud` at `lib.sh:2666-2672` EXITS**, so the `rollback.sh:317-320` "degrade" is **unimplementable** without it: the message shape is reused, the `exit` is removed, and the caller decides);
   - **§3.4 bounded history** (byte ceiling **65 536 B** primary / entry ceiling **400** secondary, drop-oldest only, open-txn evidence never dropped, inside the atomic write path, **with a visible trim audit row** and the **derived** first-write trim (**242** kept history rows + **1** audit row = **243** entries in the file at **65 503 B**; **384** rows rotated to a **109 062 B** archive — §3.4.2's derivation block));
   - **§3.2 the fsync path list** (rows 1–4, 7–11) — the launcher's own write stays fsync-free per the re-ruled G9.

### 9.1 LANDING HISTORY — THE 13-COMMIT CHAIN IS KEPT AS-IS (Leader's ruling, recorded)

> **RULING: keep the chain. Do not rewrite it.** `ae8f2548c` captured a **clobbered** `lib.sh` / `launcher.sh` — the old parity pack's **broken restore** overwrote them with python-resolver content; **`51a392e60` re-landed clean files and the tip is verified clean.** The ruling's three grounds:
> 1. the clobber is **INERT, SUPERSEDED HISTORY** — it is not reachable from the tip's behaviour, and the tip is verified clean;
> 2. **a rewrite would change the SHAs the evidence trail cites** (the incident forensics, the four-tree measurement, the reviewer's anchors) — turning a documentation correction into an evidence corruption;
> 3. **it would invalidate the giter's merge recon** (the zero-conflict merge was proven against these exact SHAs; a rewritten chain re-opens that question for no behavioural gain).
>
> ⇒ **the chain lands as-is.** The clobber is disclosed here so the next reader does not mistake it for a live defect.

### 9.1b (v4.10) THE FIX-ROUND CHAIN — 18 COMMITS ON TOP OF THE MERGE (code FROZEN at `c368bc1d8`)

> **THE CHAIN (measured by `git log 7d8161262..c368bc1d8` — 18 commits; the commission groups them as "thirteen" fix commits).** It landed on top of the giter's merge commit **`7d8161262`** (*"merge(origin/latest): upgrade-journal tear-proof Phase A"*). **The code is FROZEN** at **`c368bc1d8`**.

| # | commit | what it fixed |
| --- | --- | --- |
| 1 | `373fa670d` | **FIX 1/3/4/5 — the rotation path**: the archive name is uniquified + claimed EXCLUSIVELY; the `rotating` flag makes the keep set the newest contiguous run; the entry ceiling reserves the audit row; the order is plan → build → **validate** → archive → rename (§3.4.3) |
| 2 | `4782d82ae` | **FIX 2 — the shell sidecar publisher** renders UNKNOWN as **`null`**, never `[]` (§3.5.1b, §3.5.1d-1) |
| 3 | `5f6bfee8a` | **FIX 6** — six `lib.sh` comment lines reworded; the refusal-shape scanner is back to its merge-base count of 3 |
| 4 | `d89bb3fa1` | **FIX 7** — the launcher's out-of-band comment now states the truth: the closer **RESOLVES** the target and **RECORDS** the request; **NO executor lands it in this slice** |
| 5 | `f69b9101e` | **B9/B1 — the archive-facts grammar**: the live shell derivation's stricter form wins; the python twin is aligned to it and bannered as the **reference oracle**; agreement is made **CHECKABLE** (§3.5.2-1) |
| 6 | `6bc30426f` | **B10/N27/N28** — `journal_splice.py`'s contract states the 9 ops, the C4 live-install waiver and the one lock read; `lib.sh`'s fallback comment is split per trigger |
| 7 | `853cf076f` | **B3** — `LC_ALL=C` pinned on the launcher's comparator awk pass (§3.5.2-1) |
| 8 | `b65405f22` | **B7 — the promote-shell guard**: exact-form allowlist, base = the COMMIT sha, the test RENAMED, six mutation legs (§4 G1(ii)) |
| 9 | `f7d37608c` | **B8** — the pin now pins the REAL `_executor_alive_recent` behaviour (the fallback it guarded NEVER EXISTED) (§5.4) |
| 10 | `dd743ee6f` | **B5** — the rc-3 quarantine gate publishes its CAUSE (`JQUARANTINE_UNKNOWN_REASON`); rc 0/1/3 unchanged (§3.5.1d-1) |
| 11 | `dc22707c6` + `51fc0936b` | **B6** — `displaced_version` is stamped ONCE by `journal_open_txn`; the stamp survives a failed rollback because the failure writes only a halt history row and leaves the txn open |
| 12 | `acc90e320` | **B2** — UNKNOWN is never laundered into EMPTY; the shell pair now matches the python engine (§3.5.1d-1) |
| 13 | `e798011b6` | **G** — the parity pack's dirty-surface guard was a TAUTOLOGY; it now REFUSES with exit 78, naming the paths (§5.4) |
| 14 | `db2bfbdb0` | the census — the preflight census is now an **INVARIANT** (every BASE site present + the additions exactly the documented list: **25 BASE + 12 documented + 2 lane = 39 `journal_read` call sites**); the base's brittle-red history is **recorded, not absorbed** |
| 15 | `713cb140e` | **PACKS.md** — `tests/test_journal_verdict_shell_lane.sh` registered; the tester's measured cells pasted and labelled with the sha measured at (§5.3-1) |
| 16 | `5910f5a9e` + `c368bc1d8` | eleven truthfulness/hygiene nits (cross-references, the rc-2 contract moved onto its producer, a dead import, stale pointers, dead locals, the pin inventory 9→15 ids/17 tests) |


### 9.1c (v4.11, PART 3) THE FINAL STATE OF THE LANE — the code is FINAL at `5e48123c7`

> **THE CHAIN — MEASURED, NOT RE-TYPED.** `git log 7d8161262..5e48123c7 --oneline | wc -l` = **28** commits; the merge base for the chain is the giter's merge **`7d8161262`**. **Of those 28: 26 are code-fix commits and 2 are this plan's amendments** (`e43e0ccc3` Part 1 and `8a58e4121` Part 2 — they sit **inside** the range because the implementer committed on top of them). **The code tip is `5e48123c7`**; Part 3's commit sits on top of it.

| round | commits | one line each |
| --- | --- | --- |
| **the opening FIX batch** (the first implementer) | `373fa670d` · `4782d82ae` · `5f6bfee8a` · `d89bb3fa1` | `373fa670d` **FIX 1/3/4/5** — the rotation path (uniquified archive name, contiguous keep set, audit-row reservation, archive-after-validate) · `4782d82ae` **FIX 2** — the shell sidecar publisher renders UNKNOWN as `null` · `5f6bfee8a` **FIX 6** — six `lib.sh` comment lines reworded (the refusal-shape scanner back to 3) · `d89bb3fa1` **FIX 7** — the launcher's out-of-band comment states the truth |
| **R2-a** | `f69b9101e` | **B9/B1** — one archive-facts grammar (the shell's stricter form wins; the python twin aligned and bannered as the reference oracle; the 9 `@derive-arch` rows) |
| **R2-b** | `6bc30426f` · `853cf076f` | **B10/N27/N28** — `journal_splice.py`'s contract states the 9 ops, the C4 waiver and the one lock read; `lib.sh`'s fallback comment split per trigger · **B3** — `LC_ALL=C` pinned on the comparator's awk pass |
| **R2-c** | `b65405f22` · `f7d37608c` | **B7** — the promote-shell guard (exact-form allowlist, COMMIT-sha base, the test renamed, 6 mutation legs) · **B8** — the pin now pins the REAL `_executor_alive_recent` behaviour |
| **R2-d** | `dd743ee6f` · `dc22707c6` · `51fc0936b` · `acc90e320` · `e798011b6` · `db2bfbdb0` · `713cb140e` | **B5** — the rc-3 gate names its cause · **B6** — `displaced_version` is stamped once, by the txn (+ its follow-up) · **B2** — UNKNOWN is never laundered into EMPTY · **G** — the dirty-surface guard now REFUSES (it was a tautology) · the census — the `journal_read` census becomes an invariant · PACKS.md — the shell-verdict pack registered |
| **R2-e** | `5910f5a9e` · `c368bc1d8` | the truthfulness nits **N30/N31/N39/N40/N41** · then **N32/N33/N34/N35/N36-N37/N38** (the pin inventory, the dead locals, the stale pointers) |
| **R3** | `837d95ad7` · `27abb64d5` · `81afee9b4` | **B1 half-open** — the ORDER comment claims only the rung the closer can reach (SIDE → R-DISK), the duplicated header deleted · **B4** — a slice-2b halt token must be in **EVERY** designated carrier, and every carrier must exist · the launcher's `_js_archive_drop` hoisted to top level, the PACKS.md row claim corrected, the parity pack's floor gate **20 → 50** |
| **R4-a** | `0117af926` · `e85c109fa` · `f8d0d1676` · `2f2d8a7f3` | **N-1** — the no-rotation early return releases the archive reservation (both python lanes) · **W-9** — the degraded fallbacks survive `set -e` (`\|\| true`), the false PIN corrected · **W-7** — the valid-R0 + foreign-sidecar CONFLICT pinned, and the pack's row selector added · **N-3** — the DERIVE-ARCH grammar leg is now part of the DEFAULT gate |
| **R4-b** | `5e48123c7` | the two relayed halt tokens are **NAMED in their carriers**; the census exemptions are **GONE** (the strict every-carrier assertion is now unconditional and proven LIVE — a clone whose `lib.sh` comment loses the token goes RED **naming the token and the file**; the scanner is still 3) |
| **plan amendments** | `e43e0ccc3` · `8a58e4121` · **(Part 3)** | **v4.10 Part 1** — 19 amendments (D5-2 re-scoped, residual 3, the fixed behaviours) · **v4.10 Part 2** — the §8.1 deferred ledger + the `phase1-plan.md:250` one-cell fix · **v4.11 Part 3** — this section, §8.2, §8.3 and the operator-runbook section |

**THE FINAL PIN INVENTORY (measured):**

| surface | count | what it pins |
| --- | --- | --- |
| the parity TSV's **case rows** | **51** | the resolver's rung outcomes across the three engines — the floor is **≥ 50** (the pack's gate `[ "$N_ROWS" -ge 50 ]`, proven **50 pass / 49 FATAL**) |
| the parity TSV's **`@derive-arch` rows** | **9** | the archive-facts grammar, compared by the `RDP_ONLY=derive` leg (now inside the DEFAULT gate, N-3) |
| the **N-1 pin** | 1 | `test_pin_n1_no_rotation_releases_the_archive_reservation` (§8.2 A2) |
| the **W-7 row** | 1 | `sidecar-foreign-release-conflicts-with-valid-r0` (§8.2 A4) |
| the **B7 allowlist legs** | 6 | the promote-shell pin refuses each mutation of the two sanctioned hunks |
| the **registered pack** | 1 | `tests/test_journal_verdict_shell_lane.sh` (in `.agents/tester/PACKS.md`) |

**⚠ THE NEW TOOL SURFACE (the implementer built it — it did not exist before):** **`RDP_ONLY=case:<name>`** — the parity pack's **row selector** (`tests/packs/rollback_target_chain_parity_test.sh:356`). **An unknown row name is REFUSED** (*"FATAL: no TSV case row named `<name>`"*, `:360`), and **the floor still gates the FULL TSV even when a selector is used** (the floor gate at `:348` runs **before** the selector at `:356`).

**THE 3 PRE-EXISTING CENSUS FAILURES — ATTRIBUTED, NOT OURS (the implementer verified them IDENTICAL at `2f2d8a7f3`, in a clone):** they live in `tests/test_upgrade_refusal_vocabulary_census.py` — `test_census_provenance_shape` (`:67`) and `test_journal_tearproof_tokens_ruling_provenance` (`:176`) are **drifted plan citations**; `test_shape_scanner_clean` (`:94`) is **STRUCTURALLY STALE** — the scanner **exits 1 on its 3 baseline findings**, which is **exactly the count the lane deliberately carries**, so **that node can never pass**. **Not ours to churn — recorded as pre-existing.**

**THE IMPLEMENTER'S FLAGGED ITEMS — resolved and recorded so the next reader does not rediscover them as bugs:** the **W-7 shape interpretation** (§8.2 A4 — `vZ` is the fixture's deliberately absent release; the discrimination flips the outcome to `resolve vD captured`) · the **row selector** (`RDP_ONLY=case:<name>`, above) · the **3 census failures** (above).

### 9.2 RESIDUAL 3 — ACCEPTED FOR THIS LANE, LOUD, WITH A NAMED FOLLOW-UP

> **THE RESIDUAL, STATED PLAINLY:** **the EXECUTION of an out-of-band rollback disposition is NOT BUILT.** It would be a **launcher-purity change gated by P-31** (R-08). Consequence: **a torn journal PLUS an unbootable daemon still has NO automatic actor — it halts for a human, LOUDLY.**
>
> | # | what is true |
> | --- | --- |
> | **(a)** | **the commission's goal IS met on the gate-verdict path** — `gate_fail_reason` ⇒ **unattended auto-rollback**; and the incident's own causal chain is **closed at the source**: our writer can no longer tear the journal (the string-aware extractor + validate-before-promote + the rotation cap). |
> | **(b)** | **⚠ (v4.10) THE RESIDUAL NOW COVERS TWO CASES — both LOUD, both naming the same follow-up.** **(i) torn journal + an UNBOOTABLE daemon** ⇒ the **named halt-for-human** (unchanged). **(ii) torn journal + a BOOTABLE daemon** ⇒ the closer **RESOLVES** the correct target from the sidecar and **RECORDS** the out-of-band request (`closure{requested:"rollback", resolved_target}`) — **the request is RECORDED, not EXECUTED**: no executor lands it in this slice, and the daemon never repoints. **The case (ii) is a RECORD-ONLY outcome, not a landing — and it is the same follow-up (slice 2c) that case (i) needs.** |
> | **(c)** | the drill's **D5-2 leg must state this scope explicitly** (it does — see the D5-2 row and §6.1's v4.10 **what-this-slice-proves** table: **RESOLVE + RECORD, not a landing**). |
> | **(d)** | **RECOMMENDED FOLLOW-UP: slice 2c — a launcher-side out-of-band executor**, for the **Emperor's ruling**. **NOT built in this lane.**
>
> **THE WIRING SKETCH (the reviewer's, with the lines RE-DERIVED on `c368bc1d8`):** in the **launcher's journal-unreadable branch**, read **`releases/rollback.facts.json`**; if **`closure.requested == "rollback"`**, run the **already-extracted** `_js_sweep_rollback_chain` with the target resolved through the **launcher's own sidecar rung**, in the **trailing-arg form**.
>
> | element | re-derived site on `c368bc1d8` |
> | --- | --- |
> | the journal-unreadable branch | **`launcher.sh:5398-5405`** — the `jrc -ne 0` branch (*"journal sweep: `$journal` unreadable or torn (balance-check only — not a JSON parse) — refusing to trust it, boot proceeds"* → `return 0`) — **this is where the sidecar would be read** |
> | the launcher's sidecar rung | `_js_rollback_sidecar_rungs` — **`launcher.sh:3850`** (the consistency twin `_js_rollback_sidecar_consistency` at **`:3810`**; the facts-field extractor `_js_rollback_facts_field` at **`:3647`**) |
> | the chain to run | `_js_sweep_rollback_chain` — **`launcher.sh:4515`**; signature `<install_dir> <journal> <json> <inf> <target> [_prev_ignored] [age] [owner] [kind] [disposition] [lock_held]` |
> | the **trailing-arg** call form | **`launcher.sh:5110-5111`**, **`:5181-5182`**, **`:5210-5211`**, **`:5270-5271`**, **`:5370-5371`** — the `disposition` and `lock_held` arguments are the trailing pair |
>
> ⚠ **THE REVIEW'S ANCHOR HAS DRIFTED:** the review cited **`launcher.sh:3792-3805`**; on `c368bc1d8` that range now holds the **sidecar-consistency** twin (`:3810`) — the file moved under the fix rounds. **The lines above are the re-derivation**, not the reviewer's. |
>
> **This is an ACCEPTED residual, not an oversight** — it is recorded so it is neither re-litigated nor mistaken for a gap the lane missed.

---

## 10. Durable knowledge — the general lesson, and the dated carrier

> **THE RULE.** *A verified operating rule that is NOT enforced at the point of action WILL be violated at the point of action, and the violation will look like a discovery.* That is why the fix must live **in the writer path**, not in a note.

**THE CARRIER — stated precisely (no false claims).**
- ❌ The hazard was **NOT** unknown. It was **DOCUMENTED IN THE LAUNCHER'S OWN SOURCE** — live `launcher.sh:819-823`: *"bracket depth counts EVERY `{ } [ ]` — string context is NOT tracked, exactly like the replaced loop (a brace inside a string value still terminates the extraction — **quirk preserved deliberately, pinned by the tests**; changing it would CHANGE verdicts on existing journals)"*; the blind awk program is at `:904-919`.
- ❌ It was **NOT** recorded in POK.
- ✅ **The prose was IN THE FUNCTION THAT DID THE DAMAGE, unenforced.** The rule existed in prose in the very code path that violated it.
- ✅ **The repo simultaneously carried a FALSE INVARIANT** (`lib.sh:1721-1729`) that a torn `state.json` *"can only come from an OUT-of-discipline writer"* (because *"our writers never touch the target in place"*) — which would have **explained the tear away and suppressed the investigation**.
- ⇒ **The write-time validation gate is NOT a new safety net added after the fact — it is the MECHANICAL ENFORCEMENT of a rule the house already held IN ITS OWN SOURCE.**
- ✅ **THE CLASS, named:** *a comment asserting "this can never happen" that suppresses the next investigation is itself a defect.*

> **The full provenance chain — including that no pre-incident POK record exists, and why BOTH fixes are needed — is stated once, in §10.2.** This block holds the carrier facts; §10.2 holds the chain and its consequence; §10.1 holds the routing. None of the three restates another.

**MEASURED — the dates (a dated number, not an adjective).**

| # | fact | MEASURED |
| --- | --- | --- |
| 1 | **when the launcher string-blind comment first landed** | **`d9274053dc11210ed893099855272e4e41f9f1c8` — 2026-11-09 21:01:26 +0700 (= 2026-11-09T14:01:26Z)**, *"fix(launcher): O(n) journal validation, O(n) json sub-extraction, bound mcp history growth"* — `git log -S 'string context is NOT' -- launcher.sh` returns **exactly this one commit**. |
| 2 | when the "quirk preserved" wording was refined | **`5f8528869e6dbc8b38ff6e0a9bf3c93a13a2a3ed` — 2026-11-10 11:46:29 +0700 (= 2026-11-10T04:46:29Z)**, *"perf(launcher): O(n) journal update + history scanners; pin LC_ALL=C; fix macOS date -v offset"* — `git log -S 'quirk preserved' -- launcher.sh`. |
| 3 | **did older release trees carry it?** | **YES — all five release dirs still on disk carry the string-blind comment**: `v0.31.44` (mtime 2026-11-23), `v0.31.67` (2026-11-29), `v0.31.68` (2026-11-29), `v0.32.0` (2026-11-30), `v0.32.1` (2026-12-01). The oldest on disk (v0.31.44) is **14 days after** the comment landed; earlier release dirs have been evicted, so **2026-11-09 is the lower bound** on the hazard's presence in shipped releases. |
| 4 | **when the false-invariant comment was written** | **`f2b121b2a4ecd8fcf8c24edd32c86e4c43ac1308` — 2026-08-23 10:27:55 +0700 (= 2026-08-23T03:27:55Z)**, *"fix(upgrade): M1 canonical live-guard, M4 quarantine gates, M5 fail-loud journal writes"* — `git log -S 'OUT-of-discipline writer' -- scripts/upgrade/lib.sh` returns **exactly this one commit**. Its premise *"our writers never touch the target in place"* dates to the pipeline's **first** commit `83cd98a1100cfbce510a0d1a430628db6c9ad5d9` — **2026-08-22 23:54:15 +0700 (= 2026-08-22T16:54:15Z)**, *"feat(upgrade): P2.1 release/upgrade pipeline — stage/promote/rollback/status + lib"*. |
| 5 | the deltas to the incident (2026-12-01T03:16:18.246Z) | the launcher comment was in the tree for **22 days**; the false invariant for **101 days** (the "out-of-discipline" wording: **100 days**). |
| 6 | the trigger row's age at the incident | the offending row was written **2026-11-20T16:29:03Z** ⇒ it lay dormant for **11 days** before the sweep met it. |

**⇒ the operational consequence, stated so it can be acted on:** *a prose rule living next to the code that can violate it is not a control. When a rule is load-bearing, it must have a **mechanical enforcement point at the write path** — and a neighbouring comment that says "this can never happen" must be treated as a **claim to be tested**, not as evidence.*

### 10.1 CAPTURE ROUTING (binding — recorded so the next lane does not re-litigate it)

> **The CRITICAL-NOTES store is at 200/200.** Its **three eviction candidates are LIVE OPEN DEFECTS**, and **supersede does not free a slot** either (the ACTIVE-counting fix is in `origin/latest` but **NOT live**; it applies at the **next release's boot**). *Store census and admission semantics are **as reported by the 2026-12-01 capture-routing ruling** (Ari, 07:56/08:05Z) — **not re-verified in this pass**; the routing below does not depend on the exact numbers, only on "a CN write is unavailable and an eviction is unacceptable".* ⇒ **DO NOT attempt to evict a critical note, and DO NOT plan a CN write for this lane.** **Nothing in this lane genuinely requires a critical note.**

| # | finding class | carrier | why this one |
| --- | --- | --- | --- |
| 1 | **operating-knowledge findings** | **the EXISTING POK carrier `journal-01-live-append-needs-lock`** | a **supersede there is FREE** — it **replaces** a row rather than **adding** one (no admission-cap cost). *(POK admission semantics: **as reported by the ruling**; the carrier's existence and body were **read back and are PROVEN**.)* |
| 2 | **general lessons for a wider audience** | **the KB** | already recorded via the knowledge base. |
| 3 | **anything else** | **nothing** | — |

**The POK carrier already holds the PRECISE rule (PROVEN — the BODY was read back during this pass via `pok_query`; its PROVENANCE — the 07:49Z supersede that produced it — is CITED, not independently re-derived):** its **ACTIVE** body (`slug` `journal-01-live-append-needs-lock`, active row `5c3d6a92-ee90-4137-a27f-67a7f505f96b`) reads:

> *"journal_splice.py live appends need the pipeline lock dir. The LAUNCHER's in-shell writer splices bytes string-naively: **an UNCLOSED bracket in a quoted string overruns the extent; the write lands, the doc is WRONG** (2026-12-01)."*

> ⚠ **THE EARLIER WORDING WAS WRONG — AND WAS CORRECTED (do not re-introduce it).** The superseded generation `8b5ee363` said *"**a bracket** in a quoted string yields a wrong doc that lands atomically"*. **That is WRONG:** a **CLOSED** bracket inside a string leaves the depth **BALANCED**, so the blind counter continues and the document comes out **VALID** ⇒ the claim would have been **VACUOUS** for this defect class (exactly the trap §3.1 and FIX 7 guard against). The corrected wording (**UNCLOSED**) is what the active row now carries (generation `dec6d19a` → `5c3d6a92`), and it is the same rule this plan's **FIX 7** and **§3.1's FIXTURE REQUIREMENT** enforce mechanically. **Any future restatement must say UNCLOSED.**

**⇒ why this routing and no other:** a critical note would have to **evict a live open defect** to be written, and a POK supersede costs nothing — so the knowledge lands in the free carrier, the general lesson lands in the KB, and the store of last resort is left alone.

> **§10.1 is the SINGLE capture-routing statement for this lane.** The two subsections below are **provenance** (§10.2) and **knowledge hygiene** (§10.3) — they **add no routing and change no carrier**. If you are looking for *where knowledge goes*, it is here; if you are looking for *why the date on that knowledge cannot be trusted*, it is §10.3.

### 10.2 THE CORRECTED PROVENANCE CHAIN — the house knew and denied knowing in the same repository

> **THE SHARPENED SENTENCE.** This is **NOT** *"the house knew and failed to act"*. It is:
>
> **THE HOUSE KNEW AND DENIED KNOWING IN THE SAME REPOSITORY — the launcher documented the defect in a comment while lib.sh documented the opposite as an invariant, and the code believed neither.**

**The chain, in order — each link carries its tag and its evidence pointer:**

| # | link | Tag | evidence pointer |
| --- | --- | --- | --- |
| **(a)** | **NO pre-incident POK record of the string-naive splice hazard exists** — the knowledge was **NEVER in the operating-knowledge store** | **PROVEN** (by the store's own state and lineage) | the store carries **no** row for the string-naive splice hazard dated before 2026-12-01. The carrier `journal-01-live-append-needs-lock` gained that clause **only in this incident's pass**: the lineage shows the hazard clause first appearing in generation `8b5ee363` → corrected `dec6d19a` → active `5c3d6a92`, while the **original** row `f9fc7836` was about a **different fact** (the pipeline lock dir). |
| **(b)** | **the hazard WAS documented in the LAUNCHER'S OWN SOURCE COMMENT** — known in the code, **deliberately preserved as a quirk**, and **UNENFORCED** | **PROVEN** | live `launcher.sh:819-823` — *"bracket depth counts EVERY `{ } [ ]` — string context is NOT tracked … a brace inside a string value still terminates the extraction — quirk preserved deliberately, pinned by the tests; changing it would CHANGE verdicts on existing journals"*; the blind awk program at `:904-919`. **Measured:** first landed **`d9274053` — 2026-11-09T14:01:26Z**, **22 days** before the incident; present in **all 5** release trees on disk. |
| **(c)** | **`lib.sh:1721-1729` simultaneously asserted the FALSE invariant** — *"a torn state.json can only come from an OUT-of-discipline writer"* | **PROVEN** | written **`f2b121b2` — 2026-08-23T03:27:55Z**, **101 days** before; its premise *"our writers never touch the target in place"* dates to the pipeline's **first** commit **`83cd98a1` — 2026-08-22T16:54:15Z**. And the **trigger row itself was dormant only 11 days** (`2026-11-20T16:29:03Z` → `2026-12-01`). |

> **⇒ THEREFORE BOTH FIXES ARE NEEDED AND NEITHER SUBSTITUTES FOR THE OTHER.**
>
> 1. **the write-time validation gate** (§3.3) — the **mechanical enforcement of a rule the house already held in its own source**;
> 2. **the removal of the false invariant** (§3.6) — because **a false invariant is a STANDING INSTRUCTION to future readers to stop looking.**
>
> **The gate without the comment fix leaves the standing instruction in place for the NEXT reader; the comment fix without the gate leaves the defect in place for the NEXT boot. They are not alternatives — they are the enforcement and the un-teaching, and the incident required both.**

### 10.3 THE INHERITED-TIMESTAMP TRAP — house knowledge hygiene (not merely a note about this plan)

**THE TRAP.** A `pok_upsert` **SUPERSEDE** **INHERITS the predecessor row's `last_verified`** onto a successor **whose CONTENT CHANGED** — so a **brand-new claim can present as long-verified old knowledge.**

**MEASURED END-TO-END IN THIS LANE (PROVEN — read back this pass):** a supersede at **07:49Z** produced a successor whose **body was written that morning** while `last_verified` still read **`2026-11-25T21:27:16.078469+00:00`** — the **ancestor's** date, **unchanged by the content change**. A reader took that **FIELD** for **the date the fact was known** and **dated a claim SIX DAYS WRONG** — telling the Emperor the operating-knowledge store had recorded a hazard **six days before an incident it actually caused**. **The row was new; the date was inherited; the conclusion was built on the artifact.**

**THE THREE RULES (binding):**

| # | who | rule |
| --- | --- | --- |
| **(a)** | **READER** | a row's `last_verified` on a **superseded lineage** describes the **PREDECESSOR's content**, **not** the content in front of you. **Read the CONTENT and the LINEAGE before dating any claim — and never date a claim from a metadata field alone.** |
| **(b)** | **WRITER** | when the **body changes**, **carry the observation date INSIDE the body** — because **the POK tool exposes no verification-date parameter.** |
| **(c)** | **HOUSE** | a store that **reuses a row across a content change** can make a **fresh observation read as an old one** ⇒ **inherited metadata is a knowledge-hygiene hazard in its own right.** |

**THE TWO CAPTURE FACTS — ALREADY TRUE (stated so the next reader can verify them):**

1. **the POK carrier `journal-01-live-append-needs-lock` now carries its observation date IN ITS BODY — *"(2026-12-01)"* — precisely because its `last_verified` is inherited from a 2026-11-25 predecessor.** **Read back this pass (PROVEN):** active row `5c3d6a92-ee90-4137-a27f-67a7f505f96b`, body = *"…an UNCLOSED bracket in a quoted string overruns the extent; the write lands, the doc is WRONG **(2026-12-01)**"*, with `last_verified = 2026-11-25T21:27:16.078469+00:00`. **This is rule (b) applied — and it is the artifact that makes rule (a) survivable.**
2. **the named POK "cure" was DECLINED.** Archiving `views-fix10-forwarded-veto-contract` to free a slot was **declined because that row is LIVE SECURITY KNOWLEDGE** — the **views origin gate's veto-only contract** (*"forwarded values can only VETO, never vouch"*). **Read back this pass (PROVEN):** row `398eacbc-09ce-4c1d-95f4-1feb97de5bed`, **active**, body = *"FIX-10 views origin gate: forwarded values (XFH, RFC7239 Forwarded) can only VETO, never vouch. First XFH comma value and first Forwarded element host= are evaluated; first XFH LINE wins in a declared front."* `access_count` reads **17** on this pass (**the brief said 16** — the counter **increments on read**, so both figures state the same fact: **the row is live and in use**). ⇒ **NO POK row was added and NONE was evicted.** The trap rides: **the KB** (general lesson) + **anomaly `feab2c19`** (tool-contract fix: *a supersede that changes the body should reset `last_verified`, or carry written-at vs verified-at*) + **this plan**.

> **Consistent with §10.1 — and stated here so the two cannot drift apart:** **NO critical-note write is planned and NO eviction is acceptable.** §10.3 adds *why the inherited-date trap makes the free carrier the only safe one*; it **adds no carrier and removes none**.

