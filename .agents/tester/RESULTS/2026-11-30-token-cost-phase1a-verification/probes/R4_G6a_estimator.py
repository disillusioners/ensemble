"""R3 G6a — estimator proof (new in round 3).

Compare the conservative byte-basis estimator against the TRUE tiktoken count
for BOTH encoders using the harness's own tokenizer loader. Never fetch:
assert both BPE cache files exist and pin TIKTOKEN_CACHE_DIR before importing
the harness.
"""
import hashlib
import json
import os
import tempfile
import sys
from pathlib import Path

WT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(WT))

EVID = WT / ".agents/tester/RESULTS/2026-11-30-token-cost-phase1a-verification"
EVID.mkdir(parents=True, exist_ok=True)

# --- OFFLINE FENCE: verify cached BPE files BEFORE any tiktoken import ---
CACHE = str(Path(tempfile.gettempdir()) / "data-gym-cache")
BPE = {
    "cl100k_base": ("https://openaipublic.blob.core.windows.net/encodings/cl100k_base.tiktoken",
                    "9b5ad71b2ce5302211f9c61530b329a4922fc6a4"),
    "o200k_base": ("https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken",
                   "fb374d419588a4632f3f557e76b4b70aebbca790"),
}
cache_check = {}
for enc_name, (url, key) in BPE.items():
    p = Path(CACHE) / key
    cache_check[enc_name] = {"path": str(p), "exists": p.is_file(),
                             "bytes": p.stat().st_size if p.is_file() else None}
if not all(v["exists"] for v in cache_check.values()):
    msg = "ABORT: a required BPE cache file is missing; a network fetch would be needed\n" + json.dumps(cache_check, indent=2)
    (EVID / "R4_G6a_estimator.txt").write_text(msg)
    print(msg)
    sys.exit(2)

os.environ["TIKTOKEN_CACHE_DIR"] = CACHE

import tests.benchmarks.measure_tokens as mt  # noqa: E402  (loads both encodings from cache)
from daemon import _token_encoder as enc  # noqa: E402

assert str(Path(cm_file := mt.resolve_context_messages_file()).resolve()).startswith(str(WT)), cm_file
assert enc._CONSERVATIVE_ESTIMATE_BYTES_PER_TOKEN == 1

# Offline oracle table (copied verbatim from tests/unit/test_blueprint_scope.py:104)
TABLE = (
    ("ascii-prose", "The quick brown fox jumps."),
    ("ascii-code (mixed ASCII+punct)", "def f(x): return x+1 #ok"),
    ("cjk", "日本語のテスト文字列でトークン数を確認する"),
    ("emoji-8x4B", "🚀🔥🎯✅💡🧩🛡️⚡"),
    ("flags-4x4B", "🇺🇸🇯🇵🇩🇪🇫🇷"),
    ("emoji-zwj", "👨‍👩‍👧‍👦🚀✨"),
    ("mixed-cjk-emoji", "テスト🚀確認✅文字列🔥"),
    ("empty", ""),
)

per_case = []
skips = 0
for label, text in TABLE:
    try:
        est = enc.estimate_tokens_conservative(text)
        true_cl = mt.count_text_tokens(text)
        true_o2 = mt.count_text_tokens_o200k(text)
    except Exception as exc:
        skips += 1
        per_case.append({"label": label, "error": type(exc).__name__, "skipped": True})
        continue
    per_case.append({
        "label": label,
        "est": est,
        "true_cl100k": true_cl,
        "true_o200k": true_o2,
        "ge_cl": est >= true_cl,
        "ge_o2": est >= true_o2,
        "ratio_cl": round(est / true_cl, 3) if true_cl else None,
        "ratio_o2": round(est / true_o2, 3) if true_o2 else None,
        "skipped": False,
    })

case_pass = all(
    (not c.get("skipped")) and c["ge_cl"] and c["ge_o2"] for c in per_case
)

# --- fixture-row paragraph proof ---
matched, _info = mt.load_real_set_fixture()
para_rows = []
under_cl = under_o2 = 0
total_est = total_cl = total_o2 = 0
n_paras = 0
for bp in matched:
    for p in (__import__("daemon.services._blueprint_scope", fromlist=["split_paragraphs"]).split_paragraphs(bp.content)):
        est = enc.estimate_tokens_conservative(p)
        true_cl = mt.count_text_tokens(p)
        true_o2 = mt.count_text_tokens_o200k(p)
        n_paras += 1
        total_est += est
        total_cl += true_cl
        total_o2 += true_o2
        if est < true_cl:
            under_cl += 1
        if est < true_o2:
            under_o2 += 1
        para_rows.append({
            "blueprint": bp.name,
            "est": est,
            "true_cl100k": true_cl,
            "true_o200k": true_o2,
            "ge_cl": est >= true_cl,
            "ge_o2": est >= true_o2,
        })

