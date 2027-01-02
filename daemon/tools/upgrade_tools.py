"""System Upgrade tools — release/upgrade observability + actor tools (P2.2).

Category ``system_upgrade`` per the self-restart/upgrade Phase-2 design
(``.agents/shared/planning/self-restart-upgrade-phase2/tool-api-design.md``).

* ``release_info``  — §2.3: releases / current / journal / changelog views
  (read-only, Dispatch A).
* ``upgrade_status`` — §2.4: run-scoped pipeline poller (journal + lock
  tail; run_id correlation via the lock dir + the Dispatch-B pending_op /
  in_flight.run_id records).
* ``system_restart`` — agent-restart: arm → return → poll. LIVE is
  PROVENANCE-GATED (genuine-user turn, direct or inherited — NO nonce;
  the upgrade 3-factor ceremony stays untouched and disjoint) with
  live-only anti-flap rails (cooldown / min-uptime / sliding budget);
  demo/dev/sandbox free (journaled + lock-protected). ``dry_run`` on any
  env returns the full read-only verdict, zero mutation.
* ``system_upgrade`` — §2.1 + §4: dry_run-default-true preflight (live:
  issues the action-binding nonce) / armed promote via daemonized
  ``promote.sh``. LIVE armed = 3-factor gate (param + user-origin marker
  + nonce content match) BEFORE any live action.

Read pair discipline (hard constraint, live-safe — unchanged from
Dispatch A): the read tools perform NO mutations of any kind. The ACTOR
tools mutate EXCLUSIVELY through the P2.1 pipeline surfaces: journal
writes go through ``upgrade_journal`` (atomic temp+rename, ADR-034
splice-discipline preserved), execution goes through daemonized
``restart.sh`` / ``promote.sh`` (SINGLE-TERM stop contract — NEVER a raw
kill), serialization through the ``rollback.lock.d`` mkdir protocol.

Journal discipline (ADR-034): ``upgrade_journal`` never writes or
splices ``releases/state.json`` textually — the document round-trips
structurally (json.loads → dict → json.dumps), preserving lib.sh's ≥2
occurrence escape tolerance for field divergence by construction.

Self-match rule (§3.2, reviewer ruling 2026-08-22): ``target_env`` must
equal the daemon's own env. The self-env is resolved by
``_self_env_marker()`` which honors the staged
``ENSEMBLE_SELF_ENV=dev|demo|live|sandbox`` marker (D-FA2.3) as the
highest-priority signal and AUTO-DERIVES the env from launch evidence
when the marker is absent (D-FA2.3 supersession, 2026-09-22 user
directive — multi-signal: frozen-binary + releases/ for sandbox;
install-dir + POSTGRES_DB cross-check for live/demo; dev-shape
POSTGRES_DB for dev). An explicit
``ENSEMBLE_SELF_ENV=0|false|no|off`` preserves today's fail-closed
``unresolved`` behavior verbatim for operators who want the strict
old contract.

Cross-env reads AND actions are refused structurally with
``env-self-match``; a dev/demo/sandbox daemon can NEVER address live,
whatever parameters the LLM passes. Auto-derived envs apply the same
gates (env-self-match, live 3-factor, live restart refusal). When the
self-env is unresolved (no marker, no opt-out, no auto-derive signal)
read tools STILL answer (fail-open for reads only); ACTOR tools refuse
``env-marker-absent`` fail-closed (S-31).

L8 (tidier, P2.3 final batch): this module is deliberately large — the
module split (reads / actor tools / gate) is fenced to the post-P2.3
refactor pass (decisions.md "P2.3 Gate Rulings & Fences" item 2); do not
grow it further without pulling that fence.
"""

# Size rationale (~4383 lines MEASURED 2026-11-11 — M13 re-baseline; was
# ~4160 at the 2026-10-30 refresh, ~3931 before it): the phase-6
# scripts-dir provenance guard (arm-time floor/stamp ancestry,
# the W-1/W-2/W-3 verdict branches, the M5 `ScriptsProvenanceVerdict`
# Literal and the M7 delegating per-run-log resolver), appended at the END
# with a load-bearing POSITION constraint (the guard must precede
# `consume_pending_action`; see the phase-6 block). The upgrade tool
# surface — the read pair
# (release_info / upgrade_status incl. the §6.3 restart-audit ledger),
# the actor pair (system_restart / system_upgrade), the upgrade 3-factor
# gate, and the agent-restart block (restart-provenance reader + rails +
# dry-run verdict formatter + override capture, L1257–1620 region).
# The L8 fence (module split fenced to the post-P2.3 refactor pass —
# decisions.md "P2.3 Gate Rulings & Fences" item 2) stands. The INTENDED
# extraction seam for a future split is the agent-restart block: it is
# self-contained (helpers prefixed `_restart_`/`_capture_`/
# `_render_`/`_format_restart_`, no shared mutable module state) and
# would lift to e.g. `daemon/tools/restart_tools.py` behind the same
# category registration. Do NOT split ad hoc.

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import shutil
import socket
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal


from ._schema_registry import tool
from ._tool_registry import register_tool_category
from . import upgrade_journal as uj
from . import upgrade_db_preflight as udp
from .upgrade_journal import (
    JournalTorn,
    PENDING_WAKE_GRACE_S,
    PendingAction,
    PendingOp,
    PendingWake,
    iso_plus,
    mint_nonce,
    mint_run_id,
    nonce_grouped,
    user_origin_sources_display,
    lock_acquire as journal_lock_acquire,
    lock_release as journal_lock_release,
    lock_run_id as journal_lock_run_id,
    now_iso,
    parse_iso_utc,
    spawn_executor,  # noqa: F401  # test patch seam (no_spawn)
)

if TYPE_CHECKING:
    from daemon.manager import InstanceManager

logger = logging.getLogger(__name__)

CATEGORY_NAME = "System Upgrade"
CATEGORY_DOC = """\
Visibility + conversational control of the staged release/upgrade
pipeline (P2.1 pipeline, P2.2 tool surface).

- `release_info` — current release, staged releases + manifests, journal
  state (in-flight txn, rollback cap/cooldown, quarantine), pipeline lock,
  launcher state, and the daemon's own /livez + /readyz probes.
- `upgrade_status` — poll a pipeline run by run_id: in-flight phase,
  journal history tail, terminal outcome (committed / rolled-back /
  halted).
- `system_restart` — schedule an intentional restart (arm → return → poll; SINGLE-TERM stop + supervision-aware hand-back, never a raw kill). LIVE is provenance-gated (genuine-user turn — direct or inherited; no nonce) with live-only anti-flap rails; demo/dev/sandbox free.
- `system_upgrade` — arm the promote pipeline (dry_run defaults TRUE;
  live requires the 3-factor confirmation: user_confirmed + user-origin
  turn + nonce echoed by the user).

All four tools target ONLY the running daemon's own environment
(``target_env`` must equal the resolved self-env — explicit
``ENSEMBLE_SELF_ENV`` marker when staged, otherwise auto-derived from
launch evidence; cross-env calls are refused). An explicit
``ENSEMBLE_SELF_ENV=0|false|no|off`` preserves today's fail-closed
``unresolved`` behavior for operators who want the strict-marker
contract. Reads never mutate; actor tools mutate only through the
journal (atomic writes) and the daemonized pipeline scripts.
"""

# ─── P2.2 REGISTRATION CHECKLIST (T2 — re-verify on every tool change) ───────
# Source: tool-api-design.md §3.3/§8, adapted to the Dispatch-A read pair.
# Later dispatches adding system_restart / system_upgrade MUST re-run every
# step below (steps marked [B] belong to the actor-tool dispatch).
#
#  1. daemon/tools/upgrade_tools.py — factory create_upgrade_tools() builds
#     every @tool inside the closure; each tool carries
#     @register_tool_category("system_upgrade") ABOVE @tool.            [DONE A]
#  2. daemon/tools/_tool_registry.py CATEGORY_MODULES entry:
#     "system_upgrade": "daemon.tools.upgrade_tools".                  [DONE A]
#  3. daemon/tools/_tool_registry.py DYNAMIC_TOOL_NAMES += the tool
#     names (factory-created, not import-time registered).             [DONE A+B]
#  4. daemon/tools/_tool_registry.py KNOWN_TOOL_NAMES — REGENERATE via:
#     uv run python -c "from daemon.tools._tool_registry import
#     discover_source_only_tool_names; print(sorted(discover_source_only_tool_names()))"
#     and paste; drift test tests/unit/tools/test_frozen_tool_name_discovery.py
#     ::test_known_tool_names_matches_source_exactly_no_drift must pass. [DONE A]
#  5. daemon/tools/instance.py create_instance_tools() — the CRITICAL
#     list-append (decorator-only = silently invisible):
#     tools.extend(create_upgrade_tools(...)).                          [DONE A]
#  6. tools.allow expansion — instance.py resolve_tool_filter expands the
#     category name to its tool set; no code change needed per category. [DONE A]
#  7. PRIVILEGED_TOOL_CATEGORIES (R-SR16 / §3.5): _tool_registry.py
#     frozenset {"system_upgrade"} consumed by instance.py's empty-allow
#     branch + default-allow paths — the category is opt-in-only; agents
#     reach it ONLY via an explicit tools.allow entry.                  [DONE A]
#  8. agents/ari/meta.json tools.allow += "system_upgrade" + Ari prompt
#     fragment (confirmation protocol) in tools_note.md.               [DONE B]
#  9. Actor tools system_restart / system_upgrade bodies + write-side
#     journal helpers (daemon/tools/upgrade_journal.py) + daemonized
#     executor + nonce / user-origin classification gate + post-turn trigger. [DONE B]
# 10. Docs: CATEGORY_DOC above; docs/ has no per-tool catalog to update
#     (tool_help reads _full_doc_).                                     [DONE A]
# ───────────────────────────────────────


VALID_ENVS: tuple[str, ...] = ("dev", "demo", "live", "sandbox")

# Env DB-name table mirroring scripts/upgrade/lib.sh resolve_env (display
# parity with status.sh "resolved env:" line). Install dirs are
# intentionally NOT table-driven: dev has NO staged install dir, sandbox
# derives it from the frozen binary location, demo/live resolve via
# _resolve_install_dir — the dir display always uses that resolver's
# answer, never a table guess. The probe port likewise comes from the
# daemon's OWN serving port (manager config), never a table entry.
_ENV_DB: dict[str, str] = {
    "dev": "ensemble_dev",
    "demo": "ensemble_demo",
    "live": "ensemble_prod",
    "sandbox": "ensemble_sandbox",
}

# Rollback window constants (display parity — authoritative values live in
# scripts/upgrade/lib.sh: ROLLBACK_CAP_24H / COOLDOWN_S).
ROLLBACK_CAP_24H = 12

# Protocol artifacts under releases/ that are NOT releases (status.sh
# labels them separately; they must never read as releases).
_PROTOCOL_ARTIFACTS: tuple[tuple[str, str], ...] = (
    ("rollback.lock.d", "pipeline lock, not a release"),
    ("rollback.lock.d.stale.", "stale-broken pipeline lock, not a release"),
    (".staging.", "stage temp assembly, not a release"),
)

_UPGRADE_LOG_REL = Path("data/upgrade.log")
_UPGRADE_LOG_TAIL_CHARS = 256 * 1024  # bounded tail read: last 256KB max
_UPGRADE_LOG_TAIL_LINES = 50
_PROBE_TIMEOUT_S = 3.0
# The OUTER bound of the same probe: ``_probe_self`` wraps the blocking
# fetch in ``asyncio.wait_for(..., timeout=_PROBE_OUTER_TIMEOUT_S)`` — a 1.0s
# grace for the thread hand-off, because ``asyncio.to_thread`` is NOT
# cancellable (the thread outlives the wait). So the self-probe has TWO
# timeout paths with DIFFERENT bounds: the SOCKET path inside
# ``_http_probe_outcome`` (the fetch's own timeout, 3.0s) and the OUTER
# wait_for path (4.0s). A rendered number must name the bound that ACTUALLY
# expired on the path that produced the outcome (v0.33.9 item 3, MINOR fix
# 1) — "did not answer in 3.0s" after waiting 4.0s is a lie in a
# truthfulness cut. The shell sibling's budget (curl --max-time 5) is a
# THIRD, distinct budget and stays out of this file.
_PROBE_OUTER_TIMEOUT_S = _PROBE_TIMEOUT_S + 1.0


# Opt-out vocabulary for ``ENSEMBLE_SELF_ENV`` (matches
# ``daemon.config._PROACTIVE_FALSE_BOOLS`` — same permissive bool parser the
# repo already uses for kill-switch style env knobs like
# ``ENSEMBLE_EMPTY_RESPONSE_GUARD``; reusing the vocabulary keeps the operator
# UX consistent across switches). Lower-cased + whitespace-trimmed at the
# compare site.
_OPT_OUT_FALSES: frozenset[str] = frozenset({"0", "false", "no", "off"})

# D-FA2.3 supersession note (2026-09-22, user directive):
#   D-FA2.3 mandated the ENSEMBLE_SELF_ENV marker as the SOLE source for self-
#   env resolution — staged into INSTALL_DIR/.env, exported by launcher.sh,
#   read by the tool layer. The original ruling rejected PORT-derivation as a
#   fallback because single-signal port derivation re-introduced the
#   7979↔9797 one-digit-typo class the gate exists to prevent. The new design
#   keeps the explicit marker as the HIGHEST-PRIORITY signal (stage.sh
#   continues staging it; the marker is still consumed first) and ADDS a
#   multi-signal auto-derivation path for the marker-absent case. The auto-
#   derive path is intentionally multi-signal — it requires an install-dir
#   topology match PLUS a POSTGRES_DB cross-check (live/demo) OR a frozen-
#   binary + releases/ evidence (sandbox) — so the single-signal failure mode
#   that D-FA2.3 closed cannot recur. An explicit opt-out (``ENSEMBLE_SELF_ENV
#   =0|false|no|off``) preserves today's fail-closed ``unresolved`` behavior
#   verbatim for operators who want the old strict-marker contract.


def _read_marker_value() -> str | None:
    """Raw marker string (trimmed) or None when unset/empty.

    Splits the empty/missing case from the value-presence case so the opt-out
    detector can distinguish ``ENSEMBLE_SELF_ENV=false`` (explicit) from
    ``ENSEMBLE_SELF_ENV`` absent (no signal at all).
    """
    raw = os.environ.get("ENSEMBLE_SELF_ENV")
    if raw is None:
        return None
    stripped = raw.strip()
    return stripped or None


def _explicit_marker() -> str | None:
    """Validate the staged marker. Returns the validated enum value, or None
    when the marker is unset, empty, or a non-enum value.

    The marker ``ENSEMBLE_SELF_ENV=dev|demo|live|sandbox`` is staged into
    ``INSTALL_DIR/.env`` by ``scripts/upgrade/stage.sh`` and exported into
    the daemon process by ``launcher.sh`` ``load_env_file`` (exports win
    over the frozen binary's own .env load). Reading the exported variable
    IS reading the staged marker.

    A non-empty value that is NOT a recognized env name (case/unicode/punct
    spoofed — the marker is a non-normalizing exact enum match) is treated
    as unresolved; an explicit opt-out value (``0|false|no|off``) returns
    None and is detected as an opt-out by :func:`_is_opt_out_marker`.
    """
    raw = _read_marker_value()
    if raw is None:
        return None
    if raw in VALID_ENVS:
        return raw
    # Non-empty but unrecognized — unresolved (spoofed / typoed).
    return None


def _is_opt_out_marker() -> bool:
    """Did the operator set ``ENSEMBLE_SELF_ENV`` to an explicit false value?

    Recognized opt-out spellings (case-insensitive, whitespace-trimmed):
    ``"0"``/``"false"``/``"no"``/``"off"`` — mirrors the repo's
    ``_PROACTIVE_FALSE_BOOLS`` vocabulary (``daemon.config``). Empty /
    missing is NOT an opt-out (no signal at all → fall through to auto-
    derive); an unrecognized enum value is also NOT an opt-out (treated as
    garbage / ignored-garbage by ``_self_env_source``).
    """
    raw = _read_marker_value()
    return raw is not None and raw.lower() in _OPT_OUT_FALSES


def _is_garbage_marker() -> bool:
    """Is the marker set to a value that is neither a valid enum NOR an
    explicit opt-out?

    True when ``_read_marker_value()`` returns a non-None string that fails
    both ``_explicit_marker()`` (not in VALID_ENVS) AND
    ``_is_opt_out_marker()`` (not in ``_OPT_OUT_FALSES``). Examples:
    ``"prod"``, ``"flase"`` (typo), ``"Live"`` / ``"LIVE"`` (wrong case —
    the explicit enum match is non-normalizing), ``"production"``,
    ``"demo;live"`` (punct-spoof), unicode look-alikes.

    The garbage case is NOT a refusal signal at the resolver level — the
    resolver falls through to auto-derivation exactly like the marker-
    absent case. What it DOES change: the marker-line and the
    ``env-marker-absent`` refusal text surface the situation
    factually (the operator DID set a value; it was ignored) rather
    than silently printing "ABSENT". A WARNING is logged on each tool
    invocation that classifies the marker so the operator notices
    the typo in their daemon log.
    """
    raw = _read_marker_value()
    if raw is None:
        return False
    if raw in VALID_ENVS:
        return False
    if raw.lower() in _OPT_OUT_FALSES:
        return False
    return True


def _read_env_value(env_file: Path, key: str) -> str | None:
    """Read a single ``KEY=value`` line from a shell-style env file.

    Mirrors the parsing shape of ``launcher.sh`` ``load_env_file`` —
    strips an optional ``export `` prefix, trims whitespace, and strips one
    layer of matching surrounding quotes. Used to cross-check POSTGRES_DB in
    the install-dir .env (auto-derive evidence). Returns None on a missing
    file, an absent key, or a malformed line — never raises (a corrupt .env
    must not crash the resolver).
    """
    try:
        if not env_file.is_file():
            return None
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[len("export "):].lstrip()
            if "=" not in line:
                continue
            k, _, v = line.partition("=")
            if k.strip() != key:
                continue
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
                v = v[1:-1]
            return v
    except OSError:
        return None
    return None


# 2026-10-12: install dir deleted twice by agent-authored test code; immediate
# cause (test-script defect) fixed same day by user; this change is part of
# the Layer 1 ownership-separation backstop.
#
# Canonical install dir names (live/demo). Used by the HOME-shape-tolerant
# root resolution below so both Layer-1 shapes resolve identically:
#   legacy      — user ``nea``, HOME=/home/nea → roots are
#                 HOME/<name> (e.g. /home/nea/agents-ensemble);
#   post-Layer-1 — dedicated service user (e.g. ``ensemble``) whose systemd
#                 unit carries ``Environment=HOME=<install dir>`` → the root
#                 IS ``HOME`` itself (nesting HOME/<name> would be WRONG).
_LIVE_INSTALL_DIR_NAMES: tuple[str, ...] = ("agents-ensemble", "agents-ensemble-demo")


# 2026-10-12: install dir deleted twice by agent-authored test code; immediate
# cause (test-script defect) fixed same day by user; this change is part of
# the Layer 1 ownership-separation backstop.
def _normalized_home() -> Path:
    """``Path.home()`` with an EXPLICIT trailing-slash strip (S1).

    Mirrors the shell side's ``home="${HOME%/}"`` (lib.sh
    ``_install_dir_candidates``) so the Python and bash resolvers are
    auditable against each other line-by-line. pathlib already collapses
    trailing slashes at construction time (``Path("/home/x/")`` IS
    ``Path("/home/x")``), so this is a contract pin, NOT a behavior
    change. The degenerate ``HOME=/`` keeps the absolute root — stripping
    the only slash would produce a RELATIVE empty path, which would
    silently change every downstream join.
    """
    home = Path.home()
    stripped = str(home).rstrip("/")
    return Path(stripped) if stripped else home


def _install_root_candidates(install_name: str) -> list[Path]:
    """Candidate install roots for ``install_name`` under the CURRENT HOME.

    Layer-1 ownership-separation tolerant: the resolution must behave
    correctly whether HOME is the operator's home (legacy shape →
    ``HOME/<name>``) or the install dir itself (post-Layer-1 service user →
    ``HOME``). Ordered most-preferred-first:

    1. ``HOME`` itself, when ``HOME``'s basename IS the install name
       (post-Layer-1 shape);
    2. ``HOME / install_name`` (legacy shape — the historical resolution);
    3. the sibling ``<HOME.parent> / install_name``, when HOME is itself a
       canonical install dir of the OTHER name (e.g. the post-flip live
       daemon resolving the demo install that still lives next door).

    Pure function of ``Path.home()`` — tests redirect it with a fake HOME;
    never construct fixtures at real live-resolved paths.
    """
    home = _normalized_home()
    candidates: list[Path] = []
    if home.name == install_name:
        candidates.append(home)
    candidates.append(home / install_name)
    if home.name in _LIVE_INSTALL_DIR_NAMES and home.name != install_name:
        candidates.append(home.parent / install_name)
    return candidates


def _canonical_install_root(install_name: str) -> Path:
    """Resolve the canonical install root for ``install_name``.

    Picks the first candidate from :func:`_install_root_candidates` that
    actually looks like an install root (``.env`` file or ``releases/``
    dir present); falls back to the first candidate (the shape implied by
    HOME) when none verifies — preserving the historical behavior of
    returning the legacy path when nothing exists (read tools then answer
    honestly via the journal's absent/no-install-dir statuses).
    """
    candidates = _install_root_candidates(install_name)
    for cand in candidates:
        if (cand / ".env").is_file() or (cand / "releases").is_dir():
            return cand
    return candidates[0]


def _auto_derive_env() -> str | None:
    """Auto-derive the daemon's own env from launch evidence (multi-signal).

    Called only when the explicit marker is absent AND the operator did
    NOT opt out via a false-value marker. Returns the derived env
    (``dev``/``demo``/``live``/``sandbox``) or None when no signal
    resolves (the resolver preserves today's fail-closed ``unresolved``
    behavior for that case).

    Hierarchy (strongest first; D-FA2.3 supersession note at module top
    explains why this is intentionally multi-signal):

    1. **Frozen-binary topology → ``sandbox``.** Running as a PyInstaller
       bundle, the binary lives at
       ``<INSTALL_DIR>/releases/<ver>/ensemble-prod`` (stage.sh:5-17 —
       the canonical staged-binary layout), so the install dir is
       ``binary.parent.parent.parent`` (TWO ``.parent``s up from the
       binary: ``<ver>`` → ``releases`` → ``INSTALL_DIR``). If that
       install dir has a ``releases/`` subdirectory AND is NOT one of
       the canonical HOME installs (live ``~/agents-ensemble`` / demo
       ``~/agents-ensemble-demo`` — under BOTH Layer-1 HOME shapes, see
       :func:`_install_root_candidates`), resolve ``sandbox``. The frozen-
       binary + releases/ pair is the single strongest sandbox signal
       because a sandbox daemon has no other reliable evidence (the
       staged payload carries no ``INSTALL_DIR`` env, the only
       canonical handle is the binary path).

    2. **Install-dir topology + DB cross-check → ``live``/``demo``.**
       A canonical install dir (``~/agents-ensemble`` or
       ``~/agents-ensemble-demo``) MUST have its ``.env`` file present AND
       its ``POSTGRES_DB`` entry (read from the .env OR inherited from the
       daemon's own ``$POSTGRES_DB``) MUST match the env's expected DB
       name (``ensemble_prod`` for live, ``ensemble_demo`` for demo). The
       DB cross-check is the reason a leftover .env from a prior install
       cannot falsely label a dev checkout as live (the original D-FA2.3
       single-signal failure mode). W1 (review round 2): under the
       POST-LAYER-1 HOME shape (HOME itself is a canonical install dir),
       the daemon's OWN ``$POSTGRES_DB`` is evaluated against BOTH
       expected DBs BEFORE any ``.env`` file read — a co-located sibling
       install's ``.env`` can never relabel a flipped daemon.

    3. **Dev-shape POSTGRES_DB → ``dev``.** When no install-dir topology
       resolves AND the daemon's own ``$POSTGRES_DB`` (or a
       ``$ENSEMBLE_DB`` fallback) is ``ensemble_dev``, resolve ``dev``.
       Repository checkouts (``uv run python -m daemon.main`` etc.) set
       ``POSTGRES_DB=ensemble_dev`` for the local docker-compose DB.

    Returns None when no signal resolves (today's ``env-marker-absent``
    refusal path is preserved for that case).
    """
    # 1. Frozen-binary topology → sandbox.
    #   Stage.sh stages the binary at
    #   ``<INSTALL_DIR>/releases/<ver>/ensemble-prod`` (stage.sh:5-17), so
    #   the install dir is TWO `.parent`s up from the binary. The pair
    #   ``frozen-binary + releases/`` is the strongest sandbox signal:
    #   the staged payload carries no ``INSTALL_DIR`` env, so the binary
    #   path is the only canonical handle.
    if getattr(sys, "frozen", False):
        try:
            exe = Path(sys.executable).resolve()
        except OSError:
            exe = None
        if exe is not None:
            install_dir = exe.parent.parent.parent
            if (install_dir / "releases").is_dir():
                canonical_roots: set[Path] = set()
                for _name in _LIVE_INSTALL_DIR_NAMES:
                    canonical_roots.update(_install_root_candidates(_name))
                if install_dir not in canonical_roots:
                    return "sandbox"

    # 2. Install-dir topology + DB cross-check → live / demo.
    db_hint = (os.environ.get("POSTGRES_DB") or "").strip().lower()

    # W1 (review round 2, 2026-10-12): under the post-Layer-1 HOME shape the
    # daemon's OWN ``$POSTGRES_DB`` (db_hint) is the strongest self-signal —
    # evaluate it against BOTH expected DBs BEFORE any .env cross-check file
    # reads, so a co-located sibling install's .env can never relabel a
    # flipped daemon (a flipped-DEMO daemon with a live sibling previously
    # read the sibling's ensemble_prod .env first, derived ``live``, and
    # targeted the live tree; the pre-branch behavior for that topology was
    # fail-closed None). The gate is scoped to the flipped HOME shape so the
    # legacy hierarchy stays byte-identical on every pre-flip lane:
    # operator-HOME daemons keep the live→demo .env precedence (a pre-flip
    # demo daemon on a two-install host still derives live), and a db_hint
    # with NO install topology still fails closed to None.
    #
    # 2026-10-12: install dir deleted twice by agent-authored test code;
    # immediate cause (test-script defect) fixed same day by user; this
    # change is part of the Layer 1 ownership-separation backstop.
    home = _normalized_home()
    lanes = [
        ("agents-ensemble", "ensemble_prod", "live"),
        ("agents-ensemble-demo", "ensemble_demo", "demo"),
    ]
    if home.name in _LIVE_INSTALL_DIR_NAMES:
        if db_hint == "ensemble_prod":
            return "live"
        if db_hint == "ensemble_demo":
            return "demo"
        # db_hint empty/unrecognized → the .env cross-check below runs, but
        # with the HOME-anchored (own) install evaluated BEFORE any sibling
        # candidate — the same own-signals-first rule (stable sort keeps
        # the other lane's legacy order).
        lanes.sort(key=lambda lane: lane[0] != home.name)

    for install_name, expected_db, label in lanes:
        for cand in _install_root_candidates(install_name):
            env_file = cand / ".env"
            if env_file.is_file():
                env_db = (
                    _read_env_value(env_file, "POSTGRES_DB") or ""
                ).strip().lower()
                if env_db == expected_db or db_hint == expected_db:
                    return label

    # 3. Dev-shape POSTGRES_DB → dev.
    if db_hint == "ensemble_dev":
        return "dev"

    return None  # No signal → fail-closed preserved.


def _self_env_marker() -> str | None:
    """Resolve the daemon's own env (auto-resolution ACTIVE BY DEFAULT).

    Supersedes D-FA2.3 (2026-09-22, user directive). D-FA2.3 mandated the
    ``ENSEMBLE_SELF_ENV`` marker as the SOLE source; the new design makes
    the marker OPTIONAL with explicit opt-out, eliminating the marker
    requirement for installs that never had one (e.g. the LIVE daemon at
    port 9797, ~/agents-ensemble — pre-P2.1 install with no releases/ dir
    and no staged marker).

    Resolution order (highest priority first — the explicit marker still
    WINS when present; the change is that absence is no longer fatal):

    1. **Explicit marker wins.** A staged ``ENSEMBLE_SELF_ENV`` marker
       (``dev``/``demo``/``live``/``sandbox``) is read first via
       ``_explicit_marker``. When the value is a valid enum, it takes
       precedence over any auto-derived signal — operators retain the
       exact staging/launching control they had under D-FA2.3.

    2. **Explicit opt-out → today's fail-closed behavior preserved.**
       ``ENSEMBLE_SELF_ENV=0|false|no|off`` (case-insensitive, whitespace-
       trimmed — matches ``daemon.config._PROACTIVE_FALSE_BOOLS``) returns
       None. Actor tools then refuse ``env-marker-absent`` fail-closed;
       read tools accept only omitted target or ``target_env="dev"``. The
       operator who wants the strict old contract gets it verbatim.

    3. **Auto-derive.** When the marker is absent (and not opted-out),
       infer the env via :_auto_derive_env — a multi-signal hierarchy
       (frozen-binary + releases/ for sandbox; install-dir + POSTGRES_DB
       cross-check for live/demo; dev-shape POSTGRES_DB for dev). The
       original D-FA2.3 rejected single-signal PORT-derivation; the new
       design is intentionally multi-signal so that single-signal failure
       mode cannot recur.

    Returns the resolved env string, or None when unresolved (fail-closed
    preserved).
    """
    explicit = _explicit_marker()
    if explicit is not None:
        return explicit  # explicit marker wins (D-FA2.3 precedence preserved)
    if _is_opt_out_marker():
        return None  # opt-out → today's fail-closed 'unresolved' verbatim
    return _auto_derive_env()  # may be None → fail-closed preserved


def _self_env_source() -> str:
    """How ``_self_env_marker`` resolved the current self_env. One of:

    * ``"explicit"`` — staged ``ENSEMBLE_SELF_ENV=<dev|demo|live|sandbox>``
      won.
    * ``"opted-out"`` — operator set the marker to a false value; the
      resolver returned None (today's fail-closed contract).
    * ``"auto"`` — auto-derivation resolved the env (frozen-binary +
      releases/ for sandbox; install-dir + POSTGRES_DB cross-check for
      live/demo; dev-shape POSTGRES_DB for dev).
    * ``"auto-unresolved"`` — auto-derivation found no signal (the
      resolver returned None; today's fail-closed contract).
    * ``"ignored-garbage"`` — operator set the marker to a value that is
      neither a valid enum NOR an explicit opt-out (typo / wrong case /
      punct-spoof / unicode). The garbage value was silently discarded;
      the resolver fell through to auto-derivation. If auto-derivation
      resolved, ``_self_env_marker`` returns the resolved env (gates
      apply normally); if auto-derivation found no signal, the resolver
      returns None (fail-closed preserved). The marker-line and
      ``env-marker-absent`` refusal text surface the ignored-garbage
      state so the operator sees WHY the marker they set was not
      honored.

    Used by the marker-line display AND the ``env-marker-absent`` refusal
    text so operators can see WHICH path produced the resolution (and
    whether to expect a marker in ``INSTALL_DIR/.env``).

    The garbage path emits a WARNING log each call so the typo is
    visible in the daemon log (this is the only call site that
    classifies the marker).
    """
    raw = _read_marker_value()
    if raw is not None:
        # Marker is set (post-trim, non-empty). Check the explicit enum
        # first, then opt-out, then garbage.
        if raw in VALID_ENVS:
            return "explicit"
        if raw.lower() in _OPT_OUT_FALSES:
            return "opted-out"
        # Garbage: log once per resolution so the operator sees the
        # typo in their daemon log. repr() ensures any odd whitespace
        # / control chars are visible.
        logger.warning(
            "ENSEMBLE_SELF_ENV=%r is not a recognized value "
            "(valid: %s; opt-out: %s) — IGNORED, falling through to "
            "auto-derivation",
            raw,
            "|".join(VALID_ENVS),
            "|".join(sorted(_OPT_OUT_FALSES)),
        )
        return "ignored-garbage"
    # Marker absent / empty — auto-derive path.
    if _auto_derive_env() is not None:
        return "auto"
    return "auto-unresolved"


def _resolve_install_dir(self_env: str | None) -> Path | None:
    """Resolve the SELF env's install dir (topology mirrors lib.sh resolve_env).

    demo/live use the fixed topology table; sandbox derives from the frozen
    binary location. The staged payload places the binary at
    ``<INSTALL_DIR>/releases/<ver>/ensemble-prod`` (stage.sh:5-17 —
    ``releases/<ver>/ensemble-prod`` is the canonical staged-binary path),
    so the install dir is ``binary.parent.parent.parent`` (TWO `.parent`s
    up from the binary: `<ver>` → `releases` → install dir). Pre-fix the
    resolver used `.parent.parent` which resolved to
    ``<INSTALL_DIR>/releases`` and never matched — the test
    ``test_auto_derive_sandbox_via_frozen_binary`` (auto-derive batch,
    2026-09-22) caught it.

    dev / unresolved have no staged install dir at all. Returns ``None``
    when no staged install applies (read tools then answer honestly:
    "not in staged mode").
    """
    if self_env == "demo":
        # 2026-10-12: install dir deleted twice by agent-authored test code;
        # immediate cause (test-script defect) fixed same day by user; this
        # change is part of the Layer 1 ownership-separation backstop.
        return _canonical_install_root("agents-ensemble-demo")
    if self_env == "live":
        return _canonical_install_root("agents-ensemble")
    if self_env == "sandbox" and getattr(sys, "frozen", False):
        try:
            exe = Path(sys.executable).resolve()
        except OSError:
            return None
        candidate = exe.parent.parent.parent
        return candidate if (candidate / "releases").is_dir() else None
    return None


def _journal_read(install_dir: Path | None) -> tuple[dict[str, Any] | None, str]:
    """Torn-safe READ of ``<install_dir>/releases/state.json``.

    Returns ``(data, status)`` with status in ``{"ok", "absent", "torn",
    "no-install-dir", "unreadable"}``: ok → parsed dict; absent → no
    journal file yet; no-install-dir → no staged install resolves (data
    is None without touching the filesystem); unreadable → OSError on
    the read (logged); torn → empty file, unparseable JSON, or a
    non-object JSON value (treat as untrusted — pipeline mutations
    refuse; reads just report it). Semantics mirror lib.sh
    ``journal_read``. NEVER writes, NEVER splices, NEVER locks.
    """
    if install_dir is None:
        return None, "no-install-dir"
    jp = install_dir / "releases" / "state.json"
    try:
        if not jp.is_file():
            return None, "absent"
        raw = jp.read_text(encoding="utf-8")
    except OSError as exc:
        logger.warning("upgrade_tools: journal read failed at %s: %s", jp, exc)
        return None, "unreadable"
    if not raw.strip():
        return None, "torn"
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None, "torn"
    if not isinstance(data, dict):
        return None, "torn"
    return data, "ok"


