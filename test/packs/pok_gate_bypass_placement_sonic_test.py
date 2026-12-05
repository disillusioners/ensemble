#!/usr/bin/env python3
"""PLACEMENT harness — POK write-gate heuristic-fallback BYPASS routing.

Commission: ``pok-gate-bypass-routing`` (sonic tester verification).

WHY THIS FILE EXISTS — the lane's own tests assert that "the write was
admitted". THIS harness asserts WHERE the fact LANDED, because "the
write was admitted" is not the test: a mis-routed fact is a silent
defect that only a placement assertion can see.

SCRATCH SQLITE ONLY — an in-memory ``sqlite://`` engine. NEVER the live
DB, never a live POK/board write, never a daemon restart, never a
promote, never a schedule row.

THE CLAIMS UNDER EXERCISE
  H1   a write declaring family ``durability`` under an UNAVAILABLE
       judge lands in the BOARD (or in the PARK receipt when the
       destination is unreachable) and NEVER in the POK store;
  H1b  an allow-listed family lands in POK (and the audit says so);
  H2   a family-less slug is REFUSED and nothing is written;
  H3   an unmapped family (``disk-census`` / ``artifact`` / ``pack-leg``)
       is REFUSED and nothing is written;
  H4   the STORED ledger row alone tells a correctly-routed admission
       from a POK admission (the marker payload);
  H5   the judge PARSER accepts the real captured shape (a complete JSON
       verdict with ``"family": null``) and still refuses REJECT + null
       and ACCEPT + an out-of-set family;
  H8   the ``boundary`` family (route => rag, no daemon landing path) is
       REFUSED with the route named;
  H9   the allow-list is DERIVED from the route table, never hand-typed.

The two SEAM checks (H6 the D5 no-op echo, H7 the SHADOW posture) are
pre-existing behaviours — unchanged by the commission — and are
reported, not asserted as new-green.

Run: ``python test/packs/pok_gate_bypass_placement_sonic_test.py``
Exit: 0 = every check passed, 1 = at least one check failed.
"""
from __future__ import annotations

import json
import os
import sys
import traceback
from types import SimpleNamespace

_HERE = os.path.dirname(os.path.abspath(__file__))
# ``test/packs/<file>`` → the PROJECT ROOT is TWO levels up.
_PROJECT_DIR = os.path.dirname(os.path.dirname(_HERE))
if _PROJECT_DIR not in sys.path:
    sys.path.insert(0, _PROJECT_DIR)

from sqlalchemy.engine import create_engine  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402
from sqlmodel import Session, SQLModel, select  # noqa: E402

import daemon.repositories.pok.models  # noqa: E402,F401
from daemon.models.app_settings import AppSetting  # noqa: E402
from daemon.models.board import BoardItem, BoardItemTag, BoardNote  # noqa: E402,F401
from daemon.repositories.pok.models import (  # noqa: E402
    POKWriteGateLedger,
    ProjectOperatingKnowledge,
    ProjectOperatingKnowledgeEmbedding,
)
from daemon.repositories.project.models import Project  # noqa: E402,F401
from daemon.services.board_service import BoardService  # noqa: E402
from daemon.services.pok_gate import GateVerdict  # noqa: E402
from daemon.tools import pok as pok_tools  # noqa: E402
from daemon.tools.pok import create_pok_tools  # noqa: E402

# GUARD: the harness must exercise THIS worktree's daemon, never the
# main checkout the shared venv puts on ``sys.path``. A pack that
# silently exercised another tree would be a VACUOUS green.
if not os.path.abspath(pok_tools.__file__).startswith(os.path.abspath(_PROJECT_DIR) + os.sep):
    print("RESULT: FAIL (wrong tree: %s is not under %s)"
          % (pok_tools.__file__, _PROJECT_DIR))
    sys.exit(1)

RESULTS: list[tuple[str, bool, str]] = []


