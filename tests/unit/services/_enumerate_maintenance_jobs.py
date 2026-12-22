#!/usr/bin/env python3
"""Maintenance / engine job registration enumerator — STDlib only.

Emits a JSON snapshot of every job registration on the two cores so the
blast-radius gate of lane ``rag-health-probe-engine-migration`` is re-runnable
at any tip.  Design of record:
``.agents/shared/planning/rag-health-probe-engine-migration/architecture-recommendation.md``
§4.1 (the contract) and §4.5 (the gate).

CONTRACT (§4.1)
---------------
* FILES are discovered by GLOB (``daemon/**/*.py`` + ``scripts/**/*.py`` +
  ``tests/manual/rag-health-probe/**/*.py``), never a hand-written list, so a
  registration added in a NEW file is seen.  The THIRD root is the probe's
  relocated declared home (the census rule: only the RUNNER stays declared
  under ``scripts/maintenance/``) — it pins the proof harness AT ITS NEW PATH,
  so the relocation does not read as "files_scanned lost 1 baseline file(s)".
* The EFFECTIVE idle policy / staleness of every MAINT-CORE registration is
  resolved per registration, in this order:
    1. the call-site keyword argument, when it is not ``None``
    2. else ``JOB_IDLE_POLICIES[name]`` / ``JOB_MAX_STALENESS_HOURS[name]``
       (parsed from ``daemon/services/maintenance.py``)
    3. else the ``register()`` signature default
    4. else the ``MaintenanceJob`` CONSTRUCTOR default — PARSED from
       ``daemon/services/maintenance.py`` (the ``IfExp`` at ``:612-616``), NOT
       hard-coded; its SOURCE LINE is pinned in the fixture.
* Cadence is captured as the SOURCE EXPRESSION plus the RESOLVED DEFAULT VALUE
  of the knob it names (``cadence_config_default``).
* Unresolved values are emitted as ``"UNRESOLVED"``.  N4-b was resolved with
  OPTION A: at the pristine tip every compared field that is NOT EXEMPT
  resolves to a **VALUE** — no sentinel, no source proxy.  The only
  ``"UNRESOLVED"`` values in the fixture are the 12 engine continuity rows'
  ``kill_switch_key`` — the field is legitimately absent on engine rows (the
  key is derived at boot from the row's service tag) and is therefore EXEMPT
  from the comparison.  The I1 rule still carries the clause: a COMPARED
  field that is ``"UNRESOLVED"`` — in the baseline or in the live enumeration —
  is RED.

DEFECTS CORRECTED HERE (the source pasted in §4.1.1 of the design doc carried
all of them; see the design doc's §4.1.1 defect list for the symptom of each):

  N4-a  CRASH .......... the callee of a ``register(...)`` call may be a bare
                         ``ast.Name`` (``daemon/services/background_admission.py:391``
                         ``register(_on_override_changed)``); the old script read
                         ``func.value`` unguarded → ``AttributeError``.  Guarded.
  N4-b  FALSE-GREEN ... the "UNRESOLVED ⇒ RED" promise now EXISTS in the I1
                         rule (OPTION A: every compared field that is NOT
                         EXEMPT resolves to a VALUE — no sentinel, no source
                         proxy; this covers ALL compared fields, including the
                         A-row ``name`` — see R1; the 12 engine continuity
                         rows' ``kill_switch_key`` is EXEMPT because the field
                         is legitimately absent on engine rows).
  N4-c  MANGLING ...... ``norm()`` no longer truncates a numeric literal
                         (``"24.0"`` used to become ``"0"``, which hid a
                         behaviour-changing staleness-table edit).
  N4-d  COUNT ......... the two ``JobSpec`` FACTORY sites are filtered out by
                         the callee allow-list below, so B == 15 (not 17).
  N4-e  HARDCODED ..... the ``MaintenanceJob`` constructor default is PARSED
                         and its SOURCE LINE is pinned in the fixture.
  N4-f  SCHEMA ........ the config attribute table is keyed by the FULLY
                         QUALIFIED class path (``PersistenceConfig.vacuum_interval_hours``)
                         and the RESOLVED VALUE is emitted (not the raw source).

ADVISORIES
  A-1  RECEIVER ....... a maintenance registration is detected by a CALLEE
                       ALLOW-LIST (the receiver's final attribute name) plus
                       the house convention ("maint" in the receiver text).
                       KNOWN LIMIT: a receiver that is neither
                       (``self._some_service.register(...)``) is invisible.
  A-2  SUPERSET ....... ``files_scanned`` is compared as a SUPERSET (the
                       baseline must be contained in the current set), so a
                       routine file addition is not a false RED.
  A-3  §4.5 ..........  §4.5 is the AUTHORITATIVE compared-field list; §4.1
                       is reconciled to it.
  A-4  KEYING ........ the fixture carries sha256 digests over the LISTS
                       (tamper-evidence: a hand-edited list breaks its
                       digest).  CONTENT changes are detected by the raw
                       comparisons, not by the digests.
  F1   SOURCE PROXY .. the ``kill_switch_key`` of the native supersession
                       lane was captured as the bare identifier
                       ``"KILL_SWITCH_KEY"`` (a source proxy, not a value) ⇒
                       a change to that kill switch's VALUE was invisible.
                       FIXED: the ladder now folds a BOUNDED string method
                       over an already-resolved string and emits the
                       RESOLVED value; a value that cannot be resolved is
                       emitted as the ``UNRESOLVED`` sentinel, NEVER as a
                       bare identifier.
  F2   FALSE RED ..... the constructor-default rule compared the pinned
                       SOURCE LINE ⇒ Phase 1 (which adds lines ABOVE it)
                       would have gone RED on a pure addition.  FIXED: the
                       rule compares the VALUE and the SOURCE TEXT; the line
                       stays in the fixture as reviewer-visible evidence.
  R1   NAME PROXY .... the A-row ``name`` (a COMPARED field AND the row key
                       for ``compare_rows``) still fell back to the call-site
                       SOURCE TEXT, so a registration whose name is
                       constant-computed would have pinned the EXPRESSION and
                       the row KEY would have changed with the source text.
                       FIXED: ``name`` resolves through the same bounded
                       resolver and falls back to the ``UNRESOLVED`` sentinel
                       — never a bare identifier / source text.

X-A2  BLIND SPOT ... the fast-tick keyword was parsed at the call site and
                        then DISCARDED, so the commission's centre of gravity
                        — "all 15 existing rows keep
                        ``check_interval_seconds = None``" — was NOT pinned: a
                        fast tick planted on an EXISTING registration left
                        every rule GREEN.  FIXED: ``check_interval_seconds``
                        is the TENTH compared A-row field, resolved through
                        the same ladder as the other policy fields (call
                        site → the ``register()`` signature default → the
                        constructor default → ``"none"``) and emitted as a
                        VALUE (never a source proxy).

SOURCE-PROXY GUARANTEE (covers ALL compared fields)
  No compared field — A rows (``name``, ``cadence_expr`` is a DELIBERATE
  source pin by contract, and every other field is a resolved value) or B
  rows (``id``, ``kill_switch_key``) — may carry a SOURCE PROXY.  A value
  that cannot be resolved is emitted as ``UNRESOLVED`` (and then RED by the
  I1 clause), never as a bare identifier or the source text.

CALLEE ALLOW-LISTS
  MAINT-CORE ......... a call is a maintenance registration when its callee is
                       ``<receiver>.register(...)`` and the receiver's final
                       attribute name is one of
                       ``{_maintenance_service, _maint, maintenance_service,
                       maint_service, maintenance}``; the house convention
                       ("maint" in the receiver source) is accepted as well.
  ENGINE ARC ......... a call is an engine spec when its callee is
                       ``JobSpec(...)`` or ``ContinuitySpec(...)``.
                       A ``JobSpec`` whose ``id`` is an ATTRIBUTE access
                       (``row.job_id``, ``job.id``) is a FACTORY site — it
                       materialises one spec per table/DB row — and is
                       EXCLUDED from the B rows (it is reported separately
                       under ``engine_spec_factory_sites``).

VALUE RESOLUTION LADDER (used for ``cadence_config_default`` /
``interval_default`` / the policy tables)
  R0  literal constant
  R1  name → enclosing-scope local → module constant → imported constant
      (resolved in its own module) → function-parameter default
  R2  attribute → the ``self.config.<section>.<attr>`` config-class path
      (``daemon/config.py``); the class is chosen by the section name and an
      ambiguous tail across classes with DIFFERENT values yields
      ``UNRESOLVED`` with an explicit reason (never a guess)
  R3  numeric binary operator (``+ - * / //``)
  R4  ``or`` → the LAST operand (the knob's unset fallback)
  R5  unary sign
  R6  call → numeric cast (``int``/``float``) → ``max``/``min`` → the house env
      helper's DEFAULT argument (``_env_int``/``_env_float``/``_env_bool``/
      ``_env_flag``) → ``dict.get(key, default)`` → ``Field(default=...)`` → a
      BOUNDED string method over an already-resolved string (``.upper()``,
      ``.lower()``, ``.casefold()``, ``.strip()``, ``.title()``,
      ``.capitalize()``, ``.replace(a, b)`` — nothing else is ever evaluated)
      → a module-level function's ``return`` (parameters bound to the call
      arguments; a tuple return is unpacked)
  R7  ``IfExp`` → the ELSE branch (the default)
  R8  tuple/list literal → the element list

USAGE
  Generate the baseline fixture (AT THE PRISTINE TIP, before any edit):

      env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD \
          -u POSTGRES_HOST -u POSTGRES_PORT \
          python3 -I tests/unit/services/_enumerate_maintenance_jobs.py \
          <repo-root> --out tests/unit/services/fixtures/maintenance_jobs_baseline.json \
          [--generated-at-tip <sha>]

      ``--generated-at-tip`` records a PROVENANCE OVERRIDE in the fixture's
      ``generated_at_tip`` (default: the git HEAD of ``<repo-root>``).  Pass the
      pristine tip when the enumerator is re-run at a later tip: the fixture
      then still certifies the pristine-tip enumeration.  ``--check`` ignores
      the field entirely.

  Re-run the I1 gate against a committed baseline:

      python3 -I tests/unit/services/_enumerate_maintenance_jobs.py \
          <repo-root> --check <baseline.json> [--expect-added NAME]

  Exit code: 0 = GREEN, 1 = RED, 2 = usage/parse error.
  ``--check`` prints a machine-readable JSON document on stdout and a
  human-readable per-rule summary on stderr.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

GENERATOR_VERSION = "phase0-enumerator/3"
SCHEMA_VERSION = 3

#: The GLOB roots (the file discovery is a GLOB, never a hand-written list).
#:
#: ``daemon`` + ``scripts`` are the two CORES.  The THIRD root is the probe's
#: declared home (``tests/manual/rag-health-probe/``): per the census rule only
#: the RUNNER stays declared under ``scripts/maintenance/`` — the probe's unit
#: pair and its proof harness are DECLARED at ``tests/manual/rag-health-probe/``
#: and are referenced BY PATH.  The scan therefore names that ONE relocated
#: home (never the whole of ``tests/``) so the proof harness is pinned AT ITS
#: NEW PATH: without it the ``i1_files_scanned`` superset check would go RED
#: with "files_scanned lost 1 baseline file(s)" the moment the harness's old
#: ``scripts/maintenance/`` path disappeared.  The root is NARROW on purpose:
#: a broader root would sweep unrelated manual scripts into the job census.
GLOB_ROOTS = ("daemon", "scripts", "tests/manual/rag-health-probe")
SKIP_DIRS = {"__pycache__", ".venv", "node_modules", ".git", "site-packages"}
MAINT_PATH = "daemon/services/maintenance.py"
CONFIG_PATH = "daemon/config.py"

UNRESOLVED = "UNRESOLVED"

# §4.5 — the AUTHORITATIVE compared-field lists (A-3).
A_COMPARED_FIELDS = (
    "name",
    "cadence_expr",
    "cadence_config_default",
    "idle_policy",
    "idle_policy_source",
    "max_staleness_hours",
    "staleness_source",
    "check_interval_seconds",
    "file",
    "line",
)
B_COMPARED_FIELDS = (
    "id",
    "kind",
    "interval_expr",
    "interval_default",
    "kill_switch_key",
    "file",
    "line",
)
# A-1 — the maintenance-registration receiver allow-list.
MAINT_RECEIVER_ALLOWLIST = frozenset(
    {
        "_maintenance_service",
        "_maint",
        "maintenance_service",
        "maint_service",
        "maintenance",
    }
)
# N4-c — only an identifier-dot-identifier carries a namespace prefix.
NS_PREFIX_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\.[A-Za-z_][A-Za-z0-9_]*$")
ENV_HELPER_RE = re.compile(r"^_?env_[a-z_]+$")
NUM_CASTS = frozenset({"int", "float"})
# B1 — the BOUNDED string-method allow-list: a fixed set of str methods over an
# ALREADY-RESOLVED string.  Nothing else is ever evaluated.
STR_METHODS = frozenset(
    {"upper", "lower", "casefold", "strip", "title", "capitalize", "replace"}
)
MAX_DEPTH = 8


# ────────────────────────────────────────────────────────────────────────────
# small helpers
# ────────────────────────────────────────────────────────────────────────────
def source_of(src: str, node) -> str:
    """The source text of ``node``, whitespace-normalised."""
    if node is None:
        return UNRESOLVED
    try:
        text = ast.get_source_segment(src, node)
    except Exception:  # pragma: no cover - defensive
        text = None
    if not text:
        try:
            text = ast.unparse(node)
        except Exception:  # pragma: no cover - defensive
            return UNRESOLVED
    return " ".join(text.split())


def literal(node):
    try:
        return ast.literal_eval(node)
    except Exception:
        return None


def norm_policy(text: str) -> str:
    """N4-c — strip a namespace prefix ONLY on an identifier-dot-identifier.

    ``"IdlePolicy.IDLE_GATED"`` -> ``"idle_gated"``;  ``"24.0"`` -> ``"24.0"``
    (VERBATIM — the old ``rsplit(".", 1)[-1]`` turned ``"24.0"`` into ``"0"``).
    """
    if not text or text == UNRESOLVED:
        return UNRESOLVED
    text = text.strip()
    if NS_PREFIX_RE.match(text):
        return text.rsplit(".", 1)[-1].lower()
    return text


def fmt_number(value) -> str:
    """A stable string form for a resolved number (floats keep 9 decimals max)."""
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        text = f"{value:.9f}".rstrip("0")
        if text.endswith("."):
            text += "0"
        return text
    return str(value)


def norm_ident(name: str) -> str:
    return name.lower().replace("_", "")


def sha256_of_lines(lines) -> str:
    digest = hashlib.sha256()
    for line in lines:
        digest.update(line.encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def dotted_for(rel_path: str) -> str:
    path = rel_path[:-3] if rel_path.endswith(".py") else rel_path
    if path.endswith("/__init__"):
        path = path[: -len("/__init__")]
    return path.replace("/", ".")


# ────────────────────────────────────────────────────────────────────────────
# module model
# ────────────────────────────────────────────────────────────────────────────
class Module:
    """A parsed python module: constants, imports, functions, classes."""

    def __init__(self, rel_path: str, path: Path, src: str, tree: ast.Module):
        self.rel = rel_path
        self.path = path
        self.src = src
        self.tree = tree
        self.dotted = dotted_for(rel_path)
        self.consts: dict = {}
        self.imports: dict = {}
        self.func_imports: dict = {}
        self.functions: dict = {}
        self.methods: dict = {}
        self.class_methods: dict = {}
        self.classes: dict = {}
        self.class_attrs: dict = {}
        self._build()

    # -- import base ---------------------------------------------------------
    def _import_base(self, node: ast.ImportFrom) -> str:
        if node.level == 0:
            return node.module or ""
        pkg = self.dotted.split(".")[:-1]
        if node.level > 1:
            pkg = pkg[: len(pkg) - (node.level - 1)]
        parts = list(pkg)
        if node.module:
            parts.extend(node.module.split("."))
        return ".".join(p for p in parts if p)

    # -- build ---------------------------------------------------------------
    def _build(self) -> None:
        for node in self.tree.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        self.consts[target.id] = node.value
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                self.consts[node.target.id] = node.value
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self.functions[node.name] = node
                node._ensemble_owner = self  # the owning module (fast owner lookup)
            elif isinstance(node, ast.ClassDef):
                self.classes[node.name] = node
            elif isinstance(node, ast.ImportFrom):
                base = self._import_base(node)
                for alias in node.names:
                    local = alias.asname or alias.name
                    self.imports[local] = (base, alias.name)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    local = alias.asname or alias.name.split(".")[0]
                    self.imports[local] = (alias.name, None)
        for cls_name, cls_node in self.classes.items():
            for stmt in cls_node.body:
                if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    self.methods.setdefault(stmt.name, stmt)
                    self.class_methods[(cls_name, stmt.name)] = stmt
                target = value = None
                if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                    target, value = stmt.target.id, stmt.value
                elif (
                    isinstance(stmt, ast.Assign)
                    and len(stmt.targets) == 1
                    and isinstance(stmt.targets[0], ast.Name)
                ):
                    target, value = stmt.targets[0].id, stmt.value
                if target and value is not None:
                    self.class_attrs[(cls_name, target)] = value
        # Function-level imports (the house style imports inside the method body)
        # are resolved too — a cadence knob imported inside ``Manager._setup_*``
        # would otherwise be UNRESOLVED.
        for node in ast.walk(self.tree):
            if isinstance(node, ast.ImportFrom):
                base = self._import_base(node)
                for alias in node.names:
                    local = alias.asname or alias.name
                    self.func_imports.setdefault(local, (base, alias.name))
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    local = alias.asname or alias.name.split(".")[0]
                    self.func_imports.setdefault(local, (alias.name, None))


# ────────────────────────────────────────────────────────────────────────────
# resolver
# ────────────────────────────────────────────────────────────────────────────
class Resolver:
    """Static value resolver — bounded, never guesses."""

    def __init__(self, root: Path):
        self.root = root
        self._by_rel: dict = {}
        self._by_dotted: dict = {}

    # -- module lookup -------------------------------------------------------
    def module_by_rel(self, rel_path: str) -> Module | None:
        if rel_path in self._by_rel:
            return self._by_rel[rel_path]
        path = self.root / rel_path
        if not path.is_file():
            self._by_rel[rel_path] = None
            return None
        src = path.read_text(encoding="utf-8", errors="replace")
        tree = ast.parse(src, filename=rel_path)
        module = Module(rel_path, path, src, tree)
        self._by_rel[rel_path] = module
        self._by_dotted[module.dotted] = module
        return module

    def module_by_dotted(self, dotted: str) -> Module | None:
        if dotted in self._by_dotted:
            return self._by_dotted[dotted]
        if dotted in self._by_rel:
            return self._by_rel[dotted]
        rel = dotted.replace(".", "/")
        for candidate in (rel + ".py", rel + "/__init__.py"):
            path = self.root / candidate
            if path.is_file():
                module = self.module_by_rel(candidate)
                if module is not None:
                    return module
        self._by_dotted[dotted] = None
        return None

    # -- public --------------------------------------------------------------
    def value(self, node, mod: Module, scope: dict, depth: int = 0, seen=frozenset()):
        """Resolve ``node`` to a python value (or ``None``) + a reason."""
        if node is None:
            return None, "no-expression"
        if depth > MAX_DEPTH:
            return None, "depth-exhausted"
        if isinstance(node, ast.Constant):
            return node.value, None
        if isinstance(node, ast.Name):
            return self._name(node.id, mod, scope, depth, seen)
        if isinstance(node, ast.Attribute):
            return self._attribute(node, mod, scope, depth, seen)
        if isinstance(node, ast.BinOp):
            left, _ = self.value(node.left, mod, scope, depth + 1, seen)
            right, _ = self.value(node.right, mod, scope, depth + 1, seen)
            if left is None or right is None:
                return None, "unresolved-binop"
            try:
                if isinstance(node.op, ast.Add):
                    return left + right, None
                if isinstance(node.op, ast.Sub):
                    return left - right, None
                if isinstance(node.op, ast.Mult):
                    return left * right, None
                if isinstance(node.op, ast.Div):
                    return left / right, None
                if isinstance(node.op, ast.FloorDiv):
                    return left // right, None
            except Exception:  # pragma: no cover - defensive
                return None, "unresolved-binop"
            return None, "unresolved-binop"
        if isinstance(node, ast.UnaryOp):
            operand, _ = self.value(node.operand, mod, scope, depth + 1, seen)
            if operand is None or not isinstance(operand, (int, float)):
                return None, "unresolved-unary"
            if isinstance(node.op, ast.USub):
                return -operand, None
            if isinstance(node.op, ast.UAdd):
                return +operand, None
            return None, "unresolved-unary"
        if isinstance(node, ast.BoolOp):
            if not isinstance(node.op, ast.Or):
                return None, "unresolved-boolop"
            value = None
            for operand in node.values:
                value, reason = self.value(operand, mod, scope, depth + 1, seen)
                if value is None:
                    return None, reason or "unresolved-boolop"
            return value, None
        if isinstance(node, ast.IfExp):
            # the ELSE branch carries the DEFAULT
            return self.value(node.orelse, mod, scope, depth + 1, seen)
        if isinstance(node, ast.Call):
            return self._call(node, mod, scope, depth, seen)
        if isinstance(node, (ast.List, ast.Tuple)):
            values = []
            for element in node.elts:
                value, _ = self.value(element, mod, scope, depth + 1, seen)
                values.append(value)
            return values, None
        return None, "unsupported-expression"

    # -- name ----------------------------------------------------------------
    def _name(self, name: str, mod: Module, scope: dict, depth: int, seen):
        binding = scope.get(name)
        if binding is not None:
            if isinstance(binding, tuple) and binding and binding[0] == "__tuple__":
                _, call_node, index = binding
                values, reason = self._call_values(call_node, mod, scope, depth, seen)
                if values is None:
                    return None, reason or "unresolved-tuple"
                if not isinstance(values, (list, tuple)) or index >= len(values):
                    return None, "tuple-index-out-of-range"
                return values[index], None
            return self.value(binding, mod, scope, depth + 1, seen)
        if name in mod.consts:
            node = mod.consts[name]
            if id(node) in seen:
                return None, "cyclic-constant"
            return self.value(node, mod, {}, depth + 1, seen | {id(node)})
        if name in mod.imports or name in mod.func_imports:
            target_dotted, original = mod.func_imports.get(name) or mod.imports[name]
            if original is None:
                return None, "imported-module"
            target = self.module_by_dotted(target_dotted)
            if target is None:
                return None, "import-target-missing"
            return self._name(original, target, {}, depth + 1, seen)
        return None, "unresolved-name"

    # -- attribute -----------------------------------------------------------
    def _attribute(self, node: ast.Attribute, mod: Module, scope: dict, depth: int, seen):
        # self.config.<section>.<attr>  /  self.config.<attr>
        section, attr = self._config_path(node)
        if attr is not None:
            return self._config_attr(section, attr, depth, seen)
        # ClassName.CONST
        if isinstance(node.value, ast.Name):
            cls = mod.classes.get(node.value.id)
            if cls is not None:
                default = mod.class_attrs.get((node.value.id, node.attr))
                if default is not None:
                    return self.value(default, mod, {}, depth + 1, seen)
        return None, "unresolved-attribute"

    @staticmethod
    def _config_path(node: ast.Attribute):
        """``self.config.X.Y`` → ``("X", "Y")``; ``self.config.Y`` → ``(None, "Y")``."""
        inner = node.value
        if not isinstance(inner, ast.Attribute):
            return None, None
        if inner.attr == "config" and isinstance(inner.value, ast.Name) and inner.value.id == "self":
            return None, node.attr
        config_node = inner.value
        if (
            isinstance(config_node, ast.Attribute)
            and config_node.attr == "config"
            and isinstance(config_node.value, ast.Name)
            and config_node.value.id == "self"
        ):
            return inner.attr, node.attr
        return None, None

    def _config_attr(self, section: str, attr: str, depth: int, seen):
        config = self.module_by_rel(CONFIG_PATH)
        if config is None:
            return None, "no-config-module"
        candidates: list = []
        if section is None:
            if "Config" in config.classes:
                candidates.append("Config")
        else:
            want = norm_ident(section)
            for cls_name in config.classes:
                normalized = norm_ident(cls_name)
                if normalized == want or normalized == want + "config":
                    candidates.append(cls_name)
        if not candidates:
            return None, "no-config-class"
        resolved = []
        for cls_name in candidates:
            default = config.class_attrs.get((cls_name, attr))
            if default is None:
                continue
            value, reason = self.value(default, config, {}, depth + 1, seen)
            resolved.append((cls_name, value, reason))
        if not resolved:
            return None, "no-config-attribute"
        distinct = {repr(value) for _, value, _ in resolved if value is not None}
        if len(distinct) > 1:
            names = ",".join(cls_name for cls_name, _, _ in resolved)
            return None, f"ambiguous-config-class:{names}"
        for _, value, reason in resolved:
            if value is not None:
                return value, None
        return None, resolved[0][2] or "unresolved-config-attribute"

    # -- call ----------------------------------------------------------------
    def _call(self, node: ast.Call, mod: Module, scope: dict, depth: int, seen):
        values, reason = self._call_values(node, mod, scope, depth, seen)
        if values is None:
            return None, reason
        if isinstance(values, (list, tuple)):
            return None, "call-returns-a-sequence"
        return values, None

    def _call_values(self, node: ast.Call, mod: Module, scope: dict, depth: int, seen):
        """Resolve a call to a value, or to a LIST when the call returns a tuple."""
        func = node.func
        name = func.id if isinstance(func, ast.Name) else None
        if name is not None:
            if ENV_HELPER_RE.match(name):
                for arg in node.args[1:]:
                    return self.value(arg, mod, scope, depth + 1, seen)
                for keyword in node.keywords:
                    if keyword.arg in ("default", "default_value"):
                        return self.value(keyword.value, mod, scope, depth + 1, seen)
                return None, "env-helper-without-default"
            if name in NUM_CASTS and node.args:
                return self.value(node.args[0], mod, scope, depth + 1, seen)
            if name in ("max", "min") and node.args:
                numbers = []
                for arg in node.args:
                    value, _ = self.value(arg, mod, scope, depth + 1, seen)
                    if isinstance(value, (int, float)) and not isinstance(value, bool):
                        numbers.append(value)
                if not numbers:
                    return None, "max-min-unresolved"
                return (max(numbers) if name == "max" else min(numbers)), None
            if name == "Field":
                for keyword in node.keywords:
                    if keyword.arg == "default":
                        return self.value(keyword.value, mod, scope, depth + 1, seen)
                if node.args:
                    return self.value(node.args[0], mod, scope, depth + 1, seen)
                return None, "field-without-default"
        if isinstance(func, ast.Attribute) and func.attr == "get" and len(node.args) >= 2:
            return self.value(node.args[1], mod, scope, depth + 1, seen)
        if isinstance(func, ast.Attribute) and func.attr in STR_METHODS:
            # B1 — a BOUNDED string method over an already-resolved string.
            base, _ = self.value(func.value, mod, scope, depth + 1, seen)
            if not isinstance(base, str):
                return None, "str-method-on-non-string"
            args = []
            for arg in node.args:
                arg_value, _ = self.value(arg, mod, scope, depth + 1, seen)
                if not isinstance(arg_value, str):
                    return None, "str-method-arg-not-a-literal-string"
                args.append(arg_value)
            try:
                if func.attr == "upper":
                    return base.upper(), None
                if func.attr == "lower":
                    return base.lower(), None
                if func.attr == "casefold":
                    return base.casefold(), None
                if func.attr == "strip":
                    return base.strip(*args), None
                if func.attr == "title":
                    return base.title(), None
                if func.attr == "capitalize":
                    return base.capitalize(), None
                if func.attr == "replace" and len(args) == 2:
                    return base.replace(args[0], args[1]), None
            except Exception:  # pragma: no cover - defensive
                return None, "str-method-failed"
            return None, "unsupported-str-method"
        function = self._lookup_function(func, mod)
        if function is not None:
            return self._function_result(function, node, mod, scope, depth, seen)
        return None, "unresolved-call"

    def _lookup_function(self, func, mod: Module):
        if not isinstance(func, ast.Name):
            return None
        if func.id in mod.functions:
            return mod.functions[func.id]
        if func.id in mod.imports:
            target_dotted, original = mod.imports[func.id]
            target = self.module_by_dotted(target_dotted)
            if target is not None and original in target.functions:
                return target.functions[original]
        return None

    def _function_result(self, function, call: ast.Call, mod: Module, scope: dict, depth: int, seen):
        owner = self._owner_module(function)
        if owner is None:
            return None, "function-owner-unknown"
        key = (owner.dotted, function.name)
        if key in seen:
            return None, "cyclic-function"
        seen = seen | {key}
        fn_scope = build_scope(function)
        args = list(call.args)
        kwargs = {kw.arg: kw.value for kw in call.keywords if kw.arg}
        positional = function.args.posonlyargs + function.args.args
        for index, param in enumerate(positional):
            if index < len(args):
                fn_scope[param.arg] = args[index]
            elif param.arg in kwargs:
                fn_scope[param.arg] = kwargs[param.arg]
        for param in function.args.kwonlyargs:
            if param.arg in kwargs:
                fn_scope[param.arg] = kwargs[param.arg]
        for name, default in param_defaults(function).items():
            if name not in fn_scope:
                fn_scope[name] = default
        for node in iter_returns(function):
            value, reason = self.value(node, owner, fn_scope, depth + 1, seen)
            if value is not None:
                return value, None
            if isinstance(node, (ast.Tuple, ast.List)):
                elements = []
                for element in node.elts:
                    element_value, _ = self.value(element, owner, fn_scope, depth + 1, seen)
                    elements.append(element_value)
                if any(element is not None for element in elements):
                    return elements, None
        return None, "unresolved-function-return"

    def _owner_module(self, function) -> Module | None:
        return getattr(function, "_ensemble_owner", None)


# ────────────────────────────────────────────────────────────────────────────
# scope building
# ────────────────────────────────────────────────────────────────────────────
def iter_assignments(function):
    """Assignments of ``function``'s own scope (nested defs are skipped)."""
    stack = list(function.body)
    while stack:
        node = stack.pop(0)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            continue
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            yield node
        stack.extend(ast.iter_child_nodes(node))


