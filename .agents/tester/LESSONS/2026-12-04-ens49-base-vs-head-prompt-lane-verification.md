# LESSONS — verifying a prompt-only lane against base and against tips that keep moving (ENSEMBLE-49, 2026-12-04)

> **SUPERSEDED line:** this file was first written against tip `ba64d3da6` (v2 paragraph `02386b9f…`), refreshed at `47a4d69bd`
> (v3 `b4187cba…`, 3654 B), and is now finalized against the **final tip `6b57921c1`** — v5 paragraph
> **`eec3a74a00a5f4daffde0836b6af3cf6bf929ddfc9a761e5df0083346a0cdbcc`, 4502 B, 11 lines**, 17 paths, diffstat +723/−38 over
> `origin/latest`. Defect lineage and dispositions live in the RESULTS twin (§7). Seven lessons below; each cost a wrong turn first.

## 1. "Identical failed node ids" is NOT proof of a pre-existing red when the lane edited the named files

`test_prompt_section_reference_integrity.py` failed on 17 nodes at tip and base with identical node ids — but four nodes name files the
lane edited, and the node parameters are `filename+index` (basename only — no agent dir), so line drift can hide a real change behind an
identical id.

**Recipe:** compare the **assertion messages**, not just the ids — `grep 'AssertionError' tip.log | sort` vs the same on `base.log`
(diff rc=0 ⇒ byte-identical set). For the lane-edited files compare the offending lines base-blob vs tip (sha256 of the line content).
Before trusting any base-vs-tip comparison, prove snapshot fidelity: sha256 of the copy's file == sha256 of `git show <ref>:<path>`.
Node ids alone decided "NEW=0" wrongly in at least one plausible reading; the message-level diff is what made it decidable.

## 2. A `git archive` copy is a valid BASE (and TIP) fixture — but only for file-reading tests

Base and tip legs were measured without touching git state: `git archive <rev> | tar -x -C $SNAP` (no `.git` inside), then run the SAME
module with the SAME venv and `cwd=$SNAP`, so the test's `__file__`-relative paths resolve to that revision's content.

