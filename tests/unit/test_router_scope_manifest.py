"""Router-mount scope-declaration cage — oauth2-auth Phase 4 (D4.7,
AMENDED v1.1 / C1, AMEND v1.3 / F3) + G4.5.

**Cross-referenced with the P3 cage.** The P3 merge gate owns
``tests/integration/test_router_class_manifest.py`` (the CLASS column:
public / module_lane / protected / pd). THIS file is the P4 SCOPE
column: every ``api_router.include_router(...)`` mount in
``daemon/api.py`` must carry an explicit scope declaration — either

* decorated routes (``@require_scope(...)`` wrappers or
  ``dependencies=[scope_required(...)]`` per-route dependencies — both
  stamp ``required_scopes`` on their callables, see
  :mod:`daemon.auth.decorators`), or
* an explicit ``*`` WILDCARD entry in the pinned manifest below (the
  D9 default-``*`` posture for families the plan does not scope-map in
  v1 — declared, not silent).

The cage greps ``daemon/api.py`` for the SPECIFIC
``api_router.include_router(`` pattern (NOT the raw
``include_router(`` textual set — the F3-pinned census: 42 textual
matches at the current tree = 39 unconditional mounts + the 2
auth-ON-gated families (mcp-kb keys, auth-self) + the 1
gateway-flag-gated (WS) mount; the residual matches are the 2
app-level ``app.include_router(`` calls + prose comments,
documented in the P3 cage and NOT in this cage's match set). A NEW
mount that adds routes under a family absent from the manifest (or a
mount whose declaration drifted from the manifest) FAILS LOUDLY,
naming the family — the rogue-router leg proves the failure mode.

Manifest discipline: the scope column here and the class column in
``test_router_class_manifest.py`` are intentionally SEPARATE pins (one
may import the other's manifest for cross-checks; neither duplicates
the other's columns — no drift surface beyond the deliberate
two-column split).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.routing import APIRoute

from daemon.api import create_app
from daemon.auth.scopes import SCOPE_TAXONOMY, SCOPE_WILDCARD
from tests.helpers.auth_fixture import on_auth_config

REPO_ROOT = Path(__file__).resolve().parents[2]
API_PY = REPO_ROOT / "daemon" / "api.py"

#: The pinned SCOPE manifest — family (top-2 path segments) → declared
#: scope requirements. A family entry is either a frozenset of scopes
#: (EVERY route in the family must declare one of them) or the literal
#: wildcard ``{"*"}`` (explicitly undeclared-by-decorator; the D9 v1
#: posture). Families NOT listed here fail the cage.
#:
#: Sources of truth: [REQ] §5.4 per-router matrix + §7.3 minimum-scope
#: table + the commission's mapping ("mcp-servers mcp:read;
#: instances/messages/sources/jobs read+write splits; maintenance
#: writes maintenance:read; DB switch/snapshot admin
#: auth:admin/snapshot:write").
PINNED_SCOPE_MANIFEST: dict[str, frozenset[str] | str] = {
    # ── decorated families (scope-mapped per §5.4/§7.3) ─────────────
    "/api/database": "auth:admin",          # §5.4: DB switch admin
    "/api/instances": "instances:read|instances:write|messages:write",
    #   instances router (read/write split) + messages router (POSTs
    #   messages:write; message/event reads ride instances:read) —
    #   both mount under /api/instances.
    "/api/jobs": "jobs:read|jobs:write",    # §5.4: CRUD + mgmt + SSE
    "/api/maintenance": "maintenance:read|*",
    #   §5.4: WRITES carry maintenance:read (the Origin guard composes
    #   per NFR-14); /availability is the PUBLIC canary and /status,
    #   /runs/{id} reads stay undeclared (declared here as the mixed
    #   family's * member).
    "/api/mcp": "mcpkb:admin",              # T3.12 keys family (Mounts module-lane)
    "/api/mcp-servers": "mcp:read",         # §5.4/§7.3 row 7
    "/api/recovery": "auth:admin",          # §5.4: recovery admin
    "/api/settings": "snapshot:write|settings:read|settings:write|*",
    #   §5.4: snapshot-admin paths snapshot:write; all other settings
    #   routes stay undeclared (the family's * member).
    "/api/sources": "sources:write",        # + mappings router; the
    #   family is write-class in the v1 taxonomy (D4.2 has no
    #   sources:read) — reads ride sources:write by declaration.
    # wedge-capture (2026-10-22): the /api/wedge-captures family
    # mounts 4 routes (GET "" (list), GET /status, POST /capture,
    # GET /{capture_id}). Every route carries an explicit
    # ``maintenance:read`` scope — the EXISTING taxonomy entry for a
    # maintenance/diagnostic read. The family therefore declares that
    # scope (NOT a wildcard): the routes DO carry an explicit scope, so
    # the wildcard would be less precise than reality.
    "/api/wedge-captures": "maintenance:read",
    "/api/workspace": "workspace:read|*",    #   §5.4: reads workspace:read; PUT /{project_id}/file stays
    #   undeclared (NO workspace:write exists in the v1 taxonomy —
    #   declared gap, not an omission).
    # ── explicitly wildcarded families (the D9 default-* posture) ───
    "/api/agents": "*",
    "/api/notifications": "*",
    "/api/plane": "*",
    "/api/projects": "*",                   # + dlq + blueprints routers
    "/api/queues": "*",                     # + system_queues router
    "/api/schedules": "*",                  # not scope-mapped in v1
    "/api/skill-bank": "*",
    "/api/skills": "*",
    "/api/snapshots": "*",                  # §5.4 names no scope for the family
    # resource-cost-control P1 (aa95fc438): the /api/resources family
    # mounts 8 routes (GET /live, /history, /self-cost, /traceback,
    # /anomalies, /anomalies/{id}/evidence, /control-capabilities +
    # POST /profile) — none carries an @require_scope decoration
    # (observe-only seam; the degrade-never-503 posture ships
    # unauthenticated same-origin per the commission's house
    # posture), so the family manifests the wildcard D9 posture.
    "/api/resources": "*",
    "/api/tmp_images": "*",
    "/api/webhooks": "*",                   # MODULE-LANE (D19) — never OAuth2-gated
    "/api/work": "*",
    "/api/missions": "*",
    "/api/migration": "*",                  # SSE stream family
    "/api/auth": "*",                       # public-probe family (§5.3)
    "/api/health": "*",                     # PUBLIC
    "/api/info": "*",                       # PUBLIC
    # Phase B / agent-prompt-immutability T5/T6 — the 12-endpoint
    # prompt-version family. Every endpoint carries an explicit
    # @require_scope of one of the five minted prompts:* scopes
    # (T4 / phaseB-plan.md D11) — no wildcarded routes in this
    # family. The cage's _parse_scope_manifest_entry validator
    # confirms each named scope is in SCOPE_TAXONOMY at the
    # dedicated validation leg below.
    "/api/prompts": "prompts:read|prompts:submit|prompts:approve|prompts:audit|prompts:write",
    # Memoir Store v2 Phase 5 — persona gate HTTP surface (V2-37).
    # Reuses prompts:* scopes (prompts:read for GET /pending;
    # prompts:approve for POST /{id}/approve and POST /{id}/reject).
    "/api/memoir": "prompts:read|prompts:approve",
    # Phase C / agent-prompt-immutability F1 (overnight, 2026-10-14):
    # custom-agents REST family (the 4 endpoints POST / GET / GET
    # / DELETE — same as the canonical R-A1/A2 lifecycle surface).
    # The leader F1 directive DELIBERATELY REUSES the prompts:*
    # scope set rather than minting a new scope (the chosen
    # scope-reuse convention is documented in
    # ``daemon/routers/custom_agents.py`` module-level docstring
    # — invokes the F1 reconciliation note). POST + DELETE
    # = prompts:write (write-class); GET list + GET single
    # = prompts:read (read-class). The cage's parsing leg
    # validates the named scopes against SCOPE_TAXONOMY below.
    "/api/custom-agents": "prompts:read|prompts:write",
    # remote-hands center gateway (2026-10-22) — the WebSocket route the
    # controlled machines dial OUT to (SPEC.md v0.1). The route is
    # REGISTERED ONLY when MCPS_GATEWAY_ENABLED is ON, and it is
    # MODULE-LANE: the credential is the module's own bearer enrollment
    # token on the upgrade request (§3.1 / §4.1), never an OAuth2 token.
    #
    # Phase C added the OAUTH READ LANE to the family: the three
    # read-only routes (GET /machines + GET /sessions + GET /audit)
    # are ordinary /api routers on the OAuth2 lane and each one
    # declares the ``mcp:read`` scope (the scope the MCP-servers
    # family already uses — the deliberate scope-REUSE convention, the
    # same shape as the F1 custom-agents → prompts:* reuse; NO new
    # scope is minted).
    #
    # The wildcard member stays: the module-lane WebSocket route
    # carries no OAuth2 scope decoration (it is a WebSocketRoute, not
    # an APIRoute — it never enters this cage — and the OAuth2
    # middleware must never own it).
    "/api/mcps-gateway": "mcp:read|*",
    # checkpoint read-path plan / Track-1 item 4 — the /api/metrics
    # family mounts FOUR routes (GET "" — the metric registry rendered as
    # Prometheus text-exposition — plus the three JSON query routes). M-1:
    # the family carries the EXISTING ``maintenance:read`` scope (the
    # /api/wedge-captures precedent — deliberate scope REUSE): the metric
    # registry holds INTERNAL counters, so the family is scope-pinned (NOT
    # the wildcard) and the routes ALSO refuse in auth-OFF (503
    # AUTH_NOT_CONFIGURED — the prompts-family fail-closed gate).
    #
    # metrics-agent-tools (2026-11-03): the three QUERY routes accept the
    # ANY-OF set ``maintenance:read|metrics:read`` — the second taxonomy
    # entry was minted so a machine lane can read the query door WITHOUT
    # the destructive checkpoint-cleanup capability that
    # ``maintenance:read`` also confers. The cage is a SUBSET check, so
    # the text-exposition route's lone ``maintenance:read`` stays inside
    # the OR-set (both directions remain green).
    "/api/metrics": "maintenance:read|metrics:read",
    # nest-reports (2026-11-05, nest-anomaly-report lane): the anomaly
    # DOMAIN route. The SAME any-of spelling as the /api/metrics row
    # above — the route accepts the door's QUERY scope set
    # (``maintenance:read|metrics:read``) and NOTHING broader (the
    # planner ruling on worker OQ1, 2026-11-04). The text-exposition
    # route's lone ``maintenance:read`` is NOT our model; the three
    # QUERY routes' any-of set IS.
    "/api/nest-reports": "maintenance:read|metrics:read",
    # Engine Arc Phase 6 (2026-11-21, P6-prepared, landed by P4): the
    # observability door. The SAME any-of spelling as the /api/metrics and
    # /api/nest-reports rows above (D6.3 — the metrics query door's set,
    # reused; no new taxonomy).
    "/api/engine": "maintenance:read|metrics:read",
    # agent group chat P6 (2026-11-16) — the ROOM READ surface the
    # observability modal rides (GET /api/rooms/{room_id}/messages).
    # The family carries the EXISTING ``instances:read`` scope — the
    # deliberate scope-REUSE convention (the same scope every other
    # instance read route uses; NO new scope is minted, and the room
    # surface introduces no new auth model). The sibling route
    # (GET /api/instances/{instance_id}/rooms) joins the EXISTING
    # /api/instances family and declares the same scope.
    "/api/rooms": "instances:read",
    # tool-usage-metrics-p1 (2026-11-21, ENSEMBLE-37 Phase 1): the
    # read-only ledger door. The SAME any-of spelling as the /api/metrics
    # and /api/nest-reports rows above — the two routes (GET /summary,
    # GET /daily) carry the metrics door's any-of scope set and NOTHING
    # broader; the auth-OFF 503 fail-closed gate lives in the route.
    "/api/tool-usage": "maintenance:read|metrics:read",
    # Central Maintenance System P4 (2026-11-22): the READ-ONLY run-list
    # door (GET + HEAD /api/maintenance-reports). The family carries the
    # EXISTING ``maintenance:read`` scope — the same taxonomy entry the
    # /api/wedge-captures and /api/metrics families use (the deliberate
    # scope-REUSE convention; NO new scope is minted). BOTH routes carry
    # the scope explicitly
    # (``dependencies=[scope_required("maintenance:read")]``), so the
    # family manifests that scope (NOT a wildcard); the auth-OFF
    # fail-closed 503 gate lives in the route.
    "/api/maintenance-reports": "maintenance:read",
}

#: The wildcard sentinel as stored in the manifest.
WILDCARD = SCOPE_WILDCARD


def _parse_scope_manifest_entry(entry: str) -> frozenset[str]:
    """``"a|b|*"`` → frozenset; validates named scopes against the taxonomy."""
    parts = frozenset(p.strip() for p in entry.split("|") if p.strip())
    for p in parts:
        assert p == WILDCARD or p in SCOPE_TAXONOMY, f"unknown scope {p!r}"
    return parts


def _resolve_entry(entry: str | frozenset[str]) -> frozenset[str]:
    if isinstance(entry, str):
        return _parse_scope_manifest_entry(entry)
    return entry


def _route_required_scopes(route: APIRoute) -> frozenset[str] | None:
    """The route's declared scope set (wrapper form OR dependency form)."""
    scopes = getattr(getattr(route, "endpoint", None), "required_scopes", None)
    if scopes:
        return frozenset(scopes)
    for dep in getattr(getattr(route, "dependant", None), "dependencies", None) or []:
        dep_scopes = getattr(dep.call, "required_scopes", None)
        if dep_scopes:
            return frozenset(dep_scopes)
    return None


