"""The version-parity refresher must PUBLISH, not just refresh.

THE BUG THIS GUARDS (accepted finding, 2026-12-20): ``daemon/
standalone_public_lifespan.py`` assigned ``app.state.public_health`` ONCE at
boot, and the refresher loop called ``gate.refresh(engine)`` and DISCARDED
the returned state. ``resolve_health`` (``daemon/standalone_public_app.py``)
reads exactly that attribute per request ⇒ the served ``/views/livez`` body
stayed the boot-time snapshot forever: ``stale:true`` was served while the
host was consistent.

These legs are targeted and hermetic: no DB, no socket, no lifespan run.
The gate's three probes are monkeypatched on the instance; the app state is
a plain attribute bag carrying exactly the attributes ``resolve_health``
reads.
"""

from __future__ import annotations

import re
import types
from pathlib import Path

from daemon.standalone_public_app import (
    PublicHealthState,
    VersionParityGate,
    resolve_health,
)
from daemon.standalone_public_lifespan import publish_parity_refresh

#: The version this tree reports (``daemon/__init__.py``). The gate compares
#: the MAIN's reported version against this one.
OWN_VERSION = "0.32.109"

#: §5.3's bodies, verbatim (the health table is the definition).
SERVING_BODY = {
    "status": "ok",
    "role": "public-surface",
    "enabled": True,
    "stale": False,
    "serving": True,
}
STALE_BODY = {
    "status": "stale-version",
    "role": "public-surface",
    "enabled": True,
    "stale": True,
    "serving": False,
}
MAIN_UNREACHABLE_BODY = {
    "status": "ok",
    "role": "public-surface",
    "enabled": True,
    "stale": False,
    "serving": True,
    "main_reachable": False,
}


def _config():
    """The config double ``resolve_health`` reads (the enabled flag only)."""
    return types.SimpleNamespace(live_views=types.SimpleNamespace(enabled=True))


def _app_state(health: PublicHealthState):
    """The app-state double: the health object + the two substrate handles."""
    return types.SimpleNamespace(
        public_health=health,
        live_views_service=object(),
        view_passcode_service=object(),
    )


def _gate(monkeypatch, *, main=(True, OWN_VERSION), pointer=False):
    """A real gate with its three probes pinned (never the network/disk)."""
    gate = VersionParityGate(
        own_version=OWN_VERSION, main_base_url=None, install_dir=None
    )
    monkeypatch.setattr(gate, "probe_main", lambda: main)
    monkeypatch.setattr(gate, "probe_pointer", lambda: pointer)
    monkeypatch.setattr(gate, "probe_db", lambda engine=None: True)
    return gate


def test_boot_snapshot_is_replaced_by_the_first_refresh(monkeypatch):
    """(a) A stale boot snapshot is REPLACED by the first published refresh.

    THE RED-CAPABLE CORE: before the fix the refresh's return was dropped,
    so ``app.state.public_health`` stayed the stale boot object and the
    route kept answering 503 ``stale-version``.
    """
    boot = PublicHealthState(db_reachable=True, main_reachable=True, stale=True)
    app_state = _app_state(boot)
    config = _config()

    assert resolve_health(app_state, config) == (503, STALE_BODY)

    gate = _gate(monkeypatch)
    published = publish_parity_refresh(app_state, gate)

    assert app_state.public_health is not boot, (
        "the refresh did not replace the boot-time health object"
    )
    assert app_state.public_health is published
    assert published is gate.state
    assert published.stale is False
    assert resolve_health(app_state, config) == (200, SERVING_BODY)


def test_the_served_body_tracks_the_gate_across_ticks(monkeypatch):
    """(b) The loop path: each tick publishes, and the body follows.

    ``main_reachable`` False → 200 ``main-unreachable`` → True → ``ok``.
    Each tick returns a FRESH object (the gate builds a new state per
    refresh) and that object is what the route serves.
    """
    app_state = _app_state(
        PublicHealthState(db_reachable=True, main_reachable=True, stale=False)
    )
    config = _config()

    gate = _gate(monkeypatch, main=(False, None))
    first = publish_parity_refresh(app_state, gate)
    assert resolve_health(app_state, config) == (200, MAIN_UNREACHABLE_BODY)

    monkeypatch.setattr(gate, "probe_main", lambda: (True, OWN_VERSION))
    second = publish_parity_refresh(app_state, gate)

    assert second is not first
    assert app_state.public_health is second
    assert resolve_health(app_state, config) == (200, SERVING_BODY)


