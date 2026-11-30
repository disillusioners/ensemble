#!/usr/bin/env python3
"""Re-derive the Phase 1b output-compactor corpus from git-resident originals.

SINGLE SOURCE OF TRUTH for the six §6.3 scrub classes. The corpus selection
(62 entries) is frozen in the committed manifest; this script re-reads each
entry's git-tracked source_path, applies the scrub patterns below BEFORE the
write, rewrites the corpus .txt files, and refreshes the manifest's stored
fields + scrub counters. Running it from any cwd must reproduce the committed
corpus byte-for-byte.

    python3 tests/benchmarks/build_output_corpus.py

Requires tiktoken 0.12.0 (already a harness dependency). Never writes outside
tests/benchmarks/fixtures/output_compactor/.
"""
from __future__ import annotations

import collections
import hashlib
import json
import os
import re
import sys

try:
    import tiktoken
except ImportError as exc:  # pragma: no cover - environment guard
    raise SystemExit("tiktoken 0.12.0 required (harness dependency)") from exc

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
CORPUS = os.path.join(ROOT, "tests", "benchmarks", "fixtures", "output_compactor")
MANIFEST = os.path.join(CORPUS, "manifest.json")
PATTERN_SET = "tc-p1b-output-compactor-scrub-v1"

# ---- scrub classes (tc-p1b-output-compactor-scrub-v1) -----------------------
IPV4 = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
CRED = re.compile(r"(?i)\b[a-z][a-z0-9+.\-]*://[^\s:/@]+:[^\s/@]+@")
SECRET_KW = (r"(?:api[_-]?key|apikey|secret|password|passwd|pwd|token|"
             r"private[_-]?key|credential|auth[_-]?token|access[_-]?key|client[_-]?secret)")
# Only a REAL assignment qualifies: `name = <secret-like value>`, never a
# `name: type` annotation and never a code expression such as `token = f(x)`.
SECRET = re.compile(
    r"(?i)\b" + SECRET_KW + r"\b\s*=\s*"
    r"(?:\"[^\"\n]{1,200}\"|'[^'\n]{1,200}'|[A-Za-z0-9_+\-/=]{16,})"
)
# Source-file extensions whose `path:line` references must NOT be read as ports.
_SOURCE_EXTS = ("py", "pyx", "pyi", "rs", "c", "h", "cpp", "cc", "go", "java",
                "ts", "tsx", "js", "jsx", "txt", "md", "sh", "json", "ya?ml",
                "sql", "tsv", "out", "log", "cfg", "ini", "toml", "html", "css",
                "diff", "patch", "xml", "csv")
FILEEXT = re.compile(r"(?i)\.(?:" + "|".join(_SOURCE_EXTS) + r")$")
HOSTPORT = re.compile(
    r"(?i)\b((?:[a-z0-9-]+\.)+[a-z]{2,}|localhost|(?:\d{1,3}\.){3}\d{1,3}):(\d{2,5})\b")
# P2 word-form: 'port' + whitespace/=/:/markdown separators + port number.
# The separator class excludes '",' so `("http://<host>:<port>", 200)` (an HTTP
# status, not a port) is not touched. `<port>` itself is fenced out.
PORT_KW = re.compile(r"(?i)(?<!<)\bport\b(?!>)([\s=:>*+\-]{1,6})(\d{2,5})\b")
# Orphan-host: a port following an ALREADY-scrubbed host-like placeholder.
# Restricted to host-like tags: <canonical-venv>:N / <abs-path>:N source-line
# anchors and `<host>, 2026-...` date fragments are NOT ports.
ORPH = re.compile(r"(<ipv4>|<host>|<pg-host>|<pg-port>|<cred-url>)(:\s*|\s*[+-]\s*)(\d{2,5})\b")
CLASSES = ("ipv4", "credential_url", "secret_assignment", "host_port",
           "word_form_port", "orphan_host_port")
# Audit-only detector (plan §6.3: absolute host paths and UUIDs are already
# clean). Not a scrub class — kept here so the rescan is non-vacuous: injecting
# a UUID into a scratch copy is reported, while the committed corpus stays 0.
UUID = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")


def _valid_ipv4(value: str) -> bool:
    try:
        return all(0 <= int(part) <= 255 for part in value.split("."))
    except ValueError:
        return False


