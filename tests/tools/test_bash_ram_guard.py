# ENSEMBLE-32: platform-fixture rationale — see docs/runbooks/ram-guard-and-unit-bounds.md "Test-platform census"
"""Bash-lane RAM auto-termination tests (phase3-plan.md T14).

The pack covers the five shapes the plan names:

* (a) a REAL ballooning tree under a small INJECTED ceiling — the whole
  tree dies and the return is the typed envelope whose DECIDING value
  clears the ceiling;
* (b) an under-limit command — byte-identical to the BASE COMMIT;
* (c) the kill-switch OFF path — a complete no-op, byte-identical;
* (d) the negative paths — a non-Linux platform guard, an unreadable
  ``/proc``, an enumeration failure;
* (e) the leaderless-tree shape.

Plus the lane contracts the plan pins: the SECURITY ROUTING (the
LLM-facing schema gains NO ceiling parameter), the publication ORDERING
(asserted by a RECORDING FAKE, not by inspection), the three-registry
release ORDER, the exit-kind vocabulary, the single bytes→KB conversion,
the durable row staying OPEN, the bounded wait's derivation, and the
additive refusal / pending surfaces.

**Fencing (test-plan.md §2).**  Every spawning test runs under the house
fences: ``ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`` is pinned by the
runner, the ``POSTGRES_*`` family is scrubbed per-variable, the ceilings
are INJECTED and MiB-scale (the production default is NEVER used), and
the harness refuses to allocate when the host is short on memory.

**The goldens** below were captured from the BASE COMMIT ``b1c46e302``
(the RAM-guard substrate commit) — the byte-identity contract is
"identical to the base commit", so the reference is a checked-in golden
with its provenance recorded inline (test-plan.md §1.3).
"""

from __future__ import annotations

import asyncio
import importlib
import json
import os
import signal
import time
from pathlib import Path

import pytest

bash_module = importlib.import_module("daemon.tools.bash")

from daemon.services.ram_guard import set_ram_guard
from daemon.services.ram_guard.errors import ENVELOPE_KEYS
from daemon.services.ram_guard.guard import RAM_GUARD_PENDING_MAX
from daemon.services.ram_guard.platform.base import ArmedExecution
from daemon.services.ram_guard.verdict import (
    STATE_BREACHED,
    STATE_KILLED,
    STATE_RELEASED,
    STATE_REFUSED,
    STATE_WATCHING,
    SpawnRecord,
)
from daemon.services.resource_monitor.pid_registry import (
    EXIT_KIND_RAM_KILLED,
    EXIT_KIND_SUCCESS,
    EXIT_KIND_TIMEOUT,
    VALID_EXIT_KINDS,
    get_pid_registry,
    reset_pid_registry_for_tests,
)
from tests.helpers.ram_guard_lane_doubles import LaneEnforcer

INSTANCE = "inst-ram-guard-tests"

#: The INJECTED ceiling — 64 MiB (never the production default).
CEILING_BYTES = 64 * 1024 * 1024
#: Each grandchild's private allocation.
CHILD_BYTES = 40 * 1024 * 1024
#: The grandchild count.
CHILD_COUNT = 3
#: The planned allocation (the harness's headroom check).
PLANNED_BYTES = CHILD_BYTES * CHILD_COUNT

# ── The base-commit goldens (test-plan.md §1.3) ────────────────────────────
# Provenance: base commit b1c46e302, worktree
# /home/nea/ensemble-src-wt-ram-auto-termination, captured with
#   bash.coroutine(command=<the command below>, instance_id="golden-inst")
GOLDEN_ECHO_HI = "STDOUT:\nhi\n\n\nEXIT CODE: 0"
GOLDEN_STDOUT_STDERR = "STDOUT:\nout\n\n\nSTDERR:\nerr\n\n\nEXIT CODE: 0"
GOLDEN_EXIT_3 = "STDOUT:\nx\n\n\nEXIT CODE: 3"

#: The ballooning script — REAL processes that genuinely allocate.
#: Each forked child touches every page of its own buffer, so the
#: private (PSS-visible) footprint is real and NOT a shared-page
#: over-count.  The pid file records every grandchild so the test can
#: assert that EVERY one of them died.
_BALLOON_PY = """
import os, sys, time
size = int(sys.argv[1])
kids = int(sys.argv[2])
pidfile = sys.argv[3]
for _ in range(kids):
    pid = os.fork()
    if pid == 0:
        try:
            fd = os.open(pidfile, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            os.write(fd, (str(os.getpid()) + "\\n").encode())
            os.close(fd)
            buf = bytearray(size)
            for off in range(0, size, 4096):
                buf[off] = 1
            time.sleep(120)
        finally:
            os._exit(0)
time.sleep(120)
"""


# ── The helpers ────────────────────────────────────────────────────────────


def _mem_available_bytes() -> int:
    """The host's available memory (0 when it cannot be read)."""
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        return 0
    return 0


def _require_headroom(needed: int) -> None:
    """Refuse to allocate when the host is short on memory."""
    available = _mem_available_bytes()
    if available <= 0 or available < needed:
        pytest.skip(
            f"insufficient host memory: {available} bytes available, "
            f"{needed} required"
        )


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except (ProcessLookupError, OSError):
        return False


def _read_pids(pidfile: Path) -> list[int]:
    try:
        raw = pidfile.read_text()
    except OSError:
        return []
    out = []
    for line in raw.splitlines():
        line = line.strip()
        if line.isdigit():
            out.append(int(line))
    return out


def _make_record(**overrides) -> SpawnRecord:
    """A real :class:`SpawnRecord` (the substrate's own dataclass)."""
    record = SpawnRecord(
        tracking_id="tracking-1",
        instance_id=INSTANCE,
        lane="bash",
        pid=4242,
        pgid=4242,
        start_time_jiffies=1,
        ceiling_bytes=CEILING_BYTES,
        poll_interval_ms=100,
        grace_ms=100,
    )
    for key, value in overrides.items():
        setattr(record, key, value)
    return record


class _RecordingGuard:
    """A RECORDING fake for the guard — the ORDERING assertions.

    The fake publishes the verdict on a chosen read (``publish_after_reads``)
    so the lane's ordering — publication BEFORE ``mark_exit`` and BEFORE
    the guard release — is OBSERVABLE, not assumed (phase3-plan.md T5).
    """

    def __init__(
        self,
        record: SpawnRecord | None = None,
        *,
        events: list | None = None,
        publish_after_reads: int | None = None,
        publish_reason: str = "killed:ladder",
    ) -> None:
        self.record = record
        self.events = events if events is not None else []
        self.publish_after_reads = publish_after_reads
        self.publish_reason = publish_reason
        self.registered: list[dict] = []
        self.released_grants: list[str] = []
        self.released: list[str] = []
        self.release_calls: list[str] = []
        self.release_refusals: list[str] = []
        #: The stop confirmations the lane carried into each release.
        self.release_confirmations: list[bool] = []
        self._reads = 0

    # ── the 2026-12-08 ADMISSION + ARMING seam ────────────────────────────
    # The lanes now go through ``prepare_spawn``: the tripwire, the
    # admission (``admit``) and the containment (``resolve_enforcer`` →
    # ``arm``).  The double implements that seam with the SAME contract
    # (a real ``AdmissionOutcome`` and a real spawn) — the assertions are
    # NOT weakened to accommodate it.  The admissions are recorded on
    # their OWN list: the ORDERING assertions read ``events`` and must
    # see exactly the lane's own ordering.

    def admit(self, **kwargs):
        from tests.helpers.ram_guard_lane_doubles import guard_double_admission

        from tests.helpers.ram_guard_lane_doubles import (
            LANE_DOUBLE_CEILING_BYTES,
        )

        return guard_double_admission(
            self,
            instance_id=kwargs.get("instance_id"),
            lane=kwargs.get("lane", "bash"),
            # The REQUESTED ceiling (the internal/test seam) must reach
            # the admission — the GRANTED ceiling is what the tools
            # register (fix cluster C2).
            ceiling_bytes=(
                kwargs.get("ceiling_bytes") or LANE_DOUBLE_CEILING_BYTES
            ),
        )

    def release_grant(self, reservation_id: str) -> bool:
        """The v0.32.49 LEDGER-FIRST release seam (by id, idempotent)."""
        rid = str(reservation_id or "")
        if not rid:
            return False
        if rid in self.released_grants:
            return False
        self.released_grants.append(rid)
        self.events.append(("release_grant", rid))
        return True

    def resolve_enforcer(self, mode=None):
        from tests.helpers.ram_guard_lane_doubles import guard_double_enforcer

        return guard_double_enforcer(self)

    # ── the guard's registry API (the facade calls exactly these three) ──
    def register(self, **kwargs):
        self.events.append(("register", kwargs))
        self.registered.append(kwargs)
        return self.record

    def read_verdict(self, tracking_id: str):
        self._reads += 1
        self.events.append(("read_verdict", self._reads))
        if (
            self.publish_after_reads is not None
            and self._reads >= self.publish_after_reads
            and self.record is not None
        ):
            # The execution-lane thread PUBLISHES the verdict.
            self.record.state = STATE_KILLED
            self.record.reason = self.publish_reason
            self.record.killed_at = time.time()
            self.record.observed_peak_bytes = 96 * 1024 * 1024
            self.record.confirmed_pss_bytes = 96 * 1024 * 1024
            self.record.peak_is_lower_bound = True
            self.record.under_report_bound_bytes = 1024
            self.record.metric = "summed_rss"
            self.record.trigger_metric = "summed_rss"
            self.record.tree_complete = True
            self.record.members_total = 4
            self.record.members_killable = 4
            self.record.members_unreachable = 0
            self.events.append(("publication",))
        return self.record

    def release(
        self, tracking_id: str, *, force: bool = False, unit_stopped: bool = False
    ) -> bool:
        self.events.append(("release", tracking_id))
        self.release_calls.append(tracking_id)
        self.release_confirmations.append(bool(unit_stopped))
        # The guard's OWN release rules (arch §15 B21): a CLAIMED
        # record's release is deferred to the lane; a LIVE watch (a
        # non-empty group) is the liveness sweep's to release.
        #
        # C1: the contained-exec FAST PATH — the CALLER's stop
        # confirmation (``unit_stopped``) retires a record whose liveness
        # gates would refuse it (the claim gate still stands).
        if self.record is not None and not force:
            if self.record.claim_token is not None:
                self.release_refusals.append(tracking_id)
                return False
            if not unit_stopped and self.record.group_member_count > 0:
                self.release_refusals.append(tracking_id)
                return False
        self.released.append(tracking_id)
        return True


class _FakeProcess:
    """A stand-in for ``asyncio.subprocess.Process``."""

    pid = 4242
    returncode = 0

    def wait(self):
        loop = asyncio.get_running_loop()
        future = loop.create_future()
        loop.call_soon(future.set_result, 0)
        return future


class _FakeBashRegistry:
    """A minimal ``BashProcessRegistry`` stand-in that records calls."""

    def __init__(self, events: list | None = None) -> None:
        self.events = events if events is not None else []
        self.registers: list[tuple] = []
        self.unregisters: list[tuple] = []

    def get_durable_writer(self):
        return None

    async def register(self, instance_id: str, pid: int, pgid: int, armed=None) -> None:
        self.registers.append((instance_id, pid, pgid, armed))

    async def unregister(self, instance_id: str, pid: int) -> None:
        self.unregisters.append((instance_id, pid))
        self.events.append("bash_registry_unregister")


@pytest.fixture(autouse=True)
def _switches_on(monkeypatch):
    """Both master switches default ON (absent ⇒ ON in every lane)."""
    monkeypatch.delenv("ENSEMBLE_RAM_GUARD", raising=False)
    monkeypatch.delenv("ENSEMBLE_BASH_ORPHAN_REAPER", raising=False)


@pytest.fixture(autouse=True)
def _ram_fence(monkeypatch, tmp_path):
    """T2 — every spawning test runs under the house fence; ASSERTED to hold."""
    from tests.helpers.ram_guard_fence import apply_fence, assert_fence_applied

    fake_home, auth_names = apply_fence(monkeypatch, tmp_path)
    yield
    assert_fence_applied(fake_home, auth_names)


@pytest.fixture(autouse=True)
def _clean_pid_registry():
    reset_pid_registry_for_tests()
    yield
    reset_pid_registry_for_tests()