def test_the_refresher_loop_calls_the_publishing_helper():
    """(b, static half) The loop's call site goes through the helper.

    The helper can only keep the body truthful if the LOOP actually calls
    it: a revert to ``asyncio.to_thread(gate.refresh, engine)`` would leave
    every behavioural leg above green while re-opening the defect. The pin
    is anchored with ``\\s*`` (reformatting never turns it red) AND with
    ``\\b`` word boundaries on the helper name — a renamed decoy such as
    ``publish_parity_refresh_legacy`` must not satisfy it.
    """
    source = Path(
        __import__(
            "daemon.standalone_public_lifespan", fromlist=["__file__"]
        ).__file__
    ).read_text(encoding="utf-8")

    #: Word-boundary anchored: ``\\b`` fails inside
    #: ``publish_parity_refresh_legacy`` (``_`` is a word character), so a
    #: renamed helper can no longer impersonate the real one.
    loop_pin = r"asyncio\.to_thread\(\s*\bpublish_parity_refresh\b"

    #: The real loop call site, verbatim shape (whitespace-tolerant).
    real_call = (
        "asyncio.to_thread(\n"
        "            publish_parity_refresh, app.state, gate, engine\n"
        "        )"
    )
    #: The decoy the OLD unanchored pin wrongly matched.
    decoy_call = (
        "asyncio.to_thread(\n"
        "            publish_parity_refresh_legacy, app.state, gate, engine\n"
        "        )"
    )

    assert re.search(loop_pin, source), (
        "the refresher loop no longer publishes its refresh"
    )
    assert re.search(loop_pin, real_call), (
        "the anchored pin no longer matches the real loop call site"
    )
    assert not re.search(loop_pin, decoy_call), (
        "the pin matches the publish_parity_refresh_legacy decoy — the "
        "word boundary was lost"
    )
    assert not re.search(
        r"asyncio\.to_thread\(\s*gate\.refresh", source
    ), "the refresher loop discards the refresh's return again"


def test_a_persistently_stale_gate_keeps_the_body_stale(monkeypatch):
    """(c) Staleness is never falsely CLEARED by the publish path.

    A version skew (and, separately, a stale release pointer) keeps the
    route at 503 ``stale-version`` tick after tick.
    """
    app_state = _app_state(
        PublicHealthState(db_reachable=True, main_reachable=True, stale=False)
    )
    config = _config()

    gate = _gate(monkeypatch, main=(True, "0.31.0"))  # version skew
    for _ in range(3):
        publish_parity_refresh(app_state, gate)
        assert resolve_health(app_state, config) == (503, STALE_BODY)

    # The pointer-stale leg alone keeps it stale too.
    monkeypatch.setattr(gate, "probe_main", lambda: (True, OWN_VERSION))
    monkeypatch.setattr(gate, "probe_pointer", lambda: True)
    publish_parity_refresh(app_state, gate)
    assert resolve_health(app_state, config) == (503, STALE_BODY)


def test_a_skew_survives_the_main_going_unreachable(monkeypatch):
    """(d) THE MASKED CASE: an unreachable main cannot clear a skew.

    RED before the sticky-skew fix: ``version_stale`` was computed only
    when the main was reachable, so a persistent skew flipped 503
    ``stale-version`` → 200 ``ok`` the moment the main went down — the
    body said ``ok`` while the process was in fact stale.
    """
    app_state = _app_state(
        PublicHealthState(db_reachable=True, main_reachable=True, stale=False)
    )
    config = _config()

    gate = _gate(monkeypatch, main=(True, "0.31.0"))  # reachable + skew
    publish_parity_refresh(app_state, gate)
    assert resolve_health(app_state, config) == (503, STALE_BODY)

    # The main goes DOWN — the skew must SURVIVE (the masked case).
    monkeypatch.setattr(gate, "probe_main", lambda: (False, None))
    masked = publish_parity_refresh(app_state, gate)
    assert masked.stale is True
    assert masked.main_reachable is False
    assert masked.main_version == "0.31.0"  # the last-reported version
    assert resolve_health(app_state, config) == (503, STALE_BODY)

    # Parity returns — the stickiness CLEARS.
    monkeypatch.setattr(gate, "probe_main", lambda: (True, OWN_VERSION))
    publish_parity_refresh(app_state, gate)
    assert resolve_health(app_state, config) == (200, SERVING_BODY)


def test_unreachable_from_boot_with_no_prior_skew_is_not_stale(monkeypatch):
    """(e) The sticky memory never INVENTS a skew.

    Booting with the main unreachable and no reachable tick ever seen ⇒
    NOT stale — today's 200 ``main-unreachable`` shape is preserved.
    """
    app_state = _app_state(
        PublicHealthState(db_reachable=True, main_reachable=True, stale=False)
    )
    config = _config()

    gate = _gate(monkeypatch, main=(False, None))
    published = publish_parity_refresh(app_state, gate)

    assert published.stale is False
    assert published.main_reachable is False
    assert published.main_version is None
    assert resolve_health(app_state, config) == (200, MAIN_UNREACHABLE_BODY)


def test_a_returning_skew_re_sticks_after_an_outage(monkeypatch):
    """(f) Skew → unreachable → skew again ⇒ STILL stale throughout.

    The comparison is recomputed on every reachable tick, so a skew that
    returns after an outage re-arms immediately.
    """
    app_state = _app_state(
        PublicHealthState(db_reachable=True, main_reachable=True, stale=False)
    )
    config = _config()

    gate = _gate(monkeypatch, main=(True, "0.31.0"))
    publish_parity_refresh(app_state, gate)
    assert resolve_health(app_state, config) == (503, STALE_BODY)

    monkeypatch.setattr(gate, "probe_main", lambda: (False, None))
    publish_parity_refresh(app_state, gate)
    assert resolve_health(app_state, config) == (503, STALE_BODY)

    monkeypatch.setattr(gate, "probe_main", lambda: (True, "0.31.0"))
    publish_parity_refresh(app_state, gate)
    assert resolve_health(app_state, config) == (503, STALE_BODY)
