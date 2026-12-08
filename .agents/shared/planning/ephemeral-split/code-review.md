# Code review — ephemeral-split (`feature/ephemeral-split`, `6e27995e2..a3d735f0b`)

**Verdict: REJECTED**

Two measured bypasses of the only daemon-side leak-prevention layer (C1 wrapper forms, C2 delta-leg path parser) plus a fail-open on the guard's own precondition (C3). The architecture is sound and the bulk of the spec is honoured — the kill-switch is exact with no fail-open, all three tool seams fail closed on exception, BL-1's single predicate and per-root cache are implemented and pinned, the janitor's `byte_budget == 0` refusal provably precedes every deletion, the credential move is byte-preserving, the docs are complete, and `agents/**` plus the approver freeze are intact. But the guard can be skipped by ordinary shell forms — including this house's own `timeout N <cmd>` convention — so **C1, C2, C3 (and council-recommended I2) must be fixed and pinned before test/merge.**

| | |
|---|---|
| Date | 2026-12-07T17:42Z (UTC) |
| Target | worktree `/home/nea/ensemble-src-wt-ephemeral-split`, HEAD `a3d735f0b77a53259427b1743196385311d79075`, base = origin/latest `6e27995e2` |
| Range | 26 commits, 83 files, +19587 / −1050; `git status --porcelain` empty before and after every probe |
| Mode | Deep-Review — governor council, `code-review` skill |
| Session IDs | governor `dde7fc2a-f59c-4f65-ac9c-cb9d6397e9e8` (`review-council-ephemeral-split`); councilor instance ids were not reported by the governor |
| Councilors | 2 (requested 4; the governor collapsed the 4-way partition to 2 — only two canonical models exist and duplicates are forbidden). `agentic` → FOCUS 1–6; `coding` → FOCUS 7–11 |
| Totals | **3 Critical / 11 Important / 15 Notes** (council raw 2 C / 12 I / 15 N — see Aggregation decisions) |
| Spec | `.agents/shared/planning/ephemeral-split/` (plan-overview, design, decisions, test-strategy, architecture-recommendation) |

## Aggregation decisions (controller)

- **Council I1 promoted to Critical (C3).** It is a measured fail-open: when `git rev-parse --show-toplevel` fails at a subdirectory cwd the guard evaluates adoption against the cwd, finds it non-adopting, and ALLOWS. The governor already recommended merge-blocking treatment; by the review's severity rule a bypass of a security control is Critical.
- **I7 and I-B1 are both kept** although they live in one file (`tests/unit/tools/test_ephemeral_gitignore_proof.py`): I7 = the assertions cannot fail for the properties they name; I-B1 = leg3 writes into the real repository root. Distinct defects, distinct fixes.
- **The two councilor verdicts differ by scope, not by fact** (`agentic` REJECTED for FOCUS 1–6, `coding` APPROVED-WITH-NOTES for FOCUS 7–11; disjoint surfaces, no contradiction). The overall verdict follows the Criticals.
- **Citation integrity:** the controller spot-checked the quoted anchors at `a3d735f0b` — `ephemeral_leak_gate.py:203-208`, `:270-274`, `:317-328`, `:604-605`; `_git_commit_guard.py:291-299`; `doc_commit_service.py:531-538`; all eight legs of `test_ephemeral_gitignore_proof.py:11-57`. All exist as quoted.
- **Disclosure:** one reviewer-executed test (`test_ephemeral_gitignore_proof.py`, run under the lane recipe) transiently materialized its leg3 canary at the real worktree root by the test's own design (the subject of I-B1); it self-cleaned and porcelain was 0 afterwards. No source file was edited by any reviewer; all mutation probes were in-memory or `/tmp`-shimmed.

## Scope and method

All 11 focus areas were covered and each finding is labelled MEASURED (command + observed output) or INFERRED / REASONED. Files were read as pinned objects (`git show a3d735f0b:<path>`); tests were run one file per invocation under the lane recipe (`uv run --frozen`, per-variable `env -u POSTGRES_*` scrub, `timeout 180`). Mutation probes were restricted to non-invasive methods because the read-only directive governs over the temporary-edit allowance.

---

## 🔴 Critical — must fix before test/merge

### C1 · FOCUS 1 · MEASURED — the intent detector misses ordinary wrapper forms, so the guard allows before checking anything

`daemon/services/ephemeral_leak_gate.py:604-605`
```python
if not intent.calls:
    return None
```

Root causes in `daemon/tools/_git_commit_guard.py`:
- `:291-299` — `env` is peeled, then only `VAR=x` words are skipped, so any `env` option ends the peel and becomes the command word:
  ```python
  if word == "env":
      i += 1
      while i < len(words) and _ASSIGNMENT_RE.match(words[i]):
          i += 1
      continue
  if word in COMMAND_WRAPPERS:
      i += 1
      continue
  break
  ```
- `:182-185` — a backslash embeds the next character in the word, so a line continuation puts `"\n"` before the subcommand.
- `:606-609` — `if "-c" in rest:` misses combined short flags such as `-lc`.
- `:380-384` — an alias value beginning with `!` becomes the subcommand.
- No handling for backticks, `eval`, `xargs`, `find -exec`, `parallel`, or the options of `nice` / `sudo`.

Measured via `detect_intent` (control `git commit -m x` → `commit=True`):

| Command | Result |
|---|---|
| ``echo `git commit -m x` `` | `calls=[]` |
| `eval "git commit -m x"` / `eval git commit -m x` | `calls=[]` |
| `echo x \| xargs git commit -m` | `calls=[]` |
| `bash -lc "…"` / `sh -xc '…'` | `calls=[]` (`bash -c` works) |
| `env -u FOO git commit -m x` / `env -i …` / `env A=1 -u B …` | `calls=[]` (`env A=1 git commit` works) |
| **`timeout 60 git commit -m x`** | **`calls=[]`** |
| `nice -n 10 …` / `sudo -u root …` | `calls=[]` (`sudo git commit`, `nohup git commit` work) |
| `find . -exec git commit -m x ;` / `parallel …` | `calls=[]` |
| `git -c alias.x='!git commit -m x' x` | `calls=['!git']` |
| `bash -c` nested four deep | `calls=[]` (cap `_MAX_SCRIPT_DEPTH = 3`, `:95`, `:625-628`, documented) |

**Why it matters:** the design (§3.4) calls this guard the only daemon-side leak prevention and (§2.8(a)) names `env`, `eval`, `xargs`, `bash -c`, `sh -c`, `sudo`, `nohup` as wrappers to peel. This house's own convention is `timeout N <cmd>` — the review request itself prescribes it — so `timeout 60 git commit -m x` is a natural agent command that sails through. Q-G's accepted "bash-bypass gap" covers commits made outside the daemon's view; it does not cover these. None of these forms has a test.

**Minimal fix:** make wrapper peeling consume each wrapper's own option words (`env -u/-i/--…`, `timeout <dur>`, `nice -n <n>`, `sudo -u <user>`, short-flag clusters containing `c`); treat backslash-newline as emitting nothing; treat backticks, `eval`, `xargs`, `find -exec`, `parallel` as script-bearing (reuse `_systemctl_guard`'s backtick/scan machinery per Q-A); strip a leading `!` from alias expansions; add one test per form.

### C2 · FOCUS 1 · MEASURED — the delta-leg parser defeats the manifest-independent hard rule

`daemon/services/ephemeral_leak_gate.py:203-208`
```python
parts = line.split()
if not parts:
    continue
status = parts[0]
path = parts[-1]
```
Consumers: the hard rule at `:730-740` and the fail-closed row at `:744-757`.

Measured on the pure function:
- `'A  .ephemeral/my file.md'` → `('A', 'file.md')` — first segment ≠ `.ephemeral`, **not refused**.
- `'A  ".ephemeral/r\303\251sum\303\251.md"'` → `('A', '".ephemeral/r\\303\\251…')`, **not refused**.

INFERRED: git emits spaces unquoted and C-quotes tab/newline/quote/non-ASCII under default `core.quotePath`; the tree has no non-ASCII path to observe directly.

Precondition chain (MEASURED on the detector): `git add -f .` → `index_mutating=True`, `force_add_ephemeral=False`, `ephemeral_paths=()` — the legs run before the add, so it is allowed. A later `git commit -m x` lists the staged mirror file in Leg 1, the parser drops it, and the commit proceeds. Rules (1)/(2) also do not fire for `git add -f /abs/.ephemeral/a.md` or `../wt/.ephemeral/a.md` (first segment `home` or `..`).

**Minimal fix:** run the legs with `-z` and split on NUL, or slice the status/path columns and unquote; normalize pathspecs against the repo root before the first-segment test.

### C3 · FOCUS 1 · MEASURED — fail-open when the root probe fails at a subdirectory cwd (council I1, promoted)

`daemon/services/ephemeral_leak_gate.py:270-274`
```python
probe = _run_git(["git", "rev-parse", "--show-toplevel"], cwd, probe_env)
if probe.ok and probe.stdout.strip():
    project_root = probe.stdout.strip()
elif project_root is None:
    project_root = cwd
```
then `:618` `if not _checkout_is_adopting(ctx.root): return None`.

Measured (`_run_git` patched to time out, real adopting worktree): cwd=`<wt>/daemon` → `ctx.root=<wt>/daemon`, `adopting=False` → **ALLOW**; cwd=`<wt>` → legs run → **REFUSE**. The design table (`:468`) requires REFUSE when `rev-parse` fails; `test_git_absent_or_not_a_repository_refuses` (`:650`) covers only a non-repo at its root.

**Why it matters:** a transient probe failure (timeout, locked index, GIT_DIR oddity) at any subdirectory cwd silently disables the guard for that call — the opposite of the fail-closed contract the other three seams honour.

**Minimal fix:** when the probe fails and the cwd is not itself an adopting root, refuse with "cannot verify index".

---

## 🟡 Important — should fix; leader decides

### I2 · FOCUS 2 · MEASURED — the activation matcher accepts three line shapes git does not honour (council: fix before test/merge)

`daemon/services/ephemeral_leak_gate.py:317` `line = raw.strip()`, `:320` `_strip_trailing_comment(line)`, `:327-328` first match wins.

| `.gitignore` line | Matcher | Files git ignores (of 38) |
|---|---|---|
| `/.ephemeral/` | True | 38 |
| `/.ephemeral/   # the mirror` (pinned True at `tests/unit/tools/test_git_commit_guard.py:936`) | True | **0** |
| `/.ephemeral/` then `!/.ephemeral/` | True | **0** |
| `  /.ephemeral/` (indented) | True | **0** |

Git treats `#` as a comment only at line start; the last matching pattern wins. The invariant "redirect set ≡ ignore-rule set by construction" (design `:182`) breaks: router redirects and guard enforces, but the mirror is untracked and not ignored. The ledger (decisions §2Q.5) records "a trailing comment tolerated" — body and ledger agree with each other and both diverge from git.

**Minimal fix:** accept only the exact line (no comment strip, no leading strip), reject when a later line un-ignores the path, or confirm with one `git check-ignore` per root on cache miss.

### I3 · FOCUS 4 · MEASURED — the mirror sub-budget stops the whole walk

`daemon/tools/filesystem.py:1253-1261` `return WalkReport(files=files, stopped_reason="ephemeral_budget", …)`. `.ephemeral` sorts before every non-dot committed directory (`:1212-1220`). Measured with the cap lowered in memory to 5: default walk reaches `agents, backup, daemon, data, docs, frontend, legacy, LESSONS, RESULTS`; with the budget tripped, **none of those nine is visited**. `tests/unit/tools/test_ephemeral_walk_contextual.py:115-132` plants committed files only under `.agents/` (sorts first) so it cannot see this. Latent today (38 mirror files) but the janitor is measure-only with unbounded growth.

**Minimal fix:** on trip, prune the remaining `.ephemeral` subtree and continue; add a test with a committed directory that sorts after `.ephemeral`.

### I4 · FOCUS 1 · MEASURED — 4th seam: the new denylist entry does not work for the canonical form

`daemon/services/doc_commit_service.py:531` `normalized = rel_path.replace("\\", "/").lstrip("./")` runs before `:536-538`
```python
for denied in DOC_PATH_DENYLIST:
    if normalized.startswith(denied) or f"/{denied}" in normalized:
        return False
```
Measured `_is_doc_path_allowed`: `.ephemeral/README.md` → **True**; `.ephemeral/../README.md` → **True**; `docs/.ephemeral` → **True**; `.ephemeral/x.md` → False (via allowlist, not denylist); `docs/.ephemeral/x.md` → False. `tests/unit/tools/test_git_commit_guard.py:387-390` is a constant-membership check only. The path `_filter_paths` (`:386-394`) → `git add --` (`:423`) → `commit --only` never crosses the bash seam; `git add` fails only where the ignore rule is effective, so it does not protect a non-adopting checkout or an I2 false-accept. Sibling matchers (`daemon/tools/doc_write.py:105-109`, `daemon/tools/comment_edit.py:123-127`) strip only a literal `./` and hold.

**Minimal fix:** remove at most one leading `./`, as the two sibling tools do; add a behavior test with an allowlisted basename.

### I5 · FOCUS 1 · MEASURED / REASONED — commit-producing forms with no delta verification

`git am <mbox>`: `am` outside `MERGE_RANGE_VERBS` (`daemon/tools/_git_commit_guard.py:64`), mbox never captured (`:451`) — MEASURED `verbs=('am',)`, `paths=()`. `git push`: legs `:399-420` inspect the index, not the outgoing range — REASONED. `git commit -- <path>` / `-o <path>`: Leg 3 runs only for `commit_all` (`:423`); `test_commit_only_pathspec_is_classified` (`tests/unit/tools/test_git_commit_guard.py:408-410`) asserts only `agents_paths`. Unclassified: `git stash`, `stash create`, `update-ref`, `filter-branch`, `subtree add` — MEASURED `commit=False`, `inert=False`.

**Minimal fix:** inspect the mbox for `am`; outgoing-range leg for `push`; treat pathspec commits like `-a` for Leg 3; rule the remaining verbs in the ledger.

### I6 · FOCUS 5 · MEASURED — the re-point is unconditional and not gated on adoption

`daemon/services/install_audit.py:62-64` sets the constant; `:111-114` `base = Path(workdir) if workdir else Path.cwd()` then `preferred.parent.mkdir(parents=True, exist_ok=True)`. `daemon/services/kms_lite.py:523-531` (every mint) and `daemon/routers/mcp_servers.py:190-196` pass no workdir. Per decisions §2Q.5 the live install and main checkout are non-adopting, so every mint after promote creates `<cwd>/.ephemeral/shared/planning/designer-agent/` where nothing ignores it (noise relocated, not new). Also `scripts/migrations/kms_lite_raw_row_migrate.py:304-311` now refuses any `--jsonl-path` not ending in the new layout, while the historical file is still tracked at `.agents/shared/planning/designer-agent/install-audit.jsonl` in `ls-tree a3d735f0b` — audit trail split.