def _family_of(path: str) -> str:
    """Top-2 path segments (``/api/instances/{id}/todos`` →
    ``/api/instances``) — the same grouping the P3 class manifest
    uses (several routers share a top-level prefix by design)."""
    parts = [p for p in path.split("/") if p]
    if len(parts) >= 2:
        return "/" + "/".join(parts[:2])
    return "/" + (parts[0] if parts else "")


def cage_violations(
    routes: list,
    manifest: dict[str, str | frozenset[str]],
) -> list[str]:
    """The cage core: every /api route's family must be declared, and
    every declared route's scopes must be a SUBSET of its family's
    manifest entry. Returns violation strings (empty = green).

    This is the function the rogue-router leg exercises: a mount whose
    family is absent from the manifest yields a violation — the cage
    FAILS LOUDLY on omission (D4.7).
    """
    violations: list[str] = []
    for route in routes:
        if not isinstance(route, APIRoute):
            continue
        path = getattr(route, "path", "")
        if not path.startswith("/api/"):
            continue
        family = _family_of(path)
        if family not in manifest:
            violations.append(
                f"UNDECLARED FAMILY: {family} (route {path}) is mounted "
                "without a scope declaration in the D4.7 manifest — "
                "declare it (scopes or '*') in "
                "tests/unit/test_router_scope_manifest.py"
            )
            continue
        allowed = _resolve_entry(manifest[family])
        required = _route_required_scopes(route)
        if required is None:
            if allowed != {WILDCARD} and WILDCARD not in allowed:
                violations.append(
                    f"UNDECLARED ROUTE: {route.methods} {path} carries no "
                    f"scope decoration but family {family} is scope-pinned "
                    f"({sorted(allowed)}) — decorate it or widen the "
                    "manifest entry explicitly"
                )
            continue
        illegal = required - allowed
        if illegal:
            violations.append(
                f"SCOPE DRIFT: {route.methods} {path} declares "
                f"{sorted(required)} but family {family} manifests "
                f"{sorted(allowed)}"
            )
    return violations