def iter_returns(function):
    stack = list(function.body)
    while stack:
        node = stack.pop(0)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            continue
        if isinstance(node, ast.Return):
            yield node.value
        stack.extend(ast.iter_child_nodes(node))


def param_defaults(function) -> dict:
    """parameter name → its default AST node (ast.arg carries NO default)."""
    defaults: dict = {}
    args = function.args
    positional = list(args.posonlyargs) + list(args.args)
    if args.defaults:
        for param, default in zip(positional[len(positional) - len(args.defaults):], args.defaults):
            defaults[param.arg] = default
    for param, default in zip(args.kwonlyargs, args.kw_defaults):
        if default is not None:
            defaults[param.arg] = default
    return defaults


def build_scope(function) -> dict:
    """name → binding node for ``function``'s scope (tuple targets included)."""
    scope: dict = {}
    if function is None:
        return scope
    for node in iter_assignments(function):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                bind(scope, target, node.value)
        elif isinstance(node, ast.AnnAssign):
            if node.value is not None:
                bind(scope, node.target, node.value)
        elif isinstance(node, ast.AugAssign):
            bind(scope, node.target, node.value)
    for name, default in param_defaults(function).items():
        scope.setdefault(name, default)
    return scope


def bind(scope: dict, target, value) -> None:
    if isinstance(target, ast.Name):
        scope[target.id] = value
    elif isinstance(target, (ast.Tuple, ast.List)):
        for index, element in enumerate(target.elts):
            if isinstance(element, ast.Name):
                scope[element.id] = ("__tuple__", value, index)


