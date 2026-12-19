"""Env assembly for ``satellite-exec`` (D11, plan §5/§6, W6).

Port of the wrapper's ``_allow_listed_env`` (scripts/systemd/ensemble-views)
into Python, using the house ``.env`` loader semantics (launcher.sh
``load_env_file`` + ``_env_strip_value``).

House semantics (KEY=VALUE):
  * blank lines and ``#``-comments skipped
  * optional ``export `` prefix stripped
  * lines without ``=`` skipped with a warning (name + line number only,
    never a value)
  * key validated against ``^[A-Za-z_][A-Za-z0-9_]*$`` — an invalid key is
    skipped with a warning (name + line number only, never a value)
  * ``PATH`` is SUPERVISOR-OWNED: a ``PATH=`` line in ``.env`` is IGNORED
    (loud warning: name + line number only, never a value) — PATH comes from
    the inherited (unit) environment only
  * one layer of matching surrounding quotes is stripped
  * unquoted inline comments (`` # ...``) are stripped
  * empty value == absent

PHASE-1 FIX (Phase-0 finding ``env-assembly-proof.md``; tightened M3)
-------------------------------------------------------
Unit-owned names (:data:`manifest.ALL_UNIT_OWNED`) take their VALUES from the
manifest ROW ONLY — **never** from the manager's ambient ``os.environ`` and
**never** from ``.env``. Any ambient/.env value for a unit-owned name is
DROPPED before the row is consulted, so a stray ambient
``ENSEMBLE_LIVE_VIEWS_*`` (the manager's environment) cannot retarget the
satellite — including for a name the row does not carry.

* A REQUIRED unit-owned name (:data:`manifest.REQUIRED_UNIT_OWNED` — every
  unit-owned name EXCEPT ``MALLOC_ARENA_MAX``) missing or empty in the row
  is a LOUD :class:`SatellitesEnvAssemblyError` — never a silent ambient
  pick.
* ``MALLOC_ARENA_MAX`` stays default-only: when the row does not carry it,
  ``"2"`` applies (step 5).
* Non-unit-owned allow-listed names keep the wrapper semantics: ``.env``
  wins, ambient ``os.environ`` is the fallback.

Precedence (wrapper :271-272, :295-309):
  unit-owned names: manifest ROW ONLY (required name missing ⇒ refusal;
      ``MALLOC_ARENA_MAX`` default-only = "2");
  non-unit-owned allow-listed names: .env > ambient > absent.

W6 self-assertion: the built child env MUST be a subset of
``env_allow ∪ env_unit_owned``; otherwise :func:`assert_w6` raises
(``SatellitesEnvAssemblyError``).
"""

from __future__ import annotations

import logging
import os
import re
from typing import Dict, Iterable, Set

from . import manifest as M
from .manifest import REQUIRED_UNIT_OWNED, SatelliteManifest

__all__ = [
    "SatellitesEnvAssemblyError",
    "load_env_file_house",
    "strip_value_house",
    "assemble_child_env",
    "assert_w6",
]

logger = logging.getLogger(__name__)

_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class SatellitesEnvAssemblyError(Exception):
    """Raised when env assembly refuses (W6 assertion, unknown deployment)."""


def strip_value_house(value: str) -> str:
    """Port of launcher.sh ``_env_strip_value``."""
    v = value
    # 1. wrapped in matching quotes -> quoted; strip one layer.
    if len(v) >= 2 and v[0] == v[-1] and v[0] in ('"', "'"):
        return v[1:-1]
    # 2. unquoted: strip from first ' #' (whitespace-prefixed #).
    i = 0
    n = len(v)
    prev = ""
    while i < n:
        c = v[i]
        if c == "#" and prev in (" ", "\t"):
            v = v[:i].rstrip()
            break
        prev = c
        i += 1
    # 3. one layer of matching surrounding quotes afterwards.
    if len(v) >= 2 and v[0] == v[-1] and v[0] in ('"', "'"):
        v = v[1:-1]
    return v


def load_env_file_house(path: str) -> Dict[str, str]:
    """Port of launcher.sh ``load_env_file``. Returns a dict of key->value.

    House semantics: KEY=VALUE, last-wins (a later line overrides an earlier
    one), empty value == present-but-empty (caller treats empty as absent).
    PATH is supervisor-owned and is IGNORED here.
    """
    result: Dict[str, str] = {}
    if not os.path.isfile(path):
        return result
    try:
        fh = open(path, "r", encoding="utf-8")
    except OSError as exc:
        # M4: an unreadable .env must NOT escape the refusal contract as a
        # raw traceback — the caller maps SatellitesEnvAssemblyError to the
        # typed refusal (exit 78). The message carries the PATH only; a
        # value from the file is never logged.
        raise SatellitesEnvAssemblyError(
            f".env unreadable at {path!r} ({type(exc).__name__}) — refusing"
        ) from exc
    with fh:
        for lineno, raw in enumerate(fh, start=1):
            line = raw.rstrip("\n").rstrip("\r")
            line = line.strip()
            if not line:
                continue
            if line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[len("export "):].strip()
            if "=" not in line:
                logger.warning(
                    "env-assembly: %s line %d: no '=' — line skipped "
                    "(name only, value never logged)",
                    path,
                    lineno,
                )
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip()
            if not _KEY_RE.match(key):
                logger.warning(
                    "env-assembly: %s line %d: key %r is not a valid env "
                    "name — line skipped (value never logged)",
                    path,
                    lineno,
                    key,
                )
                continue
            if key == "PATH":
                # supervisor-owned: ignore
                logger.warning(
                    "env-assembly: %s line %d: PATH= is supervisor-owned "
                    "and IGNORED (value never logged)",
                    path,
                    lineno,
                )
                continue
            value = strip_value_house(value)
            result[key] = value
    return result


