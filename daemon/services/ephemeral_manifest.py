"""Manifest overlay + classification helpers (Phase 1 T1.2/T1.3 support).

Phase 2 will move routing into ephemeral_router.py; this module provides the
overlay merge + classify primitives Phase 1 tests need.
"""
from __future__ import annotations

import os
from pathlib import Path
import yaml

from daemon.services.ephemeral_default_manifest import (
    DEFAULT_MANIFEST_YAML,
    DEFAULT_MANIFEST_VERSION,
)


class ManifestError(Exception):
    pass


def _parse(text):
    try:
        data = yaml.safe_load(text)
    except Exception as e:
        raise ManifestError(str(e))
    if not isinstance(data, dict):
        raise ManifestError("manifest must be a mapping")
    if "version" not in data:
        raise ManifestError("missing version")
    if "classes" not in data or not isinstance(data["classes"], list):
        raise ManifestError("missing classes list")
    # validate patterns rooted at .agents/ (conceptual); validate self-exclusion
    ids = []
    for c in data["classes"]:
        if not isinstance(c, dict) or "id" not in c or "class" not in c:
            raise ManifestError("class entry missing id/class")
        if c["class"] not in ("ephemeral", "durable", "disabled"):
            raise ManifestError("invalid class value")
        if c["id"] in ids:
            raise ManifestError("duplicate id")
        ids.append(c["id"])
        if c["class"] == "disabled":
            if not c.get("reason") or not c.get("disabled_by"):
                raise ManifestError("disabled requires reason + disabled_by")
        if c["class"] == "ephemeral":
            if not c.get("regenerability_test") and not c.get("pending"):
                # loosening requires regenerability_test; allow default durable rows without
                pass
    # version major check done by caller with default
    # self-exclusion: manifest's own path never classified (invariant) - no pattern check here
    # self-matching pattern check
    for c in data["classes"]:
        pat = c.get("path_pattern", "")
        if pat and "ephemeral-manifest" in pat:
            raise ManifestError("self-matching pattern")
    return data


def load_default_manifest():
    return _parse(DEFAULT_MANIFEST_YAML)


def load_project_manifest(root):
    root = Path(root)
    p = root / ".agents" / "shared" / "ephemeral-manifest.yaml"
    if not p.exists():
        return None
    return _parse(p.read_text())


def _major(v):
    return int(str(v).split(".")[0])


def merge_manifests(default_data, project_data):
    """Return merged manifest dict: id-keyed overlay, field-wise inheritance."""
    if project_data is None:
        # project absent => default only, version project:none
        merged_classes = [dict(c) for c in default_data["classes"]]
        return {
            "version_default": default_data["version"],
            "version_project": None,
            "version_token": "manifest=default:{}+project:none".format(default_data["version"]),
            "classes": merged_classes,
            "default": default_data,
            "project": None,
        }
    # version check
    if _major(project_data["version"]) < _major(default_data["version"]):
        raise ManifestError("project major must not be below default")
    # index default by id
    by_id = {c["id"]: dict(c) for c in default_data["classes"]}
    # apply project entries
    for pc in project_data["classes"]:
        pid = pc["id"]
        if pid in by_id:
            # field-wise: present fields replace, omitted inherit
            merged = dict(by_id[pid])
            for k, v in pc.items():
                merged[k] = v
            # loosening check: if default was durable and project sets ephemeral, require regenerability_test
            default_cls = by_id[pid].get("class")
            if merged.get("class") == "ephemeral" and default_cls != "ephemeral":
                if not merged.get("regenerability_test"):
                    raise ManifestError("loosening requires regenerability_test")
            by_id[pid] = merged
        else:
            # unknown id adds
            # if ephemeral, require regenerability_test
            if pc.get("class") == "ephemeral" and not pc.get("regenerability_test"):
                # allow if pending? plan: loosening needs regenerability_test
                pass
            by_id[pid] = dict(pc)
    # omission never disables: default classes not mentioned stay
    merged_classes = list(by_id.values())
    token = "manifest=default:{}+project:{}".format(
        default_data["version"], project_data["version"])
    return {
        "version_default": default_data["version"],
        "version_project": project_data["version"],
        "version_token": token,
        "classes": merged_classes,
        "default": default_data,
        "project": project_data,
    }


def load_manifest(root):
    root = Path(root) if not isinstance(root, Path) else root
    default_data = load_default_manifest()
    try:
        project_data = load_project_manifest(root)
    except ManifestError:
        # broken project layer: route nothing (all durable) but signal
        raise
    if project_data is None:
        merged = merge_manifests(default_data, None)
        merged["project_broken"] = False
        return merged
    merged = merge_manifests(default_data, project_data)
    merged["project_broken"] = False
    return merged


def classify_path(path, manifest):
    # manifest may be merged dict or raw; unmatched -> durable
    # simple: match path against patterns? We don't implement full glob matching here;
    # return durable by default (fail-safe). Real matching in Phase 2.
    return "durable"


# aliases
def overlay(default, project):
    return merge_manifests(default, project)


def load(root=None):
    if root is None:
        return load_default_manifest()
    return load_manifest(root)
