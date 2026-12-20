"""The shared boot-sweep isolation instrument — CANONICAL SHAPE, in-tree.

**TWO DIFFERENT ARTIFACTS, TWO DIFFERENT HASHES (review N12 — do not conflate them):**

* **The EXTERNAL plugin** the base leg used — `/tmp/ens_boot_sweep_overlay.py`, reproduced
  inline in ``evidence/base-leg-reds.md`` §12.1b — sha256
  ``bb1061da4124614d696b018c242f6b964b8ef96fbd3990bcf97b7a8f0a8f4901`` at **2261 bytes**
  (the hash is over the source WITHOUT a trailing newline).  That is **the canonical
  instrument**, and it is NOT this file.
* **THIS in-tree file** — a DIFFERENT artifact: the relocated helper plus its own docstring.
  Its own sha256 is stated on the **digest line** at the very end of this docstring (a
  docstring cannot carry its own file's FINAL digest — inserting the digest changes it — so
  the stated value is the digest of this file WITH that one line removed, which is verifiable
  by deleting the line and hashing).

**LOCATION (changed 2026-12-12, review R-C / N13):** the helper lives in ``tests/helpers/`` — a
NEUTRAL import location — because the ROOT ``tests/conftest.py`` installs it (a root conftest
importing from ``tests/unit/services/`` is a layering smell).  The CANONICAL SHAPE below is
UNCHANGED, byte for byte (the helper body is byte-identical to the canonical instrument's).

**WHY IT EXISTS — and the incident record (review N11, re-adjudicated under A1).**
``daemon.api._boot_ram_guard`` runs the REAL ``ram_guard.platform.linux_cgroup.boot_sweep()``
whenever the guard switch is on — and the switch is ON by default when ``ENSEMBLE_RAM_GUARD`` is
absent.  The sweep issues ``systemctl stop`` against EVERY lingering ``ensemble-exec-*.service``
unit on the HOST, with no ownership filter.  In a test that is a live hazard.

**THE FIRE COUNT (A1 — the reviewer's wording, verbatim).** On 2026-12-12 the RAM-guard boot sweep
fired **at least six times**: five during this lane's own coder instance's verification runs between
18:36:11Z and 18:37:32Z — a **DERIVED** count, since the sweep records no per-unit audit trail and
its own log never reached the journal — and **at least one further host-wide sweep fire in the
16:55:40Z–16:57:23Z window**, established from the ownership spread of the units it stopped (units
belonging to other activities on the host were stopped while still running, and only the host-wide
sweep can stop a unit it does not own). The exact number of fires in that earlier window is **not
establishable**, and the day's total is **not bounded** (the full-day enumeration was refused by the
RAM guard). The five 18:36 fires are a **window-scoped** count, not a day count.

**WHY NO FIRE COUNT IS EXACT (A1's findings).**
* **No per-unit audit trail:** ``boot_sweep`` returns only a COUNT, ``cleanup_unit`` discards the
  stop's return code, the module logger emits nothing, and no DB row / file / counter / event records
  a stopped unit ⇒ a sweep leaves NO trace of WHAT it stopped.
* **Three code paths emit the IDENTICAL ``systemctl stop ensemble-exec-*`` argv** ⇒ a stop line
  identifies a STOPPED UNIT, never the ACTOR that stopped it.
* **The discriminator is OWNERSHIP SPREAD:** ordinary teardown can only stop the unit it armed, and
  the capability probe only its own ⇒ only the HOST-WIDE sweep can stop another activity's units.
* **The ~19–21 s spacing between stops is the BLOCKED ``systemctl stop`` TIMEOUT, not evidence of
  separate fires** — ONE sweep walking its list produces the same signature.

**ATTRIBUTION (window-scoped, derived — 2026-12-12).** The five fires in the **18:36:11Z–18:37:32Z
window** were **THIS LANE'S OWN CODER INSTANCE'S** verification runs — its per-file sweep of the
ram_guard test files, then four retries of ``test_ram_guard_events.py`` — **NOT the tester's runs**
(its last overlay run was 16:46Z) and **NOT another lane's**:

* **#1 18:36:11Z** — a shell loop over the ram_guard test files (events was its 6th file) —
  stopped its own shell unit ``ae1abcaf…`` **AND one unit of ANOTHER commission**:
  ``ensemble-exec-84eae80d14624bb8a5b8e3f055187f86.service`` (the iqa-harness worktree
  ``/home/nea/ensemble-src-wt-iqa-harness``, started 18:36:07Z, stopped 18:36:11Z — **four
  seconds into its run**);
* **#2 18:36:28Z** — a retry loop beginning with events — stopped ``bbaeb6ab…``;
* **#3 18:36:51Z** — ``pytest …test_ram_guard_events.py … | tail -12`` — stopped ``0abb4323…``;
* **#4 18:37:08Z** — the same file, redirected to a file — stopped ``9cffa54e…``;
* **#5 18:37:32Z** — the same file under ``setsid`` — stopped ``085fdfab…``.

A window grep over the **18:36:11Z–18:37:32Z window** found exactly ONE foreign unit stopped.
**This lane broke a sibling commission's unit; the record says so.**

**The lesson, in one line:** a test that enters the real lifespan with the guard switch absent
fires a HOST-WIDE stop; the ROOT autouse overlay (R-C / N13) now makes that protection
STRUCTURAL, and the per-file fixtures remain as defence in depth for the two files that actually
reach the sweep.

SHAPE (identical to the canonical instrument):

* **patch point:** the MODULE-GLOBAL ``linux_cgroup.run`` — resolved at call time by
  ``stop_unit`` / ``cleanup_unit`` / ``list_exec_units`` (each does ``runner = runner or run``),
  so ONE patch covers the whole chain;
* **intercepted:** exactly ``["systemctl", ("--user")?, "stop", <unit>]`` where ``<unit>`` starts
  with ``ensemble-exec-`` ⇒ a synthetic ``CommandResult(returncode=0, stdout="", stderr="")`` — the
  value a SUCCESSFUL stop produces; both argv shapes are covered (the user-bus migration prepends
  ``--user`` and the sweep walks both managers);
* **passed through UNCHANGED:** ``systemctl list-units`` (the sweep's own enumeration),
  ``systemctl reset-failed <unit>`` (the non-destructive half), and every non-systemctl call;
* **not reachable** from ``boot_sweep()``: ``systemctl kill``, ``daemon-reload`` — so nothing
  else is intercepted;
* **no count assertion, ever.**  The number of interceptions is HOST STATE (it tracks other
  lanes' lingering units; 0, 3, 4, 5, 7 and 11 have all been observed), never a measurement
  constant.

**No assertion is disabled.**  ``cleanup_unit`` returns the STOP CONFIRMATION (``True`` iff
``systemctl stop`` succeeded); ``boot_sweep`` increments ``stopped`` only when that return is
truthy, and records a ``bus:unit`` error entry when the stop returns failure (rc≠0 or an
exception).  The overlay fabricates ``CommandResult(returncode=0)`` for EVERY intercepted
``ensemble-exec-*`` stop ⇒ ``cleanup_unit`` returns truthy ⇒ the overlay does not change
``boot_sweep``'s returned ``(stopped_count, errors)``.

IN-TREE-HASH: the sha256 of THIS file with this one line removed is `b1295a5faf72bbcac7772ca2d84d342bbd16b29758066919ff45fc06a4ffedc0` (verifiable: delete this line, then sha256sum).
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

    def _overlay_run(
        argv, *, timeout: float = 15.0, env: dict[str, str] | None = None
    ):
        args = list(argv)
        # The stop shape on EITHER manager: the user-bus migration
        # (2026-12-19) prepends ``--user``, and the boot sweep now walks
        # both managers, so the interception must cover both argv shapes —
        # otherwise the overlay would let a REAL host stop through.
        stop_at = 1
        if args[:2] == ["systemctl", "--user"]:
            stop_at = 2
        if (
            len(args) >= stop_at + 2
            and args[0] == "systemctl"
            and args[stop_at] == "stop"
            and isinstance(args[stop_at + 1], str)
            and args[stop_at + 1].startswith("ensemble-exec-")
        ):
            intercepted.append(args[stop_at + 1])
            # ``CommandResult`` IS present in the module (``class CommandResult``);
            # the canonical source's "CommandResult absent" defensive fallback is
            # deliberately NOT copied — it would return ``None`` and land in
            # ``boot_sweep``'s ``errors`` list.
            return linux_cgroup.CommandResult(returncode=0, stdout="", stderr="")
        return original_run(argv, timeout=timeout, env=env)

    monkeypatch.setattr(linux_cgroup, "run", _overlay_run)
    return intercepted