def enclosing_functions(tree: ast.Module) -> dict:
    """id(node) → the enclosing function node (or None)."""
    mapping: dict = {}

    def recurse(node, function):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                mapping[id(child)] = function
                recurse(child, child)
            else:
                mapping[id(child)] = function
                recurse(child, function)

    recurse(tree, None)
    return mapping


# ────────────────────────────────────────────────────────────────────────────
# enumeration
# ────────────────────────────────────────────────────────────────────────────
def discover(root: Path) -> list:
    found: list = []
    for base in GLOB_ROOTS:
        top = root / base
        if not top.is_dir():
            continue
        for path in top.rglob("*.py"):
            if any(part in SKIP_DIRS for part in path.parts):
                continue
            found.append(path)
    return sorted(found)


def keyword_of(call: ast.Call, name: str):
    for keyword in call.keywords:
        if keyword.arg == name:
            return keyword.value
    return None


def is_maintenance_register(node: ast.Call, src: str) -> bool:
    """A-1 — the callee allow-list plus the house convention."""
    func = node.func
    if not isinstance(func, ast.Attribute) or func.attr != "register":
        return False
    receiver = func.value
    tail = receiver.attr if isinstance(receiver, ast.Attribute) else None
    if tail in MAINT_RECEIVER_ALLOWLIST:
        return True
    return "maint" in source_of(src, receiver).lower()


