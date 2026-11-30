# Output-compactor measurement corpus (Phase 1b, B1) — GIT-RESIDENT ONLY

> **SCRUBBED on 2026-11-30** (`tc-p1b-output-compactor-scrub-v1`). Scrub classes: IPv4, credential URL (`scheme://user:pass@`), secret assignment (`keyword[:=]value`), `host:port`, P2 word-form port (`port <NNNN>` -> `port <port>`), and orphan-host placeholder port. **Scrubbed, vocabulary retained deliberately as the measurement signal** — internal project vocabulary (family markers, node ids, assertion lines, git headers, domain terms) is kept on purpose, because that vocabulary is exactly what the compactor rules key on. Hex >= 32 / base64 >= 40 were triaged individually and **not** blanket-redacted (they are mostly git-blob SHAs, checksums, node ids and path-embedded hashes; blanket redaction would destroy the SHAs the `git_diff` family depends on).

## Git-resident only — deviation from the plan §6.1 table (LEADER RE-PIN REQUESTED)

Every one of the 62 source files is tracked in git (`git ls-files --error-unmatch` passes for all 62; the manifest records `git_tracked: true` and `src` restricted to `R4_phase1a` / `tester_raw` / `tester_other` / `coder_RESULTS` / `reviewer_RESULTS` / `devops_RESULTS`). Install-root `data/evidence` is ranking evidence only and was excluded.

The plan §6.1 **table** (55 files / 2,064,596 B / 572,229 tok `o200k_base`) was computed over ALL corpus sources, including 5 install-root `data/evidence` files (4 `git_diff`, 1 `grep`) that are 43.8 % of its bytes. That same section, AC1's "every file is git-resident" clause, and the commission brief all forbid committing those files, so the table contradicts its own prose. Per leader adjudication the prose + AC1 + brief outrank the table: this corpus excludes the 5 files and lands at **62 / 1,667,093 B / 433,181 tok `o200k_base`**. The `git_diff` family grows 4→12 (install-root diffs had consumed its 600 kB budget) and `grep` drops 12→11 (one of the twelve was install-root). **The leader must re-pin AC1 to these figures** (`manifest.json.plan_table_deviation.leader_repin_requested = true`).

| family | plan §6.1 table (files/bytes/o200k) | THIS corpus (files/bytes/o200k) | delta files/bytes/o200k |
|---|---:|---:|---:|
| git_diff | 4/599,899/152,299 | 12/202,224/55,280 | +8/-397,675/-97,019 |
| grep | 12/599,823/211,898 | 11/599,995/169,869 | -1/+172/-42,029 |
| ls | 1/3,592/1,531 | 1/3,592/1,531 | +0/+0/+0 |
| ls_find | 12/61,407/13,107 | 12/61,407/13,107 | +0/+0/+0 |
| pytest | 17/399,961/99,343 | 17/399,961/99,343 | +0/+0/+0 |
| pytest_collect | 9/399,914/94,051 | 9/399,914/94,051 | +0/+0/+0 |
| **TOTAL** | **55/2,064,596/572,229** | **62/1,667,093/433,181** | **+7/-397,503/-139,048** |

## Why this corpus stays in the tree

The corpus stays in the tree, scrubbed and self-describing, so a reader can reproduce the suite from a plain clone with no out-of-tree evidence. An out-of-tree corpus makes the suite non-reproducible on a plain clone — the same defect class the reviewer blocked on in 1a. The only out-of-tree artifacts are the ranking evidence (`/tmp/wanderer-tc-p1b/{index,tokened}.json`), which are **NEVER committed**.

## Corpus-relative caveat

**every figure is CORPUS-RELATIVE — a test-runner corpus, NOT a fleet-representative sample of what agents run.** The corpus is dominated by test-harness bookkeeping (pytest `--collect-only` and inventory/grep reports), not by raw production tool output. Every figure below is per-family, corpus-relative.

## Selection (plan §6.2 rule, git-resident sources only)