@pytest.fixture
def fake_guard():
    """Install a recording fake guard; clear it afterwards."""
    guard = _RecordingGuard()
    set_ram_guard(guard)
    try:
        yield guard
    finally:
        set_ram_guard(None)


@pytest.fixture
def real_guard():
    """A REAL guard with an INJECTED 64 MiB ceiling (never the default)."""
    from daemon.services.ram_guard.guard import RamGuard

    guard = RamGuard(
        enabled=True,
        resolved_ceiling=(CEILING_BYTES, "test"),
        poll_interval_ms=100,
        grace_ms=100,
        pss_confirm_deadline_ms=250,
        # The TRACKED mode — the sampling lane.
        #
        # These legs assert the GUARD'S OWN kill path (the ladder's
        # verdict, the proc lane's ``ram_killed: true`` surface).  Under
        # the default ``require`` mode the execution would instead be
        # contained by the KERNEL (a transient unit with MemoryMax) and
        # the verdict would be the cgroup's OOM — a different contract,
        # exercised by the opt-in real-scope test.  The mode is the
        # CONTAINMENT under test; the ASSERTIONS are unchanged.
        containment_mode="tracked",
    )
    set_ram_guard(guard)
    guard.start()
    try:
        yield guard
    finally:
        guard.stop()
        guard.join(3.0)
        set_ram_guard(None)


def _balloon_script(tmp_path: Path) -> Path:
    script = tmp_path / "balloon.py"
    script.write_text(_BALLOON_PY)
    return script


# ── T1 — the SECURITY ROUTING: the schema gains NO ceiling parameter ──────


class TestSecurityRuling:
    def test_llm_facing_schema_has_no_ceiling_parameter(self):
        assert list(bash_module.BashInputSchema.model_fields) == [
            "command",
            "timeout",
            "workdir",
            "input",
            "env",
        ]
        assert "ram_ceiling_bytes" not in bash_module.bash.args_schema.model_fields
        assert "ceiling" not in json.dumps(
            bash_module.bash.args_schema.model_json_schema()
        )

    async def test_the_internal_ceiling_seam_is_honoured(self, fake_guard):
        """The INTERNAL override reaches the guard's registration."""
        await bash_module.bash.coroutine(
            command="echo hi",
            instance_id=INSTANCE,
            ram_ceiling_bytes=12345678,
        )
        assert len(fake_guard.registered) == 1
        assert fake_guard.registered[0]["ceiling_bytes"] == 12345678

    async def test_no_override_registers_the_granted_ceiling(self, fake_guard):
        """No override ⇒ the GRANTED ceiling is registered (fix cluster C2).

        The registered ceiling is the one the admission awarded — which is
        also the unit's ``MemoryMax``.  It used to be ``None`` ("the
        guard's own resolved ceiling"), which diverged from the enforced
        cap: the guard's resolved field is a BOOT-TIME snapshot, while the
        granted ceiling is per-admission (the fleet budget can clamp it).
        """
        from tests.helpers.ram_guard_lane_doubles import (
            LANE_DOUBLE_CEILING_BYTES,
        )

        await bash_module.bash.coroutine(command="echo hi", instance_id=INSTANCE)
        assert len(fake_guard.registered) == 1
        assert (
            fake_guard.registered[0]["ceiling_bytes"]
            == LANE_DOUBLE_CEILING_BYTES
        )


# ── T2 — the kill-switch ───────────────────────────────────────────────────


class TestKillSwitch:
    @pytest.mark.parametrize(
        "raw,expected",
        [
            (None, True),
            ("", True),
            ("   ", True),
            ("0", False),
            ("false", False),
            ("FALSE", False),
            ("no", False),
            ("off", False),
            ("OFF", False),
            ("1", True),
            ("yes", True),
            ("enabled", True),
        ],
    )
    def test_switch_parsing(self, raw, expected):
        env = {} if raw is None else {"ENSEMBLE_RAM_GUARD": raw}
        assert bash_module._ram_guard_switch(env) is expected

    async def test_switch_off_registers_nothing(self, fake_guard, monkeypatch):
        monkeypatch.setenv("ENSEMBLE_RAM_GUARD", "0")
        out = await bash_module.bash.coroutine(command="echo hi", instance_id=INSTANCE)
        assert out == GOLDEN_ECHO_HI
        assert fake_guard.registered == []

    @pytest.mark.skipif(
        not __import__("sys").platform.startswith("linux"),
        reason="EXPECTED CONSEQUENCE OF THE FIX: on darwin the node now proceeds past the footer golden to registry_depth; passes on Linux.",
    )
    async def test_switch_off_is_byte_identical_to_on(self, real_guard, monkeypatch):
        monkeypatch.setenv("ENSEMBLE_RAM_GUARD", "0")
        off = await bash_module.bash.coroutine(
            command="echo hi", instance_id=INSTANCE
        )
        # No registration ⇒ no record ⇒ no measurement of this tree.
        assert real_guard.health()["registry_depth"] == 0
        monkeypatch.delenv("ENSEMBLE_RAM_GUARD", raising=False)
        on = await bash_module.bash.coroutine(command="echo hi", instance_id=INSTANCE)
        assert off == on == GOLDEN_ECHO_HI
        # The ON path DOES register (the switch is the only difference).
        assert real_guard.health()["registry_depth"] == 1

    async def test_no_guard_installed_is_a_no_op(self, monkeypatch):
        assert bash_module._get_ram_guard() is None
        out = await bash_module.bash.coroutine(command="echo hi", instance_id=INSTANCE)
        assert out == GOLDEN_ECHO_HI


# ── T3 — the registration (the captured pgid; the fallback invariant) ─────


class TestRegistration:
    async def test_registration_uses_the_captured_pgid_and_never_re_derives(
        self, fake_guard, monkeypatch
    ):
        real_getpgid = os.getpgid
        calls: list[int] = []

        def counting_getpgid(pid):
            calls.append(pid)
            return real_getpgid(pid)

        monkeypatch.setattr(bash_module.os, "getpgid", counting_getpgid)
        await bash_module.bash.coroutine(command="echo hi", instance_id=INSTANCE)
        # NO second getpgid — the TOCTOU the capture block respects.
        assert len(calls) == 1
        assert len(fake_guard.registered) == 1
        registration = fake_guard.registered[0]
        assert registration["pgid"] == registration["pid"]
        assert registration["lane"] == "bash"
        assert registration["instance_id"] == INSTANCE
        assert registration["tracking_id"]

    async def test_pgid_falls_back_to_pid_when_getpgid_raises(
        self, fake_guard, monkeypatch
    ):
        def raising_getpgid(_pid):
            raise ProcessLookupError("no such process")

        monkeypatch.setattr(bash_module.os, "getpgid", raising_getpgid)
        await bash_module.bash.coroutine(command="echo hi", instance_id=INSTANCE)
        assert len(fake_guard.registered) == 1
        registration = fake_guard.registered[0]
        # start_new_session=True ⇒ PGID == PID.
        assert registration["pgid"] == registration["pid"]

    async def test_no_instance_id_registers_nothing(self, fake_guard, caplog):
        with caplog.at_level("WARNING"):
            out = await bash_module.bash.coroutine(command="echo hi", instance_id=None)
        assert "hi" in out
        assert fake_guard.registered == []


# ── T5 — the PUBLICATION ORDERING (the recording fake) ─────────────────────


class TestPublicationOrdering:
    async def test_publication_precedes_mark_exit_and_the_guard_release(
        self, monkeypatch
    ):
        events: list = []
        record = _make_record(
            state=STATE_BREACHED,
            breach_at=time.time(),
            claim_token=11,
            observed_peak_bytes=96 * 1024 * 1024,
        )
        guard = _RecordingGuard(record, events=events, publish_after_reads=2)
        set_ram_guard(guard)
        try:
            monkeypatch.setattr(
                bash_module,
                "_pid_registry_mark_exit",
                lambda **kwargs: events.append(("mark_exit", kwargs["exit_kind"])),
            )
            out = await bash_module.bash.coroutine(
                command="echo hi", instance_id=INSTANCE
            )
        finally:
            set_ram_guard(None)

        payload = json.loads(out)
        assert payload["code"] == "ram_limit_exceeded"

        kinds = [event[0] for event in events]
        publication = kinds.index("publication")
        release = kinds.index("release")
        mark_exit = kinds.index("mark_exit")
        # The publication is observed BEFORE the release and BEFORE the
        # mark_exit — the ordering is observable, not assumed.
        assert publication < release
        assert publication < mark_exit
        assert release < mark_exit
        # The success arm's mark_exit did NOT run.
        exit_kinds = [event[1] for event in events if event[0] == "mark_exit"]
        assert exit_kinds == [EXIT_KIND_RAM_KILLED]
        assert EXIT_KIND_SUCCESS not in exit_kinds

    async def test_the_success_arm_mark_exit_does_not_run_on_a_ram_kill(
        self, monkeypatch
    ):
        events: list = []
        record = _make_record(
            state=STATE_KILLED,
            reason="killed:ladder",
            breach_at=time.time(),
            killed_at=time.time(),
            observed_peak_bytes=96 * 1024 * 1024,
        )
        guard = _RecordingGuard(record, events=events)
        set_ram_guard(guard)
        try:
            monkeypatch.setattr(
                bash_module,
                "_pid_registry_mark_exit",
                lambda **kwargs: events.append(("mark_exit", kwargs["exit_kind"])),
            )
            await bash_module.bash.coroutine(
                command="echo hi", instance_id=INSTANCE
            )
        finally:
            set_ram_guard(None)
        exit_kinds = [event[1] for event in events if event[0] == "mark_exit"]
        assert exit_kinds == [EXIT_KIND_RAM_KILLED]


class TestInvertedOrderingErasesTheVerdict:
    """D-1 (phase6 T13 acceptance) — the ERASE DEMO.

    ``PidRegistry.mark_exit`` is ONE-SHOT: it deletes the live row on the
    FIRST exit_kind (``pid_registry.py:423``).  A second ``mark_exit`` for
    the same ``(pid, start_time)`` is a NO-OP (the row is gone).  So if the
    success arm's ``mark_exit(EXIT_KIND_SUCCESS)`` ran BEFORE the RAM arm,
    the RAM ``mark_exit(EXIT_KIND_RAM_KILLED)`` would find nothing and
    PERMANENTLY erase the RAM verdict.

    This test DRIVES that outcome directly against the real registry — the
    counter-mutation (matrix leg M14) plants the inverted ordering in
    ``bash.py`` and reddens the positive-ordering pin.
    """

    def test_an_inverted_ordering_permanently_erases_the_ram_verdict(self):
        reset_pid_registry_for_tests()
        registry = get_pid_registry()
        pid, start_time = 700001, 12345
        registry.register(
            pid=pid,
            start_time=start_time,
            kind="bash",
            instance_id=INSTANCE,
            pgid=pid,
            command="echo hi",
            detail="erase-demo",
            parent_pid=os.getpid(),
        )
        # INVERTED ordering: the success arm's mark_exit runs FIRST.
        registry.mark_exit(
            pid=pid,
            start_time=start_time,
            exit_code=0,
            exit_kind=EXIT_KIND_SUCCESS,
            peak_rss_kb=1,
        )
        # …then the RAM arm's mark_exit runs — and finds NOTHING (the live
        # row was already deleted): the verdict is ERASED.
        erased = registry.mark_exit(
            pid=pid,
            start_time=start_time,
            exit_code=None,
            exit_kind=EXIT_KIND_RAM_KILLED,
            peak_rss_kb=96 * 1024,
        )
        assert erased is None  # the one-shot delete already consumed the row
        history = registry.drain_history()
        exit_kinds = [row.exit_kind for row in history]
        # The RAM verdict is ABSENT from the record — permanently erased.
        assert EXIT_KIND_RAM_KILLED not in exit_kinds
        assert exit_kinds == [EXIT_KIND_SUCCESS]

    def test_the_correct_ordering_preserves_the_ram_verdict(self):
        reset_pid_registry_for_tests()
        registry = get_pid_registry()
        pid, start_time = 700002, 22222
        registry.register(
            pid=pid,
            start_time=start_time,
            kind="bash",
            instance_id=INSTANCE,
            pgid=pid,
            command="echo hi",
            detail="preserve-demo",
            parent_pid=os.getpid(),
        )
        # CORRECT ordering: the RAM arm's mark_exit runs (only) — the verdict
        # SURVIVES unambiguously.
        kept = registry.mark_exit(
            pid=pid,
            start_time=start_time,
            exit_code=None,
            exit_kind=EXIT_KIND_RAM_KILLED,
            peak_rss_kb=96 * 1024,
        )
        assert kept is not None
        history = registry.drain_history()
        assert [row.exit_kind for row in history] == [EXIT_KIND_RAM_KILLED]


