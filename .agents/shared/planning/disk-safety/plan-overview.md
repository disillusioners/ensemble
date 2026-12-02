# Disk-safety commission — plan overview

> **Plan-home scope.** This directory holds the **two lanes' engineering decisions** — the in-flight detector (Lane 1) and the registration fence (Lane 2). The **envelope + ceremony readiness** lives in **`.agents/shared/planning/disk-cleanup-fence/`** → see that directory (the sibling lane is creating it at the time of writing; the path is named anyway because it will exist by merge time). **Cross-reference, do not merge.**
>
> **One-store rule.** The **fence blob**, the **NEEDS-REVISION**, the **merge order** and the **composed cite** are **ENGINEERING FACTS and they LIVE HERE**. The envelope plan **CITES them rather than restating them**. This is the canonical home for those four facts — do not re-derive them from the other directory.

**Commission date:** 2026-12-01 · **Base commit:** `2a734280b1867a138863760a51577856f2f0d99b` (`origin/latest` at commission open; verified as the merge-base of both lane tips) · **Repository:** `agents-ensemble`

**Files in this directory:** `plan-overview.md` (this file — what, why, lanes, merge order, cite convention, hand-off state, re-verification) · `decisions.md` (the ten rulings — the nine lane rulings plus the recorded charter-ladder correction D10 — each with its reasoning and consequence) · `residuals.md` (the named residuals, each with a one-line blast radius).

> **Scope of this directory.** It is the durable home of the commission's *reasoning*. It records no job ids, no session ids and no board note numbers as evidence — those name dispatch events and evaporate (see the durable-cite convention below). Every sha cited here was read from the repository with `git rev-parse` / `sha256sum` at the time of writing and is labelled with *what kind of thing it is* (base, branch tip, merge commit, artifact digest). Nothing in this directory is a merge commit citation until a merge commit exists.

---

## 1. What this commission is

A two-lane **disk-safety** commission for the `agents-ensemble` daemon. Both lanes fork from the same base and are merged into `origin/latest` in a fixed order.

| Lane | Branch | What it delivers | Primary artifacts |
|---|---|---|---|
| **Lane 1** | `feature/disk-inflight-detector` | An **in-flight disk-activity detector** plus a **runner wrapper**, so the hourly disk-threshold job can tell "a cleanup lane is running right now" from "the field looks quiet". | `scripts/maintenance/disk_inflight_detector.py` (2 800 lines; stdlib + `psycopg`; read-only session by construction) · `scripts/maintenance/run_disk_inflight_detector.sh` (134 lines; the envelope that pins and verifies the detector before running it) |
| **Lane 2** | `feature/disk-cleanup-skills` | A **registration fence** that refuses to let a destructive sweep touch a registered worktree, plus **two cleanup skills** that carry the fence and the typed dispatch vocabulary into the agent-facing skill layer. | `scripts/maintenance/disk_sweep_fence.sh` (1 621 lines in the working tree; read-only by construction) · `agents/giter/skills-template/worktree-reclaim.md` (the reclaim skill) · `agents/maintenancer/skills-template/lane-disk-sweep.md` (the disk-sweep skill) · the trigger template `agents/ari/skills-template/resource-threshold-response.md` (carries both tokens) |

### Why the commission exists

The Emperor's standing order (2026-12-01): when disk reaches the 90 % cap, run a maintenance task for disk right away; check every hour; if the threshold matches, trigger/create a cleanup task on the parallel queue. The hourly alert rule was rewritten **three times**, and each rewrite *moved* the failure instead of removing it: the rule kept claiming "work already in flight" because of **unrelated jobs**.

The root cause was classification **by keyword**. The in-flight check matched any job whose commission merely *mentioned* "worktree" or "reclaim" — which included the *planning* and *review* of a reclaim, and included **other lanes' own commissions** whose briefs happened to name the word. A guard written from one example is not a guard.

The fix is a **typed vocabulary**. A dispatch message ends with a bare `kind=worktree-reclaim` or `kind=disk-cleanup` line, which the detector parses **only** as the final non-empty line of the row's own commission text. The token wins over wording; the legacy keyword/stem fallback applies only to rows created before the vocabulary's adoption boundary (`2026-12-01T05:52:43.970991Z`). The counter-examples became **test fixtures**, so CI catches the regression instead of an hourly alarm.

Lane 2 answers a second, independent incident: the 2026-12-01 sweep deleted a **registered, dirty** worktree because the class rule carried no git-worktree-registration membership check. The fence makes that rule structural — a candidate the fence refuses **must not** be deleted, and the refusal must appear in the receipt.

The detector is the consumer of the vocabulary; the skills are its producer. That producer/consumer split is why the lanes must merge in order and why the merged tree — not either branch alone — is where the cross-lane proof is decisive (§3 and §6).

