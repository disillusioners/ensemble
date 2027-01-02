# Tester DDL-spec harness — durable evidence copy

Provenance and hazard record for the two files copied into this directory from the
shared checkout. This lane (fix-evid) copied them verbatim so the DDL proof survives
a shared-checkout clean or revert. It did NOT modify, move, stage, revert, or clean
anything in `/home/nea/ensemble-src`, and did NOT touch `.agents/tester/PACKS.md`.

## 1. Provenance (byte-identity verified)

### deep_care_chapters_ddl_spec_pack.sh
- SOURCE: `/home/nea/ensemble-src/test/packs/deep_care_chapters_ddl_spec_pack.sh`
- DESTINATION: `.agents/shared/planning/deep-care-book/evidence/tester/deep_care_chapters_ddl_spec_pack.sh`
- BYTE LENGTH: 11482
- SHA256 (source): `7357fcb5680e753735e06b3681ab4dc0aa61244a57f947fc7113f0053fd2d6bd`
- SHA256 (copy):   `7357fcb5680e753735e06b3681ab4dc0aa61244a57f947fc7113f0053fd2d6bd`
- VERDICT: BYTE-IDENTICAL

### sonic-deep-care-book-chapters-amendment-results.md
- SOURCE: `/home/nea/ensemble-src/.agents/tester/RESULTS/sonic-deep-care-book-chapters-amendment-results.md`
- DESTINATION: `.agents/shared/planning/deep-care-book/evidence/tester/sonic-deep-care-book-chapters-amendment-results.md`
- BYTE LENGTH: 8149
- SHA256 (source): `22338cc1ca26fae3c9b1b033c975dcfe45ac4c7c9eb10d10a1758b4e8a906fec`
- SHA256 (copy):   `22338cc1ca26fae3c9b1b033c975dcfe45ac4c7c9eb10d10a1758b4e8a906fec`
- VERDICT: BYTE-IDENTICAL

## 2. Shared-checkout hazard (measured, not asserted)

The shared checkout `/home/nea/ensemble-src` carries uncommitted writes that are on no
branch. Measured with:

    git -C /home/nea/ensemble-src status --porcelain | wc -l

Result: 258 uncommitted files.

`.agents/tester/PACKS.md` is among them and is DIRTY. Measured with:

    git -C /home/nea/ensemble-src status --porcelain -- .agents/tester/PACKS.md

Result: ` M .agents/tester/PACKS.md` (another lane's rewrite is in flight there).

This lane did NOT touch `.agents/tester/PACKS.md` under any circumstances.

## 3. On-no-branch fact

The tester's pack script and its `.agents/tester/PACKS.md` registry row exist only as
uncommitted writes in `/home/nea/ensemble-src`. They are on NO branch. This lane copied
them into this branch's evidence directory precisely so the DDL proof is durable and
re-runnable, WITHOUT modifying or reverting anything in the shared checkout.

## 4. Registry row is an open item (not a fix)

The pack's `.agents/tester/PACKS.md` registry row belongs to the IMPLEMENTATION lane —
the pack belongs with the code, once the model class and the route exist. This lane does
NOT touch the shared registry, which carries a concurrent-rewrite hazard. Recorded as an
open item; cross-reference the amendment's §8a.

## 5. How to re-run the harness from this evidence copy

The pack is ref-parameterized: it accepts `[TIP_SHA] [BASE_SHA]` and derives its repo
root via `git rev-parse --show-toplevel` (run from inside any worktree of this repo; no
tester worktree required). Temp artifacts are created under `/tmp` only.

Exact invocation (run from the repo root inside a worktree):

    timeout 300 bash .agents/shared/planning/deep-care-book/evidence/tester/deep_care_chapters_ddl_spec_pack.sh f650c6eef9e1d8a4b5ec1e4038d5c6123032cf56 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb

Verified once in a throwaway worktree under `/tmp` (not the shared checkout, not this
worktree): exit code 0, outcome line `PACK: GREEN` (T8=0 T9=0 harness=0; all T1..T6
legs PASS; all T5 mutants RED). The pack wrote only under its own `/tmp` temp area
(`mktemp -d /tmp/sonic-dcb-pack-XXXXXX`).

## 6. Verdicts and independent proof

The DDL-spec harness's own verdicts are recorded in the copied RESULTS file
(`sonic-deep-care-book-chapters-amendment-results.md`). The lane's independent proof
lives at `.agents/shared/planning/deep-care-book/evidence/ddl_proof.md`, owned by a
different module — this lane did not touch it.
path: /home/nea/ensemble-src-wt-dcb-fix-evid/.agents/shared/planning/deep-care-book/evidence/tester/README.md