# ── T12 — the three-registry release ORDER ─────────────────────────────────


class TestReleaseOrder:
    async def _run_ram_arm(self, monkeypatch, order, *, raise_guard=False):
        record = _make_record(
            state=STATE_KILLED,
            reason="killed:ladder",
            breach_at=time.time(),
            killed_at=time.time(),
            observed_peak_bytes=96 * 1024 * 1024,
        )
        guard = _RecordingGuard(record)
        set_ram_guard(guard)
        try:
            def guard_release(_tracking_id, **_kwargs):
                order.append("guard")
                if raise_guard:
                    raise RuntimeError("the guard release exploded")
                return True

            monkeypatch.setattr(bash_module, "_ram_guard_release", guard_release)
            monkeypatch.setattr(
                bash_module,
                "get_bash_process_registry",
                lambda: _FakeBashRegistry(order),
            )
            monkeypatch.setattr(
                bash_module,
                "_pid_registry_mark_exit",
                lambda **kwargs: order.append("mark_exit"),
            )
            out = await bash_module.bash.coroutine(
                command="echo hi", instance_id=INSTANCE
            )
        finally:
            set_ram_guard(None)
        return out

    async def test_release_order_is_guard_then_registry_then_pid_registry(
        self, monkeypatch
    ):
        order: list = []
        await self._run_ram_arm(monkeypatch, order)
        # The three release steps, IN ORDER: guard registry → the
        # BashProcessRegistry → the pid_registry's mark_exit.
        assert "guard" in order
        assert "bash_registry_unregister" in order
        assert "mark_exit" in order
        assert (
            order.index("guard")
            < order.index("bash_registry_unregister")
            < order.index("mark_exit")
        )

    async def test_a_raising_release_step_does_not_abort_the_others(
        self, monkeypatch
    ):
        order: list = []
        await self._run_ram_arm(monkeypatch, order, raise_guard=True)
        # The guard release raised — the other two STILL ran.
        assert "bash_registry_unregister" in order
        assert "mark_exit" in order
        assert (
            order.index("guard")
            < order.index("bash_registry_unregister")
            < order.index("mark_exit")
        )


# ── T6 — the typed envelope ────────────────────────────────────────────────


class TestEnvelope:
    async def test_the_envelope_key_set_is_exact_and_ordered(self, monkeypatch):
        record = _make_record(
            state=STATE_KILLED,
            reason="killed:ladder",
            breach_at=time.time(),
            killed_at=time.time(),
            observed_peak_bytes=96 * 1024 * 1024,
            confirmed_pss_bytes=100 * 1024 * 1024,
        )
        guard = _RecordingGuard(record)
        set_ram_guard(guard)
        try:
            out = await bash_module.bash.coroutine(
                command="echo hi", instance_id=INSTANCE
            )
        finally:
            set_ram_guard(None)
        payload = json.loads(out)
        assert list(payload.keys()) == list(ENVELOPE_KEYS)
        assert payload["ok"] is False
        assert payload["code"] == "ram_limit_exceeded"
        assert payload["surface"] == "bash.exec"
        assert payload["reason"].startswith("killed:")
        assert payload["limit_bytes"] == CEILING_BYTES
        # ``rearm_threshold_bytes`` sits IMMEDIATELY after ``limit_bytes``.
        keys = list(payload.keys())
        assert keys.index("rearm_threshold_bytes") == keys.index("limit_bytes") + 1
        assert payload["rearm_threshold_bytes"] == 0
        assert payload["ram_breach_observed"] is True
        assert payload["coincident_timeout"] is False
        # The DECIDING value clears the ceiling.
        assert payload["confirmed_pss_bytes"] >= payload["limit_bytes"]
        # The message carries the enforced-threshold clause, verbatim.
        assert payload["message"].startswith(
            "The enforced trigger threshold was "
        )
        assert "the resolved ceiling is" in payload["message"]

    async def test_the_envelope_is_the_entire_return_string(self, monkeypatch):
        record = _make_record(
            state=STATE_KILLED,
            reason="killed:ladder",
            breach_at=time.time(),
            killed_at=time.time(),
        )
        guard = _RecordingGuard(record)
        set_ram_guard(guard)
        try:
            out = await bash_module.bash.coroutine(
                command="echo hi", instance_id=INSTANCE
            )
        finally:
            set_ram_guard(None)
        # It PARSES as JSON — nothing wraps it.
        json.loads(out)
        assert "EXIT CODE" not in out

    async def test_the_envelope_preempts_the_truncation_arm(self, monkeypatch):
        """D7 — a >150 000-byte output does NOT truncate a RAM kill.

        The phase-3 risk row makes a truncation-shaped return for a RAM
        kill a test failure: the RAM arm returns the envelope BEFORE
        the 150 k truncation arm.
        """
        record = _make_record(
            state=STATE_KILLED,
            reason="killed:ladder",
            breach_at=time.time(),
            killed_at=time.time(),
            observed_peak_bytes=96 * 1024 * 1024,
        )
        guard = _RecordingGuard(record)
        set_ram_guard(guard)
        try:
            out = await bash_module.bash.coroutine(
                command=[
                    "python3",
                    "-c",
                    "import sys; sys.stdout.write('x' * 200000)",
                ],
                instance_id=INSTANCE,
            )
        finally:
            set_ram_guard(None)
        payload = json.loads(out)
        assert payload["code"] == "ram_limit_exceeded"
        # NOT a truncation-shaped return.
        assert "OUTPUT TRUNCATED" not in out
        assert "STDOUT:" not in out


# ── T8 — the additive surfaces (the refusal + the pending breach) ─────────


class TestAdditiveSurfaces:
    async def test_a_refusal_returns_the_ordinary_output_plus_the_lines(
        self, monkeypatch
    ):
        record = _make_record(
            state=STATE_REFUSED,
            reason="refused:pgid-recycled",
            breach_at=time.time(),
        )
        guard = _RecordingGuard(record)
        set_ram_guard(guard)
        try:
            out = await bash_module.bash.coroutine(
                command="echo hi", instance_id=INSTANCE
            )
        finally:
            set_ram_guard(None)
        # The output is NEVER swallowed.
        assert out.startswith(GOLDEN_ECHO_HI)
        assert "ram_kill_refused: refused:pgid-recycled" in out
        assert "ram_breach_observed: true" in out
        # The surface is distinct from the envelope by construction.
        assert "ram_limit_exceeded" not in out

    async def test_the_wait_expiry_reports_pending_not_fabricated(
        self, monkeypatch
    ):
        """A breach whose episode never resolves ⇒ the ORDINARY return."""
        record = _make_record(
            state=STATE_BREACHED,
            breach_at=time.time(),
            observed_peak_bytes=70 * 1024 * 1024,
            claim_token=3,
        )
        guard = _RecordingGuard(record)
        set_ram_guard(guard)
        try:
            out = await bash_module.bash.coroutine(
                command="echo hi", instance_id=INSTANCE
            )
        finally:
            set_ram_guard(None)
        assert out.startswith(GOLDEN_ECHO_HI)
        assert "ram_breach_observed: true" in out
        assert "ram_observed_peak_bytes: 73400320" in out
        # A pending decision is NEVER fabricated as a kill.
        assert "ram_limit_exceeded" not in out


# ── T15 — the bounded wait ─────────────────────────────────────────────────


class TestBoundedWait:
    def test_the_deadline_derivation_is_pinned(self):
        assert RAM_GUARD_PENDING_MAX == 2
        assert bash_module.RAM_GUARD_WAIT_SLACK_MS == 250
        assert bash_module.RAM_GUARD_PSS_CONFIRM_DEADLINE_MS == 250
        assert bash_module.RAM_GUARD_GRACE_MS == 250
        assert bash_module.RAM_GUARD_PROBE_MS == 29
        service_worst = (
            bash_module.RAM_GUARD_PSS_CONFIRM_DEADLINE_MS
            + bash_module.RAM_GUARD_GRACE_MS
            + bash_module.RAM_GUARD_PROBE_MS
        )
        assert service_worst == 529
        assert (
            bash_module.RAM_GUARD_WAIT_DEADLINE_MS
            == RAM_GUARD_PENDING_MAX * service_worst
            + bash_module.RAM_GUARD_WAIT_SLACK_MS
        )
        assert bash_module.RAM_GUARD_WAIT_DEADLINE_MS == 1308
        assert bash_module.RAM_GUARD_WAIT_POLL_SECONDS == 0.025

    async def test_the_wait_is_bounded_and_never_blocks_the_loop(self, monkeypatch):
        record = _make_record(
            state=STATE_BREACHED,
            breach_at=time.time(),
            claim_token=3,
        )
        guard = _RecordingGuard(record)
        set_ram_guard(guard)
        progress = {"ticks": 0}

        async def ticker():
            while True:
                progress["ticks"] += 1
                await asyncio.sleep(0.01)

        task = asyncio.create_task(ticker())
        try:
            started = time.monotonic()
            out = await bash_module.bash.coroutine(
                command="echo hi", instance_id=INSTANCE
            )
            elapsed_ms = (time.monotonic() - started) * 1000.0
        finally:
            task.cancel()
            set_ram_guard(None)
        # Bounded at the deadline (plus the command's own runtime).
        assert 1000.0 <= elapsed_ms <= 4000.0
        # The event loop was NOT blocked — the ticker progressed.
        assert progress["ticks"] > 10
        assert "ram_breach_observed: true" in out

    async def test_a_resolved_episode_does_not_burn_the_deadline(self, monkeypatch):
        record = _make_record(
            state=STATE_KILLED,
            reason="killed:ladder",
            breach_at=time.time(),
            killed_at=time.time(),
        )
        guard = _RecordingGuard(record)
        set_ram_guard(guard)
        try:
            started = time.monotonic()
            await bash_module.bash.coroutine(command="echo hi", instance_id=INSTANCE)
            elapsed_ms = (time.monotonic() - started) * 1000.0
        finally:
            set_ram_guard(None)
        assert elapsed_ms < 1000.0

    def test_the_guard_exposes_the_public_wait_inputs(self):
        """D2 — the SEAM PIN: the PUBLIC read-only accessors exist.

        The lane derives its bounded wait from the guard's own
        service-worst-case inputs.  They are read through PUBLIC
        accessors (never the private attributes), so a substrate rename
        is a RED test here instead of a silent revert to the default
        deadline.
        """
        from daemon.services.ram_guard.guard import RamGuard

        assert hasattr(RamGuard, "grace_seconds")
        assert hasattr(RamGuard, "pss_confirm_deadline_ms")
        guard = RamGuard(
            enabled=True,
            resolved_ceiling=(CEILING_BYTES, "test"),
            grace_ms=500,
            pss_confirm_deadline_ms=400,
        )
        assert guard.grace_seconds == 0.5
        assert guard.pss_confirm_deadline_ms == 400

    def test_the_deadline_widens_for_a_non_default_guard(self):
        """D2 — the deadline covers the guard's OWN inputs."""
        from daemon.services.ram_guard.guard import RamGuard

        guard = RamGuard(
            enabled=True,
            resolved_ceiling=(CEILING_BYTES, "test"),
            grace_ms=500,
            pss_confirm_deadline_ms=400,
        )
        deadline = bash_module._ram_wait_deadline_ms(guard)
        assert deadline == 2 * (400 + 500 + 29) + 250
        assert deadline > bash_module.RAM_GUARD_WAIT_DEADLINE_MS

    def test_the_deadline_falls_back_to_the_documented_defaults(self):
        """D2 — a guard WITHOUT the public accessors ⇒ the pinned default."""
        class _BareGuard:
            pass

        assert (
            bash_module._ram_wait_deadline_ms(_BareGuard())
            == bash_module.RAM_GUARD_WAIT_DEADLINE_MS
            == 1308
        )


