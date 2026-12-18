import os
NODES = "/home/nea/ensemble-src-wt-tool-pairing-empty-id/.agents/shared/planning/tool-pairing-empty-id/research/base-collected-nodes.txt"
OUT = "/home/nea/.ens-scratch/tool-pairing-empty-id/shards"
TARGET = 3300  # nodes per shard (house calibration)

with open(NODES) as f:
    nodes = [ln.strip() for ln in f if ln.strip()]

# group by file (part before ::)
from collections import OrderedDict
files = OrderedDict()
for n in nodes:
    f = n.split("::", 1)[0]
    files.setdefault(f, []).append(n)

# bundle files into shards targeting ~TARGET nodes
shards = []
cur = []
cur_n = 0
for f, ids in files.items():
    if cur and cur_n + len(ids) > TARGET and cur_n >= 1000:
        shards.append(cur)
        cur = []
        cur_n = 0
    cur.append((f, ids))
    cur_n += len(ids)
if cur:
    shards.append(cur)

# write shard files (one node id per line)
for i, sh in enumerate(shards):
    path = os.path.join(OUT, f"shard_{i:03d}.txt")
    with open(path, "w") as fh:
        for f, ids in sh:
            for nid in ids:
                fh.write(nid + "\n")
    print(f"shard_{i:03d}: {sum(len(ids) for _,ids in sh)} nodes, {len(sh)} files")

print("total shards:", len(shards))
print("total nodes:", sum(sum(len(ids) for _,ids in sh) for sh in shards))
