#!/usr/bin/env python3
from __future__ import annotations
import json
import sys

d = json.load(open(sys.argv[1]))
c1 = d["cells"]["C1_prog_unset_scope_unset"]["roles"]
actual = c1["watcher"]["sha256"]
pinned = "7e4eb8171c8a908ae501fadac0995360e34b5cc91d42a056bf4e872624c02"
print("actual len:", len(actual))
print("pinned len:", len(pinned))
print("actual :", actual)
print("pinned :", pinned)
print("equal  :", actual == pinned)
# show char-by-char diff
for i, (a, b) in enumerate(zip(actual, pinned)):
    if a != b:
        print("first diff at", i, repr(a), repr(b))
        break
else:
    if len(actual) != len(pinned):
        print("length differs")
    else:
        print("no char diff")
# leader/explorer exact
print("leader  :", c1["leader"]["sha256"])
print("explorer:", c1["explorer"]["sha256"])
print("leader==9ab83b80...:", c1["leader"]["sha256"] == "9ab83b80e7993b4c78019e7945e3ca3482d1c00c28a01f65444bfd4b162f672b")
print("explorer==efb15f7223...:", c1["explorer"]["sha256"] == "efb15f7223546f1d25bda8ad5049ea378962406e6388d2358ceb5d3b32accc54")