def is_engine_spec(node: ast.Call) -> str | None:
    func = node.func
    if isinstance(func, ast.Name) and func.id in ("JobSpec", "ContinuitySpec"):
        return func.id
    return None


def find_call(function, callee: str):
    """The first ``callee(...)`` call inside ``function``."""
    stack = list(function.body)
    while stack:
        node = stack.pop(0)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            continue
        if isinstance(node, ast.Call):
            func = node.func
            name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
            if name == callee:
                return node
        stack.extend(ast.iter_child_nodes(node))
    return None


def ctor_defaults(resolver: Resolver, maint: Module) -> dict:
    """N4-e — PARSE the MaintenanceJob constructor defaults (value + line)."""
    out: dict = {}
    register = maint.methods.get("register")
    if register is None:
        return out
    call = find_call(register, "MaintenanceJob")
    if call is None:
        return out
    for key in ("idle_policy", "max_staleness_hours"):
        keyword = keyword_of(call, key)
        if keyword is None:
            continue
        branch = keyword.orelse if isinstance(keyword, ast.IfExp) else keyword
        default_node = branch
        has_default_arg = False
        if isinstance(branch, ast.Call) and len(branch.args) >= 2:
            default_node = branch.args[1]
            has_default_arg = True
        source = source_of(maint.src, default_node)
        if key == "idle_policy":
            value = norm_policy(source)
        elif has_default_arg:
            value = norm_policy(source)
        else:
            # ``JOB_MAX_STALENESS_HOURS.get(name)`` — no default argument ⇒ None.
            value = "none"
        out[key] = {
            "value": value,
            "source": source_of(maint.src, branch),
            "source_line": getattr(branch, "lineno", 0),
        }
    return out


