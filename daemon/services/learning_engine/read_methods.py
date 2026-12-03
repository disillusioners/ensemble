"""Readers R1-R7 producing registry rows (P1 T1.2-T1.7). Read-only."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

from .schema import make_row, compute_agreement


# I3: readers are anchored to the RESOLVED PROJECT ROOT (the tree this
# module lives in), NEVER the cwd — a foreign cwd cannot produce a
# verified read against a foreign tree.
PROJECT_ROOT = Path(__file__).resolve().parents[3]


def _try_import_settings():
    try:
        from daemon.services import settings_service as ss
        return ss
    except Exception:
        return None


def read_managed_key(key: str) -> dict[str, Any]:
    ss = _try_import_settings()
    if ss is None:
        raise RuntimeError("settings_service unavailable")
    if key not in ss.MANAGED_KEYS:
        raise ss.UnknownManagedKeyError(key)
    try:
        res = ss.resolve(key, None, None)
    except Exception:
        res = {"value": None, "source": "unknown"}
    return res


def _read_meta_flag(agent: str, flag: str):
    path = PROJECT_ROOT / "agents" / agent / "meta.json"
    if not path.exists():
        return None, "missing %s" % path
    try:
        with open(path, "rb") as fh:
            raw = fh.read(10 * 1024 * 1024 + 1)  # N5: TRUE pre-read cap
        if len(raw) > 10 * 1024 * 1024:
            return None, "meta.json exceeds 10 MB cap"
        data = json.loads(raw)
    except Exception as e:
        return None, "unreadable %s: %s" % (path, e)
    return bool(data.get(flag, False)), ""


def _grep_count(pattern: str, paths: list, exclude: list = None) -> tuple:
    """Return (total_hits, call_site_hits, command)."""
    exclude = exclude or []
    # I3: execute against the anchored PROJECT_ROOT, but RECORD the
    # relative form so the artifact stays host-path-free and the command
    # is verbatim-runnable from the project root.
    cmd = ["grep", "-rIn", "--include=*.py", pattern] + [str(PROJECT_ROOT / pth) for pth in paths]
    recorded_rel = ["grep", "-rIn", "--include=*.py", pattern] + list(paths)
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except Exception as e:
        return 0, 0, "grep failed: %s" % e
    raw_lines = [l for l in out.stdout.splitlines() if l.strip()]
    lines = []
    for l in raw_lines:
        pth = l.split(":", 1)[0]
        if "__pycache__" in pth:
            continue
        if any(e in pth for e in exclude):
            continue
        lines.append(l)
    calls = 0
    in_docstring = False
    for l in lines:
        parts = l.split(":", 2)
        text = parts[2] if len(parts) >= 3 else l
        stripped = text.strip()
        if '"""' in stripped or "'''" in stripped:
            in_docstring = not in_docstring
            continue
        if in_docstring:
            continue
        if stripped.startswith("#"):
            continue
        if "def " in stripped:
            continue
        if (pattern + "(") not in stripped:
            continue
        calls += 1
    recorded = " ".join(recorded_rel)
    if exclude:
        recorded += " | grep -v " + " | grep -v ".join(exclude)
    return len(lines), calls, recorded


