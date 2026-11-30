"""R4 G6b — AC11 stamp shape + per-receipt stamping rule.

Reads the COMMITTED blobs of the three 1a receipts and reports the exact
stamp keys/values; cross-checks context_messages_sha256 against the module
sha at the tree each receipt claims to have measured; asserts no absolute
path appears in any stamp value.
"""
import hashlib
import json
import pathlib
import subprocess

WT = Path(__file__).resolve().parents[5]
PLAN = ".agents/shared/planning/token-cost-optimization"
RECEIPTS = [f"{PLAN}/phase1a_baseline_tokens.json",
            f"{PLAN}/phase1a_current_tokens.json",
            f"{PLAN}/phase1a_progressive_off_tokens.json"]

STAMP_KEYS = ["context_messages_module_path", "context_messages_sha256",
              "tree_under_test_is_worktree", "import_guard_passed",
              "encodings", "primary_encoding", "mode", "blueprint_legs_progressive",
              "scope_switch", "scope_query_sha256", "scope_query_source",
              "scope_query_chars", "fixture_sha256", "corpus_manifest_sha256",
              "calibration_sha256", "tiktoken_version", "python",
              "scope_constants_source", "scope_constants_selfcheck",
              "import_guard_expected_prefix", "import_guard_stale_prefixes"]

ABS = ("/home/", "/" + "tmp" + "/", "/" + "opt" + "/", "/usr/", "/" + "var" + "/", "/etc/", "/" + "root" + "/")


def blob_sha(path):
    return hashlib.sha256(subprocess.check_output(
        ["git", "-C", str(WT), "show", "HEAD:" + path])).hexdigest()


module_at = {c: blob_sha_of(f"{c}:daemon/services/context_messages.py")
             for c in ()}  # placeholder, filled below


def blob_sha_of(spec):
    return hashlib.sha256(subprocess.check_output(
        ["git", "-C", str(WT), "show", spec])).hexdigest()


print("module sha at HEAD (tip 05330d86)      :", blob_sha_of("HEAD:daemon/services/context_messages.py"))
print("module sha at base 10f4a0261           :", blob_sha_of("10f4a0261:daemon/services/context_messages.py"))
print("module sha at working tree file        :",
      hashlib.sha256((WT / "daemon/services/context_messages.py").read_bytes()).hexdigest())
print()

for path in RECEIPTS:
    data = json.loads(subprocess.check_output(["git", "-C", str(WT), "show", "HEAD:" + path]))
    b = data["basis_1a"]
    print("=" * 96)
    print("RECEIPT", path.split("/")[-1], " sha256 =", blob_sha(path))
    for key in STAMP_KEYS:
        if key in b:
            print(f"   {key:34s} = {json.dumps(b[key], sort_keys=True)}")
    extra = sorted(set(b) - set(STAMP_KEYS))
    if extra:
        print("   other basis_1a keys:", extra)
    stamped = b.get("context_messages_sha256")
    path_field = str(b.get("context_messages_module_path"))
    is_wt = b.get("tree_under_test_is_worktree")
    print("   -> stamped module sha :", stamped)
    print("   -> path field         :", path_field,
          "| repo-relative =", not path_field.startswith("/"))
    print("   -> absolute-path substrings in stamp values:",
          [tok for tok in ABS if any(tok in str(v) for v in b.values())] or "NONE")
    if is_wt is True:
        expected = blob_sha_of("HEAD:daemon/services/context_messages.py")
        print("   -> cross-check vs TIP module sha  :", "MATCH" if stamped == expected else "MISMATCH")
    else:
        expected = blob_sha_of("10f4a0261:daemon/services/context_messages.py")
        print("   -> cross-check vs BASE module sha :", "MATCH" if stamped == expected else "MISMATCH")
    print("   -> import_guard_passed present    :", "import_guard_passed" in b, "value =", b.get("import_guard_passed"))