Limits (each bit once):
- A module that shells out to git (`sonic_agent_defs_checks.py` calls `git diff` before any leg; `test_aegis_security_family.py` has a
  node running `git diff <base> -- agents/worker/rule.md`; the frontend fence's leg 2 measures a committed range) **fails or is
  unmeasurable in a git-less copy** — not a product defect. Run those from a real checkout, or in the WT when it is clean.
- A fixed-base range pin (`LANE_BASE..HEAD`) is proven with `git diff --name-only LANE_BASE origin/latest` (base range) vs `..HEAD`,
  plus the lane's own `git diff --name-only origin/latest HEAD`; the arithmetic must close (12 + 13 − 1 overlap = 24).
- `env -u POSTGRES_*` is a silent no-op — scrub per variable. pytest does **not** auto-load `.env` here (only `launcher.sh
  load_env_file` does), so the effective DB under a scrubbed fence is the config default, never prod.

## 3. When the worktree is being edited by another lane, measure the COMMIT, not the tree — and say so

In the v3 round a v4 editing lane rewrote the worktree mid-verification (three write waves inside ~13 minutes, no seal re-pin). Symptoms:
a gate that had passed went red, `sha256sum -c` reported the seal stale, and the fence's leg 1 (generator over `--tree .`) reddened in
proportion to the dirt (7 → 9 → 12 files) while its committed-range leg stayed steady.

**Recipe:**
- Before and after every measurement: `GIT_OPTIONAL_LOCKS=0 git status --porcelain` (expect 0) and `sha256sum -c
  agents/.prompt-artifacts.sha256 2>/dev/null | grep -vc ': OK$'` (expect 0; separate stderr or the WARNING line counts as a row).
- Attribute drift: dirt set ≡ drift set; drift count tracks dirt count; `git show HEAD:<path> | sha256sum` == seal row while the
  working-tree sha differs ⇒ the drift is uncommitted edits, not a committed defect.
- Re-measure file-reading surfaces in an isolated `git archive <tip>` copy and report those as the tip numbers; keep the dirty-tree
  readings only as contamination evidence.
- Commit evidence pathspec-limited (`git commit -m msg -- <paths>`) so a concurrent lane's WIP cannot be swept in, and so another
  lane's "my commit touched nothing under `.agents/tester/`" check — if it evaluates `HEAD` — does not misread your commit as theirs.

## 4. A fixed-base range pin can be structurally UNSATISFIABLE for the lane class it targets

`tests/unit/test_frontend_lane_agents_fence.py` pins "no `agents/` path in `LANE_BASE..HEAD`" with a fixed base; its docstring says a
sanctioned prompt-writing lane "MUST re-scope this constant to that lane's own base". Measured: re-scoping still leaves the lane's own
writes inside the range (13 offenders) ⇒ the node can never pass for a lane that legitimately writes `agents/`. Re-scoping is NOT a fix.

**Recipe:** before treating a lane-fence RED as blocking, ask whether the lane's own writes are inside the measured range. If yes, the
verdict belongs to the pin's owner (lane-scoped predicate needed). Report `FAIL (pre-existing, NEW=0)` and move on.

## 5. `/proc` occupancy scans — three blind spots, all now closed in the v5 gate text

- **Raw-substring cmdline scans self-match** (`grep -l -a "<path>" /proc/[0-9]*/cmdline` → ≥1 because the scanner's argv carries the
  path; with `-f <file>` → 0). v5 makes the cmdline leg INFORMATIONAL ONLY, never a trigger. Prove it by dumping the matching pid's argv.
- **`grep -c` exits 1 when it counts zero**, so `set -e` aborts on the good case; v5 prescribes `|| true`. Prove it with two
  `bash -c 'set -e; …'` subshells (abort, rc=1 vs `reached n=0`, rc=0) and a positive control.
- **`readlink -f` on a deleted cwd returns `"<path> (deleted)"`**, which the anchored pattern does not count; v5 classifies it as
  not-a-hit. Demonstrate with a `mktemp -d` dir, a background `sleep` cwd'd inside it, `rmdir`, then read the link.
- Also: `readlink -f /proc/<pid>/exe` resolves uv's `.venv/bin/python` symlink out of the tree, so an exe leg cannot see venv-launched
  interpreters — v5 dropped the exe leg and is cwd-centric by design (documented residual).
- Prefix safety: `grep "^<tree>"` counts siblings (`…wt-ifg-guard-r2` vs `…wt-ifg-guard`; `…-digest-base` vs `…-digest`); the
  boundary-anchored `grep -c "^<realpath>/\|^<realpath>$"` separates them — prove with a synthetic two-line input (old 2, anchored 1).

## 6. Receipt formats and failure semantics must cover the states that actually occur

A refusal receipt with a singular `guard=<G#>` could not encode a real multi-guard refusal (one tree fails G2 *and* G3) — v5 adds
`guard=G2+G3`. A step with no failure semantics (`git fetch origin latest` when the fetch fails) — v5 makes it fail-closed
(`reason=fetch-failed`); the failure shape is `fetch --dry-run` rc=128 for an unknown ref, rc=0 for a good one. A placeholder unbound in
one legal state (`wt.active.<branch>.<task-id>` when `<branch>` is `none`) — v5 lists KV rows from the lane's own read and says a detached
tree has no branch-scoped row. Still open (hardening): `locked`/submodule trees are caught only at the verb, not by G2/G3.

## 7. Raw-byte identity: never compare a STRIPPED extraction, and never trust line numbers alone

The dev lane's round-2 AC5 check used a whitespace-stripped extraction that masked a 1-byte trailing-blank divergence. The final proof
compared RAW bytes three ways (giter copy ↔ sonic-developer copy ↔ spec §1 block): `cmp` rc=0 pairwise, identical `wc -c`, identical
sha256, zero lines matching `' $'`, zero tabs, identical final `\n`, and — the masking guard — the stripped variant has the SAME byte
count as the raw one. Locate the paragraph by anchors (`^Close-after-merge (worktree lifecycle` … `^DONE means every CLOSE-CANDIDATE
worktree`), not by line numbers, then cross-check that the line-range extraction hashes identically; note that the end anchor changed
between v3 and v5 (`every worktree` → `every CLOSE-CANDIDATE worktree`) and that the sonic-developer copy moved from 76–86 to 97–107.

Digest spaces are not interchangeable: the seal tripwire's `current` is sha256 of file bytes; the git blob sha is a different object.
Quote the space explicitly (base bytes `9ee75e1f…` / tip bytes `78eb31a6…` for `agents/leader/rule.md`; sealed `6a225b9f…`).
