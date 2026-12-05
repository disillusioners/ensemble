HANDOFF_PATH = .agents/shared/planning/sonic-team/pinned-net-dsn-coverage/HANDOFF.md   # repo-root-relative
# (absolute: /home/nea/ensemble-src-wt-pinned-net-dsn-coverage/.agents/shared/planning/sonic-team/pinned-net-dsn-coverage/HANDOFF.md)

**Commission:** pinned-net-dsn-coverage — close the PINNED-DIGEST net's DSN coverage hole.
**Lane:** sonic-developer · one module (`pinned-net-shapes`, sonic-coder `a1a354c0`) · base `d1abc5539`
(= `origin/latest` at dispatch; it had moved from the brief's `015f276dd` under a docs-only merge of 10
files carrying 0 token occurrences and 0 hits in either net — verified before the split).
**Module tip** `cf5697148` · **merged tip** `66ede8b0e` (`merge --no-ff`, slot 1/1, zero conflicts).

## Files touched across modules

**pinned-net-shapes** (the only module; branch `sonic/sweep-pinned-net-shapes`, 1 commit, +217/−22):
- `tests/unit/test_credential_literal_scan.py` (+209/−18) — the gate. New top-level symbols: `RE_VALUE_USERINFO`,
  `_value_variants`, `PINNED_NET_SHAPES`. Changed symbols (AST-compared against the base): exactly
  `file_may_carry_a_credential`, `line_may_carry_a_credential`, `line_candidates`, `password_candidates`,
  `TestGate3PinnedKnownCredentialDigest` — nothing else. **41 main-net symbols are byte-identical** (`classify`,
  `line_facts`, `_governor`, `scan_text`, `scan_tree`, every token regex, `TestGate1`, `TestGate2`,
  `PINNED_CREDENTIAL_SHA256`).
- `.agents/tester/PACKS.md` (+3/−1) — ONLY the `credential-literal-scan-gate` marker block: the registration
  paragraph and the row (22 → **23 nodes**, base `d1abc5539`, census restated, nine-shape control named).
- `test/packs/credential_literal_scan_test.sh` (+5/−3) — ONLY the header comment (lines 14–22). No logic change.

**Integration (this lane, planning-dir docs only):** this file; `BRIEF-pinned-net-shapes.md` (the module brief);
and two surgical corrections to the PREVIOUS commission's documents so their pin claims stop over-claiming —
`sonic-team/credential-literal-sweep/HANDOFF.md` (the "CANNOT COME BACK" paragraph, the two "22 nodes"
mentions, the F3 row) and `sonic-team/credential-literal-sweep/CENSUS.md` (the unqualified "so the value cannot
come back"). No source file was touched by this lane.

## What changed

**The hole.** The gate's SECOND net (pinned digest — the only net that can catch the LIVE credential, because it
is value-anchored) harvested nothing from a DSN unless the line also happened to contain a credential word, and
had no shape at all for a scheme-less userinfo. Replicated on the base by this lane with a synthetic 29-char
value and an injected digest — **4 of 9 shapes caught**: the scheme-full DSN (`uri-userinfo`) was blocked by
BOTH admission layers (file: `file_may_carry_a_credential`; line: `line_may_carry_a_credential`), the
scheme-less `user:VALUE@host` had no shape, and — two defects the brief did not report — credential-governed
values carried their SHAPE punctuation into the hash (`connect(password=VALUE)` → `VALUE)`,
`?password=VALUE&mode=x` → `VALUE&mode=x`, `export X=VALUE;` → `VALUE;`). The main (token) net already
classified all of these PASSWORD; it was correct and is unchanged.

**The fix, in the order the gate now states it.**
1. **ADMISSION by SHAPE at both layers** — a DSN-userinfo slot is a credential position BY CONSTRUCTION and is
   admitted on its shape (`://` + `@` for scheme-full; the `RE_VALUE_USERINFO` search when `@` is present for
   scheme-less), never on a credential word. Still a credential-position admission — not "scan everything".