---

## 2. The merge order — Lane 1, then Lane 2; MERGED, never rebased

<!-- SELF-GENERATED, UNVALIDATED: this diagram (the merge order and the receipt-cite chain)
     was written by the plan's author, not by the charter. generate_chart timed out at 600s
     on all three attempts on 2026-12-02 (the initial call + two fresh=True retries; anomaly
     reports ab473608 and 803d2ada). The structure, labels and substance are the author's;
     the Mermaid syntax was NOT charter-validated. If this diagram does not render in your
     viewer, that is why — the prose above and below carries the same content and is
     authoritative. -->
```mermaid
flowchart TD
    BASE["Base 2a734280b (origin/latest at commission open)"]
    L1["Lane 1 branch feature/disk-inflight-detector<br/>BRANCH TIP 12caf8d3c (clean worktree)<br/>detector + wrapper"]
    M1["Merge #1 on origin/latest<br/>MERGE SHA: NOT YET EXISTING - fill in at merge time"]
    L2["Lane 2 branch feature/disk-cleanup-skills<br/>BRANCH TIP 193fa1cc6 (+ uncommitted edits at hand-off)<br/>fence + two skills"]
    M2["Merge #2 on origin/latest<br/>MERGE SHA: NOT YET EXISTING - fill in at merge time"]
    TIP["origin/latest - the merged tree<br/>(grammar test Part 2 runs decisively here)"]
    BASE --> L1
    L1 -->|merge, never rebase| M1
    M1 --> L2
    L2 -->|merge, never rebase| M2
    M2 --> TIP
    subgraph RECEIPTS["Receipts that cite commit SHAs - a rebase rewrites every one"]
        R1["Wrapper pin: detector commit 731b700e5 + detector blob sha256 a7b0f7e9..."]
        R2["Fence envelope: merge SHA + fence blob sha256 (git cat-file -t must print commit)"]
        R3["PACKS rows: commit-cited verification rows"]
    end
    R1 -. cites .-> M1
    R2 -. cites .-> M2
    R3 -. cites .-> M2
```

**Order: Lane 1 first, then Lane 2.**

- Lane 2's dispatch-grammar test (`tests/unit/test_skill_dispatch_grammar.py`) has two parts. Part 1 (the skill text renders the token unindented and as a bare final line) runs on Lane 2 alone. **Part 2 feeds the skill's example to the real `disk_inflight_detector.extract_kind_token` — which is not importable on Lane 2's branch** (`scripts/maintenance/` there carries only the fence). Part 2 therefore *skips with a named reason* on Lane 2 and becomes **decisive only on the merged tree**. Merging Lane 1 first means the tree that receives Lane 2 already carries the parser.
- The wrapper's pin and the detector's blob are Lane 1 facts; the fence's envelope pre-checks are Lane 2 facts; the receipts that bind them live on `origin/latest`.

**Merged, not rebased — the reason is the receipts.** The gates' receipts cite **commit SHAs**: the wrapper pins the detector commit and the detector blob digest; the fence envelope resolves `git cat-file -t <MERGE_SHA>` and compares the fence blob's sha256; the verification rows cite commits. A rebase rewrites every one of those SHAs, so every citation would become a dangling reference to an object that no longer sits on the integrated line. A merge preserves the lane commits as they were reviewed and adds one merge commit on top — the receipts stay true and the merge commit becomes the durable primary cite.

---

## 3. The durable-cite convention (verbatim)

> For anything this lane records in another tree or artifact, the cite is **composed**, in this order:
>
> - **PRIMARY — the merge commit SHA on `origin/latest`.** Durable; resolves in every clone, including trees that never had the feature branch.
> - **ARTIFACT-LEVEL — the artifact's sha256** (content-addressed, and the same value the envelope pins, so the ceremony receipt and the merge receipt speak about the same bytes).
> - **POINTER — the plan directory path** (this directory), present in the tree itself so a reader in any clone can find the reasoning.
>
> **The job id does NOT belong in a cross-tree artifact** — it names a dispatch event and evaporates when the queue prunes it. It stays on the board and in session records, which are dispatch-scoped by design.
>
> ⛔ **TIMING CAVEAT, and it matters:** the merge commit does not exist yet. **Until it does, cite the BRANCH TIP and say explicitly that it is a branch tip** — a cite for a sha that does not exist yet is the same defect in a different costume.

### How this directory applies it (at hand-off)