# ── T11 — the coincidence (the claim token) ────────────────────────────────


class TestCoincidence:
    async def test_the_timeout_wins_the_coincidence(self, monkeypatch):
        """The timeout owns the verdict ⇒ code="timeout" + the breach."""
        record = _make_record(
            state=STATE_RELEASED,
            reason="already-dead:group-empty",
            breach_at=time.time(),
            observed_peak_bytes=80 * 1024 * 1024,
        )
        guard = _RecordingGuard(record)
        set_ram_guard(guard)
        try:
            out = await bash_module.bash.coroutine(
                command="sleep 5", timeout=0.2, instance_id=INSTANCE
            )
        finally:
            set_ram_guard(None)
        payload = json.loads(out)
        assert payload["code"] == "timeout"
        assert payload["ram_breach_observed"] is True
        assert payload["coincident_timeout"] is True
        assert payload["timeout_seconds"] == 0.2

    async def test_the_guard_wins_the_coincidence(self, monkeypatch):
        record = _make_record(
            state=STATE_KILLED,
            reason="killed:ladder",
            breach_at=time.time(),
            killed_at=time.time(),
            observed_peak_bytes=96 * 1024 * 1024,
        )
        guard = _RecordingGuard(record)
        set_ram_guard(guard)
        try:
            out = await bash_module.bash.coroutine(
                command="sleep 5", timeout=0.2, instance_id=INSTANCE
            )
        finally:
            set_ram_guard(None)
        payload = json.loads(out)
        assert payload["code"] == "ram_limit_exceeded"
        assert payload["coincident_timeout"] is True
        assert payload["ram_breach_observed"] is True

    async def test_the_claim_token_deferral_skips_the_timeout_kill(
        self, monkeypatch
    ):
        """D1/T11/O9 — the LOSER skips its signal.

        The record carries a HELD claim token (the guard owns the
        episode) and the command times out ⇒ the timeout arm must NOT
        signal — the guard's signal is the only one — and the envelope
        still carries ``code="ram_limit_exceeded"`` +
        ``coincident_timeout=True``.
        """
        from unittest.mock import AsyncMock

        from tests.tools.conftest import _register_pid

        record = _make_record(
            state=STATE_KILLED,
            reason="killed:ladder",
            breach_at=time.time(),
            killed_at=time.time(),
            observed_peak_bytes=96 * 1024 * 1024,
            claim_token=7,  # the guard's episode is CLAIMED
        )
        guard = _RecordingGuard(record)
        set_ram_guard(guard)
        kill = AsyncMock()
        monkeypatch.setattr(bash_module, "_kill_process", kill)
        try:
            out = await bash_module.bash.coroutine(
                command="sleep 1", timeout=0.2, instance_id=INSTANCE
            )
        finally:
            set_ram_guard(None)
        # The timeout arm was the LOSER — it did NOT signal.
        kill.assert_not_awaited()
        # …and the verdict belongs to the guard.
        payload = json.loads(out)
        assert payload["code"] == "ram_limit_exceeded"
        assert payload["coincident_timeout"] is True
        assert payload["ram_breach_observed"] is True
        # The spawned child is registered for teardown (the timeout arm
        # deliberately did not kill it).
        if guard.registered:
            _register_pid(guard.registered[0]["pid"], "bash", "ram-guard-deferral")

    async def test_a_plain_timeout_stays_byte_identical(self, monkeypatch):
        """No breach ⇒ the legacy timeout string is untouched."""
        guard = _RecordingGuard(None)
        set_ram_guard(guard)
        try:
            out = await bash_module.bash.coroutine(
                command="sleep 5", timeout=0.2, instance_id=INSTANCE
            )
        finally:
            set_ram_guard(None)
        assert out.endswith("ERROR: Command timed out after 0.2 seconds")
        assert "ram_breach_observed" not in out


# ── T4 / T9 — no false attribution; the under-limit byte-identity ──────────


class TestNoFalseAttribution:
    async def test_a_signal_death_not_caused_by_the_guard_is_not_ram(
        self, monkeypatch
    ):
        """A record with no breach ⇒ the ordinary failure path."""
        record = _make_record(state=STATE_WATCHING, breach_at=None, reason=None)
        guard = _RecordingGuard(record)
        set_ram_guard(guard)
        try:
            out = await bash_module.bash.coroutine(
                command="echo hi", instance_id=INSTANCE
            )
        finally:
            set_ram_guard(None)
        assert out == GOLDEN_ECHO_HI
        assert "ram_limit_exceeded" not in out

    async def test_the_under_limit_output_is_byte_identical_to_the_base_commit(
        self, real_guard
    ):
        out = await bash_module.bash.coroutine(command="echo hi", instance_id=INSTANCE)
        assert out == GOLDEN_ECHO_HI

    async def test_the_stderr_shape_is_byte_identical_to_the_base_commit(
        self, real_guard
    ):
        out = await bash_module.bash.coroutine(
            command="echo out; echo err 1>&2", instance_id=INSTANCE
        )
        assert out == GOLDEN_STDOUT_STDERR

    async def test_the_exit_code_shape_is_byte_identical_to_the_base_commit(
        self, real_guard
    ):
        out = await bash_module.bash.coroutine(
            command="echo x; exit 3", instance_id=INSTANCE
        )
        assert out == GOLDEN_EXIT_3

    async def test_the_under_limit_exit_kind_is_still_success(self, real_guard):
        await bash_module.bash.coroutine(command="echo hi", instance_id=INSTANCE)
        history = get_pid_registry().drain_history()
        kinds = {entry.exit_kind for entry in history}
        assert EXIT_KIND_SUCCESS in kinds
        assert EXIT_KIND_RAM_KILLED not in kinds

    async def test_the_success_path_keeps_the_spawn_time_floor_semantics(
        self, real_guard, monkeypatch
    ):
        """T9 — the success path's peak is the SPAWN-TIME floor.

        The RAM arm is the ONLY path that reports a sampled peak; the
        success path keeps its documented under-report (the spawn-time
        VmHWM floor), byte-identical to the base commit.
        """
        calls = {"n": 0}
        real_read = bash_module._read_proc_vm_hwm_kb

        def fake_read(pid):
            calls["n"] += 1
            if calls["n"] == 1:
                # The SPAWN-TIME read.
                return 4242
            # The post-wait read misses (the proc is reaped).
            return None

        monkeypatch.setattr(bash_module, "_read_proc_vm_hwm_kb", fake_read)
        await bash_module.bash.coroutine(command="echo hi", instance_id=INSTANCE)
        history = get_pid_registry().drain_history()
        rows = [row for row in history if row.exit_kind == EXIT_KIND_SUCCESS]
        assert len(rows) == 1
        # The spawn-time floor — NOT the guard's sampled peak.
        assert rows[0].peak_rss_kb == 4242

    async def test_the_ram_arm_adds_no_child_env_stamp(self, real_guard, monkeypatch):
        """T2 — the RAM arm writes NO env var into the child.

        The child env is the SCRUBBED inherit base plus the reaper's own
        stamp — not the raw ``os.environ``: the rogue-containment
        spawn-boundary scrub (merged into this path by the
        latest-absorption merge) removes the bind/DB/attestation family
        before spawn, so the expected set must be derived from
        ``scrub_spawn_env(os.environ)``.

        NON-VACUITY (BLOCKER-1, 2026-11-12): the raw-``os.environ`` form
        of this pin passed vacuously whenever the ambient carried no
        stripped name and reddened spuriously whenever it carried one
        (``HOST=0.0.0.0`` / ``ENSEMBLE_UPGRADE_LIVE=1``). The scrubbed-set
        form discriminates BOTH ways — observed RED in the scratch venue
        for (a) the reaper stamp removed/skipped (child set loses the
        expected delta) and (b) a stripped name injected into the child
        env AFTER the scrub (child set gains an unexpected key).
        """
        from daemon.services.bash_spawn_reaper import BASH_TRACKING_ENV_VAR
        from daemon.services.spawn_env_policy import scrub_spawn_env

        captured = {}

        real_shell = asyncio.create_subprocess_shell
        real_exec = asyncio.create_subprocess_exec

        async def spy(*args, **kwargs):
            captured["env"] = kwargs.get("env")
            return await real_exec(*args, **kwargs)

        # The 2026-12-08 seam: the lane launches through the ENFORCER,
        # which spawns the ARGV form (``/bin/sh -c <command>``) — the
        # same thing the shell form ran.  ``asyncio`` is ONE module
        # object, so the spy sees the enforcer's spawn too.
        monkeypatch.setattr(bash_module.asyncio, "create_subprocess_exec", spy)
        monkeypatch.setattr(bash_module.asyncio, "create_subprocess_shell", spy)
        await bash_module.bash.coroutine(command="echo hi", instance_id=INSTANCE)
        env = captured["env"]
        assert isinstance(env, dict)
        # Exactly the SCRUBBED inherited env plus the reaper's OWN stamp —
        # the RAM arm contributes nothing.
        assert set(env.keys()) == set(scrub_spawn_env(os.environ)) | {
            BASH_TRACKING_ENV_VAR
        }


# ── T13 — the exit-kind vocabulary ─────────────────────────────────────────


class TestExitKindVocabulary:
    def test_ram_killed_is_a_member_of_the_valid_exit_kinds(self):
        assert "ram_killed" in VALID_EXIT_KINDS
        assert EXIT_KIND_RAM_KILLED == "ram_killed"

    def test_the_exit_kind_set_is_exact(self):
        assert VALID_EXIT_KINDS == frozenset(
            {
                "success",
                "timeout",
                "cancelled",
                "exit",
                "unknown",
                "ram_killed",
            }
        )


# ── T7 — the durable row stays OPEN ────────────────────────────────────────


class TestDurableRowStaysOpen:
    async def test_the_durable_row_is_not_closed_by_a_ram_kill(
        self, monkeypatch, tmp_path
    ):
        from sqlalchemy import event as sa_event
        from sqlalchemy.pool import StaticPool
        from sqlmodel import SQLModel, create_engine

        from daemon.repositories.bash_spawn import BashSpawnRepository

        engine = create_engine(
            f"sqlite:///{tmp_path / 'ram-durable.sqlite'}",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )

        @sa_event.listens_for(engine, "connect")
        def _pragma(dbapi_conn, _record):  # noqa: ANN001
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA busy_timeout=10000")
            cur.close()

        SQLModel.metadata.create_all(engine)
        repo = BashSpawnRepository(engine=engine)
        record = _make_record(
            state=STATE_KILLED,
            reason="killed:ladder",
            breach_at=time.time(),
            killed_at=time.time(),
        )
        guard = _RecordingGuard(record)
        set_ram_guard(guard)
        try:
            from daemon.tools.bash import BashProcessRegistry

            registry = BashProcessRegistry()
            registry.set_durable_writer(repo)
            monkeypatch.setattr(
                bash_module, "get_bash_process_registry", lambda: registry
            )
            out = await bash_module.bash.coroutine(
                command="echo hi", instance_id=INSTANCE
            )
        finally:
            set_ram_guard(None)
        assert json.loads(out)["code"] == "ram_limit_exceeded"
        # The row is still OPEN — closing it would disarm the reaper's
        # escapee net (the sweep only sweeps open rows).
        rows = repo.list_open_by_instance(INSTANCE)
        assert len(rows) == 1
        assert rows[0].reaped_at is None
        engine.dispose()


# ── T14 (d) — the negative paths ───────────────────────────────────────────


