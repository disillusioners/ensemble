#!/usr/bin/env python3
"""Extract G5 cross-lane render shas + column digests from a G4 matrix JSON."""
from __future__ import annotations
import hashlib
import json
import sys


def col_digest(shas):
    # sha256 over the sorted list of per-role shas; serialization = newline-joined
    # (matches the 1a report's "sha256 over the SORTED list of the 51 per-role sha256").
    # Try both newline-joined and concatenated; print both so the caller can match.
    joined = "\n".join(sorted(shas))
    concat = "".join(sorted(shas))
    return hashlib.sha256(joined.encode()).hexdigest(), hashlib.sha256(concat.encode()).hexdigest()


def main():
    path = sys.argv[1]
    d = json.load(open(path))
    cells = d["cells"]
    print(f"receivers={len(next(iter(cells.values()))['roles'])}")
    for cname, cell in cells.items():
        roles = cell["roles"]
        shas = [v["sha256"] for v in roles.values()]
        cd_nl, cd_concat = col_digest(shas)
        print(f"\nCELL {cname}:")
        print(f"  column_digest_newline={cd_nl}")
        print(f"  column_digest_concat={cd_concat}")
        print(f"  distinct kinds: ", end="")
        from collections import Counter
        print(Counter(v["kind"] for v in roles.values()))
        print(f"  leader sha={roles['leader']['sha256']} kind={roles['leader']['kind']}")
        print(f"  explorer sha={roles['explorer']['sha256']} kind={roles['explorer']['kind']}")
        print(f"  watcher sha={roles['watcher']['sha256']} kind={roles['watcher']['kind']}")
    # single-render pins reference
    print("\nPINNED (1a): scoped=9ab83b80e7993b4c78019e7945e3ca3482d1c00c28a01f65444bfd4b162f672b")
    print("PINNED (1a): compact=efb15f7223546f1d25bda8ad5049ea378962406e6388d2358ceb5d3b32accc54")
    print("PINNED (1a): full=7e4eb8171c8a908ae501fadac0995360e34b5cc91d42a056bf4e872624c02")
    # match
    c1 = cells["C1_prog_unset_scope_unset"]["roles"]
    print("\nMATCH (C1 cell):")
    print("  scoped(leader):", c1["leader"]["sha256"], "MATCH" if c1["leader"]["sha256"] == "9ab83b80e7993b4c78019e7945e3ca3482d1c00c28a01f65444bfd4b162f672b" else "DIFF")
    print("  compact(explorer):", c1["explorer"]["sha256"], "MATCH" if c1["explorer"]["sha256"] == "efb15f7223546f1d25bda8ad5049ea378962406e6388d2358ceb5d3b32accc54" else "DIFF")
    print("  full(watcher):", c1["watcher"]["sha256"], "MATCH" if c1["watcher"]["sha256"] == "7e4eb8171c8a908ae501fadac0995360e34b5cc91d42a056bf4e872624c02" else "DIFF")


if __name__ == "__main__":
    raise SystemExit(main())