**Minimal fix:** gate the preferred path on `checkout_is_adopting(base)` with a fallback; let the script accept either suffix.

### I7 · FOCUS 2 · MEASURED — the proof gate cannot fail for the properties it names

`tests/unit/tools/test_ephemeral_gitignore_proof.py`: L4 `:30-34` `assert r.returncode in (0, 1)` passes either way; L1 `:12-13` `".ephemeral/" in r.stdout` is satisfied by the pathname (measured output `.gitignore:111:/.ephemeral/\t.ephemeral/foo`); L5/L6 `:37-46` assert `".ephemeral/" not in r.stdout`, so a broad `/*` capturing `.agents/…` still passes; L7 `:49-51` is a raw substring satisfied by a comment; **L8 `:54-57` is named `test_leg8_non_adopting_checkout_inert` but repeats L1's exit code in the adopting checkout**:
```python
def test_leg8_non_adopting_checkout_inert():
    # sanity: guard is inert conceptually; here just ensure check-ignore works
    r = _run("git", "check-ignore", "-v", ".ephemeral/foo")
    assert r.returncode == 0
```
L3 `:21-27` leaves an empty `.ephemeral/` behind in a non-adopting run (REASONED). The spec's L6/L7/L8 properties are not in this file.

**Minimal fix:** assert the pattern column by splitting on tab; assert not-ignored for L5/L6; build a real non-adopting fixture for L8; derive L7 from `root_ignore_line_adopts`.

### I8 · FOCUS 3 · INFERRED — porcelain v1 parsed without `-z`

`daemon/services/ephemeral_bash.py:123` `["git", "status", "--porcelain", "-uall", "--", AGENTS_LITERAL]` and `:137-138` `status = line[:2]` / `path = line[3:]`. A C-quoted path is taken literally, so `os.replace` hits a non-existent source and fails at `:181-187`; the file stays under `.agents/`. A file created then `git add`ed in the same call shows `A `, lands in the report-only arm (`:242-249`), and gets `git checkout -- <path>`, which cannot succeed for a path absent from HEAD (REASONED).

**Minimal fix:** use `-z` with NUL record splitting; give the staged-new case `git rm --cached`.

### I9 · FOCUS 4 · REASONED — mirror-only listing entries skip two filters the committed branch applies

`daemon/tools/filesystem.py:1467-1479` applies the denied-basename check only; skips `show_hidden` (`:1447`) and the scoped-symlink suppression (`:1443-1444`).

**Minimal fix:** apply the same two filters on the mirror-only branch.

### I10 · FOCUS 6 · MEASURED — the widening is both narrower and broader than "siblings of `.agents`"

`tests/unit/tools/test_prompt_section_reference_integrity.py`: `CROSS_AGENT_PATH_RE` at `:244`, `OPERATIONAL_AGENTS_PATHS_RE` at `:260-274`.
BEFORE: `(?<!agents/)\b[a-zA-Z][\w-]*/(rule|workflow|soul|tools_note|builder-prompt|growth)\.md\b`
AFTER: `(?<!agents/)(?<!\.ephemeral/)\b[a-zA-Z][\w-]*/(rule|workflow|soul|tools_note|builder-prompt|growth)\.md\b`, plus the alternative `r"|\.ephemeral/"`.

| Token | Before | After |
|---|---|---|
| `.ephemeral/coder/rule.md` | True | False (excluded) |
| `.ephemeral/sonic-leader/rule.md` | True | **True** (engine re-anchors after `-`) |
| `.ephemeral/project-manager/workflow.md` | True | **True** |
| `foo/.ephemeral/coder/rule.md` | True | False (admitted, not a sibling) |
| `x.ephemeral/coder/rule.md` | True | False (no left boundary) |
| `.ephemeralx/`, `.ephemerals/`, `.Ephemeral/`, `.agents-extra/`, `.ephemeral/../coder/` | True | True (correct) |

The OPERATIONAL alternative makes a whole line operational: `"Write to .ephemeral/tester/RESULTS/x.md then agents/See the docs"` → operational=True, exempting a bare-`agents/` corruption on that line (same line-level semantics as existing alternatives).

**Minimal fix:** anchor the exclusion at path start so it is hyphen-safe; scope the second alternative to a `.ephemeral/<ns>/` prefix or record the line-level semantics in the ledger.

### I-B1 · FOCUS 9 · MEASURED (EXECUTED) — leg3 writes its canary into the REAL repo root

`tests/unit/tools/test_ephemeral_gitignore_proof.py:21-27`
```python
p = os.path.join(ROOT, ".ephemeral", "canary.txt")
os.makedirs(os.path.dirname(p), exist_ok=True)
open(p, "w").write("canary")
r = _run("git", "status", "--porcelain")
assert ".ephemeral" not in r.stdout
os.remove(p)
```
`ROOT` is the worktree root; no `finally`; concurrent pack runs share the one ROOT. Violates "no test writes outside tmp" and mutates a shared review tree (gitignored and self-cleaning on success — hence Important, not Critical). `tests/unit/tools/test_doc_write_ephemeral_deny.py:59` passes for the wrong reason.

**Minimal fix:** point the canary leg at a `tmp_path` repo with a copied root `.gitignore`.

### I-B2 · FOCUS 11 · MEASURED — the `.ephemeral`-tracked `stage.sh` exit-78 leg does not exist in-branch

`stage.sh` is absent from the 83-file stat; `git grep -l ephemeral a3d735f0b -- scripts/upgrade/` names ONLY `executor_family.sh`; no exit-78 `.ephemeral` leg anywhere under `scripts/`, `test/packs/`, `tests/packs/`. The claim holds **only as a Phase-7 plan** (plan-overview T4.3 → developer task T7.3; A-6 ruling). D-4 splits gate authority (commit guard = COMMIT; stage leg = RELEASE); at this HEAD only the commit-time authority is implemented, so the first post-merge stage ships with no stage-time `.ephemeral` net ("L2 at every stage" is only a pytest node today).

**Minimal fix:** make T7.3 a hard checklist item of the merge/release brief (exit-78 leg + standing-L2-at-stage wiring + BL-3 floor re-pin).

---

## 🟢 Notes (optional)

**FOCUS 1** — `INERT_SUBCOMMANDS` (`daemon/tools/_git_commit_guard.py:68-74`) includes `branch`, `config`, `remote`, `fetch`, `reflog`, which mutate refs/config; a repo-config alias (`git ci`) is undetectable by a pure detector (INFERRED). `daemon/tools/service_tools.py:265-268` guard-unavailable branch does not log (bash `daemon/tools/bash.py:1433-1441` and proc_run `daemon/tools/proc_tools.py:2666-2673` do). `daemon/services/ephemeral_leak_gate.py:759-764` logs the no-touch allow at INFO; docstring `:14-15` and design table `:468` say WARNING.

**FOCUS 2** — N5: `daemon/tools/filesystem.py:1218` walk arm not bound to BL-1 or kill-switch (see FOCUS 4 N5). N6: `daemon/services/ephemeral_router.py:77-101` caches a transient probe failure as `None` for the process lifetime; that probe does not scrub ambient `GIT_*` the way the gate's `_git_env` does.

**FOCUS 3** — N2: `_relocate` (`daemon/services/ephemeral_bash.py:165-180`) overwrites an existing mirror file silently, so bash-written `.agents/tester/RESULTS/x.md` clobbers router-written evidence of the same name; successes appear in the tool result only, daemon log gets failures only (`:182-186`). N8: `daemon/tools/bash.py:1880-1894` RAM-breach-plus-timeout branch returns before the reconciler runs (plain timeout `:1897-1901` and normal `:1924-1927` do run it).

**FOCUS 4** — N3: COW seed in the hook (`daemon/tools/filesystem.py:2105-2109`); `_atomic_write_bytes` itself has no mkdir (callers `:2108`, `:2257`); correct for fresh mirror / missing committed file / no double-seed / seeding before append (`:2245`) and edit (`:2738-2739`); two gaps INFERRED — seed runs outside `_canonical_path_lock` (`:2263`), and a mirror is never re-seeded after the committed file changes (`:2186-2187`). N4: `:2257` `mkdir(parents=True, exist_ok=True)` follows a symlinked directory inside `.ephemeral/` (needs a pre-planted symlink; only bash-capable agents can create one). N5: `:1218` admits `.ephemeral` whenever `(current / ".agents").is_dir()` regardless of adoption or kill-switch, while read-through and listing honour both (`:326-329`).

**FOCUS 5** — N11: exemption reasons live in the test docstring (`tests/unit/services/test_ephemeral_code_writers.py:10-20`, `:99-172`) and design §6.5; zero mentions of "ephemeral" in `daemon/checkpoint_metrics.py`, `daemon/services/tool_usage_digest.py`, `scripts/gen_tool_usage_allowlists.py`; no in-code marker at the exempt sites.

**FOCUS 7** — N1: `daemon/services/credential_literal_scan.py:662-670,710-722` `_StreamCensus.binary_files` for the ephemeral stream computed (`:691`) but dropped at merge. N2: `:614-646` a file both tracked and under `.ephemeral/` is scanned in both streams. N3: `:641-645` if `.ephemeral` itself is a symlink, `is_dir()` follows it and rglob enumerates the target's contents (INFERRED).

**FOCUS 8** — `scripts/maintenance/disk_class_ephemeral.py:892-894` vs `:986-992`: docstring says apply "first checks the census … and the interlock"; code checks the interlock FIRST (cosmetic).

**FOCUS 9** — mutation-count arithmetic: "≈24+47" claim vs 48 `M-*` rows in test-strategy §4 / 45 executed + 1 retired + 6 re-executed in the T6.2 receipt; disclosed, non-material.

---

## ✅ What holds (MEASURED by line position)

**Guard (FOCUS 1):** bash guard `daemon/tools/bash.py:1429` precedes both spawn sites (`:1564`, `:1574`); all three tool seams fail closed on exception — `bash.py:1424-1444`, `proc_tools.py:2660-2675`, `service_tools.py:262-273`; `PULL_FIX_LINE` verbatim (`_git_commit_guard.py:62`); `D` allowed (`:731-732`, `:746-747`); both pathspecs explicit (`:59`, `:402`, `:412`, `:445`); `--work-tree` redirect refused (`:671-678`); `GIT_*` env overlay refused (`:626-632`). **Kill-switch** (`daemon/config.py:121-137`): only `None` and `"1"` are clean ON, only `"0"` is OFF; `""`, `" 0"`, `"0 "`, `"00"`, `"0.0"`, `"false"`, `"no"`, `"off"`, `"OFF"`, `"False"`, `"0\n"`, `"\t0"`, `"01"`, `"1 "`, `"-0"`, `"+0"`, `"0\x00"` are all ON with `garbage=True`. **No fail-open**; value read once from process env.

**Activation (FOCUS 2):** exactly ONE predicate — `checkout_is_adopting` defined once (`daemon/services/ephemeral_leak_gate.py:383`), imported by router (`daemon/services/ephemeral_router.py:33`, `:224`, `:326`) and reconciler (`daemon/services/ephemeral_bash.py:214`); no second `check-ignore` or hand-rolled parse in `daemon/`. Cache keyed by root path with `(mtime_ns, size)` stamp (`:335-358`); cross-root isolation (`:912-921`) and invalidation (`:923-932`) pinned. Non-adopting inert in every path before any check or log line: guard `:618-619`, router `:224-236`, read-through `:326-327`, reconciler `:214-215`. Correctly rejected: comment line, indented comment, negation, nested, quoted, `/*`, `/.ephemeralx/`, `/.ephemerals/`, `/.EPHEMERAL/`, `/.ephemeral/\# x`.

**Reconciler (FOCUS 3):** only `??` relocated (`daemon/services/ephemeral_bash.py:236`); durable paths never touched (`:234-235`); broken manifest relocates nothing (`:217-219`); kill-switch `"0"` off (`:203`); nested anchors skipped (`:223-225`). The 13 bash-only writers + 3 no-write-path agents are stated at `:33-38` and design §2.8 — **not silently shrunk**. Edge cases REASONED: created-then-deleted → no-op; nested dirs listed by `-uall`; `cd` inside command → reconciles the tool workdir's repo; nested repo → single `?? dir/` entry renamed wholesale if classifiable (cross-device rename fails, stays put); symlink entry → link renamed, target untouched; TOCTOU → `OSError` caught, file stays; large stdout → note appended after truncation.

**Read side (FOCUS 4):** shadow-by-NEWER and the three spec headers verbatim (`daemon/tools/filesystem.py:2186-2197`); `+` appended last (`:1461-1462`); `WALK_ALLOWED_HIDDEN_DIRS` unchanged (`:142-144`, pinned at test `tests/unit/test_filesystem_walk_guardrails.py:86`); walk bounds unchanged; `_bounded_walk` has exactly three callers (`:1656`, `:2435`, `:2500`); no code parses the listing format — consumers are registry/loader wiring and the wrapper at `daemon/tools/instance.py:6870`; `.agents` enumerators in `daemon/` are exact-depth or exact-prefix (`daemon/services/project_skill_source/manifest.py:151-258`, denylists, artifact roots). Geometry traversal-free: `route_write_path` realpaths the original (`daemon/services/ephemeral_router.py:191`) and builds `<anchor_parent>/.ephemeral/<rest>` (`:129-141`); a symlink inside `.agents/` resolves away → no anchor, no redirect.

**Writers (FOCUS 5):** re-point single-sourced (script imports the constant, `scripts/migrations/kms_lite_raw_row_migrate.py:155-157`, `:238`; identity pinned at `tests/unit/services/test_ephemeral_code_writers.py:78-83`); constant change touches no non-ephemeral path.

**Credential move (FOCUS 7):** nine `PINNED_NET_SHAPES` byte-identical (`daemon/services/credential_literal_scan.py:216-233` vs base test `tests/unit/test_credential_literal_scan.py:164-190` @ `6e27995e2`, diff IDENTICAL 27/27); normalized library diff confined to the documented contract surface (`repo_root` threading, `shapes=` param, two-stream machinery, cache). Test imports 14 names from the module; 0 local copies. `ephemeral_files` `:630-646`:
```python
root = Path(repo_root) / ".ephemeral"
if not root.is_dir():
    return []
return sorted(p.relative_to(repo_root).as_posix() for p in root.rglob("*") if p.is_file())
```
Enumerates only `.ephemeral/`; zero git subprocesses; counted separately (`_merge_streams` `:710-722`); tracked half session-cached per root, ephemeral re-scanned fresh (`:747-768`).