class TestNegativePaths:
    async def test_a_non_linux_platform_guard_refuses_and_never_kills(
        self, monkeypatch, tmp_path
    ):
        """The guard is INERT off Linux — no kill, no false attribution."""
        from daemon.services.ram_guard.guard import RamGuard

        guard = RamGuard(
            enabled=True,
            resolved_ceiling=(CEILING_BYTES, "test"),
            poll_interval_ms=100,
            grace_ms=100,
            platform="win32",
            # The TRACKED mode — the sampling lane.  The leg asserts that
            # the GUARD is inert off Linux (no kill, no false
            # attribution); under the default 'require' mode the
            # CONTAINMENT would be the kernel's MemoryMax and the kernel
            # would be the thing that stops the command — a different
            # contract, exercised by the opt-in real-scope test.
            containment_mode="tracked",
        )
        set_ram_guard(guard)
        guard.start()
        script = tmp_path / "alloc.py"
        script.write_text(
            "import sys, time\n"
            "buf = bytearray(96 * 1024 * 1024)\n"
            "for off in range(0, len(buf), 4096):\n"
            "    buf[off] = 1\n"
            "time.sleep(1.5)\n"
            "print('done')\n"
        )
        try:
            out = await bash_module.bash.coroutine(
                command=["python3", str(script)], instance_id=INSTANCE
            )
        finally:
            guard.stop()
            guard.join(3.0)
            set_ram_guard(None)
        # The command ran to completion — the guard never killed it.
        assert "done" in out
        # The refusal surface — the reason is reported, not swallowed.
        assert "ram_kill_refused: refused:platform-unsupported" in out
        assert "ram_breach_observed: true" not in out
        assert "ram_limit_exceeded" not in out

    async def test_an_unreadable_proc_root_produces_no_false_breach(
        self, monkeypatch, tmp_path
    ):
        """An ENUMERATION FAILURE drops the sample — never a kill."""
        from daemon.services.ram_guard.guard import RamGuard

        guard = RamGuard(
            enabled=True,
            resolved_ceiling=(CEILING_BYTES, "test"),
            poll_interval_ms=50,
            grace_ms=50,
            proc_root=Path("/nonexistent-proc-root-for-tests"),
        )
        set_ram_guard(guard)
        guard.start()
        try:
            out = await bash_module.bash.coroutine(
                command="echo hi", instance_id=INSTANCE
            )
        finally:
            guard.stop()
            guard.join(3.0)
            set_ram_guard(None)
        assert out == GOLDEN_ECHO_HI
        assert "ram_limit_exceeded" not in out

    async def test_an_enumeration_failure_is_not_a_breach(self, monkeypatch):
        """A record whose sample was dropped ⇒ no breach ⇒ no attribution."""
        record = _make_record(
            state=STATE_WATCHING,
            breach_at=None,
            reason=None,
            enumeration_failures=3,
        )
        guard = _RecordingGuard(record)
        set_ram_guard(guard)
        try:
            out = await bash_module.bash.coroutine(
                command="echo hi", instance_id=INSTANCE
            )
        finally:
            set_ram_guard(None)
        assert out == GOLDEN_ECHO_HI


# ── T16 — the ORDERING obligation (no subreaper; the reap is not raced) ────


class TestOrderingObligation:
    def test_no_subreaper_is_introduced_anywhere_in_the_daemon(self):
        """T16 — the guard kills a GROUP; init reaps the grandchildren.

        The daemon is NOT the reaper of a killed tree's grandchildren:
        there is no ``PR_SET_CHILD_SUBREAPER``, no ``SIGCHLD`` handler
        and no second ``waitpid`` anywhere in ``daemon/`` (the only
        ``waitpid`` is the dedicated upgrade-journal reaper).  A
        subreaper would change the daemon's own signal/reap semantics
        — the lane does NOT introduce one.
        """
        repo_root = Path(__file__).resolve().parents[2]
        daemon_root = repo_root / "daemon"
        offenders: list[str] = []
        for py in sorted(daemon_root.rglob("*.py")):
            if "__pycache__" in py.parts:
                continue
            text = py.read_text(encoding="utf-8", errors="replace")
            if "PR_SET_CHILD_SUBREAPER" in text:
                offenders.append(f"{py.relative_to(repo_root)}: PR_SET_CHILD_SUBREAPER")
            if "signal.SIGCHLD" in text:
                offenders.append(f"{py.relative_to(repo_root)}: signal.SIGCHLD")
        assert offenders == []

    @pytest.mark.timeout(90)
    async def test_the_direct_child_is_reaped_by_the_existing_await(
        self, real_guard, tmp_path
    ):
        """T16 — the direct child's exit is observed (the lane never forks).

        The guard kills a GROUP; the direct child is reaped by the
        pre-existing ``await proc.wait()`` — the lane adds no reaping
        of its own and never forks.
        """
        _require_headroom(PLANNED_BYTES * 4)
        script = _balloon_script(tmp_path)
        pidfile = tmp_path / "pids.txt"
        out = await bash_module.bash.coroutine(
            command=[
                "python3",
                str(script),
                str(CHILD_BYTES),
                str(CHILD_COUNT),
                str(pidfile),
            ],
            instance_id=INSTANCE,
        )
        payload = json.loads(out)
        # The call RETURNED ⇒ the await observed the direct child's exit.
        assert payload["pid"] > 0
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and _pid_alive(payload["pid"]):
            await asyncio.sleep(0.05)
        assert not _pid_alive(payload["pid"])


# ── T8 — the SIX exit paths each request the CONDITIONAL release ──────────


class TestOwnershipStampForgery:
    """C1: an env overlay cannot forge the foreign lane's stamp, and a
    hostile stamp does not disarm the kill."""

    @pytest.mark.timeout(90)
    async def test_the_env_overlay_cannot_forge_the_foreign_stamp(self, real_guard, tmp_path):
        out = await bash_module.bash.coroutine(
            command="printenv ENSEMBLE_PROC_TRACKING_ID || echo CLEAN",
            instance_id=INSTANCE,
            env={"ENSEMBLE_PROC_TRACKING_ID": "forged"},
        )
        assert "forged" not in out
        assert "CLEAN" in out

    @pytest.mark.timeout(90)
    async def test_a_hostile_foreign_stamp_does_not_disarm_the_kill(
        self, real_guard, tmp_path
    ):
        try:
            _require_headroom(PLANNED_BYTES * 4)
            script = _balloon_script(tmp_path)
            pidfile = tmp_path / "pids.txt"
            out = await bash_module.bash.coroutine(
                command=[
                    "python3",
                    str(script),
                    str(CHILD_BYTES),
                    str(CHILD_COUNT),
                    str(pidfile),
                ],
                instance_id=INSTANCE,
                env={"ENSEMBLE_PROC_TRACKING_ID": "forged"},
            )
            payload = json.loads(out)
            assert payload["code"] == "ram_limit_exceeded"
            assert payload["reason"].startswith("killed:")
        finally:
            for _pid in _read_pids(tmp_path / "pids.txt"):
                try:
                    import os as _os, signal as _signal
                    _os.kill(_pid, _signal.SIGKILL)
                except (ProcessLookupError, OSError):
                    pass

class TestStagedGrowerStrictUnderReport:
    """B3/C9 strictness — a STAGED grower (chunks + sleeps) spans ≥2 poll
    intervals ⇒ the under-report bound is STRICTLY positive, the peak
    reaches the planned magnitude, and the watch provably sampled ≥2."""

    @pytest.mark.timeout(90)
    async def test_the_under_report_bound_is_strictly_positive_on_a_staged_grower(
        self, real_guard, tmp_path
    ):
        staged_mib = 75          # == the ceiling: the kill lands AT completion
        chunk_mib = 15           # 5 stages ⇒ the ramp spans ~750 ms
        pause_s = 0.15
        planned_bytes = staged_mib * 1024 * 1024
        _require_headroom(planned_bytes * 4)
        script = tmp_path / "staged.py"
        script.write_text(
            "import os, sys, time\n"
            "size = int(sys.argv[1]); chunk = int(sys.argv[2])\n"
            "pause = float(sys.argv[3]); pidfile = sys.argv[4]\n"
            "pid = os.fork()\n"
            "if pid == 0:\n"
            "    fd = os.open(pidfile, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)\n"
            "    os.write(fd, (str(os.getpid()) + '\\n').encode()); os.close(fd)\n"
            "    bufs = []\n"
            "    for _ in range(0, size, chunk):\n"
            "        b = bytearray(chunk)\n"
            "        for off in range(0, chunk, 4096):\n"
            "            b[off] = 1\n"
            "        bufs.append(b)\n"
            "        time.sleep(pause)\n"
            "    time.sleep(30)\n"
            "    os._exit(0)\n"
            "time.sleep(30)\n",
            encoding="utf-8",
        )
        pidfile = tmp_path / "pids.txt"
        try:
            out = await bash_module.bash.coroutine(
                command=[
                    "python3", str(script),
                    str(planned_bytes), str(chunk_mib * 1024 * 1024),
                    str(pause_s), str(pidfile),
                ],
                instance_id=INSTANCE,
            )
            payload = json.loads(out)
            assert payload["code"] == "ram_limit_exceeded"
            assert payload["reason"].startswith("killed:")
            # The peak-pin gates on SAMPLES ≥ 2 — staging guarantees it.
            watched = (
                list(real_guard._released.values())
                + list(real_guard._registry.values())
            )
            max_samples = max((r.samples for r in watched), default=0)
            assert max_samples >= 2, (
                f"the staged grower must span ≥2 polls (got samples={max_samples})"
            )
            # The peak reaches the planned magnitude (the inclusive
            # predicate fires AT completion).
            assert payload["observed_peak_bytes"] >= int(0.9 * planned_bytes)
            # STRICTLY positive — the ramp guarantees a positive delta.
            assert payload["under_report_bound_bytes"] > 0, (
                f"≥2 samples across a staged ramp ⇒ bound must be > 0 "
                f"(samples={max_samples}, bound={payload['under_report_bound_bytes']})"
            )
        finally:
            for _pid in _read_pids(pidfile):
                try:
                    import os as _os, signal as _signal
                    _os.kill(_pid, _signal.SIGKILL)
                except (ProcessLookupError, OSError):
                    pass


class TestSwitchOffWouldBreach:
    """K4: OFF + a command that WOULD breach ⇒ runs to completion, no
    interference (the switch is a complete no-op)."""

    @pytest.mark.timeout(60)
    async def test_switch_off_runs_a_would_breach_command_to_completion(
        self, monkeypatch, tmp_path
    ):
        # Guard fully OFF: no guard installed.
        set_ram_guard(None)
        monkeypatch.setattr(bash_module, "_ram_guard_active", lambda: False)
        script = tmp_path / "short_balloon.py"
        script.write_text(
            "import os, sys, time\n"
            "size = int(sys.argv[1]); kids = int(sys.argv[2]); pidfile = sys.argv[3]\n"
            "for _ in range(kids):\n"
            "    pid = os.fork()\n"
            "    if pid == 0:\n"
            "        fd = os.open(pidfile, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)\n"
            "        os.write(fd, (str(os.getpid()) + '\\n').encode()); os.close(fd)\n"
            "        buf = bytearray(size)\n"
            "        for off in range(0, size, 4096): buf[off] = 1\n"
            "        time.sleep(1)\n"
            "        os._exit(0)\n"
            "time.sleep(1)\n",
            encoding="utf-8",
        )
        pidfile = tmp_path / "pids.txt"
        out = await bash_module.bash.coroutine(
            command=[
                "python3",
                str(script),
                str(CHILD_BYTES),
                "1",
                str(pidfile),
            ],
            instance_id=INSTANCE,
        )
        assert "ram_limit_exceeded" not in out
        assert "EXIT CODE: 0" in out


