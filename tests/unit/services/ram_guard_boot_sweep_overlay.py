"""The shared boot-sweep isolation instrument — CANONICAL SHAPE, in-tree.

Lifted from the base leg's external plugin (reproduced inline in
``evidence/base-leg-reds.md`` §12.1b; the inline source was extracted and
verified to hash to ``bb1061da4124614d696b018c242f6b964b8ef96fbd3990bcf97b7a8f0a8f4901``
at 2261 bytes).  Leader ruling: Option 2 (blast radius 2 files) over a
``conftest.py`` autouse fixture (311 modules).

WHY IT EXISTS.  ``daemon.api._boot_ram_guard`` runs the REAL
``ram_guard.platform.linux_cgroup.boot_sweep()`` whenever the guard switch is
on — and the sweep issues ``systemctl stop`` against EVERY lingering
``ensemble-exec-*.service`` unit on the HOST, with no ownership filter.  In a
test that is a live hazard: it stopped this lane's own invoking shell twice and
an ``iqa-harness`` unit once (2026-12-12, 18:36Z).

SHAPE (identical to the canonical instrument):

* **patch point:** the MODULE-GLOBAL ``linux_cgroup.run`` — resolved at call
  time by ``stop_unit`` / ``cleanup_unit`` / ``list_exec_units`` (each does
  ``runner = runner or run``), so ONE patch covers the whole chain;
* **intercepted:** exactly ``["systemctl", "stop", <unit>]`` where ``<unit>``
  starts with ``ensemble-exec-`` ⇒ a synthetic
  ``CommandResult(returncode=0, stdout="", stderr="")`` — the value a
  SUCCESSFUL stop produces;
* **passed through UNCHANGED:** ``systemctl list-units`` (the sweep's own
  enumeration), ``systemctl reset-failed <unit>`` (the non-destructive half),
  and every non-systemctl call;
* **not reachable** from ``boot_sweep()``: ``systemctl kill``,
  ``daemon-reload`` — so nothing else is intercepted;
* **no count assertion, ever.**  The number of interceptions is HOST STATE
  (it tracks other lanes' lingering units; 4, 5, 7 and 11 have all been
  observed), never a measurement constant.

**No assertion is disabled.**  ``cleanup_unit`` discards ``stop_unit``'s
boolean; ``boot_sweep`` counts ``stopped += 1`` per unit regardless of the
stop's return code (it appends to ``errors`` only on an exception) ⇒ the
overlay does not change ``boot_sweep``'s returned ``(stopped_count, errors)``.
"""

from __future__ import annotations


def isolate_boot_sweep(monkeypatch) -> list:
    """Install the overlay for ONE test; return the interception record.

    The record is a ``list`` of the unit names whose ``systemctl stop`` was
    intercepted (for the no-mutation evidence only — never assert on it).
    ``monkeypatch`` restores the original ``run`` at test teardown.
    """
    from daemon.services.ram_guard.platform import linux_cgroup

    original_run = linux_cgroup.run
    intercepted: list = []

    def _overlay_run(argv, *, timeout: float = 15.0):
        args = list(argv)
        if (
            len(args) >= 3
            and args[0] == "systemctl"
            and args[1] == "stop"
            and isinstance(args[2], str)
            and args[2].startswith("ensemble-exec-")
        ):
            intercepted.append(args[2])
            # ``CommandResult`` IS present in the module (``class CommandResult``);
            # the canonical source's "CommandResult absent" defensive fallback is
            # deliberately NOT copied — it would return ``None`` and land in
            # ``boot_sweep``'s ``errors`` list.
            return linux_cgroup.CommandResult(returncode=0, stdout="", stderr="")
        return original_run(argv, timeout=timeout)

    monkeypatch.setattr(linux_cgroup, "run", _overlay_run)
    return intercepted