2. **The scheme-less userinfo shape** `RE_VALUE_USERINFO` = `(?<![A-Za-z0-9_./-])(user)\s*:\s*(pw)@` — generic
   user segment (the main detector's (F2) rule does not restrict it to known names); the lookbehind excludes `/`
   so a scheme-full DSN is harvested once by `uri-userinfo`, not twice.
3. **Value VARIANTS** `_value_variants()` — a credential-governed value is ALSO hashed with its URL separators
   (`&`, `#`) cut and its edge punctuation trimmed; the raw value is never dropped (superset-safe).
4. **The nine-shape contract** `PINNED_NET_SHAPES` — the gate PINS this enumerated list and the control
   `test_the_pinned_net_catches_all_nine_shapes` fails if any one of them stops being harvested through the
   REAL `scan_tree()` path (both admission layers included). The negative half re-scans the same nine synthetic
   files against the REAL pin list and requires 0 hits — the widened admission invents nothing.
5. **The agreement control** gained four TOKEN lines (scheme-full, scheme-less, query-param, bare-kwarg): for
   an ARBITRARY value, every position the main detector calls PASSWORD is harvested by the extractor.

**The ENUMERATED shape list the handoff pins (== `PINNED_NET_SHAPES`, the names the gate enforces):**
`plain-assignment` · `dict-key` · `url-query-param` · `bare-kwarg` · `env-style` · `env-var-read` ·
`scheme-full-dsn` · `scheme-less-dsn` · `keyword-elsewhere-dsn-on-other-lines`.
The claim "the pinned digest means the value cannot come back" is TRUE for these nine and is NOT made for
anything else. **Known limit, stated in the gate's docstring:** a value containing `@`, `/` or `:` INSIDE a URI
userinfo is truncated at the first such character (the main net's malformed-userinfo rule is the only cover for
that class) — disclosed, not fixed here.

**Docstrings rewritten (before → after):** "a URI USERINFO password slot (`scheme://user:VALUE@host`);" → "…and
the scheme-less `user:VALUE@host` slot;"; "…a strict SUPERSET of the main detector's password positions — never
a subset." → "…never a subset — for every shape except the KNOWN LIMIT above."; ADDED the ADMISSION sentence,
the VARIANTS sentence, the KNOWN LIMIT sentence, and the nine-shape enumeration to both the module docstring and
`password_candidates`'s docstring. Every "22 nodes" / "all 22" in the registry row → 23.

**Measured (same instrument, identical setup, both ends):** control pre-fix `missing` = `['url-query-param',
'bare-kwarg', 'scheme-full-dsn', 'scheme-less-dsn', 'keyword-elsewhere-dsn-on-other-lines']` → post-fix **9/9**,
real-pin negative **0**. Nodes **22 → 23**. Main-net census **byte-identical**: PASSWORD **0** in 0 files,
occurrences **1,839** (1,276 db-name / 563 prose), 18,090 tracked. Pinned net on the clean tree **0**. Files
admitted by the credential-position filter 12,790 → **12,960** (+170 of 18,090). Gate wall time: 62.6 s → 53.6 s
(coder, same host, back to back); this lane measured 50.4 s on the module tip and 84.2 s on the merged tree —
this host's gate wall time has ranged 40–84 s across the lane's runs on UNCHANGED code, so the honest statement is
"structural cost ≤ +170 files; wall-time deltas on this host are noise". Pack: `RESULT: PASS` (23 passed, 48.5 s).

## What is UNTESTED

- **The live value is never planted by any test — by fence, not by omission.** The control plants a SYNTHETIC
  value (29-char class) and injects ITS digest. The pinned net is value-anchored (sha256 equality), so a synthetic
  value with an injected digest exercises the identical code path; the only thing not exercised is
  "sha256(live) == pin", which sonic-leader verified before dispatch. Writing the live value into any file would
  have violated the commission fence.
- The URI-userinfo truncation limit (above) has no control because it is not fixed; it is disclosed.
- No performance regression test exists; the admission widening is bounded structurally (+170 files) and the
  wall-time figures are host-noisy (above).
- Module report: "untested: none (full gate green)". Integration seams: none beyond the merge itself (one module,
  one file set, clean merge).

## Known risks

1. **URI-userinfo truncation** (the KNOWN LIMIT) — a password containing `@`, `/` or `:` inside a URI userinfo is
   cut at the first such character by the `uri-userinfo` value charset. Disclosed in the gate; a follow-up could
   add a greedy-to-last-`@` variant (superset-safe, same pattern as `_value_variants`).
2. **`RE_VALUE_USERINFO` is broad by design** (`email: someone@example.com` yields the candidate `someone`). It
   cannot produce a false positive — only a digest EQUAL to a pin REDs — but candidate volume grows; acceptable.
3. **The file-level scheme-less admission runs the regex on whole text**, where `\s*:\s*` can span a newline.
   Admission only (superset-safe); `line_candidates` runs per line.
4. **`PINNED_NET_SHAPES` is hand-maintained.** It is the contract: a tenth shape added to the net without being
   added to the list is unpinned by the control. Extend the list whenever the net is extended.
5. **The live credential is STILL the active dev password** (rotation is the Emperor's call, unchanged from the
   sweep; its sha256 was re-verified unchanged by this lane at v0.32.22 staging). It is absent value-exact from the
   tracked tree; the repo history and one child session transcript remain exposure surfaces.
6. **PROMOTE NOT DONE.** v0.32.22's promote nonce (CONFIRM-JDK7-DERT, run r-20261205-041902-ec00) is with the
   Emperor. Shipping v0.32.23 means the pending promote target may need re-targeting — a REPORT ITEM.
7. **Base drift:** `origin/latest` moved under this commission once (docs-only) before dispatch; it is re-fetched
   before the push and merged + re-gated if it moves again.

## How to verify

```bash
# 1. the gate (23 nodes: controls + census + pinned digest + the nine-shape contract)
cd <worktree> && timeout 900 /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/test_credential_literal_scan.py -q --override-ini="addopts=" -p no:cacheprovider
#    => 23 passed

# 2. the registered pack
cd <worktree> && PYTHON_BIN=/home/nea/ensemble-src/.venv/bin/python bash test/packs/credential_literal_scan_test.sh
#    => [pack-fence] node census: 23 tests collected … RESULT: PASS

# 3. the enumerated contract (the gate pins it)
python -c "import ast,sys; t=ast.parse(open('tests/unit/test_credential_literal_scan.py').read()); \
  n=[x for x in t.body if isinstance(x,ast.AnnAssign) and getattr(x.target,'id','')=='PINNED_NET_SHAPES'][0]; \
  print(len(n.value.elts), 'shapes')      # => 9 shapes

# 4. the RED proof, without the fix: check out the base gate, add ONLY the control, run it — the
#    `missing` list is exactly the five names in "What changed".
# 5. census (both nets) on the tree under test: PASSWORD=0, occurrences=1839 (1276/563), pinned hits=0
```

## Bash-raises used

none — every command ran under the ≤600 s default (gate 50–84 s, pack ~49 s, merge <1 s).

## Complexity self-assessment

**medium** — one file's detection logic with a false-positive-free-by-construction safety property, two
registry/comment edits that depend on the first, and a hand-maintained contract list. No handover raised.