class TestSourceMatchTarget:
    """The F3-pinned cage match target: ``api_router.include_router(``."""

    def test_census_pinned(self):
        """The textual census: 42 ``api_router.include_router(`` matches
        at the current tree = 39 unconditional + 2 auth-ON-gated
        (mcp-kb keys, auth-self) + 1 gateway-flag-gated (WS). A drift
        here fails the cage and forces a manifest review.

        Phase B / agent-prompt-immutability T6 added the prompts_router
        (29 unconditional; was 28 pre-T6) — the cage must reflect this
        with the new /api/prompts family pinned in the manifest above.

        Phase C / agent-prompt-immutability F1 added the
        custom_agents_router (30 unconditional; was 29 pre-F1) — the
        cage must reflect this with the new /api/custom-agents
        family pinned in the manifest above.

        resource-cost-control P1 (aa95fc438) added the
        resources_router (31 unconditional; was 30 pre-P1) — the
        cage reflects this with the /api/resources family pinned in
        the manifest above.

        Phase C / remote-hands gateway FE added the
        mcps_gateway_read_router (32 unconditional; was 31 pre-Phase-C)
        — the cage reflects this with the /api/mcps-gateway family
        pinned in the manifest above (the family already existed for
        the module-lane WebSocket route — the 1 gateway-flag-gated (WS)
        mount of the census; the READ routes joined it with an
        ``mcp:read`` scope declaration).

        wedge-capture (2026-10-22, merged atop Phase C) added the
        wedge_capture_router (33 unconditional; was 32 pre-wedge-capture)
        — the cage reflects this with the /api/wedge-captures family
        pinned in the manifest above.

        checkpoint read-path plan / Track-1 item 4 added the
        metrics_router (34 unconditional; was 33 pre-item-4) — the
        cage reflects this with the /api/metrics family pinned in the
        manifest above (the /api/metrics endpoint renders the metric
        registry as Prometheus text-exposition).

        M-1 (review gate) re-pinned the /api/metrics family from the
        wildcard to ``maintenance:read`` — the route now carries the
        scope, so the family manifests that scope (not ``*``). That
        added ONE decorated route to the census below (107 → 108).

        Central Maintenance System P4 (2026-11-22) added the
        maintenance_reports_router (40 unconditional; was 39 pre-P4 — the
        engine-arc mount in the v0.31.31 rebase base moved pre-P4 38 → 39) —
        the cage reflects this with the /api/maintenance-reports family
        pinned in the manifest above (the family declares the EXISTING
        ``maintenance:read`` scope — the deliberate scope-REUSE
        convention, the same shape as the /api/wedge-captures row).
        """
        source = API_PY.read_text()
        matches = re.findall(r"api_router\.include_router\(", source)
        assert len(matches) == 43, (
            f"api_router.include_router( census drifted: {len(matches)} "
            "(pinned 43 = 40 unconditional + 2 auth-ON-gated + 1 "
            "gateway-flag-gated (WS)). New mount? "
            "Declare its family in PINNED_SCOPE_MANIFEST above."
        )