Selection rule (plan §6.2): failure-bearing files first (regex `FAILURES|Traceback|short test summary info|^FAILED |^fatal:|^error:|Binary file .* matches`), then by token volume descending, per-family byte budgets `{pytest:400000, pytest_collect:400000, git_diff:600000, grep:600000, ls_find:600000, ls:50000}`. The 12-file fill cap applies only to the volume-fill pass; the failure-bearing pass is capped by bytes only — which is why `pytest` has 17 files (all failure-bearing within its 400 kB budget).

| family | files | bytes | tok `o200k_base` | tok `cl100k_base` |
|---|---:|---:|---:|---:|
| git_diff | 12 | 202,224 | 55,280 | 55,572 |
| grep | 11 | 599,995 | 169,869 | 167,623 |
| ls | 1 | 3,592 | 1,531 | 1,638 |
| ls_find | 12 | 61,407 | 13,107 | 12,879 |
| pytest | 17 | 399,961 | 99,343 | 98,604 |
| pytest_collect | 9 | 399,914 | 94,051 | 91,981 |
| **TOTAL** | **62** | **1,667,093** | **433,181** | **428,297** |

## P2 port class (correction 2)

The P2 word-form rule (`port <NNNN>` -> `port <port>`, whitespace/case tolerant) is applied to the whole selection: 138 replacements (133 + 2 bare ports plus `PORT=<port>` x2 and `port **<port>**`). The orphan-host variant — a port following an already-scrubbed host-like placeholder — adds 2 (`<pg-port> + <port>`, `<pg-port>-<port>`). `<canonical-venv>:N` / `<abs-path>:N` source-line anchors and `<host>, 2026-...` date fragments are NOT ports and were deliberately left intact; `port", <status>` HTTP-status literals were triaged as false positives and retained.

## Stored vs selection delta (scrub / truncation)

Truncation (§6.2 rule 5) was **not triggered**: the largest selected file is 368,602 B (`.agents/tester/RESULTS/raw/2026-11-22-engine-flipprep-tester-gate/flipgate_b3_42_daemon.txt`) < 1,000,000 B, so every file is stored at full size. The delta is entirely from scrubbing. Scrub hits replaced: {'ipv4': 158, 'credential_url': 50, 'secret_assignment': 4, 'host_port': 19, 'word_form_port': 138, 'orphan_host_port': 2}. The IPv4 class fell from 1,305 in the first (all-sources) build to 158 here — 1,302 of the former were install-root derived; the remaining 158 are all in git-resident files (133 in one `raw/` gate log, 16 in the R4 verification set, 7 + 2 elsewhere).

| metric | selection | stored | delta |
|---|---:|---:|---:|
| files | 62 | 62 | +0 |
| bytes | 1,667,093 | 1,665,269 | -1,824 |
| tok `o200k_base` | 433,181 | 431,888 | -1,293 |
| tok `cl100k_base` | 428,297 | 427,099 | -1,198 |

## Layout / naming scheme

<family>/<NNN>_<slug>.txt — NNN = 3-digit global index in deterministic selection order (family in BUD order pytest,pytest_collect,git_diff,grep,ls_find,ls; within family failure-bearing first then token-volume desc); slug = source basename sanitised to [A-Za-z0-9._-], max 60 chars. NNN guarantees collision-freedom; the scheme is recorded here because the harness reads the manifest.

`manifest.json` is the source of truth for the loader: `entries[]` carries source path, source set, `git_tracked`, selection + stored bytes/lines/tokens (both bases), sha256 of the stored bytes, `failure_bearing`, `truncated`, and per-file scrub hits. Token estimator: tiktoken 0.12.0, `o200k_base` + `cl100k_base`.

## How to reproduce

1. From the **git-resident** `.agents/**` trees, classify captured command-output files into the six families and count tokens with tiktoken 0.12.0 (both bases).
2. Apply §6.2: failure-bearing first, then token-volume desc, per-family byte budgets, 12-file fill cap. Assert 62 / 1,667,093 B / 433,181 `o200k_base` before writing anything.
3. Apply scrub set `tc-p1b-output-compactor-scrub-v1` to the selected file contents **before** writing; do not blanket-redact hex/base64.
4. Write one `.txt` per selected file under `<family>/`, plus `manifest.json` and this README. Re-scan the committed files: 0 hits for all four scrub classes; all 62 source paths git-tracked.