def build_registry(engine=None) -> list:
    """Build the registry rows. ``engine`` is caller-supplied (B2-a): a
    caller with a live read-only engine may pass it so the pok_gate row
    becomes verifiable; the default None keeps the row not-verified."""
    rows = []

    # Instance 1: pok_gate.semantic_enforcement (R2)
    eff_val = None
    eff_state = "unknown"
    nv = "live DB unreachable"
    ver = "not-verified"
    if engine is not None:
        try:
            from daemon.tools.pok import read_gate_switches
            se, _ = read_gate_switches(engine)
            eff_val = se
            eff_state = "off" if se is False else ("on" if se is True else "unknown")
            nv = ""
            ver = "verified-at-read-site"
        except Exception:
            pass
    row = make_row(
        instance_id="pok_gate.semantic_enforcement",
        declared_at="daemon/services/settings_service.py:813",
        read_site="daemon/tools/pok.py:237",
        read_method_id="R2",
        declared_read_method_id="R1",
        reachable=eff_val is not None,
        observed_default=False,
        effective_value=eff_val,
        gate_effective_state=eff_state,
        has_gate=True,
        provisional_subtype="S-OFF",
        fix_class="flip a DB row (settings:write)",
        verification_state=ver,
        confidence="HIGH" if ver == "verified-at-read-site" else "MEDIUM",
        what_it_would_enable="POK write gate refuses on S2/S3",
        what_it_costs="changes fail-closed posture",
        what_depends_on_it="pok_service._consult_gate",
        not_verified=nv,
        declared_value="False",
        zero_semantics="False = shadow/advisory (gate not enforcing)",
        switch_set=["pok_gate.softmax_tightening"],
        enabling_sequence=["set DB row True via settings:write"],
        enabling_actor="operator",
    )
    row["agreement"] = compute_agreement(row)
    rows.append(row)

    # Instance 2: limits.metrics_enabled (R1)
    eff_val2 = None
    eff_state2 = "unknown"
    nv2 = "managed key read unavailable"
    ver2 = "not-verified"
    try:
        ss = _try_import_settings()
        if ss is not None:
            res = ss.resolve("limits.metrics_enabled", None, None)
            eff_val2 = res.get("value")
            eff_state2 = "off" if eff_val2 is False else ("on" if eff_val2 is True else "unknown")
            nv2 = ""
            ver2 = "verified-at-read-site"
    except Exception:
        pass
    row2 = make_row(
        instance_id="limits.metrics_enabled",
        declared_at="daemon/services/settings_service.py:550",
        read_site="daemon/services/metrics_census.py:355",
        read_method_id="R1",
        declared_read_method_id="R4",
        reachable=eff_val2 is not None,
        observed_default=False,
        effective_value=eff_val2,
        gate_effective_state=eff_state2,
        has_gate=True,
        provisional_subtype="S-OFF",
        fix_class="flip a key (not a door flip)",
        verification_state=ver2,
        confidence="HIGH" if ver2 == "verified-at-read-site" else "MEDIUM",
        what_it_would_enable="metrics collection door",
        what_it_costs="enables collection",
        what_depends_on_it="metrics_listener",
        not_verified=nv2,
        declared_value="False",
        zero_semantics="False = unoverridden default",
        switch_set=[],
        enabling_sequence=["flip managed key"],
        enabling_actor="operator",
    )
    row2["agreement"] = compute_agreement(row2)
    rows.append(row2)

    # Instance 3: skill-keeper skill_injection (R6) — real meta.json read
    flag, reason3 = _read_meta_flag("skill-keeper", "skill_injection")
    eff_val3 = flag if flag is not None else None
    eff_state3 = "not-applicable"
    nv3 = "" if flag is not None else reason3
    ver3 = "verified-at-read-site" if flag is not None else "not-verified"
    row3 = make_row(
        instance_id="skill-keeper.skill_injection",
        declared_at="daemon/registry.py:377",
        read_site="daemon/registry.py:377",
        read_method_id="R6",
        declared_read_method_id="R7",
        reachable=flag is not None,
        observed_default=False,
        effective_value=eff_val3,
        gate_effective_state=eff_state3,
        has_gate=False,
        provisional_subtype="S-OFF",
        fix_class="flip the lane switch (operator decision)",
        verification_state=ver3,
        confidence="MEDIUM",
        what_it_would_enable="A/B strategy",
        what_it_costs="lane enabled",
        what_depends_on_it="skill_evolution_service",
        not_verified="" if ver3 == "verified-at-read-site" else (nv3 or "evolution_lane_enabled=False (daemon/config.py:6819)"),
        declared_value="absent (no key)",
        zero_semantics="absent = gate not granted",
        switch_set=["ENSEMBLE_SKILL_EVOLUTION_ENABLED"],
        enabling_sequence=["grant skill_injection meta flag", "enable lane"],
        enabling_actor="operator",
    )
    # agreement: zero-semantics-aware join (compute_agreement handles the
    # "absent = gate not granted" ≡ False case)
    row3["agreement"] = compute_agreement(row3)
    rows.append(row3)

    # Instance 4: POK embedding mint hook (R7) — real grep
    total, calls, cmd = _grep_count("ensure_embedding", ["daemon/"], exclude=["read_methods.py"])
    nv4 = "grep: %d hits, %d call sites; cmd=%s" % (total, calls, cmd)
    ver4 = "verified-at-read-site"
    row4 = make_row(
        instance_id="pok.embedding_mint_hook",
        declared_at="daemon/services/pok_service.py:1498",
        read_site="daemon/services/pok_service.py:1498",
        read_method_id="R7",
        declared_read_method_id="R1",
        reachable=True,
        observed_default="grep: %d hits, %d call sites; cmd=%s" % (total, calls, cmd),
        effective_value=calls,
        gate_effective_state="not-applicable",
        has_gate=False,
        provisional_subtype="S-UNCALLED",
        fix_class="wire a caller or retire with disclosure",
        verification_state=ver4,
        confidence="HIGH",
        what_it_would_enable="embedding minting",
        what_it_costs="caller wire",
        what_depends_on_it="pok_service",
        not_verified="",
        declared_value="defined",
        zero_semantics="n/a (not a switch)",
        switch_set=[],
        enabling_sequence=["add caller"],
        enabling_actor="developer",
    )
    row4["agreement"] = "unreadable"
    rows.append(row4)

    # Instance 5: last_verified no-op echo (R7) — real grep
    total5, calls5, cmd5 = _grep_count("last_verified", ["daemon/repositories/pok/repository.py"])
    nv5 = "grep: %d hits, %d call sites; cmd=%s" % (total5, calls5, cmd5)
    ver5 = "verified-at-read-site"
    row5 = make_row(
        instance_id="pok.last_verified_echo",
        declared_at="daemon/repositories/pok/models.py:375",
        read_site="daemon/repositories/pok/repository.py:1034",
        read_method_id="R7",
        declared_read_method_id="R1",
        reachable=True,
        observed_default=("grep: %d hits, %d call sites; cmd=%s"
                          "; scope=daemon/repositories/pok/repository.py only — "
                          "0 call sites is scoped to this command's file, NOT 'never called'; "
                          "stamp_last_verified has one real caller at daemon/services/pok_service.py:584"
                          % (total5, calls5, cmd5)),
        effective_value=calls5,
        gate_effective_state="not-applicable",
        has_gate=False,
        provisional_subtype="S-DEGENERATE",
        fix_class="change the signal definition (not a flip)",
        verification_state=ver5,
        confidence="HIGH",
        what_it_would_enable="real verification timestamp",
        what_it_costs="signal redefinition",
        what_depends_on_it="pok repository",
        not_verified="",
        declared_value="echo",
        zero_semantics="echo = decorative",
        switch_set=[],
        enabling_sequence=["redefine signal"],
        enabling_actor="developer",
    )
    row5["agreement"] = "unreadable"
    rows.append(row5)

    # Instance 6: tool-usage artifacts (R5) — resolve releases/current
    # B8: default release root is $HOME/agents-ensemble/releases (no
    # user-path literal in the tree); ENSEMBLE_RELEASES_DIR overrides.
    releases_root = os.environ.get(
        "ENSEMBLE_RELEASES_DIR", str(Path.home() / "agents-ensemble" / "releases")
    )
    artifact_path = Path(releases_root)
    allowlists = None
    nv6 = "install artifact unreadable"
    ver6 = "not-verified"
    release_read = ""
    try:
        # PREFER the `current` symlink; no directory-listing fallback (a
        # sorted(iterdir())[-1] can silently pick a non-current release).
        current = artifact_path / "current"
        if not current.exists():
            nv6 = "releases/current missing (fail-soft to not-verified)"
            cur = None
        else:
            resolved = current.resolve()
            cur = resolved / "tool-usage-artifacts" / "tool-weights.json"
            release_read = resolved.name
        if cur is not None and cur.exists():
            allowlists = cur.read_text()
            # self-describing digest of the STORED payload so the artifact can
            # be tamper-checked even when the install is unreachable
            import hashlib
            # 1a: the digest covers the VERSION as well as the payload, so a
            # version-only edit breaks it and is DETECTED.
            digest12 = hashlib.sha256(
                (release_read + "\x00" + allowlists).encode("utf-8", "replace")
            ).hexdigest()[:12]
            release_read = (release_read + " sha256:" + digest12) if release_read else ("sha256:" + digest12)
            nv6 = ""
            ver6 = "verified-at-read-site"
    except Exception as e:
        nv6 = "artifact read failed: %s" % e
    row6 = make_row(
        instance_id="tool_usage.artifacts",
        declared_at="scripts/upgrade/stage.sh:503",
        read_site="daemon/services/tool_usage_digest.py:107",
        read_method_id="R5",
        declared_read_method_id="R7",
        reachable=allowlists is not None,
        observed_default=release_read.split("/")[-1] if release_read else "",
        effective_value=allowlists,
        gate_effective_state="not-applicable",
        has_gate=False,
        provisional_subtype="S-SET-BUT-SOURCELESS",
        fix_class="fix the producer of the weights artifact",
        verification_state=ver6,
        confidence="HIGH" if ver6 == "verified-at-read-site" else "MEDIUM",
        what_it_would_enable="tool weights",
        what_it_costs="producer fix",
        what_depends_on_it="tool_usage_digest",
        not_verified=nv6,
        declared_value="shipped",
        zero_semantics="empty = sourceless",
        switch_set=[],
        enabling_sequence=["fix producer"],
        enabling_actor="developer",
    )
    row6["agreement"] = compute_agreement(row6)
    rows.append(row6)

    # Instance 7: snapshot_create_enabled (R3) — not-verified
    row7 = make_row(
        instance_id="snapshot_create_enabled",
        declared_at="daemon/constants.py:724",
        read_site="daemon/tools/snapshot_tools.py:480",
        read_method_id="R3",
        declared_read_method_id="R7",
        reachable=False,
        observed_default=False,
        effective_value=None,
        gate_effective_state="unknown",
        has_gate=False,
        provisional_subtype="S-SET-BUT-SOURCELESS",
        fix_class="fix the producers; setting is global",
        verification_state="not-verified",
        confidence="MEDIUM",
        what_it_would_enable="snapshot creation",
        what_it_costs="producer fix",
        what_depends_on_it="snapshot_tools",
        not_verified="live DB unreachable; per-project tuning does nothing (global)",
        declared_value="False",
        zero_semantics="False = fail-closed",
        switch_set=[],
        enabling_sequence=["fix producers"],
        enabling_actor="developer",
    )
    row7["agreement"] = compute_agreement(row7)
    rows.append(row7)

    # Instance 8: warm/cold receipt not persisted (R8) — not-verified
    row8 = make_row(
        instance_id="snapshot.warm_cold_receipt",
        declared_at="daemon/tools/snapshot_tools.py:752",
        read_site="daemon/tools/snapshot_tools.py:1068",
        read_method_id="R8",
        declared_read_method_id="R7",
        reachable=True,
        observed_default=None,
        effective_value=None,
        gate_effective_state="not-applicable",
        has_gate=False,
        provisional_subtype="S-UNPERSISTED",
        fix_class="add a column / metadata key",
        verification_state="not-verified",
        confidence="HIGH",
        what_it_would_enable="cold-leg persistence",
        what_it_costs="column addition",
        what_depends_on_it="snapshot_tools",
        not_verified="cold leg not persisted; no read site for cold receipt",
        declared_value="rendered",
        zero_semantics="n/a",
        switch_set=[],
        enabling_sequence=["add column"],
        enabling_actor="developer",
    )
    row8["agreement"] = "unreadable"
    rows.append(row8)

    return rows