def policy_tables(resolver: Resolver, maint: Module) -> dict:
    tables: dict = {}
    for table_name in ("JOB_IDLE_POLICIES", "JOB_MAX_STALENESS_HOURS"):
        node = maint.consts.get(table_name)
        table: dict = {}
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                name = literal(key)
                if name is None:
                    continue
                resolved, reason = resolver.value(value, maint, {}, 0)
                if resolved is None:
                    table[str(name)] = norm_policy(source_of(maint.src, value))
                else:
                    table[str(name)] = fmt_number(resolved)
        tables[table_name] = table
    return tables


def effective_policy(call_kw: dict, tables: dict, defaults: dict, name: str, key: str, ctor: dict):
    """(value, source) for the effective idle policy / staleness."""
    site = call_kw.get(key)
    if site and site not in {"None", "null"}:
        return norm_policy(site), "call-site"
    table_name = "JOB_IDLE_POLICIES" if key == "idle_policy" else "JOB_MAX_STALENESS_HOURS"
    table = tables.get(table_name, {})
    if name in table:
        return table[name], "table"
    default = defaults.get(key)
    if default and default not in {"None", "null"}:
        return norm_policy(default), "register-default"
    ctor_default = ctor.get(key, {})
    return ctor_default.get("value", UNRESOLVED), "ctor-default"


