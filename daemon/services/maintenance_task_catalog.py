"""One-time / config-check task CATALOG — data + loader/validator/secret-lint.

WHY THIS MODULE EXISTS
----------------------
The weekly maintenance run needs a versioned, human-authored declaration of
WHAT the one-time / config-check tasks ARE. That declaration is a DATA FILE
(``agents/maintenancer/one-time-tasks.yaml``) that ships in the release
payload — ``scripts/upgrade/stage.sh`` copies the whole ``agents/`` tree
into ``releases/<ver>/agents/``, so an installed tree reads it at
``<install>/current/agents/maintenancer/one-time-tasks.yaml`` — plus THIS
loader that parses, validates and secret-lints it. The catalog is versioned
in the repo and NEVER generated at runtime.

THE CATALOG IS THE WHAT, NOT THE WAS-RUN
----------------------------------------
The catalog answers "what tasks exist and what should be true". Whether a
task HAS RUN lives in a separate Postgres table owned by the ledger module.
A task's done-ness must NEVER be inferable from the catalog file — nothing
in this module writes state anywhere, and the loader refuses to enrich the
catalog with run history. Data + loader only: no database, no engine, no CLI.

HARD SEMANTIC RULE: a ``checks`` entry NEVER mutates anything (it only
observes); a mutating action is a separate ``apply`` block on a run-once
task. ``check-config`` tasks may not carry an ``apply`` at all — validation
rejects that shape mechanically.

SECRET RULE (the catalog is copied, quoted and summarised by every lane
that reads it — copying it must be HARMLESS):
    * NO secret value, and NO hash of one, may appear anywhere in the
      catalog — not even a sha256 digest. The lint raises CatalogError
      naming the offending field and the VALUE SHAPE (never echoing the
      secret back, but enough to locate it).
    * NAME shapes (``password|passwd|secret|token|api[_-]?key|credential|
      private[_-]?key|access[_-]?key|bearer|cookie|salt|signature``) are
      scanned in ADDRESSING fields only — mapping keys, ``key`` (dotted
      target-file paths or INI key names), ``name`` (env var names),
      ``unit``, ``path`` (material locations) and ``section`` (INI section
      names). Prose fields (``title``, ``description``) are deliberately
      EXEMPT: they are labels ABOUT a task, not addresses of material, and
      the shipped entry itself says "no value here is a secret" — prose
      that documents the rule must pass the rule. An ``id`` is EXEMPT from
      the NAME scan (it is a label, not an address). It is ALSO EXEMPT
      from the VALUE scan while it is composed ONLY of the OLD charset's
      characters (``[a-z0-9-]``): by construction such an id cannot
      encode base64-class material, so the ORIGINAL exemption stands — a
      >=32 char pure-kebab id is prose, not a credential, and loads
      clean (the id space is NOT narrowed). The charset relaxation admits
      UPPER-CASE letters, and an id that carries one CAN encode
      credential-class material: THAT id is value-scanned in full
      (provider key sk-..., PEM block, URL with credentials, opaque 32+
      run) and refused without echoing the value.
    * VALUE shapes are scanned on every payload-carrying scalar: provider
      keys (``sk-…``), PEM private-key blocks, URLs with embedded
      credentials (``scheme://user:pass@host``), and ANY run of 32+
      ``[A-Za-z0-9+/=_-]`` characters (this also catches a bare sha256
      hex digest and base64 blobs). The ``ini`` check kind's ``expected``
      is a payload-carrying scalar and is scanned too.
    * Non-secret expected values ARE allowed when demonstrably harmless:
      timeouts, sizes, booleans, enum names (the shipped ``"7200000"``
      idle-timeout constant is exactly that).
    * A future task that genuinely needs a secret value takes it from the
      secret store at RUN TIME — never from the catalog.

RESOLUTION (frozen-vs-source, the ``daemon/tools/guidelines.py`` house
fork — the repo path is computable ONLY inside the non-frozen branch):
    * frozen (PyInstaller prod binary) → ``Path(sys.executable).parent /
      agents/maintenancer/one-time-tasks.yaml`` (what stage.sh produces);
    * source tree (dev / worktree) → repo root via ``parents[2]`` from
      this file (``daemon/services/…`` → repo root).

Paths and env-var names in the catalog are stored VERBATIM — ``~`` and
``${VAR}`` expansion is the ENGINE's runtime job, never the loader's.

YAML is parsed with ``yaml.safe_load`` (PyYAML is an existing dependency);
no new dependency is added.
"""