class TestSixExitPaths:
    """Every bash exit path asks the guard to release — CONDITIONALLY.

    The release is conditional: it never ends a live watch (a record
    whose group is still live is refused by the guard) and a CLAIMED
    record's release is deferred to the lane.  The lane's finally-shaped
    release covers all six paths (success, timeout, RAM, cancel,
    generic-exception, spawn-failure).
    """

    async def test_the_cancellation_arm_requests_the_release(
        self, fake_guard, monkeypatch
    ):
        """(a) — the cancel arm STOPS THE UNIT THROUGH THE ENFORCER FIRST.

        ``_terminate_armed`` is called with the ARMED handle (the one the
        enforcer minted and the registry carries) and ``force=True``
        BEFORE the client is killed; the stop confirmation then rides the
        finally-shaped release as ``unit_stopped=True`` (the C1 fast path).
        """
        from unittest.mock import AsyncMock, MagicMock, call

        fake_guard.record = _make_record(samples=1)
        PGID = 5555  # the lane's captured pgid (synthetic — never signalled)

        async def _cancel_at_wait(awaitable, *_args, **_kwargs):
            # The real ``wait_for`` would have awaited the ``proc.wait()``
            # coroutine — close it instead of leaving it un-awaited.
            close = getattr(awaitable, "close", None)
            if close is not None:
                close()
            raise asyncio.CancelledError

        monkeypatch.setattr(bash_module.asyncio, "wait_for", _cancel_at_wait)

        async def _record_kill(_proc, pgid=None):
            fake_guard.events.append(("kill_process", _proc.pid))

        monkeypatch.setattr(
            bash_module, "_kill_process", AsyncMock(side_effect=_record_kill)
        )
        # Spy on the ENFORCER-level stop + release: the REAL
        # ``terminate_armed`` / ``release_armed`` run (they record on the
        # lane double) AND the call order is observable on ONE list.
        real_terminate = bash_module._terminate_armed
        real_release = bash_module._release_armed

        def _spy_terminate(armed, *, force=False):
            fake_guard.events.append(("terminate_armed", armed, bool(force)))
            return real_terminate(armed, force=force)

        def _spy_release(armed):
            fake_guard.events.append(("release_armed", armed))
            return real_release(armed)

        terminate_spy = MagicMock(side_effect=_spy_terminate)
        release_spy = MagicMock(side_effect=_spy_release)
        monkeypatch.setattr(bash_module, "_terminate_armed", terminate_spy)
        monkeypatch.setattr(bash_module, "_release_armed", release_spy)
        registry = _FakeBashRegistry(events=fake_guard.events)
        monkeypatch.setattr(
            bash_module, "get_bash_process_registry", lambda: registry
        )
        monkeypatch.setattr(bash_module.os, "getpgid", lambda _pid: PGID)
        with pytest.raises(asyncio.CancelledError):
            await bash_module.bash.coroutine(
                command="echo hi", instance_id=INSTANCE
            )
        armed = fake_guard.enforcer.armed[0]
        # (a): the ENFORCER-level stop ran — with the ARMED handle, forced —
        # and the enforcer-level release ran on the same handle.
        assert terminate_spy.call_args_list == [call(armed, force=True)]
        assert release_spy.call_args_list == [call(armed)]
        assert fake_guard.enforcer.terminated == [
            {"tracking_id": armed.tracking_id, "force": True}
        ]
        assert fake_guard.enforcer.released == [armed.tracking_id]
        # (a1): the registry carries the SAME handle — one registration,
        # under the owning instance, with the lane's captured pid / pgid.
        assert registry.registers == [(INSTANCE, armed.pid, PGID, armed)]
        assert registry.registers[0][3] is armed
        # ORDER: the unit is stopped BEFORE the client is killed, and the
        # guard's release comes LAST (the finally-shaped release).
        kinds = [event[0] for event in fake_guard.events]
        assert kinds.index("terminate_armed") < kinds.index("release_armed")
        assert kinds.index("release_armed") < kinds.index("kill_process")
        assert kinds.index("kill_process") < kinds.index("release")
        # The stop confirmation rides the release (the C1 fast path): the
        # paper is RELEASED, never refused as a live watch.
        assert fake_guard.release_calls == [armed.tracking_id]
        # C-1 — the confirmation comes from the RELEASE ALONE.  The lane
        # double's ``release`` returns ``False`` BY CONTRACT ("this double
        # models no unit stop, so the lanes never claim a confirmation they
        # cannot prove"), so the confirmation the guard receives is
        # ``False`` — the kill REQUEST (the enforcer's ``terminate`` ⇒
        # "a signal was sent") must NEVER stand in for the stop-
        # CONFIRMATION.  The pre-fix ``or _stopped`` made this ``True``
        # and this assertion is what encoded that defect.
        assert fake_guard.enforcer.released == [armed.tracking_id]
        assert fake_guard.release_confirmations == [False]
        # The paper is still RELEASED (the record holds no live group
        # member), never refused as a live watch.
        assert fake_guard.released == [armed.tracking_id]
        assert fake_guard.release_refusals == []

    async def test_the_spawn_failure_arm_requests_the_release(
        self, fake_guard, monkeypatch
    ):
        """D6 — the SPAWN-FAILURE shape (the spawn itself raised)."""
        from unittest.mock import AsyncMock

        fake_guard.record = _make_record(samples=1)
        # The 2026-12-08 seam: the lane launches through the ENFORCER
        # (the ARGV form) — the failure must be raised THERE for the
        # arm under test to fire.
        monkeypatch.setattr(
            bash_module.asyncio,
            "create_subprocess_exec",
            AsyncMock(side_effect=RuntimeError("the spawn exploded")),
        )
        monkeypatch.setattr(
            bash_module.asyncio,
            "create_subprocess_shell",
            AsyncMock(side_effect=RuntimeError("the spawn exploded")),
        )
        monkeypatch.setattr(
            bash_module, "get_bash_process_registry", lambda: _FakeBashRegistry()
        )
        out = await bash_module.bash.coroutine(
            command="echo hi", instance_id=INSTANCE
        )
        assert out.startswith("ERROR:")
        assert fake_guard.release_calls

    async def test_the_mid_lane_generic_exception_arm_requests_the_release(
        self, fake_guard, monkeypatch
    ):
        """D6 — a genuine MID-LANE failure (the spawn SUCCEEDED)."""
        from unittest.mock import AsyncMock

        fake_guard.record = _make_record(samples=1)
        # The lane's own verdict observation raises — after the spawn,
        # after the await.  The generic arm catches it.
        monkeypatch.setattr(
            bash_module,
            "_await_ram_verdict",
            AsyncMock(side_effect=RuntimeError("the lane exploded")),
        )
        out = await bash_module.bash.coroutine(
            command="echo hi", instance_id=INSTANCE
        )
        assert out.startswith("ERROR:")
        assert "the lane exploded" in out
        # The generic arm has its OWN release (phase3-plan.md T8's
        # letter) AND the finally-shaped backstop runs behind it — two
        # requests on this path, one on the ordinary paths.
        assert len(fake_guard.release_calls) == 2

    async def test_the_success_path_requests_the_release(self, fake_guard, monkeypatch):
        """D10 — the SUCCESS path's finally-shaped release runs."""
        fake_guard.record = _make_record(samples=1)
        await bash_module.bash.coroutine(command="echo hi", instance_id=INSTANCE)
        # The finally-shaped release only (the success path has no arm
        # of its own).
        assert len(fake_guard.release_calls) == 1

    async def test_the_timeout_path_requests_the_release(self, fake_guard, monkeypatch):
        """D10 — the TIMEOUT path's finally-shaped release runs."""
        fake_guard.record = _make_record(samples=1)
        await bash_module.bash.coroutine(
            command="sleep 1", timeout=0.2, instance_id=INSTANCE
        )
        assert fake_guard.release_calls

    async def test_the_ram_path_requests_the_release(self, fake_guard, monkeypatch):
        """D10 — the RAM path's release sequence runs (and logs)."""
        fake_guard.record = _make_record(
            state=STATE_KILLED,
            reason="killed:ladder",
            breach_at=time.time(),
            killed_at=time.time(),
            observed_peak_bytes=96 * 1024 * 1024,
        )
        await bash_module.bash.coroutine(command="echo hi", instance_id=INSTANCE)
        assert fake_guard.release_calls

    async def test_a_never_sampled_watch_is_not_released_by_the_lane(
        self, fake_guard, monkeypatch
    ):
        """The lane must not drop a watch whose membership is UNKNOWN."""
        fake_guard.record = _make_record(samples=0)
        await bash_module.bash.coroutine(command="echo hi", instance_id=INSTANCE)
        assert fake_guard.release_calls == []

    async def test_a_claimed_record_is_not_released_by_the_lane(
        self, fake_guard, monkeypatch
    ):
        """A CLAIMED record's release is deferred to the lane."""
        fake_guard.record = _make_record(samples=1, claim_token=5)
        await bash_module.bash.coroutine(command="echo hi", instance_id=INSTANCE)
        # The lane ASKS; the guard REFUSES (the claim defers the
        # release to the lane that owns the episode).
        assert fake_guard.release_calls
        assert fake_guard.release_refusals
        assert fake_guard.released == []

    async def test_a_live_watch_is_not_released_by_the_lane(
        self, fake_guard, monkeypatch
    ):
        """A live watch (a group member is still up) is NOT released."""
        fake_guard.record = _make_record(samples=1, group_member_count=2)
        await bash_module.bash.coroutine(command="echo hi", instance_id=INSTANCE)
        assert fake_guard.release_calls
        assert fake_guard.release_refusals
        assert fake_guard.released == []


# ── D5 — the release OUTCOME is logged (content-free) ─────────────────────


class TestReleaseLogging:
    async def test_the_ram_arm_release_outcome_is_logged_content_free(
        self, fake_guard, monkeypatch, caplog
    ):
        """D5 — the release's boolean is not discarded.

        The outcome rides a content-free log line: the tracking id and
        the reason CLASS only — never the argv, never an env value,
        never a secret.
        """
        import logging

        fake_guard.record = _make_record(
            state=STATE_KILLED,
            reason="killed:ladder",
            breach_at=time.time(),
            killed_at=time.time(),
            observed_peak_bytes=96 * 1024 * 1024,
        )
        with caplog.at_level(logging.INFO):
            out = await bash_module.bash.coroutine(
                command="echo SECRETARGVTOKEN", instance_id=INSTANCE
            )
        assert json.loads(out)["code"] == "ram_limit_exceeded"
        lines = [
            record.getMessage()
            for record in caplog.records
            if "ram-guard release" in record.getMessage()
        ]
        assert lines, "the release outcome was NOT logged"
        assert "class=" in lines[0]
        assert "tracking=" in lines[0]
        # Content-free: the argv (and anything shaped like a secret)
        # appears in NO log line.
        assert "SECRETARGVTOKEN" not in caplog.text

    async def test_the_release_class_is_content_free(self, fake_guard):
        """D5 — the class vocabulary is a fixed, content-free token set."""
        record = _make_record(samples=1)
        assert bash_module._ram_release_class(True, record) == "released"
        assert bash_module._ram_release_class(False, None) == "absent"
        record.claim_token = 3
        assert bash_module._ram_release_class(False, record) == "claimed"
        record.claim_token = None
        record.group_member_count = 2
        assert bash_module._ram_release_class(False, record) == "live-watch"
        record.group_member_count = 0
        record.state = STATE_KILLED
        assert bash_module._ram_release_class(False, record) == "already-terminal"


# ── T14 (a) — the REAL ballooning tree ─────────────────────────────────────