def check(node: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((node, bool(ok), detail))
    print(("  PASS  " if ok else "  FAIL  ") + node + ("  | " + detail if detail else ""))


def note(text: str) -> None:
    print("       >>> " + text)


# ── the scratch environment (in-memory SQLite; never the live DB) ─────────
def scratch_env():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(
        engine,
        tables=[
            ProjectOperatingKnowledge.__table__,
            ProjectOperatingKnowledgeEmbedding.__table__,
            POKWriteGateLedger.__table__,
            AppSetting.__table__,
            BoardItem.__table__,
            BoardItemTag.__table__,
            BoardNote.__table__,
        ],
    )

    class FakeProjectRepo:
        def get(self, pid):
            return SimpleNamespace(name="proj-one")

    class FakeInstanceRepo:
        def get(self, iid):
            return SimpleNamespace(project_id="p1", agent_id="developer")

    return engine, SimpleNamespace(
        _engine=engine,
        _instance_repository=FakeInstanceRepo(),
        _project_repository=FakeProjectRepo(),
    )


def install_unavailable_judge(reason: str = "unparsable"):
    """Force the judge UNAVAILABLE — no LLM, no network."""

    def _boom(**kwargs):
        from daemon.services.pok_gate import POKGateUnavailable

        raise POKGateUnavailable(reason)

    pok_tools.judge_pok_write = _boom


def install_accepting_judge():
    def _ok(**kwargs):
        return GateVerdict(
            verdict="ACCEPT", family="durability",
            explanation="accepted by the fake judge", confidence=0.9,
            model_alias="fake", rule_applied="judge",
        )

    pok_tools.judge_pok_write = _ok


def force_enforce(on: bool = True):
    pok_tools.read_gate_switches = lambda engine: (on, False)


def run_write(manager, *, slug, body, reason, agent_id="developer"):
    tools = create_pok_tools(manager, current_instance_id="inst-1",
                              agent_id=agent_id)
    tool = next(t for t in tools if getattr(t, "name", "") == "pok_upsert")
    try:
        out = tool.invoke({"slug": slug, "body": body, "reason": reason,
                           "project_id": "p1"})
    except Exception as exc:  # noqa: BLE001 — the tool normally returns a dict
        return {"__raised__": "%s: %s" % (type(exc).__name__, exc)}
    if isinstance(out, str):
        try:
            return json.loads(out)
        except Exception:  # noqa: BLE001
            return {"__raw__": out[:300]}
    return out if isinstance(out, dict) else {"__raw__": str(out)[:300]}


def pok_rows(engine):
    with Session(engine) as s:
        return list(s.exec(select(ProjectOperatingKnowledge)))


def board_items(engine):
    with Session(engine) as s:
        return list(s.exec(select(BoardItem)))


def ledger_rows(engine):
    with Session(engine) as s:
        return list(s.exec(select(POKWriteGateLedger)))


def marker_rows(engine):
    return [r for r in ledger_rows(engine)
            if r.judge_explanation
            and r.judge_explanation.startswith("[heuristic-fallback]")]


def marker_fields(expl: str) -> dict:
    fields: dict[str, str] = {}
    for part in expl.split(";"):
        if "=" in part:
            k, _, v = part.partition("=")
            fields[k.strip().split("]")[-1].strip()] = v.strip()
    return fields


# ═══ H1 — the headline: a durability fact under an unavailable judge ═══════
def h1_durability_routes_to_board():
    print("\n[H1] durability family + UNAVAILABLE judge => NOT in POK, IS on the board")
    engine, mgr = scratch_env()
    mgr.board_service = BoardService(engine)
    install_unavailable_judge("unparsable")
    force_enforce(True)
    slug = "durability-01-sonic-placement-probe"
    saved_grants = pok_tools._agent_tool_grants
    out = None
    try:
        # Re-based on the post-fix contract: an AUTHORIZED agent holding
        # the EXPLICIT `board` grant => board items 1.
        pok_tools._agent_tool_grants = lambda agent_id: (["board"]
                                                       if agent_id == "ari"
                                                       else None)
        out = run_write(mgr, slug=slug,
                        body="An episode, not an operating invariant.",
                        reason="the operational claim of this fact",
                        agent_id="ari")
    finally:
        pok_tools._agent_tool_grants = saved_grants
    pok = pok_rows(engine)
    board = board_items(engine)
    led = ledger_rows(engine)

    check("H1.a the POK store received NO row for the durability slug",
          not [r for r in pok if r.slug == slug], "pok rows=%d" % len(pok))
    check("H1.b the BOARD received the routed fact",
          len(board) == 1 and board[0].title == slug,
          "board items=%d titles=%s" % (len(board), [b.title for b in board]))
    check("H1.c the envelope reports action=routed / store=board / route_fired=true",
          out.get("action") == "routed" and out.get("store") == "board"
          and out.get("route_fired") is True and out.get("family") == "durability",
          json.dumps({k: out.get(k) for k in
                      ("action", "store", "route", "route_fired", "family",
                       "content_class", "destination", "destination_available",
                       "board_item_id", "retained")}, default=str))
    check("H1.d the envelope carries the unavailable reason + the gate id",
          bool(out.get("unavailable_reason")) and bool(out.get("gate_id")),
          "unavailable_reason=%r gate_id=%r" % (out.get("unavailable_reason"),
                                                out.get("gate_id")))
    body = board[0].body_md if board else ""
    check("H1.e the board item carries the routed provenance stamp",
          "routed by the POK write gate" in (body or "")
          and "family=durability" in (body or ""), repr((body or "")[:160]))

    markers = marker_rows(engine)
    check("H1.f a [heuristic-fallback] ledger row exists for the routed write",
          len(markers) >= 1, "ledger rows=%d marker rows=%d" % (len(led), len(markers)))
    if markers:
        expl = markers[0].judge_explanation
        fields = marker_fields(expl)
        print("       marker payload: %s" % expl)
        check("H1.g the marker names unavailable_reason / family / route / "
              "route_fired / store",
              fields.get("unavailable_reason") == "unparsable"
              and fields.get("family") == "durability"
              and fields.get("route") == "board_or_kv"
              and fields.get("route_fired") == "true"
              and fields.get("store") == "board",
              " | ".join("%s=%s" % (k, fields.get(k)) for k in
                         ("unavailable_reason", "family", "route", "route_fired",
                          "store")))
        check("H1.h a reader can tell this ROUTED admission from a POK "
              "admission using the stored row ALONE",
              fields.get("store") == "board"
              and fields.get("route_fired") == "true",
              "judge_explanation=%r" % expl[:200])


def h1b_admissible_family_lands_in_pok():
    print("\n[H1b] an allow-listed family (reason) => POK admission, audit honest")
    engine, mgr = scratch_env()
    mgr.board_service = BoardService(engine)
    install_unavailable_judge("unparsable")
    force_enforce(True)
    slug = "reason-01-sonic-placement-probe"
    out = run_write(mgr, slug=slug,
                    body="The operational invariant this fact protects.",
                    reason="the operational claim of this fact")
    pok = pok_rows(engine)
    board = board_items(engine)
    markers = marker_rows(engine)
    expl = markers[0].judge_explanation if markers else ""
    fields = marker_fields(expl)
    check("H1b.a the POK store DID receive the allow-listed family",
          any(r.slug == slug for r in pok), "pok rows=%d" % len(pok))
    check("H1b.b the board received NOTHING", len(board) == 0,
          "board items=%d" % len(board))
    check("H1b.c the stored row alone marks it a POK admission "
          "(store=pok, route_fired=false)",
          fields.get("store") == "pok" and fields.get("route_fired") == "false",
          "judge_explanation=%r" % expl[:200])
    check("H1b.d the envelope names family / route / store=pok / route_fired=false",
          out.get("family") == "reason" and out.get("store") == "pok"
          and out.get("route_fired") is False,
          json.dumps({k: out.get(k) for k in
                      ("action", "store", "route", "route_fired", "family")},
                     default=str))


def h1c_unreachable_destination_parks():
    print("\n[H1c] durability + UNAVAILABLE judge + an UNREACHABLE destination "
          "=> parked, still NOT in POK")
    engine, mgr = scratch_env()
    mgr.board_service = BoardService(engine)
    install_unavailable_judge("unparsable")
    force_enforce(True)
    saved_grants = pok_tools._agent_tool_grants
    out = None
    try:
        pok_tools._agent_tool_grants = lambda agent_id: ["pok_upsert"]
        out = run_write(mgr, slug="durability-01-sonic-park-probe",
                        body="An episode that cannot reach the board.",
                        reason="the operational claim of this fact",
                        agent_id="developer")
    finally:
        pok_tools._agent_tool_grants = saved_grants
    pok = pok_rows(engine)
    board = board_items(engine)
    led = ledger_rows(engine)
    markers = marker_rows(engine)
    expl = markers[0].judge_explanation if markers else ""
    fields = marker_fields(expl)
    check("H1c.a the POK store received NO row", len(pok) == 0, "pok rows=%d" % len(pok))
    check("H1c.b the board received nothing (destination unreachable)",
          len(board) == 0, "board items=%d" % len(board))
    check("H1c.c the stored row records store=park / route_fired=true",
          fields.get("store") == "park" and fields.get("route_fired") == "true",
          "judge_explanation=%r" % expl[:200])
    check("H1c.d the park receipt exists in the ledger",
          any((r.gate_id or "").startswith("park:") for r in led),
          "gate_ids=%s" % [r.gate_id for r in led])
    check("H1c.e the envelope reports store=park", out.get("store") == "park",
          json.dumps(out, default=str)[:300])


# ═══ H2 / H3 — the GUARD ═════════════════════════════════════════════════
def h2_h3_guard_refusals():
    print("\n[H2/H3] the GUARD: a family-less slug and an unmapped family are "
          "REFUSED, nothing written")
    cases = [
        ("H2.a a family-less slug (no '-NN-' ordinal)",
         "sonic-familyless-slug", "pok_gate_bypass_no_family"),
        ("H3.a an unmapped family (disk-census)",
         "disk-census-03-missions-not-job-rows", "pok_gate_bypass_family_unmapped"),
        ("H3.b an unmapped family (artifact)",
         "artifact-01-digest-three-ways", "pok_gate_bypass_family_unmapped"),
        ("H3.c an unmapped family (pack-leg)",
         "pack-leg-01-leg1-count-flake", "pok_gate_bypass_family_unmapped"),
    ]
    for node, slug, expect_code in cases:
        engine, mgr = scratch_env()
        mgr.board_service = BoardService(engine)
        install_unavailable_judge("unparsable")
        force_enforce(True)
        out = run_write(mgr, slug=slug,
                        body="A fact whose family is not one the gate routes.",
                        reason="the operational claim of this fact")
        pok = pok_rows(engine)
        board = board_items(engine)
        led = ledger_rows(engine)
        check(node + " is refused with the typed code",
              out.get("code") == expect_code,
              "code=%r (expected %r)" % (out.get("code"), expect_code))
        check(node + " — NOTHING was written to POK", len(pok) == 0,
              "pok rows=%d" % len(pok))
        check(node + " — NOTHING was written to the board", len(board) == 0,
              "board items=%d" % len(board))
        check(node + " — no admission ledger row was written",
              not marker_rows(engine) and len(led) == 0,
              "ledger rows=%d marker rows=%d" % (len(led), len(marker_rows(engine))))


def h8_boundary_family():
    print("\n[H8] the `boundary` family (route => rag, no daemon landing path)")
    engine, mgr = scratch_env()
    mgr.board_service = BoardService(engine)
    install_unavailable_judge("unparsable")
    force_enforce(True)
    out = run_write(mgr, slug="boundary-01-a-knowledge-fact",
                    body="A general-knowledge fact with no daemon landing path.",
                    reason="the operational claim of this fact")
    pok = pok_rows(engine)
    board = board_items(engine)
    check("H8.a the boundary family is REFUSED with "
          "pok_gate_bypass_route_unsupported",
          out.get("code") == "pok_gate_bypass_route_unsupported",
          "code=%r" % out.get("code"))
    check("H8.b the refusal envelope names the route + the destination",
          out.get("route") == "rag" and bool(out.get("destination")),
          "route=%r destination=%r" % (out.get("route"), out.get("destination")))
    check("H8.c NOTHING was written to POK or the board",
          len(pok) == 0 and len(board) == 0,
          "pok rows=%d board items=%d" % (len(pok), len(board)))


# ═══ H5 — the judge parser on the REAL captured shape ════════════════════
def h5_parser():
    print("\n[H5] the judge parser on the REAL captured shape "
          "(a complete JSON verdict with \"family\": null)")
    from daemon.services.pok_gate import POKGateUnavailable, parse_verdict_payload

    try:
        parsed = parse_verdict_payload(
            '{"verdict": "ACCEPT", "family": null, "explanation": "durable rule", '
            '"confidence": 0.9}')
        check("H5.a ACCEPT + family null PARSES (family None)",
              parsed.get("verdict") == "ACCEPT" and parsed.get("family") is None,
              "verdict=%r family=%r" % (parsed.get("verdict"), parsed.get("family")))
    except POKGateUnavailable as exc:
        check("H5.a ACCEPT + family null PARSES (family None)", False,
              "REFUSED: %s" % exc.reason)

    try:
        parse_verdict_payload('{"verdict": "REJECT", "family": null, "confidence": 0.9}')
        check("H5.b REJECT + family null still REFUSES", False, "PARSED (wrong)")
    except POKGateUnavailable as exc:
        check("H5.b REJECT + family null still REFUSES", True,
              "refused: %s" % exc.reason)

    try:
        parse_verdict_payload('{"verdict": "ACCEPT", "family": "vibes", "confidence": 0.9}')
        check("H5.c ACCEPT + an out-of-set family still REFUSES", False,
              "PARSED (wrong)")
    except POKGateUnavailable as exc:
        check("H5.c ACCEPT + an out-of-set family still REFUSES", True,
              "refused: %s" % exc.reason)

    from daemon.services.pok_gate import _finalize_verdict
    fin = _finalize_verdict(
        {"verdict": "ACCEPT", "family": None, "explanation": "a durable rule",
         "confidence": 0.9, "question": None},
        slug="reason-01-null-family", body="a durable rule",
        reason="the operational claim of this fact", rows=[], model_alias="quick",
        shadow=False, latency_ms=1)
    expl = getattr(fin, "explanation", "") or ""
    check("H5.d a null family does NOT borrow the BOUNDARY rejection template",
          "rag" not in expl.lower() and "None" not in expl,
          "explanation=%r family=%r" % (expl[:200], getattr(fin, "family", "?")))


def h9_allow_list_derivation():
    print("\n[H9] the allow-list is DERIVED from the route table (never hand-typed)")
    from daemon.tools.pok import (CONTENT_CLASS_ROUTES,
                                  POK_BYPASS_ADMISSIBLE_FAMILIES,
                                  REFUSAL_FAMILY_CLASSES)
    derived = frozenset(f for f, c in REFUSAL_FAMILY_CLASSES.items()
                        if CONTENT_CLASS_ROUTES[c]["route"] == "pok")
    check("H9.a POK_BYPASS_ADMISSIBLE_FAMILIES == the DERIVED set",
          set(POK_BYPASS_ADMISSIBLE_FAMILIES) == set(derived),
          "declared=%s derived=%s" % (sorted(POK_BYPASS_ADMISSIBLE_FAMILIES),
                                      sorted(derived)))
    check("H9.b the allow-list is exactly {reason, redundancy, scope}",
          set(POK_BYPASS_ADMISSIBLE_FAMILIES) == {"reason", "redundancy", "scope"},
          "%s" % sorted(POK_BYPASS_ADMISSIBLE_FAMILIES))
    original = dict(CONTENT_CLASS_ROUTES)
    try:
        CONTENT_CLASS_ROUTES["operational"]["route"] = "board_or_kv"
        moved = frozenset(f for f, c in REFUSAL_FAMILY_CLASSES.items()
                           if CONTENT_CLASS_ROUTES[c]["route"] == "pok")
        check("H9.c a route-table change MOVES the derived set (it is not frozen)",
              moved != frozenset({"reason", "redundancy", "scope"}),
              "mutated derived=%s" % sorted(moved))
    finally:
        CONTENT_CLASS_ROUTES.clear()
        CONTENT_CLASS_ROUTES.update(original)


# ═══ the two SEAM checks (pre-existing behaviour — REPORTED, not asserted) ═
def seam_noop_echo():
    print("\n[SEAM-1] the D5 no-op echo short-circuit (PRE-EXISTING, reported)")
    engine, mgr = scratch_env()
    mgr.board_service = BoardService(engine)
    force_enforce(True)
    slug = "durability-01-sonic-noop-probe"
    body = "A durability-family fact that already sits in POK."
    install_accepting_judge()
    run_write(mgr, slug=slug, body=body, reason="the operational claim")
    install_unavailable_judge("unparsable")
    out = run_write(mgr, slug=slug, body=body, reason="the operational claim")
    pok = pok_rows(engine)
    board = board_items(engine)
    note("a durability fact re-stated with an IDENTICAL body stays in POK "
         "(action=%r, board items=%d, pok rows=%d) — the gate slot sits AFTER "
         "the D5 no-op echo (pok_service.py:585-588). Pre-existing: the same "
         "behaviour was measured at base c11ab367f (byte-unchanged "
         "pok_service.py)." % (out.get("action"), len(board), len(pok)))


def seam_shadow_posture():
    print("\n[SEAM-2] the SHADOW posture (PRE-EXISTING, reported)")
    engine, mgr = scratch_env()
    mgr.board_service = BoardService(engine)
    install_unavailable_judge("unparsable")
    force_enforce(False)  # SHADOW
    run_write(mgr, slug="disk-census-03-missions-not-job-rows",
              body="An unmapped-family fact written under the shadow posture.",
              reason="the operational claim")
    pok = pok_rows(engine)
    board = board_items(engine)
    note("under SHADOW (the daemon's build default) an UNMAPPED family still "
         "lands in POK (pok rows=%d, board items=%d) — the GUARD is "
         "ENFORCE-MODE ONLY. Pre-existing posture, measured identically at "
         "base c11ab367f." % (len(pok), len(board)))


# ═══ NEW AUTHORIZATION PINS (post-fix contract) ═══════════════════════════
# These pins exercise the F1 authorization gate: board landing happens
# IFF the agent holds the EXPLICIT `board` grant AND is board-authorized
# (_is_board_authorized, authorized set {"ari"}). They are RED against a
# base that lacks the F1 fix — by design.
def pin1_shared_meta_kv_only_parks():
    print("\n[PIN1] an agent holding `shared_meta_kv` but NOT `board` (and not "
          "board-authorized) => park, NOT the board")
    engine, mgr = scratch_env()
    mgr.board_service = BoardService(engine)
    install_unavailable_judge("unparsable")
    force_enforce(True)
    saved_grants = pok_tools._agent_tool_grants
    out = None
    try:
        pok_tools._agent_tool_grants = lambda agent_id: ["shared_meta_kv"]
        out = run_write(mgr, slug="durability-01-sonic-authz-kvonly-probe",
                        body="An episode reachable only via shared_meta_kv.",
                        reason="the operational claim of this fact",
                        agent_id="developer")
    finally:
        pok_tools._agent_tool_grants = saved_grants
    pok = pok_rows(engine)
    board = board_items(engine)
    led = ledger_rows(engine)
    markers = marker_rows(engine)
    expl = markers[0].judge_explanation if markers else ""
    fields = marker_fields(expl)
    check("PIN1.a the board received NOTHING (shared_meta_kv never "
          "authorizes a board write)",
          len(board) == 0, "board items=%d" % len(board))
    check("PIN1.b the POK store received NO row", len(pok) == 0,
          "pok rows=%d" % len(pok))
    check("PIN1.c a park receipt exists in the ledger",
          any((r.gate_id or "").startswith("park:") for r in led),
          "gate_ids=%s" % [r.gate_id for r in led])
    check("PIN1.d the envelope reports store=park", out.get("store") == "park",
          json.dumps(out, default=str)[:300])
    check("PIN1.e the additive envelope key board_authorized is False",
          out.get("board_authorized") is False,
          "board_authorized=%r" % out.get("board_authorized"))
    check("PIN1.f the envelope keeps route_fired=true / family=durability / "
          "route=board_or_kv",
          out.get("route_fired") is True and out.get("family") == "durability"
          and out.get("route") == "board_or_kv",
          json.dumps({k: out.get(k) for k in
                      ("route_fired", "family", "route")}, default=str))


def pin2_authorized_agent_lands_on_board():
    print("\n[PIN2] an authorized agent (explicit `board` grant + "
          "board-authorized) => board item 1")
    engine, mgr = scratch_env()
    mgr.board_service = BoardService(engine)
    install_unavailable_judge("unparsable")
    force_enforce(True)
    saved_grants = pok_tools._agent_tool_grants
    out = None
    slug = "durability-01-sonic-authz-authorized-probe"
    try:
        pok_tools._agent_tool_grants = lambda agent_id: (["board"]
                                                       if agent_id == "ari"
                                                       else None)
        out = run_write(mgr, slug=slug,
                        body="An episode landed by an authorized agent.",
                        reason="the operational claim of this fact",
                        agent_id="ari")
    finally:
        pok_tools._agent_tool_grants = saved_grants
    pok = pok_rows(engine)
    board = board_items(engine)
    check("PIN2.a the board received the routed fact (1 item)",
          len(board) == 1 and board[0].title == slug,
          "board items=%d titles=%s" % (len(board), [b.title for b in board]))
    check("PIN2.b the POK store received NO row", len(pok) == 0,
          "pok rows=%d" % len(pok))
    check("PIN2.c the envelope reports store=board", out.get("store") == "board",
          json.dumps({k: out.get(k) for k in
                      ("action", "store", "route", "route_fired", "family",
                       "board_authorized")}, default=str))
    check("PIN2.d the additive envelope key board_authorized is True",
          out.get("board_authorized") is True,
          "board_authorized=%r" % out.get("board_authorized"))
    check("PIN2.e the envelope keeps route_fired=true / family=durability / "
          "route=board_or_kv",
          out.get("route_fired") is True and out.get("family") == "durability"
          and out.get("route") == "board_or_kv",
          json.dumps({k: out.get(k) for k in
                      ("route_fired", "family", "route")}, default=str))


def pin3_created_by_instance_is_instance_id():
    print("\n[PIN3] created_by_instance is an INSTANCE id / system token, "
          "never the agent id")
    engine, mgr = scratch_env()
    mgr.board_service = BoardService(engine)
    install_unavailable_judge("unparsable")
    force_enforce(True)
    saved_grants = pok_tools._agent_tool_grants
    out = None
    slug = "durability-01-sonic-authz-instance-probe"
    try:
        pok_tools._agent_tool_grants = lambda agent_id: (["board"]
                                                       if agent_id == "ari"
                                                       else None)
        out = run_write(mgr, slug=slug,
                        body="An episode whose author is the instance.",
                        reason="the operational claim of this fact",
                        agent_id="ari")
    finally:
        pok_tools._agent_tool_grants = saved_grants
    board = board_items(engine)
    check("PIN3.a the board received the routed fact (1 item)",
          len(board) == 1, "board items=%d" % len(board))
    check("PIN3.b created_by_instance is the instance id (inst-1), never the "
          "agent id (ari)",
          len(board) == 1
          and board[0].created_by_instance == "inst-1"
          and board[0].created_by_instance != "ari",
          "created_by_instance=%r" % (board[0].created_by_instance if board
                                     else None))


def main() -> int:
    print("=" * 78)
    print("PLACEMENT HARNESS — pok-gate-bypass-routing (scratch SQLite only)")
    print("=" * 78)
    for fn in (h1_durability_routes_to_board, h1b_admissible_family_lands_in_pok,
               h1c_unreachable_destination_parks, h2_h3_guard_refusals,
               h8_boundary_family, h5_parser, h9_allow_list_derivation,
               pin1_shared_meta_kv_only_parks, pin2_authorized_agent_lands_on_board,
               pin3_created_by_instance_is_instance_id,
               seam_noop_echo, seam_shadow_posture):
        try:
            fn()
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            check(fn.__name__ + " COMPLETED WITHOUT AN EXCEPTION", False,
                  "see the traceback above")
    passed = sum(1 for _n, ok, _d in RESULTS if ok)
    failed = len(RESULTS) - passed
    print("\n" + "=" * 78)
    print("PLACEMENT HARNESS SUMMARY: %d passed, %d failed, %d checks"
          % (passed, failed, len(RESULTS)))
    for node, ok, detail in RESULTS:
        if not ok:
            print("  FAILED: %s  | %s" % (node, detail))
    print("=" * 78)
    print("RESULT: %s (%d/%d checks passed)"
          % ("PASS" if failed == 0 else "FAIL", passed, len(RESULTS)))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