| Cite | Value | Kind of thing | Read from |
|---|---|---|---|
| Base | `2a734280b1867a138863760a51577856f2f0d99b` | base commit (merge-base of both tips with `origin/latest`) | `git merge-base HEAD origin/latest` in both worktrees |
| Lane 1 tip | `12caf8d3c4090ec8d061c5239295710896d5ad07` | **BRANCH TIP** of `feature/disk-inflight-detector` — *not* a merge commit | `git rev-parse HEAD` in the Lane 1 worktree (clean) |
| Lane 2 tip | `193fa1cc63048fd574f0fe7645b3ea19a2493bf6` | **BRANCH TIP** of `feature/disk-cleanup-skills` — *not* a merge commit | `git rev-parse HEAD` in the Lane 2 worktree (dirty: see §5) |
| Detector commit (pinned) | `731b700e50f8bf811b9a49fa6e6b525d0b078a75` | the last commit that touched the detector; the value the wrapper pins | `git rev-parse 731b700e5`; `git log -1 -- scripts/maintenance/disk_inflight_detector.py` |
| Detector artifact | `a7b0f7e98acdffceccda2881a2a48262f6d36b335a402e694fddf7108c9c7e9d` | **ARTIFACT-LEVEL sha256** of `scripts/maintenance/disk_inflight_detector.py`; **equals the wrapper's pinned blob digest** | `sha256sum` on the Lane 1 worktree file; cross-checked against `ENSEMBLE_PINNED_BLOB_SHA256` in the wrapper |
| Wrapper artifact | `151f335f2553caa2bf49d977b7d8dda5c07029fe1294ec8261f98bbc354fb92e` | artifact sha256 of `run_disk_inflight_detector.sh` (committed content at the Lane 1 tip) | `sha256sum` on the clean Lane 1 worktree |
| Fence commit (last touch) | `cbe2304dcdcf1cf4acd59615688eaa938efb7660` | last commit that touched the fence — a lane commit, *not* a merge | `git rev-parse cbe2304dc`; `git log -1 -- scripts/maintenance/disk_sweep_fence.sh` |
| Fence artifact (working tree) | `01a50e77e8e53b9e9d07d7a2d44c0cd466a31c17f1600e5685f59af5e47858a0` | artifact sha256 of **uncommitted** working-tree content at hand-off — **must be re-derived when Lane 2 commits** | `sha256sum` on the Lane 2 worktree file |
| Reclaim skill (working tree) | `17cd07dc406b3664d305eb85cb8c35488ce08206e2864bcb7335fa588acf3a14` | artifact sha256 of **uncommitted** `agents/giter/skills-template/worktree-reclaim.md` — re-derive at commit | `sha256sum` |
| Disk-sweep skill (working tree) | `29bada36433fe6c6d14ee1e88ea12307e627762c175df9c8bdaa2b70718e0992` | artifact sha256 of **uncommitted** `agents/maintenancer/skills-template/lane-disk-sweep.md` — re-derive at commit | `sha256sum` |
| Merge SHA #1 / #2 | **not yet existing** | to be filled in at merge time; until then the two BRANCH TIPs above are the cites | — |
| POINTER | `.agents/shared/planning/disk-safety/` | this directory | — |

---

## 4. What each lane changes (relative to the base)

**Lane 1 — `feature/disk-inflight-detector` @ branch tip `12caf8d3c` (7 files, +9 694):**
`scripts/maintenance/disk_inflight_detector.py` · `scripts/maintenance/run_disk_inflight_detector.sh` · `tests/unit/test_disk_inflight_detector.py` (3 705 lines) · `tests/unit/test_run_disk_inflight_detector_wrapper.py` (702 lines) · fixtures `tests/fixtures/disk_inflight_detector/live_jobs.json` and `synthetic_rows.json` · one PACKS row in `.agents/tester/PACKS.md`.

**Lane 2 — `feature/disk-cleanup-skills` @ branch tip `193fa1cc6` (17 files, +4 769 / −7), plus uncommitted working-tree edits (12 files, +720 / −103 — see §5):**
`scripts/maintenance/disk_sweep_fence.sh` · `agents/giter/skills-template/worktree-reclaim.md` · `agents/maintenancer/skills-template/lane-disk-sweep.md` · `agents/ari/skills-template/resource-threshold-response.md` · the `skill-set.yaml` registrations for `ari`, `giter`, `maintenancer` · `scripts/upgrade/executor_family.sh` and `scripts/upgrade/stage.sh` (the family walk and payload copy) · tests `tests/unit/test_disk_sweep_fence.py`, `tests/unit/test_skill_dispatch_grammar.py`, `tests/test_executor_family_payload.sh`, `tests/unit/test_packs_row_citations.py` · the tester PACKS/QUARANTINE rows and the Phase-2 verification RESULTS file.

---

## 5. State of the work at hand-off (as observed, not as rumoured)