def _effective_interval(
    src: str,
    node,
    module: Module,
    scope: dict,
    resolver: Resolver,
    register_defaults: dict,
    ctor: dict,
) -> str:
    """The EFFECTIVE ``check_interval_seconds`` of a registration.

    A COMPARED field (the tenth A-row field).  The commission's centre of
    gravity — "all 15 existing rows keep ``check_interval_seconds = None``" —
    is only pinned when the field is RESOLVED and COMPARED; before this
    field the keyword was parsed and DISCARDED, so a fast tick planted on an
    existing row left every rule GREEN.

    The ladder mirrors ``effective_policy``:

      1. the call-site keyword, when it is not ``None``
      2. else the ``register()`` signature default
      3. else the ``MaintenanceJob`` constructor default
      4. else ``"none"`` — the field does not exist at all (the pristine
         tip), i.e. the job has NO own tick

    ``"none"`` is the house-consistent spelling for "unset" (the same
    spelling ``ctor_defaults`` uses for an absent default).  A call-site
    value that cannot be resolved is the ``UNRESOLVED`` sentinel — NEVER a
    source proxy — and the I1 unresolved clause then makes it RED.
    """
    if node is not None:
        source = source_of(src, node)
        if source in {"None", "null"}:
            return "none"
        value, reason = resolver.value(node, module, scope, 0)
        if value is None:
            # ``resolver.value`` returns ``(None, None)`` for a RESOLVED
            # ``None`` and ``(None, <reason>)`` for an unresolved expression.
            return "none" if reason is None else UNRESOLVED
        if isinstance(value, bool):
            return str(value)
        if isinstance(value, (int, float)):
            return fmt_number(value)
        # The field is ``float | None`` — anything else is not a value.
        return UNRESOLVED
    default = register_defaults.get("check_interval_seconds")
    if default:
        if default in {"None", "null"}:
            return "none"
        return default
    ctor_default = ctor.get("check_interval_seconds", {})
    value = ctor_default.get("value")
    return value if value else "none"


def enumerate_root(root: Path, generated_at_tip: str | None = None) -> dict:
    resolver = Resolver(root)
    maint = resolver.module_by_rel(MAINT_PATH)
    if maint is None:
        raise SystemExit(f"missing {MAINT_PATH} under {root}")
    tables = policy_tables(resolver, maint)
    ctor = ctor_defaults(resolver, maint)
    register_defaults: dict = {}
    register = maint.methods.get("register")
    if register is not None:
        for name, default in param_defaults(register).items():
            register_defaults[name] = source_of(maint.src, default)

    files = discover(root)
    maintenance_jobs: list = []
    engine_jobs: list = []
    engine_sites: list = []
    engine_factories: list = []
    registration_files: list = []
    errors: list = []

    for path in files:
        rel = str(path.relative_to(root))
        src = path.read_text(encoding="utf-8", errors="replace")
        try:
            tree = ast.parse(src, filename=rel)
        except SyntaxError as exc:
            errors.append({"file": rel, "error": f"syntax: {exc}"})
            continue
        module = Module(rel, path, src, tree)
        resolver._by_rel[rel] = module
        resolver._by_dotted[module.dotted] = module
        scopes = enclosing_functions(tree)
        touched = False
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if is_maintenance_register(node, src):
                touched = True
                function = scopes.get(id(node))
                scope = build_scope(function)
                keywords = {kw.arg: source_of(src, kw.value) for kw in node.keywords if kw.arg}
                positional = [source_of(src, arg) for arg in node.args]
                # R1 — the A-row ``name`` is a COMPARED field AND the row KEY:
                # resolve it through the same bounded resolver as
                # ``_string_value`` and fall back to the UNRESOLVED sentinel.
                # NEVER a source proxy (a bare identifier / the source text).
                name_node = node.args[0] if node.args else keyword_of(node, "name")
                name = _string_value(name_node, module, resolver, scope)
                cadence_node = keyword_of(node, "min_interval_hours")
                if cadence_node is None and len(node.args) > 1:
                    cadence_node = node.args[1]
                cadence = source_of(src, cadence_node)
                resolved, reason = resolver.value(cadence_node, module, scope, 0)
                if resolved is None:
                    cadence_default = UNRESOLVED
                elif isinstance(resolved, bool):
                    cadence_default = str(resolved)
                elif isinstance(resolved, (int, float)):
                    cadence_default = fmt_number(resolved)
                else:
                    cadence_default = norm_policy(source_of(src, cadence_node))
                idle, idle_source = effective_policy(keywords, tables, register_defaults, name, "idle_policy", ctor)
                stale, stale_source = effective_policy(
                    keywords, tables, register_defaults, name, "max_staleness_hours", ctor
                )
                interval_node = keyword_of(node, "check_interval_seconds")
                interval_value = _effective_interval(
                    src,
                    interval_node,
                    module,
                    scope,
                    resolver,
                    register_defaults,
                    ctor,
                )
                maintenance_jobs.append(
                    {
                        "name": name,
                        "cadence_expr": cadence,
                        "cadence_config_default": cadence_default,
                        "idle_policy": idle,
                        "idle_policy_source": idle_source,
                        "max_staleness_hours": stale,
                        "staleness_source": stale_source,
                        "check_interval_seconds": interval_value,
                        "file": rel,
                        "line": node.lineno,
                    }
                )
                continue
            spec_kind = is_engine_spec(node)
            if spec_kind == "ContinuitySpec":
                touched = True
                job_id_node = keyword_of(node, "job_id")
                interval_node = keyword_of(node, "default_seconds")
                kill_node = None
                interval_value, _ = resolver.value(interval_node, module, {}, 0)
                engine_jobs.append(
                    {
                        "id": _string_value(job_id_node, module, resolver, {}),
                        "kind": "continuity",
                        "interval_expr": source_of(src, interval_node),
                        "interval_default": (
                            fmt_number(interval_value)
                            if interval_value is not None and not isinstance(interval_value, bool)
                            else UNRESOLVED
                        ),
                        "kill_switch_key": UNRESOLVED,
                        "file": rel,
                        "line": node.lineno,
                    }
                )
                continue
            if spec_kind == "JobSpec":
                touched = True
                id_node = keyword_of(node, "id")
                if isinstance(id_node, ast.Attribute):
                    # N4-d — a FACTORY site (one spec per table/DB row).
                    engine_factories.append(
                        {"file": rel, "line": node.lineno, "id_expr": source_of(src, id_node)}
                    )
                    continue
                function = scopes.get(id(node))
                scope = build_scope(function)
                trigger = keyword_of(node, "trigger")
                interval_node = None
                if isinstance(trigger, ast.Call):
                    interval_node = keyword_of(trigger, "seconds")
                interval_value, _ = resolver.value(interval_node, module, scope, 0)
                kill_node = keyword_of(node, "kill_switch_key")
                engine_jobs.append(
                    {
                        "id": _string_value(id_node, module, resolver, scope),
                        "kind": "native",
                        "interval_expr": source_of(src, interval_node),
                        "interval_default": (
                            fmt_number(interval_value)
                            if interval_value is not None and not isinstance(interval_value, bool)
                            else UNRESOLVED
                        ),
                        "kill_switch_key": _string_value(kill_node, module, resolver, scope),
                        "file": rel,
                        "line": node.lineno,
                    }
                )
                continue
            func = node.func
            if isinstance(func, ast.Attribute) and func.attr == "aregister":
                touched = True
                engine_sites.append(
                    {
                        "file": rel,
                        "line": node.lineno,
                        "arg": source_of(src, node.args[0]) if node.args else UNRESOLVED,
                    }
                )
        if touched:
            registration_files.append(rel)

    file_list = sorted(str(p.relative_to(root)) for p in files)
    doc = {
        "schema": SCHEMA_VERSION,
        "generator": GENERATOR_VERSION,
        "generated_at_tip": generated_at_tip or git_tip(root),
        "files_scanned": file_list,
        "files_scanned_sha256": sha256_of_lines(file_list),
        "registration_files": sorted(registration_files),
        "registration_files_sha256": sha256_of_lines(sorted(registration_files)),
        "policy_tables": tables,
        "policy_tables_sha256": sha256_of_lines(
            [f"{table}={name}={value}" for table, values in sorted(tables.items()) for name, value in sorted(values.items())]
        ),
        "ctor_defaults": ctor,
        "maintenance_jobs": sorted(maintenance_jobs, key=lambda row: (row["file"], row["line"])),
        "engine_jobs": sorted(engine_jobs, key=lambda row: (row["file"], row["line"])),
        "engine_spec_factory_sites": sorted(engine_factories, key=lambda row: (row["file"], row["line"])),
        "engine_register_sites": sorted(engine_sites, key=lambda row: (row["file"], row["line"])),
        "errors": errors,
    }
    return doc