def assert_w6(built_names: Iterable[str], allow_union: Set[str] | frozenset[str]) -> None:
    """W6 self-assertion: ``built_names ⊆ allow_union`` else raise.

    Factored out so the tripwire itself is unit-testable with a synthetic
    offender (the assembly path can never produce one by construction).
    """
    offenders = sorted(set(built_names) - set(allow_union))
    if offenders:
        raise SatellitesEnvAssemblyError(
            "W6 self-assertion failed: built env contains names outside "
            "env_allow ∪ env_unit_owned: " + ", ".join(offenders)
        )


def assemble_child_env(
    install_dir: str,
    manifest: SatelliteManifest,
    deployment_name: str,
) -> Dict[str, str]:
    """Build the child (satellite) environment dict for one deployment row.

    Returns a NEW dict; never mutates ``os.environ``.

    Steps:
      1. Resolve the deployment row (unknown ⇒ ``ManifestError``).
      2. ambient (allow-listed, non-empty) as the base for allow-listed names.
      3. house ``.env`` load overrides allow-listed names (last-wins; empty ==
         absent).
      4. unit-owned names are ROW-ONLY (M3): every ambient/.env value for a
         unit-owned name is DROPPED, then the row's ``unit_owned`` values are
         applied. A REQUIRED unit-owned name
         (:data:`manifest.REQUIRED_UNIT_OWNED`) missing or empty in the row
         is a loud ``SatellitesEnvAssemblyError`` — never a silent ambient
         pick. ``MALLOC_ARENA_MAX`` is not required (default-only, step 5).
      5. ``MALLOC_ARENA_MAX`` default-only ("2" if still absent).
      6. drop empties; keep only ``env_allow ∪ env_unit_owned_names``.
      7. W6 self-assertion on the built set.
    """
    dep = M.resolve_deployment(manifest, deployment_name)

    env_allow = set(manifest.env_allow)
    unit_owned_names = set(manifest.env_unit_owned_names)
    allow_union = env_allow | unit_owned_names

    merged: Dict[str, str] = {}

    # 2. ambient fallback for allow-listed names (non-empty).
    for name in manifest.env_allow:
        v = os.environ.get(name, "")
        if v != "":
            merged[name] = v

    # 3. house .env overrides allow-listed names (last-wins; empty == absent).
    dotenv = load_env_file_house(os.path.join(install_dir, ".env"))
    for key, val in dotenv.items():
        if key not in env_allow:
            continue
        if val == "":
            merged.pop(key, None)
        else:
            merged[key] = val

    # 4. unit-owned names are ROW-ONLY (M3): drop every ambient/.env value
    #    for a unit-owned name first — no unit-owned name ever falls back to
    #    the environment, even when the row does not carry it — then take the
    #    row's values. A REQUIRED unit-owned name missing or empty in the row
    #    is a LOUD refusal: a silent ambient pick is exactly the retarget
    #    vector this contract closes. MALLOC_ARENA_MAX is not required — it
    #    falls through to the step-5 default-only "2".
    for name in manifest.env_unit_owned_names:
        merged.pop(name, None)
    for name in manifest.env_unit_owned_names:
        val = dep.unit_owned.get(name)
        if val:
            merged[name] = val
        elif name in REQUIRED_UNIT_OWNED:
            raise SatellitesEnvAssemblyError(
                f"unit-owned name {name!r} is missing or empty in the "
                f"{dep.name!r} manifest row — refusing: unit-owned values "
                "come from the manifest row ONLY, never from the ambient "
                "environment"
            )

    # 5. MALLOC_ARENA_MAX default-only.
    if merged.get("MALLOC_ARENA_MAX", "") == "":
        merged["MALLOC_ARENA_MAX"] = "2"

    # 6. keep only the W6 union, drop empties.
    child_env: Dict[str, str] = {}
    for key, val in merged.items():
        if key in allow_union and val != "":
            child_env[key] = val

    # 7. W6 self-assertion.
    assert_w6(child_env.keys(), allow_union)

    return child_env