- **Lane 1 worktree is clean.** `git status --porcelain` is empty. The detector file's sha256 equals the wrapper's pinned blob digest exactly, and the pinned commit `731b700e5` is the last commit that touched the detector — the pin is consistent. The reviewer-approved Phase-1 close tip `7ff03cbb0` is an **ancestor** of the current tip, **13 commits back**: the later commits are the detector's liveness amendments (owner-probe-first, absent-owner leg, both persisted pause levels) and the wrapper's re-pins that followed each detector change.
- **Lane 2 worktree is dirty — and the dirt is not this plan's.** At the time of writing, 12 tracked files carried uncommitted modifications (+720 / −103): the fence (+252 lines), `executor_family.sh` (payload hygiene: the copy excludes `__pycache__/` and `*.pyc`, fail-closed), the two skills and the ari trigger template, the `ari`/`giter` `meta.json` and `skill-set.yaml`, and the three test files. The set was still growing while this plan was being written — a 13th, `scripts/upgrade/stage.sh`, appeared before the directory was finished — which is the sign of a lane that is live, not abandoned. The fence's last *committed* touch is `cbe2304dc`; the parent of the tip (`c3eb9c004`) was the tip the Phase-2 close-out recorded, and the tip `193fa1cc6` sits one commit above it. **This plan was written against that working state; the three working-tree digests in §3 describe uncommitted bytes and must be re-derived by whoever commits Lane 2.**
- **Nothing in either lane has been merged.** No merge SHA exists. The PRIMARY cite for both lanes is therefore, for now, the branch tip — explicitly a branch tip.

---

## 6. How a reader re-verifies (from any full-history clone, after the merges)

Run from the repository root, with the worktree's own virtualenv, and never against the live install. All steps below are read-only with respect to the repository; the test suites build their fixtures under `mktemp`.

**6.1 Resolve the cites.**
```text
git rev-parse origin/latest
git merge-base <lane-tip> origin/latest            # must print the base 2a734280b…
sha256sum scripts/maintenance/disk_inflight_detector.py
                                                  # must print a7b0f7e98acdffceccda2881a2a48262f6d36b335a402e694fddf7108c9c7e9d
```
The wrapper's own pins are the three `ENSEMBLE_PINNED_*` defaults near the top of `run_disk_inflight_detector.sh`; the detector digest above must equal `ENSEMBLE_PINNED_BLOB_SHA256` there. If the detector has changed since, the wrapper must have been re-pointed (a new pinned commit **and** a new blob digest) — a wrapper whose pin lags its detector refuses fail-closed, by design.

**6.2 The `--collect-only` census and the relational gate (ruling 7 in `decisions.md`).**
```text
pytest --collect-only -q tests/unit/test_disk_inflight_detector.py tests/unit/test_run_disk_inflight_detector_wrapper.py
pytest -q -rs          tests/unit/test_disk_inflight_detector.py tests/unit/test_run_disk_inflight_detector_wrapper.py
pytest --collect-only -q tests/unit/test_disk_sweep_fence.py tests/unit/test_skill_dispatch_grammar.py
pytest -q -rs          tests/unit/test_disk_sweep_fence.py tests/unit/test_skill_dispatch_grammar.py
bash tests/test_executor_family_payload.sh
```
The census is the **N**; the run gives **P** passed / **F** failed / **S** skipped. The gate is the *relation*: `F == 0` **and** `P + S == N`, with **every skip enumerated with its reason** (`-rs`) and **no deselection** (no `-k`/`-m` that would shrink N silently). Do not compare N, P, F or S against a literal number written anywhere — a literal count is stale by the time it is read. On the merged tree, the grammar test's Part 2 must have **run** (the detector is importable there); a Part-2 skip is expected only on the Lane 2 branch alone.

**6.3 Show that a scoped guard still bites.** A gate that has never been seen red is not evidence. Give the wrapper a wrong pinned blob digest (env override) and confirm it exits `2` **before** running anything; feed the fence a candidate that is a registered worktree root and confirm the verdict `REFUSED_REGISTERED_WORKTREE` with exit `4`; feed it an empty candidate file and confirm exit `3` (an enumeration error — never a clear).

**6.4 The merge receipts.** After each merge, the receipt is composed per the convention in §3: the merge commit SHA on `origin/latest` (PRIMARY), the artifact sha256 the envelope pins (ARTIFACT-LEVEL — the same bytes the receipt and this plan speak about), and this directory's path (POINTER). The fence envelope's pre-checks are `git -C <repo> cat-file -t <MERGE_SHA>` (must print `commit`) and `git show <MERGE_SHA>:scripts/maintenance/disk_sweep_fence.sh | sha256sum` (must equal the pinned fence digest). If the object is absent, the allowed repair is a fetch **by explicit refspec** — never `--tags`.
