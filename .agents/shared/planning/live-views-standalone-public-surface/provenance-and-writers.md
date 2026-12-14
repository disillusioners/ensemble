# Provenance & Writers — live-views standalone public surface

**Companion to:** `proofs-and-release.md` — **§C.7 there is the summary; this file is the full set.** Read both.
**Plan item:** ENSEMBLE-53 (`6c768cac-b7d9-4b96-868a-b214d44bf134`) · **Board:** `wi-d4cd7ddc` · **Job:** `ce89f06a-b321-44ff-8929-7114f0582d48**
**Branch:** `feature/live-views-standalone-public-surface` · **Base:** `origin/latest` @ `56de0a81` · **Date:** 2026-12-12
**Status:** PROVENANCE COMPANION — five artifacts, their writer sets, the instrument that settled them, and that instrument's limitations. **This is not a plan:** the plan is `plan.md` + the two phase files; the packet is `proofs-and-release.md`.

## 1. THE INSTRUMENT

A read-only forensic query against the daemon's tool-call record. The **receipt side is authoritative and complete** — every successful tool write emits a receipt naming its exact path — swept across **all 42 threads** that reference the planning directory; cross-checked **call-side** (the write-tool call heads across all blobs) and by **universe closure**; the **shell vector closed by a command-bounded sweep** of every bash call in the candidate threads. **Hash chains are continuous within each writer's sequence** — every `hash_after` equals the next `hash_before` — which proves the writes applied in the recorded order.

## 2. THE PER-FILE WRITER SET (five artifacts)

| artifact | writers | mechanism + stamps |
|---|---|---|
| `plan.md` | **THREE** | `1408f3c5` — three whole-file writes, **two rounds each** at 14:59:13.555 and 15:04:49.345 · `f9335c36` — five targeted edits, 15:16:13.218 → 15:28:44.578 · `fdd8a7ed` — 27 edits, 16:07:45.607 → 16:13:35.975 |
| `phase-a-standalone-role.md` | **THREE** | `1408f3c5` — two whole-file writes · `efe64e49` (a worker) — one `write_file` at 15:13:04.882, then eight edits 15:18:14.824 → 15:22:18.603 · `fdd8a7ed` — seven edits, 16:14:31.416 → 16:15:25.759 |
| `phase-b-main-fence.md` | **TWO** | `c75de32e-5298-45b5-9b8c-555e0ce7a3b9` (a worker) — **CREATED** the file at 14:30:05.535Z · then `1408f3c5-bcd1-45ad-b153-9d6eaf8b17ef` — two whole-file writes at 14:59:13.555Z and 15:04:49.345Z |
| `route-surface-census.md` | **ONE writer, TWO mechanisms** | `976ac34d` (a coder) — one `write_file` at 13:29:13.011, then a **BASH PYTHON-HEREDOC SPLICE** at 15:05:40 — a **SHELL WRITE: no tool receipt and no hash pair**; the only anchor is the journal argv, tracking_id `39d5e04fc7404d3db62c4915bec73751`, splice at `*End of census. Raw dumps:` inserting `## 15.` |
| `proofs-and-release.md` | **TWO** | `59b29773` — 60 `edit_file` + 1 `write_file` · `04a7b933` — 21 `edit_file` + 2 `write_file` · **no third** |

## 3. THREE LEDGER CORRECTIONS THE INSTRUMENT REQUIRES

**(a) THE LEDGER CREDITS BOTH `1408f3c5` AND `f9335c36` WITH THE D9/D10 ROWS, THE R13 FIX AND THE A6/A7 ROWS. THE INSTRUMENT SEPARATES THEM:** the three whole-file writes (`plan.md`, `phase-a`, `phase-b` — two rounds each) are **`1408f3c5`**; the five targeted `plan.md` edits are **`f9335c36`**.

