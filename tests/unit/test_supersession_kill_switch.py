"""PHASE 8 — the kill switch + the read-error lever (plan §7, §10.2).

Assignment (§10.4): ``P-SWITCH``, the absent ⇒ ON resolution, the "the
switch is read ONLY inside the supersession branch" property (the
AST/call-graph assertion), the fail-open posture, and **P-READ-LEVER** —
the read-error lever's two-mode behavioural pin (ABSENT ⇒ the turn
proceeds COUNTED; ``fail_closed`` ⇒ the typed ``supersession-read-failed``
refusal, never ``superseded-target-refused``).

Lane: in-memory SQLite; NO DB, NO NETWORK, NO DAEMON BOOT.
Base leg: every test imports its supersession symbol inside the test body →
RED (ImportError) on the base export.
"""

from __future__ import annotations

import ast
import logging
from pathlib import Path

import pytest

from tests.unit._supersession_testkit import (
    SettingsStub,
    make_engine,
    seed_instance,
    write_supersession_row,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DAEMON = REPO_ROOT / "daemon"

#: The modules allowed to read the two managed keys — every one of them is
#: a SUPERSESSION branch (the act itself, the `/new` choreography, the
#: mapper auto-heal). Nothing else in the daemon may read them.
ALLOWED_SWITCH_READERS = frozenset(
    {
        "daemon/services/supersession.py",
        "daemon/services/supersession_reconcile.py",
        "daemon/sources/registry.py",
        "daemon/sources/mapper.py",
    }
)


def _python_files() -> list[Path]:
    out = []
    for root in ("daemon", "plugins"):
        base = REPO_ROOT / root
        if not base.exists():
            continue
        out.extend(sorted(p for p in base.rglob("*.py") if "__pycache__" not in str(p)))
    return out


class TestPSwitch:
    def test_the_registry_default_is_on(self):
        from daemon.services.settings_service import MANAGED_KEYS

        spec = MANAGED_KEYS["instance_supersession_enabled"]
        assert spec.default is True
        assert spec.config_path is None  # DB/ENV-ONLY — no config field
        assert spec.env_var == "INSTANCE_SUPERSESSION_ENABLED"

    def test_absent_resolves_to_on(self):
        from daemon.services.supersession import supersession_enabled

        assert supersession_enabled(None) is True
        assert supersession_enabled(SettingsStub({})) is True
        assert supersession_enabled(SettingsStub({"unrelated": 1})) is True

    def test_an_explicit_off_value_selects_the_legacy_path(self):
        from daemon.services.supersession import supersession_enabled

        assert supersession_enabled(SettingsStub({"instance_supersession_enabled": False})) is False
        assert supersession_enabled(SettingsStub({"instance_supersession_enabled": True})) is True

    def test_an_unreadable_settings_row_fails_open_to_on(self):
        from daemon.services.supersession import supersession_enabled

        assert supersession_enabled(SettingsStub(raise_on_read=True)) is True

    def test_the_switch_never_gates_the_fence(self):
        """§7.2's asymmetry: the act switch gates the ACT only — an
        already-written record keeps fencing its target."""
        from daemon.services.supersession import (
            SupersededTargetRefused,
            refuse_if_superseded,
        )

        engine = make_engine()
        predecessor = seed_instance(engine, status="terminated")
        successor = seed_instance(engine, status="idle")
        write_supersession_row(
            engine, predecessor_instance_id=predecessor, successor_instance_id=successor
        )

        with pytest.raises(SupersededTargetRefused):
            refuse_if_superseded(
                instance_id=predecessor,
                site="switch-off",
                surface="G1",
                engine=engine,
                source="discord:user-1",
                label="message enqueue",
                settings_service=SettingsStub(
                    {"instance_supersession_enabled": False}
                ),
            )

    def test_the_switch_is_read_only_inside_the_supersession_branch(self):
        """The AST/call-graph assertion: no module outside the supersession
        branch may call the two managed-key readers."""
        offenders: dict[str, list[str]] = {}
        for path in _python_files():
            rel = str(path.relative_to(REPO_ROOT))
            if rel in ALLOWED_SWITCH_READERS:
                continue
            try:
                module = ast.parse(path.read_text())
            except SyntaxError:  # pragma: no cover — not a source file
                continue
            for node in ast.walk(module):
                if not isinstance(node, ast.Call):
                    continue
                name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
                if name in {"supersession_enabled", "supersession_read_error_mode"}:
                    offenders.setdefault(rel, []).append(name)
        assert offenders == {}, (
            "the managed-key readers are reachable outside the supersession "
            f"branch: {offenders}"
        )

    def test_the_fence_predicate_never_reads_the_switch(self):
        import daemon.services.supersession as sup

        source = (DAEMON / "services" / "supersession.py").read_text()
        module = ast.parse(source)
        predicate = None
        for node in ast.walk(module):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "is_superseded":
                predicate = node
        assert predicate is not None
        body = ast.unparse(predicate)
        assert "supersession_enabled" not in body
        assert "supersession_read_error_mode" not in body
        assert "settings" not in body.lower()


class TestPReadLever:
    def test_the_registry_default_is_fail_open(self):
        from daemon.services.settings_service import MANAGED_KEYS

        spec = MANAGED_KEYS["instance_supersession_read_error_mode"]
        assert spec.default == "fail_open"
        assert spec.config_path is None
        assert spec.env_var == "INSTANCE_SUPERSESSION_READ_ERROR_MODE"

    def test_absent_and_unknown_values_resolve_to_fail_open(self):
        from daemon.services.supersession import supersession_read_error_mode

        assert supersession_read_error_mode(None) == "fail_open"
        assert supersession_read_error_mode(SettingsStub({})) == "fail_open"
        # UNKNOWN may never authorise a refusal
        assert (
            supersession_read_error_mode(
                SettingsStub({"instance_supersession_read_error_mode": "whatever"})
            )
            == "fail_open"
        )
        assert (
            supersession_read_error_mode(
                SettingsStub({"instance_supersession_read_error_mode": "fail_closed"})
            )
            == "fail_closed"
        )

    def test_absent_lets_the_turn_proceed_and_counts_the_read_error(self, caplog):
        import daemon.services.supersession as sup
        from daemon.repositories.supersession.repository import SupersessionReadError

        engine = make_engine()
        target = seed_instance(engine, status="running")

        class _FailingReader:
            def get_for_predecessor(self, *, predecessor_instance_id):
                raise SupersessionReadError("simulated DB blip")

        emits: list[tuple] = []
        original_emit = sup._emit_counter
        sup._emit_counter = lambda name, value=1, **labels: emits.append((name, labels))
        sup._refusal_log_windows.clear()
        try:
            with caplog.at_level(logging.WARNING, logger="daemon.services.supersession"):
                result = sup.refuse_if_superseded(
                    instance_id=target,
                    site="read-error",
                    surface="G1",
                    engine=engine,
                    repo=_FailingReader(),
                    source="discord:user-1",
                    label="message enqueue",
                )
        finally:
            sup._emit_counter = original_emit
            sup._refusal_log_windows.clear()

        assert result is None, "the ABSENT lever is NEUTRAL — the turn proceeds"
        assert emits, "the read error must be COUNTED"
        assert emits[0][0] == sup.M3_METRIC_NAME
        assert any("fence read failed" in r.getMessage() for r in caplog.records)

    def test_fail_closed_refuses_with_the_distinct_token(self):
        import daemon.services.supersession as sup
        from daemon.repositories.supersession.repository import SupersessionReadError

        engine = make_engine()
        target = seed_instance(engine, status="running")

        class _FailingReader:
            def get_for_predecessor(self, *, predecessor_instance_id):
                raise SupersessionReadError("simulated DB blip")

        sup._refusal_log_windows.clear()
        with pytest.raises(sup.SupersededTargetRefused) as excinfo:
            sup.refuse_if_superseded(
                instance_id=target,
                site="read-error",
                surface="G1",
                engine=engine,
                repo=_FailingReader(),
                source="discord:user-1",
                label="message enqueue",
                settings_service=SettingsStub(
                    {"instance_supersession_read_error_mode": "fail_closed"}
                ),
            )
        sup._refusal_log_windows.clear()

        assert excinfo.value.token == sup.SUPERSESSION_READ_FAILED_TOKEN
        assert excinfo.value.token != sup.SUPERSEDED_TOKEN

    def test_a_non_record_read_is_an_unusable_read_not_a_hit(self):
        """The O-1 unusable-read rule: a fake/broken engine leaking a
        non-row object must NEVER refuse every call."""
        import daemon.services.supersession as sup

        engine = make_engine()
        target = seed_instance(engine, status="running")

        class _LeakyReader:
            def get_for_predecessor(self, *, predecessor_instance_id):
                return object()  # not an InstanceSupersession row

        sup._refusal_log_windows.clear()
        assert (
            sup.refuse_if_superseded(
                instance_id=target,
                site="unusable-read",
                surface="G1",
                engine=engine,
                repo=_LeakyReader(),
                source="discord:user-1",
                label="message enqueue",
            )
            is None
        )
        sup._refusal_log_windows.clear()

    def test_the_additive_helper_fails_open_on_a_read_error(self):
        from daemon.repositories.supersession.repository import SupersessionReadError
        from daemon.services.supersession import predecessor_is_fenced

        class _BrokenEngine:
            def connect(self, *a, **kw):  # pragma: no cover — never reached
                raise SupersessionReadError("no connection")

        assert predecessor_is_fenced("inst-1", engine=_BrokenEngine()) is False
        assert predecessor_is_fenced(None, engine=_BrokenEngine()) is False
        assert predecessor_is_fenced("inst-1", engine=None) is False