@dataclass
class _ReleaseSummary:
    """One releases/ entry — release OR labelled protocol artifact."""

    name: str
    is_release: bool = True
    artifact_note: str = ""
    manifest: dict[str, Any] = field(default_factory=dict)
    manifest_error: str = ""
    quarantined: bool = False
    is_previous: bool = False


def _scan_releases(
    install_dir: Path | None, journal: dict[str, Any] | None
) -> list[_ReleaseSummary]:
    """Scan ``releases/`` and summarize manifests. Read-only.

    Classification mirrors status.sh: ``rollback.lock.d`` (+ stale-break
    leftovers) and ``.staging.*`` temp assemblies are protocol artifacts,
    labelled separately; everything else is a release summarized from its
    manifest.json (identity fields only — the P2.1 manifest has NO
    changelog text field, so none is invented).
    """
    if install_dir is None:
        return []
    rel_dir = install_dir / "releases"
    if not rel_dir.is_dir():
        return []

    quarantined: list[str] = []
    previous: str | None = None
    if isinstance(journal, dict):
        q = journal.get("quarantined")
        if isinstance(q, list):
            quarantined = [str(v) for v in q]
        prev = journal.get("previous")
        if isinstance(prev, str):
            previous = prev

    out: list[_ReleaseSummary] = []
    try:
        entries = sorted(p.name for p in rel_dir.iterdir() if p.is_dir())
    except OSError as exc:
        logger.warning("upgrade_tools: releases scan failed at %s: %s", rel_dir, exc)
        return []

    for name in entries:
        summary = _ReleaseSummary(name=name)
        matched_artifact = False
        for prefix_or_exact, note in _PROTOCOL_ARTIFACTS:
            if name == prefix_or_exact or (
                prefix_or_exact.endswith(".") and name.startswith(prefix_or_exact)
            ):
                summary.is_release = False
                summary.artifact_note = note
                matched_artifact = True
                break
        if matched_artifact:
            out.append(summary)
            continue

        summary.quarantined = name in quarantined
        summary.is_previous = previous is not None and name == previous
        mp = rel_dir / name / "manifest.json"
        try:
            if mp.is_file():
                loaded = json.loads(mp.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    summary.manifest = loaded
                else:
                    summary.manifest_error = "manifest is not a JSON object"
            else:
                summary.manifest_error = "manifest.json missing"
        except (OSError, json.JSONDecodeError) as exc:
            summary.manifest_error = f"manifest unreadable/torn: {exc}"
        out.append(summary)
    return out


def _format_release_line(summary: _ReleaseSummary) -> str:
    """One releases-inventory line — §2.3 example shape + status.sh fields."""
    if not summary.is_release:
        return f"  {summary.name}  [protocol artifact — {summary.artifact_note}]"
    m = summary.manifest
    parts: list[str] = [summary.name]
    staged = m.get("staged_at") if m else None
    if staged:
        parts.append(f"staged={staged}")
    rb = m.get("rollback_safe") if m else None
    parts.append(f"rollback_safe={'?' if rb is None else str(rb).lower()}")
    gen = m.get("known_schema_gen") if m else None
    if gen is not None:
        parts.append(f"known_schema_gen={gen}")
    bv = m.get("binary_version") if m else None
    if bv:
        parts.append(f"binary_version={bv}")
    if summary.is_previous:
        parts.append("previous (rollback target, pinned — not evictable)")
    if summary.quarantined:
        parts.append("[QUARANTINED]")
    if summary.manifest_error:
        parts.append(f"({summary.manifest_error})")
    return "  " + " ".join(parts)


def _in_flight_summary(journal: dict[str, Any] | None) -> str:
    """The journal line fragment for in_flight — 'none' or the txn fields."""
    if not isinstance(journal, dict):
        return "unknown (journal unreadable)"
    inf = journal.get("in_flight")
    if not isinstance(inf, dict):
        return "none"
    started = inf.get("started_at", "?")
    flipped = str(inf.get("flipped", "?")).lower()
    return (
        f"{inf.get('kind', '?')} target={inf.get('target', '?')} "
        f"started_at={started} flipped={flipped} owner_pid={inf.get('owner_pid', '?')}"
    )


def _rollback_window_summary(journal: dict[str, Any] | None) -> str:
    if not isinstance(journal, dict):
        return "rollbacks_24h=? cooldown=?"
    rwc = journal.get("rollback_window_count")
    count = rwc.get("24h") if isinstance(rwc, dict) else None
    cooldown = journal.get("cooldown_until")
    return f"rollbacks_24h={count if count is not None else '?'}/{ROLLBACK_CAP_24H} cooldown={cooldown or 'none'}"


def _history_tail(journal: dict[str, Any] | None, tail: int) -> list[str]:
    """Formatted newest-last history tail: '  <ts> <event> — <detail>'."""
    if not isinstance(journal, dict):
        return []
    history = journal.get("history")
    if not isinstance(history, list):
        return []
    lines = []
    for entry in history[-tail:] if tail > 0 else []:
        if not isinstance(entry, dict):
            continue
        lines.append(
            f"  {entry.get('ts', '?')} {entry.get('event', '?')} — {entry.get('detail', '')}"
        )
    return lines


def _current_symlink(install_dir: Path | None) -> tuple[str | None, str]:
    """Read the current symlink. Returns (target, note); note '' when clean."""
    if install_dir is None:
        return None, ""
    cur = install_dir / "current"
    try:
        if not cur.is_symlink():
            return None, ""
        target = os.readlink(cur)
        name = target.rsplit("/", 1)[-1]
        if not (install_dir / "releases" / name).is_dir():
            return target, (
                "current symlink DANGLING (target release missing — layout "
                "divergence, mutations frozen per D-FA5.3)"
            )
        return target, ""
    except OSError as exc:
        logger.warning("upgrade_tools: current symlink read failed: %s", exc)
        return None, "current symlink unreadable"


# The pointer-source label carried by every "current=" display line.
#
# TWO pointers exist in a staged install:
#   <install>/current          -> releases/vX.Y.Z   (install-root current —
#                                 what the launcher resolves and what
#                                 _current_symlink() READS)
#   <install>/releases/current -> vX.Y.Z            (convenience/fence alias —
#                                 owned by the ceremony, see
#                                 scripts/upgrade/lib.sh atomic_flip)
#
# relcur-pointer M3 (2026-11-23): the display used to label the
# install-root read as "(via releases/current → …)". The label LIED about
# the source — an operator reading it believed release_info read the
# alias, which it never did. The label now names the REAL source, and the
# alias gets its OWN status line (see _alias_pointer_status) so the
# display reports BOTH pointers honestly.
_CURRENT_SOURCE_LABEL = "install-root current"


def _alias_pointer_status(
    install_dir: Path | None, journal_current: str | None
) -> tuple[str | None, str]:
    """Read the ``releases/current`` convenience alias.

    Returns ``(status_line, warning_note)``:

    * ``status_line`` is None when the alias does NOT exist — the caller
      then prints NO alias line at all (an absent alias is not drift; the
      sibling boot check, daemon/services/release_pointer_check.py, reports
      that shape separately).
    * ``warning_note`` is "" when the alias is clean (it resolves AND its
      basename equals the journal current); otherwise a D-FA5.3-family
      note naming the ``alias-dangling`` / ``alias-mismatch`` tokens — the
      same token vocabulary the boot check uses, so the two surfaces read
      alike.

    READ-ONLY: touches the symlink + the journal's ``current`` value only.
    Never writes, never locks, never raises.
    """
    if install_dir is None:
        return None, ""
    alias = install_dir / "releases" / "current"
    try:
        if not alias.is_symlink():
            return None, ""
        target = os.readlink(alias)
    except OSError as exc:
        logger.warning("upgrade_tools: releases/current alias read failed: %s", exc)
        return None, "releases/current alias unreadable"
    name = target.rstrip("/").rsplit("/", 1)[-1]
    # The alias lives in <install>/releases, so a relative target resolves
    # against THAT directory (same resolution the boot check uses).
    try:
        resolves = (install_dir / "releases" / target).is_dir()
    except OSError:
        resolves = False
    state = "resolves" if resolves else "DANGLING"
    if journal_current:
        match = "yes" if name == journal_current else "no"
    else:
        match = "unknown"
    line = (
        f"alias releases/current: target={target} "
        f"state={state} journal-match={match}"
    )
    notes: list[str] = []
    if not resolves:
        notes.append(
            f"alias-dangling: releases/current → {target} resolves to a "
            "missing release dir (target release missing — layout divergence, "
            "mutations frozen per D-FA5.3)"
        )
    if match == "no":
        notes.append(
            f"alias-mismatch: releases/current → {name} != journal "
            f"current={journal_current}"
        )
    return line, "; ".join(notes)


def _armtime_rollback_target_invariant(
    install_dir: Path | None,
) -> tuple[str, str, str]:
    """LD-3 / AC-D5-14 (self-service-promote Wave 3): the arm-time
    rollback-target invariant.

    The would-be rollback target (the ``current`` symlink's release) must
    be **present ∧ not quarantined ∧ rollback_safe** — else the ARM
    refuses PRE-NONCE with a named reason (never a mid-ceremony
    halt-for-human for this class).

    Returns ``("pass", "", "")`` / ``("note", "", why)`` (no invariant to
    check — e.g. a fresh install with no ``current`` symlink: the
    ceremony's own no-previous halt covers that shape; the invariant does
    not retro-block first-install promotes) / ``("refuse", <reason>, <message>)``.

    Refusal reasons (additive, LD-7 — no existing token renamed):
      * ``rollback-target-missing`` — the symlink names a release whose
        dir is absent (dangling / manually deleted);
      * ``rollback-target-quarantined`` — the would-be target is in the
        journal's ``quarantined[]`` (M4: rolling back onto a known-bad
        release is what quarantine exists to prevent);
      * ``rollback-target-not-rollback-safe`` — the target's manifest does
        not declare ``rollback_safe:true`` (ADR-005 M5 schema-drift guard);
      * ``rollback-target-unprobeable`` (T7, tidier fold 2026-11-20) —
        the current symlink itself could not be read (UNKNOWN target —
        fail-closed; emitted below and at the sweep-side reader).
    """
    if install_dir is None:
        return ("note", "", "no install dir — no rollback-target invariant to check")
    target, note = _current_symlink(install_dir)
    if note:
        # unreadable / dangling — _current_symlink already distinguishes:
        # a DANGLING symlink names a missing release dir ⇒ refuse.
        if target:
            return (
                "refuse",
                "rollback-target-missing",
                f"the would-be rollback target (current -> {target}) has no "
                f"release dir ({note}) — a ceremony that could not roll "
                f"back safely never starts (LD-3)",
            )
        return (
            "refuse",
            "rollback-target-unprobeable",
            f"the current symlink could not be read ({note or 'unreadable'}) "
            f"— the would-be rollback target is UNKNOWN; fail-closed",
        )
    if target is None:
        return (
            "note",
            "",
            "no current symlink (fresh install / pre-first-promote) — no "
            "rollback-target invariant to check; the ceremony's own "
            "no-previous halt covers the shape",
        )
    name = target.rsplit("/", 1)[-1]
    try:
        journal = uj.journal_read(install_dir)
    except Exception:  # noqa: BLE001 — no journal ⇒ nothing quarantined yet
        journal = None
    if isinstance(journal, dict):
        quarantined = journal.get("quarantined")
        if isinstance(quarantined, list) and name in quarantined:
            return (
                "refuse",
                "rollback-target-quarantined",
                f"the would-be rollback target (current -> {name}) is "
                f"QUARANTINED (known-bad — M4): an auto-rollback onto it is "
                f"impossible, so the ceremony would strand the env "
                f"halt-for-human (LD-3)",
            )
    manifest = install_dir / "releases" / name / "manifest.json"
    safe: str | None = None
    try:
        raw = json.loads(manifest.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            safe = raw.get("rollback_safe")
    except (OSError, ValueError):
        safe = None
    if safe is not True:
        return (
            "refuse",
            "rollback-target-not-rollback-safe",
            f"the would-be rollback target (current -> {name}) is not "
            f"rollback_safe (manifest says {safe!r}; ADR-005 M5 schema-drift "
            f"guard) — an auto-rollback into schema drift is refused by "
            f"design, so the ceremony would strand the env halt-for-human "
            f"(LD-3)",
        )
    return ("pass", "", "")


def _lock_state(install_dir: Path | None) -> str:
    """Pipeline lock display — status.sh parity. READ-ONLY (no mkdir/mv/rm)."""
    if install_dir is None:
        return "pipeline lock: unknown (no install dir)"
    lock = install_dir / "releases" / "rollback.lock.d"
    if not lock.is_dir():
        return "pipeline lock: free"

    def _cat(name: str) -> str:
        try:
            return (lock / name).read_text(encoding="utf-8").strip()
        except OSError:
            return "?"

    heartbeat = _cat("heartbeat")
    age_note = ""
    if heartbeat.isdigit():
        try:
            age = int(datetime.now(tz=timezone.utc).timestamp()) - int(heartbeat)
            age_note = f" (heartbeat {age}s old)"
        except (OSError, ValueError):
            pass
    return (
        f"pipeline lock: HELD (owner={_cat('owner')} run_id={_cat('run_id')} "
        f"heartbeat={heartbeat}{age_note})"
    )


def _launcher_state(install_dir: Path | None) -> str:
    """``.launcher-state`` summary (§7) — key=value file, absent → defaults."""
    if install_dir is None:
        return "launcher state: none (no install dir)"
    sp = install_dir / ".launcher-state"
    if not sp.is_file():
        return f"launcher state: none at {sp}"
    values = _launcher_state_values(install_dir)
    # Keys per launcher.sh read_state: last_exit, crash_count, window_start,
    # last_backoff, notified_75, last_uptime. notified_75 is parsed but
    # silently dropped from this render (it only gates launcher.sh's own
    # one-shot tempfail-75 desktop notification — no display value here;
    # behavior unchanged). Corrupt/absent lines → '?' defaults (launcher
    # semantics: corrupt → defaults, never fatal).
    keys = ("last_exit", "crash_count", "window_start", "last_backoff", "last_uptime")
    rendered = " ".join(f"{k}={values.get(k, '?')}" for k in keys)
    return f"launcher: {rendered}"


def _resolve_per_run_log(install_dir: Path | None, run_id: str | None) -> Path | None:
    """D3-12/D3-5 (phase 3): resolve a run's per-run NARRATIVE file by its
    run_id — the pointer line in ``data/upgrade.log`` names it, and the
    journal's ``run_log`` row is the durable record. Resolution is BY
    run_id (never "the last pointer line": a stale pointer would resolve
    to the wrong file after a newer run). A glob over the env-scoped
    ``data/upgrade/<env>/`` dirs is exact because run_ids are unique and
    file-name shaped. Returns None when the file is absent (evicted by
    retention or a pre-D3 run) — callers fall back to the aggregate."""
    # M7 (tidier, 2026-10-30): DELEGATES to the owning module
    # (`upgrade_journal.per_run_narrative_path` — same module that owns the
    # writer and the env-scope table), which also carries the run_id
    # validation this copy had and the sweep's copy lacked.
    if install_dir is None:
        return None
    return uj.per_run_narrative_path(install_dir, run_id)


def _upgrade_log_tail(
    install_dir: Path | None,
    lines: int = _UPGRADE_LOG_TAIL_LINES,
    run_id: str | None = None,
) -> str:
    """Bounded tail of the executor log (D8/§7 observability).

    The daemonized executor's log (P2.2 write-side, Dispatch B) — read here
    when present so progress lines are observable the moment it exists.
    D3-12: when ``run_id`` resolves a per-run narrative file, THAT is
    read (the aggregate is pointer-only after D3-12); otherwise the
    aggregate ``data/upgrade.log`` (unchanged behaviour for callers that
    pass no run_id). Bounded: at most the last 256KB is read, then the
    last ``lines`` lines.

    AC-OBS-2 (2026-11-19): the run narrative ALSO surfaces the run's
    PAYLOAD log — the executor unit's stdio
    (``<run_id>.payload.log``), which is a DIFFERENT file from the
    narrative (the shell's ``ENSEMBLE_UPGRADE_LOG_FILE`` sink). The
    verify-phase diagnostics reach the payload log only via the shell's
    unbuffered stderr (F16), so a reader that reads the narrative alone
    sees a truncated post-mortem. Both tails are returned, each labelled
    with the file it came from.
    """
    if install_dir is None:
        return "upgrade.log: none (no install dir)"
    per_run = _resolve_per_run_log(install_dir, run_id)
    lp = per_run or (install_dir / _UPGRADE_LOG_REL)
    try:
        if not lp.is_file():
            return f"upgrade.log: none at {lp} (no daemonized run has logged yet)"
        size = lp.stat().st_size
        with lp.open("rb") as fh:
            if size > _UPGRADE_LOG_TAIL_CHARS:
                fh.seek(size - _UPGRADE_LOG_TAIL_CHARS)
            chunk = fh.read()
        text = chunk.decode("utf-8", errors="replace")
        tail_lines = text.splitlines()[-lines:] if lines > 0 else []
        if not tail_lines:
            return f"upgrade.log: empty at {lp}"
        body = "\n".join(f"  {ln}" for ln in tail_lines)
        out = f"upgrade.log tail (last {len(tail_lines)} lines, {lp}):\n{body}"
    except OSError as exc:
        return f"upgrade.log: unreadable at {lp} ({exc})"
    payload = _upgrade_payload_log_tail(install_dir, run_id, lines)
    if payload:
        out = f"{out}\n{payload}"
    return out


def _upgrade_payload_log_tail(
    install_dir: Path | None,
    run_id: str | None,
    lines: int = _UPGRADE_LOG_TAIL_LINES,
) -> str:
    """Bounded tail of the run's PAYLOAD log (AC-OBS-2).

    The payload log is the executor unit's stdio
    (``StandardOutput/StandardError=append:<run_id>.payload.log``) — NOT
    the narrative file the shell writes through
    ``ENSEMBLE_UPGRADE_LOG_FILE``. It is the surface that carries the
    verify-phase diagnostics (the shell's unbuffered stderr), so it is
    the executor's own view of the run.

    Empty string when there is no run_id, no payload file, or the file is
    unreadable/empty — the caller appends it to the narrative tail and
    an absent payload log must not render as an error (the file is
    created by the executor unit, which may never have started).
    """
    if install_dir is None or not run_id:
        return ""
    pp = uj.per_run_payload_log_path(install_dir, run_id)
    if pp is None:
        return ""
    try:
        if not pp.is_file():
            return ""
        size = pp.stat().st_size
        with pp.open("rb") as fh:
            if size > _UPGRADE_LOG_TAIL_CHARS:
                fh.seek(size - _UPGRADE_LOG_TAIL_CHARS)
            chunk = fh.read()
        text = chunk.decode("utf-8", errors="replace")
        tail_lines = text.splitlines()[-lines:] if lines > 0 else []
        if not tail_lines:
            return ""
        body = "\n".join(f"  {ln}" for ln in tail_lines)
        return (
            f"payload.log tail (last {len(tail_lines)} lines, {pp} — the "
            f"executor unit's stdio):\n{body}"
        )
    except OSError:
        return ""


def _self_port(manager: "InstanceManager") -> int | None:
    """The daemon's OWN serving port — the only port these tools may probe."""
    try:
        config = getattr(manager, "config", None)
        port = getattr(getattr(config, "daemon", None), "port", None)
        return int(port) if port else None
    except (TypeError, ValueError):
        return None


# ── Structured self-probe outcome (v0.33.9 truthfulness-trio item 3) ────────
# The probe used to flatten EVERY failure — a socket timeout, a
# connection-refused, an HTTP 503, a thread-level surprise — into a single
# ``None``, and the renders printed one ambiguous flat verdict for all of
# them. The outcome is now STRUCTURED (``ProbeOutcome``) and the renders name
# the failure state DISTINCTLY, in lockstep with the sibling shell surface
# (scripts/upgrade/status.sh over lib.sh's classified curl probe):
#
#   timeout    -> "did not answer in <N>s"   (N = the surface's probe budget:
#                                            python _PROBE_TIMEOUT_S = 3.0)
#   refused    -> "not reachable (connection refused)"
#   http-error -> "answered with HTTP <code>"  (urllib raises HTTPError — a
#                                            URLError subclass — for 4xx/5xx;
#                                            the daemon IS answering)
#   answered   -> unchanged renders (livez version=..., readyz status=...)
#   unavailable-> "self-probe unavailable (no daemon port resolved)"
#   error      -> "probe failed (<reason>)"  (never raises outward)
#
# The outcome CLASS must agree across the two surfaces (the seconds need not —
# different budgets); the legacy flat verdict phrase must never appear in any
# probe render; an outcome is never null and never "-". The class vocabulary
# and the cross-surface agreement pin live in
# tests/unit/tools/test_probe_outcome_truthfulness.py.
_PROBE_OUTCOME_ANSWERED = "answered"
_PROBE_OUTCOME_TIMEOUT = "timeout"
_PROBE_OUTCOME_REFUSED = "refused"
_PROBE_OUTCOME_HTTP_ERROR = "http-error"
_PROBE_OUTCOME_UNAVAILABLE = "unavailable"
_PROBE_OUTCOME_ERROR = "error"


@dataclass(frozen=True)
class ProbeOutcome:
    """One self-probe, structured (v0.33.9 truthfulness-trio item 3).

    kind      — one of the ``_PROBE_OUTCOME_*`` tokens above.
    payload   — the parsed JSON dict, ONLY when the daemon answered with a
                usable JSON-object body; None otherwise (an "answered" kind
                with a None payload = answered with an unusable body).
    http_code — the HTTP status when the daemon DID answer (2xx or 4xx/5xx).
    detail    — short human reason for the non-answered classes.
    timeout_s — the bound (seconds) that ACTUALLY expired on the path that
                produced this outcome — the SOCKET path's fetch timeout
                (3.0s) or the OUTER wait_for grace (4.0s). The rendered
                number names THIS, never a re-stated guess (v0.33.9 item 3,
                MINOR fix 1). Defaults to the socket budget; every real
                timeout path sets it explicitly.
    """

    kind: str
    payload: dict[str, Any] | None = None
    http_code: int | None = None
    detail: str = ""
    timeout_s: float | None = _PROBE_TIMEOUT_S


def _probe_reason_text(reason: Any) -> str:
    """One-line bounded human text for a probe failure reason (never empty)."""
    text = str(reason).strip() or reason.__class__.__name__
    return " ".join(text.split())[:120]


def _classify_url_error(exc: urllib.error.URLError) -> ProbeOutcome:
    """Classify a ``URLError`` by its wrapped reason (stdlib-only probe).

    A timeout here is the SOCKET path's: the fetch's own timeout
    (``_PROBE_TIMEOUT_S`` = 3.0s) is what expired.
    """
    reason = getattr(exc, "reason", None)
    if isinstance(reason, ConnectionRefusedError):
        return ProbeOutcome(_PROBE_OUTCOME_REFUSED)
    # socket.timeout IS TimeoutError on 3.10+; named explicitly so the
    # classification holds on either spelling.
    if isinstance(reason, (socket.timeout, TimeoutError)):
        return ProbeOutcome(_PROBE_OUTCOME_TIMEOUT, timeout_s=_PROBE_TIMEOUT_S)
    return ProbeOutcome(
        _PROBE_OUTCOME_ERROR,
        detail=_probe_reason_text(reason if reason is not None else exc),
    )


def _http_probe_outcome(port: int, path: str) -> ProbeOutcome:
    """Blocking single GET on localhost (stdlib only) with a STRUCTURED
    outcome. Never widens reach. Deliberately proxy-bypassed
    (``ProxyHandler({})``): this is a SELF-probe and must hit the daemon
    directly — an ambient ``http_proxy`` would otherwise route it through a
    foreign proxy (and a bogus/unreachable proxy would fail a perfectly
    healthy daemon)."""
    url = f"http://localhost:{port}{path}"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=_PROBE_TIMEOUT_S) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            code = getattr(resp, "status", None)
    except urllib.error.HTTPError as exc:  # URLError subclass — 4xx/5xx: the
        # daemon IS answering, just not with a 2xx. Distinct outcome.
        code = int(exc.code) if exc.code is not None else None
        return ProbeOutcome(_PROBE_OUTCOME_HTTP_ERROR, http_code=code)
    except urllib.error.URLError as exc:
        return _classify_url_error(exc)
    except TimeoutError:  # socket.timeout unwrapped (read phase) — SOCKET path
        return ProbeOutcome(_PROBE_OUTCOME_TIMEOUT, timeout_s=_PROBE_TIMEOUT_S)
    except ConnectionRefusedError:
        return ProbeOutcome(_PROBE_OUTCOME_REFUSED)
    except (OSError, ValueError) as exc:
        return ProbeOutcome(
            _PROBE_OUTCOME_ERROR, detail=_probe_reason_text(exc)
        )
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        data = None
    if isinstance(data, dict):
        return ProbeOutcome(
            _PROBE_OUTCOME_ANSWERED,
            payload=data,
            http_code=int(code) if code is not None else None,
        )
    # The daemon answered (2xx) but the body is not a usable JSON object —
    # still "answered", rendered truthfully as a degraded body.
    return ProbeOutcome(
        _PROBE_OUTCOME_ANSWERED,
        http_code=int(code) if code is not None else None,
    )


def _probe_outcome_render(outcome: ProbeOutcome) -> str:
    """The FAILURE-side probe render (v0.33.9 truthfulness-trio item 3).

    Frozen contract (both surfaces — python here, scripts/upgrade/status.sh
    over lib.sh there): timeout names the surface budget, refused names the
    refusal, a non-2xx answer names the code, and no branch ever renders the
    legacy flat verdict, null or "-". ``kind == answered`` reaches this
    helper only when the payload was unusable (degraded body).
    """
    if outcome.kind == _PROBE_OUTCOME_TIMEOUT:
        # the bound that ACTUALLY expired on the path that produced this
        # outcome — the SOCKET path's fetch timeout (3.0s) or the OUTER
        # wait_for grace (4.0s) — carried by the outcome itself, never a
        # re-stated guess (v0.33.9 item 3, MINOR fix 1).
        bound = outcome.timeout_s if outcome.timeout_s is not None else _PROBE_TIMEOUT_S
        return f"did not answer in {bound:.1f}s"
    if outcome.kind == _PROBE_OUTCOME_REFUSED:
        return "not reachable (connection refused)"
    if outcome.kind == _PROBE_OUTCOME_HTTP_ERROR:
        return f"answered with HTTP {outcome.http_code if outcome.http_code is not None else '?'}"
    if outcome.kind == _PROBE_OUTCOME_UNAVAILABLE:
        return "self-probe unavailable (no daemon port resolved)"
    if outcome.kind == _PROBE_OUTCOME_ERROR:
        return f"probe failed ({outcome.detail or 'unknown probe error'})"
    return "answered but the body was not valid JSON"


async def _probe_self(manager: "InstanceManager", path: str) -> ProbeOutcome:
    """Probe the SELF daemon's own endpoint (D8) — a STRUCTURED ProbeOutcome.

    Offloaded to a thread + wait_for-bounded (LoopRepairer pattern); the
    probe never raises — every failure degrades to an honest outcome the
    renders can name distinctly (see the ``_PROBE_OUTCOME_*`` block above).
    """
    port = _self_port(manager)
    if port is None:
        return ProbeOutcome(_PROBE_OUTCOME_UNAVAILABLE)
    try:
        return await asyncio.wait_for(
            asyncio.to_thread(_http_probe_outcome, port, path),
            timeout=_PROBE_OUTER_TIMEOUT_S,
        )
    except asyncio.TimeoutError:
        # The OUTER wait_for grace expired — this path really waited
        # _PROBE_OUTER_TIMEOUT_S (4.0s), NOT the socket budget: the outcome
        # carries the bound that expired so the render names the true one.
        return ProbeOutcome(
            _PROBE_OUTCOME_TIMEOUT, timeout_s=_PROBE_OUTER_TIMEOUT_S
        )
    except Exception as exc:  # probe must never raise — degrade honestly
        return ProbeOutcome(
            _PROBE_OUTCOME_ERROR, detail=_probe_reason_text(exc)
        )


def _readyz_reasons(payload: dict[str, Any]) -> list[Any]:
    """The ``reasons`` list of a ``/readyz`` payload.

    C4 / H7 (soak-gate-mcp-warmup). The reader used to read a
    TOP-LEVEL ``reasons`` key while the readyz payload NESTS
    ``reasons`` under ``detail`` — so it ALWAYS rendered ``[]``, even
    for a daemon that was reporting reasons. That directly
    contradicts the commission's thesis ("a degraded daemon must stay
    visible").

    The reader now takes ``detail.reasons`` and falls back to the
    top-level ``reasons`` for an OLDER daemon that published the flat
    shape. A malformed value degrades to ``[]`` (never raises).
    """
    if not isinstance(payload, dict):
        return []
    detail = payload.get("detail")
    if isinstance(detail, dict):
        nested = detail.get("reasons")
        if isinstance(nested, list):
            return nested
    legacy = payload.get("reasons")
    if isinstance(legacy, list):
        return legacy
    return []


def _env_display(self_env: str | None) -> str:
    return self_env if self_env else "unresolved (dev-context)"


def _env_triple_line(self_env: str | None, install_dir: Path | None, port: int | None) -> str:
    """Parity with status.sh ``resolved env: target=... dir=... port=... db=...``."""
    db = _ENV_DB.get(self_env or "", "unknown")
    dir_display = str(install_dir) if install_dir is not None else "none (no staged install)"
    port_display = str(port) if port is not None else "?"
    return (
        f"resolved env: target={self_env or 'unresolved'} dir={dir_display} "
        f"port={port_display} db={db}"
    )


def _marker_line(self_env: str | None) -> str:
    """How the resolver produced the self-env string (D-FA2.3 supersession).

    Today the line tells the operator EXACTLY which path the resolver took
    (explicit marker / opted-out / auto-derived / unresolved / ignored-
    garbage) so they can confirm whether to expect a marker in
    INSTALL_DIR/.env or rely on auto-derivation. Auto-derived envs are
    valid (gates still apply — env-self-match, live 3-factor, live
    restart refusal), but they are visibly auto-derived so a
    misconfiguration surfaces immediately.

    Five branches keyed on ``_self_env_source()``:

    * ``explicit`` — marker line prints the staged enum value.
    * ``auto`` (env resolved from launch evidence) — marker line says
      "ABSENT" (the marker truly is absent) and attributes the env to
      multi-signal auto-derivation.
    * ``opted-out`` — operator set a false value; line tells them the
      strict-marker contract is preserved verbatim.
    * ``auto-unresolved`` (no marker, no signal) — line tells them
      auto-derivation found nothing; dev-context representation.
    * ``ignored-garbage`` — operator set a typo / wrong-case / spoof
      value; line prints the IGNORED raw value so the operator can
      see WHY the marker they set was not honored. Self-env may be
      resolved (auto-derive succeeded after the garbage was dropped) or
      unresolved (auto-derive also found no signal) — both rendered.
    """
    source = _self_env_source()
    raw = _read_marker_value()  # raw trimmed value, None when absent
    if self_env is None:
        if source == "opted-out":
            return (
                "env-marker: ENSEMBLE_SELF_ENV=<false> (operator opt-out — "
                "self-env unresolved, today's env-marker-absent contract "
                "preserved verbatim)"
            )
        if source == "ignored-garbage":
            # Garbage set, no signal: tell the operator what they set
            # was ignored and why they're still unresolved.
            return (
                f"env-marker: ENSEMBLE_SELF_ENV=<{raw}> IGNORED "
                "(unrecognized value — must be dev|demo|live|sandbox or "
                "0|false|no|off for opt-out) — auto-derivation found no "
                "signal (self-env unresolved, dev-context). Read tools "
                "answer fail-open; actor tools refuse env-marker-absent "
                "fail-closed. Only target_env omitted or \"dev\" is "
                "accepted."
            )
        # auto-unresolved (no marker, no signal)
        return (
            "env-marker: ENSEMBLE_SELF_ENV ABSENT — auto-derivation found "
            "no signal (self-env unresolved, dev-context). Read tools "
            "answer fail-open; actor tools refuse env-marker-absent "
            "fail-closed. Only target_env omitted or \"dev\" is accepted."
        )
    if source == "explicit":
        return f"env-marker: ENSEMBLE_SELF_ENV={self_env} (staged marker — D-FA2.3)"
    if source == "ignored-garbage":
        # Garbage set, but auto-derive succeeded: tell the operator the
        # garbage was ignored AND which env the resolver fell back to.
        return (
            f"env-marker: ENSEMBLE_SELF_ENV=<{raw}> IGNORED "
            "(unrecognized value — must be dev|demo|live|sandbox or "
            "0|false|no|off for opt-out) — auto-derived self-env="
            f"{self_env} (multi-signal resolution: frozen-binary + "
            "releases/ for sandbox; install-dir + POSTGRES_DB cross-check "
            "for live/demo; dev-shape POSTGRES_DB for dev). All gates "
            "apply normally."
        )
    # source == "auto" (env resolved from launch evidence)
    return (
        f"env-marker: ENSEMBLE_SELF_ENV ABSENT — auto-derived self-env="
        f"{self_env} (multi-signal resolution: frozen-binary + releases/ "
        f"for sandbox; install-dir + POSTGRES_DB cross-check for live/"
        f"demo; dev-shape POSTGRES_DB for dev). All gates apply normally."
    )


def _check_target_env(
    tool_label: str, target_env: str | None, self_env: str | None
) -> str | None:
    """Self-match + enum validation for the read pair. Returns refusal or None.

    §3.2 (reviewer ruling 2026-08-22): self-match applies to READS.
    When self_env resolves (explicit marker OR auto-derivation), the only
    acceptable target_env is the same value (or omitted). Unresolved
    self-env (no marker, no opt-out, no auto-derive signal) accepts only
    an omitted target or ``"dev"`` — the marker-less repo checkout is the
    dev context (flagged representation).
    """
    if target_env is None:
        return None
    if target_env not in VALID_ENVS:
        return (
            f"Error: {tool_label} REFUSED — reason=invalid-target-env: "
            f"target_env must be one of {'|'.join(VALID_ENVS)} (got '{target_env}')."
        )
    if self_env is not None:
        if target_env != self_env:
            return (
                f"Error: {tool_label} REFUSED — reason=env-self-match: "
                f"target_env={target_env} but self-env={self_env} "
                f"({_self_env_source()}). Tools cannot target a different "
                "environment than the running daemon (self-match applies "
                "to reads — reviewer ruling 2026-08-22)."
            )
        return None
    # Self-env unresolved (no marker + no opt-out + no auto-derive signal):
    # only the dev-context representation is self-consistent.
    if target_env != "dev":
        return (
            f"Error: {tool_label} REFUSED — reason=env-self-match: "
            f"target_env={target_env} but self-env=unresolved (dev-context — "
            "no ENSEMBLE_SELF_ENV marker, no opt-out, no auto-derive signal). "
            "Tools cannot target a different environment than the running "
            "daemon."
        )
    return None


# v0.15.3 P1 Item 5: the status-view terminal vocabulary — derived FROM
# ``uj._TERMINAL_EVENTS`` (the single source, never forked) plus ONE
# status-only extension: ``restart`` is the restart lane's successful-
# completion event (restart.sh appends it after the /livez gate is green).
# It is deliberately ABSENT from the reconcile tuple (a restart event must
# never close a promote pending_op — reconcile uses the strict tuple) but
# it IS terminal for status display (pinned by the drain round-trip test).
_TERMINAL_OUTCOME_EVENTS = uj._TERMINAL_EVENTS + ("restart",)


def _terminal_outcome(journal: dict[str, Any] | None) -> tuple[str | None, dict[str, Any] | None]:
    """Derive the terminal outcome from the last TERMINAL-CLASS journal
    history event.

    v0.15.3 P1 Item 5: filter history with ``_TERMINAL_OUTCOME_EVENTS``
    (``uj._TERMINAL_EVENTS`` + the restart-lane completion event — see
    above) and return the FIRST entry that passes; the pre-existing
    ``reversed(history)`` walk is the search direction, not the delta.
    Transition events (``nonce_consumed`` etc.) no longer masquerade as
    TERMINAL — history that carries NO terminal event returns
    ``(None, None)`` (the arm is armed, not finished; the consumer now
    prints PENDING instead of a bogus TERMINAL block).

    Early returns preserved: ``"unknown"`` for a non-dict journal,
    ``"idle"`` for empty/missing history.
    """
    if not isinstance(journal, dict):
        return "unknown", None
    history = journal.get("history")
    if not isinstance(history, list) or not history:
        return "idle", None
    for entry in reversed(history):
        if (
            isinstance(entry, dict)
            and str(entry.get("event", "")) in _TERMINAL_OUTCOME_EVENTS
        ):
            return str(entry["event"]), entry
    return None, None


_OUTCOME_LABELS: dict[str, str] = {
    "commit": "committed",
    "rollback": "rolled-back",
    "sweep_rollback": "rolled-back (sweep adopt — ADR-024)",
    "sweep": "swept (orphaned pre-flip txn cleared)",
    "halt": "halted-for-human",
    "quarantine": "quarantine recorded",
    # Cause ① (commit 57ca613bf) added "refusal" and "executor_exit" to
    # ``uj._TERMINAL_EVENTS`` (6→8). The derived display tuple
    # ``_TERMINAL_OUTCOME_EVENTS`` silently grew too — these journals ARE
    # closed terminal runs (that is the point of cause ①), so we LABEL them
    # rather than exclude them. Excluding them would reclassify clean
    # pre-mutation closures back toward PENDING and contradict cause ①.
    "refusal": "refused (pre-mutation)",
    "executor_exit": "executor exited (pre-mutation)",
    "restart": "restarted (intentional)",
    # v0.15.3 P1 Item 5: nonce_consumed is a TRANSITION event (arm completed,
    # executor not yet observed) — it no longer flows out of
    # _terminal_outcome as a terminal outcome; the label keeps the honest
    # "awaiting executor (pending)" wording.
    "nonce_consumed": "awaiting executor (pending)",
    # upgrade-resilience 2026-10-07 (dev2 d9d07bf0c) — boot-sweep
    # commit-and-continue added to ``uj._TERMINAL_EVENTS`` (8→9).
    # A verified-flip txn closed by the boot sweep at
    # ``launcher.sh:925-1042`` is the SAME shape as ``commit``: no
    # live evidence, pipeline over. The terminal-evidence branch
    # closes the op and journals ``sweep``; this label is the
    # STATUS-view rendering when the boot sweep consumer surfaces the
    # raw kind. (The label-coverage guard at
    # ``test_outcome_labels_cover_all_terminal_outcome_events`` pins
    # every key in the derived ``_TERMINAL_OUTCOME_EVENTS`` tuple
    # has a label here.)
    "boot_sweep_commit_and_continue": "boot sweep committed txn (continued)",
    # promote-handback-halt Phase 2 (T12 / P-22) — the serving-green
    # commit-close (the daemon closer's + the launcher's). The SAME shape
    # as ``boot_sweep_commit_and_continue``: a verified flip closed and
    # continued because the target is SERVING GREEN (the owner ruling:
    # a serving-green release is never rolled back). Terminal for the
    # promote reconcile (it closes a pending_op exactly like ``commit``).
    "serving_green_commit": "serving-green commit (stale txn closed — not rolled back)",
    # promote-rollback-accounting (2026-12-25) — the ROLLBACK VEHICLE's
    # FORWARD flip (``scripts/upgrade/rollback.sh`` journals the
    # ``promote`` row). The SAME shape as ``commit``: a closed, finished
    # promote pipeline run — but through the VEHICLE, so the evidence is
    # the vehicle's own SHORT re-gate (livez/readyz/version), NOT the
    # commit ceremony's soak and NOT a nonce/F2 attestation. Terminal for
    # the reconcile and for the status view, so the label renders it
    # instead of leaking the raw key.
    "promote": "promoted via rollback vehicle (short re-gate; no soak/nonce)",
    # agent-restart (§3.3/N-2) — the restart lane's event classes. The
    # three RESTART_TERMINAL_EVENTS members + the guard-trip event render
    # human strings on the sweep formatters + status lane (T5 asserts
    # LABELS, not raw keys). ``restart_gate`` is a DETAIL event written
    # alongside the authoritative terminal (never reported as the
    # outcome by the kind-aware reader); ``live-restart-refused`` rides
    # ``executor_exit`` for terminal classification.
    "restart_gate": "restart health-gate record (livez/readyz/version detail)",
    "restart_abandoned": "restart arm abandoned (never executed)",
    "stop_forced_kill": "forced SIGKILL escalation (checkpoint write voided)",
    "live-restart-refused": "live restart refused (provenance guard)",
    # Informational kinds (NOT in ``uj._TERMINAL_EVENTS`` — they do
    # not close a pending_op). Listed here so the consumer's
    # ``_OUTCOME_LABELS.get(event_key, event_key)`` fallback renders
    # a human string instead of leaking raw keys on the
    # status-display lane. They never appear via
    # ``_terminal_outcome`` (which filters on the strict
    # ``_TERMINAL_OUTCOME_EVENTS`` tuple) — this is purely cosmetic
    # for any future direct-render surface that walks history
    # outside the terminal filter.
    "intent_flip": "flip intent recorded",
    "subprocess_wait_timeout": "bounded wait timed out",
    # D6-(iii) / AC-D6-1 / AC-D6-2 (2026-11-19): the hand-back's is-active
    # probe ANSWERED (rc≠124) — the observed state word + the rc, NOT a
    # timeout. Informational (NOT in ``uj._TERMINAL_EVENTS``): it closes
    # nothing; the hand-back continues into the start attempt.
    "handback_is_active_state": "unit state observed (not a timeout)",
    # AC-OBS-1 (2026-11-19): the arm-time journalctl capture's verdict
    # (captured / unavailable+reason). Informational.
    "arm-journal-capture": "arm-time journalctl capture verdict",
    # D2 residue (Wave 4, cosmetic): the watchdog-containment kinds are
    # NON-TERMINAL observability (test_watchdog_hold_event_kinds pins the
    # non-terminal property); listed so direct-render surfaces get a human
    # string instead of the raw key (the .get fallback).
    "watchdog_probe": "host watchdog probed (state read at runtime)",
    "watchdog_hold": "watchdog timer held (stop, never disable)",
    "watchdog_restore": "watchdog timer re-armed (restored)",
    "watchdog_hold_unavailable": "watchdog hold unavailable (degraded to containment)",
    "watchdog_hold_deferred": "watchdog restore deferred (RT re-armed itself)",
    "resume_from_state": "ceremony resume decision (fresh/busy/gates-only/flip-prep)",
    # D3/D4 (self-service-promote Wave 5): the executor-unit classifier +
    # scripts-pin advance kinds. ALL NON-TERMINAL (an executor_client_exit
    # row must not close a pending_op; the halt-for-human token closes
    # nothing by itself — pinned in test_executor_reaper_classifier.py).
    "executor_client_exit": "client exited while the ceremony unit is LIVE (op pending)",
    "executor_liveness_unverifiable": "executor liveness unverifiable (halt-for-human; arm open)",
    "arm-scripts-advance": "scripts pin self-advanced at arm time (T_old→T_new)",
    "stage-scripts-advance": "scripts pin advanced/recorded at stage time",
}


# ═══════════════════════════════════════
# Actor-tool helpers (P2.2 Dispatch B — system_restart / system_upgrade)
# ═══════════════════════════════════════


# Post-Restart Arm-Notify capture helpers (ADR-039 + ADR-041, Phase 1 T8/T9).
#
# These helpers snapshot the in-memory routing context at arm time so the
# wake record can re-stamp the user-origin window on the wake turn (Phase 2,
# T6). The capture is best-effort — non-user-origin arms leave the wake's
# source as "" (sentinel); the sweep's fall-back arm then rides the RESERVED
# internal literal SWEEP_NO_USER_ORIGIN_WAKE_SOURCE (DF-4 / P1 — NOT the
# user-origin literal "api", which forged a DIRECT user-origin window);
# the agent_id is informational only (the wake's target is the instance id).
#
# Defensive: every helper swallows exceptions and returns a sentinel —
# the arm NEVER blocks on the capture (D-FA2.2, "never blocks on the
# agent id resolution").


# ── D-14 (nest-ops): the provenance implementation MOVED to a NEUTRAL home ──
# `daemon/tools/provenance.py`. The names below are DELEGATING ALIASES: the
# implementation was RELOCATED byte-compatibly, and every consumed name keeps
# resolving from its historical home here.
#
# SIX names moved (review W1, binding — implementation-plan §1.1a), all of
# them bound by the alias block below:
#   _restart_provenance, _lookup_provenance_field, _capture_user_source,
#   _capture_provenance_class, _ProvenanceVerdict, _EMPTY_PROVENANCE
# The live lane still consumes all of them (call sites at the promote/arm
# sites, the `system_restart` verdict construction, and the 1c narrowing's
# promote branch), AND one EXTERNAL pin imports `_capture_user_source` from
# THIS module (`tests/unit/tools/test_post_restart_arm_notify_journal.py`).
# A single rebinding block keeps every one of them resolvable.
#
# ⚠️ NAMED PLACEMENT CONSTRAINT (implementation-plan §1.1a, from the reviewer's
# T0a verification): these aliases live at MODULE LEVEL and MUST NEVER be
# nested inside `create_upgrade_tools` between the markers `async def
# system_upgrade` and `system_upgrade._full_doc_` — the T0a source pin slices
# that region and asserts it contains NONE of the moved names.
from .provenance import (  # noqa: E402  (module-level rebinding block)
    EMPTY_PROVENANCE as _EMPTY_PROVENANCE,
    ProvenanceVerdict as _ProvenanceVerdict,
    capture_provenance_class as _capture_provenance_class,
    capture_user_source as _capture_user_source,
    lookup_provenance_field as _lookup_provenance_field,
    restart_provenance as _restart_provenance,
)


def _capture_user_message_id(
    manager: "InstanceManager | Any", instance_id: str
) -> str | None:
    """Read the recorded ``message_id`` from the manager's per-instance
    user-origin window. Returns ``None`` on absence. Defensive — never
    raises. agent-restart C-2: falls back to the inherited store's ROOT
    message id (mirrors :func:`_capture_user_source`).
    """
    msg_id = _lookup_provenance_field(
        manager, instance_id, "message_id", "root_message_id"
    )
    return msg_id if isinstance(msg_id, str) and msg_id else None


def _restart_cooldown_state(journal: dict[str, Any] | None) -> tuple[bool, str]:
    """Rail (b) — live-only cooldown read (§4). Returns ``(active,
    until_display)``. Fail CLOSED on unparseable (an unparseable
    cooldown_until counts as ACTIVE — recent-instability refuse).
    Distinct name from the pre-existing promote-lane ``_cooldown_state``
    (str renderer, :2027) — no shadowing."""
    if not isinstance(journal, dict):
        return False, "none"
    raw = journal.get("cooldown_until")
    if raw is None:
        return False, "none"
    parsed = parse_iso_utc(raw)
    if parsed is None:
        return True, f"unparseable ({raw!r}) — refusing fail-closed"
    if datetime.now(tz=timezone.utc) < parsed:
        return True, str(raw)
    return False, str(raw)


def _min_uptime_state() -> tuple[bool, str]:
    """Rail (c1) — live-only minimum uptime (§4). Returns ``(ok,
    display)``. ``now − get_boot_epoch() ≥ threshold``; epoch
    UNAVAILABLE fails CLOSED (post-boot restart burns crash budget;
    we cannot prove uptime ⇒ refuse)."""
    from daemon import config as _cfg
    from daemon.services.boot_epoch import get_boot_epoch

    threshold = _cfg.restart_min_uptime_s()
    epoch = get_boot_epoch()
    if epoch is None:
        return False, "boot epoch unavailable — refusing fail-closed"
    now_dt = datetime.now(tz=timezone.utc)
    uptime = (now_dt.replace(tzinfo=None) - epoch).total_seconds()
    if uptime >= threshold:
        return True, f"uptime {int(uptime)}s ≥ {threshold}s"
    return False, f"uptime {int(uptime)}s < {threshold}s min-uptime"


def _budget_state(install_dir: Path) -> tuple[bool, int, int]:
    """Rail (c2) — live-only sliding budget read (§4). Returns
    ``(ok, count, cap)``; count ≥ cap ⇒ refuse."""
    from daemon import config as _cfg

    cap = _cfg.restart_budget_24h()
    count = uj.restart_budget_count(install_dir)
    return (count < cap, count, cap)


# Reason constraint (§4 rail d, all envs; V-11 charset): printable, no
# newlines, no splice-sentinel class, ≤200 chars, min 3 (schema-mandatory
# today via positional schema — the constraint here is the persisted form).
REASON_MAX_LEN = 200
REASON_MIN_LEN = 3


def _reason_ok(reason: str) -> tuple[bool, str]:
    """Validate the persisted reason form (V-11 charset, all envs)."""
    if not isinstance(reason, str) or len(reason.strip()) < REASON_MIN_LEN:
        return False, f"reason must be ≥{REASON_MIN_LEN} non-space characters"
    if len(reason) > REASON_MAX_LEN:
        return False, f"reason must be ≤{REASON_MAX_LEN} chars (got {len(reason)})"
    if any(ch in reason for ch in ("\n", "\r", "\t")):
        return False, "reason must not contain newlines/tabs"
    if not all(ch.isprintable() for ch in reason):
        return False, "reason must be printable characters only"
    return True, reason.strip()


def _capture_pending_overrides(manager: "InstanceManager | Any") -> list[dict[str, Any]]:
    """agent-restart §5.2 — arm-time pending override set.

    ``requires_restart=True ∧ divergent`` over the managed keys whose DB
    override tier WINS the SSOT ladder (``resolution["source"] == "db"``
    and the resolved value ≠ the live running value). Bounded PG read
    in-lock (accepted per §5.2) through the manager's wired
    ``_settings_service`` seam. Best-effort: unwired service / any read
    failure ⇒ empty list (the arm never blocks on the capture).
    """
    try:
        svc = getattr(manager, "_settings_service", None)
        if svc is None or not hasattr(svc, "get_overrides"):
            return []
        overrides = svc.get_overrides()
        if not isinstance(overrides, dict) or not overrides:
            return []
        from daemon.services.settings_service import (
            MANAGED_KEYS,
            _get_config_value,
            get_settings_resolution_snapshot,
            resolve,
        )
        from daemon.config import get_config

        snapshot = get_settings_resolution_snapshot() or {}
        config = get_config()
        out: list[dict[str, Any]] = []
        for key in sorted(overrides):
            spec = MANAGED_KEYS.get(key)
            if spec is None or not spec.requires_restart:
                continue
            try:
                resolution = resolve(key, snapshot, db_overrides=overrides)
            except Exception as res_exc:  # noqa: BLE001 — per-key fail-open
                logger.warning(
                    "system_restart: override capture — resolve FAILED for "
                    "key=%s (skipped, fail-open): %s",
                    key, res_exc,
                )
                continue
            if resolution.get("source") != "db":
                continue  # DB tier not winning — nothing pending
            try:
                live = _get_config_value(config, spec.config_path)
            except Exception as cfg_exc:  # noqa: BLE001
                # Log-parity fold: a config-read failure is DISTINGUISHED
                # (sentinel string, logged) from a legitimately-absent
                # live value (None) — same rendered downstream shape, no
                # token change; the operator can tell a broken read from
                # a missing field.
                logger.warning(
                    "system_restart: override capture — live-value read "
                    "FAILED for key=%s (rendered 'unreadable'): %s",
                    key, cfg_exc,
                )
                live = "<unreadable>"
            if resolution.get("value") == live:
                continue  # not divergent — already running the DB value
            out.append(
                {
                    "key": key,
                    "live_before": live,
                    "db_value": resolution.get("value"),
                    "status": "pending",
                }
            )
        return out
    except Exception as exc:  # best-effort — arm never blocks
        logger.warning(
            "system_restart: pending-override capture FAILED: %s "
            "(arming without the override list)", exc,
        )
        return []


def _render_overrides_line(overrides: list[dict[str, Any]]) -> str:
    """§5.2 render: ``limits.worker_pool_size: 5→7`` per pending key."""
    if not overrides:
        return "overrides_pending: none"
    frags = [
        f"{o.get('key')}: {o.get('live_before')}→{o.get('db_value')}"
        for o in overrides
    ]
    return "overrides_pending: " + ", ".join(frags)


def _format_restart_dry_verdict(
    *,
    self_env: str,
    reason: str,
    verdicts: list[tuple[bool, str, str, str]],
    overrides: list[dict[str, Any]],
    busy: str,
    cooldown_display: str,
) -> str:
    """agent-restart §7.3 rev-5 — the READ-ONLY dry-run verdict
    formatter.

    ``dry_run`` verdicts NEVER call :func:`_refusal` (zero journal
    side-effect; would-refuse renders here with the SAME token
    vocabulary). Works on ANY env incl. live (this supersedes today's
    outright refusal — intended change, §1.2). Zero mutation: no lock,
    no journal write, no marker, no wake.
    """
    would_arm = all(ok for ok, _tok, _msg, _detail in verdicts)
    lines = [
        f"RESTART VERDICT (dry-run, zero mutation) — env={self_env} mode=graceful-now",
        f"reason: {reason}",
        f"would_arm: {'YES — calling with dry_run=false schedules the restart' if would_arm else 'NO — a real call would be REFUSED with the first failing token below'}",
    ]
    for ok, token, msg, detail in verdicts:
        status = "pass" if ok else f"REFUSE reason={token}"
        line = f"  - {msg}: {status}"
        if detail:
            line += f" ({detail})"
        lines.append(line)
    lines.append(_render_overrides_line(overrides))
    lines.append(f"cooldown: {cooldown_display}")
    lines.append(busy)
    lines.append("NO mutation happened (dry-run).")
    return "\n".join(lines)


def _resolve_agent_id(
    manager: "InstanceManager | Any", instance_id: str
) -> str | None:
    """Read the ``agent_id`` for the arming instance via the instance
    repository (canonical: ``manager._instance_repository``). Returns
    ``None`` on a miss (the wake's target is the instance id, not the
    agent id — the agent id is informational). Defensive
    ``try/except Exception`` returns ``None`` on any repo error; the
    arm never blocks on the agent id resolution (D-FA2.2).
    """
    try:
        repo = getattr(manager, "_instance_repository", None)
        if repo is None:
            return None
        get = getattr(repo, "get", None)
        if not callable(get):
            return None
        meta = get(instance_id)
        if meta is None:
            return None
        agent_id = getattr(meta, "agent_id", None)
        return str(agent_id) if isinstance(agent_id, str) else None
    except Exception:  # defensive
        return None


def _arm_pending_wake_for_op(
    manager: "InstanceManager | Any",
    install_dir: Path,
    op: PendingOp,
    current_instance_id: str,
) -> None:
    """Capture the routing context + write the ``PendingWake`` for an
    armed ``PendingOp`` (Phase 1 T8/T9). Called INSIDE the lock-holding
    ``try`` block at BOTH arm sites (``system_restart`` and
    ``system_upgrade``) — the wake rides the SAME caller-acquired
    journal lock as the ``pending_op`` write; ``journal_write`` has no
    internal lock (architecture delta #3, ADR-039). Best-effort, never
    raises (a failure logs WARNING; the arm itself succeeds — wake
    absence is the documented degraded mode).
    """
    try:
        # agent-restart C-2 (§2.4 arm-time capture): the wake record
        # carries the provenance class + root fields (display-only on the
        # wake lane — the restart-kind wake delivers reserved-sourced and
        # never re-stamps a window).
        #
        # 1c literal-strict narrowing (review fix-cycle-1): the capture is
        # RESTART-kind only — `_restart_provenance` (the both-stores
        # reader) is unreachable from the upgrade arm path at all, not
        # merely unasserted-by-convention. Promote arms keep the empty
        # capture ("" class / no root fields), exactly their pre-2026-10-19
        # shape.
        prov = (
            _capture_provenance_class(manager, current_instance_id)
            if op.kind == "restart"
            else dict(_EMPTY_PROVENANCE)  # 1c narrowing: promote keeps empty
        )
        wake = PendingWake(
            run_id=op.run_id,
            kind=op.kind,
            env=op.env,
            arming_instance_id=current_instance_id,
            arming_agent_id=_resolve_agent_id(manager, current_instance_id),
            source=_capture_user_source(manager, current_instance_id),
            message_id=_capture_user_message_id(manager, current_instance_id),
            message_metadata={},
            target_version=op.target if op.kind == "promote" else None,
            mode=op.mode if op.kind == "restart" else None,
            provenance_class=prov.get("provenance_class", ""),
            provenance_root_source=prov.get("root_source"),
            provenance_root_message_id=prov.get("root_message_id"),
            provenance_depth=int(prov.get("depth") or 0),
            provenance_stamped_at=prov.get("stamped_at"),
            armed_at=op.armed_at,
            expires_at=op.expires_at,
            abandon_after=iso_plus(op.expires_at, PENDING_WAKE_GRACE_S),
        )
        uj.arm_pending_wake(install_dir, wake)
    except Exception as exc:  # never-raises — arm itself stays clean
        logger.warning(
            "system_restart/system_upgrade: arm_pending_wake failed for "
            "run_id=%s: %s — arming continues without wake (the arm's "
            "pending_op IS persisted; the wake is absent; documented mode)",
            op.run_id, exc,
        )


def _journal_refusal_event(reason: str, message: str) -> None:
    """Best-effort ``refusal`` journal append — the lib.sh ``_refuse`` twin
    (B4) for the in-daemon tool lane (P2.3 B6.5 / F-B6c-1, user-ruled
    option i).

    SINGLE WRITE POINT: called only from :func:`_refusal` — every refusal
    site journals exactly once by construction (upgrade_tools.py had ZERO
    ``journal_history_append`` calls, so the B3 ``upgrade_promote_refusal``
    alert kind was unreachable from the tool lane; this closes that seam).

    Rider discipline (mirrors the B3 emitter + shell ``_refuse`` exactly):
    * NEVER-raises — the refusal string/return/behavior is PRIMARY and
      byte-unchanged; the append is wrapped ``except Exception`` (NEVER
      BaseException — CancelledError project gotcha) with ONE warning
      line on any failure (absent/torn journal → ``JournalTorn``;
      unwritable → ``OSError``); the append can never delay or alter the
      refusal path;
    * silent skip when no staged install resolves — self-env marker
      absent/invalid, dev repo checkout, non-frozen sandbox: the SAME
      ``_self_env_marker`` → ``_resolve_install_dir`` resolution the
      tools already use, so dev / marker-absent refusals journal nothing;
    * LOCK-BUSY carve-out (MINOR-1, P2.3 review cycle 1 — mirrors the B4
      shell discipline in lib.sh ``_refuse``: "the lock-busy refusal
      sites deliberately do NOT journal"): when ``reason ==
      "pipeline-busy"`` the append is SKIPPED entirely. A pipeline-busy
      refusal fires precisely BECAUSE a txn holder holds the pipeline
      lock — an unlocked best-effort append here would race the live
      holder's read-modify-write on the WHOLE journal document (an
      append that read pre-flip state could write it back, erasing
      ``flipped:true`` — a lost UPDATE, not just a lost event).
      pipeline-busy is structured-logged by the caller instead;
    * NO lock acquisition — an in-flight txn's lock is sacred; the append
      rides the plain ``journal_history_append`` splice (ADR-034 additive
      discipline), like lib.sh ``_refuse``;
    * detail matches the shell ``_refuse`` rendering exactly —
      ``<msg> (reason=<token>)`` — so ``_reason_token`` (upgrade_journal)
      parses the D-FA2.2 token; env context rides the WRITE LOCATION
      (the daemon's own-env journal), not a re-stamped detail field.
    """
    try:
        self_env = _self_env_marker()
        if self_env is None:
            return
        install_dir = _resolve_install_dir(self_env)
        if install_dir is None:
            return  # dev / unresolved / non-frozen sandbox — nothing staged
        if self_env == "live":
            # LIVE carve-out (P2.2 contract, interlock-tripwired): live
            # armed-refusal paths are journal-READ-ONLY —
            # test_live_refusals_never_mutate_pipeline is the enforced
            # acceptance; A2's raw-string live refusal is the same
            # boundary. Demo/dev/sandbox refusals journal (the B6c/T8
            # lane); live refusal records arrive via the shell lane's
            # lib.sh ``_refuse`` append + B4 watcher/relay, not from the
            # daemon's tool-refusal path.
            return
        if reason == "pipeline-busy":
            # LOCK-BUSY carve-out (MINOR-1 — see docstring): pipeline-busy
            # BY CONSTRUCTION means a live txn holder exists and is doing
            # read-modify-write cycles on this very journal; an unlocked
            # append here can clobber the holder's txn state. Skip the
            # append; the refusal string + structured caller logging
            # carry the record.
            return
        uj.journal_history_append(
            install_dir, "refusal", f"{message} (reason={reason})"
        )
    except Exception as exc:  # NEVER BaseException (CancelledError gotcha)
        logger.warning(
            "upgrade_tools: refusal journal append FAILED (best-effort) — "
            "refusal proceeds unchanged (reason=%s): %s",
            reason,
            exc,
        )


def _db_preflight_refused_row_best_effort(install_dir: Path, detail: str) -> None:
    """Best-effort ``db_preflight_refused`` history row for the fail-closed
    arms of the backup-artifact check's exception ladder (promote-db-
    preflight-validation, T3 #1c (4)/(5)).

    The refusal is ALREADY decided on those paths, so the row is NOT
    load-bearing: NEVER raises — a torn journal (``JournalTorn``), an
    unwritable journal (``OSError``) or any other ``Exception`` produces ONE
    warning line and nothing else. NEVER BaseException (the house
    "CancelledError project gotcha" rider): a cancellation must not be
    swallowed here.
    """
    try:
        uj.journal_history_append(install_dir, udp.EVENT_REFUSED, detail)
    except Exception as exc:  # NEVER BaseException (CancelledError gotcha)
        logger.warning(
            "upgrade_tools: db_preflight_refused best-effort row FAILED (%s: "
            "%s) — the refusal proceeds unchanged",
            type(exc).__name__,
            exc,
        )


def _refusal(label: str, reason: str, message: str) -> str:
    """Structured refusal string — D-FA2.2: ``Error:`` prefix, distinct
    machine-readable ``reason=<token>`` per taxonomy entry.

    P2.3 B6.5 (F-B6c-1): ALSO journals a ``refusal`` history event through
    the real append path (best-effort rider — single write point here,
    see :func:`_journal_refusal_event`); the returned string is unchanged."""
    _journal_refusal_event(reason, message)
    return f"Error: {label} REFUSED — reason={reason}: {message}"


def _env_marker_absent_hint(source: str) -> str:
    """State-specific refusal hint for ``env-marker-absent``.

    Branched on ``_self_env_source()`` so the hint matches the operator's
    actual situation — the rejection is the SAME token in every case
    (the fail-closed contract is preserved verbatim — the tool cannot
    resolve the env), but the remediation hint differs because the
    operator's next step differs. Without this branching the refusal
    text would say "no opt-out via false" even when the operator DID
    opt out, which misdirects them. Three branches (the ``explicit``
    case is unreachable here — a valid marker means self_env resolved
    and we never enter the refusal path).
    """
    if source == "opted-out":
        return (
            "self-env unresolved — operator explicitly opted out via "
            "ENSEMBLE_SELF_ENV=0|false|no|off (case-insensitive, "
            "whitespace-trimmed). Today's strict-marker contract preserved "
            "verbatim; actor tools refuse fail-closed. To re-enable: "
            "remove the opt-out and either set ENSEMBLE_SELF_ENV to "
            "dev|demo|live|sandbox (explicit) OR unset the marker so "
            "auto-derivation can resolve from launch evidence "
            "(frozen-binary + releases/ for sandbox; install-dir + "
            "matching POSTGRES_DB for live/demo; POSTGRES_DB=ensemble_dev "
            "for dev)."
        )
    if source == "ignored-garbage":
        return (
            "self-env unresolved — ENSEMBLE_SELF_ENV was set to a value "
            "that is neither dev|demo|live|sandbox nor an opt-out "
            "(0|false|no|off). The garbage value was IGNORED (a WARNING "
            "was logged with the raw value); auto-derivation found no "
            "signal. Actor tools refuse fail-closed. Fix: set "
            "ENSEMBLE_SELF_ENV to one of dev|demo|live|sandbox "
            "(explicit), unset it (auto-derive from launch evidence), "
            "OR set it to 0|false|no|off (opt-out of auto-derivation)."
        )
    # source == "auto-unresolved" — no marker, no opt-out, no signal
    return (
        "self-env unresolved (no ENSEMBLE_SELF_ENV marker, no opt-out, "
        "and no auto-derivation signal) — actor tools refuse fail-closed "
        "(S-31/D-FA2.3). Set ENSEMBLE_SELF_ENV=dev|demo|live|sandbox "
        "explicitly, OR opt in to auto-derivation by leaving "
        "ENSEMBLE_SELF_ENV unset and ensuring the launch evidence is "
        "unambiguous (frozen-binary + releases/ for sandbox; install-dir "
        "+ matching POSTGRES_DB for live/demo; POSTGRES_DB=ensemble_dev "
        "for dev). PORT-derivation is deliberately NOT attempted "
        "(D-FA2.3; multi-signal auto-derive supersedes it without "
        "single-signal fragility)."
    )


def _actor_env_gate(
    label: str, target_env: str | None
) -> tuple[str | None, Path | None, str | None]:
    """Actor-tool env checks in the D-FA2.4 order. Returns
    ``(self_env, install_dir, refusal)``.

    1. enum validation (invalid-target-env)
    2. staged-marker resolution — absent → env-marker-absent (S-31:
       ACTOR tools fail-closed; the read pair answers fail-open). The
       refusal hint is branched on ``_self_env_source()`` so the
       operator sees the right remediation for THEIR state (opt-out,
       garbage, or auto-unresolved).
    3. self-match (env-self-match) — BEFORE any live-gate logic, so a
       cross-env attempt can never reach the live branch.
    """
    if target_env is None or target_env not in VALID_ENVS:
        return None, None, _refusal(
            label,
            "invalid-target-env",
            f"target_env must be one of {'|'.join(VALID_ENVS)} (got '{target_env}').",
        )
    self_env = _self_env_marker()
    if self_env is None:
        return None, None, _refusal(
            label,
            "env-marker-absent",
            _env_marker_absent_hint(_self_env_source()),
        )
    if target_env != self_env:
        return None, None, _refusal(
            label,
            "env-self-match",
            f"target_env={target_env} but self-env={self_env}. Tools cannot "
            "target a different environment than the running daemon "
            "(hard constraint §3).",
        )
    return self_env, _resolve_install_dir(self_env), None


def _launcher_state_values(install_dir: Path | None) -> dict[str, str]:
    """Parse ``.launcher-state`` (key=value; corrupt lines ignored — launcher
    semantics: corrupt → defaults, never fatal)."""
    if install_dir is None:
        return {}
    sp = install_dir / ".launcher-state"
    try:
        if not sp.is_file():
            return {}
        values: dict[str, str] = {}
        for line in sp.read_text(encoding="utf-8").splitlines():
            if "=" in line:
                key, _, value = line.partition("=")
                values[key.strip()] = value.strip()
        return values
    except OSError:
        return {}


_LAUNCHER_BUDGET_MAX_CRASHES = 5     # launcher.sh BUDGET_MAX_CRASHES
_LAUNCHER_BUDGET_WINDOW_S = 600      # launcher.sh BUDGET_WINDOW_S
_LAUNCHER_CLEAN_EXITS = {"0", "75", "78"}


def _burst_abort_latched(install_dir: Path | None) -> bool:
    """Is the launcher in the burst-abort hold (exit-1 latch)? Signature
    (launcher.sh budget_tick abort branch): crash_count > 5 within the
    fresh 600s window AND last_exit is a crash-class code (not 0/75/78).
    A restart would zero the uptime and reset the burst budget — masking
    the failure (§5 interlock 6) — so it is refused."""
    values = _launcher_state_values(install_dir)
    count = values.get("crash_count", "")
    last_exit = values.get("last_exit", "")
    window = values.get("window_start", "")
    if not count.isdigit() or not last_exit.lstrip("-").isdigit():
        return False
    if int(count) <= _LAUNCHER_BUDGET_MAX_CRASHES:
        return False
    if last_exit in _LAUNCHER_CLEAN_EXITS:
        return False
    if window.isdigit() and int(window) > 0:
        age = int(datetime.now(tz=timezone.utc).timestamp()) - int(window)
        if age > _LAUNCHER_BUDGET_WINDOW_S:
            return False  # window aged out — no longer the latch hold
    return True


def _rollback_count_24h(journal: dict[str, Any] | None) -> int | None:
    """Sliding-window rollback count — mirror of lib.sh
    ``journal_rollback_count_24h`` (window anchored at the LAST rollback;
    window_start >24h old → 0; empty/null window → 0; unparseable non-null
    window keeps the stored count — the conservative direction)."""
    if not isinstance(journal, dict):
        return None
    counts = journal.get("rollback_window_count")
    if not isinstance(counts, dict):
        return None
    raw = counts.get("24h")
    try:
        count = int(raw)
    except (TypeError, ValueError):
        return None
    wstart = counts.get("window_start")
    if not isinstance(wstart, str) or not wstart or wstart == "null":
        return 0
    started = parse_iso_utc(wstart)
    if started is not None:
        age = (datetime.now(tz=timezone.utc) - started).total_seconds()
        if age >= 86400:
            return 0
    return count


# L4 (tidier, P2.3 final batch): the rank tuple is parameterized — ONE
# shape on every return path: (rank, int-segments, tag); rank 2 the plain
# fully-numeric dot tags, rank 1 the "v"-prefixed numeric dot tags (keyed
# on the segments AFTER the "v"), rank 0 the lexical () fallback.
def _version_sort_key(tag: str) -> tuple[int, tuple[int, ...], str]:
    """Sort key for release tags — semantic (numeric dot-segments) where
    parseable, lexical fallback otherwise (N6, P2.3 B3.5: the old
    ``sorted()[-1]`` lexical pick made 1.2.9 beat 1.2.10).

    ONE tuple shape ``(rank, int-segments, tag)`` on every return path,
    three ranks (v0.33.15: the old union-of-two-shapes key let the "v"
    prefix defeat the parser — every house release tag starts with "v",
    so ALL of them fell to the lexical rank and the lexically-greatest
    won: ``v0.33.9`` beat ``v0.33.13``, naming a release OLDER than live
    and authorising the very downgrade the rule refuses). Rank 2: plain
    fully-numeric dot tags (``1.2.10``) compared as a tuple of ints;
    rank 1: "v"-prefixed decimal-digit (int()-parseable) dot tags (``v0.33.13``) compared
    numerically on the segments AFTER the "v"; rank 0: everything else
    in plain lexical order. A plain numeric tag outranks its v-prefixed
    sibling (``1.2.3`` > ``v1.2.3``), so a stray ``v1.2.3``/``1.2.3-rc1``
    directory can never outrank a plain numeric release; different
    lengths compare prefix-first (``1.2`` < ``1.2.0`` < ``1.2.10``).
    """
    parts = tag.split(".")
    if tag.startswith("v"):
        body = tag[1:].split(".")
        if all(p.isdecimal() for p in body):
            return (1, tuple(int(p) for p in body), tag)
    elif all(p.isdigit() for p in parts):
        return (2, tuple(int(p) for p in parts), tag)
    return (0, (), tag)


def _cooldown_state(journal: dict[str, Any] | None) -> str:
    """'clear' | 'active-until=<iso>' — FAIL CLOSED (lib.sh M3): a
    present-but-unparseable cooldown_until counts as ACTIVE; only an
    explicit null/absent field is clear."""
    if not isinstance(journal, dict):
        return "unknown"
    until = journal.get("cooldown_until")
    if until is None or until == "null":
        return "clear"
    ts = parse_iso_utc(until)
    if ts is None:
        return "active-until=<unparseable> (fail-closed, ADR-005 anti-flapping)"
    if datetime.now(tz=timezone.utc) < ts:
        return f"active-until={until}"
    return "clear"


def _target_release_state(
    install_dir: Path | None, version: str
) -> tuple[str, dict[str, Any]]:
    """(status, manifest) with status in
    {"ok", "target-not-staged", "manifest-unsafe", "target-quarantined"}
    (manifest empty unless ok/partial)."""
    if install_dir is None:
        return "target-not-staged", {}
    rel_dir = install_dir / "releases" / version
    if not rel_dir.is_dir():
        return "target-not-staged", {}
    manifest: dict[str, Any] = {}
    mp = rel_dir / "manifest.json"
    try:
        loaded = json.loads(mp.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            manifest = loaded
    except (OSError, json.JSONDecodeError):
        manifest = {}
    if not manifest:
        return "manifest-unsafe", {}
    rb = manifest.get("rollback_safe")
    if rb is not True and str(rb).strip().lower() != "true":
        return "manifest-unsafe", manifest
    return "ok", manifest


def _in_flight_state(journal: dict[str, Any] | None) -> dict[str, Any] | None:
    if isinstance(journal, dict) and isinstance(journal.get("in_flight"), dict):
        return journal["in_flight"]
    return None


def _reclaim_orphaned_txn(
    install_dir: Path,
    journal: dict[str, Any] | None,
    actor: str,
) -> dict[str, Any] | None:
    """D1 (2026-11-11): dispose an ORPHANED txn before the busy-check
    refuses — the tool lane's half of the ONE reclaim mechanism.

    The busy-check used to refuse FOREVER on a dead pre-flip txn (the
    2026-11-11 starvation): the tool lane refused, the daemon-side sweep
    never disposed it, and only the shell preflight cleared it. The
    predicate + the claim-before-adopt disposal live in
    ``daemon.tools.upgrade_journal`` (``txn_is_reclaimable`` /
    ``reclaim_stale_txn``) — the shell lane's comp3 FAST PATH rule, mirrored
    exactly; the daemon sweep calls the SAME two helpers. There is no
    third, divergent copy.

    Returns the (possibly refreshed) journal. A LIVE txn — live owner or
    fresh heartbeat — is never touched: the helper returns the journal
    unchanged and the caller refuses as before (fail-closed, no silent
    double-promote window).
    """
    if not isinstance(journal, dict):
        return journal
    if not isinstance(journal.get("in_flight"), dict):
        return journal
    try:
        note = uj.reclaim_stale_txn(install_dir, actor=actor)
    except Exception as exc:  # noqa: BLE001 — a janitor never gates the arm
        logger.warning(
            "%s: reclaim_stale_txn failed for %s: %s — continuing on journal "
            "read status",
            actor,
            install_dir,
            exc,
        )
        return journal
    if not note:
        return journal
    logger.info("%s: %s", actor, note)
    fresh, _status = _journal_read(install_dir)
    return fresh if fresh is not None else journal


def _resolve_scripts_dir(install_dir: Path | None) -> Path | None:
    """Locate the P2.1 pipeline scripts (``lib.sh`` + payloads). Order:
    (1) explicit ``ENSEMBLE_UPGRADE_SCRIPTS_DIR`` (drills/ops) —
    ``expanduser().resolve()``d to an ABSOLUTE path (W5, 2026-11-11: the
    executor runs with ``cwd=install_dir`` — upgrade_journal Popen — so a
    daemon-CWD-relative override would diverge between the gate's decision,
    the arm marker, and the payload's own resolution); (2) the
    repo checkout this module lives in (source-mode daemons — the frozen
    binary does not carry scripts/); (3) ``<install_dir>/scripts/upgrade``
    (if a future release stages them). Armed execution without a resolvable
    scripts dir refuses ``executor-scripts-unavailable`` (fail-closed).

    A RESOLUTION ERROR (OSError/RuntimeError — e.g. an unexpandable ``~``
    with no resolvable home) PROPAGATES to the caller, which turns it into
    a clean ``scripts-dir-unresolvable`` refusal (fail-closed). There is
    deliberately NO raw-override fallback: it would silently re-open the
    daemon-CWD-vs-executor-CWD divergence this resolution closes, and a
    daemon has no valid use for a relative override."""
    candidates: list[Path] = []
    override = os.environ.get("ENSEMBLE_UPGRADE_SCRIPTS_DIR", "").strip()
    if override:
        candidates.append(Path(override).expanduser().resolve())
    try:
        candidates.append(Path(__file__).resolve().parents[2] / "scripts" / "upgrade")
    except (IndexError, OSError):
        pass
    if install_dir is not None:
        candidates.append(install_dir / "scripts" / "upgrade")
    for cand in candidates:
        try:
            if (cand / "lib.sh").is_file():
                return cand
        except OSError:
            continue
    return None


async def _busy_advisory(manager: "InstanceManager", instance_id: str) -> str:
    """D-FA5.2: ``has_instance_busy`` reported in every actor result but
    NEVER gates — an env wedged busy would deadlock upgrades forever;
    checkpoint resume is the correctness net."""
    try:
        repo = getattr(manager, "_task_repo", None)
        if repo is None or not hasattr(repo, "has_instance_busy"):
            return "busy-check=unavailable (task repository not wired)"
        busy = await asyncio.to_thread(repo.has_instance_busy, instance_id)
        if busy:
            return (
                "busy-check=BUSY (live tasks exist — restart proceeds; in-flight "
                "work resumes from checkpoints, D-FA5.2)"
            )
        return "busy-check=idle"
    except Exception as exc:  # advisory only — never blocks
        return f"busy-check=unavailable ({type(exc).__name__})"


def _set_execution_marker(manager: "InstanceManager", instance_id: str, spec: dict[str, Any]) -> bool:
    """Arm the in-memory post-turn trigger marker (D-FA1.4). The DURABLE
    state is the journal pending_op (written before the tool returns);
    this marker only tells the post-graph callback to fire the daemonized
    executor at exact turn-end. Best-effort: a lost marker degrades to the
    fallback (bounded waiter / boot sweep) — latency, never silent loss."""
    setter = getattr(manager, "set_pending_system_execution", None)
    if not callable(setter):
        logger.warning(
            "upgrade_tools: manager lacks set_pending_system_execution — "
            "post-turn trigger unavailable (fallback: manual restart.sh / boot sweep)"
        )
        return False
    setter(instance_id, spec)
    return True


def _live_gate_summary(label: str, factor_failures: list[str]) -> str:
    return _refusal(
        label,
        factor_failures[0],
        "; ".join(factor_failures) if factor_failures else "3-factor gate failed",
    )


async def _empress_restart_flag_verdict() -> tuple[Any, bool, str, str]:
    """The Empress flag verdict for the restart lane.

    Returns ``(state, ok, token, detail)``: ``ok`` False means the verdict
    REFUSES, and ``token`` is the machine-readable refusal token
    (``empress-lovely-care-unreadable`` / ``empress-lovely-care-off``).

    The verdict REPLACES the provenance verdict on this basis (council C5):
    the operator-set flag is the authorization, so the provenance gate
    neither applies nor runs.
    """
    from daemon.services import empress_lovely_care

    state = empress_lovely_care.cached_flag_state()
    if state.detail == "cold":
        state = await empress_lovely_care.is_empress_lovely_care_enabled()
    if state.source == empress_lovely_care.SOURCE_UNREADABLE:
        return (
            state,
            False,
            "empress-lovely-care-unreadable",
            "the Empress_Lovely_Care flag could not be resolved — refusing "
            "fail-closed (the restart needs an ARMED flag)",
        )
    if not state.enabled:
        return (
            state,
            False,
            "empress-lovely-care-off",
            "Empress_Lovely_Care is not armed — the restart is authorized by the "
            "operator's flag only (arm it in the env file with "
            "Empress_Lovely_Care=true or over the operator route)",
        )
    return (state, True, "empress-lovely-care-flag", f"flag source={state.source}")


def _empress_restart_subcap(install_dir: Path) -> tuple[bool, str]:
    """The Empress restart sub-cap — the journal-durable bound.

    Counts the Empress-basis restarts (kind="restart") in the SAME journal
    window as the promote bound: <= RESTART_MAX_PER_6H inside the 6h
    window AND <= RESTART_MAX_PER_24H inside the 24h window. The GLOBAL
    restart budget (<=3/24h) remains the OUTER brake — a promote's own
    restart counts against it too.
    """
    from daemon.services import empress_lovely_care

    short_s = empress_lovely_care.PROMOTE_WINDOW_SHORT_H * 3600
    long_s = empress_lovely_care.PROMOTE_WINDOW_LONG_H * 3600
    count_short = uj.empress_lovely_care_budget_count(install_dir, "restart", short_s)
    count_long = uj.empress_lovely_care_budget_count(install_dir, "restart", long_s)
    ok = (
        count_short < empress_lovely_care.RESTART_MAX_PER_6H
        and count_long < empress_lovely_care.RESTART_MAX_PER_24H
    )
    return ok, (
        f"empress restarts_window=6h:{count_short}/"
        f"{empress_lovely_care.RESTART_MAX_PER_6H} "
        f"24h:{count_long}/{empress_lovely_care.RESTART_MAX_PER_24H}"
    )


async def _empress_promote_gate(
    *,
    label: str,
    install_dir: Path,
    version: str,
    releases: list[Any],
    cur_ver: str | None,
    quarantined_list: list[str],
    explicit_version: bool,
) -> tuple[Any, str | None]:
    """The Empress promote gate — the refusal lives HERE, in the tool's gate.

    Returns ``(flag_state, refusal_text)``: on success the state is the
    resolved flag and the refusal is ``None``; on a refusal the state is
    ``None`` and the refusal is the rendered ``_refusal(...)`` string.

    The conjuncts (council C1):
    1. the FLAG, per consult — unreadable refuses fail-closed, OFF
       refuses (the refusal is at CALL time, not only at the row
       reconcile);
    2. the TARGET RULE — the newest staged-not-current release ONLY; an
       explicit version that is not that newest refuses (no autonomous
       downgrades);
    3. the TARGET STATE — staged + manifest-safe + rollback-safe
       (``_target_release_state`` reports ``ok`` for exactly that; it is
       NOT "gate-verified" — the ceremony gates run unchanged inside
       promote.sh);
    4. the BOUNDS — journal-durable, counted over Empress-basis arms
       ONLY, over a trailing 6h AND a 24h window.

    Every EXISTING rail (the 10-min arm window, the promote cooldown,
    the in-flight txn, the rollback-24h cap) binds ON TOP of this gate,
    unchanged, for every basis.
    """
    from daemon.services import empress_lovely_care

    state = empress_lovely_care.cached_flag_state()
    if state.detail == "cold":
        state = await empress_lovely_care.is_empress_lovely_care_enabled()
    if state.source == empress_lovely_care.SOURCE_UNREADABLE:
        return None, _refusal(
            label,
            "empress-lovely-care-unreadable",
            "the Empress_Lovely_Care flag could not be resolved — refusing "
            "fail-closed (the arm needs an ARMED flag).",
        )
    if not state.enabled:
        return None, _refusal(
            label,
            "empress-lovely-care-off",
            "Empress_Lovely_Care is not armed — the promote arm is authorized by "
            "the operator's flag only (arm it in the env file with "
            "Empress_Lovely_Care=true or over the operator route).",
        )
    # TARGET RULE (C1-cond-3): the newest staged-not-current release ONLY.
    staged_versions = [
        r.name
        for r in releases
        if r.name != cur_ver and r.name not in quarantined_list
    ]
    if not staged_versions:
        return None, _refusal(
            label,
            "empress-lovely-care-target-not-staged",
            "no staged-but-not-current release resolves — there is nothing "
            "for the Empress basis to promote.",
        )
    newest = max(staged_versions, key=_version_sort_key)
    if version != newest:
        return None, _refusal(
            label,
            "empress-lovely-care-explicit-target-refused",
            f"the Empress basis promotes the NEWEST staged-not-current "
            f"release only ({newest}); this call named {version!r}"
            + (
                " (an explicit version that is not the newest)"
                if explicit_version
                else ""
            )
            + " — no autonomous downgrade.",
        )
    # STAGED + manifest-safe + rollback-safe (Y8): "ok" is exactly that.
    tstate, _manifest = _target_release_state(install_dir, version)
    if tstate != "ok":
        return None, _refusal(
            label,
            "empress-lovely-care-target-not-staged",
            f"the target release state is {tstate!r} — the Empress basis "
            "promotes a staged, manifest-safe, rollback-safe release only.",
        )
    # BOUNDS (C1-cond-4): journal-durable, over Empress-basis arms ONLY.
    short_s = empress_lovely_care.PROMOTE_WINDOW_SHORT_H * 3600
    long_s = empress_lovely_care.PROMOTE_WINDOW_LONG_H * 3600
    count_short = uj.empress_lovely_care_budget_count(install_dir, "promote", short_s)
    count_long = uj.empress_lovely_care_budget_count(install_dir, "promote", long_s)
    if (
        count_short >= empress_lovely_care.PROMOTE_MAX_PER_6H
        or count_long >= empress_lovely_care.PROMOTE_MAX_PER_24H
    ):
        return None, _refusal(
            label,
            "empress-lovely-care-budget-exhausted",
            f"the Empress promote allowance is exhausted "
            f"(6h: {count_short}/{empress_lovely_care.PROMOTE_MAX_PER_6H}, "
            f"24h: {count_long}/{empress_lovely_care.PROMOTE_MAX_PER_24H}) — the "
            "bound is journal-durable and counts Empress-basis arms only.",
        )
    return state, None


def create_upgrade_tools(
    manager: "InstanceManager",
    current_instance_id: str,
    agent_id: str = "",
    agent_tag: str | None = None,
) -> list:
    """Create the system_upgrade category's 4-tool surface: the read pair
    (``release_info``, ``upgrade_status``) + the actor pair
    (``system_restart``, ``system_upgrade``).

    Args:
        manager: The :class:`InstanceManager` instance. The read pair uses
            it only for the daemon's own serving port (self-probe); the
            actor tools additionally rely on three manager interactions —
            ``set_pending_system_execution`` (in-memory post-turn trigger
            marker, best-effort), ``_task_repo.has_instance_busy``
            (advisory busy check, never gates), and the
            ``_user_origin_windows`` dict (live 3-factor gate reads).
            No durable manager state is mutated; journal + lock on disk
            carry the durability.
        current_instance_id: Owning instance identifier (audit logging).
        agent_id: Caller's agent identifier (audit logging; the tool surface
            is unchanged for all agents — gating happens via tools.allow).
        agent_tag: Caller's version tag. Accepted but unused by the tool
            bodies — kept so instance.py wiring stays stable across agent
            versions (removal is tracked in the P2.3 ledger).

    Returns:
        ``[release_info, upgrade_status, system_restart, system_upgrade]``.
    """

    @register_tool_category("system_upgrade")
    @tool
    async def release_info(
        target_env: Literal["dev", "demo", "live", "sandbox"] | None = None,
        section: Literal["releases", "current", "journal", "changelog", "user-origin", "all"] = "all",
        version: str | None = None,
    ) -> str:
        """Read-only release/upgrade pipeline snapshot for THIS daemon's environment. Use tool_help("release_info") for details."""
        try:
            self_env = _self_env_marker()  # resolved ONCE per invocation
            refusal = _check_target_env("release_info", target_env, self_env)
            if refusal:
                return refusal

            install_dir = _resolve_install_dir(self_env)
            journal, journal_status = _journal_read(install_dir)
            releases = _scan_releases(install_dir, journal)
            port = _self_port(manager)

            lines: list[str] = [f"RELEASE INFO — env={_env_display(self_env)}"]
            if section == "all":
                lines.append(_marker_line(self_env))
                lines.append(_env_triple_line(self_env, install_dir, port))

            # unknown-version guard (§2.3: "Error: release_info — unknown section/version")
            if version is not None:
                known = [r.name for r in releases if r.is_release]
                if version not in known:
                    return (
                        f"Error: release_info — unknown version '{version}' "
                        f"(known releases: {', '.join(known) if known else 'none'})"
                    )

            async def _current_block(include_journal: bool = True) -> list[str]:
                block: list[str] = []
                target, note = _current_symlink(install_dir)
                if target is not None:
                    block.append(
                        f"current={target.rsplit('/', 1)[-1]} "
                        f"(via {_CURRENT_SOURCE_LABEL} → {target})"
                    )
                else:
                    block.append("current symlink: none")
                if note:
                    block.append(f"current: WARNING — {note}")
                # The releases/current ALIAS is a SECOND pointer — report it
                # on its own line so the display names BOTH pointers and
                # never implies the "current=" line came from the alias
                # (relcur-pointer M3).
                raw_current = journal.get("current") if isinstance(journal, dict) else None
                journal_current = (
                    raw_current if isinstance(raw_current, str) and raw_current else None
                )
                alias_line, alias_note = _alias_pointer_status(
                    install_dir, journal_current
                )
                if alias_line:
                    block.append(alias_line)
                if alias_note:
                    block.append(f"alias: WARNING — {alias_note}")
                if include_journal and isinstance(journal, dict):
                    block.append(
                        f"journal: current={journal.get('current')} "
                        f"previous={journal.get('previous')} "
                        f"in-flight={_in_flight_summary(journal)}"
                    )
                livez = await _probe_self(manager, "/livez")
                if livez.kind == _PROBE_OUTCOME_ANSWERED and livez.payload is not None:
                    running_ver = livez.payload.get("version", "(no version field)")
                    block.append(f"daemon :{port} /livez version={running_ver}")
                    # version smoke (status.sh parity) — only when a current
                    # release + its manifest binary_version are readable.
                    cur_name = target.rsplit("/", 1)[-1] if target else None
                    want = None
                    for r in releases:
                        if r.is_release and r.name == cur_name and r.manifest:
                            want = r.manifest.get("binary_version")
                    if want is not None:
                        if running_ver == want:
                            block.append(f"version smoke: OK ({running_ver} == manifest binary_version)")
                        else:
                            block.append(
                                f"version smoke MISMATCH: running={running_ver} "
                                f"manifest={want} (D2/ADR-027)"
                            )
                    readyz = await _probe_self(manager, "/readyz")
                    if readyz.kind == _PROBE_OUTCOME_ANSWERED and readyz.payload is not None:
                        block.append(
                            f"daemon :{port} /readyz status={readyz.payload.get('status', '?')} "
                            f"reasons={_readyz_reasons(readyz.payload)}"
                        )
                    else:
                        block.append(f"daemon :{port} /readyz: {_probe_outcome_render(readyz)}")
                else:
                    block.append(
                        f"daemon :{port if port is not None else '?'} /livez: "
                        f"{_probe_outcome_render(livez)}"
                    )
                block.append(_launcher_state(install_dir))
                return block

            def _releases_block() -> list[str]:
                if install_dir is None:
                    return ["releases: none (no staged install dir — dev repo checkout or unresolved env)"]
                if not releases:
                    return ["releases: none (install dir not in staged mode)"]
                return ["releases:"] + [_format_release_line(r) for r in releases]

            def _journal_block(with_raw: bool) -> list[str]:
                block: list[str] = []
                jp = (
                    str(install_dir / "releases" / "state.json")
                    if install_dir is not None
                    else "(no install dir)"
                )
                if journal_status == "ok":
                    block.append(
                        f"journal: current={journal.get('current')} "  # type: ignore[union-attr]
                        f"previous={journal.get('previous')} "  # type: ignore[union-attr]
                        f"in-flight={_in_flight_summary(journal)} "
                        f"{_rollback_window_summary(journal)} "
                        f"quarantine={journal.get('quarantined') or []}"  # type: ignore[union-attr]
                    )
                    tail = _history_tail(journal, 10)
                    if tail:
                        block.append("journal history (last 10):")
                        block.extend(tail)
                    if with_raw:
                        block.append(f"journal (raw, {jp}):")
                        block.append(json.dumps(journal, indent=2, sort_keys=False))
                elif journal_status == "absent":
                    block.append(f"journal: none at {jp} (staged mode not initialized — run stage.sh)")
                elif journal_status == "no-install-dir":
                    block.append("journal: none (no staged install dir — dev repo checkout or unresolved env)")
                else:
                    block.append(
                        f"journal at {jp} is {'EMPTY' if journal_status == 'torn' else 'UNREADABLE'}"
                        " (torn write?) — treat as halt-for-human (pipeline "
                        "mutations will refuse); read tools report only"
                    )
                block.append(_lock_state(install_dir))
                return block

            def _changelog_block() -> list[str]:
                # The P2.1 manifest schema has NO changelog text field
                # (identity fields only — stage.sh manifest writer). §2.3's
                # changelog section therefore degrades to the per-release
                # manifest identity summary; no content is invented.
                block: list[str] = [
                    "changelog: (no changelog text field exists in the P2.1 "
                    "manifest schema — showing manifest identity fields per release)"
                ]
                selected = [r for r in releases if r.is_release]
                if version is not None:
                    selected = [r for r in selected if r.name == version]
                if not selected:
                    block.append("  (no releases to summarize)")
                for r in selected:
                    m = r.manifest
                    if m:
                        block.append(
                            f"  {r.name} — binary_version={m.get('binary_version', '?')} "
                            f"staged_at={m.get('staged_at', '?')} "
                            f"rollback_safe={str(m.get('rollback_safe', '?')).lower()} "
                            f"known_schema_gen={m.get('known_schema_gen', '?')} "
                            f"contains_contract_phase={str(m.get('contains_contract_phase', '?')).lower()}"
                        )
                    else:
                        block.append(f"  {r.name} — {r.manifest_error or 'no manifest'}")
                return block

            def _user_origin_block() -> list[str]:
                # User-origin drift probe (verdict §4 hardening — the W1
                # anomaly: no operator-facing surface warned that a source
                # id like "my-discord-bot" couldn't arm the gate). Chosen
                # over a startup probe because (a) it surfaces at the
                # operator's decision point — the upgrade ceremony — where
                # the information is actionable, and (b) adapters register
                # asynchronously after boot (autostart delay), so a startup
                # probe would race registration and mostly report empty.
                # CONSUMES classify_user_origin — no second classification
                # lives here.
                block: list[str] = []
                registry = getattr(manager, "source_registry", None)
                listing = None
                if registry is not None:
                    try:
                        candidate = registry.list_adapters()
                        listing = candidate if isinstance(candidate, list) else None
                    except Exception:
                        listing = None
                if not listing:
                    block.append(
                        "user-origin: sources registry unavailable/empty — "
                        'only exact "api" can arm the live-upgrade gate '
                        "(drift probe n/a)"
                    )
                    return block
                registry_get = registry.get
                arming: list[str] = []
                drift: list[str] = []
                chat_hints = ("telegram", "slack", "discord", "whatsapp")
                for info in listing:
                    if not isinstance(info, dict):
                        continue
                    sid = info.get("source_id")
                    st_value = getattr(info.get("source_type"), "value", info.get("source_type"))
                    arms, detail = uj.classify_user_origin(f"{sid}:probe", registry_get)
                    label = f"{sid!r} (source_type={st_value!r})"
                    if arms:
                        arming.append(label)
                    sid_l = str(sid).lower()
                    hinted = any(h in sid_l for h in chat_hints)
                    if hinted and not arms:
                        drift.append(
                            f"{label} — id looks like a chat platform but "
                            f"classification={detail!r}: does NOT arm"
                        )
                    elif not hinted and arms:
                        drift.append(
                            f"{label} — ARMS the live-upgrade gate despite a "
                            "non-obvious id (registry source_type decides, "
                            "not the name)"
                        )
                block.append(
                    f"user-origin: {len(arming)} registered source(s) can arm "
                    "the live-upgrade gate: "
                    + (", ".join(arming) if arming else "none")
                )
                if drift:
                    for d in drift:
                        block.append(f"user-origin DRIFT: {d}")
                else:
                    block.append(
                        "user-origin drift: none (classification matches "
                        "naive id expectation)"
                    )
                return block

            if section == "all":
                lines.extend(await _current_block(include_journal=False))
                lines.extend(_journal_block(with_raw=False))
                lines.extend(_releases_block())
                lines.extend(_changelog_block())
                lines.extend(_user_origin_block())
                lines.append(_upgrade_log_tail(install_dir))
            elif section == "current":
                lines.extend(await _current_block())
            elif section == "journal":
                lines.extend(_journal_block(with_raw=True))
                lines.append(_upgrade_log_tail(install_dir))
            elif section == "releases":
                lines.append(_env_triple_line(self_env, install_dir, port))
                lines.extend(_releases_block())
            elif section == "changelog":
                lines.extend(_changelog_block())
            elif section == "user-origin":
                lines.append(_env_triple_line(self_env, install_dir, port))
                lines.extend(_user_origin_block())
            else:
                return (
                    f"Error: release_info — unknown section '{section}' "
                    "(expected releases|current|journal|changelog|user-origin|all)"
                )
            return "\n".join(lines)
        except Exception as exc:  # never raise — structured error string
            logger.warning(
                "release_info failed for instance=%s: %s", current_instance_id, exc
            )
            return f"Error: release_info failed: {type(exc).__name__}: {exc}"

    release_info._full_doc_ = """\
Read-only snapshot of the staged release/upgrade pipeline for THIS
daemon's own environment (P2.1 scripts/upgrade/ pipeline state).

Args:
    target_env: Must equal the running daemon's own environment
        (dev|demo|live|sandbox). Omit to target self. The self-env
        resolves from the staged ``ENSEMBLE_SELF_ENV`` marker when
        present, or auto-derives from launch evidence otherwise
        (D-FA2.3 supersession, 2026-09-22 — frozen-binary + releases/
        for sandbox; install-dir + POSTGRES_DB cross-check for live/
        demo; dev-shape POSTGRES_DB for dev). Cross-env reads are
        REFUSED (env-self-match — reads are covered by the self-match
        rule, reviewer ruling 2026-08-22). When the self-env is
        unresolved (no marker, no opt-out via false, no auto-derive
        signal), only an omitted target_env or "dev" is accepted.
    section: One of:
        * "all" (default) — current + journal + releases + changelog +
          user-origin drift probe + upgrade.log tail.
        * "current" — current symlink (the INSTALL-ROOT ``current``, the
          pointer the launcher resolves), the ``releases/current`` alias
          status line (target / resolves-or-DANGLING / matches-journal),
          journal current/previous/in-flight,
          /livez + /readyz self-probes, version smoke vs the current
          manifest's binary_version, launcher state.
        * "journal" — full journal state incl. the raw releases/state.json,
          history tail, pipeline lock, cooldown/rollback-window counters,
          upgrade.log tail.
        * "releases" — releases/ inventory with per-release manifest
          summary (rollback_safe, known_schema_gen, binary_version,
          staged_at) + quarantine/pinned annotations; protocol artifacts
          (rollback.lock.d, .staging.*) are labelled, not listed as
          releases.
        * "changelog" — per-release manifest identity summary (the P2.1
          manifest has no changelog text field; nothing is invented).
        * "user-origin" — which registered sources can arm the live-upgrade
          gate + drift between naive id expectation and the registry-backed
          classification (verdict §4 hardening; consumes
          classify_user_origin — no second classification here).
    version: Optional specific release name (e.g. "1.2.3") — filters the
        changelog section / adds a release-detail focus. Unknown version →
        "Error: release_info — unknown version ...".

Returns:
    Line-oriented, LLM-friendly text (status.sh-parity fields: resolved
    env triple, journal state, releases inventory, current symlink,
    pipeline lock, /livez version + version smoke). Refusals are
    "Error: release_info REFUSED — reason=..." strings. The tool NEVER
    mutates anything: no signals, no locks, no journal writes, no
    non-self network access.
"""

    @register_tool_category("system_upgrade")
    @tool
    async def upgrade_status(
        target_env: Literal["dev", "demo", "live", "sandbox"] | None = None,
        run_id: str | None = None,
        tail: int = 20,
        section: Literal["status", "restarts"] = "status",
    ) -> str:
        """Poll a pipeline run for THIS daemon's environment: in-flight phase, journal tail, terminal outcome — or section="restarts" for the restart audit ledger. Use tool_help("upgrade_status") for details."""
        try:
            self_env = _self_env_marker()  # resolved ONCE per invocation
            refusal = _check_target_env("upgrade_status", target_env, self_env)
            if refusal:
                return refusal

            install_dir = _resolve_install_dir(self_env)
            journal, journal_status = _journal_read(install_dir)
            port = _self_port(manager)

            # agent-restart §6.3 — the restart-audit query surface reuses
            # this tool (a NEW tool was rejected: privileged-category
            # registration + duplicated machinery). Read-only; filters
            # run_id/outcome/since/tail over restart_audits.
            if section == "restarts":
                if install_dir is None:
                    return (
                        "Error: upgrade_status REUSED — reason=no-staged-install: "
                        "no staged install dir resolves for this env (no "
                        "restart audit ledger to read)."
                    )
                try:
                    uj.ensure_extensions(install_dir)
                    audits = uj.journal_read(install_dir).get("restart_audits")
                except (JournalTorn, OSError) as exc:
                    return (
                        f"Error: upgrade_status failed: journal unavailable "
                        f"({type(exc).__name__}: {exc})"
                    )
                if not isinstance(audits, dict) or not audits:
                    return (
                        "RESTART AUDIT — env="
                        f"{self_env or '?'}  (n=0, showing 0)\n"
                        "no restart audit rows recorded yet"
                    )
                rows = sorted(
                    (r for r in audits.values() if isinstance(r, dict)),
                    key=lambda r: str(r.get("armed_at", "")),
                    reverse=True,
                )
                if run_id:
                    rows = [r for r in rows if r.get("run_id") == run_id]
                rows = rows[: max(1, min(tail, 100))]
                lines = [
                    f"RESTART AUDIT — env={self_env or '?'}  "
                    f"(n={len(rows)}, showing {len(rows)})",
                    "when | who | reason | outcome | overrides",
                ]
                for r in rows:
                    ov = r.get("overrides") or []
                    ov_frag = (
                        "; ".join(
                            f"{o.get('key')}: {o.get('live_before')}→"
                            f"{o.get('db_value')} ({o.get('status', '?')})"
                            for o in ov
                            if isinstance(o, dict)
                        )
                        or "none"
                    )
                    tok = r.get("refusal_token")
                    outcome = str(r.get("outcome", "unknown"))
                    if tok:
                        outcome = f"{outcome} ({tok})"
                    lines.append(
                        f"{r.get('armed_at', '?')} | "
                        f"{r.get('arming_agent_id') or '?'}/"
                        f"{str(r.get('arming_instance_id', ''))[:8]} | "
                        f"{r.get('reason', '?')} | {outcome} | {ov_frag}"
                    )
                return "\n".join(lines)
            tail = max(1, min(int(tail), 100))
            lock_run_id = journal_lock_run_id(install_dir)

            lines: list[str] = [f"UPGRADE STATUS — env={_env_display(self_env)}"]

            # run_id correlation (§2.4 / D-FA1.1 — run_id is the cross-death
            # join key). Sources: the active pipeline lock directory, the
            # Dispatch-B pending_op record, and in_flight.run_id (tool-armed
            # restart txns carry it). A run_id that matches nothing is an
            # error + latest-state fallback rather than a fabricated run view.
            pending_op_json = (
                journal.get("pending_op") if isinstance(journal, dict) else None
            )
            pending_run_id = (
                pending_op_json.get("run_id")
                if isinstance(pending_op_json, dict)
                else None
            )
            in_flight_run_id = (
                journal.get("in_flight", {}).get("run_id")
                if isinstance(journal, dict) and isinstance(journal.get("in_flight"), dict)
                else None
            )
            run_note = None
            if run_id is not None and run_id not in {
                lock_run_id,
                pending_run_id,
                in_flight_run_id,
            }:
                # Terminated-run UX (review nit #8): a finished run's
                # terminal event names its run_id in the history detail —
                # the run IS known, just no longer active. Soften the note
                # instead of crying "unknown run_id" at a completed run.
                history = journal.get("history") if isinstance(journal, dict) else None
                run_in_history = isinstance(history, list) and any(
                    isinstance(e, dict) and run_id in str(e.get("detail", ""))
                    for e in history
                )
                if run_in_history:
                    run_note = (
                        f"run_id={run_id} not active — terminal events in "
                        "tail below (the run completed; its journal record "
                        "is historical)"
                    )
                else:
                    run_note = (
                        f"Error: upgrade_status — unknown run_id={run_id}: no pipeline "
                        "lock, pending-op, or journal record matches this run id "
                        "(latest self-env state follows)"
                    )

            in_flight = journal.get("in_flight") if isinstance(journal, dict) else None

            if isinstance(in_flight, dict):
                started = parse_iso_utc(in_flight.get("started_at"))
                if started is not None:
                    elapsed = int((datetime.now(tz=timezone.utc) - started).total_seconds())
                    elapsed_txt = f"{elapsed}s"
                else:
                    elapsed_txt = "unknown (unparseable started_at — fail-closed display)"
                flipped = str(in_flight.get("flipped", "?")).lower() == "true"
                phase = "post-flip (gating/soak)" if flipped else "pre-flip"
                lines.append(
                    f"txn=IN-FLIGHT kind={in_flight.get('kind', '?')} "
                    f"target={in_flight.get('target', '?')} "
                    f"started={in_flight.get('started_at', '?')} elapsed={elapsed_txt} "
                    f"owner_pid={in_flight.get('owner_pid', '?')} phase={phase}"
                )
                lines.append(
                    f"run: {lock_run_id or in_flight_run_id or 'no run-id recorded'}"
                )
                if isinstance(pending_op_json, dict):
                    lines.append(
                        f"pending-op: run_id={pending_run_id} kind={pending_op_json.get('kind')} "
                        f"target={pending_op_json.get('target')} armed_at={pending_op_json.get('armed_at')} "
                        f"trigger={pending_op_json.get('trigger')} owner_kind={pending_op_json.get('owner_kind')}"
                    )
                lines.append(_lock_state(install_dir))
                lines.append(_rollback_window_summary(journal))
                hist = _history_tail(journal, tail)
                if hist:
                    lines.append(f"journal tail (last {len(hist)}):")
                    lines.extend(hist)
                if run_id is not None and run_id in {lock_run_id, in_flight_run_id}:
                    lines.append(f"run_id={run_id} matches the active pipeline run")
                lines.append(_upgrade_log_tail(install_dir, lines=min(tail, 50)))
                lines.append(
                    "next: terminal outcome lands in journal history as "
                    "commit/rollback/halt; poll again (same run_id) or read "
                    "release_info(section=journal)"
                )
            else:
                event_key, last_entry = _terminal_outcome(journal)
                if journal_status == "ok" and event_key is None:
                    # v0.15.3 P1 Item 5: history exists but carries NO
                    # terminal-class event (e.g. nonce_consumed only — the
                    # arm completed, the executor has not reported). NOT
                    # terminal — say so instead of masquerading.
                    lines.append(
                        "PENDING — no terminal journal event yet "
                        "(awaiting executor; nonce_consumed and other "
                        "transition events are not terminal)"
                    )
                    if isinstance(journal, dict):
                        lines.append(
                            f"current={journal.get('current')} previous={journal.get('previous')} "
                            f"{_rollback_window_summary(journal)}"
                        )
                elif journal_status == "ok" and event_key != "idle":
                    lines.append("TERMINAL")
                    if last_entry is not None:
                        lines.append(
                            f"outcome={_OUTCOME_LABELS.get(event_key, event_key)} "
                            f"last event: {last_entry.get('ts', '?')} "
                            f"{last_entry.get('event', '?')} — {last_entry.get('detail', '')}"
                        )
                    else:
                        lines.append(f"outcome={_OUTCOME_LABELS.get(event_key, event_key)}")
                    if isinstance(journal, dict):
                        lines.append(
                            f"current={journal.get('current')} previous={journal.get('previous')} "
                            f"{_rollback_window_summary(journal)}"
                        )
                        quar = journal.get("quarantined") or []
                        if quar:
                            lines.append(f"quarantine={quar}")
                elif journal_status == "ok":
                    lines.append("IDLE — no in-flight txn and no journal history events")
                    if isinstance(journal, dict):
                        lines.append(
                            f"current={journal.get('current')} previous={journal.get('previous')} "
                            f"{_rollback_window_summary(journal)}"
                        )
                elif journal_status == "absent":
                    lines.append(
                        "journal: none (staged mode not initialized — no runs recorded; "
                        "run stage.sh on a demo/sandbox install first)"
                    )
                elif journal_status == "no-install-dir":
                    lines.append(
                        "journal: none (no staged install dir — dev repo checkout or "
                        "unresolved env; no pipeline runs to poll)"
                    )
                else:
                    lines.append(
                        "journal is EMPTY/UNREADABLE (torn write?) — treat as "
                        "halt-for-human (pipeline mutations will refuse); reads report only"
                    )
                lines.append(_lock_state(install_dir))
                livez = await _probe_self(manager, "/livez")
                if livez.kind == _PROBE_OUTCOME_ANSWERED and livez.payload is not None:
                    lines.append(
                        f"daemon :{port} /livez version={livez.payload.get('version', '?')}"
                    )
                    readyz = await _probe_self(manager, "/readyz")
                    if readyz.kind == _PROBE_OUTCOME_ANSWERED and readyz.payload is not None:
                        lines.append(
                            f"daemon :{port} /readyz status={readyz.payload.get('status', '?')}"
                        )
                    else:
                        lines.append(
                            f"daemon :{port} /readyz: {_probe_outcome_render(readyz)}"
                        )
                else:
                    lines.append(
                        f"daemon :{port if port is not None else '?'} /livez: "
                        f"{_probe_outcome_render(livez)}"
                    )

            if run_note is not None:
                return run_note + "\n" + "\n".join(lines)
            return "\n".join(lines)
        except Exception as exc:  # never raise — structured error string
            logger.warning(
                "upgrade_status failed for instance=%s: %s", current_instance_id, exc
            )
            return f"Error: upgrade_status failed: {type(exc).__name__}: {exc}"

    upgrade_status._full_doc_ = """\
Poll the staged release/upgrade pipeline for THIS daemon's own
environment: the in-flight txn (kind, target, phase pre-flip/post-flip,
elapsed), journal history tail, pipeline lock, rollback-window/cooldown
counters, and — when no txn is in flight — the terminal outcome derived
from the last journal history event (committed / rolled-back / swept /
halted-for-human / quarantine / idle).

Args:
    target_env: Must equal the running daemon's own environment
        (dev|demo|live|sandbox). Omit to target self. Cross-env reads are
        REFUSED (env-self-match — reads included, reviewer ruling
        2026-08-22). Marker absent → only omitted or "dev" accepted.
    run_id: Optional pipeline run identifier (the cross-death join key
        returned by system_restart / system_upgrade). Correlated against
        the active pipeline lock directory (releases/rollback.lock.d/
        run_id), the journal pending_op record, and in_flight.run_id.
        A run_id matching nothing returns "Error: upgrade_status —
        unknown run_id=..." plus the latest self-env state as fallback.
        Default: latest state for self-env.
    tail: Journal history lines to include (default 20, clamped 1..100).
    section: "status" (default — the pipeline poller) or "restarts"
        (agent-restart §6.3 — the restart audit ledger: when | who |
        reason | outcome | overrides per restart_audits row, newest
        first; run_id filters, tail caps, refusal rows carry their
        refusal_token).

Returns:
    Line-oriented, LLM-friendly text. Refusals are
    "Error: upgrade_status REFUSED — reason=..." strings. The tool NEVER
    mutates: no signals, no locks, no journal writes; the optional
    /livez + /readyz probes hit ONLY the daemon's own serving port.
"""

    # ═══════════════════ ACTOR TOOLS (P2.2 Dispatch B) ═════════════════════

    @register_tool_category("system_upgrade")
    @tool
    async def system_restart(
        target_env: str,
        reason: str,
        user_confirmed: bool = False,
        mode: str = "graceful-now",
        nonce: str | None = None,
        dry_run: bool = True,
        authorize_by: Literal["provenance", "empress_lovely_care"] = "provenance",
    ) -> str:
        """Schedule an intentional restart of THIS daemon's environment (end-of-turn, health-gated). Use tool_help("system_restart") for details."""
        try:
            label = "RESTART"
            # D-FA2.4 order: enum checks first (mode + target_env)…
            if mode != "graceful-now":
                return _refusal(
                    label, "unknown-mode", "mode must be graceful-now."
                )
            self_env, install_dir, refusal = _actor_env_gate(label, target_env)
            if refusal:
                return refusal
            # The authorization basis (schema-additive; the DEFAULT path
            # stays byte-identical — the provenance gate remains the only
            # gate unless the flag's basis is explicitly requested).
            if authorize_by not in ("provenance", "empress_lovely_care"):
                return _refusal(
                    label,
                    "invalid-authorize-by",
                    f"authorize_by must be one of 'provenance'|'empress_lovely_care' "
                    f"(got {authorize_by!r}).",
                )
            empress_basis = authorize_by == "empress_lovely_care"
            if empress_basis and self_env != "live":
                # No silent basis downgrade: the flag basis exists for the
                # LIVE target only (council C5-cond-1) — demo/dev/sandbox
                # stay free on their own terms.
                return _refusal(
                    label,
                    "empress-lovely-care-live-only",
                    f"authorize_by='empress_lovely_care' applies to the LIVE target "
                    f"only (this daemon's env is {self_env!r}) — no silent "
                    "basis downgrade.",
                )
            # agent-restart §2.4 (supersedes A2): the LIVE outright
            # refusal is GONE. Live is provenance-gated (genuine-user
            # turn, direct OR inherited) + env-self-match + live-only
            # anti-flap rails; demo/dev/sandbox stay FREE (env-scope
            # column §4 — only rail (a) pipeline interlock and rail (d)
            # reason apply off-live, exactly as today).

            # Pipeline preconditions (armed + dry-run reporting). A torn or
            # absent journal is DISTINCT from no-install-dir (review nit
            # #11): the install dir resolves but the journal cannot be
            # trusted → its own refusal token, never a misleading
            # no-staged-install.
            journal: dict[str, Any] | None = None
            journal_status = "unreadable"
            if install_dir is not None:
                try:
                    uj.reconcile_pending_op(install_dir)
                except Exception as exc:  # best-effort sweep — never gates
                    logger.warning(
                        "system_restart: reconcile_pending_op failed for "
                        "%s: %s — continuing on journal read status",
                        install_dir, exc,
                    )
                journal, journal_status = _journal_read(install_dir)
            if install_dir is None:
                return _refusal(
                    label,
                    "no-staged-install",
                    "no staged install dir resolves for this env (dev repo "
                    "checkout / unresolved) — a restart acts on a staged install.",
                )
            if journal is None:
                return _refusal(
                    label,
                    "journal-unavailable",
                    f"journal at {install_dir / 'releases' / 'state.json'} is "
                    f"{journal_status} (torn/absent) — halt-for-human: repair "
                    "the journal before any pipeline action (reads still answer).",
                )
            pending = uj.read_pending_op(install_dir)
            held_run = journal_lock_run_id(install_dir)
            in_flight = _in_flight_state(journal)
            if in_flight is not None:
                # D1 (2026-11-11): an ORPHANED txn (dead owner + stale
                # heartbeat) must NOT starve the arm — dispose it under the
                # SHARED predicate (the shell lane's comp3 FAST PATH rule,
                # mirrored in upgrade_journal.txn_is_reclaimable) and
                # re-read every busy leg. A LIVE txn (live owner or fresh
                # heartbeat) is untouched → the refusal below still fires
                # (fail-closed, no silent double-promote window).
                journal = _reclaim_orphaned_txn(
                    install_dir, journal, "system_restart"
                )
                pending = uj.read_pending_op(install_dir)
                held_run = journal_lock_run_id(install_dir)
                in_flight = _in_flight_state(journal)
            if in_flight is not None:
                kind = in_flight.get("kind", "?")
                inf_run = in_flight.get("run_id")
                run_frag = f" run_id={inf_run}" if inf_run else ""
                return _refusal(
                    label,
                    "pipeline-busy",
                    f"in-flight txn kind={kind} target={in_flight.get('target', '?')} "
                    f"started_at={in_flight.get('started_at', '?')}{run_frag} "
                    "(run upgrade_status to follow it; a restart txn is completed by "
                    "restart.sh, a promote txn by promote.sh)",
                )
            if pending is not None:
                return _refusal(
                    label,
                    "pipeline-busy",
                    f"pending op run_id={pending.run_id} kind={pending.kind} "
                    f"armed_at={pending.armed_at} is armed (lock run_id={held_run or 'none'}); "
                    "poll upgrade_status(run_id=...) for its outcome",
                )
            if held_run is not None:
                return _refusal(
                    label,
                    "pipeline-busy",
                    f"pipeline lock held (run_id={held_run}) — another pipeline "
                    "action owns it; retry via upgrade_status",
                )
            if _burst_abort_latched(install_dir):
                return _refusal(
                    label,
                    "restart-under-burst-abort",
                    "daemon is in burst-abort hold (launcher exit-1 latch; "
                    f"{_launcher_state(install_dir)}); restart would mask "
                    "the failure. Resolve the burst condition first.",
                )

            busy = await _busy_advisory(manager, current_instance_id)

            # ── Rail (d): reason required — ALL envs (schema-mandatory
            # today; the constraint here is the persisted form, V-11).
            reason_ok, reason_detail = _reason_ok(reason)
            if not reason_ok:
                return _refusal(label, "reason-required", reason_detail)
            reason = reason_detail  # persisted form: stripped

            # ── Env-scoped gate + rails (§2.4 predicate / §4 Env column).
            provenance = _ProvenanceVerdict(ok=False, pclass="", detail="n/a (non-live)")
            cooldown_active, cooldown_display = _restart_cooldown_state(journal)
            uptime_ok, uptime_display = (True, "n/a (non-live)")
            budget_ok, budget_count, budget_cap = (True, 0, 0)
            verdicts: list[tuple[bool, str, str, str]] = []
            empress_state: Any = None
            # The two LIVE authorization verdicts are SIBLING branches: the
            # flag basis REPLACES the provenance verdict (council C5) — it
            # never supplements it. The provenance branch below keeps its
            # EXACT default-path text (only the `if` became an `elif`).
            if self_env == "live" and empress_basis:
                # The EMPRESS branch REPLACES the provenance verdict
                # (council C5): the operator-set flag is the
                # authorization. The provenance verdict is NOT
                # supplemented — on this basis it does not apply.
                (
                    empress_state,
                    flag_ok,
                    flag_token,
                    flag_detail,
                ) = await _empress_restart_flag_verdict()
                verdicts.append(
                    (
                        flag_ok,
                        flag_token,
                        "Empress_Lovely_Care flag (replaces the provenance gate)",
                        flag_detail,
                    )
                )
            elif self_env == "live":
                # Provenance gate (LIVE-ONLY — replaces the nonce).
                provenance = _restart_provenance(manager, current_instance_id)
                verdicts.append(
                    (
                        provenance.ok,
                        "no-user-provenance",
                        "provenance (genuine-user turn, direct or inherited)",
                        provenance.detail,
                    )
                )
            if self_env == "live":
                # Rail (b): cooldown (fail-closed on unparseable).
                verdicts.append(
                    (
                        not cooldown_active,
                        "cooldown-active",
                        "cooldown rail",
                        f"cooldown_until={cooldown_display}",
                    )
                )
                # Rail (c1): minimum uptime (fail-closed when unavailable).
                uptime_ok, uptime_display = _min_uptime_state()
                verdicts.append(
                    (
                        uptime_ok,
                        "restart-too-soon",
                        "min-uptime rail",
                        uptime_display,
                    )
                )
                # Rail (c2): sliding budget (count read; increment is
                # FIRST-in-envelope at arm time under the lock, V-1).
                budget_ok, budget_count, budget_cap = _budget_state(install_dir)
                verdicts.append(
                    (
                        budget_ok,
                        "restart-budget-exceeded",
                        "budget rail (sliding 24h window)",
                        f"restarts_window={budget_count}/{budget_cap}",
                    )
                )
                if empress_basis:
                    # The Empress sub-cap rides the SAME journal window as
                    # the promote bound (kind="restart"). The GLOBAL rail
                    # above stays the OUTER brake — it is evaluated FIRST,
                    # so an exhausted global budget refuses before this
                    # one (a promote's own restart counts against it).
                    sub_ok, sub_detail = _empress_restart_subcap(install_dir)
                    verdicts.append(
                        (
                            sub_ok,
                            "empress-lovely-care-restart-budget-exhausted",
                            "Empress restart sub-cap (empress-basis restarts, "
                            "sliding 6h/24h)",
                            sub_detail,
                        )
                    )

            # ── dry_run (ANY env): verdict-only, READ-ONLY formatter —
            # NEVER _refusal(), zero journal mutation (§7.3 rev-5).
            if dry_run:
                overrides = _capture_pending_overrides(manager)
                return _format_restart_dry_verdict(
                    self_env=self_env,
                    reason=reason,
                    verdicts=verdicts,
                    overrides=overrides,
                    busy=busy,
                    cooldown_display=cooldown_display,
                )

            # ── REAL refusal under the lock (N-5): live gate/rail
            # failures record a restart_audits row (outcome=refused +
            # refusal_token) INSIDE a briefly-held lock — race-free
            # against a concurrent armer — then release and refuse.
            if self_env == "live":
                failed = next(
                    (v for v in verdicts if not v[0]), None
                )
                if failed is not None:
                    _token = failed[1]
                    _diag = failed[3]
                    _ref_run = mint_run_id()
                    acquired, busy_run = journal_lock_acquire(
                        install_dir, _ref_run
                    )
                    if acquired:
                        try:
                            uj.ensure_extensions(install_dir)
                            uj.record_restart_audit(
                                install_dir,
                                _ref_run,
                                {
                                    "run_id": _ref_run,
                                    "env": self_env,
                                    "kind": "restart",
                                    "reason": reason,
                                    "arming_instance_id": current_instance_id,
                                    "provenance_kind": provenance.pclass or None,
                                    "outcome": "refused",
                                    "refusal_token": _token,
                                    "refusal_detail": _diag,
                                    "armed_at": now_iso(),
                                },
                            )
                        except (JournalTorn, OSError, KeyError) as exc:
                            logger.warning(
                                "system_restart: refused-audit write FAILED "
                                "(refusal proceeds): %s", exc,
                            )
                        finally:
                            journal_lock_release(install_dir)
                    return _refusal(
                        label,
                        _token,
                        f"{failed[2]} failed: {_diag} "
                        "(restart NOT scheduled; zero pipeline mutation)",
                    )

            # ARM (§6.3: arm → return → poll; the tool returns BEFORE any
            # stop signal — the executor fires at exact turn-end).
            try:
                scripts_dir = _resolve_scripts_dir(install_dir)
            except (OSError, RuntimeError) as exc:
                # Tidier #2 — the restart lane shares the resolver seam:
                # a resolution error is a CLEAN refusal, never the generic
                # "system_restart failed:" escape, and the restart is NOT
                # scheduled (zero pipeline mutation).
                return _refusal(
                    label,
                    "scripts-dir-unresolvable",
                    f"scripts dir could not be resolved to an absolute path "
                    f"({type(exc).__name__}: {exc}) — fix "
                    "ENSEMBLE_UPGRADE_SCRIPTS_DIR (an absolute path is "
                    "required) or unset it to use the source checkout — "
                    "restart NOT scheduled; zero pipeline mutation",
                )
            if scripts_dir is None or not (scripts_dir / "restart.sh").is_file():
                return _refusal(
                    label,
                    "executor-scripts-unavailable",
                    "cannot resolve scripts/upgrade/restart.sh (set "
                    "ENSEMBLE_UPGRADE_SCRIPTS_DIR or run from a source checkout)",
                )
            run_id = mint_run_id()
            acquired, busy_run = journal_lock_acquire(install_dir, run_id)
            if not acquired:
                return _refusal(
                    label,
                    "pipeline-busy",
                    f"per-env lock held (run_id={busy_run or held_run or '?'}) — "
                    "retry via upgrade_status",
                )
            # Check 1b (W2, 2026-11-11; H2 tidier round 3) — the stop-script
            # SIBLING gate, the restart lane's mirror of PR1's promote-arm
            # gate. lib.sh ``stop_via_stop_script`` resolves the stop script
            # as the SIBLING one level up of the CALLING script's dir (W4:
            # restart.sh lives in scripts/upgrade/, so the leg is
            # ``<scripts_dir>/../stop-ensemble.sh``) — the single source of
            # truth; the old ``$(pwd)/scripts/stop-ensemble.sh`` fallback is
            # DELETED (it was dead in the install layout and masked a
            # missing sibling with rc=127, the v0.29.16 2026-11-11 halt
            # class). The gate refuses BEFORE any mutation. The EXECUTABLE
            # requirement is CONSERVATIVE HARDENING (every consumer invokes
            # ``bash stop-ensemble.sh``; lib.sh's own resolution needs only
            # the file) — the MISSING sibling is what kills the run.
            stop_script = scripts_dir.parent / "stop-ensemble.sh"
            try:
                stop_script_ready = stop_script.is_file() and os.access(
                    stop_script, os.X_OK
                )
            except OSError:
                stop_script_ready = False
            if not stop_script_ready:
                journal_lock_release(install_dir)
                return _refusal(
                    label,
                    "preflight-stop-script-missing",
                    f"arm preflight: stop-script sibling not usable at "
                    f"{stop_script} (must exist AND carry the exec bit — "
                    "conservative hardening: every consumer invokes "
                    "`bash stop-ensemble.sh`, so exec is NOT a runtime "
                    "requirement; lib.sh itself only tests -f) — the "
                    "restart stop step resolves the SIBLING one level up "
                    "of the CALLING script's dir (lib.sh "
                    "stop_via_stop_script: <scripts_dir>/../stop-ensemble.sh "
                    "— the W4 single source of truth; the old "
                    "$(pwd)/scripts fallback is DELETED) and a missing "
                    "sibling aborts rc=127 MID-STOP (bash: No such file or "
                    "directory — the v0.29.16 2026-11-11 halt class; a "
                    "pre-D3 install layout carried ONLY watchdog-watcher.sh "
                    "under scripts/, so a partially-installed tree lacks "
                    "the sibling entirely); fix: "
                    f"copy the repo scripts/stop-ensemble.sh to {stop_script} "
                    "and chmod +x — the restart is NOT scheduled; zero "
                    "pipeline mutation",
                )
            restart_armed_ok = False
            try:
                uj.journal_init(install_dir)
                uj.ensure_extensions(install_dir)
                # ── V-1 budget envelope (LIVE-ONLY): increment FIRST —
                # inside the lock-holding try, SAME envelope as
                # in_flight + pending_op + wake; abandoned arms consume
                # budget, no refund (crash-ordering: over-count = safe).
                budget_after = None
                if self_env == "live":
                    _ok, count, cap = _budget_state(install_dir)
                    if not _ok:
                        journal_lock_release(install_dir)
                        return _refusal(
                            label,
                            "restart-budget-exceeded",
                            f"restarts_window={count}/{cap} (re-checked under "
                            "the lock — a concurrent arm consumed the budget)",
                        )
                    budget_after = uj.restart_budget_increment(install_dir)
                    if empress_basis:
                        # The Empress sub-cap is re-read UNDER the lock
                        # (the house arm-side re-check) — the verdict above
                        # was computed before the lock was ours.
                        sub_ok, sub_detail = _empress_restart_subcap(
                            install_dir
                        )
                        if not sub_ok:
                            journal_lock_release(install_dir)
                            return _refusal(
                                label,
                                "empress-lovely-care-restart-budget-exhausted",
                                f"arm-time re-check under the lock: "
                                f"{sub_detail} — the restart was NOT "
                                "scheduled (the global budget was already "
                                "consumed: abandoned arms consume, no refund)",
                            )
                cur_target, _n2 = _current_symlink(install_dir)
                cur_ver = cur_target.rsplit("/", 1)[-1] if cur_target else None
                # ── §5.2 override capture (in-lock, bounded PG read —
                # accepted): pending set lands in restart_audits.
                pending_overrides = _capture_pending_overrides(manager)
                # ── C-2 provenance capture (both stores) for the wake
                # record + audit row.
                prov_fields = _capture_provenance_class(
                    manager, current_instance_id
                )
                if empress_basis:
                    # The allowance is CONSUMED FIRST (the arm-side increment
                    # discipline): an arm that dies mid-envelope still
                    # consumed the allowance (over-count = safe). Under the
                    # caller-held lock, so the read-modify-write is
                    # race-free.
                    uj.empress_lovely_care_window_append(
                        install_dir, "restart", run_id
                    )
                    uj.journal_history_append(
                        install_dir,
                        "empress_lovely_care_restart",
                        f"run_id={run_id} reason={reason} "
                        f"source={empress_state.source} basis=empress_lovely_care",
                    )
                op = PendingOp(
                    run_id=run_id,
                    kind="restart",
                    env=self_env,
                    target=cur_ver,
                    mode="graceful-now",
                    reason=reason,
                    armed_by_instance=current_instance_id,
                    owner_pid=os.getpid(),
                    owner_kind="tool-arm",
                    expires_at=iso_plus(now_iso(), uj.PENDING_OP_EXPIRE_RESTART_S),
                    # TRUTHFUL receipt: a restart is never a human
                    # confirmation and consumes no nonce — on the Empress
                    # basis the confirmed source NAMES the flag.
                    confirmed_by_human=False,
                    confirmed_source=(
                        f"empress_lovely_care:{empress_state.source}:operator-set"
                        if empress_basis
                        else None
                    ),
                    authorization_basis=(
                        "empress_lovely_care" if empress_basis else "provenance"
                    ),
                )
                # The restart txn (D2): kind=restart is NEVER adopted/swept by
                # promote.sh or the launcher (D-FA4.3) — restart.sh owns it.
                uj.journal_update_field(
                    install_dir,
                    "in_flight",
                    {
                        "kind": "restart",
                        "target": cur_ver,
                        "started_at": now_iso(),
                        "flipped": False,
                        "owner_pid": os.getpid(),
                        "run_id": run_id,
                    },
                )
                uj.write_pending_op(install_dir, op)
                # ── §6.2 audit row: static fields + pending override set
                # (SAME envelope; outcome settles at boot / delivery).
                uj.record_restart_audit(
                    install_dir,
                    run_id,
                    {
                        "run_id": run_id,
                        "env": self_env,
                        "kind": "restart",
                        "reason": reason,
                        "arming_instance_id": current_instance_id,
                        "arming_agent_id": _resolve_agent_id(
                            manager, current_instance_id
                        ),
                        "provenance_kind": prov_fields.get(
                            "provenance_class"
                        )
                        or None,
                        "user_source": prov_fields.get("root_source"),
                        "user_message_id": prov_fields.get("root_message_id"),
                        "provenance_depth": prov_fields.get("depth", 0),
                        "provenance_stamped_at": prov_fields.get("stamped_at"),
                        "provenance_expires_at": prov_fields.get("expires_at"),
                        "wake_source": uj.RESTART_WAKE_SOURCE,
                        # The additive basis fields (2026-12-26): the audit
                        # row says WHICH basis armed the restart — the
                        # provenance gate or the operator-set flag.
                        "authorization_basis": (
                            "empress_lovely_care" if empress_basis else "provenance"
                        ),
                        "confirmed_source": (
                            f"empress_lovely_care:{empress_state.source}:operator-set"
                            if empress_basis
                            else None
                        ),
                        # N-3: the notify-body re-run path renders the
                        # ABSOLUTE scripts_dir captured at arm time (the
                        # live target has no scripts/ under
                        # ~/agents-ensemble — a relative path would be
                        # unusable at render time).
                        "scripts_dir": str(scripts_dir),
                        "armed_at": op.armed_at,
                        "executed_at": None,
                        "outcome": "pending",
                        "overrides": pending_overrides,
                        "notify": {
                            "status": "pending",
                            "at": None,
                            "message_id": None,
                        },
                        **(
                            {"budget_after_increment": budget_after}
                            if budget_after is not None
                            else {}
                        ),
                    },
                )
                # Post-Restart Arm-Notify (ADR-039 + ADR-044): ride the SAME
                # caller-acquired journal lock as ``pending_op`` (the wake is
                # structurally inseparable from the arm; architecture delta
                # #3 — atomicity is BY the caller's lock, not the journal's).
                # INSIDE the same lock-holding ``try`` so a torn journal /
                # OSError unwinds BOTH writes.
                _arm_pending_wake_for_op(
                    manager, install_dir, op, current_instance_id
                )
                restart_armed_ok = True
            except (JournalTorn, OSError, KeyError) as exc:
                # NIT-2 (P2.2 tidy cycle-3 carry-over, closed P2.3 B3.5):
                # unwind BEFORE releasing the lock. Releasing first opened
                # a window where a concurrent action acquires the lock and
                # reads a half-unwound journal (in_flight set, owner gone)
                # → pipeline-busy mis-report / adoption on a dead arm.
                # Clearing under our own lock keeps the journal coherent
                # for the next owner.
                # Un-wedge: in_flight is written BEFORE write_pending_op —
                # an arming failure between the two would leave the journal
                # claiming a live txn with no pending_op. Best-effort clear
                # (the block never raises; a failed unwind is logged, not
                # raised).
                try:
                    uj.journal_update_field(install_dir, "in_flight", None)
                except Exception as unwind_exc:
                    logger.warning(
                        "system_restart: in_flight unwind after arming "
                        "failure FAILED — journal may be wedged (manual "
                        "repair: journal_update in_flight null): %s",
                        unwind_exc,
                    )
                journal_lock_release(install_dir)
                return (
                    f"Error: system_restart failed while arming: {type(exc).__name__}: {exc} "
                    "(partial arm unwound best-effort; no restart scheduled — "
                    "inspect release_info(section=journal) if this repeats)"
                )
            finally:
                # Hygiene fold (log-parity): the lock-release BELT — the
                # tuple above handles the journal-failure classes, but an
                # UNEXPECTED exception class previously propagated to the
                # outer handler with the lock STILL HELD (wedges
                # pipeline-busy until the boot stale-arm closure or a
                # daemon restart). Success (armed) KEEPS the lock — the
                # restart executor adopts it at drain; release is
                # idempotent so the except-path's explicit release is
                # harmless.
                if not restart_armed_ok:
                    journal_lock_release(install_dir)

            # ── C-1/F-3 mint-condition carrier: the marker stamps
            # ``provenance_ok`` ONLY after the gate passed (live) — the
            # drain mints ENSEMBLE_RESTART_LIVE=1 IFF present (marker ⇒
            # gate passed; absent ⇒ restart.sh guard exits 78 fail-closed).
            marker_ok = _set_execution_marker(
                manager,
                current_instance_id,
                {
                    "kind": "restart",
                    "env": self_env,
                    "run_id": run_id,
                    "target": cur_ver,
                    "reason": reason,
                    "install_dir": str(install_dir),
                    "scripts_dir": str(scripts_dir),
                    "port": _self_port(manager),
                    **(
                        # The marker means "the LIVE authorization gate
                        # PASSED" — the provenance gate on the default
                        # basis, the Empress_Lovely_Care flag gate on the empress
                        # basis. The drain mints ENSEMBLE_RESTART_LIVE=1
                        # iff the marker is present; absent => restart.sh's
                        # live guard exits 78 fail-closed.
                        {"provenance_ok": True}
                        if self_env == "live" and (provenance.ok or empress_basis)
                        else {}
                    ),
                    **(
                        {"authorization_basis": "empress_lovely_care"}
                        if empress_basis
                        else {}
                    ),
                },
            )
            receipt = [
                f"RESTART SCHEDULED — run_id={run_id} env={self_env} "
                f"mode=graceful-now reason=\"{reason}\"",
                "executes_after_turn: yes",
                "reply_delivery: best-effort (head-start grace 15s; reply may "
                "be lost — post-restart arm-notify is the durable report)",
                f"notify: armed (run_id={run_id}) — on daemon restart an auto-wake will be delivered to this instance to report the outcome — no user action required; kill-switch ENSEMBLE_POST_RESTART_ARM_NOTIFY=0 in <install_dir>/.env",
                _render_overrides_line(pending_overrides),
                f"journal: releases/state.json pending-op opened (kind=restart) audit=restart_audits/{run_id}",
            ]
            if self_env == "live":
                receipt.append(
                    f"budget: restarts_24h={budget_after}/{budget_cap} "
                    f"cooldown={cooldown_display}"
                )
                if empress_basis:
                    receipt.append(
                        "authorization: Empress_Lovely_Care "
                        f"(basis=empress_lovely_care source={empress_state.source} "
                        "nonce=none — the operator-set flag, not a user turn)"
                    )
                else:
                    receipt.append(
                        "provenance: "
                        f"class={provenance.pclass} "
                        f"root={provenance.root_source} "
                        f"msg={provenance.root_message_id} "
                        f"depth={provenance.depth} "
                        f"stamped_at={provenance.stamped_at} "
                        f"expires={provenance.expires_at}"
                    )
            receipt.append(
                "trigger: "
                f"{'post-turn-callback armed' if marker_ok else 'post-turn callback unavailable — fallback (bounded waiter/boot sweep)'}"
            )
            receipt.append(f"busy-check: {busy}")
            return "\n".join(receipt)
        except Exception as exc:  # never raise — structured error string
            logger.warning(
                "system_restart failed for instance=%s: %s", current_instance_id, exc
            )
            return f"Error: system_restart failed: {type(exc).__name__}: {exc}"

    system_restart._full_doc_ = """\
Schedule an intentional restart of THIS daemon's own environment
(agent-restart). Arm → return → poll: the tool returns "RESTART
SCHEDULED run_id=..." BEFORE any stop signal; the daemonized restart.sh
fires at exact turn-end (post-turn callback; bounded-waiter/boot-sweep
fallback) and performs a SINGLE-TERM stop (stop-ensemble.sh contract —
NEVER a raw kill) followed by the supervision-aware unit hand-back and
a /livez + /readyz gate (readyz required by default —
ENSEMBLE_RESTART_GATE_REQUIRE_READY=1).

GATE (LIVE-ONLY — replaces the old outright refusal): a live restart
arms only when the calling turn carries GENUINE-USER PROVENANCE — a
direct user-origin window (exact "api" HTTP chat lane or a registered
chat adapter) or a system-minted INHERITED window (an internal_agent:
dispatch whose caller held live user provenance; depth-capped 4,
monotonic TTL). Provenance is authorization-to-act, NOT
intent-verification — the receipt + notify disclose everything. On top:
live-only anti-flap rails — cooldown, min-uptime
(ENSEMBLE_RESTART_MIN_UPTIME_S, default 600s), sliding restart budget
(ENSEMBLE_RESTART_BUDGET_24H=3 per
ENSEMBLE_RESTART_BUDGET_WINDOW_S=86400; abandoned arms consume budget).
demo/dev/sandbox: FREE (pipeline interlock + reason only — exactly as
before; no provenance gate, no anti-flap rails).

NO nonce — restart is user-triggered by provenance (user directive
2026-10-19). The upgrade 3-factor ceremony is UNCHANGED and disjoint
(ENSEMBLE_RESTART_LIVE is minted only by the post-turn drain for
provenance-passed arms; ENSEMBLE_UPGRADE_LIVE never set by this lane).

Args:
    target_env: MUST equal the daemon's own environment
        (dev|demo|live|sandbox; explicit ENSEMBLE_SELF_ENV marker when
        staged, otherwise auto-derived from launch evidence). Self-env
        unresolved → refused env-marker-absent (fail-closed; the read
        tools still answer). Cross-env → refused env-self-match.
    reason: REQUIRED (min 3 chars; ≤200; printable, no newlines —
        journaled audit trail + echoed in the post-restart notify).
    user_confirmed: Accepted for schema stability; ignored (no
        human-confirmation gate — provenance + rails decide).
    mode: Must be "graceful-now" (anything else → unknown-mode).
    nonce: Accepted for schema stability (A3); ignored.
    authorize_by: WHICH AUTHORIZATION BASIS arms this restart. DEFAULT
        "provenance" — the genuine-user-provenance gate, byte-identical
        to before (the default NEVER silently degrades to the flag
        basis). "empress_lovely_care" — the operator-set Empress_Lovely_Care FLAG is
        the authorization: the provenance verdict is REPLACED (not
        supplemented) by the flag verdict, and the flag basis is
        LIVE-only (a non-live target refuses with
        empress-lovely-care-live-only). The live rails are UNCHANGED (the
        cooldown, the min-uptime rail, the /readyz gate) and the GLOBAL
        restart budget (<=3/24h) stays the outer brake; the Empress
        sub-cap adds <=1 per 6h and <=2 per 24h over the journal-durable
        window. The receipt names the basis (no nonce, no human
        confirmation).
    dry_run: DEFAULT TRUE — a hallucinated parameter set must never
        execute a real restart. dry_run=true on ANY env (live included)
        evaluates the env-appropriate predicate + rails and returns the
        FULL VERDICT (provenance result, every rail, would-be override
        set) with ZERO mutation — read-only formatter, no lock, no
        journal write, no marker, no wake. dry_run=false arms.

Refusal reasons (distinct tokens — LIVE rail/gate tokens fire on live
only): unknown-mode, invalid-target-env, env-marker-absent,
env-self-match, no-user-provenance (live: no genuine-user turn — direct
or inherited), cooldown-active, restart-too-soon,
restart-budget-exceeded, reason-required, pipeline-busy (open txn /
armed pending-op / lock held — names the active run_id; the rail's
sibling tokens adoption-in-progress and pipeline-not-settled share the
same vocabulary),
restart-under-burst-abort (launcher exit-1 latch),
executor-scripts-unavailable, scripts-dir-unresolvable (the scripts dir
could not be resolved to an absolute path — a broken
ENSEMBLE_UPGRADE_SCRIPTS_DIR pin; fail-closed, never a generic crash),
preflight-stop-script-missing (the arm preflight's stop-script sibling is
missing or not executable — the v0.29.16 2026-11-11 halt class: the restart
stop step resolves the SIBLING leg only (the old fallback is deleted); a
missing sibling aborts the stop; fail-closed BEFORE any journal mutation —
the restart is NOT scheduled),
no-staged-install, journal-unavailable.
Refused live attempts record a restart_audits row (outcome=refused +
refusal_token) under the lock; the pipeline journal itself stays
untouched by refusals.

Never auto-retry a refusal — relay it verbatim to the user (the LLM
never decides go/rollback).
"""

    @register_tool_category("system_upgrade")
    @tool
    async def system_upgrade(
        target_env: str,
        version: str | None = None,
        user_confirmed: bool = False,
        dry_run: bool = True,
        nonce: str | None = None,
        db_preflight: str | None = None,
        authorize_by: Literal["nonce", "empress_lovely_care"] = "nonce",
    ) -> str:
        """Run the P2.1 promote pipeline for THIS daemon's environment (armed → poll via upgrade_status). Use tool_help("system_upgrade") for details."""
        try:
            label = "UPGRADE"
            self_env, install_dir, refusal = _actor_env_gate(label, target_env)
            if refusal:
                return refusal
            # The authorization basis (schema-additive; the DEFAULT path
            # stays byte-identical — a failed human ceremony never
            # silently degrades to the flag basis).
            if authorize_by not in ("nonce", "empress_lovely_care"):
                return _refusal(
                    label,
                    "invalid-authorize-by",
                    f"authorize_by must be one of 'nonce'|'empress_lovely_care' "
                    f"(got {authorize_by!r}).",
                )
            empress_basis = authorize_by == "empress_lovely_care"
            if empress_basis and self_env != "live":
                # No silent basis downgrade: the flag basis exists for the
                # LIVE target only. The non-live lanes stay free on their
                # own terms, but they are NOT the basis the caller asked
                # for.
                return _refusal(
                    label,
                    "empress-lovely-care-live-only",
                    f"authorize_by='empress_lovely_care' applies to the LIVE target "
                    f"only (this daemon's env is {self_env!r}) — no silent "
                    "basis downgrade.",
                )

            # Journal + pipeline state (shared by dry-run and armed paths).
            # Torn/absent journal ≠ no-install-dir (review nit #11 — same
            # split as system_restart): distinct refusal token so the
            # diagnosis matches the condition.
            journal: dict[str, Any] | None = None
            journal_status = "unreadable"
            if install_dir is not None:
                try:
                    uj.reconcile_pending_op(install_dir)
                except Exception as exc:  # best-effort sweep — never gates
                    logger.warning(
                        "system_upgrade: reconcile_pending_op failed for "
                        "%s: %s — continuing on journal read status",
                        install_dir, exc,
                    )
                journal, journal_status = _journal_read(install_dir)
            if install_dir is None:
                return _refusal(
                    label,
                    "no-staged-install",
                    "no staged install dir resolves for this env — upgrades act "
                    "on a staged releases/ install (run stage.sh first).",
                )
            if journal is None:
                return _refusal(
                    label,
                    "journal-unavailable",
                    f"journal at {install_dir / 'releases' / 'state.json'} is "
                    f"{journal_status} (torn/absent) — halt-for-human: repair "
                    "the journal before any pipeline action (reads still answer).",
                )

            # Target resolution: explicit version or latest staged.
            explicit_version = version is not None
            releases = [r for r in _scan_releases(install_dir, journal) if r.is_release]
            current_target, cur_note = _current_symlink(install_dir)
            cur_ver = current_target.rsplit("/", 1)[-1] if current_target else None
            quarantined_list = (
                [str(v) for v in journal.get("quarantined")]
                if isinstance(journal.get("quarantined"), list)
                else []
            )
            if version is None:
                if cur_note:
                    return _refusal(
                        label, "layout-divergence", f"current symlink issue: {cur_note}"
                    )
                staged_versions = [
                    r.name
                    for r in releases
                    if r.name != cur_ver and r.name not in quarantined_list
                ]
                if not staged_versions:
                    return _refusal(
                        label,
                        "target-not-staged",
                        "no version given and no staged-but-not-current release "
                        "found. Run release_info(section=releases) and pass an "
                        "explicit version.",
                    )
                # N6 (P2.3 B3.5): semver-aware pick — lexical sorted()[-1]
                # made 1.2.9 beat 1.2.10. Explicit version= selection is
                # unaffected (this branch only picks the default target).
                version = max(staged_versions, key=_version_sort_key)
            if version in quarantined_list:
                return _refusal(
                    label,
                    "target-quarantined",
                    f"version '{version}' is QUARANTINED (prior gate failure) — "
                    "quarantine clears only by re-staging the version.",
                )
            tstate, manifest = _target_release_state(install_dir, version)
            if tstate == "target-not-staged":
                return _refusal(
                    label,
                    "target-not-staged",
                    f"releases/{version} not found. Run release_info(section=releases).",
                )
            if tstate == "manifest-unsafe":
                rb = manifest.get("rollback_safe") if manifest else None
                return _refusal(
                    label,
                    "manifest-unsafe",
                    f"target manifest rollback_safe={str(rb).lower()} (drop-release) — "
                    "halt-for-human.",
                )

            # Entry-side anti-flapping state (D-FA4.2: ENTRY only).
            cap = _rollback_count_24h(journal)
            if cap is not None and cap >= ROLLBACK_CAP_24H:
                return _refusal(
                    label,
                    "rollback-cap-exceeded",
                    f"({ROLLBACK_CAP_24H}/24h) — halted-for-human; see "
                    "release_info(section=journal). ADR-005 D2.",
                )
            cooldown = _cooldown_state(journal)
            held_run = journal_lock_run_id(install_dir)
            in_flight = _in_flight_state(journal)
            pending = uj.read_pending_op(install_dir)
            lock_line = (
                "lock: free"
                if held_run is None
                else f"lock: HELD (run_id={held_run})"
            )
            txn_line = (
                "in-flight=none"
                if in_flight is None
                else f"in-flight={_in_flight_summary(journal)}"
            )
            cap_line = _rollback_window_summary(journal)
            busy = await _busy_advisory(manager, current_instance_id)

            # ── dry_run: preflight (+ live nonce issue, §3.1 row 3) ──────
            if dry_run:
                bin_ver = manifest.get("binary_version", "?")
                quar = (
                    [str(v) for v in (journal.get("quarantined") or [])]
                    if isinstance(journal.get("quarantined"), list)
                    else []
                )
                lines = [
                    f"UPGRADE PREFLIGHT (dry-run) — env={self_env} target={version}",
                    f"current={cur_ver or 'none'} (via {_CURRENT_SOURCE_LABEL})"
                    + (" rollback_safe=true" if cur_ver else ""),
                    f"target staged: releases/{version} manifest "
                    f"rollback_safe={str(manifest.get('rollback_safe')).lower()} "
                    f"known_schema_gen={manifest.get('known_schema_gen', '?')} "
                    f"binary_version={bin_ver}",
                    f"journal: current={journal.get('current')} previous={journal.get('previous')} "
                    f"{cap_line} quarantine={quar}",
                    f"{txn_line}",
                    f"{lock_line}",
                    f"cooldown={cooldown}",
                    busy,
                    "PLAN: preflight (scripts provenance + backup-artifact "
                    f"validation) → stop (SINGLE-TERM) → flip current→{version} → "
                    "start → gate (/livez ≤60s, /readyz ≤120s, 300s soak) → "
                    "commit | auto-rollback",
                ]
                # ── D6 MODE GATE — dry-run time, BEFORE any nonce is minted ──
                # (M5) "full-dump" / an unrecognised mode is refused HERE with
                # the SAME token the arm refuses — mode_gate_refusal is the ONE
                # implementation both sites call, so the token can never drift
                # between them and the human is never shown a green preflight
                # for a request the arm will refuse. This branch holds NO
                # lock ⇒ NO db_preflight_* journal-always row is written here
                # (an unlocked append would race a live holder's
                # read-modify-write — a lost UPDATE).
                db_preflight_mode_refusal = udp.mode_gate_refusal(db_preflight)
                if db_preflight_mode_refusal is not None:
                    return _refusal(
                        label,
                        db_preflight_mode_refusal.token,
                        f"dry-run preflight: {db_preflight_mode_refusal.detail} — "
                        "the ARM refuses identically (same token, before the "
                        "nonce burn); NO nonce minted",
                    )
                if self_env == "live" and empress_basis:
                    # The Empress basis needs NO nonce — the operator's
                    # flag IS the authorization. The preflight persists
                    # NOTHING (no nonce, no pending action, no pipeline
                    # mutation); it renders the verdicts only. The
                    # verdicts are re-read UNDER the journal lock at arm
                    # time.
                    empress_dry_state, empress_dry_refusal = (
                        await _empress_promote_gate(
                            label=label,
                            install_dir=install_dir,
                            version=version,
                            releases=releases,
                            cur_ver=cur_ver,
                            quarantined_list=quarantined_list,
                            explicit_version=explicit_version,
                        )
                    )
                    lines.append(
                        "EMPRESS_LOVELY_CARE BASIS (live): NO nonce is minted — the "
                        "operator's flag is the authorization. The flag "
                        "verdict and the journal-durable bounds are re-read "
                        "under the journal lock at arm time."
                    )
                    if empress_dry_refusal is not None:
                        lines.append(f"  - would REFUSE: {empress_dry_refusal}")
                    else:
                        lines.append(
                            f"  - would arm: YES (flag source="
                            f"{empress_dry_state.source}) — call again with "
                            "dry_run=false to arm the promote."
                        )
                    lines.append("NO mutation happened (dry-run).")
                elif self_env == "live":
                    run_id = mint_run_id()
                    action = PendingAction(
                        run_id=run_id,
                        nonce=mint_nonce(),
                        kind="upgrade",
                        env=self_env,
                        target=version,
                        issued_to_instance=current_instance_id,
                    )
                    uj.store_pending_action(install_dir, action)
                    lines.append(
                        "CONFIRMATION REQUIRED (live): nonce "
                        f"{nonce_grouped(action.nonce)} — the user must reply "
                        "with this nonce; then call system_upgrade("
                        f"user_confirmed=true, nonce=\"{nonce_grouped(action.nonce)}\"). "
                        "Nonce single-use, expires in 480min (8h)."
                    )
                    if db_preflight is not None:
                        lines.append(
                            "NOTE: db_preflight="
                            f"{db_preflight!r} — the ARM validates the newest "
                            "daily backup artifact (the dump lane's own "
                            "registry row: metadata validation under the held "
                            "lock, live only) before the nonce burns; the "
                            "nonce you echo attests that validation."
                        )
                    lines.append(
                        "NOTE: this preflight persisted ONLY the nonce "
                        f"pending-action (run_id={run_id}) — no pipeline mutation."
                    )
                else:
                    lines.append(
                        "NO mutation happened (dry-run). Call again with "
                        "dry_run=false to arm the promote."
                    )
                return "\n".join(lines)

            # ── armed ──────────────────────────────
            # LIVE: the 3-factor gate (§4.3) BEFORE any live action.
            confirmed_source: str | None = None
            confirmed_action: PendingAction | None = None
            confirmed_msg_id: str | None = None
            empress_state: Any = None
            if self_env == "live" and empress_basis:
                # The EMPRESS BRANCH REPLACES the 3 factors (council C1):
                # the operator-set flag is the authorization. NO nonce is
                # minted, none is consumed, and the receipt is TRUTHFUL
                # (confirmed_by_human=False, nonce_consumed=False,
                # nonce=None, authorization_basis="empress_lovely_care").
                empress_state, empress_refusal = await _empress_promote_gate(
                    label=label,
                    install_dir=install_dir,
                    version=version,
                    releases=releases,
                    cur_ver=cur_ver,
                    quarantined_list=quarantined_list,
                    explicit_version=explicit_version,
                )
                if empress_refusal is not None:
                    return empress_refusal
                confirmed_source = (
                    f"empress_lovely_care:{empress_state.source}:operator-set"
                )
                confirmed_action = None
            elif self_env == "live":
                factor_failures: list[str] = []
                if not user_confirmed:
                    factor_failures.append(
                        "user-confirmation-missing: the user_confirmed param is "
                        "false — relay to the user: reply with the nonce to authorize"
                    )
                # Factor 2: server-side user-origin marker on THIS turn.
                window = None
                windows = getattr(manager, "_user_origin_windows", None)
                if isinstance(windows, dict):
                    window = windows.get(current_instance_id)
                if window is None:
                    # W1 hardening (verdict §4): name the OBSERVED source of
                    # this turn — the stamp site records every observation
                    # (stamped or cleared) with the classifier's fail-closed
                    # detail token. A refusal that lists the rule but not the
                    # failing value cost a diagnostic cycle on live.
                    last_stamps = getattr(manager, "_user_origin_last_stamp", None)
                    observed = (
                        last_stamps.get(current_instance_id)
                        if isinstance(last_stamps, dict)
                        else None
                    )
                    if isinstance(observed, dict) and observed.get("source") is not None:
                        factor_failures.append(
                            "user-confirmation-missing: this turn was not "
                            "triggered by a user-origin message — observed "
                            f"source {observed.get('source')!r} classified "
                            f"{observed.get('detail', '?')!r} "
                            f"(classification: {user_origin_sources_display()})"
                        )
                    else:
                        factor_failures.append(
                            "user-confirmation-missing: this turn was not "
                            "triggered by a user-origin message (no stamp "
                            "recorded this turn — daemon restart wipes the "
                            "in-memory windows) "
                            f"(classification: {user_origin_sources_display()})"
                        )
                else:
                    expires = parse_iso_utc(window.get("expires_at"))
                    # Fail-closed (review nit #5): an unparseable/absent
                    # expires_at counts as EXPIRED — same refusal flavor —
                    # never as still-valid (fail-open would let a corrupt
                    # window marker unlock the live gate).
                    if expires is None or datetime.now(tz=timezone.utc) > expires:
                        factor_failures.append(
                            "user-confirmation-missing: the user-origin window "
                            f"(source {window.get('source')!r}) expired at "
                            f"{window.get('expires_at')} — ask again in "
                            "a fresh user turn"
                        )
                    else:
                        confirmed_source = window.get("source")
                        confirmed_msg_id = window.get("message_id")
                # Factor 1+3 combined when the param IS set.
                if user_confirmed and window is not None:
                    if not nonce:
                        factor_failures.append(
                            "user-confirmation-missing: no nonce supplied — a "
                            "fabricated user_confirmed alone never unlocks live "
                            "(relay the dry-run nonce to the user)"
                        )
                    else:
                        action = uj.find_pending_action_by_nonce(install_dir, nonce)
                        if action is None:
                            factor_failures.append(
                                "nonce-mismatch: nonce does not match any pending "
                                "nonce for this install — re-run dry_run"
                            )
                        elif action.consumed_at is not None:
                            factor_failures.append(
                                "nonce-already-used: nonce consumed at "
                                f"{action.consumed_at} — re-run dry_run"
                            )
                        elif action.issued_to_instance != current_instance_id:
                            # MAJOR-1(b) (P2.2 fix pass 2026-08-23): the
                            # nonce is instance-bound (issued_to_instance is
                            # recorded at mint, upgrade_journal.py). A nonce
                            # minted for a DIFFERENT instance must not arm
                            # from this one — fail-closed, matching the
                            # window/TTL checks (also closes reviewer N2:
                            # the field was recorded but never checked).
                            factor_failures.append(
                                "nonce-instance-mismatch: the nonce was "
                                "issued to another instance (or an "
                                "unattributed record) — re-run dry_run from "
                                "THIS instance to mint a fresh nonce"
                            )
                        else:
                            ttl = parse_iso_utc(action.ttl_expires_at)
                            # M1 (P2.2 fix pass): fail CLOSED on an
                            # unparseable/absent ttl_expires_at — an
                            # unparseable TTL counts as EXPIRED (same
                            # refusal flavor), never as still-valid
                            # (fail-open would let a corrupt nonce record
                            # outlive its TTL; mirrors the adjacent window
                            # expires_at check above).
                            if ttl is None or datetime.now(tz=timezone.utc) > ttl:
                                factor_failures.append(
                                    f"nonce-expired: nonce issued at "
                                    f"{action.issued_at}, TTL 480min (8h) elapsed. "
                                    "Re-run dry_run to obtain a fresh nonce."
                                )
                            elif (
                                action.target != version
                                or action.kind != "upgrade"
                                or action.env != self_env
                            ):
                                # MAJOR-2 (P2.2 fix pass 2026-08-23): the
                                # nonce is ACTION-BOUND (§4.2(b)/§4.3) — it
                                # authorizes exactly the (kind, env, target)
                                # triple it was minted for. An armed call
                                # naming a DIFFERENT version than the
                                # dry_run that minted the nonce must refuse
                                # even with all 3 factors otherwise green.
                                factor_failures.append(
                                    "nonce-action-mismatch: the nonce was "
                                    f"minted for kind={action.kind} "
                                    f"env={action.env} target="
                                    f"{action.target or '?'} but this call "
                                    f"arms kind=upgrade env={self_env} "
                                    f"target={version} — the nonce is "
                                    "action-bound (§4.2(b)); re-run dry_run "
                                    "for THIS action"
                                )
                            else:
                                # Factor 3: the triggering HUMAN message CONTENT
                                # contains the nonce — read the MessageQueue row
                                # by message_id ONLY (S-07: single row, no bulk
                                # history). Row wiped/unreadable → fail-closed
                                # (D-FA3.3 nonce-verification-unavailable).
                                row_content: str | None = None
                                try:
                                    repo = getattr(manager, "_queue_repository", None)
                                    row = (
                                        await asyncio.to_thread(repo.get, confirmed_msg_id)
                                        if repo is not None and confirmed_msg_id
                                        else None
                                    )
                                    row_content = getattr(row, "content", None)
                                except Exception:
                                    row_content = None
                                if row_content is None:
                                    factor_failures.append(
                                        "nonce-verification-unavailable: the "
                                        "triggering message row could not be read "
                                        "(daemon restarted since issuance? the row "
                                        "is wiped at boot) — re-run dry_run (R-SR19)"
                                    )
                                elif not uj.nonce_in_content(action.nonce, row_content):
                                    factor_failures.append(
                                        "user-confirmation-missing: this turn was "
                                        "not triggered by a user message carrying "
                                        f"nonce {nonce_grouped(action.nonce)}. Relay "
                                        "to the user: reply with the nonce to authorize."
                                    )
                                else:
                                    confirmed_action = action
                if factor_failures:
                    return _live_gate_summary(label, factor_failures)

            # Armed preconditions (dynamic state — refusals, not notes).
            if in_flight is not None:
                # D1 (2026-11-11): an ORPHANED txn (dead owner + stale
                # heartbeat) must NOT starve the arm — dispose it under the
                # SHARED predicate (the shell lane's comp3 FAST PATH rule,
                # mirrored in upgrade_journal.txn_is_reclaimable) and
                # re-read every busy leg. A LIVE txn (live owner or fresh
                # heartbeat) is untouched → the refusal below still fires
                # (fail-closed, no silent double-promote window).
                journal = _reclaim_orphaned_txn(
                    install_dir, journal, "system_upgrade"
                )
                pending = uj.read_pending_op(install_dir)
                held_run = journal_lock_run_id(install_dir)
                in_flight = _in_flight_state(journal)
            if in_flight is not None:
                return _refusal(
                    label,
                    "pipeline-busy",
                    f"in-flight txn kind={in_flight.get('kind', '?')} "
                    f"target={in_flight.get('target', '?')} (run upgrade_status "
                    "to follow it)",
                )
            if pending is not None:
                return _refusal(
                    label,
                    "pipeline-busy",
                    f"pending op run_id={pending.run_id} kind={pending.kind} "
                    f"armed_at={pending.armed_at} — poll upgrade_status",
                )
            # NIT-1 (P2.2 tidy cycle-3 carry-over, closed P2.3 B3.5): the
            # pre-tidy conjunct (cooldown != "clear" and not
            # cooldown.startswith("clear")) survived the simplification
            # as a loose PREFIX match. Pin the test to the exact value
            # domain of _cooldown_state's clear sentinel — "clear" is the
            # only clear-valued state the helper emits, and a prefix test
            # would silently admit any future "clear…"-prefixed state.
            if cooldown != "clear":
                return _refusal(
                    label,
                    "cooldown-active",
                    f"rollback cooldown {cooldown} (ADR-005: 10-min "
                    "anti-flapping) — promotes refused until it lapses",
                )
            if held_run is not None:
                return _refusal(
                    label,
                    "pipeline-busy",
                    f"per-env lock held (run_id={held_run}) — retry via upgrade_status",
                )
            try:
                scripts_dir = _resolve_scripts_dir(install_dir)
            except (OSError, RuntimeError) as exc:
                # Tidier #2 — a resolution error is a CLEAN refusal, never
                # the generic "system_upgrade failed:" escape: the pin is
                # operator-actionable (an absolute path is required) and the
                # nonce is NOT burned (the burn happens further down).
                return _refusal(
                    label,
                    "scripts-dir-unresolvable",
                    f"scripts dir could not be resolved to an absolute path "
                    f"({type(exc).__name__}: {exc}) — fix "
                    "ENSEMBLE_UPGRADE_SCRIPTS_DIR (an absolute path is "
                    "required) or unset it to use the source checkout — "
                    "nonce NOT burned",
                )
            if scripts_dir is None or not (scripts_dir / "promote.sh").is_file():
                return _refusal(
                    label,
                    "executor-scripts-unavailable",
                    "cannot resolve scripts/upgrade/promote.sh (set "
                    "ENSEMBLE_UPGRADE_SCRIPTS_DIR or run from a source checkout)",
                )

            # ARM (§6.3): lock + pending-op written BEFORE returning.
            # Live: carry the nonce record's run_id — the dry-run that minted
            # the nonce and the armed op share one cross-death join key. The
            # nonce was fully VALIDATED read-only by the 3-factor gate above
            # (match / unused / unexpired); the single-use burn happens only
            # AFTER the lock is ours, so a busy-lock race refusal never
            # wastes the nonce (no re-run of dry_run for a lock never taken).
            run_id = (
                confirmed_action.run_id
                if confirmed_action is not None
                else mint_run_id()
            )
            acquired, busy_run = journal_lock_acquire(install_dir, run_id)
            if not acquired:
                return _refusal(
                    label,
                    "pipeline-busy",
                    f"per-env lock held (run_id={busy_run or '?'}) — retry via upgrade_status",
                )
            if empress_basis:
                # The BOUNDS are re-read UNDER the lock — the gate's count
                # was taken before the lock was ours, and a concurrent arm
                # must not slip past it (the house arm-side re-check).
                from daemon.services import empress_lovely_care as _el

                _c_short = uj.empress_lovely_care_budget_count(
                    install_dir, "promote", _el.PROMOTE_WINDOW_SHORT_H * 3600
                )
                _c_long = uj.empress_lovely_care_budget_count(
                    install_dir, "promote", _el.PROMOTE_WINDOW_LONG_H * 3600
                )
                if (
                    _c_short >= _el.PROMOTE_MAX_PER_6H
                    or _c_long >= _el.PROMOTE_MAX_PER_24H
                ):
                    journal_lock_release(install_dir)
                    return _refusal(
                        label,
                        "empress-lovely-care-budget-exhausted",
                        f"the Empress promote allowance is exhausted "
                        f"(6h: {_c_short}/{_el.PROMOTE_MAX_PER_6H}, "
                        f"24h: {_c_long}/{_el.PROMOTE_MAX_PER_24H}) — "
                        "re-checked under the lock (a concurrent arm "
                        "consumed the allowance); the arm did not happen.",
                    )
            # ── v0.15.3 P1 Item 3: ARM PREFLIGHT (pre-nonce-burn) ──────────
            # Runs AFTER the lock is ours (correct serialization — the plan's
            # recommended between-lock-and-burn slot) but BEFORE the nonce
            # burn below, so a refused preflight NEVER wastes the nonce. Each
            # check carries its own D-FA2.2 reason token: lock released +
            # refusal journaled (best-effort via _refusal → the live
            # read-only carve-out applies) + clean return — the arm simply
            # did not happen.
            #
            # Check 1 — scripts resolvable. Redundant with the pre-lock
            # refusal above by intent (defense-in-depth): REUSES the existing
            # ``executor-scripts-unavailable`` token.
            if scripts_dir is None or not (scripts_dir / "promote.sh").is_file():
                journal_lock_release(install_dir)
                return _refusal(
                    label,
                    "executor-scripts-unavailable",
                    "arm preflight: cannot resolve scripts/upgrade/promote.sh "
                    "(set ENSEMBLE_UPGRADE_SCRIPTS_DIR or run from a source "
                    "checkout)",
                )
            # Check 1b — stop-script sibling present + executable (the
            # v0.29.16 promote-halt class, 2026-11-11; H2 tidier round 3).
            # lib.sh ``stop_via_stop_script`` resolves the stop script as the
            # SIBLING one level up of the CALLING script's dir — W4's single
            # source of truth (promote.sh lives in scripts/upgrade/, so the
            # leg is ``<scripts_dir>/../stop-ensemble.sh``); the old
            # ``$(pwd)/scripts/stop-ensemble.sh`` fallback is DELETED (dead
            # in the install layout, and it masked a missing sibling with
            # rc=127). A missing sibling aborts MID-STOP → B4 abort, flip
            # never reached. The exec-bit requirement is CONSERVATIVE
            # HARDENING, not a runtime need: every consumer invokes ``bash
            # "$stop_script"`` and lib.sh's own resolution needs only the
            # file — the gate holds the sibling to a launcher-grade
            # contract. No packaging lane ships that file, so the canonical
            # source is the repo checkout's ``scripts/stop-ensemble.sh`` —
            # copy it to the expected path + chmod +x. Fail-closed: ANY
            # probe error counts as missing.
            stop_script = scripts_dir.parent / "stop-ensemble.sh"
            try:
                stop_script_ready = stop_script.is_file() and os.access(
                    stop_script, os.X_OK
                )
            except OSError:
                stop_script_ready = False
            if not stop_script_ready:
                journal_lock_release(install_dir)
                return _refusal(
                    label,
                    "preflight-stop-script-missing",
                    f"arm preflight: stop-script sibling not usable at "
                    f"{stop_script} (must exist AND carry the exec bit — "
                    "conservative hardening: every consumer invokes "
                    "`bash stop-ensemble.sh`, so exec is NOT a runtime "
                    "requirement; lib.sh itself only tests -f) — the "
                    "promote stop step resolves the SIBLING one level up "
                    "of the CALLING script's dir (lib.sh "
                    "stop_via_stop_script: <scripts_dir>/../stop-ensemble.sh "
                    "— the W4 single source of truth; the old "
                    "$(pwd)/scripts fallback is DELETED) and a missing "
                    "sibling aborts rc=127 MID-STOP (bash: No such file or "
                    "directory — the v0.29.16 2026-11-11 halt class; a "
                    "pre-D3 install layout carried ONLY watchdog-watcher.sh "
                    "under scripts/, so a partially-installed tree lacks "
                    "the sibling entirely); fix: "
                    f"copy the repo scripts/stop-ensemble.sh to {stop_script} "
                    "chmod +x — nonce NOT burned",
                )
            # Check 2 — argv/env construction works. The shared verified-arm
            # helpers from Item 1 run against a synthetic op built exactly
            # like the durable one below — the construction must not raise
            # and the note fields must be sane strings.
            try:
                if not isinstance(run_id, str) or not run_id:
                    raise TypeError(
                        f"run_id must be a non-empty string, got {run_id!r}"
                    )
                if confirmed_source is not None and not isinstance(
                    confirmed_source, str
                ):
                    raise TypeError(
                        "confirmed_source must be a string, got "
                        f"{type(confirmed_source).__name__}"
                    )
                probe_op = PendingOp(
                    run_id=run_id,
                    kind="promote",
                    env=self_env,
                    target=version,
                    nonce_consumed=confirmed_action is not None,
                    # The receipt must be TRUTHFUL: the Empress basis has
                    # NO human confirmation and NO nonce.
                    confirmed_by_human=(
                        False if empress_basis else confirmed_source is not None
                    ),
                    confirmed_source=confirmed_source,
                    authorization_basis=(
                        "empress_lovely_care" if empress_basis else "nonce"
                    ),
                )
                if uj.is_verified_arm(probe_op):
                    argv_ext_probe, env_ext_probe = uj._verified_arm_extras(
                        probe_op
                    )
                    note = env_ext_probe.get("F2_VERIFIED_NOTE", "")
                    if not isinstance(note, str) or not note:
                        raise TypeError(
                            "F2_VERIFIED_NOTE must be a non-empty string, got "
                            f"{type(note).__name__}"
                        )
                elif uj.is_empress_arm(probe_op):
                    # The SIBLING branch: the Empress basis rides the
                    # attested-arm extras (--operator-attested +
                    # ENSEMBLE_UPGRADE_LIVE) — NEVER the f2-verified pair.
                    argv_ext_probe, env_ext_probe = uj._attested_arm_extras(
                        probe_op
                    )
                else:
                    argv_ext_probe, env_ext_probe = [], {}
            except (TypeError, AttributeError, KeyError, ValueError) as exc:
                # Schema regression (AttributeError / KeyError) must NOT be
                # masqueraded as the expected preflight-argv-unconstructable
                # token — log the traceback AND return the refusal so the
                # tool remains never-raises.
                logger.warning(
                    "arm preflight: verified-arm argv/env construction "
                    "failed (%s: %s)",
                    type(exc).__name__,
                    exc,
                    exc_info=True,
                )
                journal_lock_release(install_dir)
                return _refusal(
                    label,
                    "preflight-argv-unconstructable",
                    f"arm preflight: verified-arm argv/env construction failed "
                    f"({type(exc).__name__}: {exc}) — nonce NOT burned",
                )
            # Check 3 — argv syntactic validity: every flag the verified arm
            # would append must exist in promote.sh's case statement (READ
            # ONLY — promote.sh is never edited by this check). A flag the
            # script does not know would die at its unknown-flag trap (exit
            # 78) AFTER the nonce was spent.
            if argv_ext_probe:
                try:
                    promote_sh = (scripts_dir / "promote.sh").read_text(
                        encoding="utf-8"
                    )
                except OSError:
                    promote_sh = ""
                for flag in argv_ext_probe:
                    if not re.search(
                        rf"^[ \t]*{re.escape(flag)}\)", promote_sh, re.MULTILINE
                    ):
                        journal_lock_release(install_dir)
                        return _refusal(
                            label,
                            "preflight-argv-malformed",
                            f"arm preflight: promote.sh at {scripts_dir} has no "
                            f"case for {flag} — the flag would hit the "
                            "unknown-flag trap (exit 78); nonce NOT burned",
                        )
            # ── Check 4 — phase6 (T6.5/T6.9/T6.10): scripts-dir provenance ──
            # The Q1 HYBRID floor, acquired at ARM time from the FILE
            # (<scripts_dir>/lib.sh, bounded first-N-KB read — B3) and
            # judged HERE, BEFORE consume_pending_action below, so a
            # refusal NEVER burns the nonce (D6-4's sequencing clause —
            # otherwise the guard would consume the very ceremony it
            # protects, R-G). The refusal applies EXCLUSIVELY to an
            # explicitly pinned ENSEMBLE_UPGRADE_SCRIPTS_DIR (a deliberate
            # operator choice); a fallback resolution (module-repo /
            # install_dir/scripts) only ever WARNS (§4.2 — backward
            # compatibility). Journal-always provenance (D6-3/SC14/W5):
            # the arm row carries scripts_dir + the lib.sh digest + the
            # git revision + the local-edit state, on EVERY arm — pass,
            # warn, or refusal — so the ceremony's audit trail names the
            # exact tree that ran.
            prov_verdict: ScriptsProvenanceVerdict
            prov_detail: str
            prov_verdict, prov_detail = scripts_dir_provenance_verdict(
                scripts_dir,
                floor_commit=(PIPELINE_SCRIPTS_FLOOR_COMMIT or None),
                env=os.environ,
            )
            if prov_verdict == "refuse" and not os.environ.get(
                "ENSEMBLE_UPGRADE_SCRIPTS_DIR", ""
            ).strip():
                prov_verdict = "warn"
                prov_detail = (
                    "fallback-dir (no explicit ENSEMBLE_UPGRADE_SCRIPTS_DIR "
                    "pin — refusal downgraded to WARNING, §4.2): "
                    f"{prov_detail}"
                )
            try:
                uj.journal_history_append(
                    install_dir,
                    "arm-scripts-provenance",
                    f"verdict={prov_verdict} {prov_detail}",
                )
            except uj.JournalTorn:
                # virgin install (no nonce flow journaled yet): init the
                # skeleton ONCE and retry — the row is journal-always.
                try:
                    uj.journal_init(install_dir)
                    uj.journal_history_append(
                        install_dir,
                        "arm-scripts-provenance",
                        f"verdict={prov_verdict} {prov_detail}",
                    )
                except (uj.JournalTorn, OSError):
                    logger.warning(
                        "arm-scripts-provenance row lost (journal "
                        "unavailable) — verdict=%s detail=%s",
                        prov_verdict,
                        prov_detail,
                    )
            except OSError as exc:
                logger.warning(
                    "arm-scripts-provenance row failed (%s: %s) — "
                    "verdict=%s",
                    type(exc).__name__,
                    exc,
                    prov_verdict,
                )
            if prov_verdict == "refuse":
                # ── D4-b (self-service-promote Wave 5, §2.6): the ARM-TIME
                # READER — the scripts-pin SELF-ADVANCE. At this point a
                # refusal on a FALLBACK dir has already been downgraded to
                # a warning above, so a surviving refusal is an EXPLICITLY
                # PINNED dir (F12 carve-out untouched: non-git dirs never
                # reach a refusal). When the class is BEHIND-FLOOR, the pin
                # is advanced to the target release's own source_commit
                # (worktree-local HEAD move — NEVER fetch), journaled as
                # `arm-scripts-advance`, and the guard re-judged (it must
                # now arm). When the advance is IMPOSSIBLE the arm refuses
                # PRE-NONCE with the NEW additive token
                # `scripts-advance-unavailable` + the exact hand command
                # (nonce NOT burned — the burn is further down); byte
                # PARITY failures refuse with `scripts-pin-drift`. Every
                # OTHER refusal class falls through to the EXISTING
                # stale-scripts-dir refusal UNCHANGED (W-1/W-3 legs).
                if os.environ.get(
                    "ENSEMBLE_UPGRADE_SCRIPTS_DIR", ""
                ).strip():
                    adv_status, adv_detail = scripts_pin_self_advance(
                        scripts_dir,
                        floor_commit=(PIPELINE_SCRIPTS_FLOOR_COMMIT or None),
                        target_commit=None,
                        manifest=manifest,
                    )
                    if adv_status == "advanced":
                        try:
                            uj.journal_history_append(
                                install_dir,
                                "arm-scripts-advance",
                                f"scripts pin self-advanced: {adv_detail} "
                                f"scripts_dir={scripts_dir} "
                                "ownership=release-lane-written "
                                "(stage-time writer; arm-time reader "
                                "recovered a missed stage advance)",
                            )
                        except (uj.JournalTorn, OSError) as exc:
                            logger.warning(
                                "arm-scripts-advance row failed (%s) — "
                                "the advance itself stands", exc,
                            )
                        prov_verdict, prov_detail = (
                            scripts_dir_provenance_verdict(
                                scripts_dir,
                                floor_commit=(
                                    PIPELINE_SCRIPTS_FLOOR_COMMIT or None
                                ),
                                env=os.environ,
                            )
                        )
                        if prov_verdict != "refuse":
                            try:
                                uj.journal_history_append(
                                    install_dir,
                                    "arm-scripts-provenance",
                                    f"verdict={prov_verdict} {prov_detail} "
                                    "(re-judged after arm-scripts-advance)",
                                )
                            except (uj.JournalTorn, OSError):
                                pass
                        # a still-refusing re-judgement falls through to
                        # the existing refusal below with the FRESH detail
                    elif adv_status == "unavailable":
                        try:
                            uj.journal_history_append(
                                install_dir,
                                "arm-scripts-advance",
                                f"advance UNAVAILABLE: {adv_detail}",
                            )
                        except (uj.JournalTorn, OSError):
                            pass
                        journal_lock_release(install_dir)
                        return _refusal(
                            label,
                            "scripts-advance-unavailable",
                            f"arm preflight: the pinned scripts dir is "
                            f"behind the floor and cannot self-advance — "
                            f"{adv_detail} — nonce NOT burned (the arm "
                            "simply did not happen; nothing consumed)",
                        )
                    elif adv_status == "drift":
                        try:
                            uj.journal_history_append(
                                install_dir,
                                "arm-scripts-advance",
                                f"advance REFUSED: {adv_detail}",
                            )
                        except (uj.JournalTorn, OSError):
                            pass
                        journal_lock_release(install_dir)
                        return _refusal(
                            label,
                            "scripts-pin-drift",
                            f"arm preflight: {adv_detail} — nonce NOT "
                            "burned (the arm simply did not happen; "
                            "nothing consumed)",
                        )
                    # "not-eligible" ⇒ fall through, unchanged
                # D4-b: a SUCCESSFUL advance re-judged the guard to a
                # non-refuse verdict above (prov_verdict reassigned) —
                # the arm proceeds and this refusal is SKIPPED. Any other
                # path leaves prov_verdict == "refuse" and the EXISTING
                # refusal fires with its original (or fresh re-judged)
                # detail — byte-identical to the pre-Wave-5 behavior.
                if prov_verdict == "refuse":
                    journal_lock_release(install_dir)
                    return _refusal(
                        label,
                        "stale-scripts-dir",
                        f"arm preflight: {prov_detail} — nonce NOT burned "
                        "(the arm simply did not happen; nothing consumed)",
                    )
            # ── Step 0b — promote-time BACKUP-ARTIFACT VALIDATION ───────────
            # (promote-db-preflight-validation, T3.) The ceremony no longer
            # dumps the live database per promote (the Emperor's ruling): it
            # validates the NEWEST daily backup artifact's registry row (lane
            # `pgdumpall`) over the sanctioned pooled PostgreSQL channel —
            # under the held lock, AFTER every busy/cooldown/lock/provenance
            # refusal and BEFORE the nonce burn, so a refusal never spends the
            # nonce and never writes a pending_op.
            #
            # LIVE ONLY (M2): the registry lives in the live database; the
            # dev/demo/sandbox environments have no such relation, so there the
            # validation is a documented no-op that the ARMED output states
            # EXPLICITLY (never a silent pass). The MODE gate (the
            # db_preflight parameter) applies in EVERY environment.
            #
            # The verdict logic lives in upgrade_db_preflight — the injectable
            # seam, called as a MODULE-ATTRIBUTE lookup at call time (so a
            # test patches THAT attribute). This block carries no
            # test-awareness branch and never inspects the engine: it
            # journals, records, discloses and refuses. Nothing else.
            #
            # LOCK-RELEASE BELT (cycle-4 BLOCKING-1): the flag-gated `finally`
            # below is the SINGLE release point for EVERY non-success exit of
            # this block — every refusal, every exception class (Exception /
            # OSError / TypeError / CancelledError / KeyboardInterrupt /
            # SystemExit alike, including the FIRST await inside the held
            # lock — the registry read) and any return made before the flag
            # flips. Success KEEPS the lock: the tool hands it to the
            # executor at drain (the promote executor acquires the lock
            # itself at preflight; releasing here would leave two lock
            # holders). A BARE `finally: release` would break that handoff.
            # M2 (lock-release order): NO arm releases early. `_refusal`
            # journals through `_journal_refusal_event` →
            # `journal_history_append`, an UNLOCKED read-modify-write of
            # state.json (it never acquires the lock; caller discipline is
            # the serializer). Releasing before `_refusal` put that RMW
            # OUTSIDE the lock (the clobber hazard); holding the lock until
            # the belt makes every refusal append a LOCKED write. The
            # `pipeline-busy` carve-out there keys on the reason token, never
            # on the lock, so the row is not suppressed by holding it.
            db_preflight_handoff_ok = False
            # L6: the env-skip verdict is built from the module CONSTANT
            # (``SKIPPED-BY-ENV``), never a hand-typed ``SKIPPED`` — the
            # identity-unchanged skip below prints ``SKIPPED`` and the two
            # verdicts must stay shape-distinguishable in ceremony output.
            db_preflight_line = (
                f"db-preflight: {udp.VERDICT_SKIPPED_BY_ENV.upper()} "
                f"(self_env={self_env}) — the backup-artifact registry lives in "
                "the live database only; no validation ran"
            )
            db_preflight_verdict = None
            try:
                # LEGEND: bare (N) = the T3 write steps; (1c)(N) = the
                # exception-ladder arms. Both label spaces appear in this block.
                # ONLY. The probe IS the `ensure_extensions` call below: it is
                # the FIRST write of this block, it re-reads the journal, and a
                # torn/absent/unparseable journal makes it raise `JournalTorn`
                # BEFORE any further write of this block (no history row, no
                # D3 record, no evidence append). A journal torn at arm ENTRY
                # never reaches here at all — it is refused PRE-lock as
                # `journal-unavailable` by the `_journal_read` above — so this
                # only closes the read→slot window (a concurrent tear or a
                # hand-edit in between).
                # UNIQUE EFFECT of this probe: the `db_preflight` seed. The verdict
                # function's own `journal_read` raises `JournalTorn` before any write,
                # so the refusal outcome is identical either way.
                uj.ensure_extensions(install_dir)
                db_preflight_verdict = await udp.evaluate_db_preflight(
                    manager,
                    install_dir,
                    mode=db_preflight,
                    self_env=self_env,
                )
                if db_preflight_verdict.verdict == udp.VERDICT_REFUSED:
                    db_preflight_token = (
                        db_preflight_verdict.token or udp.TOK_REGISTRY_UNAVAILABLE
                    )
                    if db_preflight_token != udp.TOK_JOURNAL_TORN:
                        # (2) The journal-ALWAYS refusal row — written WITH
                        # THE LOCK STILL HELD, BEFORE the release. On live,
                        # `_refusal` skips journaling (the carve-out), so this
                        # row is the ONLY audit trail of the refusal. The
                        # journal-torn refusal is the ONE refusal that writes
                        # NO row (the journal is the unavailable substrate).
                        uj.journal_history_append(
                            install_dir,
                            udp.EVENT_REFUSED,
                            db_preflight_verdict.detail,
                        )
                    return _refusal(
                        label,
                        db_preflight_token,
                        f"arm preflight: {db_preflight_verdict.detail} — nonce "
                        "NOT burned (the arm simply did not happen; nothing "
                        "consumed)",
                    )
                if db_preflight_verdict.verdict != udp.VERDICT_SKIPPED_BY_ENV:
                    # (3)/(4) The journal-ALWAYS pass row + (5) the D3 record.
                    # Both are LOAD-BEARING: the row is the audit trail, the
                    # record is the skip memory — a failed write fails CLOSED
                    # below (arm 3), never a silent half-validated arm.
                    db_preflight_event = (
                        udp.EVENT_VALIDATED
                        if db_preflight_verdict.verdict == udp.VERDICT_VALIDATED
                        else udp.EVENT_SKIPPED
                    )
                    uj.journal_history_append(
                        install_dir, db_preflight_event, db_preflight_verdict.detail
                    )
                    db_preflight_record = db_preflight_verdict.record
                    if not isinstance(db_preflight_record, dict):
                        raise TypeError(
                            f"{db_preflight_verdict.verdict} db-preflight verdict "
                            "carried no D3 record"
                        )
                    uj.record_db_preflight(install_dir, db_preflight_record)
                    db_preflight_line = (
                        f"db-preflight: {db_preflight_verdict.verdict.upper()} "
                        f"artifact={db_preflight_verdict.artifact} "
                        f"finished_at={db_preflight_verdict.finished_at_iso} "
                        f"age={db_preflight_verdict.age_s}s "
                        f"bound={db_preflight_verdict.bound_s}s — the effective "
                        "data-loss age of the restore point this promote relies "
                        "on (metadata validation: the lane's own integrity "
                        "verdict + bytes + freshness; the bytes are never "
                        "re-read)"
                    )
                # The last write of a validated/skipped outcome succeeded —
                # control now proceeds toward Step 0c and the nonce burn with
                # the lock KEPT for the executor handoff.
                db_preflight_handoff_ok = True
            except uj.JournalTorn:
                # (1c)(1) NO row — the journal is the unavailable substrate on
                # this path (the pre-write probe or one of this check's own
                # writes raised it). The lock stays held through `_refusal`
                # (M2 — the belt is the single release; the refusal append
                # is a locked write, and on this path the torn journal makes
                # it a logged no-op inside `_journal_refusal_event`).
                return _refusal(
                    label,
                    udp.TOK_JOURNAL_TORN,
                    "arm preflight: the journal tore inside the backup-artifact "
                    "check (RACE-WINDOW-ONLY — a journal torn at arm entry is "
                    "refused earlier, pre-lock, as journal-unavailable) — "
                    "nonce NOT burned (the arm simply did not happen; nothing "
                    "consumed)",
                )
            except OSError as exc:
                # (1c)(3) The check's OWN journal/record write failed — BOTH
                # sibling arms are mirrored (the arm-scripts-provenance shape
                # at the sibling write): a path whose verdict ALREADY refused
                # keeps its SPECIFIC token (that row is best-effort); a
                # validated/skipped path FAILS CLOSED, because there the row
                # IS the audit trail and the record IS the skip memory — the
                # arm never proceeds on an outcome it could not record.
                if (
                    db_preflight_verdict is not None
                    and db_preflight_verdict.verdict == udp.VERDICT_REFUSED
                ):
                    logger.warning(
                        "upgrade_tools: db_preflight_refused row LOST "
                        "(%s: %s) — the specific refusal proceeds (the row is "
                        "best-effort): %s",
                        type(exc).__name__,
                        exc,
                        db_preflight_verdict.detail,
                    )
                    return _refusal(
                        label,
                        db_preflight_verdict.token or udp.TOK_REGISTRY_UNAVAILABLE,
                        f"arm preflight: {db_preflight_verdict.detail} — nonce "
                        "NOT burned (the arm simply did not happen; nothing "
                        "consumed)",
                    )
                logger.warning(
                    "upgrade_tools: backup-artifact check WRITE FAILED (%s: %s) "
                    "— failing CLOSED (the validated/skipped row and the D3 "
                    "record are load-bearing)",
                    type(exc).__name__,
                    exc,
                )
                db_preflight_write_failed_detail = udp.artifact_less(
                    udp.TOK_REGISTRY_UNAVAILABLE,
                    f"check write failed ({type(exc).__name__})",
                )
                return _refusal(
                    label,
                    udp.TOK_REGISTRY_UNAVAILABLE,
                    f"arm preflight: {db_preflight_write_failed_detail} — nonce NOT "
                    "burned (the arm simply did not happen; nothing consumed)",
                )
            except Exception as exc:  # noqa: BLE001 — fail-closed, never raises
                # (1c)(4) ANY other unexpected failure (a defect in the new
                # module, a row shape the NULL guards did not anticipate, an
                # engine failure the verdict function did not map) — FAIL
                # CLOSED: the best-effort row first (its own failure is
                # logged, never raised), the nonce unspent, no pending_op, and
                # the lock released by the belt.
                db_preflight_unexpected_detail = udp.artifact_less(
                    udp.TOK_REGISTRY_UNAVAILABLE,
                    f"unexpected {type(exc).__name__} before handoff",
                )
                logger.warning(
                    "upgrade_tools: backup-artifact check raised %s — failing "
                    "CLOSED (db-preflight-registry-unavailable): %s",
                    type(exc).__name__,
                    exc,
                )
                _db_preflight_refused_row_best_effort(
                    install_dir, db_preflight_unexpected_detail
                )
                return _refusal(
                    label,
                    udp.TOK_REGISTRY_UNAVAILABLE,
                    f"arm preflight: {db_preflight_unexpected_detail} — nonce NOT "
                    "burned (the arm simply did not happen; nothing consumed)",
                )
            except BaseException as exc:  # noqa: BLE001 — NEVER swallowed
                # (1c)(5) asyncio.CancelledError / KeyboardInterrupt /
                # SystemExit: NEVER converted into a tool string (the house
                # "never BaseException" rider) — the best-effort row first,
                # then the cancellation PROPAGATES; the belt releases the lock
                # as it unwinds.
                db_preflight_interrupted_detail = udp.artifact_less(
                    udp.TOK_REGISTRY_UNAVAILABLE,
                    f"interrupted ({type(exc).__name__}) before handoff",
                )
                _db_preflight_refused_row_best_effort(
                    install_dir, db_preflight_interrupted_detail
                )
                raise
            finally:
                if not db_preflight_handoff_ok:
                    journal_lock_release(install_dir)
            # ── Step 0c — arm-time journalctl capture (AC-OBS-1 / C-7) ────
            # The daemon app log rotates at 10 MB (~15-20 min) and the
            # AGENT lanes cannot reach journalctl or /var/log at all ⇒ the
            # incident window is gone by the time a human reads it. The TOOL
            # lane can: this captures a bounded excerpt of the relevant
            # units into the RUN NARRATIVE before the ceremony starts.
            #
            # BEST-EFFORT + a JOURNALED VERDICT (captured /
            # unavailable+reason) and NEVER ARM-BLOCKING (the journal-read
            # privilege of the service user is unverified — Appendix B #7).
            # It is an OBSERVABILITY step, never a gate: the capture sits
            # AFTER the provenance guard (a refusal never wastes it) and
            # BEFORE the nonce burn.
            try:
                jc_verdict = uj.arm_journalctl_capture(
                    install_dir, run_id, uj._ceremony_env_scope([self_env])
                )
            except Exception as exc:  # noqa: BLE001 — never blocks the arm
                jc_verdict = (
                    f"unavailable reason=capture-error({type(exc).__name__})"
                )
            try:
                uj.journal_history_append(
                    install_dir, "arm-journal-capture", jc_verdict
                )
            except uj.JournalTorn:
                # virgin install (no nonce flow journaled yet): init the
                # skeleton ONCE and retry — the row is journal-always.
                try:
                    uj.journal_init(install_dir)
                    uj.journal_history_append(
                        install_dir, "arm-journal-capture", jc_verdict
                    )
                except (uj.JournalTorn, OSError):
                    logger.warning(
                        "arm-journal-capture row lost (journal unavailable) "
                        "— verdict=%s",
                        jc_verdict,
                    )
            except OSError as exc:
                logger.warning(
                    "arm-journal-capture row failed (%s: %s) — verdict=%s",
                    type(exc).__name__,
                    exc,
                    jc_verdict,
                )
            # ── Step 0d — the ARM-TIME ROLLBACK-TARGET INVARIANT (LD-3 / ────
            # AC-D5-14, self-service-promote Wave 3) ───────────────────────
            # At ARM, pre-nonce: the would-be rollback target (the current
            # symlink's release) must be present ∧ not quarantined ∧
            # rollback_safe — else REFUSE with a named reason. This
            # converts the most common mid-ceremony halt-for-human class
            # (the M4/M5/missing-dir 8b halt arms) into an arm-time
            # refusal: a ceremony that could not roll back safely never
            # starts. The nonce is NOT burned (the refusal precedes
            # consume_pending_action).
            try:
                inv = _armtime_rollback_target_invariant(install_dir)
            except Exception as inv_err:  # noqa: BLE001 — fail-closed below
                inv = (
                    "refuse",
                    "rollback-target-unprobeable",
                    f"the rollback-target invariant could not be evaluated "
                    f"({type(inv_err).__name__}: {inv_err}) — fail-closed: "
                    f"the arm refuses rather than start a ceremony whose "
                    f"recovery path is unknown",
                )
            if inv[0] == "refuse":
                journal_lock_release(install_dir)
                return _refusal(
                    label,
                    inv[1],
                    f"arm preflight: {inv[2]} — nonce NOT burned (the arm "
                    f"simply did not happen; nothing consumed)",
                )
            if inv[0] == "note":
                logger.info(
                    "upgrade_tools: arm-time rollback-target invariant: %s",
                    inv[2],
                )
            try:
                if confirmed_action is not None:
                    uj.consume_pending_action(
                        install_dir, confirmed_action, confirmed_msg_id
                    )
                uj.journal_init(install_dir)
                uj.ensure_extensions(install_dir)
                if empress_basis:
                    # The allowance is CONSUMED FIRST (the arm-side
                    # increment discipline): an arm that dies mid-envelope
                    # still consumed the budget (over-count = safe). Under
                    # the caller-held lock, so the read-modify-write is
                    # race-free.
                    uj.empress_lovely_care_window_append(
                        install_dir, "promote", run_id
                    )
                    uj.journal_history_append(
                        install_dir,
                        "empress_lovely_care_arm",
                        f"kind=promote run_id={run_id} target={version} "
                        f"source={empress_state.source} basis=empress_lovely_care",
                    )
                op = PendingOp(
                    run_id=run_id,
                    kind="promote",
                    env=self_env,
                    target=version,
                    reason=f"upgrade to {version}",
                    armed_by_instance=current_instance_id,
                    owner_pid=os.getpid(),
                    owner_kind="tool-arm",
                    expires_at=iso_plus(now_iso(), uj.PENDING_OP_EXPIRE_PROMOTE_S),
                    nonce=confirmed_action.nonce if confirmed_action else None,
                    nonce_consumed=confirmed_action is not None,
                    # TRUTHFUL receipt: on the Empress basis there was NO
                    # human confirmation and NO nonce — the journal must
                    # never claim otherwise.
                    confirmed_by_human=(
                        False if empress_basis else confirmed_source is not None
                    ),
                    confirmed_source=confirmed_source,
                    authorization_basis=(
                        "empress_lovely_care" if empress_basis else "nonce"
                    ),
                    db_preflight=db_preflight,
                )
                uj.write_pending_op(install_dir, op)
                # Post-Restart Arm-Notify (ADR-039 + ADR-044): ride the SAME
                # caller-acquired journal lock as ``pending_op`` (the wake is
                # structurally inseparable from the arm; architecture delta
                # #3 — atomicity is BY the caller's lock, not the journal's).
                # INSIDE the same lock-holding ``try`` so a torn journal /
                # OSError unwinds BOTH writes.
                _arm_pending_wake_for_op(
                    manager, install_dir, op, current_instance_id
                )
            except (JournalTorn, OSError, KeyError) as exc:
                journal_lock_release(install_dir)
                return f"Error: system_upgrade failed while arming: {type(exc).__name__}: {exc}"

            marker_ok = _set_execution_marker(
                manager,
                current_instance_id,
                {
                    "kind": "promote",
                    "env": self_env,
                    "run_id": run_id,
                    "target": version,
                    "install_dir": str(install_dir),
                    "scripts_dir": str(scripts_dir),
                    "port": _self_port(manager),
                },
            )
            return "\n".join(
                [
                    f"UPGRADE ARMED — run_id={run_id} env={self_env} target={version} mode=promote",
                    "executes: after this turn completes (deferred — daemonized promote.sh)",
                    f"post-restart: the arm is recorded (run_id=\"{run_id}\"); on daemon restart an auto-wake will be delivered to this instance to report the outcome — no user action required; kill-switch: ENSEMBLE_POST_RESTART_ARM_NOTIFY=0 in <install_dir>/.env",
                    f"journal: releases/state.json txn opened (started_at={op.armed_at}, owner=exec-pending)",
                    f"scripts provenance: verdict={prov_verdict} ({prov_detail})",
                    db_preflight_line,
                    (
                        f"live-confirmation: nonce consumed (confirmed_source={confirmed_source})"
                        if confirmed_action is not None
                        else (
                            f"confirmation: Empress_Lovely_Care authorization "
                            f"(basis={op.authorization_basis} source={empress_state.source} "
                            f"run_id={run_id} nonce=none)"
                            if op.authorization_basis in uj.EMPRESS_AUTHORIZATION_BASES
                            else "confirmation: none required (non-live target)"
                        )
                    ),
                    f"trigger: {'post-turn-callback armed' if marker_ok else 'post-turn callback unavailable — fallback (boot sweep)'}",
                    busy,
                ]
            )
        except Exception as exc:  # never raise — structured error string
            logger.warning(
                "system_upgrade failed for instance=%s: %s", current_instance_id, exc
            )
            return f"Error: system_upgrade failed: {type(exc).__name__}: {exc}"

    system_upgrade._full_doc_ = """\
Arm the P2.1 promote pipeline (stop → flip → start → gate → commit |
auto-rollback) for THIS daemon's own environment. Arm → return → poll:
the tool returns "UPGRADE ARMED run_id=..." immediately (armed/deferred —
no execution inside the call; N5 wording, P2.3 B3.5) — the daemonized
promote.sh fires at end-of-turn and survives the daemon's own death (the
normal case when upgrading the daemon you run on).
Track it with upgrade_status(run_id=...); the terminal state
(committed / rolled-back / halted-for-human) is readable post-restart.

Args:
    target_env: MUST equal the daemon's own environment
        (dev|demo|live|sandbox; explicit ENSEMBLE_SELF_ENV marker when
        staged, otherwise auto-derived from launch evidence —
        D-FA2.3 supersession, 2026-09-22). Self-env unresolved (no
        marker, no opt-out via false, no auto-derive signal) →
        env-marker-absent; cross-env → env-self-match.
    version: Target release name; default: latest staged-but-not-current
        release (quarantined ones skipped; "latest" is semver-aware —
        1.2.10 outranks 1.2.9, non-numeric tags sort lexically below
        numeric ones).
    user_confirmed: LIVE only (ignored on demo/dev/sandbox — the user
        directive makes non-live free). Necessary, NEVER sufficient: a
        fabricated true does not unlock live.
    dry_run: DEFAULT TRUE (D-FA2.2). dry_run=true → preflight (plan +
        journal/lock/cooldown state) with NO pipeline mutation; on live
        it issues the confirmation nonce. dry_run=false → arm.
    nonce: LIVE only — the nonce issued by a prior dry_run, which the
        user must have echoed back in their reply.
    db_preflight: OPTIONAL promote-time backup-artifact validation mode —
        absent = validation-only (the newest daily backup artifact's
        registry row is validated under the held lock; live only).
        "full-dump" is REFUSED (db-preflight-full-dump-unavailable — no
        VM-side dump leg exists); any other value is REFUSED
        (db-preflight-mode-unknown). The value is bound into the pending op
        and never crosses the executor boundary.
    authorize_by: WHICH AUTHORIZATION BASIS arms this call. DEFAULT
        "nonce" — the 3-factor human ceremony, byte-identical to before
        (the default NEVER silently degrades to the flag basis).
        "empress_lovely_care" — the operator-set Empress_Lovely_Care FLAG is the
        authorization: NO nonce is minted, none is consumed, and the
        receipt says so truthfully (confirmed_by_human=false,
        nonce_consumed=false, nonce=none, basis=empress_lovely_care). The
        flag basis is LIVE-only (a non-live target refuses with
        empress-lovely-care-live-only), promotes the NEWEST staged-not-current
        release only (an explicit older version refuses with
        empress-lovely-care-explicit-target-refused), requires a staged +
        manifest-safe + rollback-safe target, and is bounded by the
        journal-durable allowance (<=1 per 6h, <=2 per 24h). The arm
        carries promote.sh's EXISTING honest attestation lane
        (--operator-attested) plus the separate ENSEMBLE_UPGRADE_LIVE=1
        factor — NEVER the f2-verified-closed flag, which would stamp a
        fabricated f2_verified_closed:true into the journal.

LIVE 3-factor gate (§4.3, enforced server-side BEFORE any live action):
(1) user_confirmed=true param; (2) this turn triggered by a user-origin
message — registry-backed classification (verdict §4): the exact source
"api" (HTTP chat path), or any REGISTERED source whose daemon-controlled
source_type is one of telegram/slack/discord/whatsapp (see
upgrade_journal.classify_user_origin — the single source of truth;
webhook has no adapter and never arms); (3) that HUMAN message's CONTENT
contains the action-binding nonce (single-use, TTL 480min (8h), persisted in
the journal — survives daemon death). A fabricated param fails (2); a
self-echoed nonce in an agent/internal-origin message fails (2)+(3).
NOTE: this initiative never exercises the live happy path — live
refusals only.

Refusal reasons (distinct tokens): invalid-target-env,
env-marker-absent, env-self-match, target-not-staged,
target-quarantined, manifest-unsafe (rollback_safe=false),
rollback-cap-exceeded (12/24h), cooldown-active, pipeline-busy (open
txn / armed pending-op / lock held — names the run_id),
user-confirmation-missing, nonce-mismatch, nonce-expired (also when
ttl_expires_at is unparseable — fail-closed), nonce-instance-mismatch
(the nonce was minted for another instance), nonce-action-mismatch
(the nonce was minted for a different kind/env/target than this call —
the nonce is action-bound, §4.2(b)), nonce-already-used,
nonce-verification-unavailable, executor-scripts-unavailable,
scripts-dir-unresolvable (the scripts dir could not be resolved to an
absolute path — a broken ENSEMBLE_UPGRADE_SCRIPTS_DIR pin; fail-closed,
never a generic crash), preflight-stop-script-missing (the arm
preflight's stop-script sibling is missing or not executable — the
v0.29.16 2026-11-11 promote-halt class: the stop step resolves the SIBLING
leg only (the old fallback is deleted); a missing sibling aborts the stop;
fail-closed BEFORE the nonce burn),
preflight-argv-unconstructable, preflight-argv-malformed (the executor
argv/env could not be constructed — fail-closed BEFORE the nonce burn),
no-staged-install, journal-unavailable (install dir
resolves but the journal is torn/absent), layout-divergence,
reason=db-preflight-registry-unavailable (the dump-lane registry could not
be read: relation absent / unreadable / query failed / connection refused /
pool exhausted / client- or server-side timeout / a future-dated row beyond
the clock-skew tolerance — the artifact-less detail names the cause),
reason=db-preflight-no-backup (zero rows for lane pgdumpall),
reason=db-preflight-artifact-broken (the NEWEST overall row is not
integrity_ok=true — names the artifact),
reason=db-preflight-artifact-empty (bytes <= 0),
reason=db-preflight-artifact-stale (finished_at older than the freshness
bound — names artifact + age + bound),
reason=db-preflight-journal-torn (RACE-WINDOW-ONLY — a journal torn at arm entry
is refused earlier as journal-unavailable, pre-lock; this token fires only
if the journal tears between the arm-time read and the backup-artifact
check, or if the check's own history write raises JournalTorn),
reason=db-preflight-full-dump-unavailable (the full-dump opt-in — no VM-side
dump leg exists; refused at dry-run time too, before any nonce is minted),
reason=db-preflight-mode-unknown (an unrecognised db_preflight mode — likewise
refused at dry-run time, before any nonce is minted).

Never auto-retry a refusal — relay it verbatim (the LLM never decides
go/rollback).
"""

    return [release_info, upgrade_status, system_restart, system_upgrade]


# ═══════ Phase 6 (promote-preflight-hang): scripts-dir provenance guard ═══════
#
# POSITION IS LOAD-BEARING: this block lives at the END of the module,
# BELOW the system_upgrade arm path. Pack I's C5 pin (the no-nonce-burn
# sequencing check) locates the guard by searching for the seam's call
# expression BEFORE the first ``consume_pending_action(`` occurrence in
# this file — if these ``def`` lines sat above the arm path, the pin would
# match a definition instead of the call site and be vacuous. Relocate
# only downwards.

# INTERIM RE-PIN (2026-12-01, one-transport ruling): the executor family now
# DECLARES scripts/maintenance/disk_sweep_fence.sh, so the floor must name a
# commit that CONTAINS the whole shipped set — the old value (50921ed65…)
# predates the fence and the arm-time coverage gate refuses it. This value is
# the branch tip that carries the fence and the whole family
# (a21c6e2b00e2e72d661a4bf1648ef6fba26ad338); the RELEASE BUMP re-pins FLOOR
# + REV to the merge commit per D6-8 (the two travel together — the scripts
# stamp in scripts/upgrade/lib.sh carries the SAME sha).
PIPELINE_SCRIPTS_FLOOR_COMMIT = "fd26b10328fc3f8319274c1eab032de01f885ee2"
"""The Q1 floor (D6-10, leader ruling FINAL): the commit that introduced
the preflight-hang fix, compared against a pinned scripts dir's HEAD by
git ancestry at arm time.

OWNER: this lane's release process (D-F7/T6.15) — the value does not
exist until the lane merges, so the MECHANISM ships here and the VALUE is
written by the release bump, at the same cadence as the
``PIPELINE_SCRIPTS_REV`` stamp in scripts/upgrade/lib.sh (D6-8 — the two
travel together). stage.sh FAILS THE RELEASE when this constant is unset,
unresolvable, or not an ancestor of the built tree (T6.15/AC15), so an
empty value never ships in a correctly-made release; the arm-time guard
below treats an unset floor as the fail-closed command-error class
(refuse on an explicitly pinned dir — the loud backstop that makes a
mis-made release detectable at the ceremony; WARNING-only on a fallback
dir). The daemon constant and the release manifest must carry the SAME
value."""

# B3: the stamp acquisition window — a bounded first-N-KB read of
# <scripts_dir>/lib.sh (the stamp sits in the header block, well inside).
PIPELINE_SCRIPTS_STAMP_WINDOW_BYTES = 64 * 1024

# The refuse detail names the sync command (T6.5/AC5): git ancestry is the
# predicate, so the remedy is a fetch + checkout to a floor-descendant
# (W4: ">= this rev" is meaningless for unordered SHAs).
_SYNC_REMEDY = (
    "Remedy: sync the pinned scripts dir (git fetch origin && git checkout "
    "<a-floor-descendant>, scoped to scripts/ — the W4 ancestry predicate), "
    "or move the ENSEMBLE_UPGRADE_SCRIPTS_DIR pin; see the runbook section "
    "'ceremony scripts provenance'"
)

_STAMP_RE = re.compile(
    r'(?m)^PIPELINE_SCRIPTS_REV="?([0-9A-Za-z._/-]+)"?[ \t]*$'
)

# M5 (tidier, 2026-10-30): the verdict is a CLOSED vocabulary. It used to be
# a bare ``str`` compared by equality — a typo ("refused") compiled, reviewed
# clean and silently took the ARM branch, i.e. the fail-closed guard degraded
# to fail-open exactly where a ceremony starts. ``Literal`` makes the typo a
# type error and keeps the three verdicts greppable.
ScriptsProvenanceVerdict = Literal["arm", "warn", "refuse"]


def _pipeline_stamp_and_sha(scripts_dir: Path) -> tuple[str | None, str]:
    """``(stamp, lib.sh digest)`` — the B3 acquisition.

    The stamp is parsed from a bounded first-N-KB read of
    ``<scripts_dir>/lib.sh``; the digest covers the FULL file (which bytes
    will actually run — a tree can change under a path; linear cost)."""
    lib = scripts_dir / "lib.sh"
    h = hashlib.sha256()
    try:
        with lib.open("rb") as fh:
            head = fh.read(PIPELINE_SCRIPTS_STAMP_WINDOW_BYTES)
            h.update(head)
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
    except OSError as exc:
        return None, f"<unreadable:{type(exc).__name__}>"
    m = _STAMP_RE.search(head.decode("utf-8", errors="replace"))
    return (m.group(1) if m else None), h.hexdigest()



def scripts_dir_provenance_verdict(
    scripts_dir: Path | str,
    floor_commit: str | None = None,
    env: dict[str, str] | None = None,
) -> tuple[ScriptsProvenanceVerdict, str]:
    """Arm-time scripts-dir provenance verdict — phase6 §4.2 (T6.5/T6.9/
    T6.10/T6.11).

    Returns ``(verdict, detail)`` with verdict in ``{"arm", "warn",
    "refuse"}``:

    * explicit-pin refusal semantics are the CALLER's carve-out — this
      function judges the DIR; ``system_upgrade`` downgrades a refusal to
      a warning when the dir was NOT resolved via an explicit
      ``ENSEMBLE_UPGRADE_SCRIPTS_DIR`` pin (fallback dirs only ever warn);
    * git dir: the stamp MUST parse from ``<dir>/lib.sh`` (B3 — the file
      is the input, never the executor echo); the floor comparison is GIT
      ANCESTRY (``git -C <dir> merge-base --is-ancestor <floor> HEAD``) —
      pass iff ancestor; a missing/unknown floor object or command error
      REFUSES (a tree that does not contain the fix commit object cannot
      contain the fix; D6-10). An unset floor refuses fail-closed on this
      branch. A checkout carrying local edits still ARMS (the state rides
      the detail as a journaled WARNING, never a refusal);
    * non-git dir: WARNING-ONLY (Q2/D6-11) — a stamp arms, no stamp
      warns; NO refusal is reachable from that branch (AC11);
    * a probe that cannot RUN at all (git absent/unusable, 30 s bound) is
      the W-1 class: a git-SHAPED dir refuses (D6-10 command-error — the
      ancestry is unverifiable), a non-git dir warns. It is never an
      exception, and never an "arm" on a claim that could not be checked;
    * ``ENSEMBLE_ALLOW_STALE_SCRIPTS=1`` (per-invocation only, never
      persisted — T6.12) bypasses the check with a loud warn verdict.

    The detail line always carries the full provenance (path, lib.sh
    digest, stamp, and — on a git dir — the revision + local-edit state)
    so the journal-always arm row (SC14/W5) is constructible from it.
    """
    e = os.environ if env is None else env
    path = Path(scripts_dir)
    if not path.is_dir() or not (path / "lib.sh").is_file():
        return (
            "refuse",
            f"scripts-dir-unusable: {path} does not contain a lib.sh — not "
            f"a pipeline scripts tree; {_SYNC_REMEDY}",
        )
    stamp, lib_sha = _pipeline_stamp_and_sha(path)
    # (g) 2026-12-22 satellites roll-repair: the provenance must pin the
    # file that DECIDES whether a row lands (journal_splice.py — the C4 fence
    # + the ceremony-scoped waiver), not only lib.sh (the writer). A reader
    # of the arm row could otherwise not tell which fence version produced
    # it.
    try:
        # S4 (2026-12-23 cycle 3): hashlib is imported at MODULE level (the
        # function-local alias was a leftover from the guard's first cut).
        _js_sha = hashlib.sha256((path / "journal_splice.py").read_bytes()).hexdigest()
    except FileNotFoundError:
        _js_sha = "absent"
    except OSError as exc:
        _js_sha = f"unreadable:{getattr(exc, 'errno', '?')}"
    provenance = (
        f"scripts_dir={path} lib.sh_sha256={lib_sha} "
        f"journal_splice.py_sha256={_js_sha} "
        f"stamp={stamp or 'absent'}"
    )
    if str(e.get("ENSEMBLE_ALLOW_STALE_SCRIPTS", "")).strip() == "1":
        return (
            "warn",
            "stale-scripts-allowed: ENSEMBLE_ALLOW_STALE_SCRIPTS=1 "
            "(per-invocation only — never persisted to .env, T6.12) "
            f"bypasses the provenance check; {provenance} "
            f"floor={floor_commit or '<unset>'}",
        )

    rev_rc, rev_out, rev_err = uj.bounded_git_probe(
        path, "rev-parse", "--verify", "HEAD"
    )
    if rev_rc != 0 and rev_rc != uj.GIT_PROBE_ERROR_RC and (path / ".git").exists():
        # W2 (code council 2026-10-30): git ANSWERS 128 (not the 255 probe
        # sentinel) for "not a git repository" — and for dubious ownership
        # (`safe.directory`), a corrupt/unreadable `.git`, and a gitfile
        # whose worktree metadata was pruned. Those are COMMAND-ERROR cases on
        # a GIT-SHAPED dir: the ancestry is unverifiable, so the dir must
        # REFUSE (D6-10) exactly like the 255 band. Before this arm the case
        # fell through to the non-git branch, where a self-asserted stamp
        # ARMED — FAIL-OPEN on the very gate that must stop a stale scripts
        # dir, since a stamp cannot prove ancestry.
        return (
            "refuse",
            f"git-probe-failed (git-shaped dir): git rev-parse rc={rev_rc} "
            f"({(rev_err or rev_out).strip() or 'no detail'}) — ancestry is "
            f"UNVERIFIABLE on a dir that IS git-shaped (dubious ownership, "
            f"corrupt/pruned .git, or a broken gitfile); {provenance} "
            f"floor={floor_commit or '<unset>'}; {_SYNC_REMEDY}",
        )
    if rev_rc == uj.GIT_PROBE_ERROR_RC:
        # W-1 (verifier 2026-10-30): the PROBE ITSELF failed — git is absent
        # or unusable, or the 30 s bound tripped. This is NOT the "not a git
        # dir" observation (git answers 128 for that), so it must never be
        # silently folded into the non-git branch, where a stamped dir would
        # ARM on an unverified ancestry. Two classes:
        #   * git-SHAPED dir (``.git`` present): the D6-10 command-error class
        #     — ancestry is unverifiable, so REFUSE (an explicitly pinned dir
        #     is judged, the caller's fallback carve-out still downgrades);
        #   * non-git dir: Q2/D6-11 — the stamp IS the provenance, so the
        #     ordinary stamp/no-stamp WARN applies (never a new refusal class,
        #     and never an "arm" on a claim we could not check).
        probe_detail = (
            "git-probe-error: the git probe could not run "
            f"({rev_err.strip() or 'no detail'}) — ancestry is UNVERIFIABLE; "
            f"{provenance} floor={floor_commit or '<unset>'}"
        )
        if (path / ".git").exists():
            return (
                "refuse",
                f"git-probe-error (git-shaped dir): {probe_detail}; "
                f"{_SYNC_REMEDY}",
            )
        return ("warn", f"git-probe-error (non-git dir): {probe_detail}")
    if rev_rc == 0:
        rev = rev_out.strip()
        # A3 (code council, 2026-10-30): the local-edit state is an AUDIT
        # ARTEFACT, never a gate input — so probe it with the cheapest
        # predicate that still answers the question the row asks ("are there
        # uncommitted changes to TRACKED content?"). `git status --porcelain`
        # was ~90 % of the measured probe cost (0.08-0.11 s vs 0.00 s for
        # rev-parse) because it stats and formats the whole tree and scans
        # untracked paths. `diff-index --quiet HEAD --` is one fork, stops at
        # the first difference, and ignores untracked files entirely.
        # Conservative reading preserved: rc 0 => clean, ANY other rc
        # (1 = differences, 128/255 = unknown/error) => report dirty — never
        # claim a clean tree we could not observe.
        _s_rc, _s_out, _s_err = uj.bounded_git_probe(
            path, "diff-index", "--quiet", "HEAD", "--"
        )
        del _s_out, _s_err  # only the rc is meaningful for a --quiet probe
        edited = _s_rc != 0
        prov_git = (
            f"{provenance} git_rev={rev} dirty={'yes' if edited else 'no'}"
        )
        if stamp is None:
            return (
                "refuse",
                "stamp-absent: PIPELINE_SCRIPTS_REV is unparsable from "
                f"{path}/lib.sh (bounded first-"
                f"{PIPELINE_SCRIPTS_STAMP_WINDOW_BYTES // 1024}KiB read, "
                f"B3 — the tree predates the preflight-hang fix); "
                f"{_SYNC_REMEDY}; {prov_git}",
            )
        if not floor_commit:
            return (
                "refuse",
                "floor-unset: PIPELINE_SCRIPTS_FLOOR_COMMIT is empty in "
                "this daemon build — the release process must set it "
                "(T6.15/AC15; D6-10 command-error class ⇒ fail-closed "
                "refuse); escape hatch: ENSEMBLE_ALLOW_STALE_SCRIPTS=1 "
                f"(per-invocation only); {prov_git}",
            )
        anc_rc, _, anc_err = uj.bounded_git_probe(
            path, "merge-base", "--is-ancestor", floor_commit, "HEAD"
        )
        if anc_rc == 0:
            return (
                "arm",
                f"floor-ancestor-ok: {prov_git} floor={floor_commit}",
            )
        if anc_rc == 1:
            return (
                "refuse",
                "stale-scripts: HEAD "
                f"{rev} does NOT contain the floor commit {floor_commit} "
                f"as an ancestor (D6-10/Q1 — however NEW the tree is, it "
                f"lacks the fix); {_SYNC_REMEDY}; {prov_git}",
            )
        return (
            "refuse",
            "floor-object-unknown: git merge-base --is-ancestor "
            f"{floor_commit} HEAD errored (rc={anc_rc}: "
            f"{anc_err.strip()[:120] or 'no stderr'}) — a tree that "
            "does not contain the fix commit object cannot contain the "
            f"fix (D6-10); {_SYNC_REMEDY}; {prov_git}",
        )

    # Q2/D6-11 (FINAL): a NON-git pinned dir is WARNING-ONLY — never
    # refused. The stamp + digest are the provenance. No ``refuse`` return
    # is reachable from this branch (AC11 — pinned by Pack I I5).
    if stamp is not None:
        return (
            "arm",
            f"non-git-with-stamp: {provenance} (no git ancestry "
            "available — Q2: the stamp is the provenance)",
        )
    return (
        "warn",
        f"non-git-no-stamp: WARNING only, never a refusal (Q2/D6-11); "
        f"{provenance}",
    )


# ── D4-b (self-service-promote Wave 5, §2.6): the ARM-TIME READER — the
# scripts-pin SELF-ADVANCE. Called ONLY after the provenance guard
# refused an EXPLICITLY PINNED dir in the BEHIND-FLOOR class; the guard's
# own git-ancestry predicate is BYTE-UNCHANGED (this is a separate step,
# not a guard edit). The advance is a WORKTREE-LOCAL HEAD move — NEVER a
# fetch (the daemon has no SSH path in the systemd env).
#
# Statuses (closed vocabulary):
#   "not-eligible" — the refusal is not the behind-floor class (probe
#       error / floor-unset / stamp-absent / unusable dir / the pin is
#       already at-or-after the floor): the caller falls through to the
#       EXISTING refusal unchanged (byte-identical W-1/W-3 behavior).
#   "advanced"     — pin HEAD == T now; detail names T_old→T_new +
#       coverage + parity (the caller journals `arm-scripts-advance` and
#       re-judges the guard, which must now return arm).
#   "unavailable"  — the advance is IMPOSSIBLE (no source_commit in the
#       target manifest / T not sha-shaped / T absent locally / floor not
#       contained in T / a family path missing at T / the flock or the
#       checkout failed): the caller refuses PRE-NONCE with the NEW
#       additive token `scripts-advance-unavailable` + the exact command
#       to run by hand (nonce NOT burned, lock released, no pending_op).
#   "drift"        — the byte-parity gate failed (the tree at T does not
#       match the payload manifest's scripts_manifest sha256): the caller
#       refuses with the NEW additive token `scripts-pin-drift`.

_SHA40_RE = re.compile(r"^[0-9a-f]{40}$")


def _advance_remedy(pin_root: Path, target: str, why: str) -> str:
    """The EXACT hand command for a scripts-advance-unavailable refusal
    (AC-D4-2) — class-specific, copy-pasteable."""
    return (
        f"Remedy ({why}): run by hand — "
        f"git -C {pin_root} fetch origin && "
        f"git -C {pin_root} checkout --detach {target} "
        "(the daemon never fetches: no SSH path in the systemd env)"
    )


_PID_MAX_BOUND = 4_194_304  # 2^22 — the kernel's pid_max hard ceiling on
# 64-bit Linux; an owner file naming a pid ABOVE this can never name a
# real process (and os.kill would raise OverflowError, not
# ProcessLookupError) — unattributable, never stolen from.


def _advance_lock_steal_verdict(
    lock_dir: Path,
) -> tuple[bool, str, str | None]:
    """Cycle-2 MAJOR-4 + cycle-3 A3: may the stale-break STEAL this lock?

    Returns ``(may_steal, refusal_reason, owner_raw)`` — the refusal
    reason is ``""`` when the steal is sanctioned, and ``owner_raw``
    carries the owner-file bytes the verdict QUALIFIED on (the CAS
    re-check retires only the dir that still answers to those bytes).
    NEVER RAISES (cycle-3 A3 — the escaped OverflowError class): any
    unexpected failure computing the verdict folds to
    ``(False, reason, None)``; a verdict that cannot be computed never
    sanctions a steal.

    The m4 stale-break gated on the DIR MTIME alone — but the namespace
    had no heartbeat refresh, so a long LIVE checkout's lock crossed the
    300s line and was rmtree'd from under its live holder. The steal now
    requires ALL of:

    * the ``owner`` file names a DEAD pid (``uj._pid_alive`` — EPERM
      counts as ALIVE, fail-closed; a missing/unreadable/non-numeric
      owner file is UNATTRIBUTABLE and is never stolen — a human clears
      it), and
    * the dir mtime is >300s stale, and
    * the ``heartbeat`` file is >300s stale (a missing heartbeat falls
      back to the dir mtime — the holder never refreshed).

    A LIVE owner is never stolen from regardless of clock age. The shell
    lane's steal gate (executor_family.sh) implements the identical
    protocol.
    """
    try:
        return _advance_lock_steal_verdict_impl(lock_dir)
    except Exception as exc:  # pragma: no cover — the never-raises net
        return False, (
            f"the steal verdict could not be computed "
            f"({type(exc).__name__}: {str(exc)[:120]}) — an unverifiable "
            "verdict never sanctions a steal (clear the lock by hand: "
            f"{lock_dir})"
        ), None


def _advance_lock_steal_verdict_impl(
    lock_dir: Path,
) -> tuple[bool, str, str | None]:
    now = time.time()
    try:
        dir_age = now - lock_dir.stat().st_mtime
    except OSError:
        dir_age = float("inf")
    try:
        owner_raw = (lock_dir / "owner").read_text(encoding="utf-8").strip()
    except OSError:
        return False, (
            "the owner file is missing/unreadable — the holder cannot be "
            "attributed; a live holder is never stolen from (clear the "
            f"lock by hand: {lock_dir})"
        ), None
    if not (owner_raw.isascii() and owner_raw.isdigit()):
        return False, (
            f"the owner file does not name a pid ({owner_raw!r}) — the "
            "holder cannot be attributed; a live holder is never stolen "
            f"from (clear the lock by hand: {lock_dir})"
        ), None
    try:
        owner_pid = int(owner_raw)
    except ValueError:
        return False, (
            f"the owner file does not name a pid ({owner_raw!r}) — the "
            "holder cannot be attributed; a live holder is never stolen "
            f"from (clear the lock by hand: {lock_dir})"
        ), None
    if owner_pid <= 0:
        return False, (
            f"the owner file does not name a pid ({owner_raw!r}) — the "
            "holder cannot be attributed; a live holder is never stolen "
            f"from (clear the lock by hand: {lock_dir})"
        ), None
    if owner_pid > _PID_MAX_BOUND:
        # cycle-3 A3: an out-of-range pid can never name a real process
        # and os.kill would raise OverflowError (not ProcessLookupError)
        # — the class that escaped the never-raises contract. Bounded
        # here, unattributable, never stolen from.
        return False, (
            f"the owner file does not name a pid ({owner_raw!r} exceeds "
            f"the kernel pid_max ceiling {_PID_MAX_BOUND}) — the holder "
            "cannot be attributed; a live holder is never stolen from "
            f"(clear the lock by hand: {lock_dir})"
        ), None
    try:
        hb_age = now - (lock_dir / "heartbeat").stat().st_mtime
    except OSError:
        hb_age = dir_age  # no heartbeat was ever written — the dir clock is it
    if uj._pid_alive(owner_pid):
        return False, (
            f"a LIVE owner (pid {owner_pid}) holds the lock — never stolen "
            f"from a live holder (dir {dir_age:.0f}s, heartbeat "
            f"{hb_age:.0f}s old); retry"
        ), None
    if not (dir_age > 300.0 and hb_age > 300.0):
        return False, (
            f"the holder (pid {owner_pid}) is gone but the lock is not yet "
            f"stale-breakable (dir {dir_age:.0f}s, heartbeat {hb_age:.0f}s "
            "old; BOTH must exceed 300s); retry"
        ), None
    return True, "", owner_raw


def _advance_marker_drop(marker: Path) -> None:
    try:
        marker.unlink()
    except OSError:
        pass


def _advance_marker_reclaimable(marker: Path) -> bool:
    """Is a blocking steal-won marker reclaimable? It is when it names a
    DEAD stealer (crashed mid-transition — the marker outlived it), an
    impossible pid (no live stealer can own it), or is ancient (>3600s —
    pid-reuse doubt cannot keep a transition wedged forever). A marker
    naming a LIVE pid inside the window is NOT reclaimable — that
    transition is in flight; fail-closed refuse."""
    try:
        parts = marker.read_text(encoding="utf-8").split()
        pid, ts = int(parts[0]), int(parts[1])
    except (OSError, ValueError, IndexError, OverflowError):
        return False  # unreadable/malformed — a human clears it
    if pid <= 0 or pid > _PID_MAX_BOUND:
        return True  # impossible pid — no live stealer can own it
    if uj._pid_alive(pid) and (time.time() - ts) < 3600.0:
        return False
    return True


def _advance_lock_acquire(lock_dir: Path) -> tuple[bool, str]:
    """Acquire the advance lock (ONE namespace with the shell lane's
    ``_stage_advance_lock_acquire``). Returns ``(held, reason)`` — the
    reason is ``""`` when held. NEVER RAISES.

    Fast path: the atomic ``mkdir`` (EEXIST ⇒ held elsewhere).

    Held path — the CYCLE-3 A2 TRUE-CAS steal, single winner by
    construction (the pre-A2 rename-aside let 2–3 stealers interleave:
    each qualified independently, then each renamed *whatever sat at
    the path* aside and mkdir'd — a second stealer's rename succeeded
    against the first stealer's freshly-installed LIVE lock; measured:
    both lanes advanced, nondeterministic HEAD):

    1. ``_advance_lock_steal_verdict`` qualifies the holder (dead pid,
       both clocks >300s) — unchanged, and it now returns the owner
       bytes it qualified on.
    2. EXCLUSIVE CLAIM: hard-link a claim file to
       ``<lock>.steal-won``. link(2) is EEXIST-atomic — exactly ONE
       stealer wins (rename/mkdir cannot do this conditionally: rename
       silently REPLACES an empty dir). A marker naming a
       dead/impossible/ancient stealer is reclaimed once (crash
       recovery); one naming a live stealer blocks fail-closed.
    3. RETIRE the stale dir (uncontested — every other stealer lost
       the link) and RE-VERIFY the retired dir still answers to the
       verdict's owner bytes; a mismatch (the dir was replaced between
       verdict and retire) is restored best-effort and refused.
    4. ``mkdir`` the freed path — EEXIST means a concurrent
       NON-stealing acquirer won it; the stealer LOSES and refuses.

    Every loser exits without touching the winner's lock; the marker is
    dropped on every exit of the claim winner.
    """
    try:
        os.mkdir(lock_dir)
        return True, ""
    except FileExistsError:
        pass
    except OSError as exc:
        return False, (
            f"cannot create the advance lock dir {lock_dir} "
            f"({type(exc).__name__}: {exc}) — concurrent arms could "
            "interleave HEAD moves"
        )
    may_steal, why_not, owner_qualified = _advance_lock_steal_verdict(
        lock_dir)
    if not may_steal:
        return False, why_not
    marker = lock_dir.with_name(lock_dir.name + ".steal-won")
    claim = lock_dir.with_name(
        f"{lock_dir.name}.steal-claim.{os.getpid()}")
    claimed = False
    for attempt in (0, 1):
        try:
            claim.write_text(
                f"{os.getpid()} {int(time.time())}\n", encoding="utf-8")
        except OSError as exc:
            return False, (
                f"the steal claim could not be staged "
                f"({type(exc).__name__}: {exc}) — the steal never started"
            )
        try:
            os.link(claim, marker)
            claimed = True
            break
        except FileExistsError:
            if attempt == 0 and _advance_marker_reclaimable(marker):
                try:
                    marker.unlink()
                except OSError:
                    pass
                continue
            return False, (
                "another steal owns the transition (the steal-won marker "
                f"at {marker} names a live stealer) — single-winner CAS; "
                "retry"
            )
        except OSError as exc:
            return False, (
                f"the steal claim link failed ({type(exc).__name__}: "
                f"{exc}) — the steal never started"
            )
        finally:
            try:
                claim.unlink()
            except OSError:
                pass
    if not claimed:
        return False, "the steal claim could not be won"
    retired = lock_dir.with_name(
        f"{lock_dir.name}.retired.{os.getpid()}")
    try:
        os.rename(lock_dir, retired)
    except OSError as exc:
        _advance_marker_drop(marker)
        return False, (
            f"the steal retire failed ({type(exc).__name__}: {exc}) — "
            "the lock path changed under the steal; retry"
        )
    try:
        retired_owner = (retired / "owner").read_text(
            encoding="utf-8").strip()
    except OSError:
        retired_owner = None
    if retired_owner != owner_qualified:
        # the dir at the path was REPLACED between the verdict and the
        # retire (a human clear + a fresh acquirer) — restore the live
        # replacement best-effort and refuse; never steal it.
        restored = False
        try:
            os.rename(retired, lock_dir)
            restored = True
        except OSError:
            pass
        _advance_marker_drop(marker)
        return False, (
            "the lock dir at the path was REPLACED after the verdict — "
            + ("the replacement is restored" if restored else
               f"the replacement is parked at {retired} (clear by hand)")
            + "; never stolen (fail-closed)"
        )
    try:
        os.mkdir(lock_dir)
    except OSError:
        shutil.rmtree(retired, ignore_errors=True)
        _advance_marker_drop(marker)
        return False, (
            "the steal lost the free path to a concurrent acquirer — "
            "single-winner CAS; retry"
        )
    try:
        (lock_dir / "owner").write_text(
            f"{os.getpid()}\n", encoding="utf-8")
        (lock_dir / "heartbeat").write_text(
            f"{int(time.time())}\n", encoding="utf-8")
    except OSError:
        pass  # advisory: the dir itself is the lock
    shutil.rmtree(retired, ignore_errors=True)
    _advance_marker_drop(marker)
    return True, ""


def scripts_pin_self_advance(
    scripts_dir: Path,
    floor_commit: str | None,
    target_commit: str | None = None,
    manifest: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """Attempt the D4-b self-advance of an explicitly-pinned scripts
    worktree. Returns ``(status, detail)`` — see the status vocabulary
    above. NEVER fetches; journals NOTHING (the caller owns the journal
    rows); never raises.

    ``target_commit``: the staged release's ``manifest.source_commit``
    (passed explicitly or derived from ``manifest``).
    """
    pin_root = Path(scripts_dir).parents[1] if len(
        Path(scripts_dir).parents
    ) >= 2 else Path(scripts_dir)
    # ── eligibility: is the refusal the BEHIND-FLOOR class? ────────────
    if not floor_commit:
        return "not-eligible", "floor unset — not the behind-floor class"
    rev_rc, rev_out, _ = uj.bounded_git_probe(
        scripts_dir, "rev-parse", "--verify", "HEAD"
    )
    if rev_rc != 0:
        return "not-eligible", f"HEAD unresolvable (rc={rev_rc})"
    t_old = rev_out.strip()
    if not t_old:
        return "not-eligible", "HEAD empty"
    anc_rc, _, _ = uj.bounded_git_probe(
        scripts_dir, "merge-base", "--is-ancestor", floor_commit, "HEAD"
    )
    if anc_rc == 0:
        return "not-eligible", (
            f"HEAD {t_old[:12]} already contains the floor — the refusal "
            "is not the behind-floor class"
        )
    if anc_rc != 1:
        return "not-eligible", (
            f"floor ancestry probe rc={anc_rc} — unverifiable, not the "
            "behind-floor class"
        )
    # ── the target commit ──────────────────────────────────────────────
    t = target_commit
    if t is None and isinstance(manifest, dict):
        raw = manifest.get("source_commit")
        if isinstance(raw, str):
            t = raw.strip()
    if not t or not _SHA40_RE.match(t):
        return "unavailable", (
            "the target release's manifest carries no sha-shaped "
            "source_commit (staged by a pre-Wave-5 stage lane) — the pin "
            "cannot be self-advanced to the release's own source commit; "
            + _advance_remedy(pin_root, "<the-release-source-commit>",
                              "no source_commit")
        )
    # ── T present locally (NEVER fetch) ────────────────────────────────
    cf_rc, _, cf_err = uj.bounded_git_probe(
        scripts_dir, "cat-file", "-e", f"{t}^{{commit}}"
    )
    if cf_rc != 0:
        return "unavailable", (
            f"target commit {t} is NOT present in the pin worktree's "
            f"object store (git cat-file rc={cf_rc}: "
            f"{(cf_err or '').strip()[:120] or 'absent'}) — "
            "the daemon never fetches; "
            + _advance_remedy(pin_root, t, "target absent locally")
        )
    # ── floor ⊆ T ──────────────────────────────────────────────────────
    ft_rc, _, _ = uj.bounded_git_probe(
        scripts_dir, "merge-base", "--is-ancestor", floor_commit, t
    )
    if ft_rc != 0:
        return "unavailable", (
            f"floor {floor_commit[:12]} is NOT an ancestor of the target "
            f"{t[:12]} — the staged release predates the floor the daemon "
            "enforces; re-stage a release whose source contains the floor; "
            + _advance_remedy(pin_root, t, "floor not contained")
        )
    # ── whole-family coverage at T (AC-D4-7) ─────────────────────────
    missing: list[str] = []
    for rel in uj.EXECUTOR_FAMILY_PATHS:
        m_rc, _, _ = uj.bounded_git_probe(
            scripts_dir, "cat-file", "-e", f"{t}:{rel}"
        )
        if m_rc != 0:
            missing.append(rel)
    if missing:
        return "unavailable", (
            f"executor-family stamp coverage at target {t[:12]} is "
            f"NON-EMPTY ({len(missing)} missing: "
            f"{', '.join(missing[:4])}{'…' if len(missing) > 4 else ''}) — "
            "the target commit does not contain the whole shipped family; "
            + _advance_remedy(pin_root, t, "coverage non-empty")
        )
    # ── byte parity vs the payload manifest (AC-D4-4) ──────────────────
    if isinstance(manifest, dict):
        scripts_map = manifest.get("scripts_manifest")
        slice_map = manifest.get("daemon_slice_manifest")
        if not isinstance(scripts_map, dict) or not isinstance(slice_map, dict):
            return "unavailable", (
                "the target release's manifest carries no "
                "scripts_manifest/daemon_slice_manifest maps (pre-Wave-5 "
                "payload) — byte parity is unverifiable; "
                + _advance_remedy(pin_root, t, "manifest maps absent")
            )
        for rel in uj.EXECUTOR_FAMILY_PATHS:
            if rel.startswith("scripts/"):
                key, entry = rel[len("scripts/"):], scripts_map
            else:
                key, entry = rel, slice_map
            want = entry.get(key)
            if not isinstance(want, str):
                return "drift", (
                    f"scripts-pin-drift: family path {rel} is ABSENT from "
                    f"the payload manifest at key {key!r} — the payload and "
                    f"the pin tree at {t[:12]} disagree"
                )
            got = uj.bounded_git_blob_sha256(scripts_dir, t, rel)
            if got is None or got != want:
                return "drift", (
                    f"scripts-pin-drift: {rel} at target {t[:12]} hashes "
                    f"to {got or '<unprobeable>'} but the payload manifest "
                    f"records {want[:12]}… — the executing tree would NOT "
                    "be byte-identical to the shipped family; refusing "
                    "(the staged tree diverged from its own source commit)"
                )
    # ── MINOR-11 / review-fix m4 (2026-11-20): ONE lock namespace with the
    # stage lane. The shell advance (executor_family.sh) takes a MKDIR
    # DIR LOCK at `<pin_root>.scripts-advance.lock.d` (lib.sh's Bash-3.2/
    # BSD no-flock(1) constraint — the shell lane CANNOT flock); this
    # reader previously took an fcntl FILE lock at `.scripts-advance.lock`
    # — a DIFFERENT namespace: the two lanes did NOT exclude each other
    # and could interleave HEAD moves. The python side now acquires the
    # SAME dir lock with the SAME protocol the shell lane uses (mkdir ⇒
    # holder; owner/heartbeat files; release = rm -rf ONLY when the owner
    # file carries OUR pid — a foreign holder is never touched).
    #
    # CYCLE-2 MAJOR-4 (2026-11-20): the m4 stale-break gated on the DIR
    # MTIME ALONE — but the namespace had NO heartbeat refresh at all,
    # so a LONG LIVE checkout's lock crossed the 300s line and was
    # rmtree'd from under its live holder (measured: the shell and python
    # lanes both advanced concurrently, rc=0 both, nondeterministic pin
    # HEAD). The steal is now LIVENESS-GATED (both lanes, same protocol):
    # it fires ONLY when the owner file names a DEAD pid AND the dir
    # mtime AND the heartbeat are BOTH >300s stale — see
    # _advance_lock_steal_verdict; the shell holder refreshes its
    # heartbeat across the checkout (executor_family.sh
    # _adv_heartbeat_refresher), and this side re-stamps before its own
    # checkout. With that gate, "a foreign holder is never touched" is
    # true on EVERY path — release AND steal.
    lock_dir = Path(f"{pin_root}.scripts-advance.lock.d")
    # CYCLE-3 A2 (2026-11-20): the acquisition is now the TRUE-CAS
    # protocol (verdict + link-claim + retire + mkdir-CAS — see
    # _advance_lock_acquire): under N concurrent stealers EXACTLY ONE
    # wins, both lanes (the pre-A2 rename-aside measured 2–3 concurrent
    # winners — each rename succeeded against whatever sat at the path,
    # including another stealer's freshly-installed LIVE lock).
    lock_taken, lock_why = _advance_lock_acquire(lock_dir)
    if not lock_taken:
        return "unavailable", (
            f"advance lock HELD ({lock_dir}) — {lock_why}; "
            + _advance_remedy(pin_root, t, "lock")
        )
    try:
        (lock_dir / "owner").write_text(f"{os.getpid()}\n",
                                        encoding="utf-8")
        (lock_dir / "heartbeat").write_text(
            f"{int(time.time())}\n", encoding="utf-8")
    except OSError:
        # owner files are advisory (the dir itself is the lock)
        pass

    def _release_advance_lock() -> None:
        # release discipline mirrors lib.sh lock_release / the shell
        # advance: rm -rf ONLY when this process owns the lock dir (the
        # owner file carries our pid); a foreign holder is never touched.
        try:
            if (lock_dir / "owner").read_text(
                    encoding="utf-8").strip() == str(os.getpid()):
                shutil.rmtree(lock_dir)
        except OSError:
            pass

    try:
        # ── review-fix d11 (2026-11-20): fail-closed DIRTY-TREE guard —
        # `checkout --detach` only ever moves a CLEAN, operator-owned pin
        # worktree (§2.6(b)); a dirty tree would fold local edits into
        # the advanced HEAD or lose them. Refuse (never move); the
        # operator advances by hand.
        dirty_rc, dirty_out, _ = uj.bounded_git_probe(
            scripts_dir, "status", "--porcelain",
        )
        if dirty_rc != 0:
            return "unavailable", (
                "pin worktree cleanliness UNVERIFIABLE "
                f"(git status rc={dirty_rc}) — fail-closed per §2.6(b); "
                + _advance_remedy(pin_root, t, "cleanliness unprovable")
            )
        if dirty_out.strip():
            return "unavailable", (
                "the pin worktree is DIRTY "
                f"({len(dirty_out.strip().splitlines())} status entries) — "
                "the daemon never moves the HEAD of an operator-owned "
                "tree with local changes (§2.6(b) fail-closed; clean or "
                "commit the tree by hand, then re-arm); "
                + _advance_remedy(pin_root, t, "dirty tree")
            )
        # MAJOR-4: re-stamp the heartbeat immediately before this lane's
        # own (possibly long) checkout — the shell steal gate reads
        # heartbeat freshness; a freshly-dead holder's frozen stamp is
        # what lets BOTH lanes distinguish stale-dead from live-slow.
        try:
            (lock_dir / "heartbeat").write_text(
                f"{int(time.time())}\n", encoding="utf-8")
        except OSError:
            pass  # advisory: the dir itself is the lock; pid liveness gates
        ok, note = uj.bounded_git_checkout_detach(scripts_dir, t)
        if not ok:
            return "unavailable", (
                f"the worktree-local HEAD move FAILED ({note}); "
                + _advance_remedy(pin_root, t, "checkout failed")
            )
        return "advanced", (
            f"T_old={t_old[:12]} T_new={t[:12]} floor={floor_commit[:12]} "
            f"coverage=empty({len(uj.EXECUTOR_FAMILY_PATHS)} paths) "
            "parity=byte-identical lock=held-through-checkout "
            f"(shared mkdir namespace {lock_dir.name})"
        )
    finally:
        _release_advance_lock()