**(b) `1408f3c5` WROTE EACH OF THE THREE FILES TWICE; THE FIRST ROUND WAS OVERWRITTEN, AND `write_file` RECEIPTS CARRY NO HASH PAIR — SO THE SUPERSEDED ROUND HAS NO HASH ANCHOR.** Only each file's **FINAL bytes** can be pinned, which is exactly the commit gate's design.

**(c) `phase-b-main-fence.md` WAS CREATED BY ONE LEG'S WORKER (`c75de32e-5298-45b5-9b8c-555e0ce7a3b9`, 14:30:05.535Z) AND THEN REWRITTEN BY ANOTHER LEG (`1408f3c5-bcd1-45ad-b153-9d6eaf8b17ef`, two whole-file writes at 14:59:13.555Z and 15:04:49.345Z)** — created by one, content from another. **The writer set is settled ON THE INSTRUMENT (receipt side authoritative, swept across all 42 threads), not on a text comparison.**

## 4. THE INSTRUMENT'S LIMITATIONS (stated, not trimmed)

- **Write receipts without hashes:** the nine `write_file` calls have no `hash_before`/`hash_after` (the receipt is `'SUCCESS: Written to <path>'` only); only the 47 `edit_file` calls carry a pair.
- **THE GITER'S SHELL VECTOR IS NOT-EXCLUDED, NOT CLEARED:** the command-bounded sweep over `b7f92689` overran the 30-second server-side cap; every command read is read-only (blob verification, `git push`, branch check, `git status`/`log`/`show`, `sha256sum`, `ls`, `head`, `grep`, plus `F=...` assignments), but **the tails of those `F=...` commands were not read end-to-end.** Per the house rule, that is **NOT-EXCLUDED, never a negative.**
- **Journal-side coverage inherits the front door's window** (14:50-16:30, first ~25 hits), and `journalctl` is **not runnable from the forensic seat**.
- **THE FORENSIC THREAD ITSELF IS INSIDE THE UNIVERSE:** `d20fe726` shows receipt counts for all four files with **zero write-tool heads** — those strings are the receipts it printed. **Any provenance scan must exclude the forensic thread itself.**
- **The giter's mtime watch is SAMPLED, NOT COMPLETE** (17 write calls landed in 15:20-15:55Z against 5 reported mtimes) — so **a quiet window is EVIDENCE of quietness, never PROOF**, and the **commit gate pins each file's FINAL sha256**.
- **The daemon log is NOT an attribution instrument** (zero filename occurrences; tool calls visible only as 180 s aggregate heartbeats).

## 5. THE ARCHIVAL FINDING — THE 847-LINE DRAFT

**NOT ARCHIVED — no sha, no blob, no surviving copy, never staged; confirmed by two independent instruments.** It was overwritten in place while untracked; the current artifact is the only proofs artifact.

## 6. THE COUNCIL — CLEARED BY INSTRUMENT (tool side AND shell side)

The **command-bounded sweep over the council trio found no write operator and no command referencing any of the four paths.** The council is therefore **CLEARED BY INSTRUMENT on the shell side as well as the tool side** — its bash content, which the subtree-message surface could not expose, has now been swept and holds nothing. (The giter's own shell vector over `b7f92689` is a **different actor** and remains NOT-EXCLUDED per §4.)

## 7. WHAT THIS FILE DOES NOT CLAIM

- The superseded first rounds of `1408f3c5`'s writes have **no hash anchor** (§3(b)).
- The census's 15:05:40 splice is a **shell write with no receipt and no hash pair** — anchored only by the journal argv (§2).
- The giter's shell vector over `b7f92689` is **NOT-EXCLUDED** (§4) — a quiet window is evidence, never proof.
- The 847-line draft's **27-row negative-control family cannot be verified**: it was never read and it is gone. **LEG 2's negative controls are verified against the D7 MATRIX — the legs that actually have to run — and the tester executes them.** A proof set is judged by whether it can fail the thing it claims to prove, not by whether it matches a document nobody can read.
- **The ledger still needs §3(a)'s correction** — its D9/D10, R13 and A6/A7 attribution credits both `1408f3c5` and `f9335c36`; the instrument separates them.