def _string_value(node, module: Module, resolver: Resolver, scope: dict) -> str:
    """A string-ish value (literal or resolved module constant).

    B1 — NEVER a SOURCE PROXY: when the expression cannot be resolved the
    result is the ``UNRESOLVED`` sentinel.  A bare identifier name in a
    COMPARED field is a silent false-green (a change to the constant's VALUE
    would be invisible) and is therefore forbidden.
    """
    if node is None:
        return UNRESOLVED
    value = literal(node)
    if isinstance(value, str):
        return value
    resolved, _ = resolver.value(node, module, scope, 0)
    if isinstance(resolved, str):
        return resolved
    if isinstance(resolved, (int, float)) and not isinstance(resolved, bool):
        return fmt_number(resolved)
    return UNRESOLVED


def git_tip(root: Path) -> str:
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except Exception:  # pragma: no cover - defensive
        return "UNKNOWN"
    if result.returncode != 0:
        return "UNKNOWN"
    return result.stdout.strip() or "UNKNOWN"


# ────────────────────────────────────────────────────────────────────────────
# the I1 gate
# ────────────────────────────────────────────────────────────────────────────
def compare_rows(baseline_rows, current_rows, compared_fields, key_field, exempt=None):
    """(ok, offenders, exemptions)."""
    current_by_key = {row.get(key_field): row for row in current_rows}
    baseline_by_key = {row.get(key_field): row for row in baseline_rows}
    offenders: list = []
    exemptions: list = []
    for key, baseline_row in sorted(baseline_by_key.items(), key=lambda item: str(item[0])):
        current_row = current_by_key.get(key)
        if current_row is None:
            offenders.append({"key": key, "field": "<row>", "baseline": "<present>", "current": "<MISSING>"})
            continue
        for field in compared_fields:
            if exempt is not None and exempt(baseline_row, current_row, field):
                exemptions.append({"key": key, "field": field, "reason": "exempt-field"})
                continue
            baseline_value = baseline_row.get(field)
            current_value = current_row.get(field)
            if baseline_value != current_value:
                offenders.append(
                    {
                        "key": key,
                        "field": field,
                        "baseline": baseline_value,
                        "current": current_value,
                    }
                )
    return (not offenders), offenders, exemptions


def is_exempt_field(baseline_row, current_row, field) -> bool:
    """``kill_switch_key`` is exempt on the engine CONTINUITY rows.

    The continuity rows (``ContinuitySpec``) carry no kill-switch key at all —
    the key is derived at boot (``boot.py``) from the row's service tag — so
    the field is legitimately absent there (N4-b).
    """
    if field != "kill_switch_key":
        return False
    return baseline_row.get("kind") == "continuity" or current_row.get("kind") == "continuity"


