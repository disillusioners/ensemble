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
