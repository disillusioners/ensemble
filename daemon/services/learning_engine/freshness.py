"""Artifact freshness comparison (HOME-independent) — P1 pack Leg 6.

The committed artifacts are generated with the REAL install reachable
(``$HOME/agents-ensemble/releases/current``). A run under a fake HOME
cannot reach the install, so the install-derived row degrades to
``not-verified``. The COMPARISON must therefore be HOME-independent:

* install REACHABLE on both sides  -> STRICT comparison (every artifact,
  timestamps stripped from JSON);
* install NOT reachable           -> NORMALIZED comparison: the
  install-derived fields are replaced by a constant on BOTH sides and the
  fields that were normalized are PRINTED (never a silent pass, never a
  false diff).

Only the COMPARISON changes; the artifact content is unchanged.

GUARANTEE (stated precisely, 1b): the NORMALIZING path proves SELF-CONSISTENCY
— that the artifact matches its OWN recorded digest.  It does NOT prove
AUTHENTICITY: a payload tampered together with a recomputed digest still
compares IDENTICAL, and no digest shipped beside the data can prevent that.
The AUTHENTICITY check is the STRICT path, which re-reads the live install.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

#: the one registry row whose content is derived from the live install
INSTALL_DERIVED_INSTANCE = "tool_usage.artifacts"

ARTIFACTS = ("registry.json", "census.json", "self_audit.json", "seed_diff.md")

#: fields normalized when the install is unreachable
NORMALIZED_REGISTRY_FIELDS = ("effective_value", "observed_default", "not_verified",
                               "verification_state", "agreement", "reachable", "confidence")
NORMALIZED_SELF_AUDIT_FIELDS = ("verified_at_read_site", "inferred_only", "not_verified",
                                 "identity_holds")

_MARK = "<install-derived:normalized>"


def _strip_timestamps(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _strip_timestamps(v) for k, v in obj.items() if k != "timestamp"}
    if isinstance(obj, list):
        return [_strip_timestamps(v) for v in obj]
    return obj


def _normalize_registry(reg: Any) -> Any:
    if not isinstance(reg, list):
        return reg
    out = []
    for row in reg:
        if isinstance(row, dict) and row.get("instance_id") == INSTALL_DERIVED_INSTANCE:
            row = dict(row)
            for f in NORMALIZED_REGISTRY_FIELDS:
                row[f] = _MARK
        out.append(row)
    return out


def _normalize_self_audit(aud: Any) -> Any:
    if not isinstance(aud, dict):
        return aud
    aud = json.loads(json.dumps(aud))
    sa = aud.get("self_audit")
    if isinstance(sa, dict):
        for f in NORMALIZED_SELF_AUDIT_FIELDS:
            if f in sa:
                sa[f] = _MARK
    return aud


def _normalize_seed_diff(text: str) -> str:
    """Drop every LINE that mentions the install-derived instance.

    The install's reachability changes BOTH the per-row evidence line AND
    the PROVISIONAL -> CONFIRMED membership, so the instance's lines are
    REMOVED from both sides (never rewritten to different constants, which
    would leave the two sides different).
    """
    return "\n".join(l for l in text.splitlines() if INSTALL_DERIVED_INSTANCE not in l)


def _load(path: Path) -> Any:
    if path.name == "seed_diff.md":
        return path.read_text()
    return json.loads(path.read_text())


def _normalize(name: str, payload: Any) -> Any:
    if name == "registry.json":
        return _normalize_registry(payload)
    if name == "self_audit.json":
        return _normalize_self_audit(payload)
    if name == "seed_diff.md":
        return _normalize_seed_diff(payload)
    return payload


def install_tamper_findings(reg: Any) -> list:
    """Self-consistency check of the install-derived row (item 1).

    The row carries a self-describing digest of its stored payload
    (``observed_default`` -> ``sha256:<12 hex>``).  A tampered payload
    breaks that digest, so the normalizing mode STILL detects tampering
    instead of masking it.
    """
    import hashlib
    import re
    findings = []
    if not isinstance(reg, list):
        return findings
    for row in reg:
        if not isinstance(row, dict) or row.get("instance_id") != INSTALL_DERIVED_INSTANCE:
            continue
        obs = str(row.get("observed_default") or "")
        m = re.search(r"sha256:([0-9a-f]{12})", obs)
        if not m:
            if row.get("verification_state") == "verified-at-read-site":
                findings.append("install row claims verified-at-read-site but carries no payload digest")
            continue
        payload = row.get("effective_value")
        if payload is None:
            continue  # the fresh side has no install payload (unreachable)
        # 1a: the digest covers the VERSION (the observed_default prefix) AND
        # the payload, so a version-only edit is detected too.
        version = obs.split(" sha256:")[0]
        actual = hashlib.sha256(
            (version + "\x00" + str(payload)).encode("utf-8", "replace")
        ).hexdigest()[:12]
        if actual != m.group(1):
            findings.append("install row digest mismatch (recorded %s, actual %s)" % (m.group(1), actual))
    return findings


def install_reachable(reg: Any) -> bool:
    if not isinstance(reg, list):
        return False
    for row in reg:
        if isinstance(row, dict) and row.get("instance_id") == INSTALL_DERIVED_INSTANCE:
            return row.get("verification_state") == "verified-at-read-site"
    return False


def compare_artifacts(committed_dir: str, fresh_dir: str) -> dict:
    """Compare the committed artifacts with a fresh regeneration.

    Returns a dict: ``{"strict": bool, "identical": bool, "diffs": [...],
    "normalized_fields": [...], "install_reachable": bool}``.
    """
    cdir = Path(committed_dir)
    fdir = Path(fresh_dir)
    committed_reg = _load(cdir / "registry.json")
    fresh_reg = _load(fdir / "registry.json")
    strict = install_reachable(committed_reg) and install_reachable(fresh_reg)
    normalized_fields: list[str] = []
    diffs: list[str] = []
    tamper = install_tamper_findings(committed_reg) + install_tamper_findings(fresh_reg)
    if tamper:
        diffs.append("registry.json:TAMPER")
    for name in ARTIFACTS:
        c = _load(cdir / name)
        f = _load(fdir / name)
        if strict:
            if name == "seed_diff.md":
                if c != f:
                    diffs.append(name)
            else:
                if _strip_timestamps(c) != _strip_timestamps(f):
                    diffs.append(name)
        else:
            if name == "registry.json":
                normalized_fields.append("registry.json:" + INSTALL_DERIVED_INSTANCE + ".{" +
                                         ",".join(NORMALIZED_REGISTRY_FIELDS) + "}")
                normalized_fields.append("self_audit.json:self_audit.{" +
                                         ",".join(NORMALIZED_SELF_AUDIT_FIELDS) + "}")
                normalized_fields.append("seed_diff.md:" + INSTALL_DERIVED_INSTANCE)
            c = _normalize(name, c)
            f = _normalize(name, f)
            if name == "seed_diff.md":
                if c != f:
                    diffs.append(name)
            else:
                if _strip_timestamps(c) != _strip_timestamps(f):
                    diffs.append(name)
    return {
        "strict": strict,
        "identical": not diffs,
        "diffs": diffs,
        "tamper": tamper,
        "normalized_fields": normalized_fields,
        "install_reachable": install_reachable(fresh_reg),
    }


def render(result: dict) -> str:
    lines = []
    if result["strict"]:
        lines.append("FRESHNESS: strict comparison (install reachable on both sides) — "
                     "the strict path re-reads the live install and is the AUTHENTICITY check")
    else:
        lines.append("FRESHNESS: install UNREACHABLE — normalized fields: " +
                     ", ".join(result["normalized_fields"]))
        lines.append("FRESHNESS: guarantee = SELF-CONSISTENCY (the artifact matches its own "
                     "recorded digest); NOT authenticity — the strict path, which re-reads the "
                     "live install, is the authenticity check")
    if result.get("tamper"):
        lines.append("FRESHNESS: TAMPER DETECTED: " + "; ".join(result["tamper"]))
    if result["identical"]:
        lines.append("FRESHNESS: IDENTICAL")
    else:
        lines.append("FRESHNESS: DIFFERS: " + ", ".join(result["diffs"]))
    return "\n".join(lines)