class TestScopeManifestCage:
    """The live-tree cage (auth-ON app — the full universe)."""

    @pytest.fixture(scope="class")
    def app_routes(self):
        import warnings

        warnings.filterwarnings("ignore")
        app = create_app(auth_config=on_auth_config())
        return app.routes

    def test_every_declared_route_within_manifest(self, app_routes):
        violations = cage_violations(list(app_routes), PINNED_SCOPE_MANIFEST)
        assert not violations, "\n".join(violations)

    def test_declared_route_count_pinned(self, app_routes):
        """The decoration census: 75 P4 T4.4 decorations + the 7 P3
        T3.12 mcpkb:admin keys routes + the 12 Phase B T5 prompts
        routes + the 3 USER-DIRECTIVE-#2 (2026-10-14) prompts deltas
        (PATCH /versions/{id}, DELETE /versions/{id}, GET
        /pending-count — every one @require_scope-decorated) + the 3
        Phase C remote-hands gateway READ routes (GET
        /api/mcps-gateway/{machines,sessions,audit} — every one
        @require_scope("mcp:read")-decorated) + the 4 wedge-capture
        routes (GET "" (list), GET /status, POST /capture, GET
        /{capture_id} — every one @require_scope decorated) + the 1
        /api/metrics route (GET "" — the metric registry surface, now
        scope-decorated with ``maintenance:read``) + the 3
        central-metrics-v1 QUERY routes (GET /api/metrics/families,
        GET /api/metrics/snapshot, GET /api/metrics/series — the ONE
        query door, each carrying the SAME ``maintenance:read`` scope
        the family already declares) + the 2 /api/nest-reports routes
        (GET /clusters, GET /clusters/{cluster_id} — the nest-anomaly
        lane's DOMAIN route, each carrying the metrics door's any-of
        scope set) + the capture-lane read route (GET
        /api/metrics/capture-lane — the SAME metrics router, so NO new
        mount and NO new scope) = 114
        declared routes. A drift is a decoration added/removed without
        a manifest row change.

        Phase B / agent-prompt-immutability T5 added 12
        @require_scope-decorated routes under /api/prompts (the
        canonical 12-endpoint family per phaseB-plan.md addendum
        S4 / T5 acceptance) — the cage count was 78 pre-T6. The UD#2
        deltas (2026-10-14) grew it 90 → 93; the /api/prompts family
        entry itself is unchanged (same five prompts:* scopes).

        Phase C / agent-prompt-immutability F1 added 4
        @require_scope-decorated routes under /api/custom-agents
        (the canonical R-A1/R-A2 4-endpoint family: POST
        /api/custom-agents + GET (list) + GET (single) + DELETE)
        growing the cage count 93 → 97. The /api/custom-agents
        family entry delegates to the prompts:* scope set (the
        F1 deliberate scope-reuse convention; the family entry
        declares ``prompts:read|prompts:write`` and the actual
        scope per route maps to it — see
        ``daemon/routers/custom_agents.py`` module docstring).

        Phase C / remote-hands gateway FE added 3
        @require_scope("mcp:read")-decorated routes under
        /api/mcps-gateway (GET /machines + GET /sessions + GET
        /audit — the OAuth READ lane; the module-lane WebSocket route
        is NOT an APIRoute and never enters this census), growing the
        cage count 100 → 103.

        wedge-capture (2026-10-22, merged atop Phase C) added 4
        @require_scope-decorated routes under /api/wedge-captures
        (GET "" (list), GET /status, POST /capture, GET /{capture_id})
        — every one carrying the existing ``maintenance:read``
        taxonomy entry — growing the cage count 103 → 107. The
        /api/wedge-captures family entry declares that scope (NOT a
        wildcard): the routes DO carry an explicit scope, so the
        wildcard would be less precise than reality.

        M-1 (review gate) added ONE decorated route under /api/metrics
        (GET "" — the metric registry surface, now carrying
        ``maintenance:read``), growing the cage count 107 → 108.

        central-metrics-v1 (P3) added THREE decorated routes under the
        SAME /api/metrics family (GET /families, GET /snapshot,
        GET /series — the one query door; NO new router module, NO new
        mount, NO new scope — each carries the family's existing
        ``maintenance:read``), growing the cage count 108 → 111.

        nest-anomaly-report (2026-11-05) added the /api/nest-reports
        DOMAIN family (GET /clusters, GET /clusters/{cluster_id} — two
        scope-decorated routes carrying the door's any-of scope set),
        growing the cage count 111 → 113. The MOUNT census grew 37 → 38
        (the domain route is ONE new mount) and the CLASS-manifest
        family count grew 33 → 34 (the new family is pinned as
        protected-default) — the three-way cage form (declared-route
        113 · mount 38 · class manifest 34) is pinned by the P3
        scope-cage pack.

        skill-system-revival Phase 1 (workstream A, I3) added the
        capture-lane READ route (GET /api/metrics/capture-lane) on the
        SAME metrics router — one scope-decorated route, NO new mount,
        NO new scope, NO new manifest family — growing the cage count
        113 → 114. The MOUNT census (38) and the CLASS-manifest family
        count (34) are UNCHANGED; only the declared-route census moved.

        agent group chat P6 (2026-11-16) added the ROOM READ surface
        (the observability modal's backend): TWO scope-decorated
        routes — GET /api/instances/{instance_id}/rooms (joins the
        EXISTING /api/instances family) and GET
        /api/rooms/{room_id}/messages (the NEW /api/rooms family,
        declared ``instances:read`` — the deliberate scope-REUSE
        convention; NO new scope is minted) — growing the declared-route
        census 117 → 119, the MOUNT census 39 → 40 (ONE new mount) and
        the CLASS-manifest family count 35 → 36 (the new /api/rooms
        family, pinned as protected-default).

        gc-fe-surfaces P1 (2026-11-17) added the THIRD room read route
        (GET /api/rooms — the bounded nest-wide browser list) on the
        SAME /api/rooms family and the SAME mount, riding the SAME
        ``instances:read`` scope ⇒ only the declared-route census moved:
        119 → 120. The MOUNT census (40) and the CLASS-manifest family
        count (36) are UNCHANGED, and the scope-manifest family map
        needs NO edit — ``/api/rooms`` is already declared.

        Central Maintenance System P4 (2026-11-22) added the
        maintenance-reports door — TWO scope-decorated routes (GET +
        HEAD /api/maintenance-reports, each carrying the EXISTING
        ``maintenance:read`` scope) on ONE new mount — growing the
        declared-route census 125 → 127 and the MOUNT census 42 → 43
        (the v0.31.31 rebase base moved pre-P4 122 → 125 / 41 → 42);
        the CLASS-manifest family count grew 38 → 39 (the new
        /api/maintenance-reports family, pinned as protected-default).

        ari-managing-empyrea (2026-12-02) added the env-gated
        READ-ONLY capability surface — ONE scope-decorated route (GET
        /api/settings/ari-managing-empyrea, the Ari-is-managing-Empyrea
        flag's GET-only read door) on the EXISTING /api/settings family
        and the EXISTING settings mount, riding the EXISTING
        ``settings:read`` scope ⇒ only the declared-route census moved:
        127 → 128. The MOUNT census (43) and the CLASS-manifest family
        count (39) are UNCHANGED, and the scope-manifest family map
        needs NO edit — ``/api/settings`` is already declared.

        ari-room-rebuild M4 (2026-12-27) added the seat-inventory
        operator route (GET /api/rooms/ari-seat-inventory — the default
        channel's seat census) on the EXISTING /api/rooms family and
        the EXISTING rooms mount, riding the EXISTING ``instances:read``
        scope ⇒ only the declared-route census moved: 128 → 129. The
        MOUNT census (43) and the CLASS-manifest family count (39) are
        UNCHANGED, and the scope-manifest family map needs NO edit —
        ``/api/rooms`` is already declared.
        """
        declared = [
            r
            for r in app_routes
            if isinstance(r, APIRoute)
            and getattr(r, "path", "").startswith("/api/")
            and _route_required_scopes(r) is not None
        ]
        assert len(declared) == 129, (
            f"declared-route census drifted: {len(declared)} (pinned 129 = "
            "122 old-base + 3 engine-arc v0.31.31 rebase base + 2 P4 "
            "+ 1 ari-managing-empyrea + 1 ari-room-rebuild seat inventory)"
        )

    def test_manifest_entries_valid(self):
        """Every manifest entry parses and names only taxonomy scopes
        (or the wildcard)."""
        for family, entry in PINNED_SCOPE_MANIFEST.items():
            scopes = _resolve_entry(entry)
            assert scopes, f"{family}: empty manifest entry"
            for scope in scopes:
                assert scope == WILDCARD or scope in SCOPE_TAXONOMY, (
                    f"{family}: unknown scope {scope!r}"
                )

    def test_decorated_families_actually_declared(self, app_routes):
        """Consistency both ways: a family the manifest scope-pins must
        have at least one decorated route; a wildcarded family must
        have none."""
        for family, entry in PINNED_SCOPE_MANIFEST.items():
            allowed = _resolve_entry(entry)
            decorated = _family_declared_scopes(app_routes, family)
            if allowed == {WILDCARD}:
                assert not decorated, (
                    f"{family} manifests '*' but carries decorated routes: "
                    f"{sorted(decorated)}"
                )
            else:
                named = allowed - {WILDCARD}
                assert decorated, (
                    f"{family} manifests scopes {sorted(named)} but no "
                    "route declares any — decoration missing"
                )

    def test_rogue_router_fails_loudly(self):
        """THE G4.5 negative leg: a mount whose family is absent from
        the manifest produces a cage violation NAMING the family (the
        failure mode for the next undeclared ``include_router``)."""
        rogue = APIRoute(
            "/api/rogue/items",
            lambda: None,
            methods=["GET"],
        )

        class _RogueFamily:
            pass

        violations = cage_violations([rogue], dict(PINNED_SCOPE_MANIFEST))
        assert any("UNDECLARED FAMILY" in v and "/api/rogue" in v for v in violations), (
            "the cage must fail loudly on an undeclared mount"
        )

    def test_scope_drift_detected(self):
        """A route declaring a scope OUTSIDE its family's manifest
        entry is flagged (declaration drift, not just omission)."""
        route = APIRoute(
            "/api/schedules/{id}",
            lambda: None,
            methods=["PUT"],
        )
        # Simulate the wrapper-form declaration tag on the endpoint.
        route.endpoint.required_scopes = ("instances:write",)
        violations = cage_violations([route], dict(PINNED_SCOPE_MANIFEST))
        assert any("SCOPE DRIFT" in v for v in violations)


def _family_declared_scopes(routes: list, family: str) -> dict[str, frozenset[str]]:
    """path → declared scopes for every decorated route in ``family``."""
    out: dict[str, frozenset[str]] = {}
    for route in routes:
        if not isinstance(route, APIRoute):
            continue
        if _family_of(getattr(route, "path", "")) != family:
            continue
        required = _route_required_scopes(route)
        if required is not None:
            out[route.path] = required
    return out