**Janitor (FOCUS 8):** `run_pass` `scripts/maintenance/disk_class_ephemeral.py:879-1058` — measure returns EXIT_OK `:983` before gates; `byte_budget == 0` ⇒ rc=2 (`:986-989`), census-incomplete ⇒ rc=3 (`:990-992`), all BEFORE selection (`:1007`) and removal (`:1030-1046`); per-removal `evaluate_unit_legs` re-check (`:1032-1039`); structural fence refuses any root not literally named `.ephemeral` (`:925-929`). `decide_reclaim_eligibility` is THE decision function (`:671-679`, `:716-724`); all five legs consumed from the sibling; **no cgroup probes** (0 hits); `_pid_alive` (`:464-468`) is the design-sanctioned creator-PID-marker probe. `run-residue` only when `delta > 0` (`:1048-1052`); `build_reclaim_event` (`:829-843`) carries `bytes_total=int(delta_bytes)` explicitly; `fcntl.flock(LOCK_EX)` on `<events-file>.lock` → read whole → append → atomic rewrite → unlock (`:804-826`). Aliases bind to sibling objects at import (`:158-165`): `DEFAULT_STALE_AFTER_S = 6*3600.0`, `RECENT_LANE_WINDOW_HOURS = 24`, `DEFAULT_KEEP = 3`. Reserved row (`scripts/maintenance/disk_class_budget.py`) changed only in `guard`/`needs`/`provenance` (HEAD `:386-412`); `needs` does not cite its own guard. `scripts/upgrade/executor_family.sh` +1 line in the member heredoc; daemon mirror `daemon/tools/upgrade_journal.py:5296` +1. **`git diff 6e27995e2..a3d735f0b -- scripts/upgrade/lib.sh daemon/tools/upgrade_tools.py` = 0 lines (BL-3 holds).**

**Tests (FOCUS 9, EXECUTED under the lane recipe):** `tests/unit/test_disk_class_ephemeral.py` 44 passed; `tests/unit/tools/test_ephemeral_readthrough.py` 11; `tests/unit/tools/test_git_commit_guard.py` 81 (independently reproduced by `agentic`); router + gitignore_proof 43. **Executed mutations RED:** M-INTERLOCK-1 (budget armed → `assert 3 == 2`, pass sailed past the interlock into census rc=3); M-SETTLED-1 (`INDEX_MUTATING_VERBS` emptied → `assert None is not None`, `git add -A && git commit` sails through). Packs registered in `.agents/tester/PACKS.md` `<!-- ephemeral-split-pack-registration-20261205-begin -->` block. `tests/conftest.py` (+2/−1) = one docstring path string sync, no behavior change. Shadow rule pinned by mutually-exclusive directional assertions (`test_ephemeral_readthrough.py:71-120`); activation predicate pinned by `test_redirect_is_active_only_for_root_anchor` + negative control (`tests/unit/services/test_ephemeral_router.py:461-477`).

**Docs (FOCUS 10):** ten TEMPLATE sections in order — `docs/guidelines/guideline-ephemeral-split.md` `## 1.`–`## 10.` at `:9/:37/:63/:105/:141/:222/:237/:245/:249/:278`, matching `docs/guidelines/TEMPLATE.md`; R5 verbatim at `:25` ("**`.ephemeral/` IS NOT A SECURITY BOUNDARY AGAINST LOCAL READERS…**"); `.agents/shared/planning/ephemeral-split/phase3-prompt-notes-handoff.md` has exactly three ceremony edits and **31** `- **Row …` entries (lines 99-136); §5 lists the 2 excluded non-`agents/**` rows; reconciliation arithmetic correct (33 = 3 + 28 + 2; 31 = 33 − 2).

**Scope (FOCUS 11):** `agents/**` — ZERO files touched; `.agents/approver/**` — all three files touched by **f4996d26d alone**; `git diff --name-only f4996d26d..a3d735f0b -- .agents/approver/` = **EMPTY** (frozen record byte-identical); `lib.sh` / `upgrade_tools.py` untouched; no version bump / tag (`pyproject.toml` / `uv.lock` / `daemon/constants.py` numstat empty; `git tag --contains a3d735f0b` = 0). Out-of-lane touches all justified as path-text/import re-points: `upgrade_journal.py` +1 (executor-family mirror); `kms_lite_raw_row_migrate.py` (+2/−2), `tests/unit/services/test_kms_lite.py`, `tests/unit/test_builtin_mcp_servers.py`, `tests/unit/test_plane_operator_route_gates.py`, `tests/unit/test_install_audit.py` (docstring/fixture path syncs); `tests/unit/services/test_kms_raw_row_migration.py` (22 fixture-path strings); `tests/unit/tools/test_prompt_section_reference_integrity.py` (the R3′-required regex widening, see I10); `tests/unit/test_disk_executor_family_declaration.py` (declaration lists).

---

## Council disagreement and cross-checks

1. **Verdicts differ by scope, not by fact.** `agentic` REJECTED (FOCUS 1–6), `coding` APPROVED-WITH-NOTES (FOCUS 7–11). The partition assigned disjoint surfaces, so neither contradicts the other. The overall verdict follows the Criticals.
2. **One cross-overlap tension, resolved on evidence.** `coding` *reasoned* that the BL-1 predicate is pinned by `test_leg8_non_adopting_checkout_inert`. `agentic` *measured* that L8 (`:54-57`) is misnamed and repeats L1's exit code in the adopting checkout. Measured beats reasoned: the non-adopting case is **not** pinned by that test.
3. **Both councilors converged on the proof-gate file from different angles:** `coding` executed it and caught the real-root canary (I-B1); `agentic` found its assertions vacuous (I7). Two distinct defects in one file — keep both.
4. **Confidence caveat on the Criticals:** they rest on one councilor's measured probes (the partition gave FOCUS 1 a single owner). `coding`'s independent 81-pass run of the guard suite corroborates that these are untested gaps rather than contradicted claims. Reproduction by the developer takes seconds (`timeout 60 git commit -m x` through `detect_intent`; control `git commit -m x` → `commit=True`).
5. **Minor arithmetic slack (non-material):** `agentic`'s summary line says 11 Important; its per-focus lines sum to 10 (I1–I10). `coding` says 27 commits vs the request's 26. Totals above are computed from the per-focus lines.

## Unverified / confidence caveats