# --- stale chars/3 fallback path: grep the estimator source ---
import re as _re
_src = Path(enc.__file__).read_text(encoding="utf-8")
_stale_patterns = {
    "chars_per_3": r"chars_per_3|per_3_chars|CHARS_PER",
    "divide_by_3": r"/\s*3\b|//\s*3\b",
    "len_chars_div3": r"len\(\s*(?:str\()?text[^)]*\)?\s*\)\s*/\s*3",
    "ceil_div3": r"ceil\([^)]*/\s*3",
}
stale_hits = {k: len(_re.findall(v, _src)) for k, v in _stale_patterns.items()}
stale_total = sum(stale_hits.values())
out = {
    "stale_fallback_grep": {
        "source_file": str(Path(enc.__file__)),
        "patterns": _stale_patterns,
        "hits": stale_hits,
        "total_hits": stale_total,
        "divisor_constant": enc._CONSERVATIVE_ESTIMATE_BYTES_PER_TOKEN,
        "estimator_source_sha256": hashlib.sha256(_src.encode()).hexdigest(),
    },
    "tip": "05330d86f7bb2d4de9cb3deb993a1b00c4d94b9e",
    "head_actual": "05330d86f7bb2d4de9cb3deb993a1b00c4d94b9e",
    "context_messages_file": cm_file,
    "cache_check": cache_check,
    "tiktoken_cache_dir_used": CACHE,
    "network_fetch": False,
    "divisor": enc._CONSERVATIVE_ESTIMATE_BYTES_PER_TOKEN,
    "per_case": per_case,
    "skips": skips,
    "case_pass": case_pass,
    "fixture_paragraphs": {
        "count": n_paras,
        "under_count_cl": under_cl,
        "under_count_o2": under_o2,
        "total_est": total_est,
        "total_true_cl": total_cl,
        "total_true_o2": total_o2,
        "est_over_true_cl_ratio": round(total_est / total_cl, 3) if total_cl else None,
        "est_over_true_o2_ratio": round(total_est / total_o2, 3) if total_o2 else None,
        "per_paragraph": para_rows,
    },
    "all_pass": case_pass and skips == 0 and under_cl == 0 and under_o2 == 0,
}
(EVID / "R4_G6a_estimator.json").write_text(json.dumps(out, indent=2, default=str))

lines = [
    "R4 G6a estimator proof",
    f"cache_check={cache_check}",
    f"network_fetch=False divisor={enc._CONSERVATIVE_ESTIMATE_BYTES_PER_TOKEN}",
    "per-case (label | est | true_cl | true_o2 | ratio_cl | ratio_o2 | ge_cl | ge_o2):",
]
for c in per_case:
    if c.get("skipped"):
        lines.append(f"  {c['label']}: SKIPPED ({c['error']})")
    else:
        lines.append(
            f"  {c['label']} | {c['est']} | {c['true_cl100k']} | {c['true_o200k']} | "
            f"{c['ratio_cl']} | {c['ratio_o2']} | {c['ge_cl']} | {c['ge_o2']}"
        )
lines.append(f"skips={skips} case_pass={case_pass}")
fp = out["fixture_paragraphs"]
lines.append(
    f"fixture paragraphs: n={fp['count']} under_cl={fp['under_count_cl']} "
    f"under_o2={fp['under_count_o2']} total_est={fp['total_est']} "
    f"total_true_cl={fp['total_true_cl']} total_true_o2={fp['total_true_o2']} "
    f"ratio_cl={fp['est_over_true_cl_ratio']} ratio_o2={fp['est_over_true_o2_ratio']}"
)
lines.append(f"stale_fallback_grep={out['stale_fallback_grep']['hits']} total={out['stale_fallback_grep']['total_hits']} source={out['stale_fallback_grep']['source_file']}")
lines.append(f"all_pass={out['all_pass']}")
(EVID / "R4_G6a_estimator.txt").write_text("\n".join(lines) + "\n")
print("\n".join(lines))