def scrub(text: str) -> tuple[str, collections.Counter]:
    """Apply every §6.3 class BEFORE the write; return (text, hits)."""
    hits = collections.Counter()

    text, n = CRED.subn("<cred-url>", text)
    hits["credential_url"] = n

    def _host_port(match: re.Match) -> str:
        if FILEEXT.search(match.group(1)):
            return match.group(0)  # source `file.py:123`, not a port
        hits["host_port"] += 1
        return "<port>"

    text = HOSTPORT.sub(_host_port, text)

    text, n = SECRET.subn("<secret>", text)
    hits["secret_assignment"] = n

    def _ipv4(match: re.Match) -> str:
        if not _valid_ipv4(match.group(0)):
            return match.group(0)
        hits["ipv4"] += 1
        return "<ipv4>"

    text = IPV4.sub(_ipv4, text)

    def _word_port(match: re.Match) -> str:
        hits["word_form_port"] += 1
        return match.group(0)[: match.start(1) - match.start()] + match.group(1) + "<port>"

    text = PORT_KW.sub(_word_port, text)

    def _orphan(match: re.Match) -> str:
        hits["orphan_host_port"] += 1
        return match.group(1) + match.group(2) + "<port>"

    text = ORPH.sub(_orphan, text)
    return text, hits


def rescan(text: str) -> collections.Counter:
    """Independent re-scan with the SAME patterns; all classes must be 0."""
    return collections.Counter({
        "ipv4": sum(1 for m in IPV4.finditer(text) if _valid_ipv4(m.group(0))),
        "credential_url": len(CRED.findall(text)),
        "secret_assignment": len(SECRET.findall(text)),
        "host_port": sum(1 for m in HOSTPORT.finditer(text)
                         if not FILEEXT.search(m.group(1))),
        "word_form_port": len(PORT_KW.findall(text)),
        "orphan_host_port": len(ORPH.findall(text)),
        "uuid": len(UUID.findall(text)),
    })


def main() -> int:
    manifest = json.load(open(MANIFEST, encoding="utf8"))
    assert manifest.get("scrub_pattern_set") == PATTERN_SET
    enc_o = tiktoken.get_encoding("o200k_base")
    enc_c = tiktoken.get_encoding("cl100k_base")
    totals = collections.Counter()
    changed = []
    for entry in manifest["entries"]:
        src = os.path.join(ROOT, entry["source_path"])
        raw = open(src, "rb").read().decode("utf8", "replace")
        scrubbed, hits = scrub(raw)
        residual = rescan(scrubbed)
        bad = {k: v for k, v in residual.items() if v}
        if bad:
            raise SystemExit(f"RESIDUAL {bad} in {entry['source_path']}")
        totals.update(hits)
        data = scrubbed.encode("utf8")
        out = os.path.join(CORPUS, entry["file"])
        before = open(out, "rb").read() if os.path.exists(out) else None
        if before != data:
            changed.append(entry["file"])
        with open(out, "wb") as fh:
            fh.write(data)
        entry["stored_bytes"] = len(data)
        entry["stored_lines"] = scrubbed.count("\n") + 1
        entry["stored_tokens_o200k_base"] = len(enc_o.encode(scrubbed, disallowed_special=()))
        entry["stored_tokens_cl100k_base"] = len(enc_c.encode(scrubbed, disallowed_special=()))
        entry["sha256"] = hashlib.sha256(data).hexdigest()
        entry["scrub_hits"] = {k: hits[k] for k in CLASSES}
    manifest["scrub_classes"] = list(CLASSES)
    manifest["scrub_hits_replaced"] = {k: totals[k] for k in CLASSES}
    manifest["stored"] = {
        "files": len(manifest["entries"]),
        "bytes": sum(e["stored_bytes"] for e in manifest["entries"]),
        "tokens_o200k_base": sum(e["stored_tokens_o200k_base"] for e in manifest["entries"]),
        "tokens_cl100k_base": sum(e["stored_tokens_cl100k_base"] for e in manifest["entries"]),
    }
    with open(MANIFEST, "w", encoding="utf8") as fh:
        json.dump(manifest, fh, indent=2, ensure_ascii=False)
    print(f"entries={len(manifest['entries'])} changed={len(changed)} "
          f"hits={dict(totals)} stored={manifest['stored']}")
    for name in changed:
        print("  changed:", name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
