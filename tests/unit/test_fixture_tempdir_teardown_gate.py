"""REGRESSION GATE — the audited mkdtemp tempdirs must not outlive their test.

WHAT THIS PINS
--------------
The tempdir census at rev ``5a4fc688b`` inventoried 51 ``mkdtemp`` sites
across the test suite: 43 that LEAK (the directory survives the test that
created it) and 8 that do not. Every LEAKS site has been closed. This
gate is the standing proof that they stay closed.

THE MECHANISM (attribution-proof)
----------------------------------
The sampled tests run in a SUBPROCESS whose ``TMPDIR`` is a PRIVATE,
per-run directory carved out of this test's own ``tmp_path``. Every
``tempfile.mkdtemp`` honours ``TMPDIR``, so everything the sampled run
mints lands inside that private directory — and nothing else can appear
there. The thousands of pre-existing ``/tmp`` leak-class directories are
a reclaim-tooling concern, NOT this gate's: the gate inspects ONLY its
own private TMPDIR and deletes nothing foreign.

The inner pytest run is ALSO given a private scratch root
(``ENSEMBLE_PYTEST_SCRATCH_ROOT`` — the root conftest's own override, the
same knob ``tests/unit/test_pytest_scratch.py`` uses), so the inner
session's basetemp lands BESIDE the private TMPDIR instead of inside the
repo checkout. ``PYTEST_DEBUG_TEMPROOT`` is pinned the same way.

EXPECTED STEADY STATE
---------------------
A clean run leaves ZERO survivor entries in the private TMPDIR beyond the
allowlist (``pytest-of-*`` — pytest's own basetemp — and ``data-gym-cache``
— tiktoken's tokenizer cache). Anything else is a LEAK. In particular, any
top-level entry matching one of the audited prefix literals below is a
leaked tempdir and fails this gate.

WHAT IS SAMPLED (and what is deferred)
--------------------------------------
The sample covers every fix family that a pytest run can exercise: the
five known-green ``fleet_db`` tests plus one targeted selection per other
family (the ``_fence_session`` family, the skill-sink session dir, the
scheduler lock dir, the p2 context-parity dir, the resource-monitor
facade dir, the canary scratch dir, the q2 strand-guard dir, the three
husk-e7 dirs, the nest-ops audit dir, the husk spawn-stamp dir, the
notify-audit dir, the husk-by-design dir and every appendix family).

DEFERRED (documented, not silently dropped):
  * ``canary-t38-`` — the leg needs the host's install-release root
    (``~/agents-ensemble/releases/v*``), which mutates under release
    activity: the leg passes on a settled host and fails loudly on one
    without it. A gate must not inherit that host dependency, so the
    family is covered by the targeted run in the lane report instead;
  * ``erg_rt_pgdata_`` / ``mcp-degrade-alone-home-`` /
    ``mcp-warmup-probe-home-`` — the ``integration`` lane (needs a real
    PostgreSQL cluster and the macOS PG bin pin);
  * ``engmm-base-`` — a standalone harness (``tests/packs/
    engine_mutation_matrix.py``), not a pytest target;
  * ``engmm-leg-`` — a standalone harness (``tests/packs/
    engine_mutation_matrix.py``), not a pytest target;
  * ``jside-py.`` — a shell pack (``tests/packs/
    journal_sidecar_unit_test.sh``), not a pytest target.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

#: The ``mkdtemp`` prefix literals from the census at rev ``5a4fc688b`` —
#: 38 audited SITES carrying 28 DISTINCT literals (``ens-fake-home-``
#: covers 11 of the sites). Any top-level entry in the private TMPDIR
#: matching one of these is a leaked tempdir.
AUDITED_PREFIXES: tuple[str, ...] = (
    "skill-capture-sink-session-",
    "erg_rt_pgdata_",
    "mcp-degrade-alone-home-",
    "scheduler_test_",
    "ens-mig-comment-semicolon-",
    "ens-migdup-freshboot-",
    "ens-migdup-scan-",
    "ens-migdup-shadow-",
    "ens-migdup-remed-",
    "p2_ctx_parity_",
    "engmm-base-",
    "engmm-leg-",
    "jside-py.",
    "mcp-warmup-probe-home-",
    "ens-fake-home-",
    "rm-facade-off-",
    "canary-t38-",
    "q2-strand-guard-",
    "husk-e7-ckpt-",
    "husk-e7-degrade-",
    "husk-e7-residual-",
    "nestops-audit-",
    "husk-spawnstamp-fleet-",
    "shakedown-fleet-",
    "notify-audit-",
    "husk-by-design-",
    "uj-hardening-",
    "ens-settings-migration-smoke-",
)

#: The ONLY top-level entries that are not leaks: pytest's own basetemp
#: and tiktoken's tokenizer cache.
ALLOWED_TOP_LEVEL: tuple[str, ...] = ("pytest-of-*", "data-gym-cache")

#: One targeted selection per fix family (plus the five known-green
#: ``fleet_db`` tests). Bounded so the whole gate stays well under the
#: 120 s ceiling.
SAMPLED_NODE_IDS: tuple[str, ...] = (
    # fleet_db — the five known-green shakedown-fleet- tests.
    "tests/unit/test_instance_read_shakedown_defects.py::TestF3EvidenceContainment::test_empty_input_touches_nothing",
    "tests/unit/test_instance_read_shakedown_defects.py::TestF3xF4Coupling::test_oldest_row_husk_is_flagged_across_windows",
    "tests/unit/test_instance_read_shakedown_defects.py::TestF2Census::test_kb_parity_between_census_and_list",
    "tests/unit/test_instance_read_shakedown_defects.py::TestF2Census::test_census_runs_both_statements_on_one_session",
    "tests/unit/test_instance_read_shakedown_defects.py::TestF2Census::test_census_is_fleet_size_independent",
    # ens-fake-home- (the _fence_session family).
    "tests/test_resource_monitor_api.py::TestDegradedBoot::test_no_monitor_returns_200_empty_shape",
    # skill-capture-sink-session-.
    "tests/unit/test_skill_metrics_capture_lane_off_seam.py::TestTheRefusalIsCounted::test_the_metrics_lane_refusal_moves_the_admission_counter",
    # scheduler_test_.
    "tests/job_queue/test_retry_scheduler.py::TestRetrySchedulerLifecycle::test_start_sets_running_flag",
    # p2_ctx_parity_.
    "tests/migration/test_secrets_audit_context_parity.py::test_fresh_sqlite_create_all_carries_context_column",
    # rm-facade-off-.
    "tests/test_resource_monitor_sampler.py::TestResourceMonitorConfig::test_enabled_false_short_circuits_build",
    # q2-strand-guard-.
    "tests/unit/services/test_stability_quick_wins_2.py::TestBusFirePostEnqueueRepurge::test_post_fire_repurge_deletes_just_enqueued_rows",
    # husk-e7-ckpt- / husk-e7-degrade- / husk-e7-residual-.
    "tests/unit/test_husk_e7_checkpoint_leg.py::test_e7_row_with_checkpoint_rows_is_not_flagged",
    "tests/unit/test_husk_e7_checkpoint_leg.py::test_e7_graceful_degradation_table_absent",
    "tests/unit/test_husk_e7_checkpoint_leg.py::test_composed_residual_row_that_satisfies_every_leg_is_still_flagged",
    # nestops-audit-.
    "tests/unit/test_instance_ops_behaviour.py::TestDocSurface::test_every_act_doc_states_dry_run_default_true",
    # husk-spawnstamp-fleet-.
    "tests/unit/test_instance_read_husk_spawn_stamp.py::TestSpawnStampBlindSpot::test_spawn_stamped_never_dispatched_row_is_flagged",
    # notify-audit-.
    "tests/unit/test_notify_user_tool.py::TestResolutionChain::test_edge1_api_origin_is_unbound",
    # husk-by-design-.
    "tests/unit/tools/test_instance_read_by_design_split.py::TestGate0Split::test_subject_shape_is_inferred_by_design_not_a_husk",
    # appendix: the mkdtemp-less fixtures (auth tables, the two migration
    # comprehensive suites, the prompt-version narrative).
    "tests/migration/test_auth_tables_g2_2.py::TestKbKeysModuleLaneMigration::test_sqlite_migration_applies_and_drops",
    "tests/test_migration_api_comprehensive.py::TestFreshDatabaseMigration::test_agent_id_column_exists",
    "tests/test_migration_system_comprehensive.py::TestScenario1FreshDatabaseMigration::test_all_migrations_run_on_fresh_database",
    "tests/test_prompt_version_resolution.py::TestUserDirectiveCleanStart::test_empty_db_template_then_submit_then_approve_serves_db",
    # appendix: the room-engine mkdtemp sites.
    "tests/unit/tools/test_room_tools.py::test_room_post_author_only_tag_persists_no_warnings",
    "tests/unit/repositories/test_room_membership.py::test_paused_instance_not_reclaimed",
    "tests/unit/tools/test_room_working_tags.py::test_real_set_member_working_tags_writes_metadata_and_audit",
)

#: The inner pytest run's hard ceiling.
INNER_TIMEOUT_S = 100

#: The repo pins ``timeout = 30`` (pytest-timeout, thread method) for EVERY
#: test. The gate drives a ~40 s inner pytest run, so it declares its own
#: budget — the same override the repo's own long-running pins use.
GATE_TIMEOUT_S = 150


def _is_allowed(name: str) -> bool:
    """Is this top-level entry an allowlisted (non-leak) artifact?"""
    from fnmatch import fnmatch

    return any(fnmatch(name, pattern) for pattern in ALLOWED_TOP_LEVEL)


def _matched_prefix(name: str) -> str | None:
    """The audited prefix this entry matches, if any."""
    for prefix in AUDITED_PREFIXES:
        if name.startswith(prefix):
            return prefix
    return None


@pytest.mark.timeout(GATE_TIMEOUT_S)
def test_sampled_run_leaves_no_leaked_tempdir_behind(tmp_path):
    """The sampled run must leave the private TMPDIR free of leaked dirs."""
    private_tmpdir = tmp_path / "private-tmpdir"
    private_tmpdir.mkdir()
    # The inner session's basetemp goes BESIDE the private TMPDIR (the
    # root conftest's own scratch-root override) — never into the repo.
    inner_scratch = tmp_path / "inner-scratch"
    inner_scratch.mkdir()

    env = dict(os.environ)
    env["TMPDIR"] = str(private_tmpdir)
    env["TMP"] = str(private_tmpdir)
    env["TEMP"] = str(private_tmpdir)
    env["PYTEST_DEBUG_TEMPROOT"] = str(private_tmpdir)
    env["ENSEMBLE_PYTEST_SCRATCH_ROOT"] = str(inner_scratch)

    try:
        completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                *SAMPLED_NODE_IDS,
                "-q",
                "-p",
                "no:cacheprovider",
            ],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=INNER_TIMEOUT_S,
            check=False,
        )
    except subprocess.TimeoutExpired:
        pytest.fail(
            f"the sampled pytest run exceeded its {INNER_TIMEOUT_S}s ceiling — "
            "trim SAMPLED_NODE_IDS (the gate's own budget is "
            f"{GATE_TIMEOUT_S}s)"
        )

    assert completed.returncode == 0, (
        "the sampled pytest run must be green before its tempdir hygiene "
        f"means anything (rc={completed.returncode})\n"
        f"--- stdout ---\n{completed.stdout[-4000:]}\n"
        f"--- stderr ---\n{completed.stderr[-4000:]}"
    )

    # The sampled run must have actually EXECUTED every sampled node id.
    # A skip / xfail / deselect (or a bogus node id) would otherwise let
    # the gate pass silently with that family uncovered. Parse the inner
    # pytest summary line ("N passed, M warnings in Xs" or "N passed in Xs")
    # and require the passed count to equal len(SAMPLED_NODE_IDS).
    import re as _re

    _m = _re.search(r"(\d+)\s+passed\b", completed.stdout)
    assert _m is not None, (
        "could not parse the inner pytest passed-count from its summary "
        f"line (stdout tail: {completed.stdout[-500:]!r})"
    )
    _passed = int(_m.group(1))
    assert _passed == len(SAMPLED_NODE_IDS), (
        "sampled run executed only "
        f"{_passed} of {len(SAMPLED_NODE_IDS)} tests — a skip/xfail/"
        "deselect (or a bogus node id) left a family uncovered:\n"
        f"--- stdout tail ---\n{completed.stdout[-2000:]}"
    )

    survivors = sorted(p.name for p in private_tmpdir.iterdir())

    # (1) NO entry matching an audited prefix literal.
    leaked = [(name, _matched_prefix(name)) for name in survivors]
    leaked = [(name, prefix) for name, prefix in leaked if prefix is not None]
    assert not leaked, (
        "leaked tempdir(s) in the private TMPDIR — each entry with the "
        "audited prefix it matches:\n"
        + "\n".join(f"  {name}  (prefix: {prefix})" for name, prefix in leaked)
        + f"\nprivate TMPDIR: {private_tmpdir}"
    )

    # (2) NO unexpected top-level entry at all.
    unexpected = [name for name in survivors if not _is_allowed(name)]
    assert not unexpected, (
        "unexpected survivor(s) in the private TMPDIR — only "
        f"{ALLOWED_TOP_LEVEL} may remain, a clean run leaves nothing else:\n"
        + "\n".join(f"  {name}" for name in unexpected)
        + f"\nprivate TMPDIR: {private_tmpdir}"
    )
