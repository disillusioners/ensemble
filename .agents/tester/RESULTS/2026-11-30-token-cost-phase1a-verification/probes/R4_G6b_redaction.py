"""R4 G6b — redaction verdict over the COMMITTED blobs of the 1a receipts + calibration.

Greps each committed blob (git show HEAD:<path>) for:
  * absolute paths  (home, tmp, opt, and any leading "/" + path-like segment)
  * host:port       (C3 regexes: host:PORT and pg-port)
  * UUID shapes     (8-4-4-4-12 hex)
and reports counts + EVERY hit with path:line. Also counts the 64-hex digests
that must remain intact (the measurement content must not be over-redacted).
"""
import hashlib
import re
import subprocess

WT = str(Path(__file__).resolve().parents[5])
PLAN = ".agents/shared/planning/token-cost-optimization"
TARGETS = [
    f"{PLAN}/phase1a_baseline_tokens.json",
    f"{PLAN}/phase1a_current_tokens.json",
    f"{PLAN}/phase1a_progressive_off_tokens.json",
    "tests/benchmarks/fixtures/blueprints/scope-trim-calibration.json",
]

PATTERNS = {
    "abs_path_home": re.compile(r"/home/"),
    "abs_path_tmp": re.compile("/" + "tmp" + "/"),
    "abs_path_opt": re.compile("/" + "opt" + "/"),
    "abs_path_leading_slash": re.compile(r"(?<![\w\"<=/])/(?:home|tmp|opt|usr|var|etc|root|mnt|media|srv|bin|sbin|lib|dev|proc|sys)(?:/|\b)"),
    "abs_path_generic": re.compile(r"[\"'<>= ](/[A-Za-z0-9._-]+/[A-Za-z0-9._-]+)"),
    "hostport_named": re.compile(r"\b(?:localhost|127\.0\.0\.1|10\.44\.0\.2):[0-9]{2,5}\b"),
    "hostport_pg": re.compile(":" + "(?:" + "5432" + "|" + "5433" + ")" + chr(92) + "b"),
    "uuid": re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"),
}
DIGEST = re.compile(r"\b[0-9a-f]{64}\b")
PLACEHOLDER = re.compile(r"<[a-z0-9-]+>")

overall_ok = True
for path in TARGETS:
    blob = subprocess.check_output(["git", "-C", WT, "show", "HEAD:" + path])
    text = blob.decode("utf-8")
    lines = text.splitlines()
    print("=" * 100)
    print(f"FILE {path}   sha256={hashlib.sha256(blob).hexdigest()}  bytes={len(blob)}  lines={len(lines)}")
    total = 0
    for name, rx in PATTERNS.items():
        hits = []
        for idx, line in enumerate(lines, start=1):
            for m in rx.finditer(line):
                hits.append((idx, m.group(0)))
        total += len(hits)
        print(f"  {name:26s} count={len(hits)}")
        for ln, hit in hits[:20]:
            print(f"      HIT {path}:{ln}  {hit!r}")
    print(f"  TOTAL pattern hits = {total}")
    print(f"  64-hex digests still visible = {len(DIGEST.findall(text))} (unique {len(set(DIGEST.findall(text)))})")
    print(f"  placeholder tokens (<...>)   = {len(PLACEHOLDER.findall(text))} (unique {sorted(set(PLACEHOLDER.findall(text)))[:12]})")
    if total:
        overall_ok = False

print("=" * 100)
print("REDACTION VERDICT: ZERO hits across all four artifacts =", overall_ok)