from __future__ import annotations

import hashlib
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

__all__ = [
    "CATALOG_RELPATH",
    "SUPPORTED_CATALOG_VERSION",
    "Catalog",
    "CatalogError",
    "default_catalog_path",
    "lint_catalog_for_secrets",
    "load_catalog",
    "validate_catalog",
]

#: Repo-relative location of the catalog data file (the pinned contract).
CATALOG_RELPATH = Path("agents") / "maintenancer" / "one-time-tasks.yaml"

#: The only catalog version THIS reader understands. A reader that silently
#: accepted a newer version could misinterpret new fields; refusing is the
#: honest forward-compat posture (bump this constant alongside the schema).
SUPPORTED_CATALOG_VERSION = 1

_TASK_TYPES = ("run-once", "check-config")
_CHECK_KINDS = ("json_key", "env_var", "ini")
_ENV_SOURCES = ("daemon-env", "process-env", "unit-environment", "env-file")
_APPLY_KINDS = ("json_key_write",)  # the ONLY apply kind in this commission

_TASK_ID_RE = re.compile(r"^[a-z0-9][A-Za-z0-9-]{2,63}$")
#: The task-id charset BEFORE the 2026-12-08 relaxation.  An id composed
#: ONLY of these characters cannot encode base64-class material, so such
#: an id keeps the ORIGINAL value-scan exemption (the id space is not
#: narrowed).  The relaxation admits UPPER-CASE letters, and an id that
#: carries one CAN encode credential-class material — that id is
#: value-scanned in full.
_OLD_TASK_ID_CHARSET_RE = re.compile(r"^[a-z0-9-]*$")
_ENV_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")

_TASK_FIELDS = ("id", "type", "title", "description", "checks", "apply")
_JSON_KEY_CHECK_FIELDS = ("kind", "path", "key", "expected", "expected_present")
_INI_CHECK_FIELDS = ("kind", "path", "section", "key", "expected", "expected_present")
_ENV_VAR_CHECK_FIELDS = (
    "kind",
    "name",
    "source",
    "unit",
    "path",
    "pid",
    "pidfile",
    "expected",
    "expected_present",
)
_APPLY_FIELDS = ("kind", "path", "key", "value")

# Rule (a): secret-shaped NAMES, case-insensitive. Deliberately no bare
# "key" — every json_key check carries a `key` field and must pass.
_SECRET_NAME_RE = re.compile(
    r"password|passwd|secret|token|api[_-]?key|credential|"
    r"private[_-]?key|access[_-]?key|bearer|cookie|salt|signature",
    re.IGNORECASE,
)

# Rule (b): secret-shaped VALUES. The opaque-run pattern also catches a
# bare sha256 hex digest (64 chars) and base64 blobs.
_SECRET_VALUE_SHAPES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "provider api key (sk-...)",
        re.compile(r"sk-[A-Za-z0-9]{16,}"),
    ),
    (
        "private key block (-----BEGIN ... PRIVATE KEY-----)",
        re.compile(r"-----BEGIN [A-Za-z0-9 ]*PRIVATE KEY-----"),
    ),
    (
        "URL with embedded credentials (scheme://user:pass@host)",
        re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^/\s:@]+:[^/\s@]+@"),
    ),
    (
        "opaque 32+ char run (base64/hex/sha256-class)",
        re.compile(r"[A-Za-z0-9+/=_-]{32,}"),
    ),
)

_MAX_SCALARS = (str, int, float)