def run_check(current: dict, baseline: dict, expect_added) -> dict:
    rules: list = []

    def rule(name, ok, detail, evidence=None):
        rules.append(
            {
                "rule": name,
                "status": "GREEN" if ok else "RED",
                "detail": detail,
                "evidence": evidence if evidence is not None else {},
            }
        )

    baseline_a = baseline.get("maintenance_jobs", [])
    current_a = current.get("maintenance_jobs", [])
    baseline_b = baseline.get("engine_jobs", [])
    current_b = current.get("engine_jobs", [])

    ok, offenders, exemptions = compare_rows(baseline_a, current_a, A_COMPARED_FIELDS, "name")
    rule(
        "i1_a_rows",
        ok,
        "every baseline A row present with identical compared fields (§4.5)"
        if ok
        else "A row drift: %d compared field(s) differ" % len(offenders),
        {"offenders": offenders, "exemptions": exemptions, "compared_fields": list(A_COMPARED_FIELDS)},
    )

    expected_count = len(baseline_a) + len(expect_added)
    rule(
        "i1_a_row_count",
        len(current_a) == expected_count,
        "A row count %d == expected %d" % (len(current_a), expected_count)
        if len(current_a) == expected_count
        else "A row count %d != expected %d (baseline %d + added %s)"
        % (len(current_a), expected_count, len(baseline_a), sorted(expect_added) or "[]"),
        {"current": len(current_a), "expected": expected_count, "baseline": len(baseline_a)},
    )

    baseline_names = {row.get("name") for row in baseline_a}
    current_names = {row.get("name") for row in current_a}
    expected_names = baseline_names | set(expect_added)
    rule(
        "i1_a_name_set",
        current_names == expected_names,
        "A name set == baseline ∪ added" if current_names == expected_names else "A name set drift",
        {
            "missing": sorted(str(n) for n in (expected_names - current_names)),
            "unexpected": sorted(str(n) for n in (current_names - expected_names)),
        },
    )

    ok, offenders, exemptions = compare_rows(
        baseline_b, current_b, B_COMPARED_FIELDS, "id", exempt=is_exempt_field
    )
    rule(
        "i1_b_rows",
        ok,
        "every baseline B row present with identical compared fields"
        if ok
        else "B row drift: %d compared field(s) differ" % len(offenders),
        {"offenders": offenders, "exemptions": exemptions, "compared_fields": list(B_COMPARED_FIELDS)},
    )

    rule(
        "i1_b_row_count",
        len(current_b) == len(baseline_b),
        "B row count %d == baseline %d" % (len(current_b), len(baseline_b))
        if len(current_b) == len(baseline_b)
        else "B row count %d != baseline %d" % (len(current_b), len(baseline_b)),
        {"current": len(current_b), "baseline": len(baseline_b)},
    )

    baseline_registration = set(baseline.get("registration_files", []))
    current_registration = set(current.get("registration_files", []))
    rule(
        "i1_registration_files",
        baseline_registration == current_registration,
        "registration_files identical"
        if baseline_registration == current_registration
        else "registration_files changed",
        {
            "missing": sorted(baseline_registration - current_registration),
            "unexpected": sorted(current_registration - baseline_registration),
            "baseline_sha256": baseline.get("registration_files_sha256"),
            "current_sha256": current.get("registration_files_sha256"),
        },
    )

    baseline_tables = baseline.get("policy_tables", {})
    current_tables = current.get("policy_tables", {})
    table_diff = {}
    for table_name in sorted(set(baseline_tables) | set(current_tables)):
        base_table = baseline_tables.get(table_name, {})
        cur_table = current_tables.get(table_name, {})
        differences = {}
        for name in sorted(set(base_table) | set(cur_table)):
            if base_table.get(name) != cur_table.get(name):
                differences[name] = {"baseline": base_table.get(name), "current": cur_table.get(name)}
        if differences:
            table_diff[table_name] = differences
    rule(
        "i1_policy_tables",
        not table_diff,
        "policy tables identical" if not table_diff else "policy table drift: %s" % sorted(table_diff),
        {
            "differences": table_diff,
            "baseline_sha256": baseline.get("policy_tables_sha256"),
            "current_sha256": current.get("policy_tables_sha256"),
        },
    )

    # A-2 — files_scanned is a SUPERSET check (a routine file addition is not a RED).
    baseline_files = set(baseline.get("files_scanned", []))
    current_files = set(current.get("files_scanned", []))
    missing_files = sorted(baseline_files - current_files)
    added_files = sorted(current_files - baseline_files)
    rule(
        "i1_files_scanned",
        not missing_files,
        "files_scanned is a superset of the baseline (%d file(s) added)"
        % len(added_files)
        if not missing_files
        else "files_scanned lost %d baseline file(s)" % len(missing_files),
        {
            "missing": missing_files,
            "added": added_files,
            "baseline_sha256": baseline.get("files_scanned_sha256"),
            "current_sha256": current.get("files_scanned_sha256"),
        },
    )

    baseline_ctor = baseline.get("ctor_defaults", {})
    current_ctor = current.get("ctor_defaults", {})
    ctor_diff = {}
    for key in sorted(set(baseline_ctor) | set(current_ctor)):
        base_entry = baseline_ctor.get(key, {})
        cur_entry = current_ctor.get(key, {})
        # B2 — compare the VALUE and the SOURCE TEXT (the expression), NEVER the
        # absolute line: Phase 1 adds lines ABOVE the constructor default, so a
        # line-pin would go RED on a pure addition.  The line stays in the
        # fixture as reviewer-visible evidence (N4-e) — it is not a gate field.
        if base_entry.get("value") != cur_entry.get("value") or base_entry.get("source") != cur_entry.get("source"):
            ctor_diff[key] = {"baseline": base_entry, "current": cur_entry}
    rule(
        "i1_ctor_defaults",
        not ctor_diff,
        "the MaintenanceJob constructor defaults (value + source expression) are unchanged"
        if not ctor_diff
        else "constructor-default drift",
        {"differences": ctor_diff},
    )

    # N4-b — the UNRESOLVED clause: every COMPARED field must resolve.
    # The 12 engine continuity rows' ``kill_switch_key`` is exempt (the field
    # is legitimately absent on engine rows) — its baseline "UNRESOLVED" is an
    # accepted pin.
    unresolved_problems: list = []
    for rows_base, rows_current, fields, key_field in (
        (baseline_a, current_a, A_COMPARED_FIELDS, "name"),
        (baseline_b, current_b, B_COMPARED_FIELDS, "id"),
    ):
        current_by_key = {row.get(key_field): row for row in rows_current}
        for base_row in rows_base:
            key = base_row.get(key_field)
            current_row = current_by_key.get(key)
            for field in fields:
                if is_exempt_field(base_row, current_row or {}, field):
                    continue
                if base_row.get(field) == UNRESOLVED:
                    unresolved_problems.append(
                        {"key": key, "field": field, "problem": "baseline-UNRESOLVED"}
                    )
                if current_row is not None and current_row.get(field) == UNRESOLVED:
                    unresolved_problems.append(
                        {"key": key, "field": field, "problem": "live-UNRESOLVED"}
                    )
        # a row that is NOT in the baseline (an added registration) must resolve too
        for current_row in rows_current:
            if current_row.get(key_field) in {row.get(key_field) for row in rows_base}:
                continue
            for field in fields:
                if is_exempt_field(current_row, current_row, field):
                    continue
                if current_row.get(field) == UNRESOLVED:
                    unresolved_problems.append(
                        {"key": current_row.get(key_field), "field": field, "problem": "added-row-UNRESOLVED"}
                    )
    rule(
        "i1_unresolved_clause",
        not unresolved_problems,
        "every compared field that is NOT EXEMPT resolves to a VALUE (no sentinel, no source proxy); "
        "the only UNRESOLVED values are the exempt "
        "continuity kill_switch_key pins)"
        if not unresolved_problems
        else "UNRESOLVED drift in %d compared field(s)" % len(unresolved_problems),
        {"problems": unresolved_problems},
    )

    status = "RED" if any(item["status"] == "RED" for item in rules) else "GREEN"
    return {"status": status, "rules": rules}


# ────────────────────────────────────────────────────────────────────────────
# CLI
# ────────────────────────────────────────────────────────────────────────────
def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("root", help="repository root (the tree that holds daemon/ and scripts/)")
    parser.add_argument("--out", default="-", help="fixture output path (default: stdout)")
    parser.add_argument("--check", default=None, help="baseline fixture to compare against (I1 mode)")
    parser.add_argument(
        "--generated-at-tip",
        default=None,
        help="the tip recorded in the fixture's `generated_at_tip` (default: the git HEAD of <root>). "
        "Pass it to keep a pristine-tip provenance when the enumerator is re-run at a later tip; "
        "`--check` ignores this field entirely.",
    )
    parser.add_argument(
        "--expect-added",
        default="",
        help="comma-separated A-row names the tip is expected to add on top of the baseline "
        "(Phase 1: rag_health_probe).  Default: none (the baseline is self-consistent).",
    )
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    if not root.is_dir():
        print(f"error: root {root} is not a directory", file=sys.stderr)
        return 2

    try:
        document = enumerate_root(root, args.generated_at_tip)
    except SyntaxError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.check:
        baseline_path = Path(args.check)
        if not baseline_path.is_file():
            print(f"error: baseline {baseline_path} not found", file=sys.stderr)
            return 2
        baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
        expect_added = [name for name in args.expect_added.split(",") if name.strip()]
        report = run_check(document, baseline, expect_added)
        print(json.dumps(report, indent=2, sort_keys=True))
        for item in report["rules"]:
            print(f"{item['rule']}: {item['status']} — {item['detail']}", file=sys.stderr)
        return 0 if report["status"] == "GREEN" else 1

    text = json.dumps(document, indent=2, sort_keys=True)
    if args.out == "-":
        print(text)
    else:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