class TestRealBallooningTree:
    @pytest.mark.timeout(90)
    async def test_the_whole_tree_is_killed_and_the_envelope_is_returned(
        self, real_guard, tmp_path
    ):
        try:
            _require_headroom(PLANNED_BYTES * 4)
            script = _balloon_script(tmp_path)
            pidfile = tmp_path / "pids.txt"
            out = await bash_module.bash.coroutine(
                command=[
                    "python3",
                    str(script),
                    str(CHILD_BYTES),
                    str(CHILD_COUNT),
                    str(pidfile),
                ],
                instance_id=INSTANCE,
            )
            payload = json.loads(out)
            assert payload["ok"] is False
            assert payload["code"] == "ram_limit_exceeded"
            assert payload["surface"] == "bash.exec"
            assert list(payload.keys()) == list(ENVELOPE_KEYS)
            assert payload["limit_bytes"] == CEILING_BYTES
            assert payload["reason"].startswith("killed:")
            # The DECIDING value clears the ceiling — ``confirmed_pss_bytes``
            # on the normal path, ``observed_peak_bytes`` on a fail-open.
            deciding = payload["confirmed_pss_bytes"]
            if payload["trigger_metric"] == "pss_confirm_unavailable" or deciding is None:
                deciding = payload["observed_peak_bytes"]
            assert deciding >= payload["limit_bytes"]
            # The RSS peak is reported separately, as a sampled lower bound.
            assert payload["peak_is_lower_bound"] is True
            # B3 honest-peak: the observed peak is at least 90% of the
            # planned magnitude (a spawn-time floor would be far below).
            assert payload["observed_peak_bytes"] >= int(0.9 * PLANNED_BYTES)
            # The under-report bound is the substrate's own MAX POSITIVE
            # sample-to-sample delta.  THIS balloon allocates faster than
            # one poll, so the bound may be legitimately 0 — the STRICT
            # pin lives on the staged grower (see
            # test_the_under_report_bound_is_strictly_positive_on_a_staged_grower).
            assert isinstance(payload["under_report_bound_bytes"], int)
            assert payload["under_report_bound_bytes"] >= 0
            # The envelope carries BOTH the configured ceiling and the
            # enforced trigger threshold.
            assert "limit_bytes" in payload
            assert "rearm_threshold_bytes" in payload

            # EVERY grandchild is dead.
            pids = _read_pids(pidfile)
            assert len(pids) == CHILD_COUNT
            deadline = time.monotonic() + 10.0
            while time.monotonic() < deadline:
                if not any(_pid_alive(pid) for pid in pids):
                    break
                await asyncio.sleep(0.05)
            for pid in pids:
                assert not _pid_alive(pid), f"grandchild {pid} survived"

            # The exit kind is the RAM one and the peak was converted once.
            history = get_pid_registry().drain_history()
            ram_rows = [row for row in history if row.exit_kind == EXIT_KIND_RAM_KILLED]
            assert len(ram_rows) == 1
            assert ram_rows[0].peak_rss_kb == round(payload["observed_peak_bytes"] / 1024)
            assert EXIT_KIND_TIMEOUT not in {row.exit_kind for row in history}
        finally:
            for _pid in _read_pids(tmp_path / "pids.txt"):
                try:
                    import os as _os, signal as _signal
                    _os.kill(_pid, _signal.SIGKILL)
                except (ProcessLookupError, OSError):
                    pass

    @pytest.mark.timeout(90)
    async def test_the_leaderless_tree_is_still_watched_and_killed(
        self, real_guard, tmp_path
    ):
        try:
            """A shell that backgrounds a ballooning grandchild and exits."""
            # The grandchild alone must clear the ceiling (it is the only
            # member left after the shell exits).
            child_bytes = 96 * 1024 * 1024
            _require_headroom(child_bytes * 4)
            script = _balloon_script(tmp_path)
            pidfile = tmp_path / "pids.txt"
            out = await bash_module.bash.coroutine(
                command=f"python3 {script} {child_bytes} 1 {pidfile} &",
                instance_id=INSTANCE,
            )
            # The shell exited successfully — the ordinary return.
            assert "EXIT CODE: 0" in out
            assert "ram_limit_exceeded" not in out

            # The guard entry SURVIVES the success path while a group member
            # is live (the watch is not ended by the lane's exit).
            assert real_guard.health()["registry_depth"] >= 1

            # The grandchild is still watched — and it is killed.
            deadline = time.monotonic() + 20.0
            pids: list[int] = []
            while time.monotonic() < deadline:
                pids = _read_pids(pidfile)
                if pids and not any(_pid_alive(pid) for pid in pids):
                    break
                await asyncio.sleep(0.05)
            assert pids, "the grandchild never reported its pid"
            for pid in pids:
                assert not _pid_alive(pid), f"grandchild {pid} survived"
        finally:
            for _pid in _read_pids(tmp_path / "pids.txt"):
                try:
                    import os as _os, signal as _signal
                    _os.kill(_pid, _signal.SIGKILL)
                except (ProcessLookupError, OSError):
                    pass


import pytest

@pytest.fixture(autouse=True)
def _ensemble32_linux_platform(monkeypatch):
    monkeypatch.setattr("sys.platform", "linux")


# ── ENSEMBLE-32 breach-less refusal surface ──────────────────────────────
class TestEnsemble32Breachless:
    async def test_platform_refusal_emits_no_breach_observed(self, monkeypatch, tmp_path):
        from daemon.services.ram_guard.guard import RamGuard
        from daemon.services.ram_guard import set_ram_guard, get_ram_guard

        guard = RamGuard(
            enabled=True,
            resolved_ceiling=(1024 * 1024, "test"),
            platform="win32",
        )
        set_ram_guard(guard)
        guard.start()
        try:
            import importlib
            bash_module = importlib.import_module("daemon.tools.bash")
            out = await bash_module.bash.coroutine(
                command="echo hi", instance_id="i-ens32"
            )
        finally:
            guard.stop()
            guard.join(3.0)
            set_ram_guard(None)
        assert "ram_kill_refused: refused:platform-unsupported" in out
        assert "ram_breach_observed" not in out


class TestEnsemble32RegistrationSeam:
    async def test_darwin_no_guard_no_footer(self, monkeypatch, tmp_path):
        import importlib
        bash_module = importlib.import_module("daemon.tools.bash")
        from daemon.services.ram_guard import set_ram_guard
        monkeypatch.setattr("sys.platform", "darwin")
        set_ram_guard(None)
        out = await bash_module.bash.coroutine(
            command="echo hi", instance_id="i-ens32-seam"
        )
        assert "ram_kill_refused:" not in out
        assert "ram_breach_observed:" not in out

class TestEnsemble32ReadProcClassify:
    def test_file_not_found_vs_permission_error_distinct(self, monkeypatch):
        import importlib
        bash_module = importlib.import_module('daemon.tools.bash')
        # platform linux
        monkeypatch.setattr('sys.platform', 'linux')
        # absent
        def absent_open(*a, **k):
            raise FileNotFoundError('no such file')
        monkeypatch.setattr('builtins.open', absent_open)
        status, val = bash_module._read_proc_start_time(123)
        assert status == 'absent'
        assert val is None
        # unreadable
        def perm_open(*a, **k):
            raise PermissionError('denied')
        monkeypatch.setattr('builtins.open', perm_open)
        status2, val2 = bash_module._read_proc_start_time(123)
        assert status2 == 'unreadable'
        assert val2 is None
        assert status != status2

    @pytest.mark.parametrize('exc_cls', [FileNotFoundError, ProcessLookupError, PermissionError, OSError])
    def test_bash_status_matches_canonical_classifier(self, monkeypatch, exc_cls):
        import importlib
        from daemon.services.ram_guard.platform.linux_proc import classify_proc_stat_error
        bash_module = importlib.import_module('daemon.tools.bash')
        monkeypatch.setattr('sys.platform', 'linux')
        def raiser(*a, **k):
            raise exc_cls('boom')
        monkeypatch.setattr('builtins.open', raiser)
        status, val = bash_module._read_proc_start_time(123)
        assert status == classify_proc_stat_error(exc_cls('boom'))
        assert val is None

    def test_unsupported_on_darwin(self, monkeypatch):
        import importlib
        bash_module = importlib.import_module('daemon.tools.bash')
        monkeypatch.setattr('sys.platform', 'darwin')
        status, val = bash_module._read_proc_start_time(123)
        assert status == 'unsupported'
        assert val is None

class TestEnsemble32BashAbsentSpawn:
    async def test_bash_absent_leader_no_registration_no_footer(self, monkeypatch):
        import importlib
        bash_module = importlib.import_module('daemon.tools.bash')
        from daemon.services.ram_guard import set_ram_guard, get_ram_guard
        from daemon.services.ram_guard.guard import RamGuard
        guard = RamGuard(enabled=True, resolved_ceiling=(1024*1024, 'test'), platform='linux')
        set_ram_guard(guard)
        monkeypatch.setattr(bash_module, '_read_proc_start_time', lambda pid: ('absent', None))
        try:
            out = await bash_module.bash.coroutine(command='echo hi', instance_id='i-bash-absent')
        finally:
            set_ram_guard(None)
        assert guard.counters_snapshot()['ram_kill_refusals_p5'] == 0
        assert guard.health()['registry_depth'] == 0
        assert 'ram_kill_refused:' not in out
        assert 'ram_breach_observed:' not in out


# ── C1 — the lane carries the STOP CONFIRMATION into the guard's release ─────


class TestTheContainedExecFastPath:
    """C1 — the lane's stop confirmation reaches the guard's release API.

    The plumb: the lane's unit cleanup CONFIRMS the stop ⇒ the lane's
    release tells the guard that the contained execution is really gone ⇒
    the guard's release may retire the record AT ONCE (instead of waiting
    for the 25-tick sweep, which skipped the record for as long as the
    unit's cgroup DIRECTORY existed).
    """

    def test_the_confirmation_reaches_the_guard_release(self, fake_guard):
        """The lane's confirmation rides into ``guard.release``."""
        fake_guard.record = _make_record(
            samples=1,
            group_member_count=1,
            containment="service",
            unit="ensemble-exec-tracking-1.service",
        )
        assert (
            bash_module._ram_lane_release(
                "tracking-1",
                "r-1",
                unit_stopped=True,
                stopped_unit="ensemble-exec-tracking-1.service",
            )
            is True
        )
        assert fake_guard.release_confirmations[-1] is True
        assert fake_guard.released == ["tracking-1"]

    def test_a_confirmation_for_another_unit_is_not_honoured(self, fake_guard):
        """A confirmation about a DIFFERENT unit is dropped.

        The confirmation is only evidence about the record's OWN unit — a
        unit the lane armed for another execution proves nothing here.
        """
        fake_guard.record = _make_record(
            samples=1,
            group_member_count=1,
            containment="service",
            unit="ensemble-exec-tracking-1.service",
        )
        assert (
            bash_module._ram_lane_release(
                "tracking-1",
                "r-1",
                unit_stopped=True,
                stopped_unit="ensemble-exec-somebody-else.service",
            )
            is True
        )
        assert fake_guard.release_confirmations[-1] is False
        assert fake_guard.released == []

    def test_without_a_confirmation_the_release_is_unchanged(self, fake_guard):
        """No confirmation ⇒ the guard's own rules apply, unchanged."""
        fake_guard.record = _make_record(
            samples=1,
            group_member_count=1,
            containment="service",
            unit="ensemble-exec-tracking-1.service",
        )
        bash_module._ram_lane_release("tracking-1", "r-1")
        assert fake_guard.release_confirmations[-1] is False
        assert fake_guard.released == []

    def test_a_subtick_contained_exec_is_retired_on_the_stop_confirmation(
        self, fake_guard
    ):
        """NF-1 — a sub-tick contained exec reaches the guard's fast path.

        The headline contract — "retire a contained exec's reservation
        when its unit is stopped" — must hold for the fast ``--wait``
        shape too: a contained exec that finished BEFORE the guard's
        first tick has ``samples == 0``, and without the forward its
        paper would wait for the sweep.
        """
        fake_guard.record = _make_record(
            samples=0,
            group_member_count=0,
            containment="service",
            unit="ensemble-exec-tracking-1.service",
        )
        assert (
            bash_module._ram_lane_release(
                "tracking-1",
                "r-1",
                unit_stopped=True,
                stopped_unit="ensemble-exec-tracking-1.service",
            )
            is True
        )
        # the guard WAS reached, with the confirmation
        assert fake_guard.release_calls == ["tracking-1"], fake_guard.release_calls
        assert fake_guard.release_confirmations[-1] is True
        assert fake_guard.released == ["tracking-1"]

    def test_a_subtick_mismatched_identity_still_refuses(self, fake_guard):
        """NF-1 (negative) — the identity mismatch at ``samples == 0``.

        The forward is narrow: it needs the identity match AND the stop
        confirmation AND the service containment.  Without the identity
        match the never-sampled early return stands and the guard is
        NEVER reached.
        """
        fake_guard.record = _make_record(
            samples=0,
            group_member_count=0,
            containment="service",
            unit="ensemble-exec-tracking-1.service",
        )
        assert (
            bash_module._ram_lane_release(
                "tracking-1",
                "r-1",
                unit_stopped=True,
                stopped_unit="ensemble-exec-somebody-else.service",
            )
            is True
        )
        # the RECORD-side release never happened: the guard was NEVER
        # reached (the never-sampled early return stands).
        assert fake_guard.release_calls == [], fake_guard.release_calls
        assert fake_guard.released == []


# ── NF-3 — the refusal ENVELOPE carries the holder view ─────────────────────


class TestTheRefusalEnvelopeHolders:
    """NF-3 — the lane's refusal envelope carries ``holders_total``/``holders``.

    The holder view is what an operator (and the agent) reads on a
    refusal line: WHICH records were holding the fleet.  Dropping either
    key from the lane's envelope plumb must RED this node.
    """

    async def test_the_refusal_envelope_carries_the_holders(self, monkeypatch):
        """The refusal envelope carries the holder view verbatim."""
        from daemon.services.ram_guard.guard import AdmissionOutcome

        holders = (
            "t-1:bash:ensemble-exec-t-1.service:268435456:134217728:7,"
            "t-2:bash:ensemble-exec-t-2.service:67108864:0:3"
        )
        outcome = AdmissionOutcome(
            admitted=False,
            ceiling_bytes=0,
            ceiling_source="fleet-budget",
            budget={},
            reason="budget-exhausted",
            lane_key="i-1",
            mem_available_bytes=1024,
            reserved_bytes=0,
            reservation_id="",
            holders_total=2,
            holders=holders,
        )
        guard = _RecordingGuard()
        monkeypatch.setattr(guard, "admit", lambda **kwargs: outcome)
        set_ram_guard(guard)
        try:
            out = await bash_module.bash.coroutine(
                command="echo hi", instance_id=INSTANCE
            )
        finally:
            set_ram_guard(None)

        payload = json.loads(out)
        assert payload["ok"] is False
        assert payload["reason"] == "budget-exhausted"
        assert payload["holders_total"] == 2
        assert payload["holders"] == holders


