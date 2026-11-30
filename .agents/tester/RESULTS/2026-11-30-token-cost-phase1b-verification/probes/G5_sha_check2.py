#!/usr/bin/env python3
from __future__ import annotations
import json
import sys

d = json.load(open(sys.argv[1]))
c1 = d["cells"]["C1_prog_unset_scope_unset"]["roles"]
actual = c1["watcher"]["sha256"]
pinned = "7e4eb8171c8a908ae501fadac0995360e34b5cc91d42a056bf4e872624c02"
print("actual repr:", repr(actual))
print("pinned repr:", repr(pinned))
print("actual len:", len(actual), "pinned len:", len(pinned))
# print indexed
for i in range(max(len(actual), len(pinned))):
    a = actual[i] if i < len(actual) else "<none>"
    b = pinned[i] if i < len(pinned) else "<none>"
    if a != b:
        print(f"DIFF at index {i}: actual={a!r} pinned={b!r}")
        print("  context actual:", actual[max(0,i-5):i+6])
        print("  context pinned:", pinned[max(0,i-5):i+6])
        break
else:
    print("NO DIFF within common length")
# Also compare against the R3 report's printed full sha
r3sha = "7e4eb8171c8a908ae501fadac0995360e34b5cc91d42a056bf4e872624c02"
print("r3sha len:", len(r3sha), "equal to actual:", r3sha == actual)
