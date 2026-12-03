"""Registry row schema + validator (P1 T1.1).

24 columns = 17 base (§2.1) + 7 AMD-12 named columns. The base ``effective_state``
column is renamed to ``gate_effective_state`` per D1.4's two-column split
(``has_gate`` + ``gate_effective_state``); see the report's ambiguity note.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

# Base 17 columns (§2.1), with `effective_state` mapped to `gate_effective_state`
# per D1.4. Total stays 17 by renaming, not adding.
# observed_default GRAMMAR (N8 — no 25th column; AC1 pins 24):
#   str        -> either the observed default value rendered, or a
#                 method-evidence string of the form
#                 "grep: <hits> hits, <calls> call sites; cmd=<cmd>" (R7)
#                 or the release basename (R5 provenance, e.g. "v0.32.10")
#   bool/None  -> the observed default value, or unset
# The column is typed Any; a reader must treat a str starting with
# "grep:" as method evidence, not as a default value.
BASE_COLUMNS: tuple[str, ...] = (
    "instance_id",
    "declared_at",
    "read_site",
    "read_method_id",
    "reachable",
    "observed_default",
    "effective_value",
    "gate_effective_state",   # was `effective_state` in §2.1; renamed per D1.4
    "has_gate",
    "provisional_subtype",
    "fix_class",
    "verification_state",
    "confidence",
    "what_it_would_enable",
    "what_it_costs",
    "what_depends_on_it",
    "not_verified",
)

AMD12_COLUMNS: tuple[str, ...] = (
    "declared_value",
    "declared_read_method_id",
    "agreement",
    "zero_semantics",
    "switch_set",
    "enabling_sequence",
    "enabling_actor",
)

COLUMNS: tuple[str, ...] = BASE_COLUMNS + AMD12_COLUMNS
if len(COLUMNS) != 24:
    raise ValueError('COLUMNS must be 24, got %d' % len(COLUMNS))

EFFECTIVE_STATES = ("on", "off", "dark", "unknown", "not-applicable")
VERIFICATION_STATES = ("verified-at-read-site", "inferred", "not-verified")
AGREEMENT_STATES = ("agree", "disagree", "unreadable")

# Read-method ids (§3 R1..R8). The method table maps id -> command/anchor.
READ_METHODS: dict[str, str] = {
    "R1": "resolve(key, snapshot, db_overrides) via daemon/services/settings_service.py:1065",
    "R2": "daemon/tools/pok.py:237 read_gate_switches(engine)",
    "R3": "daemon/services/snapshot_settings_utils.py:47 get_snapshot_create_enabled(repo)",
    "R4": "daemon process env + daemon/api.py:4443 boot posture line",
    "R5": "live install tool-usage-artifacts/{allowlists.json,tool-weights.json}",
    "R6": "agents/*/meta.json tools.allow/deny + top-level meta flags",
    "R7": "grep code call sites (definition vs call-site classifier)",
    "R8": "direct DB table SELECT (census)",
}

READ_METHOD_IDS: frozenset[str] = frozenset(READ_METHODS)


import re

#: I6 — file:line shape (a path-like token ending in ":<digits>")
_FILE_LINE_RE = re.compile(r"^\S+:\d+$")


class RegistryValidationError(ValueError):
    """Loud refusal mirroring UnknownManagedKeyError semantics."""


def validate_row(row: dict[str, Any]) -> None:
    """Validate a registry row. Raises RegistryValidationError on failure.

    Every rejection message carries the row's instance_id (item 6) so a
    failure is attributable to ONE row.
    """
    try:
        _validate_row(row)
    except RegistryValidationError as e:
        raise RegistryValidationError("row %s: %s" % (row.get("instance_id"), e))


def _validate_row(row: dict[str, Any]) -> None:
    missing = [c for c in COLUMNS if c not in row]
    if missing:
        raise RegistryValidationError(f"missing columns: {missing}")
    extra = [k for k in row if k not in COLUMNS]
    if extra:
        raise RegistryValidationError(f"unknown columns: {extra}")

    # I4: instance_id required and non-empty
    iid = row.get("instance_id")
    if not iid or not str(iid).strip():
        raise RegistryValidationError("instance_id required and non-empty")

    # I6: declared_at / read_site must carry the file:line shape
    for col in ("declared_at", "read_site"):
        v = row.get(col)
        if v and not _FILE_LINE_RE.match(str(v)):
            raise RegistryValidationError("%s must be file:line, got %r" % (col, v))

    # read_site required unless not_verified reason present
    read_site = row.get("read_site")
    not_verified = row.get("not_verified")
    if not read_site and not not_verified:
        raise RegistryValidationError("row missing read_site (and no not_verified reason)")

    # read_method_id must be in method table
    rm = row.get("read_method_id")
    if rm not in READ_METHOD_IDS:
        raise RegistryValidationError(f"read_method_id not in method table: {rm!r}")

    # declared_read_method_id must be in method table
    drm = row.get("declared_read_method_id")
    if drm not in READ_METHOD_IDS:
        raise RegistryValidationError(f"declared_read_method_id not in method table: {drm!r}")

    # one id cannot serve both sides
    if rm == drm:
        raise RegistryValidationError(
            "declared_read_method_id must differ from read_method_id (one id cannot serve both)"
        )

    es = row.get("gate_effective_state")
    if es not in EFFECTIVE_STATES:
        raise RegistryValidationError(f"invalid gate_effective_state: {es!r}")

    vs = row.get("verification_state")
    if vs not in VERIFICATION_STATES:
        raise RegistryValidationError(f"invalid verification_state: {vs!r}")

    ag = row.get("agreement")
    if ag not in AGREEMENT_STATES:
        raise RegistryValidationError(f"invalid agreement: {ag!r}")

    if not isinstance(row.get("has_gate"), bool):
        raise RegistryValidationError("has_gate must be bool")

    if not isinstance(row.get("switch_set"), list):
        raise RegistryValidationError("switch_set must be list")
    if not isinstance(row.get("enabling_sequence"), list):
        raise RegistryValidationError("enabling_sequence must be list")

    # verified-at-read-site requires read_site and no not_verified reason
    if row.get("verification_state") == "verified-at-read-site":
        if not read_site:
            raise RegistryValidationError("verified-at-read-site requires read_site")
        if row.get("not_verified"):
            raise RegistryValidationError("verified-at-read-site cannot carry a not_verified reason")


def make_row(**kwargs: Any) -> dict[str, Any]:
    """Build a row with defaults for missing columns (None/empty)."""
    row: dict[str, Any] = {c: None for c in COLUMNS}
    row.update(kwargs)
    # normalize lists
    for c in ("switch_set", "enabling_sequence"):
        if row.get(c) is None:
            row[c] = []
    if row.get("reachable") is None:
        row["reachable"] = False
    if row.get("has_gate") is None:
        row["has_gate"] = False
    if row.get("gate_effective_state") is None:
        row["gate_effective_state"] = "unknown"
    if row.get("verification_state") is None:
        row["verification_state"] = "not-verified"
    if row.get("agreement") is None:
        row["agreement"] = "unreadable"
    if row.get("confidence") is None:
        row["confidence"] = "LOW"
    if row.get("not_verified") is None:
        row["not_verified"] = ""
    validate_row(row)
    return row


def compute_agreement(row: dict[str, Any]) -> str:
    """Compute agreement from declared_value vs effective_value (AMD-12).

    Unreadable if EITHER side is unreadable (None / unknown / not-verified).
    """
    dv = row.get("declared_value")
    ev = row.get("effective_value")
    if dv is None or ev is None:
        return "unreadable"
    if row.get("verification_state") in ("not-verified", "inferred") and not row.get("read_site"):
        return "unreadable"
    if row.get("gate_effective_state") in ("unknown", "not-applicable") and ev is None:
        return "unreadable"
    # zero-semantics-aware join (AMD-12): a declared "absent" whose
    # zero_semantics says "absent = gate not granted" is equivalent to False.
    zs = str(row.get("zero_semantics") or "").lower()
    declared_absent = str(dv).strip().lower().startswith("absent")
    if declared_absent and "absent" in zs and "not granted" in zs and ev is False:
        return "agree"
    try:
        same = str(dv).strip().lower() == str(ev).strip().lower()
    except Exception:
        return "unreadable"
    return "agree" if same else "disagree"


@dataclass
class FourTuple:
    value: Any
    method: str
    coverage: str
    timestamp: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "value": self.value,
            "method": self.method,
            "coverage": self.coverage,
            "timestamp": self.timestamp,
        }

    @staticmethod
    def is_four_tuple(obj: Any) -> bool:
        return isinstance(obj, dict) and set(obj.keys()) >= {"value", "method", "coverage", "timestamp"}