# ── (a1) / (a) — the cancel path stops the UNIT (the stranded-paper fix) ───


class TestCleanupInstanceStopsTheUnit:
    """(a1) — ``cleanup_instance``'s RAM tier stops the UNIT before the group.

    The registry carries the ARMED handle of every contained exec; the
    RAM tier hands it to ``_terminate_armed(force=True)`` FIRST, then
    ``_kill_group`` — the same order the cancel arm keeps.

    **(C-3) — the RELEASE side.**  The terminate is a KILL REQUEST; the
    RELEASE is the unit CLEANUP (``systemctl stop`` + ``reset-failed``) —
    the stop that CONFIRMS the unit is gone and clears the ``failed``
    unit row so it does not linger until the boot sweep.  Without the
    release the paper does NOT come back on this path: the guard's
    record survives until the 25-tick liveness sweep retires it.
    """

    async def test_the_ram_tier_terminates_the_armed_unit_before_kill_group(
        self, monkeypatch
    ):
        from unittest.mock import MagicMock, call

        registry = bash_module.BashProcessRegistry()
        armed = object()  # the handle is opaque to the registry
        await registry.register(INSTANCE, 4242, 4242, armed=armed)
        order: list[tuple] = []

        def _terminate(handle, *, force=False):
            order.append(("terminate_armed", handle, bool(force)))
            return True

        def _release(handle):
            order.append(("release_armed", handle))
            return True

        def _kill_group(pgid):
            order.append(("kill_group", pgid))

        terminate_spy = MagicMock(side_effect=_terminate)
        release_spy = MagicMock(side_effect=_release)
        monkeypatch.setattr(bash_module, "_terminate_armed", terminate_spy)
        monkeypatch.setattr(bash_module, "_release_armed", release_spy)
        monkeypatch.setattr(registry, "_kill_group", _kill_group)
        killed = await registry.cleanup_instance(INSTANCE)
        assert killed == 1
        assert terminate_spy.call_args_list == [call(armed, force=True)]
        # (C-3) — the RELEASE side of the carried handle: the SAME handle,
        # once.  It runs AFTER the counted killpg, so a stop that makes the
        # ``--wait`` client exit can never drop the ``killed`` count.
        assert release_spy.call_args_list == [call(armed)]
        assert order == [
            ("terminate_armed", armed, True),
            ("kill_group", 4242),
            ("release_armed", armed),
        ]
        assert registry.tracked_count() == 0

    async def test_an_unarmed_entry_keeps_the_plain_kill_path(self, monkeypatch):
        """A pre-containment entry (``armed=None``) never reaches the enforcer."""
        from unittest.mock import MagicMock

        terminate_spy = MagicMock()
        release_spy = MagicMock()
        monkeypatch.setattr(bash_module, "_terminate_armed", terminate_spy)
        monkeypatch.setattr(bash_module, "_release_armed", release_spy)
        registry = bash_module.BashProcessRegistry()
        await registry.register(INSTANCE, 4242, 4242)  # armed defaults to None
        killed: list[int] = []
        monkeypatch.setattr(registry, "_kill_group", killed.append)
        assert await registry.cleanup_instance(INSTANCE) == 1
        assert killed == [4242]
        assert terminate_spy.call_args_list == []
        # (C-3) — and the RELEASE never reaches the enforcer either: an
        # unarmed entry has no unit to clean up.
        assert release_spy.call_args_list == []


class _CgroupUnitEnforcer(LaneEnforcer):
    """A SERVICE-contained double over a FAKE cgroup directory.

    ``arm`` launches a REAL payload and lists its pid in ``cgroup.procs``
    (the kernel's membership file for the unit); ``terminate`` SIGKILLs
    the payload and empties the file — the UNIT is stopped, its cgroup
    DIRECTORY is left in place (the shape that stranded the paper: the
    directory outlives the payload); ``release`` confirms the stop iff the
    file is empty.
    """

    name = "linux-cgroup"  # ⇒ the record's containment label is "service"

    def __init__(self, cgroup_dir: Path, unit: str) -> None:
        super().__init__()
        self.cgroup_dir = cgroup_dir
        self.unit = unit

    async def arm(self, request, budget_bytes: int) -> ArmedExecution:
        stdin = (
            request.stdin if request.stdin is not None else asyncio.subprocess.DEVNULL
        )
        stdout = (
            request.stdout if request.stdout is not None else asyncio.subprocess.PIPE
        )
        stderr = (
            request.stderr if request.stderr is not None else asyncio.subprocess.STDOUT
        )
        proc = await asyncio.create_subprocess_exec(
            *request.argv,
            stdin=stdin,
            stdout=stdout,
            stderr=stderr,
            cwd=request.cwd,
            env=dict(request.env) if request.env else None,
            start_new_session=True,
        )
        (self.cgroup_dir / "cgroup.procs").write_text(f"{proc.pid}\n")
        (self.cgroup_dir / "ActiveState").write_text("active\n")
        armed = ArmedExecution(
            kind=self.name,
            pid=int(proc.pid),
            pgid=int(proc.pid),
            unit=self.unit,
            tracking_id=request.tracking_id,
            process=proc,
            metadata={
                "lane": request.lane,
                "instance_id": request.instance_id,
                "budget_bytes": int(budget_bytes),
            },
            enforcer=self,
        )
        self.armed.append(armed)
        return armed

    def terminate(self, handle: ArmedExecution, *, force: bool = False) -> bool:
        self.terminated.append(
            {"tracking_id": handle.tracking_id, "force": bool(force)}
        )
        try:
            os.kill(handle.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        # ``systemctl stop`` ⇒ the unit's cgroup is EMPTY; the directory stays.
        (self.cgroup_dir / "cgroup.procs").write_text("")
        (self.cgroup_dir / "ActiveState").write_text("inactive\n")
        return True

    def release(self, handle: ArmedExecution) -> bool:
        self.released.append(handle.tracking_id)
        # The stop confirmation (C1): the cgroup is empty — the payload is dead.
        return (self.cgroup_dir / "cgroup.procs").read_text().strip() == ""


class TestTheCancelPathStopsTheUnit:
    """(a) — a SERVICE-contained exec cancelled while its payload runs.

    The fake cgroup directory models the strand: the payload's pid sits
    in ``cgroup.procs`` and the DIRECTORY outlives the payload.  After
    the cancellation the unit is stopped (the payload is dead, the file
    is empty) and the EXISTING release leg — ``_ram_lane_release`` → the
    guard's ``release(unit_stopped=True)`` — returns the paper at once.
    No retire predicate is touched to make this pass.
    """

    async def test_cancel_stops_the_unit_and_the_existing_leg_releases(
        self, fake_guard, monkeypatch, tmp_path
    ):
        unit = "ensemble-exec-fake-cgroup.service"
        cgroup_dir = tmp_path / "cgroup" / "system.slice" / unit
        cgroup_dir.mkdir(parents=True)
        fake_guard.enforcer = _CgroupUnitEnforcer(cgroup_dir, unit)
        # The record the lane registers: service-contained, its unit
        # named, its group still holding the payload (samples > 0 ⇒ the
        # never-sampled early return does NOT apply).
        fake_guard.record = _make_record(
            samples=5, unit=unit, containment="service", group_member_count=1
        )
        procs_file = cgroup_dir / "cgroup.procs"

        async def _cancel_once_the_payload_runs(awaitable, *_args, **_kwargs):
            # The real ``wait_for`` would have awaited ``proc.wait()`` —
            # close the coroutine instead of leaving it un-awaited.
            close = getattr(awaitable, "close", None)
            if close is not None:
                close()
            for _ in range(100):
                if procs_file.read_text().strip():
                    break
                await asyncio.sleep(0.05)
            assert procs_file.read_text().strip(), "payload never landed in the cgroup"
            raise asyncio.CancelledError

        monkeypatch.setattr(
            bash_module.asyncio, "wait_for", _cancel_once_the_payload_runs
        )
        registry = _FakeBashRegistry(events=fake_guard.events)
        monkeypatch.setattr(
            bash_module, "get_bash_process_registry", lambda: registry
        )

        with pytest.raises(asyncio.CancelledError):
            await bash_module.bash.coroutine(
                command=["sleep", "60"], instance_id=INSTANCE
            )

        armed = fake_guard.enforcer.armed[0]
        payload_pid = armed.pid
        # Reap the (killed) child so liveness is not a zombie artefact.
        await armed.process.wait()
        # The UNIT was stopped: the payload is dead and its cgroup is empty
        # — while the cgroup DIRECTORY is still there (the strand shape).
        assert fake_guard.enforcer.terminated == [
            {"tracking_id": armed.tracking_id, "force": True}
        ]
        assert not _pid_alive(payload_pid)
        assert procs_file.read_text().strip() == ""
        assert cgroup_dir.is_dir()
        # The SAME handle rode the registry (a1).
        assert registry.registers == [(INSTANCE, payload_pid, payload_pid, armed)]
        # The EXISTING leg returned the paper: the identity-matched
        # confirmation reached the guard's release and nothing was refused.
        assert fake_guard.release_calls == [armed.tracking_id]
        assert fake_guard.release_confirmations == [True]
        assert fake_guard.released == [armed.tracking_id]
        assert fake_guard.release_refusals == []

    async def test_without_the_unit_stop_the_existing_leg_holds_the_paper(
        self, fake_guard, monkeypatch, tmp_path
    ):
        """NEGATIVE CONTROL — the same record, the pre-fix cancel arm.

        With the enforcer-level stop neutralised (no unit stop, no stop
        confirmation), the SAME release leg refuses the record as a live
        watch — the stranded-paper shape the fix removes.
        """
        unit = "ensemble-exec-fake-cgroup.service"
        cgroup_dir = tmp_path / "cgroup" / "system.slice" / unit
        cgroup_dir.mkdir(parents=True)
        fake_guard.enforcer = _CgroupUnitEnforcer(cgroup_dir, unit)
        fake_guard.record = _make_record(
            samples=5, unit=unit, containment="service", group_member_count=1
        )
        procs_file = cgroup_dir / "cgroup.procs"
        # The pre-fix arm: no unit stop, no stop confirmation.
        monkeypatch.setattr(
            bash_module, "_terminate_armed", lambda armed, force=True: False
        )
        monkeypatch.setattr(bash_module, "_release_armed", lambda armed: False)

        async def _cancel_once_the_payload_runs(awaitable, *_args, **_kwargs):
            # The real ``wait_for`` would have awaited ``proc.wait()`` —
            # close the coroutine instead of leaving it un-awaited.
            close = getattr(awaitable, "close", None)
            if close is not None:
                close()
            for _ in range(100):
                if procs_file.read_text().strip():
                    break
                await asyncio.sleep(0.05)
            raise asyncio.CancelledError

        monkeypatch.setattr(
            bash_module.asyncio, "wait_for", _cancel_once_the_payload_runs
        )
        monkeypatch.setattr(
            bash_module, "get_bash_process_registry", lambda: _FakeBashRegistry()
        )

        with pytest.raises(asyncio.CancelledError):
            await bash_module.bash.coroutine(
                command=["sleep", "60"], instance_id=INSTANCE
            )

        armed = fake_guard.enforcer.armed[0]
        # Clean up the payload (the test owns it).
        try:
            os.kill(armed.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        await armed.process.wait()
        procs_file.write_text("")
        # The paper is HELD: the release leg saw no confirmation.
        assert fake_guard.enforcer.terminated == []
        assert fake_guard.release_calls == [armed.tracking_id]
        assert fake_guard.release_confirmations == [False]
        assert fake_guard.released == []
        assert fake_guard.release_refusals == [armed.tracking_id]
