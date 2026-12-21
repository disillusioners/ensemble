"""Parity pin: the shell's bind-host MIRROR vs the daemon satellite manifest.

The promote hand-back check (``satellite_handback_check``) lives in SHELL
(``scripts/upgrade/lib.sh``) and must never import the daemon module at
runtime — the daemon package is not importable from the executor's context and
the staged release payload carries only the scripts. The shell therefore
carries a MIRROR of the satellite manifest's per-deployment bind hosts
(``daemon/satellites/manifest.py``).

A drift between the mirror and the manifest would silently probe the WRONG
address: the livez probe would either never go green (a stale satellite looks
down) or — worse — green against something bound elsewhere. This pin is the
parity guard:

* the mirror table is PARSED OUT OF THE SHELL SOURCE (``lib.sh`` is NEVER
  sourced or executed here — a pure-python read of the file),
* the manifest module is LOADED FROM THE SAME TREE (the worktree this test
  file lives in), so the pin can never compare two different trees,
* every production-manifest deployment row (``live`` / ``demo`` / ``dev``)
  must carry the SAME bind host in the mirror,
* the mirror must carry NO deployment the production manifest does not define
  (the fenced-rig row is deliberately NOT mirrored: it is a test fixture, never
  a promote target),
* the live default stays ``192.168.1.151``,
* the shell stays INDEPENDENT of the daemon module (the mirror function never
  sources or imports it — the pin IS the parity guard, not a runtime import).
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path
from typing import Dict, List, Tuple

REPO_ROOT = Path(__file__).resolve().parents[3]
LIB_SH = REPO_ROOT / "scripts" / "upgrade" / "lib.sh"
MANIFEST_PY = REPO_ROOT / "daemon" / "satellites" / "manifest.py"

#: The shell function that carries the mirrored table.
MIRROR_FN = "_satellite_handback_manifest_bind_host"

#: One mirrored row: ``live|demo) printf '192.168.1.151\n'; return 0 ;;``
_ROW_RE = re.compile(r"^\s*(?P<names>[A-Za-z0-9_|]+)\)\s+printf\s+'(?P<host>[^']*)'")


def _load_manifest_module():
    """Load ``daemon/satellites/manifest.py`` FROM THIS TREE (by path).

    Loading by path (instead of ``from daemon.satellites import manifest``)
    pins the pin to the tree the test file lives in — a stray
    ``PYTHONPATH`` can never make it compare against another checkout — and it
    never imports the ``daemon`` package (the module is stdlib-only).
    """
    assert MANIFEST_PY.is_file(), f"manifest module missing: {MANIFEST_PY}"
    spec = importlib.util.spec_from_file_location(
        "_ens_satellites_manifest_parity", MANIFEST_PY
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    # the loaded module IS this tree's module (never another checkout's)
    assert Path(module.__file__).resolve() == MANIFEST_PY.resolve()
    return module


def _lib_text() -> str:
    assert LIB_SH.is_file(), f"lib.sh missing: {LIB_SH}"
    return LIB_SH.read_text(encoding="utf-8")


def _mirror_body(lib_text: str) -> List[str]:
    """The body lines of the mirror function (lib.sh is never sourced)."""
    lines = lib_text.splitlines()
    start = None
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith(MIRROR_FN + "()") and stripped.endswith("{"):
            start = i
            break
    assert start is not None, f"{MIRROR_FN} not found in {LIB_SH}"
    body: List[str] = []
    for line in lines[start + 1:]:
        if line.strip() == "}":
            return body
        body.append(line)
    raise AssertionError(f"{MIRROR_FN} body is not terminated in {LIB_SH}")


def _mirror_table(lib_text: str) -> Dict[str, str]:
    """The mirrored ``deployment -> bind host`` table, parsed from the shell."""
    table: Dict[str, str] = {}
    for line in _mirror_body(lib_text):
        m = _ROW_RE.match(line)
        if not m:
            continue
        host = m.group("host")
        if host.endswith("\\n"):   # the literal '\n' inside printf '…\n'
            host = host[:-2]
        for name in m.group("names").split("|"):
            assert name, f"empty deployment name in the mirror row: {line!r}"
            table[name] = host
    return table


# ── the pins ──────────────────────────────────────────────────────────────
def test_mirror_table_is_actually_parsed():
    """The parser found the table (a silently empty parse must NOT pass)."""
    table = _mirror_table(_lib_text())
    assert table, "the shell mirror table parsed EMPTY — the parser drifted"
    assert "live" in table and "demo" in table and "dev" in table, (
        f"the shell mirror table lost a deployment row: {sorted(table)}"
    )
    for name, host in table.items():
        assert host and not any(c.isspace() for c in host), (
            f"the mirrored host for {name!r} is not a bare host: {host!r}"
        )


def test_mirror_matches_every_manifest_deployment():
    """Every production-manifest deployment row has the SAME host in the shell."""
    M = _load_manifest_module()
    table = _mirror_table(_lib_text())
    manifest = M.load_manifest()
    assert manifest.deployments, "the production manifest carries no deployment row"
    for name, row in manifest.deployments.items():
        assert name in table, (
            f"the shell mirror has NO row for the manifest deployment {name!r} "
            f"(mirror: {sorted(table)})"
        )
        assert table[name] == row.bind_host, (
            f"PARITY DRIFT for deployment {name!r}: the shell mirror says "
            f"{table[name]!r}, daemon/satellites/manifest.py says {row.bind_host!r}"
        )


def test_mirror_carries_no_unknown_deployment():
    """The mirror names NO deployment the production manifest does not define."""
    M = _load_manifest_module()
    table = _mirror_table(_lib_text())
    known = set(M.load_manifest().deployments)
    for name in table:
        assert name in known, (
            f"the shell mirror carries the unknown deployment {name!r} "
            f"(the manifest defines: {sorted(known)})"
        )
    # the fenced-rig row is a TEST fixture, never a promote target ⇒ never mirrored
    assert M.FENCED_DEPLOYMENT_NAME not in table


def test_live_default_is_the_pinned_address():
    """The live default stays 192.168.1.151 (the LIVE_BIND_HOST constant)."""
    M = _load_manifest_module()
    table = _mirror_table(_lib_text())
    assert M.LIVE_BIND_HOST == "192.168.1.151"
    assert table["live"] == M.LIVE_BIND_HOST
    assert table["demo"] == M.load_manifest().deployments["demo"].bind_host


def test_mirror_has_no_fabricated_default():
    """No catch-all arm: an unknown env resolves to NOTHING (never a guess)."""
    for line in _mirror_body(_lib_text()):
        stripped = line.strip()
        assert not stripped.startswith("*)"), (
            f"the shell mirror fabricates a default host for unknown envs: {line!r}"
        )
    assert "return 1" in "\n".join(_mirror_body(_lib_text()))


def test_shell_stays_independent_of_the_daemon_module():
    """The shell never imports/sources the daemon module (the pin IS the guard)."""
    body = "\n".join(_mirror_body(_lib_text()))
    for token in ("manifest.py", "daemon/", "python", "source ", "import "):
        assert token not in body, (
            f"the shell mirror function must stay independent of the daemon "
            f"module — found {token!r} in its body"
        )