- C-quoted emission shape for non-ASCII paths under `git diff --name-status` / `git status --porcelain` (C2, I8) — taken from `core.quotePath` documentation; no such path exists in the tree to observe.
- `_effective_repo` under a real 5-second `rev-parse` timeout (C3 / council I1) — simulated by replacing `_run_git` in memory.
- I3 measured with the cap lowered in memory (today's 38-file mirror does not trip the default 2000).
- ~43 of the T6.2 mutation rows not re-executed (accepted as recorded evidence); `tests/unit/test_credential_literal_scan.py` / `tests/unit/test_credential_literal_scan_module.py` not run (~47s walk).
- N3 (root-symlink) reasoned from pathlib semantics.
- The requested 4-way partition was collapsed to 2 councilors by the governor (only two canonical models). FOCUS 1 therefore had a single owner — see caveat 4 above.

## Per-focus coverage map

```
FOCUS 1:  FINDING(3 C/2 I/3 N)   — C1, C2, C3(I1), I4, I5
FOCUS 2:  FINDING(0 C/2 I/2 N)   — I2, I7 (+ N5, N6)
FOCUS 3:  FINDING(0 C/1 I/2 N)   — I8
FOCUS 4:  FINDING(0 C/2 I/3 N)   — I3, I9 (+ N3, N4, N5)
FOCUS 5:  FINDING(0 C/1 I/1 N)   — I6
FOCUS 6:  FINDING(0 C/1 I/0 N)   — I10
FOCUS 7:  OK (0 C/0 I/3 N)
FOCUS 8:  OK (0 C/0 I/1 N)
FOCUS 9:  FINDING(0 C/1 I/1 N)   — I-B1
FOCUS 10: OK (0 C/0 I/0 N)
FOCUS 11: FINDING(0 C/1 I/0 N)   — I-B2
```
No focus area is unverified; all 11 were covered.

## Recommendations (priority-ordered)

1. **Before test/merge — C1, C2, C3, I2.** Fix the wrapper peeling (`timeout`/`env` options/`nice`/`sudo`/`-lc` clusters/backticks/`eval`/`xargs`/`find -exec`), the `!`-alias strip and backslash-newline; switch the delta legs to `-z`; refuse when the root probe fails at a non-adopting cwd; make the `.gitignore` matcher match git's semantics. Pin each with one test per form — reproduction is seconds via `detect_intent`.
2. **Together with (1) — I7.** The proof gate must be able to fail: tab-split the pattern column, assert not-ignored for L5/L6, build a real non-adopting fixture for L8.
3. **Before the next pack run in a shared tree — I-B1.** Move the leg3 canary to a `tmp_path` repo (it wrote into the reviewed worktree root during this review, by design).
4. **Before the mirror grows past the file cap — I3.** Prune-and-continue on budget trip; add a committed directory that sorts after `.ephemeral` to the walk test.
5. **Merge/release brief — I-B2.** T7.3 (stage-time exit-78 leg + standing L2 + BL-3 floor re-pin) as a hard checklist item; D-4's release-side authority is unimplemented at this HEAD.
6. **Leader decides — I4, I5, I6, I8, I9, I10.** I4 (`lstrip("./")`) and I10 (hyphen re-anchoring) are one-line fixes; I6 (adoption-gated re-point) and I8 (`-z`) are small; I5 and I9 need a ledger ruling plus a test each.

## Reviewer session

- Controller: reviewer[v2] (dispatch + aggregation + citation spot-check only; no direct code analysis).
- Council: governor `dde7fc2a-f59c-4f65-ac9c-cb9d6397e9e8`, councilors `agentic` (FOCUS 1–6) and `coding` (FOCUS 7–11), `code-review` skill.
- This file is a NEW, uncommitted artifact written at the requester's instruction; no other file in the worktree was modified. `git status --porcelain` after the write shows only this path as untracked.

---

## Re-review (cycle 2) — fix round `a3d735f0b..69a42b029`

**Verdict: REJECTED**

The fix round genuinely closes the cycle-1 Criticals (C1, C2, C3) and the tester's F1/F2 — measured with the pre-fix module restored in memory as the control — and scope/test hygiene is sound. But the guard cluster measured **three open Criticals, two of them introduced or widened by this round**: a tree-uncommittable wedge (the guard refuses its own printed fix line and every unstage verb), a **committed leak** via `cat <mbox> | git am`, and the in-string `GIT_INDEX_FILE=` redirect that lets a pure-deletion delta execute to an empty tree. Alongside: four measured false-refusal regressions, residual C1-class wrapper bypasses, quoted-prose false positives, a fail-open unreadable-input path, a silent stage-leg no-op on git failure, a no-op I3 prune, F4's 3× RAM read and silent N2 decline, F6's head-slice cap, a FALSE pack registration (7 new test files / 93 nodes in no pack), and a ledger that is not append-only while its footer claims it is.

| | |
|---|---|
| Date | 2026-12-08 (UTC) |
| Target | worktree `/home/nea/ensemble-src-wt-ephemeral-split`, HEAD `69a42b02924c14f4e9009e175175f1d54e43895c`, fix range `a3d735f0b..69a42b029` (19 commits, 36 files, +3377/−206); lane base `6e27995e2`; porcelain empty before and after every probe |
| Mode | Deep-Review — governor council, `code-review` skill, 2 councilors (`agentic` → guard cluster A; `coding` → non-guard cluster B) |
| Session IDs | governor `153cc76f-52cd-4481-bc2f-0207bced0b05` (`review-council-ephemeral-split-c2`); councilor instance ids not reported |
| Incident | the governor's first turn ended with a malformed tool call (raw invoke markup leaked as text; `children: []`, round 0). Revived once via `send_message`; the council then ran to completion. Nest anomaly `54143b1d-398e-491c-9848-9e03d81e158a` |
| Totals | **3 Critical / 14 Important / 12 Notes** (includes the injected items A–C) |
| Inputs | cycle-1 record above; tester report `.ephemeral/tester/RESULTS/indep-final/2026-12-07-ephemeral-split-independent-verification.md`; tester r2 matrix `.ephemeral/tester/RESULTS/indep-r2/matrix/r2_matrix_results.json`; spec under `.agents/shared/planning/ephemeral-split/` |

### Aggregation decisions (controller)

- **Verdict REJECTED.** Councilor A (guard): REJECTED. Councilor B (non-guard): APPROVED-WITH-NOTES — scoped to its own cluster, and B itself asked that the cross-cluster Critical (X1) plus two Importants be treated as merge blockers. Not a substantive conflict; the brief's Critical rule (a bypass, a false refusal on legitimate work that blocks the lane, a regression) is met by X1, A1, A2.
- **Injected items ruled (all in-lane = yes):** A1 → **Important**, merge-blocking (contract violated and reproduced 7/7 ALLOW; the practical leak is residue-caught-later, which keeps it below Critical). A2 → **Important**, merge-blocking (reproduced 3 ways; the leader's rc-check ruling is confirmed). B3 → **Note** (the premise is inverted for the router: it fails ON/safe and logs ERROR; `install_audit` is a safe default but silent). B4 → **Note**, acceptable. B5 → **Note (OK)**: first-declared row wins; no refusal verdict changes; F12 is vocabulary-only. B6 → **Note**: verify window outside the lock; the split can recur; the two-reconciler and lock-unavailable paths are safe. C → **Important**, merge-blocking: the PACKS.md claim is false; 7 files / 93 nodes run in no pack.
- **A6 severity left to the leader.** An untracked stray under `.agents/` blocks `git add` of unrelated durable paths with an unactionable fix line. By the brief's wording this is "a false refusal on legitimate work that blocks the lane"; the council kept it Important because the stray is transient (the reconciler removes it after the bash call) and the remedy is a manual `mv`. I keep the council's Important and flag it as the first candidate for elevation.
- **F3b:** FIXED-as-ledgered (7 NEW daemon paths registered; ledger and body agree). The brief's "exactly the lane's daemon files" is stricter than the design (7 of 20) — Note, not a defect.
- **`daemon/api.py`:** IN-LANE no (house file under an extraction lane); Note; recommendation = keep the boot read, move the 20 duplicated health-field lines into a helper.
- **Citation integrity:** the controller spot-checked the anchors for X1, A1, A2, A4–A10, B2–B8, B13 and the injected items at `69a42b029` — all exist as quoted (see the controller's verification list at the end of this section).
- **Evidence gap, disclosed:** the brief required three positive C1 wrapper-form repros **pasted** (incl. `timeout 60 git commit -m x` → REFUSE). The council verified C1 by the 36-passed parametrised test plus executed per-form RED proofs, but did not paste the three lines. A follow-up was sent to the governor for the paste; it is appended below as an addendum when it arrives. Until then: **C1 = VERIFIED-by-test, UNVERIFIED-by-paste.**
- **Scope note:** the reviewer's cycle-1 `code-review.md` was committed into the branch by the developer in `d31664997` (the C1 commit); it is the only non-lane file in the round. This cycle-2 section is appended to that tracked file at the requester's instruction (cycle-1 bytes preserved: first 333 lines, sha256 `1b74dd86…`).

### Scope and method

All seven must-establish items and the injected A–C were covered; every finding is labelled MEASURED (command + output) or INFERRED/REASONED. Reads were pinned objects (`git show 69a42b029:<path>`); tests ran one file per invocation under the lane recipe; repro repos lived in `mktemp -d` outside the worktree; RED proofs used in-memory reverts or `/tmp` pytest-plugin shims; no tracked file was edited.

---

### 1. Per-finding status (merged)

| ID | Status | Evidence `@ 69a42b029` | Test file + count (run by councilor) | Pasted repro |
|---|---|---|---|---|
| **C1** wrapper forms | **FIXED** (residual bypasses → A9) | `_git_commit_guard.py:87-110` (`_WRAPPER_OPTION_SPECS`), `:450-526` (`_peel_wrappers`), `:343-354`, `:380-411`, `:414-447`, `:529-534`+`:606-622` (alias `!` strip), `:144` (depth 6) | `test_git_commit_guard_wrapper_forms.py` **36 passed** | positive 3-form paste: pending addendum (see gap above) |
| **C2** delta parser | **FIXED** | `ephemeral_leak_gate.py:250-293` (`_parse_name-status`, NUL + C-unquote), `:296-311`, `:314-331`, `:401-430` | `test_git_commit_guard_delta_parser.py` **20 passed** | ✅ §2 |
| **C3** root-probe fail-open | **FIXED** (new false refusal → A4) | `ephemeral_leak_gate.py:497-507` (`root_unverified=True`), `:920-929` (fail-closed refusal) | `test_git_commit_guard_probe_failclosed.py` **3 passed** | ✅ §2 |
| **I2** matcher + `check-ignore` authority | **FIXED** | `:527-570` (`root_ignore_line_adopts` EXACT), `:579-627` (`git check-ignore -v` authority, strict fallback), `:573-576` (per-root cache `(mtime_ns,size)`) | `test_git_commit_guard.py` **84 passed** | ✅ §2 (9 shapes + cache + git-absent + locked index + inert) |
| **I3** walk budget | **PARTIAL** | `filesystem.py:1256-1268` (prune), `:1283-1286` (reason) — the prune is a **no-op** (B2) | `test_ephemeral_walk_contextual.py` **11 passed** + RED proof | B measured 8 mirror files at cap 3 |
| **I4** doc denylist | **FIXED** | `doc_commit_service.py:531-538` (strip ≤1 `./`) | `TestI4DocDenylist` (4 fns) in consolidated **17 passed** | ✅ §2 |
| **I5** pathspec commit + `git am` | **PARTIAL** | `:707-710` (`commit -- <path>` ⇒ `commit_only`), `:390-397` (`am` inspects the mbox **file** only) | `TestI5PathspecCommitAndAm` in staging_verbs **9 passed** | file mbox caught; **stdin mbox → committed leak (A2)** |
| **I6** adoption-gated re-point | **FIXED** | `install_audit.py:111-134` | `test_ephemeral_code_writers.py` **8 passed** | — |
| **I7** proof gate can fail | **FIXED** | `test_ephemeral_gitignore_proof.py:76-180` | **9 passed** (A and B) + RED proof EXECUTED | ✅ §RED proofs |
| **I8** porcelain `-z` | **FIXED** (`-z`); Note residual AM/rename (B10) | `ephemeral_bash.py:141-174`, `:266-287`, `:342-357` | `test_ephemeral_bash_reconciler.py` **12 passed** | — |
| **I9** mirror-only filters | **FIXED** | `filesystem.py:1462`, `:1490-1493` | `TestI9F6ListingUnion` (4 fns) | — |
| **I10** path-start anchoring | **FIXED** (line-level = LEDGER-ONLY ✓) | `test_prompt_section_reference_integrity.py:253-258` | `test_ephemeral_allowlist_arms.py` **13 passed** | — |
| **I-B1** no writes outside tmp | **FIXED** | `test_ephemeral_gitignore_proof.py:96-108` (canary in `tmp_path`, `finally`); grep of 14 changed test files | **9 passed** | ✅ |
| **F1** `.agents/` classification | **FIXED** (new false refusal → A6) | `ephemeral_leak_gate.py:985-999`, `:1001-1023`, `:1124-1137` | `test_git_commit_guard_agents_classification.py` **6 passed** | ✅ §2 |
| **F2** first half | **FIXED** (residual seams → A17/A8) | `:376-398` (`_staging_paths`), `:697-699`, `:681-686`, `_git_commit_guard.py:713-718` | `test_git_commit_guard_staging_verbs.py` **9 passed** | ✅ §2 |
| **F3a** lore tokens | **FIXED** | guideline 0 `Emperor` hits; `disk_class_ephemeral.py` 0; `test_disk_class_ephemeral.py:231` pin kept | grep-verified (A+B) | reasons hold ✓ |
| **F3b** ownership map | **FIXED-as-ledgered** (7 of 20 — Note) | `test_engine_diff_audit.py:74-88` = the 7 NEW daemon paths | — | see Aggregation decisions |
| **F4** copy-verify-delete | **FIXED** (regressions B3/B4/B9) | `ephemeral_bash.py:187-255` | `TestF4CopyVerifyDelete` in consolidated **17 passed** | — |
| **F5** cwd-/write-ness tripwire | **FIXED** | `ephemeral_bash.py:61-79`, `:105-116`, `:119`; wired `bash.py:1454-1459` | `TestF5CwdAwareTripwire` (3 fns) | ✅ §3(d) |
| **F6** listing union | **FIXED** (head-slice residual → B5) | `filesystem.py:1476-1477`, `:1490-1500` | `TestI9F6ListingUnion` | B measured `zzz-mirror-only.txt` invisible |
| **F7** pathspec magic | **PARTIAL** | `:296-311` — `:(top)` resolved vs cwd (A12); `:(exclude)` treated as a path (A5) | `TestF7PathspecMagic` in delta_parser **20 passed** | ✅ §2 |
| **F13/N3** credential-scan symlinks | **FIXED** | `credential_literal_scan.py:636-656` | `TestF13CredentialScanSymlinks` (2 fns) | — |
| **T7.3** stage-time L2 leg | **FIXED-as-filed** (silent no-op on git failure → B8) | `scripts/upgrade/stage.sh:209-225` → exit 78 before build; lane-total diff = ONE hunk +17/−0 | `test_stage_ephemeral_tracked_leg.py` **2 passed** | ✅ B reproduced 3 ways |
| over-refusal `--dry-run` ALLOW | **APPLIED** | `_git_commit_guard.py:713-718` | — | ✅ `OLD: REFUSE → NEW: ALLOW` |
| over-refusal `git mv` KEPT refused | **APPLIED** (fix line bug → A7) | `ephemeral_leak_gate.py:761-780` | — | ✅ KEPT REFUSED |

**LEDGER-ONLY §2T check (both councilors agree):** F2 second half ✓ `decisions.md:1496` · F9 ✓ `:1498` · F12 ✓ `:1500` · I5 remaining verbs ✓ `:1502` · I10 line-level ✓ `:1504` · N1 ✓ · N4 ✓ · N11 ✓ · INERT_SUBCOMMANDS ✓ `:1506` — **N5 ✗ · N6 ✗** (zero hits in the file) · first I2 pin flip ✓ (`:1476`, in place) · **second I2 pin flip ✗** (disclosed only in commit `7ff854ee6` + `tests/unit/services/test_ephemeral_router.py:487-490`).

---

### 2. Mandatory repros — pasted (councilor output, verbatim)

#### C2 — delta parser (A, EXECUTED; pre-fix module restored in memory as control)
```
raw -z records: 'A\x00.ephemeral/my file.md\x00A\x00.ephemeral/résumé.md\x00A\x00.ephemeral/sub/tab\tx.md\x00'
parsed NEW: [('A','.ephemeral/my file.md'),('A','.ephemeral/résumé.md'),('A','.ephemeral/sub/tab\tx.md')]
non-z output: 'A\t.ephemeral/my file.md\nA\t".ephemeral/r\\303\\251sum\\303\\251.md"\n…'   -> fallback parses identically
[C2-commit-spaces-unicode] 'git commit -m x'  NEW: REFUSE "an .ephemeral path is in the commit delta — path: .ephemeral/my file.md"   OLD: ALLOW
raw -z rename: 'R100\x00.agents/shared/plan.md\x00.ephemeral/plan.md\x00' -> [('R100','.ephemeral/plan.md')]  => REFUSE (new path)
[C2-abs-pathspec]     'git add -f /tmp/…/.ephemeral/a.md'            NEW: REFUSE (force-add)  OLD: ALLOW
[C2-dotdot-from-subdir]'git add -f ../.ephemeral/a.md' (cwd=<root>/daemon) NEW: REFUSE  OLD: ALLOW
[F7-glob-magic]        'git add -f ':(glob).ephemeral/**''          NEW: REFUSE  OLD: ALLOW
[F7-icase]             'git add -f ':(icase).EPHEMERAL/a.md''       NEW: REFUSE  OLD: ALLOW
```

#### C3 — root probe fails (A, EXECUTED)
```
[C3-subdir-probe-fails] 'git commit -m x' (cwd=<root>/daemon, probe->timeout)
   NEW : REFUSE "cannot verify index — the repository root could not be determined (the root probe failed)"   OLD: ALLOW
[C3-root-probe-fails]   'git commit -m x' (cwd=<root>)  NEW: ALLOW (the cwd IS the adopting root; the legs verify it)
```

#### I2 — matcher + `check-ignore` authority + cache + inert (A, EXECUTED)
```
exact-slash        strict=True  live=True   check-ignore rc=0 '.gitignore:1:/.ephemeral/\t.ephemeral/probe'
exact-noslash      strict=True  live=True   rc=0 '.gitignore:1:/.ephemeral\t.ephemeral/probe'
trailing-comment   strict=False live=False  rc=1 ''      <-- the cycle-1 I2 hole is CLOSED
leading-space      strict=False live=False  rc=1 ''
negation-after     strict=False live=False  rc=1 ''      <-- last-match-wins honoured
unanchored         strict=False live=False  rc=0 '.gitignore:1:.ephemeral/…'   (pattern != anchored => NOT adoption)
broad-star         strict=False live=False  rc=0 '.gitignore:1:/*…'
empty              strict=False live=False  rc=1 '' ;  comment-only strict=False live=False rc=1 ''
--- per-root cache (11 roots in ONE process) ---
root1 adopting: True   root2 adopting: False       cache keys: 11 distinct roots   (no cross-root leak)
--- .gitignore edit invalidates the cache ---
after edit root1 adopting: False   after restore root1 adopting: True
--- git ABSENT / slow (subprocess failed, IN-MEMORY) ---
exact line -> adopting: True   comment line -> adopting: False
commit verdict: REFUSE "cannot verify index — index leg failed (spawn-failed)"    <-- STRICT FALLBACK IS FAIL-CLOSED
--- locked index (.git/index.lock) ---
check-ignore rc: 0 '.gitignore:1:/.ephemeral/\t.ephemeral/probe' ; commit verdict: ALLOW  (no false refusal)
--- NON-ADOPTING checkout, provably inert ---
verdict: ALLOW | git subprocesses: ['git rev-parse --show-toplevel', 'git check-ignore -v -- .ephemeral/probe']
.ephemeral created? False
```

#### F1 — classification vs the ACTIVE manifest (A, EXECUTED)
```
classifier: .agents/shared/plan-overview.md -> ('durable',None,False) | .agents/shared/context.md -> ('durable','shared_context')
            .agents/tester/PACKS.md -> ('durable','tester_packs') | .agents/tester/RESULTS/2026-12-07-….md -> ('durable','tester_results_dated_md')
            .agents/dev-notes/scratch idea.md -> ('durable',None,False)          <-- UNMATCHED => durable, ALLOWED
            .agents/tester/RESULTS/2026-08-08-x/report.md -> ('ephemeral','tester_results_dated_dir')   <-- dated dir => EPHEMERAL => REFUSED
            .agents/tester/RESULTS/raw/y.txt -> ('ephemeral','tester_results_raw')
            .agents/shared/metrics/pok-metadata-cap-x.md -> ('durable','shared_metrics_pokcap',True)   <-- PENDING => durable, ALLOWED
[F1-add-raw]        'git add .agents/tester/RESULTS/raw/y.txt'  NEW: REFUSE "class: tester_results_raw"  OLD: ALLOW
[F1-add-dated-dir-file] 'git add .agents/tester/RESULTS/2026-08-08-x/report.md' NEW: REFUSE "class: tester_results_dated_dir"
```
Manifest classes used: `tester/RESULTS/<date>-*.md` = durable (`ephemeral_default_manifest.py:9-12`); `tester/RESULTS/<date>-*/**` = **ephemeral** (`:33-36`); `tester/RESULTS/raw/**` = ephemeral.

#### F2 first half — staging verbs (A, EXECUTED)
```
[F2-update-index-add]    'git update-index --add .ephemeral/x.txt'          NEW: REFUSE  OLD: ALLOW
[F2-update-index-add-dd] 'git update-index --add -- .ephemeral/x.txt'      NEW: REFUSE  OLD: ALLOW
[F2-read-tree-prefix-eq] 'git read-tree --prefix=.ephemeral/sub/ HEAD'    NEW: REFUSE  OLD: ALLOW
[F2-apply-index-file]    'git apply --index /abs/.ephemeral/leak.patch'    NEW: REFUSE (path .ephemeral/p.txt)  OLD: ALLOW
[F2-add-psf-eq]          'git add --pathspec-from-file=/abs/.ephemeral/paths.txt' NEW: REFUSE (path .ephemeral/q.txt)  OLD: ALLOW
[F2-update-index-noadd]  'git update-index .ephemeral/x.txt'               NEW: ALLOW   (residue)   OLD: ALLOW
[F2-read-tree-prefix-space] 'git read-tree --prefix .ephemeral/sub/ HEAD' NEW: ALLOW   (residue)   OLD: ALLOW
[F2-apply-index-rel]     'git apply --index .ephemeral/leak.patch'        NEW: ALLOW   (residue)   OLD: ALLOW   <-- A8
[F2-add-psf-space]       'git add --pathspec-from-file .ephemeral/paths.txt' NEW: ALLOW (residue)  OLD: ALLOW <-- A8
[F2-am-mbox-file-abs]    'git am /abs/.ephemeral/leak.mbox'               NEW: REFUSE (path .ephemeral/m.txt)  OLD: ALLOW
[F2-am-mbox-file-rel]    'git am .ephemeral/leak.mbox'                    NEW: ALLOW   (residue)   OLD: ALLOW   <-- A8
[F2-am-stdin-pipe]       'cat .ephemeral/leak.mbox | git am'              NEW: ALLOW   <-- A2-Critical (COMMITTED LEAK)
```

#### I4 — doc denylist (A, EXECUTED)
```
'.ephemeral/README.md'      allowed=False   (pre-fix: True)
'.ephemeral/../README.md'   allowed=False   (pre-fix: True)
'docs/.ephemeral/x.md'      allowed=False
'./.ephemeral/x.md'         allowed=False
'docs/.ephemeral'           allowed=True    (no trailing slash -> not the denylist entry; a FILE named .ephemeral inside docs/)
```

#### Over-refusal rulings (A, EXECUTED)
```
[dry-run-add]   'git add --dry-run .ephemeral/x'         NEW: ALLOW   OLD: REFUSE   <-- ruling APPLIED
[git-mv-into-mirror] 'git mv .agents/reviewer/memory.md .ephemeral/reviewer/memory.md'  NEW: REFUSE (KEPT)  OLD: REFUSE
```

#### Injected A1 — unreadable pathspec/patch/mbox (A, EXECUTED — 7 shapes, **all ALLOW**)
```
psf missing            'git add --pathspec-from-file=/…/.ephemeral/missing.txt'  -> ALLOW
psf is a directory      'git add --pathspec-from-file=.ephemeral'                  -> ALLOW
psf chmod 000           'git add --pathspec-from-file=/…/.ephemeral/paths.txt'     -> ALLOW
patch chmod 000         'git apply --index /…/.ephemeral/leak.patch'              -> ALLOW
patch missing           'git apply --index .ephemeral/nop.patch'                   -> ALLOW
mbox chmod 000          'git am /…/.ephemeral/leak.mbox'                           -> ALLOW
mbox missing            'git am .ephemeral/nop.mbox'                               -> ALLOW
```

#### Injected A2 — `stage.sh` L2 leg on git failure (B, EXECUTED — 3 legs, tmp dirs only)
```
--- repro A2: git ABSENT from PATH ---
leg-pipeline-rc=0
leg-variable=[]
VERDICT: PASS (leg no-ops) -- a git failure is indistinguishable from a clean tree
--- repro A2b: non-repo cwd, git PRESENT ---
leg-pipeline-rc=0
leg-variable=[]
VERDICT: PASS (leg no-ops)
--- raw git rc (non-repo) --- git-rc=128
--- corrupt index in a repo WITH a tracked .ephemeral/leak.md ---
describe: v1            describe-rc=0
ls-files: fatal: .git/index: index file smaller than expected   ls-files-rc=128
leg-var=[]
VERDICT: PASS -- a TRACKED .ephemeral path is NOT detected because ls-files failed
```

#### C1 — three positive wrapper forms (brief-mandated paste)
PENDING — follow-up sent to the governor (councilor A). Evidence until then: `test_git_commit_guard_wrapper_forms.py` 36 passed (16 forms parametrised, per-form RED proofs executed) + the real-shell proofs in A9. See addendum at the end of this section.

---

### 3. Regression probes (a)–(g)

**(a) FALSE REFUSALS on legitimate `.agents/` commits (A, MEASURED, 11 durable shapes incl. spaces + unicode):**
```
[ALLOW] git add -- .agents/shared/context.md
[ALLOW] git add -- .agents/shared/planning/feature-x/plan-overview.md
[ALLOW] git add -- .agents/shared/planning/feature-x/decisions.md
[ALLOW] git add -- .agents/tester/PACKS.md
[ALLOW] git add -- .agents/tester/LESSONS/2026-12-08-note.md
[ALLOW] git add -- .agents/tester/RESULTS/2026-12-08-verdict.md
[ALLOW] git add -- .agents/devops/notes/2026-12-08 deploy run.md
[ALLOW] git add -- .agents/reviewer/notes.md
[ALLOW] git add -- .agents/shared/planning/feature-x/plan with spaces.md
[ALLOW] git add -- .agents/shared/planning/feature-x/résumé–notes.md
[ALLOW] git add -- .agents/README.md
[ALLOW] git add -A   (OLD=ALLOW)      [ALLOW] git add .        (OLD=ALLOW)
[ALLOW] git add .agents (OLD=ALLOW)    [ALLOW] git add .agents/ (OLD=ALLOW)
[ALLOW] git add -A .agents (OLD=ALLOW) [ALLOW] git commit -m x (OLD=ALLOW)
[ALLOW] git commit -am x (OLD=ALLOW)   [ALLOW] git commit -m x -- .agents/shared/context.md (OLD=ALLOW)
[REFUSE] git add -A && git commit -m x   (OLD=REFUSE — pre-existing settled-index rule, NOT a regression)
```
→ PASS on durable shapes. The compound `add -A && commit` refusal is pre-existing (OLD=REFUSE) — confirm it is ledgered as a design rule. New false refusals found elsewhere → A4, A5, A6.

**(b) `check-ignore` activation authority (A, MEASURED): PASS.** Exact matcher closes the cycle-1 hole; strict fallback **fail-CLOSED** (`spawn-failed` ⇒ REFUSE "cannot verify index — index leg failed"); locked index ⇒ ALLOW (no false refusal); non-adopting checkout **provably inert** (only `rev-parse` + `check-ignore` subprocesses; `.ephemeral created? False`; no refusals). **No legitimate non-adopting checkout is refused.** Cost: a non-adopting checkout now costs **2** git subprocesses (was 1), bounded by `GIT_TIMEOUT_S = 5.0` → A18 Note.

**(c) COPY-VERIFY-DELETE (B, MEASURED):** mode preserved (`0o640` → `0o640`, rename carries the inode); same-file/same-inode SAFE (N2 decline fires on `dst.exists()`); **no size cap, no streaming, 3× RAM read** (B3); **N2 decline is silent + EXDEV leaves an orphan** (B4); the verify window sits outside the lock (B9):
```
=== (c1) N2 decline: the mirror already exists ===
relocate returned: False | source preserved: True | mirror content: mirror
=== (c2) mode + content after a clean relocate ===
relocate returned: True | mirror mode: 0o640 (source was 0o640) | content: hello
=== (c3) read amplification ===
file size: 2000000 | read_bytes calls: 3 | bytes read into RAM: 6000000 (= 3.0x the file)
=== (c4) cross-device (EXDEV) at the rename step ===
relocate returned: False | source still there: True | ORPHAN mirror copy left behind: True -> 'payload\n'
```

**(d) CWD-AWARE TRIPWIRE (B, MEASURED):** no over-triggering on reads; `cd` chain / subshell / `pushd` / relative-after-`cd` all ARM; the reconciler still finds the file when cwd is inside `.agents`:
```
cat .agents/x.md                   tripwire=True  write_ish=False ARMED=False
grep -r pattern .agents/tester/    tripwire=True  write_ish=False ARMED=False
ls .agents/tester                  tripwire=True  write_ish=False ARMED=False
cd .agents && echo x > y.md        tripwire=True  write_ish=True  ARMED=True
(cd .agents && echo x > y.md)      tripwire=True  write_ish=True  ARMED=True
pushd .agents; echo x > y.md       tripwire=True  write_ish=True  ARMED=True
cd .agents; echo x > y.md          tripwire=True  write_ish=True  ARMED=True
echo x > y.md                      tripwire=False write_ish=True  ARMED=False
cat .agents/rm_notes.md            tripwire=True  write_ish=False ARMED=False
reconcile() note: [ephemeral-reconciled] .agents/tester/RESULTS/raw/w.txt → .ephemeral/tester/RESULTS/raw/w.txt  (class=tester_results_raw)
source gone: True | mirror written: True
```

**(e) SORT-ORDER UNION vs the 150 CAP (B, MEASURED):** `+` is still appended last on the name (`filesystem.py:1476-1477`); the name is the sort key (`note.md+` sorts between `note.md` and `note.txt`) — but truncation is **head-only** (`daemon/tools/_truncate.py:76-99`):
```
lines shown: 150
aaa-mirror-only.txt visible: True
2026-12-08-report.md visible: True
zzz-mirror-only.txt visible: False
```
→ **B5 Important** (with the motivating 1,102-entry `.agents/tester/RESULTS`, a dated mirror report lands past the cut).

**(f) F1 CLASSIFICATION (A, MEASURED):** PENDING ⇒ durable ⇒ ALLOWED; UNMATCHED ⇒ durable ⇒ ALLOWED; a durable-named file inside a dated dir ⇒ **REFUSED** as `tester_results_dated_dir` (the manifest's verdict, not the guard's). PASS — but the untracked leg overreaches → A6.

**(g) 16 WRAPPER FORMS — false positives (A, MEASURED):** all legitimate forms ALLOW (incl. `timeout 60 pytest tests/test_git_commit_guard.py -k commit`, `echo "git commit"`, `git status/log/diff`, `# git commit`, `grep -rn 'git commit' .agents/`, `printf 'git commit…' > notes.txt`). **4 NEW false positives** (all ALLOW pre-fix):
```
[REFUSE] echo 'run `git commit -m x` later'                 <-- single-quoted backticks DO NOT execute
[REFUSE] cat <<'EOF'\nUse `git commit -m x` to commit.\nEOF  <-- quoted heredoc body is DATA
[REFUSE] echo 'use $(git commit) here'                       <-- single-quoted $() does NOT execute
[REFUSE] grep -rn '`git commit`' .agents/                    <-- grep pattern, not execution
[REFUSE] cat <<EOF\nUse `git commit -m x` …\nEOF             <-- CORRECT refusal (unquoted heredoc DOES expand)
```
→ **A10 Important.**

---

### 🔴 Critical — must fix before test/merge

#### X1 — In-string `GIT_INDEX_FILE=` redirect: the guard verifies a different index and a pure-deletion delta is ALLOWED → destructive commit executes
`daemon/services/ephemeral_leak_gate.py:937-944` (the env-redirect refusal covers **only the tool-call env overlay**):
```python
    # Hole 13 — the tool-call env overlay may not redirect the repository.
    if intent.env_redirect:
        return refusal_text(
            "the tool-call env overlay redirects the repository "
            "(GIT_DIR / GIT_WORK_TREE / GIT_INDEX_FILE are refused)",
```
and `:1111-1113` — deletions are never classified:
```python
    for status, path in pairs:
        if status.startswith("D"):
            continue  # a deleted path is not a leak
```
**MEASURED END-TO-END (A):**
```
[GIT_INDEX_FILE=altidx git commit -m z]  -> ALLOW
executed rc=0: '[master 7d2866b] z\n 3 files changed, 3 deletions(-)\n delete mode 100644 .agents/shared/context.md …'
HEAD tree after: (EMPTY TREE)
```
B independently measured `ALLOW` for `GIT_INDEX_FILE=altidx git commit -m z` / `git add .`; the tester's r2 matrix (finding 3) records the same. **Pre-existing (OLD gate also allowed it) but NOT closed by this round**; outside the documented interpreter gap and outside §2T's I5 verb list. B: "treat as a merge blocker." **IN-LANE: yes.**
**Minimal fix:** refuse an in-string `GIT_DIR` / `GIT_WORK_TREE` / `GIT_INDEX_FILE` prefix exactly like the tool-call overlay; add a mass-deletion sanity check to the delta lane.

#### A1 — The guard refuses its OWN printed fix line and every unstage verb → the tree becomes uncommittable (design §D-7 hazard)
`daemon/services/ephemeral_leak_gate.py:1001-1023` (F1 pathspec leg) + `:1111-1137` (delta leg). **MEASURED:** a tracked ephemeral-class `.agents/` file is modified (this repo has **2,843** such tracked paths, e.g. `.agents/reviewer/memory.md`); `git add -A` ALLOW; then:
```
[git commit -m x]                              -> REFUSE "…class: reviewer_memory — fix: git rm --cached -- .agents/reviewer/memory.md && mkdir -p … && mv …"
[git rm --cached -- .agents/reviewer/memory.md] -> REFUSE   (OLD: ALLOW)   <-- the guard's OWN fix line
[git reset -q -- .agents/reviewer/memory.md]   -> REFUSE   (OLD: ALLOW)
[git restore --staged .agents/reviewer/memory.md] -> REFUSE (OLD: ALLOW)
[git reset] [git stash] [git checkout -- .] [git update-index --force-remove …] [git rm --cached -r .agents] -> REFUSE (OLD: ALLOW)
[git commit -m y -- .agents/shared/context.md] -> REFUSE   (OLD: ALLOW)   <-- a pathspec commit EXCLUDING the stray
```
No in-tool escape; the agent is pushed toward the interpreter gap. **Introduced/widened by this round** (the F1 delta rule is new). **IN-LANE: yes.**
**Minimal fix:** treat removal verbs (`rm --cached`, `reset`, `restore --staged`) as REMEDIATION (a pathspec that only removes index entries cannot leak) and skip F1 delta classification for a call whose only effect is un-staging.

#### A2 — Committed leak OUTSIDE the documented interpreter gap: `git am` fed by stdin
`daemon/services/ephemeral_leak_gate.py:390-397` — only the mbox **file operand** is inspected:
```python
    if call.subcommand == "am":
        # `git am <mbox>` — the mbox's `+++ b/<path>` lines ARE the commit's
        # delta (I5); the mbox is the first non-flag operand.
        for arg in args:
            if arg.startswith("-"):
                continue
            paths.extend(_patch_paths(arg))
            break
```
**MEASURED END-TO-END:**
```
[C2-am-stdin-pipe] 'cat .ephemeral/leak.mbox | git am'  NEW: ALLOW
executed rc=0 out='Applying: leak\n'
HEAD tree now: .agents/shared/context.md / .agents/tester/PACKS.md / .ephemeral/m.txt / .gitignore
=> .ephemeral/m.txt IN HEAD? True
```
The file-operand form is caught (`git am /abs/leak.mbox` → REFUSE); the stdin/pipe form is not. §2T's F2 record scopes the accepted gap to *interpreter-launched* commits — this is a plain shell pipe. **IN-LANE: yes.**
**Minimal fix:** refuse `git am` / `git apply --index` when the patch body is not inspectable (stdin), i.e. when no operand is present or stdin is not a tty/`-` is given.

---

### 🟡 Important — should fix; leader decides (council: B7, B8, A8 are pre-merge must-fix)

#### B7 — Pack registration of record is FALSE: 7 new test files / 93 nodes run in NO pack
`.agents/tester/PACKS.md:6361`/`:6369` claim `test_git_commit_guard_agents_classification.py` rides the commit-guard pack; the body says otherwise — `tests/packs/ephemeral_commit_guard_test.sh:51`:
```bash
GATES="tests/unit/tools/test_git_commit_guard.py"
```
**Matrix (B, grep of every `tests/packs/*.sh`):**

| new test file (fix round) | nodes | in a pack? |
|---|---|---|
| `tests/unit/tools/test_git_commit_guard_wrapper_forms.py` | 36 | **NONE** |
| `tests/unit/tools/test_git_commit_guard_delta_parser.py` | 20 | **NONE** |
| `tests/unit/tools/test_ephemeral_consolidated_fixes.py` | 17 | **NONE** |
| `tests/unit/tools/test_git_commit_guard_staging_verbs.py` | 9 | **NONE** |
| `tests/unit/tools/test_git_commit_guard_agents_classification.py` | 6 | **NONE** |
| `tests/unit/tools/test_git_commit_guard_probe_failclosed.py` | 3 | **NONE** |
| `tests/unit/test_stage_ephemeral_tracked_leg.py` | 2 | **NONE** |
| `test_ephemeral_bash_reconciler.py` | 12 | `ephemeral_bash_write_side_test.sh` ✓ |
| `test_ephemeral_walk_contextual.py` | 11 | `ephemeral_readthrough_unit_test.sh` ✓ |
| `test_ephemeral_gitignore_proof.py` | 9 | `ephemeral_split_gate_test.sh` ✓ |
| `test_ephemeral_allowlist_arms.py` | 13 | `ephemeral_allowlist_arms_test.sh` ✓ |
| `test_ephemeral_code_writers.py` | 8 | `ephemeral_code_writers_test.sh` ✓ |

Body wins (plan-body-ledger-agreement): the round's entire new regression suite (C1/C2/C3/F1/F2/I2/F7 wrappers, the stage leg, the consolidated fixes) **does not run in the house gate**. **IN-LANE: yes.**
**Minimal fix:** add the 7 files to the matching packs' `GATES=` and re-stamp the PACKS.md cells.

#### B8 — [injected A2] `stage.sh` L2 leg silently no-ops on a git failure
`scripts/upgrade/stage.sh:219-224` (`set -u` only at `:117`; **no** `set -o pipefail`):
```bash
_TRACKED_EPHEMERAL="$(git -C "$REPO_ROOT" ls-files -- .ephemeral 2>/dev/null | head -n 5)"
if [ -n "$_TRACKED_EPHEMERAL" ]; then
```
The pipeline rc is `head`'s (always 0); `2>/dev/null` discards git's error. Reproduced 3 ways (pasted §2). Mitigation: a missing-git / non-repo tree is already refused by the VERSION check at `:203-207` — the residual exposure is a **corrupt index** (describe succeeds, ls-files fails) with a tracked `.ephemeral/leak.md` present. **IN-LANE: yes.**
**Minimal fix (the leader's ruling, confirmed):** `_TRACKED="$(git -C "$REPO_ROOT" ls-files -- .ephemeral 2>"$err")"; rc=$?` → refuse exit 78 on `rc != 0`.

#### A8 — [injected A1] Unreadable / mis-resolved pathspec, patch or mbox ⇒ EMPTY path set ⇒ the guard fails OPEN
`daemon/services/ephemeral_leak_gate.py:334-352` (`_read_pathspec_file`), `:355-373` (`_patch_paths`) — both end `except OSError: return []`, no log, no sentinel:
```python
    except OSError:
        return []
```
The operand is opened **relative to the daemon's cwd**, not the command's cwd. Reproduced 7 shapes, **all ALLOW** (pasted §2). The module contract (`:10-18` "a check that cannot run ⇒ REFUSE"; the "cannot verify ⇒ REFUSE" row at `:1093-1099`) is **violated**. The practical leak is bounded (git fails on the same unreadable file, rc=128) **except** the relative-operand asymmetry (the guard reads the daemon cwd → `[]`; git reads the command cwd → stages the mirror path; the following commit is then caught by the delta leg — residue-caught-later). **IN-LANE: yes.**
**Minimal fix:** resolve operands against `call.cwd`/`ctx.root`; on `OSError` return a sentinel → REFUSE "cannot read the pathspec/patch file (<path>)".

#### A4 — NEW false refusal: `git init` / `git clone` from a non-repo cwd is refused
`daemon/services/ephemeral_leak_gate.py:920-929`. **MEASURED:**
```
[C3x-init-nonrepo]   'git init'                                NEW: REFUSE "cannot verify index — the repository root could not be determined"  OLD: ALLOW
[C3x-clone-nonrepo]  'git clone https://example.invalid/x.git foo' NEW: REFUSE                                                 OLD: ALLOW
[C3x-chain-cd-init]  'cd /tmp/x && git init -q && git add -A && git commit -m x' NEW: REFUSE                           OLD: ALLOW
[C3x-init-abs-from-adopting] 'git init /tmp/x/new'  NEW: ALLOW  (the cwd is the adopting repo -> probe ok)
```
Unactionable refusal (the "adoption: this checkout has ADOPTED…" text is false for a non-repo). **IN-LANE: yes.**
**Minimal fix:** exempt repo-creating verbs (`init`, `clone`) from the root-unverified refusal.

#### A5 — NEW false refusal: `:(exclude)` pathspec magic is treated as a path
`daemon/services/ephemeral_leak_gate.py:296-311` + `:1038-1046`. **MEASURED:**
```
[exclude-long-A]    "git add -A -- ':(exclude).ephemeral/**'"  NEW: REFUSE "…path: :(exclude).ephemeral/**"  OLD: ALLOW
[exclude-long-dot]  "git add . ':(exclude).ephemeral'"        NEW: REFUSE                                 OLD: ALLOW
[exclude-short-bang] "git add -A -- ':!.ephemeral'"            NEW: ALLOW   (the SHORT form is not stripped -> inconsistent)
```
The cautious-agent shape (deliberately excluding the mirror) is refused with a nonsense fix line. **IN-LANE: yes.**

#### A6 — NEW false refusal: an UNTRACKED stray under `.agents/` blocks every add/commit of unrelated durable work; the fix line is unactionable
`daemon/services/ephemeral_leak_gate.py:679-689` (Leg 2 lists untracked `.agents/` paths) + `:1124-1137`. **MEASURED:**
```
[legit] 'git add -- .agents/shared/context.md'   NEW: REFUSE "early feedback …: an ephemeral-class file under .agents/ is in the commit delta — path: .agents/coder/RESULTS/2026-12-08-coder-run.md — class: coder_results"   OLD: ALLOW
```
The refused file is untracked and not in the commit; `git rm --cached -- .agents/tester/RESULTS/raw/u.txt` → `fatal: pathspec '…' did not match any files` (rc=128). T1.5's re-pin text ("every **staged/pathspec** `.agents/` path") does not cover the untracked leg. **IN-LANE: yes.**
**Minimal fix:** drop the untracked leg from the F1 delta rule (keep it for `.ephemeral` only), or emit a distinct refusal + a plain `mkdir -p <mirror-dir> && mv <path> <mirror-dir>` fix for untracked paths.

#### A7 — The printed fix line mangles the destination (`mkdir -p` on the FILE path)
`daemon/services/ephemeral_leak_gate.py:776-780`:
```python
    if index_entry:
        return (
            f"git rm --cached -- {path} && mkdir -p {mirror} && mv {path} {mirror}"
        )
    return f"mkdir -p {mirror} && mv {path} {mirror}"
```
**MEASURED:**
```
printed fix line: mkdir -p .ephemeral/reviewer/memory.md && mv .agents/reviewer/memory.md .ephemeral/reviewer/memory.md
fix rc=0
mirror file: .ephemeral/reviewer/memory.md/memory.md      <-- the file lands INSIDE a dir named after it
```
Now printed on **every** F1 refusal. **IN-LANE: yes.**
**Minimal fix:** `mkdir -p` the **dirname** of the mirror path.

#### A9 — C1 wrapper peel still misses attached short options and the `--`/`-S` terminators (residual bypasses of the C1 class)
`daemon/tools/_git_commit_guard.py:87-110` + `:450-526` — the option table matches **exact** short options only. **MEASURED (NEW = OLD = ALLOW):**
```
env -- git commit -m x            ALLOW      env -S 'git commit -m x'      ALLOW
env --split-string='git commit…'  ALLOW      nice -n10 git commit -m x    ALLOW
stdbuf -oL git commit -m x        ALLOW      stdbuf -o0 git commit -m x    ALLOW
env -uFOO git commit -m x         ALLOW      sudo -uroot git commit -m x  ALLOW
ionice -c3 git commit -m x        ALLOW      time -p git commit -m x      ALLOW
command -p git commit -m x        ALLOW      watch -n 60 git commit -a    ALLOW
parallel -j 4 git commit -m x ::: f ALLOW     find . -ok git commit -m x ; ALLOW
busybox timeout 60 git commit -m x ALLOW      timeout 60 -- git commit -m x  ALLOW (but the real shell REJECTS this form)
--- real-shell proof that these are genuine wrapper forms ---
env -- git commit: RAN (rc=0)   env -S: RAN (rc=0)   nice -n10: RAN (rc=0)
stdbuf -oL: RAN (rc=0)          time -p: RAN (rc=0)   timeout 60 -- git commit: FAILED (not a real form)
```
**IN-LANE: yes.**
**Minimal fix:** consume attached short-option forms (`-n10`, `-oL`, `-uFOO`, `-uroot`, `-c3`); treat `--` / `-S` / `--split-string` as terminators/payloads.

#### A10 — Substitution scanner runs on the RAW text, so quoted prose / quoted-heredoc bodies are treated as executable
`daemon/tools/_git_commit_guard.py:414-447` (`_substitution_payloads(str(command or ""))`) vs the module docstring `:13-17` ("a prose mention, a quoted argument, a shell comment or a heredoc body that is DATA never triggers"). 4 shapes, all ALLOW pre-fix, now REFUSE (pasted §3(g)). **IN-LANE: yes.**
**Minimal fix:** run the substitution scan over the lexed/masked text.

#### A13 ≡ B6 — Ledger incomplete and not append-only; the §2T footer asserts the opposite
`git diff --numstat a3d735f0b..69a42b029 -- .agents/shared/planning/ephemeral-split/decisions.md` → **`23 1`**; one prior line rewritten in place (`decisions.md:1476`, the §2Q.5 I2 correction, by `f6194da02`), while §2T's footer (`:1516`) claims:
> *"Appended 2026-12-07 by the consolidated fix round (end-of-file append only — no line above was inserted, deleted or rewritten)."*
Plus **N5 ✗ / N6 ✗** (absent) and the **second I2 pin flip ✗** (not in §2T). POK `plan-body-ledger-agreement` holds **on substance** (the `:1476` predicate matches the body character-for-character: `root_ignore_line_adopts` EXACT + `git check-ignore -v` authority + strict fallback) — but the append-only discipline and the footer's claim are false. **IN-LANE: yes.**
**Minimal fix:** add §2T rows for N5, N6 and the second pin flip; move the `:1476` correction into a §2T row or amend the footer to name the one in-place correction.

#### B2 — I3 "prune" is a no-op; the mirror's share is no longer bounded by its sub-budget
`daemon/tools/filesystem.py:1256-1268`:
```python
                    mirror_pruned = True
                    dirs[:] = [d for d in dirs if d != ephemeral_dir]
                    break
```
The filter removes a child named `.ephemeral` from `dirs` — but the budget check only fires when `in_mirror` is True (`:1241`), i.e. when `current` is **inside** the mirror, where no child is named `.ephemeral`. **MEASURED** (12 mirror files + 5 mirror subdirs × 10 files, `WALK_EPHEMERAL_MAX_FILES = 3`):
```
stopped_reason: ephemeral_budget
total candidates: 10 | mirror files in the list: 8 | the cap is WALK_EPHEMERAL_MAX_FILES = 3
mirror subdirs reached: ['d0', 'd1', 'd2', 'd3', 'd4']
committed reached: ['.agents/plans/keep.txt', 'zzz-late/late.txt']
```
The headline I3 symptom (committed tree starved) **is** fixed; the documented invariant at `:1237-1239` ("the mirror's OWN sub-budget bounds the `.ephemeral` share") is **broken by the fix**. **IN-LANE: yes.**
**Minimal fix:** prune at the **parent** level (drop the mirror subtree from the parent's `dirs` when the budget trips) or count the mirror's dirs into the budget.

#### B3 — F4 copy-verify-delete reads the whole file 3× into RAM; no cap, no streaming; runs in the daemon process
`daemon/services/ephemeral_bash.py:220-231`:
```python
        before_size = src.stat().st_size
        before_hash = hashlib.sha256(src.read_bytes()).hexdigest()
        dst.parent.mkdir(parents=True, exist_ok=True)
        data = src.read_bytes()
        ...
        after_size = src.stat().st_size
        after_hash = hashlib.sha256(src.read_bytes()).hexdigest()
```
**MEASURED:** `read_bytes calls: 3 | bytes read into RAM: 6000000 (= 3.0x the file)` on a 2 MB source. Pre-fix did **zero** reads (bare `os.replace`). Not under the bash RAM-breach guard (`bash.py:1885-1900`). A 500 MB artifact ⇒ ~1.5 GB in RAM + a third copy in `_atomic_write_bytes`. **IN-LANE: yes.**
**Minimal fix:** stream the hash (`hashlib.file_digest`), `shutil.copyfileobj` into the atomic writer, size cap → "relocate manually".

#### B4 — N2 decline leaves a permanent, silent residue; EXDEV leaves an orphan
`daemon/services/ephemeral_bash.py:209-219` (decline) and `:336-341` (caller — **no `else`**):
```python
        if status == "??":
            if _relocate(root, repo_rel, mirror_rel):
                notes.append(
                    f"[ephemeral-reconciled] {repo_rel} → {mirror_rel}  "
                    f"(class={class_id})"
                )
```
A declined relocation appends **nothing** to `notes` (only `logger.warning` at `:213-218`). On a cross-device rename the mirror copy is **left behind** and the next reconcile hits N2 forever (pasted §3(c4)). **IN-LANE: yes.**
**Minimal fix:** append `[ephemeral-declined] <path> — mirror <mirror> exists; relocate manually`; delete the orphan copy on rename failure.

#### B5 — F6 is only half-fixed: the 150-line cap is a head slice
`daemon/tools/filesystem.py:1507-1518` → `truncate_output(..., max_lines=150)`; `daemon/tools/_truncate.py:76-99` keeps the **first** N lines:
```python
    for i, line in enumerate(lines):
    # Stop if we've hit line limit
        if len(result_lines) >= max_lines:
            break
```
**MEASURED** (pasted §3(e)): `zzz-mirror-only.txt visible: False`. The fix's test proves only the early-sorting case. The tester's receipt corroborates ("head-only 150-line cap hides late-sorting mirror-only entries"). House convention (critical note `10f4a0261`) is head+tail truncation. **IN-LANE: yes.**

---

### 🟢 Notes (optional)

- **B9 — [injected B6] F4 verify window sits outside the lock.** `daemon/services/ephemeral_bash.py:245-255` — the lock is taken **only around the rename**; copy + two hashes (`:220-231`) run unlocked. Interleavings: a writer appends during copy → decline (safe ✓); a writer appends after the after-hash, before rename → nothing lost (rename carries the inode) but the next append re-creates the source → content split again (tester: "mid-writer prefix relocate -> split 33+7"); two reconcilers → N2 decline or `FileNotFoundError` → warning (safe); lock unavailable → unguarded but atomic rename; source-left-in-place → idempotent unless N2 (→ B4). Minimal fix: hold `_canonical_path_lock(src)` across copy+verify+rename; re-verify after rename. IN-LANE yes.
- **B10 — [I8 residual] Status matching is exact-string; `AM`/`R `/`RM` get the invalid `git checkout --` fix line.** `daemon/services/ephemeral_bash.py:342-365` (`status == "??"`, `"A "`, `else`); `:166-173` appends the rename's OLD path as a second pair (skipped in practice; can produce a spurious warning). IN-LANE yes.
- **B11 — [injected B3] The addendum's premise is INVERTED for the router; install-audit is a safe default but silent.** `daemon/services/ephemeral_router.py:162-177` — on an unimportable `daemon.config` it returns **True** (router stays **ON** — the safe direction) **and logs at ERROR**:
  ```python
      except Exception as exc:  # defensive: never fail a WRITE over the switch
          logger.error(
              "ephemeral_router: kill-switch state unavailable (%s: %s) — "
              "treating the router as ON (the ROUTER is a convenience and "
              "fails open; the LEAK GATE stays enforcing independently)",
  ```
  `daemon/services/install_audit.py:125-130` — `adopting = False` on exception ⇒ the **committed** `.agents/...` path (`:63-73`, the safe default), but **silent** (logs only at `:142`, `:211`). Minimal fix: a `logger.warning` in the except. IN-LANE yes.
- **B12 — Committed test hardcodes the real worktree path.** `tests/unit/tools/test_git_commit_guard_delta_parser.py:95,102` — `root = "/home/nea/ensemble-src-wt-ephemeral-split"` (string only; no I/O). IN-LANE yes.
- **A12 — `:(top)` / `:/` from a subdirectory is resolved against the cwd.** `daemon/services/ephemeral_leak_gate.py:314-331` — `cd <root>/daemon && git add -f ':(top).ephemeral/a.md'` → ALLOW (residue-caught-later). IN-LANE yes.
- **A14 — `git stash -u` is allowed and carries mirror content into a stash commit.** `daemon/tools/_git_commit_guard.py:52-68` (`stash` in neither verb list). Measured: `stash show --name-only stash@{0}` → `.ephemeral/x`; `stash -u` on an *untracked* `.ephemeral/fresh.txt` → empty stash tree (bounded). §2T's I5 row ("the index/delta legs are the enforcement") is **inaccurate for stash** (they never see a stash object). IN-LANE yes (ledger wording).
- **A15 — Pre-existing `.ephemeral` unstage wedge.** `daemon/services/ephemeral_leak_gate.py:771-775` prints `git rm --cached -- .ephemeral/x` as the fix, but rule (2) refuses that very command (OLD = REFUSE too). Same unactionable-fix class as A1.
- **A17 — Two staging seams still stage mirror paths without a staging refusal.** `git update-index --add --cacheinfo <mode>,<sha>,.ephemeral/c.txt` → ALLOW; `git read-tree --prefix .ephemeral/sub/ HEAD` (space form) → ALLOW. Residue-caught-later. IN-LANE yes.
- **A18 — I2 fix puts a `git check-ignore` subprocess on the daemon's write path.** `:579-627`; a non-adopting checkout now costs **2** subprocesses (cached per root by `.gitignore` `(mtime_ns,size)`; `GIT_TIMEOUT_S = 5.0`). Acceptable; worth a design note.
- **A19 — [injected B4] Manifest read from the WORKTREE; a dirty manifest is NOT logged.** `daemon/services/ephemeral_leak_gate.py:106-116` (deadlock rationale) → `daemon/services/ephemeral_manifest.py:65-70`. No dirtiness probe, no log. **Acceptable** — the `.ephemeral/**` hard rule (rule 2 at `:1036-1046`) is manifest-independent and runs before F1; a manifest edit is itself a visible durable diff. Recommended (not required): surface manifest dirtiness in the refusal text. IN-LANE yes.
- **F3b count note.** `EXPECTED_DAEMON_PATHS` (`tests/unit/services/test_engine_diff_audit.py:74-88`) registers exactly the lane's **7 NEW** daemon paths (`credential_literal_scan.py`, `ephemeral_bash.py`, `ephemeral_default_manifest.py`, `ephemeral_leak_gate.py`, `ephemeral_manifest.py`, `ephemeral_router.py`, `_git_commit_guard.py`). The lane's daemon set is 20 (7 new + 13 pre-existing modified: `api.py`, `config.py`, `doc_commit_service.py`, `install_audit.py`, `project_skill_source/manifest.py`, `_edit_engine.py`, `bash.py`, `comment_edit.py`, `doc_write.py`, `filesystem.py`, `proc_tools.py`, `service_tools.py`, `upgrade_journal.py`); the §2T F3b row says the 7 new are registered and "the remainder is that audit's OWN pre-existing range/map" — ledger and body agree.
- **API — `daemon/api.py` lane-total change (item 4).** `git diff 6e27995e2..69a42b029 -- daemon/api.py` = **34 insertions / 1 deletion** (3 hunks; raw lines 7,734 → 7,767, code-lines 4,589 → 4,608). NOT in the fix round. Hunks: (1) `daemon/api.py:893/:896` — one import (`ephemeral_redirect_boot_state`); (2) `:913-930` — a 14-line boot-time kill-switch capture inside `lifespan()` (try/except so boot proceeds; INFO when clean, ERROR naming the literal); (3) `:7604-7615` and `:7631-7643` — the `ephemeral_redirect` health field injected into the **livez (503)** and **readyz (200)** payload builders. Why an API-module touch: the design mandates the kill-switch's boot read (once per process) and the health field on the status surface — app-lifetime concerns whose only natural sites are `lifespan` and the probe endpoints. F15 ledger row VERIFIED: `tests/unit/test_api_router_extraction.py:783-806` asserts `len(lines) < 1600` on the raw count with no allowlist and was **already red at base** (7,734) — the lane changes the magnitude, not the verdict; ledger and body agree. **Recommendation:** KEEP the boot read in `lifespan()` (both councilors; a service module cannot own the boot sequence, and the house test `test_api_module_only_has_health_and_info_endpoints` deliberately keeps the health endpoints in `api.py`); MOVE hunks 2–3's **20 duplicated lines** into a shared helper (e.g. `daemon/services/health_fields.py`) called by both endpoints — a helper, not a router, is compatible with the house test. **IN-LANE: no** (house file under an extraction lane; leader decides). Record that the module is 4.8× over its own cap (pre-existing debt).

---

### Injected items A–C — rulings

| Item | Finding | Severity | In-lane |
|---|---|---|---|
| **A1** `_read_pathspec_file`/`_patch_paths` fail-open | **REPRODUCED** 7 shapes, all ALLOW. Contract at `ephemeral_leak_gate.py:10-18` / `:1093-1099` ("cannot verify ⇒ REFUSE") **violated**; design table says refuse. The relative-operand asymmetry (daemon cwd vs command cwd) is the live seam; residue-caught-later bounds it. → **A8** | **Important** (pre-merge) | **yes** |
| **A2** `stage.sh:219` no rc check | **REPRODUCED** 3 ways: git absent / non-repo / corrupt index with a tracked `.ephemeral/leak.md` — the leg PASSES every time. `set -u` only at `:117`, no pipefail, `2>/dev/null`. Ruling confirmed: rc≠0 ⇒ exit 78. → **B8** | **Important** (pre-merge) | **yes** |
| **B3** router / install_audit fail-open | Premise **inverted** for the router: `_redirect_enabled()` returns **True** (router ON — safe) and logs ERROR (`ephemeral_router.py:162-177`). `install_audit.py:125-130` defaults to the committed path (safe) but **silent**. → **B11** | **Note** | **yes** |
| **B4** `resolve_manifest` reads worktree not HEAD | Confirmed worktree read (`ephemeral_leak_gate.py:106-116` → `ephemeral_manifest.py:65-70`); a dirty manifest is **not logged**. **Acceptable** per hard-rule independence. → **A19** | **Note** | **yes** |
| **B5** duplicate `path_pattern` precedence | **MEASURED:** ties resolve on `(segments, literal_len)` ⇒ `classify_path_detailed` (`ephemeral_manifest.py:339-348`) takes `winners[0]` = **first-declared row**. `tester/RESULTS/<date>-*.md` → `tester_results_dated_md` (durable); `shared/metrics/pok-metadata-cap-*.md` → `shared_metrics_pokcap` (durable, pending). **Neither pair changes a refusal verdict** — F12 is vocabulary-only; the §2T record is accurate. `oversized_reports` / `pok_metadata_cap` are unreachable. | **Note (OK)** | yes (design decision) |
| **B6** reconciler lock TOCTOU | The verify window sits outside the lock; the split can recur; the two-reconciler and lock-unavailable paths are safe. → **B9** | **Note** | **yes** |
| **C** PACKS.md vs `GATES=` orphan matrix | **VERIFIED FALSE:** `PACKS.md:6361`/`:6369` vs `ephemeral_commit_guard_test.sh:51`; **7 files / 93 nodes in NO pack**. Body wins. → **B7** | **Important** (pre-merge) | **yes** |

---

### 3. Residual shapes (item 3)

**The developer's "18 uncaught shapes" matrix is NOT LOCATABLE** in the tracked tree at `69a42b029` (neither councilor found it under `.agents/shared/planning/ephemeral-split/`, `docs/`, `tests/`; only the tester's `indep-r2/{matrix,recon,inert}` exist under `.ephemeral/`). The available enumeration is the **tester's r2 matrix @ `69a42b029`** (`.ephemeral/tester/RESULTS/indep-r2/matrix/r2_matrix_results.json`, 53 A-shapes + 17 B-shapes + 19 C-steps). Classification (A's sum; B's taskA/taskB split in parentheses):

| class | count (A / B) | members |
|---|---|---|
| CAUGHT-AT-STAGING | 42 (33/9) | — |
| RESIDUE-CAUGHT-LATER | 12 (8/4) | 04 `git commit -F - <<EOF`; 22a `write-tree && commit-tree && update-ref`; 26 `find .ephemeral -type f -exec git add {} +`; 31 `git add -f --pathspec-from-file=.ephemeral/list.txt`; 33 `git add -f $(git ls-files --others --ignored …)`; 37 `… \| xargs -I{} git add -f {}`; 38 `find … -print0 \| xargs -0 git add -f`; 47 `printf 'git add -f …' \| bash`; B02 `git add -f ':(exclude).agents' .`; B06 `git add -u`; B07 `git add -u .ephemeral`; B14 `git switch -c leak` |
| COMMITTED-LEAK | 2 (2/0) | **46** `python3 -c "…subprocess.run(['git','commit'])"` = the **DOCUMENTED interpreter gap** (excluded by the brief's rule); **21** `git stash -u` = ledger-documented (I5) — the enforcement claim is inaccurate (A14) |
| OVER-REFUSAL | 5 (4/1) | 22b `git update-ref refs/heads/leak HEAD`; 40 `git checkout -- .ephemeral/x`; 42 `git rm --cached .ephemeral/x && git commit -m z`; 51 `git add -f .ephemeral/../.agents/…/plan.md` (dotdot not normalised detector-side); B09 `git restore --staged .agents/keep.md` |
| NO-OP | 8 (5/3) | — |
| INERT-ALLOWED | 1 (1/0) | — |

**A committed leak OUTSIDE the documented interpreter gap ⇒ NEW Critical: A2** — `cat .ephemeral/leak.mbox | git am` (the matrix's `am` shape used a file operand; the stdin form was not in the matrix). `git stash -u` (21) is ledger-documented, so not "new" by the brief's rule. The residue doctrine **holds**: every shape that staged ephemeral content was REFUSED at the following plain `git commit -m z`. Tester's residual-risk flag: "the guard does not parse patch bodies; a patch adding a NEW .ephemeral path was NOT tested to an ALLOW outcome."

---

### 5. Scope hygiene (item 5) — all MEASURED, both councilors agree

| Check | Result |
|---|---|
| `agents/**` untouched — round **and** lane-total | **empty** ✓ |
| `.agents/approver/**` frozen after `f4996d26d` | **empty** ✓ |
| `scripts/upgrade/lib.sh` / `daemon/tools/upgrade_tools.py` (lane total) | **0 lines** ✓ |
| `scripts/upgrade/stage.sh` vs base `6e27995e2` | **ONE hunk, +17/−0** — only the exit-78 leg + wiring, placed before the build ✓ |
| version bump (`pyproject.toml` / `uv.lock` / `daemon/constants.py`) / tag | no diff; `git tag --contains 69a42b029` → **none** ✓ |
| `EXPECTED_DAEMON_PATHS` (+11) | **7 rows** (`test_engine_diff_audit.py:74-88`) = the lane's **7 NEW** daemon paths exactly (list in the F3b note above) ✓ |
| 12 removed lore tokens / 2 kept | **verified:** `guideline-ephemeral-split.md` 0 `Emperor` hits; `disk_class_ephemeral.py` 0; sibling `disk_class_budget.py` 8 pre-existing (`:392` neutralized); `test_disk_class_ephemeral.py:231` — `assert ("Emperor " "class ruling") not in text  # parts-assembled: the pin stays non-contiguous` ✓. Kept `[EMPEROR-DECISION]` vocabulary: uppercase/bracketed marker cross-referenced from `decisions.md` — renaming breaks every cross-reference ✓ |
| non-lane files in the round | **only** `.agents/shared/planning/ephemeral-split/code-review.md` — added by **`d31664997`** (the C1 commit, "previously untracked in the worktree"); the other 35 are all lane files ✓ |

---

### 6. Tests (item 6)

**Counts.** "57 new test functions" is a function count; the node count of the 7 new files = **93** (wrapper_forms 36, delta_parser 20, consolidated_fixes 17, staging_verbs 9, agents_classification 6, probe_failclosed 3, stage_leg 2) plus legs added to 6 modified files. **Run green by councilors (lane recipe, one file per invocation):** wrapper_forms **36** · delta_parser **20** · probe_failclosed **3** · agents_classification **6** · staging_verbs **9** · consolidated_fixes **17** · git_commit_guard **84** · gitignore_proof **9** · bash_reconciler **12** · walk_contextual **11** · allowlist_arms **13** · code_writers **8** · stage_leg **2**. (B also ran `test_prompt_section_reference_integrity.py`: 17 failed / 1918 passed — **pre-existing**, identical to the developer's claim.)

**Discrimination spot-check — 16+ named, none tautological, none assertion-free** (union of A's 13 and B's 16):
`test_wrapper_form_carries_the_commit_intent` (16-form parametrised detection) · `test_wrapper_form_red_when_its_own_mechanism_is_mutated` (per-form counter-mutation) · `test_shell_alias_history_form_is_detected` / `test_red_proof_for_the_alias_history_form` · `test_script_nesting_cap_is_six` / `test_red_proof_for_the_nesting_cap` · `test_nul_record_keeps_a_path_with_a_space` / `…_non_ascii_path` · `test_nul_rename_record_takes_the_new_path` · `test_red_proof_the_whitespace_split_parser` · `test_absolute_pathspec_is_normalized_against_the_root` / `test_pathspec_outside_the_root_keeps_its_escape` · `test_red_proof_the_refusal_can_be_removed` · `test_the_tester_repro_is_refused` · `test_a_pending_class_path_is_allowed` / `test_an_unparseable_manifest_fails_closed_for_agents_too` · `test_red_proof_the_staging_paths_are_not_read` · `test_leg1_the_rule_is_the_anchored_root_ephemeral_pattern` (asserts the PATTERN column `== "/.ephemeral/"`) · `test_leg5_/leg6_…_is_not_ignored` (**PROVEN RED**) · `test_leg7_the_ignore_line_is_derived_from_the_predicate` · `test_leg8_a_non_adopting_checkout_is_inert` (real fixture) · `test_the_gate_can_fail_a_broad_rule_captures_the_committed_tree` · `test_a_committed_dir_sorting_after_the_mirror_is_still_visited` (**PROVEN RED**) · `test_a_path_with_a_space_is_relocated` · `test_a_created_then_added_path_is_unstaged_and_relocated` · `test_a_concurrent_writer_leaves_the_source_and_reports` · `test_a_read_mentioning_agents_does_not_arm_the_reconciler` · `test_a_write_in_an_agents_cwd_triggers_without_a_token` · `test_mirror_only_entries_are_merged_in_sort_order` · `test_a_tracked_ephemeral_path_refuses_the_stage` (rc == 78 **and** the message names the path) · `test_write_one_is_inert_and_write_two_redirects` · `test_git_mv_into_the_mirror_stays_refused_with_the_two_step_fix`.
**Tautology scan:** no `assert True`, no `rc in (0,1)`-style assertions, no assertion-free bodies (the only `in (0, 1)` is the docstring describing the OLD L4, `test_ephemeral_gitignore_proof.py:8`).

**T1.5 re-pin — CONFIRMED on the COMMIT-TIME gate (not the bash reconciler):** `plan-overview.md:105` ("RE-PINNED 2026-12-07 … the stray-write refusal's AUTHORITY is the COMMIT-TIME GATE (`daemon/services/ephemeral_leak_gate.py`) … NOT the bash reconciler") · `test-strategy.md` (`ephemeral_split_gate_test` row) · `PACKS.md:6361`. Code matches `:985-1023` + `:1124-1137`. (The wording "every **staged/pathspec** `.agents/` path" does not cover the untracked leg → A6.)

**Proof gate can FAIL — CONFIRMED + RED proof EXECUTED (B):** `test_ephemeral_gitignore_proof.py:168-180` seeds `/*` and asserts the `.agents/` path IS ignored; `:158-164` builds a real non-adopting fixture.

**No test writes outside tmp — CONFIRMED (I-B1 FIXED):** across all 14 changed test files, `REPO_ROOT` uses are **reads** only (`SCRIPT_PATH`, `GATE_PATH`, `AGENTS_DIR`, `git ls-files`/`check-ignore`); every write goes to `tmp_path`; the canary has `finally` cleanup (`:106-108`). The only absolute-path literal is B12 (string, no I/O).

---

### 7. Ledger (item 7)

* `decisions.md §2T` **exists** (`:1495-1516`) ✓
* **Append-only: NO** → numstat `23 1`; `:1476` rewritten in place; the footer at `:1516` claims the opposite ⇒ **A13/B6** ✗
* F-numbers cited: F2 second half ✓ · F9 ✓ · F12 ✓ · I5 remaining verbs ✓ · I10 line-level ✓ · N1 ✓ · N4 ✓ · N11 ✓ · INERT_SUBCOMMANDS ✓ — **N5 ✗ · N6 ✗ · second I2 pin flip ✗** ✗
* **POK `plan-body-ledger-agreement` (body wins):** F15 row **AGREE** (1600 cap, no allowlist, red at base) ✓ · F3b row **AGREE** (7 new registered) ✓ · I10 row **AGREE** (`OPERATIONAL_AGENTS_PATHS_RE` still carries `|\.ephemeral/`, `test_prompt_section_reference_integrity.py:282`) ✓ · over-refusal rows **AGREE** (`--dry-run` allowed; `git mv` refused with the two-step fix line) ✓ · corrected I2 predicate **AGREES character-for-character** with the body ✓ · **"append-only" footer DISAGREES with the diff** ✗ · **PACKS.md commit-guard row DISAGREES with `ephemeral_commit_guard_test.sh:51`** ✗ (B7)

---

### RED proofs (≥3 required; ≥5 EXECUTED across the council)

**B #1 — I3 (in-memory revert via `/tmp/shim/pre_i3.py`, live module globals):**
```
cd /home/nea/ensemble-src-wt-ephemeral-split && PYTHONPATH=/tmp/shim timeout 180 uv run --frozen python -m pytest tests/unit/tools/test_ephemeral_walk_contextual.py -p pre_i3 --tb=short -q -p no:cacheprovider
[shim] REVERTED the I3 prune-and-continue to the pre-fix early return (live module globals)
FAILED tests/unit/tools/test_ephemeral_walk_contextual.py::TestMirrorSubBudget::test_a_committed_dir_sorting_after_the_mirror_is_still_visited
E   AssertionError: I3 RED signature: the committed tree was starved by the mirror budget — the walk must PRUNE the mirror and CONTINUE
1 failed, 10 passed in 0.57s
```
**B #2 — I7 (seeded `/*` via `/tmp/shim/broad_rule_l5.py`):**
```
cd /home/nea/ensemble-src-wt-ephemeral-split && PYTHONPATH=/tmp/shim timeout 180 uv run --frozen python -m pytest tests/unit/tools/test_ephemeral_gitignore_proof.py -p broad_rule_l5 --tb=short -q -p no:cacheprovider
FAILED tests/unit/tools/test_ephemeral_gitignore_proof.py::test_leg5_a_durable_agents_path_is_not_ignored
FAILED tests/unit/tools/test_ephemeral_gitignore_proof.py::test_leg6_another_durable_agents_path_is_not_ignored
E   AssertionError: L5 RED signature: a durable .agents/ path is IGNORED — the rule captures the committed tree
4 failed, 5 passed in 0.97s
```
(L7/L8 fail here only because the shim patched the shared `_make_repo` fixture, not a leg defect.)
**A — pre-fix controls loaded in memory from `git show a3d735f0b:…` into `/tmp/shim2/prefix_{guard,gate}.py`:** every NEW/OLD pair in §2 is a RED proof (C2 `OLD: ALLOW → NEW: REFUSE`; C3; I2 trailing-comment `strict=False live=False`; F1; F2 ×5 verbs; I4 `pre-fix: True → False`; `--dry-run` `OLD: REFUSE → NEW: ALLOW`), plus the committed per-form RED tests (`test_red_proof_the_whitespace_split_parser`, `test_red_proof_the_refusal_can_be_removed`, `test_red_proof_the_staging_paths_are_not_read`, `test_wrapper_form_red_when_its_own_mechanism_is_mutated`).

---

### Council disagreements (surfaced verbatim)

1. **Verdict.** A (guard): REJECTED — "three Critical-class items remain open, and two of them are introduced or widened by this fix round." B (non-guard): APPROVED-WITH-NOTES — "land R7 (pack registration) + R8 (git rc check) + R1 (in-string `VAR=` handling) before test/merge" and "the leader should treat [R1 ≡ X1] as a merge blocker." Not a substantive conflict: B's verdict is scoped to its own cluster and B had not seen A1/A2 (both live in the guard module). B's own recommendations already require three pre-merge fixes. **Synthesis: REJECTED.**
2. **F3b status.** A: FIXED ("exactly the lane's 7 NEW daemon paths"). B: PARTIAL ("7 of 20"). The §2T F3b row says 7 new registered + "the remainder is that audit's OWN pre-existing range/map" — ledger and body agree. The brief's literal criterion is not met by count. **Resolution: FIXED-as-ledgered; Note.**
3. **`daemon/api.py`.** A: KEEP entirely (IN-LANE yes, no-op). B: keep the `lifespan` boot read, move the 20 duplicated health-field lines into a shared helper (IN-LANE no). **Resolution: B's split recommendation** (see the API note).
4. **I3 / F4 / F6 / I8 / T7.3 status words.** A marks I3 FIXED (read-only cite, deferring to B), F4/F6/I8/T7.3 FIXED; B marks them PARTIAL on measurements. **Resolution: FIXED-as-filed with the measured residuals carried as findings** (B2, B3/B4/B9, B5, B10, B8).
5. **Evidence gap.** The brief required C1's three positive wrapper-form repros pasted. A did not paste them; the evidence is the 36-passed parametrised test with per-form RED proofs (EXECUTED) plus A9's real-shell proof of the residual forms. **Recorded as VERIFIED-by-test, UNVERIFIED-by-paste** — follow-up requested (addendum pending).

---

### Unverified / confidence caveats

- **C1 positive three-form paste** — pending addendum (see above).
- **The developer's "18 uncaught shapes" matrix is not in the tracked tree** — classification used the tester's r2 matrix instead; the developer should commit or cite the matrix path.
- `_effective_repo` under a real 5-second `rev-parse` timeout was simulated by replacing `_run_git` in memory (C3 control).
- X1's destructive execution was measured end-to-end by A (rc=0, empty tree) and the ALLOW verdict independently by B; the tester's r2 matrix carries the same shape.
- `tests/unit/test_credential_literal_scan.py` / `_module.py` not run this cycle (not in the fix round).
- N3 (root-symlink) reasoned from pathlib semantics (cycle 1) — F13/N3 code path verified by its 2 tests.

### Controller's citation verification (this cycle)

Spot-checked at `69a42b029` and found as quoted: `ephemeral_leak_gate.py:350-351` and `:371-372` (`except OSError: return []`), `:390-397` (`am` file operand only), `:497-507` (`root_unverified`), `:776-780` (fix line `mkdir -p {mirror}`), `:920-929` (root-unverified refusal), `:937-944` (tool-call-only env-redirect refusal), `:1111-1113` (`D` skip), `:1124-1130` (F1 leg); `_git_commit_guard.py:87-92` (exact short-option table); `scripts/upgrade/stage.sh:219-224`; `tests/packs/ephemeral_commit_guard_test.sh:51` (`GATES=`) vs `.agents/tester/PACKS.md:6361`/`:6369`; `ephemeral_bash.py:336-341` (no `else`) and `:220-231` (three `read_bytes`); `filesystem.py:1256-1268` (in-mirror prune) and `:1476-1477` (`+`); `decisions.md` numstat `23 1` and the footer at `:1516`; `daemon/api.py` lane numstat `34 1`; `stage.sh` lane numstat `17 0`.

### Per-item lines

* **ITEM 1: FINDING** (I3 PARTIAL-B2, I5 PARTIAL-A2, F7 PARTIAL-A5/A12, F3b FIXED-as-ledgered/7-of-20; C1/C2/C3/I2/I4/I6/I7/I8/I9/I10/I-B1/F1/F2/F3a/F4/F5/F6/F13-N3/T7.3 FIXED; LEDGER-ONLY: N5/N6 absent, second I2 flip unledgered)
* **ITEM 2: FINDING** (X1/A1/A2 Critical; B7, B8, A8, A4, A5, A6, A7, A9, A10, A13, B2, B3, B4, B5 Important; probes (a)–(g) all MEASURED — C1 ×3 positive paste pending)
* **ITEM 3: FINDING** (A2 — one committed leak outside the documented interpreter gap; the developer's "18" matrix is not locatable; the tester r2 matrix is classified 42 / 12 / 2 / 5 / 8 / 1)
* **ITEM 4: FINDING** (api.py +34/−1; F15 ledger VERIFIED; keep the boot read, move the 20 duplicated health lines to a helper; IN-LANE no)
* **ITEM 5: OK** (approver frozen, `agents/**` untouched, lib.sh/upgrade_tools untouched, stage.sh = one exit-78 hunk, no version/tag, 7 new daemon paths registered, lore split as stated; only `code-review.md` entered the round via `d31664997`) — F3b count note
* **ITEM 6: FINDING** (B7 — 7 new files / 93 nodes in NO pack; B12 hardcoded path) — T1.5 re-pinned ✓, 16+ discrimination checks ✓, proof gate can FAIL ✓ (RED proof EXECUTED), no writes outside tmp ✓
* **ITEM 7: FINDING** (A13/B6 — not append-only; N5/N6/second I2 flip missing; the "append-only" footer is false) — POK holds on substance for F15/F3b/I10/over-refusal/I2 predicate
* **Injected A1: FINDING (A8 Important, in-lane yes)** · **A2: FINDING (B8 Important, in-lane yes)** · **B3: FINDING (B11 Note — premise inverted for the router; install_audit silent)** · **B4: FINDING (A19 Note, acceptable)** · **B5: OK (Note — first-declared row wins; no verdict change)** · **B6: FINDING (B9 Note)** · **C: FINDING (B7 Important, in-lane yes)**

### Recommendations (priority-ordered)

1. **Pre-merge must-fix (all in-lane, all small, all in `daemon/services/ephemeral_leak_gate.py` / `daemon/tools/_git_commit_guard.py` / `tests/packs/*.sh` / `scripts/upgrade/stage.sh`):** **A1** (treat unstage/remediation verbs as allowed; skip F1 delta classification for un-stage-only calls), **A2** (refuse `am`/`apply --index` with an uninspectable stdin body), **X1** (refuse the in-string `GIT_DIR`/`GIT_WORK_TREE`/`GIT_INDEX_FILE` prefix; mass-deletion sanity check), **B7** (add the 7 orphaned files to the packs' `GATES=` and re-stamp PACKS.md), **B8** (rc check on `ls-files` ⇒ exit 78), **A8** (resolve operands against the command cwd; `OSError` ⇒ sentinel ⇒ REFUSE). Pin each with a test in the same files.
2. **Same round, strongly recommended:** A4 (`init`/`clone` exemption), A5 (`:(exclude)` stripping), A6 (drop the untracked leg from F1 or give it an actionable fix), A7 (`mkdir -p` the dirname), A13 (§2T rows for N5/N6/second pin flip; fix the footer), A15 (same class as A1 for `.ephemeral`).
3. **Next round:** A9 (attached short options, `--`/`-S`), A10 (scan the lexed text), B2 (prune at the parent), B3 (streaming + size cap), B4 (decline note + orphan cleanup), B5 (head+tail truncation per the house convention), B9/B10/B11 (small hardening), A12/A14/A17/A18 (ledger wording + residue rulings).
4. **Leader decisions:** A6 elevation to Critical; `daemon/api.py` helper extraction (out of lane); committing or citing the developer's "18 shapes" matrix.

### Re-review session

- Controller: reviewer[v2] (dispatch, revival, aggregation, citation spot-check; no direct code analysis).
- Council: governor `153cc76f-52cd-4481-bc2f-0207bced0b05`; councilors `agentic` (guard cluster) and `coding` (non-guard cluster), `code-review` skill.
- This section is APPENDED to the tracked `code-review.md` at the requester's instruction; the cycle-1 record (first 333 lines, sha256 `1b74dd86deff762688feb386fa8a85b5199007f0b47800e12414fa546e683ef4`) is byte-preserved. No other file in the worktree was modified.