class CatalogError(ValueError):
    """ANY catalog problem: missing file, bad YAML, schema violation,
    secret-lint hit. One typed refusal for every failure mode so callers
    never branch on parse-vs-validate-vs-lint."""


@dataclass(frozen=True)
class Catalog:
    """A loaded, validated, secret-linted catalog.

    ``tasks`` are PLAIN dicts (no custom classes) so the engine and
    delivery modules can consume them without importing anything beyond
    this module's names. ``sha256`` is the digest of the raw file BYTES —
    the fingerprint the delivery lane can cite when it loads a catalog.
    """

    version: int
    path: Path
    tasks: tuple[dict, ...]
    sha256: str


def default_catalog_path() -> Path:
    """Resolve the catalog path for THIS runtime shape.

    * frozen (PyInstaller prod binary) — beside the binary:
      ``releases/<ver>/agents/maintenancer/one-time-tasks.yaml`` (the
      layout stage.sh produces);
    * source tree — repo root via ``parents[2]`` from this module (the
      frozen-guarded house shape; a frozen binary can never reach the
      repo path, so the fork shape itself keeps live runtime off repo
      paths).

    NEVER ``Path.cwd()`` — a daemon launched from anywhere must resolve
    the SAME catalog.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent / CATALOG_RELPATH
    # daemon/services/maintenance_task_catalog.py → parents[2] = repo root.
    return Path(__file__).resolve().parents[2] / CATALOG_RELPATH


def load_catalog(path: Path | None = None) -> Catalog:
    """Read, parse, validate and secret-lint the catalog.

    Raises:
        CatalogError: on ANY problem — missing/unreadable file, bad YAML,
            non-mapping top level, unsupported version, schema violation,
            or a secret-lint hit.
    """
    catalog_path = Path(path) if path is not None else default_catalog_path()
    try:
        raw = catalog_path.read_bytes()
    except OSError as exc:
        raise CatalogError(f"catalog unreadable at {catalog_path}: {exc}") from exc
    sha256_hex = hashlib.sha256(raw).hexdigest()
    try:
        payload = yaml.safe_load(raw)
    except yaml.YAMLError as exc:
        raise CatalogError(f"catalog YAML parse failed at {catalog_path}: {exc}") from exc

    issues: list[str] = []
    if not isinstance(payload, dict):
        issues.append(f"top level must be a mapping, got {_type_name(payload)}")
        _raise_issues(catalog_path, issues)
    version = payload.get("version")
    tasks_raw = payload.get("tasks")
    unknown_top = sorted(set(payload) - {"version", "tasks"})
    if unknown_top:
        issues.append(f"unknown top-level field(s): {', '.join(unknown_top)}")
    issues.extend(_collect_catalog_issues(version, tasks_raw))
    _raise_issues(catalog_path, issues)

    catalog = Catalog(
        version=version,
        path=catalog_path,
        tasks=tuple(tasks_raw),
        sha256=sha256_hex,
    )
    # Load runs the lint too: ANY problem (including a secret hit) is a
    # CatalogError from ONE entry point.
    lint_catalog_for_secrets(catalog)
    return catalog


def validate_catalog(catalog: Catalog) -> None:
    """Re-check the STRUCTURE of a loaded catalog (idempotent).

    Raises:
        CatalogError: naming every schema violation found.
    """
    issues = _collect_catalog_issues(catalog.version, list(catalog.tasks))
    _raise_issues(catalog.path, issues)


def lint_catalog_for_secrets(catalog: Catalog) -> None:
    """Reject secret-shaped NAMES and VALUES anywhere in the catalog.

    Exported so the delivery module can re-run the lint on a catalog it
    received from elsewhere. Names the offending field and the VALUE
    SHAPE — never echoes a secret value back (name-shaped hits DO echo
    the name text: a name is not a secret value).

    Raises:
        CatalogError: listing every hit.
    """
    issues: list[str] = []
    for index, task in enumerate(catalog.tasks):
        issues.extend(_lint_task(index, task))
    if issues:
        raise CatalogError(
            "secret lint hit(s) in catalog " + str(catalog.path) + ":\n  - "
            + "\n  - ".join(issues)
        )


# --- schema validation ------------------------------------------------------


def _collect_catalog_issues(
    version: object, tasks_raw: object
) -> list[str]:
    """All schema violations for the WHOLE catalog payload (fail-soft
    collector — the author sees every problem in one refusal)."""
    issues: list[str] = []
    if version != SUPPORTED_CATALOG_VERSION or isinstance(version, bool):
        issues.append(
            f"version must be the int {SUPPORTED_CATALOG_VERSION}, "
            f"got {version!r}"
        )
    if not isinstance(tasks_raw, list):
        issues.append(f"tasks must be a list, got {_type_name(tasks_raw)}")
        return issues
    seen_ids: set[str] = set()
    for index, task in enumerate(tasks_raw):
        issues.extend(_collect_task_issues(index, task, seen_ids))
    return issues


def _collect_task_issues(
    index: int, task: object, seen_ids: set[str]
) -> list[str]:
    """All schema violations for ONE task dict (fail-soft collector).

    ``seen_ids`` accumulates across the task loop so a duplicate id is
    reported on the SECOND occurrence.
    """
    where = f"tasks[{index}]"
    if not isinstance(task, dict):
        return [f"{where}: must be a mapping, got {_type_name(task)}"]
    issues: list[str] = []
    unknown = sorted(set(task) - set(_TASK_FIELDS))
    if unknown:
        issues.append(f"{where}: unknown field(s): {', '.join(unknown)}")

    task_id = task.get("id")
    if not isinstance(task_id, str):
        issues.append(f"{where}.id: must be a str, got {_type_name(task_id)}")
    else:
        if not _TASK_ID_RE.fullmatch(task_id):
            issues.append(
                f"{where}.id {task_id!r}: must match "
                f"^[a-z0-9][A-Za-z0-9-]{{2,63}}$"
            )
        if task_id in seen_ids:
            issues.append(f"{where}.id {task_id!r}: duplicate task id")
        seen_ids.add(task_id)

    task_type = task.get("type")
    if task_type not in _TASK_TYPES:
        issues.append(
            f"{where}.type: must be one of {_TASK_TYPES}, got {task_type!r}"
        )

    title = task.get("title")
    if not isinstance(title, str) or not title.strip():
        issues.append(f"{where}.title: must be a non-empty str, got {title!r}")

    description = task.get("description")
    if description is not None and not isinstance(description, str):
        issues.append(
            f"{where}.description: must be a str when present, "
            f"got {_type_name(description)}"
        )

    checks = task.get("checks")
    if not isinstance(checks, list) or len(checks) < 1:
        issues.append(
            f"{where}.checks: must be a list with >=1 check, "
            f"got {_type_name(checks)}"
        )
    else:
        for check_index, check in enumerate(checks):
            issues.extend(
                _collect_check_issues(index, check_index, check)
            )

    apply_block = task.get("apply")
    if apply_block is not None:
        if task_type == "check-config":
            issues.append(
                f"{where}.apply: a check-config task NEVER mutates — "
                "apply belongs on a run-once task"
            )
        issues.extend(_collect_apply_issues(index, apply_block))
    return issues


def _collect_check_issues(
    task_index: int, check_index: int, check: object
) -> list[str]:
    """All schema violations for ONE check dict."""
    where = f"tasks[{task_index}].checks[{check_index}]"
    if not isinstance(check, dict):
        return [f"{where}: must be a mapping, got {_type_name(check)}"]
    kind = check.get("kind")
    if kind == "json_key":
        return _collect_json_key_issues(task_index, check_index, check)
    if kind == "env_var":
        return _collect_env_var_issues(task_index, check_index, check)
    if kind == "ini":
        return _collect_ini_issues(task_index, check_index, check)
    return [
        f"{where}.kind: must be one of {_CHECK_KINDS}, got {kind!r}"
    ]


def _collect_ini_issues(
    task_index: int, check_index: int, check: dict
) -> list[str]:
    """All schema violations for ONE ``ini`` check dict.

    The ``ini`` kind addresses a key inside an INI-style file (a
    systemd-style ``[Section]`` file) by PATH + OPTIONAL SECTION + KEY
    NAME.  ``section`` is OPTIONAL: when it is absent the key is read
    from the file's pre-section (global) scope; when it is present the
    key is read ONLY from that section.
    """
    where = f"tasks[{task_index}].checks[{check_index}]"
    issues: list[str] = []
    unknown = sorted(set(check) - set(_INI_CHECK_FIELDS))
    if unknown:
        issues.append(f"{where}: unknown field(s): {', '.join(unknown)}")
    path = check.get("path")
    if not isinstance(path, str) or not path.strip():
        issues.append(f"{where}.path: must be a non-empty str, got {path!r}")
    key = check.get("key")
    if not isinstance(key, str) or not key.strip():
        issues.append(f"{where}.key: must be a non-empty str, got {key!r}")
    section = check.get("section")
    if section is not None and (
        not isinstance(section, str) or not section.strip()
    ):
        issues.append(
            f"{where}.section: must be a non-empty str when present, "
            f"got {section!r}"
        )
    if "expected" in check and not _is_scalar(check["expected"]):
        issues.append(
            f"{where}.expected: must be a scalar or null, "
            f"got {_type_name(check['expected'])}"
        )
    issues.extend(_expected_present_issues(where, check))
    return issues


def _collect_json_key_issues(
    task_index: int, check_index: int, check: dict
) -> list[str]:
    where = f"tasks[{task_index}].checks[{check_index}]"
    issues: list[str] = []
    unknown = sorted(set(check) - set(_JSON_KEY_CHECK_FIELDS))
    if unknown:
        issues.append(f"{where}: unknown field(s): {', '.join(unknown)}")
    path = check.get("path")
    if not isinstance(path, str) or not path.strip():
        issues.append(f"{where}.path: must be a non-empty str, got {path!r}")
    key = check.get("key")
    issues.extend(_dotted_key_issues(f"{where}.key", key))
    if "expected" in check and not _is_scalar(check["expected"]):
        issues.append(
            f"{where}.expected: must be a scalar or null, "
            f"got {_type_name(check['expected'])}"
        )
    issues.extend(_expected_present_issues(where, check))
    return issues


def _collect_env_var_issues(
    task_index: int, check_index: int, check: dict
) -> list[str]:
    where = f"tasks[{task_index}].checks[{check_index}]"
    issues: list[str] = []
    unknown = sorted(set(check) - set(_ENV_VAR_CHECK_FIELDS))
    if unknown:
        issues.append(f"{where}: unknown field(s): {', '.join(unknown)}")
    name = check.get("name")
    if not isinstance(name, str) or not _ENV_NAME_RE.fullmatch(name):
        issues.append(
            f"{where}.name {name!r}: must match ^[A-Z][A-Z0-9_]*$"
        )
    source = check.get("source")
    if source not in _ENV_SOURCES:
        issues.append(
            f"{where}.source: must be one of {_ENV_SOURCES}, got {source!r}"
        )
    unit = check.get("unit")
    path = check.get("path")
    if source == "unit-environment" and not (
        isinstance(unit, str) and unit.strip()
    ):
        issues.append(f"{where}.unit: required when source is unit-environment")
    elif source != "unit-environment" and unit is not None:
        issues.append(f"{where}.unit: only valid when source is unit-environment")
    if source == "env-file" and not (
        isinstance(path, str) and path.strip()
    ):
        issues.append(f"{where}.path: required when source is env-file")
    elif source != "env-file" and path is not None:
        issues.append(f"{where}.path: only valid when source is env-file")
    if "expected" in check and not (
        check["expected"] is None or isinstance(check["expected"], str)
    ):
        issues.append(
            f"{where}.expected: must be a str or null for env_var, "
            f"got {_type_name(check['expected'])}"
        )
    # pid / pidfile optional selectors (mutually exclusive).
    pid = check.get("pid")
    pidfile = check.get("pidfile")
    if pid is not None:
        if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
            issues.append(
                f"{where}.pid: must be a positive int, got {pid!r}"
            )
    if pidfile is not None:
        if not isinstance(pidfile, str) or not pidfile.strip():
            issues.append(
                f"{where}.pidfile: must be a non-empty str, got {pidfile!r}"
            )
    if pid is not None and pidfile is not None:
        issues.append(
            f"{where}.pid and {where}.pidfile are mutually exclusive"
        )
    issues.extend(_expected_present_issues(where, check))
    return issues


def _collect_apply_issues(task_index: int, apply_block: object) -> list[str]:
    where = f"tasks[{task_index}].apply"
    if not isinstance(apply_block, dict):
        return [f"{where}: must be a mapping, got {_type_name(apply_block)}"]
    issues: list[str] = []
    unknown = sorted(set(apply_block) - set(_APPLY_FIELDS))
    if unknown:
        issues.append(f"{where}: unknown field(s): {', '.join(unknown)}")
    kind = apply_block.get("kind")
    if kind not in _APPLY_KINDS:
        issues.append(
            f"{where}.kind: must be one of {_APPLY_KINDS}, got {kind!r}"
        )
    path = apply_block.get("path")
    if not isinstance(path, str) or not path.strip():
        issues.append(f"{where}.path: must be a non-empty str, got {path!r}")
    issues.extend(_dotted_key_issues(f"{where}.key", apply_block.get("key")))
    if "value" not in apply_block:
        issues.append(f"{where}.value: required (the value the apply writes)")
    return issues


def _dotted_key_issues(where: str, key: object) -> list[str]:
    """A dotted key path: non-empty str, no empty segments, no spaces."""
    if not isinstance(key, str) or not key.strip():
        return [f"{where}: must be a non-empty str, got {key!r}"]
    if key != key.strip() or any(not seg for seg in key.split(".")):
        return [
            f"{where} {key!r}: must be a dotted path with no empty "
            "segments or surrounding whitespace"
        ]
    return []


def _expected_present_issues(where: str, check: dict) -> list[str]:
    value = check.get("expected_present")
    if value is None:  # absent (or explicit null) → the True default
        return []
    if not isinstance(value, bool):
        return [
            f"{where}.expected_present: must be a bool, got {_type_name(value)}"
        ]
    return []


def _is_scalar(value: object) -> bool:
    return value is None or isinstance(value, _MAX_SCALARS)


def _type_name(value: object) -> str:
    return type(value).__name__


def _raise_issues(catalog_path: Path, issues: list[str]) -> None:
    if issues:
        raise CatalogError(
            f"catalog invalid at {catalog_path}:\n  - "
            + "\n  - ".join(issues)
        )


# --- secret lint ------------------------------------------------------------


def _lint_task(index: int, task: object) -> list[str]:
    """Secret-lint ONE task dict: name shapes in ADDRESSING fields,
    value shapes in payload-carrying scalars."""
    if not isinstance(task, dict):
        return []  # schema validation already reported the shape
    issues: list[str] = []
    where = f"tasks[{index}]"
    # (a) mapping keys themselves — schema keys never match, but a
    # defensive sweep costs nothing and catches anything upstream missed.
    for field in task:
        _name_hit(issues, f"{where}.{field}", field, str(field))
    # id: EXEMPT from the NAME scan (it is a label, not an address).  It
    # is ALSO exempt from the VALUE scan while it is composed ONLY of the
    # OLD charset's characters ([a-z0-9-]) — by construction such an id
    # cannot encode base64-class material, so the ORIGINAL exemption
    # stands and a >=32 char pure-kebab id still loads clean.  The
    # charset relaxation admits UPPER-CASE letters, and an id that
    # carries one CAN encode credential-class material: THAT id is
    # value-scanned in full (provider key sk-..., PEM block, URL with
    # credentials, opaque 32+ run).
    task_id = task.get("id")
    if isinstance(task_id, str) and not _OLD_TASK_ID_CHARSET_RE.match(task_id):
        _value_hit(issues, f"{where}.id", task_id)
    _value_hit(issues, f"{where}.title", task.get("title"))
    _value_hit(issues, f"{where}.description", task.get("description"))
    checks = task.get("checks")
    if isinstance(checks, list):
        for check_index, check in enumerate(checks):
            issues.extend(_lint_check(index, check_index, check))
    apply_block = task.get("apply")
    if isinstance(apply_block, dict):
        where_apply = f"{where}.apply"
        for field in apply_block:
            _name_hit(issues, f"{where_apply}.{field}", field, str(field))
        _name_and_value_hit(
            issues, f"{where_apply}.path", apply_block.get("path")
        )
        _name_and_value_hit(
            issues, f"{where_apply}.key", apply_block.get("key")
        )
        _value_hit(issues, f"{where_apply}.value", apply_block.get("value"))
    return issues


def _lint_check(task_index: int, check_index: int, check: object) -> list[str]:
    if not isinstance(check, dict):
        return []  # schema validation already reported the shape
    issues: list[str] = []
    where = f"tasks[{task_index}].checks[{check_index}]"
    for field in check:
        _name_hit(issues, f"{where}.{field}", field, str(field))
    if check.get("kind") == "json_key":
        _name_and_value_hit(issues, f"{where}.path", check.get("path"))
        _name_and_value_hit(issues, f"{where}.key", check.get("key"))
        _value_hit(issues, f"{where}.expected", check.get("expected"))
    elif check.get("kind") == "env_var":
        _name_and_value_hit(issues, f"{where}.name", check.get("name"))
        _value_hit(issues, f"{where}.source", check.get("source"))
        _name_and_value_hit(issues, f"{where}.unit", check.get("unit"))
        _name_and_value_hit(issues, f"{where}.path", check.get("path"))
        _name_and_value_hit(issues, f"{where}.pidfile", check.get("pidfile"))
        _value_hit(issues, f"{where}.expected", check.get("expected"))
    elif check.get("kind") == "ini":
        _name_and_value_hit(issues, f"{where}.path", check.get("path"))
        _name_and_value_hit(issues, f"{where}.section", check.get("section"))
        _name_and_value_hit(issues, f"{where}.key", check.get("key"))
        _value_hit(issues, f"{where}.expected", check.get("expected"))
    return issues


def _name_and_value_hit(
    issues: list[str], where: str, value: object
) -> None:
    """(a) name-shape scan, then (b) value-shape scan, on an addressing
    field (paths, key paths, env names, units)."""
    if isinstance(value, str):
        _name_hit(issues, where, value, value)
    _value_hit(issues, where, value)


def _name_hit(issues: list[str], where: str, label: str, text: str) -> None:
    """Rule (a): a NAME that matches the secret-word list. The name text
    itself is echoed — a name is not a secret value."""
    if isinstance(text, str) and _SECRET_NAME_RE.search(text):
        issues.append(
            f"{where}: secret-shaped NAME {label!r} — referencing secret "
            "material by name is never allowed in the catalog; address "
            "non-secret keys/names only"
        )


def _value_hit(issues: list[str], where: str, value: object) -> None:
    """Rule (b): a scalar VALUE matching a credential shape. The value is
    NEVER echoed — only the shape class and its length, enough to locate
    and size the hit without reproducing the secret."""
    if isinstance(value, bool) or value is None:
        return
    text = value if isinstance(value, str) else repr(value)
    for shape_name, pattern in _SECRET_VALUE_SHAPES:
        match = pattern.search(text)
        if match:
            issues.append(
                f"{where}: secret-shaped VALUE detected — shape "
                f"'{shape_name}' (matched run length {len(match.group(0))}, "
                f"total {len(text)} chars); the value is NOT shown. "
                "Secrets come from the secret store at run time, never "
                "from the catalog."
            )
            return
