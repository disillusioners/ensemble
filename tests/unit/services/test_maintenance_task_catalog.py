"""Unit tests for the one-time / config-check task CATALOG module.

Covers the pinned contract of
``daemon/services/maintenance_task_catalog``:

* the REAL shipped catalog (``agents/maintenancer/one-time-tasks.yaml``)
  loads, validates and PASSES the secret lint — the known-positive control
  every negative below is measured against;
* the MANDATORY NEGATIVE CONTROLS: a fixture catalog with a planted
  secret (and a second with a planted sha256 hex digest) is REJECTED by
  the lint while the real catalog passes; duplicate ids, unknown task
  types and malformed checks are rejected;
* the frozen-vs-source path fork (``daemon/tools/guidelines.py`` house
  shape) and the frozen ``Catalog`` dataclass.

FIXTURE HYGIENE (the 2026-10-12 live-install deletions rule):
    * every fixture lives under pytest's ``tmp_path`` (mktemp) — NO test
      reads, resolves or writes any HOME-derived or live-shaped path;
    * the only non-tmp path any test touches is the in-repo catalog via
      ``default_catalog_path()`` (module-relative — inside this
      worktree), read-only;
    * every planted "secret" in this file is an obviously-fake pattern
      (``sk-0123...``, ``cafe``-hex) — never real key material;
    * every test carries a timeout: the module-level mark below AND the
      repo-global ``timeout = 30`` (pyproject ``[tool.pytest.ini_options]``).
"""

from __future__ import annotations

import hashlib
import shutil
import sys
from dataclasses import FrozenInstanceError, fields
from pathlib import Path

import pytest
import yaml

from daemon.services import maintenance_task_catalog as mtc

pytestmark = pytest.mark.timeout(20)

# Obviously-fake planted material (never real key material).
PLANTED_PROVIDER_KEY = "sk-" + "0123456789abcdef" * 3  # sk- + 48 alnum
PLANTED_SHA256_HEX = "cafe" * 16  # 64 hex chars — the bare-digest case
PLANTED_PEM_HEADER = "-----BEGIN RSA PRIVATE KEY-----"
PLANTED_URL_CREDS = "https://unit:planted-password@fixture.invalid"


def _base_doc() -> dict:
    """A minimal VALID catalog doc — the mutation base for negatives."""
    return {
        "version": 1,
        "tasks": [
            {
                "id": "unit-fixture-task",
                "type": "run-once",
                "title": "unit fixture task",
                "checks": [
                    {
                        "kind": "json_key",
                        "path": "/tmp/unit-fixture/config.json",
                        "key": "enabled",
                        "expected": True,
                        "expected_present": True,
                    },
                    {
                        "kind": "env_var",
                        "name": "UNIT_FIXTURE_FLAG",
                        "source": "daemon-env",
                    },
                ],
                "apply": {
                    "kind": "json_key_write",
                    "path": "/tmp/unit-fixture/config.json",
                    "key": "enabled",
                    "value": True,
                },
            }
        ],
    }


def _write_doc(tmp_path: Path, doc: object, name: str = "catalog.yaml") -> Path:
    path = tmp_path / name
    path.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    return path


def _expect_load_error(
    tmp_path: Path, doc: object, *needles: str
) -> str:
    """Write a mutated doc, load it, assert CatalogError naming `needles`."""
    path = _write_doc(tmp_path, doc)
    with pytest.raises(mtc.CatalogError) as excinfo:
        mtc.load_catalog(path)
    message = str(excinfo.value)
    for needle in needles:
        assert needle in message, f"{needle!r} missing from: {message}"
    return message


# --- the REAL shipped catalog (known-positive control) ----------------------

#: The known-good ids the SHIPPED catalog carries, in file order.  Entry
#: #2 (``journald-vacuum-keep-1GiB``) ships with the journald check-config
#: task module.  The id SET is pinned — never a COUNT: a count lets a
#: wrong entry masquerade as the right one, and an id set does not.  The
#: order is pinned too, and every task is looked up BY ID, so a second
#: entry can never shift an existing one.
SHIPPED_CATALOG_IDS = (
    "agent-browser-idle-timeout-2h",
    "journald-vacuum-keep-1GiB",
)

#: Entry #2 — the read-only journald check-config task, exactly as the
#: shipped YAML declares it.
JOURNALD_ENTRY = {
    "id": "journald-vacuum-keep-1GiB",
    "type": "check-config",
    "title": "journald SystemMaxUse = 1G (vacuum keep 1GiB)",
    "description": (
        "READ-ONLY re-verification that systemd-journald's SystemMaxUse cap "
        "is 1G in /etc/systemd/journald.conf. The cap was applied live on "
        "2026-12-08T03:52Z (mutating leg B of the journald-cap receipt; the "
        "applied value is line 198 of the raw evidence). This task NEVER "
        "mutates anything: no apply block, monthly re-verification only."
    ),
    "checks": [
        {
            "kind": "ini",
            "path": "/etc/systemd/journald.conf",
            "section": "Journal",
            "key": "SystemMaxUse",
            "expected": "1G",
            "expected_present": True,
        }
    ],
}

#: Entry #2's single check, as the shipped YAML declares it.
JOURNALD_ENTRY_CHECK = JOURNALD_ENTRY["checks"][0]


def _declared_task_ids(catalog_path: Path) -> list[str]:
    """The task ids the catalog FILE declares, in file order."""
    doc = yaml.safe_load(catalog_path.read_bytes())
    return [t["id"] for t in doc["tasks"]]


def test_real_catalog_loads_and_passes_secret_lint() -> None:
    """The known-positive: the shipped catalog is valid AND lint-clean.

    The COUNT pin is gone.  The shipped catalog's ids are pinned as an
    EXACT, order-pinned id SET against the known-good ids (a count would
    let a wrong entry masquerade as the right one), the loaded ids must
    equal the ids the FILE declares, and every task is looked up BY ID —
    never by index — so a second entry can never shift an existing one.
    """
    catalog = mtc.load_catalog()  # repo-relative → inside this worktree
    assert catalog.version == 1
    ids = [t["id"] for t in catalog.tasks]
    # The loader sees exactly the tasks the file declares, in order.
    assert ids == _declared_task_ids(catalog.path)
    # The EXACT known-good id set, order-pinned: no unknown id may ship
    # and no id may sit out of the known-good order.
    assert ids == [i for i in SHIPPED_CATALOG_IDS if i in ids]
    by_id = {t["id"]: t for t in catalog.tasks}

    # Entry #1 — looked up BY ID (never by index).
    task = by_id["agent-browser-idle-timeout-2h"]
    assert task["type"] == "run-once"
    json_check, env_check = task["checks"]
    assert json_check["kind"] == "json_key"
    assert json_check["path"] == "~/.agent-browser/config.json"
    assert json_check["key"] == "idleTimeout"
    # The timeout constant is a NON-SECRET value — demonstrably harmless.
    assert json_check["expected"] == "7200000"
    assert env_check == {
        "kind": "env_var",
        "name": "AGENT_BROWSER_IDLE_TIMEOUT_MS",
        "source": "daemon-env",
        "expected_present": True,
    }
    assert task["apply"] == {
        "kind": "json_key_write",
        "path": "~/.agent-browser/config.json",
        "key": "idleTimeout",
        "value": "7200000",
    }

    # Entry #2 — the read-only journald check-config task.  It is pinned
    # whenever the shipped file carries it (the journald task module
    # ships that YAML); the merged shape is pinned exactly in
    # test_merged_catalog_shape_loads_clean below.
    journald = by_id.get("journald-vacuum-keep-1GiB")
    if journald is not None:
        assert journald["type"] == "check-config"
        assert len(journald["checks"]) == 1
        assert journald["checks"][0] == JOURNALD_ENTRY_CHECK
        # A check-config task NEVER mutates — it carries NO apply block.
        assert "apply" not in journald

    # The known-positive half: the lint still runs CLEAN on the real
    # shipped file (it never raises here).
    mtc.lint_catalog_for_secrets(catalog)  # no raise


def test_merged_catalog_shape_loads_clean(tmp_path: Path) -> None:
    """The MERGED catalog shape (entry #1 + entry #2) loads clean, lints
    clean, and carries EXACTLY those two ids in that order.

    The merged shape is built HERE from the REAL shipped file plus the
    journald entry, so the assertions hold on a branch that does not yet
    carry the journald YAML as well as on the merged tree.
    """
    shipped = mtc.load_catalog()
    tasks = list(yaml.safe_load(shipped.path.read_bytes())["tasks"])
    if all(t["id"] != JOURNALD_ENTRY["id"] for t in tasks):
        tasks.append(dict(JOURNALD_ENTRY))
    doc = {"version": shipped.version, "tasks": tasks}
    catalog = mtc.load_catalog(_write_doc(tmp_path, doc))
    assert catalog.version == 1
    # The EXACT id set, order-pinned.
    assert [t["id"] for t in catalog.tasks] == list(SHIPPED_CATALOG_IDS)
    by_id = {t["id"]: t for t in catalog.tasks}

    # Entry #1 — looked up BY ID.
    task = by_id["agent-browser-idle-timeout-2h"]
    assert task["type"] == "run-once"
    json_check, env_check = task["checks"]
    assert json_check["kind"] == "json_key"
    assert json_check["path"] == "~/.agent-browser/config.json"
    assert json_check["key"] == "idleTimeout"
    assert json_check["expected"] == "7200000"
    assert env_check == {
        "kind": "env_var",
        "name": "AGENT_BROWSER_IDLE_TIMEOUT_MS",
        "source": "daemon-env",
        "expected_present": True,
    }

    # Entry #2 — the read-only journald check-config task.
    journald = by_id["journald-vacuum-keep-1GiB"]
    assert journald["type"] == "check-config"
    assert len(journald["checks"]) == 1
    assert journald["checks"][0] == JOURNALD_ENTRY_CHECK
    # A check-config task NEVER mutates — it carries NO apply block.
    assert "apply" not in journald

    mtc.lint_catalog_for_secrets(catalog)  # no raise


def test_shipped_journald_entry_is_exactly_the_shipped_yaml_shape() -> None:
    """When the shipped file carries the journald entry, the REAL file is
    pinned to the merged shape: EXACTLY the two known-good ids in order,
    and the journald entry is EXACTLY the shipped-YAML shape (a
    check-config task with exactly one ini check and NO apply block).

    On a tree whose shipped file does not yet carry the journald entry
    (the entry ships with the journald task module) the first half is
    vacuous and the second half is covered by
    test_merged_catalog_shape_loads_clean above.
    """
    catalog = mtc.load_catalog()
    ids = [t["id"] for t in catalog.tasks]
    by_id = {t["id"]: t for t in catalog.tasks}
    journald = by_id.get("journald-vacuum-keep-1GiB")
    if journald is None:
        # The journald entry does not ship on this tree yet: the shipped
        # file must still be EXACTLY the known-good ids it does ship, in
        # the known-good order.
        assert ids == [i for i in SHIPPED_CATALOG_IDS if i in ids]
        return
    # The journald entry ships: the REAL file carries EXACTLY the two
    # known-good ids, in order.
    assert ids == list(SHIPPED_CATALOG_IDS)
    assert journald["type"] == "check-config"
    assert len(journald["checks"]) == 1
    assert journald["checks"][0] == JOURNALD_ENTRY_CHECK
    assert "apply" not in journald


def test_real_catalog_sha256_matches_raw_file_bytes() -> None:
    catalog = mtc.load_catalog()
    raw = catalog.path.read_bytes()
    assert catalog.sha256 == hashlib.sha256(raw).hexdigest()


def test_real_catalog_validate_and_lint_idempotent() -> None:
    """Both exported validators re-run clean on the loaded catalog."""
    catalog = mtc.load_catalog()
    assert mtc.validate_catalog(catalog) is None
    assert mtc.lint_catalog_for_secrets(catalog) is None


def test_real_catalog_prose_documenting_the_rule_passes() -> None:
    """The shipped description contains the WORD 'secret' (it documents
    the no-secrets rule) and still passes — prose is exempt from the
    name-shape scan by design."""
    catalog = mtc.load_catalog()
    by_id = {t["id"]: t for t in catalog.tasks}
    assert "secret" in by_id["agent-browser-idle-timeout-2h"]["description"]
    mtc.lint_catalog_for_secrets(catalog)  # no raise


def test_long_kebab_task_id_is_not_a_false_positive(tmp_path: Path) -> None:
    """A >=32 char kebab id is prose, not a credential — an id composed
    ONLY of the OLD charset's characters ([a-z0-9-]) keeps the original
    value-scan exemption (the id space is NOT narrowed)."""
    doc = _base_doc()
    doc["tasks"][0]["id"] = "enable-agent-browser-idle-timeout-two-hours"
    mtc.load_catalog(_write_doc(tmp_path, doc))  # no raise


def test_short_kebab_task_id_loads_clean(tmp_path: Path) -> None:
    """A normal-length kebab id is still prose, not a credential, and
    loads clean."""
    doc = _base_doc()
    doc["tasks"][0]["id"] = "agent-browser-idle-timeout-2h"
    mtc.load_catalog(_write_doc(tmp_path, doc))  # no raise


# --- mandatory negative controls: planted secret material -------------------


def test_planted_provider_key_rejected_and_not_echoed(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0]["checks"][0]["expected"] = PLANTED_PROVIDER_KEY
    message = _expect_load_error(
        tmp_path,
        doc,
        "tasks[0].checks[0].expected",
        "provider api key",
    )
    assert PLANTED_PROVIDER_KEY not in message  # never echoed back


def test_planted_sha256_hex_rejected_and_not_echoed(tmp_path: Path) -> None:
    """A bare sha256 digest (64 hex) in an apply value is rejected —
    'NO hash of a secret, not even a sha256 digest'."""
    doc = _base_doc()
    doc["tasks"][0]["apply"]["value"] = PLANTED_SHA256_HEX
    message = _expect_load_error(
        tmp_path, doc, "tasks[0].apply.value", "opaque 32+ char run"
    )
    assert PLANTED_SHA256_HEX not in message


def test_planted_sha256_hex_in_expected_rejected(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0]["checks"][1]["expected"] = PLANTED_SHA256_HEX
    message = _expect_load_error(
        tmp_path, doc, "tasks[0].checks[1].expected"
    )
    assert PLANTED_SHA256_HEX not in message


def test_planted_pem_block_rejected(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0]["description"] = (
        "load " + PLANTED_PEM_HEADER + " from somewhere"
    )
    _expect_load_error(
        tmp_path, doc, "tasks[0].description", "private key block"
    )


def test_planted_url_credentials_rejected_and_not_echoed(
    tmp_path: Path,
) -> None:
    doc = _base_doc()
    doc["tasks"][0]["title"] = "check " + PLANTED_URL_CREDS
    message = _expect_load_error(
        tmp_path, doc, "tasks[0].title", "embedded credentials"
    )
    assert "planted-password" not in message


def test_secret_named_key_path_rejected(tmp_path: Path) -> None:
    """Rule (a): an ADDRESSING field may not name secret material."""
    doc = _base_doc()
    doc["tasks"][0]["checks"][0]["key"] = "database.password"
    message = _expect_load_error(
        tmp_path, doc, "tasks[0].checks[0].key"
    )
    # The NAME text itself is echoed (a name is not a secret value).
    assert "database.password" in message


def test_secret_named_env_var_rejected(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0]["checks"][1]["name"] = "GITHUB_TOKEN"
    _expect_load_error(tmp_path, doc, "tasks[0].checks[1].name")


def test_secret_named_path_rejected(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0]["checks"][0]["path"] = "~/.aws/credentials.json"
    _expect_load_error(tmp_path, doc, "tasks[0].checks[0].path")


def test_lint_standalone_on_hand_built_catalog(tmp_path: Path) -> None:
    """The delivery module's reuse contract: lint_catalog_for_secrets
    runs on a hand-built Catalog without load_catalog."""
    planted = _base_doc()["tasks"][0]
    planted["checks"][0]["expected"] = PLANTED_PROVIDER_KEY
    catalog = mtc.Catalog(
        version=1,
        path=tmp_path / "hand-built.yaml",
        tasks=(planted,),
        sha256="0" * 64,
    )
    with pytest.raises(mtc.CatalogError) as excinfo:
        mtc.lint_catalog_for_secrets(catalog)
    assert "tasks[0].checks[0].expected" in str(excinfo.value)


# --- mandatory negative controls: schema violations -------------------------


def test_duplicate_task_id_rejected(tmp_path: Path) -> None:
    doc = _base_doc()
    dupe = dict(doc["tasks"][0])
    dupe["title"] = "second task, same id"
    doc["tasks"].append(dupe)
    _expect_load_error(
        tmp_path, doc, "tasks[1].id", "duplicate task id"
    )


def test_unknown_task_type_rejected(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0]["type"] = "monthly"
    _expect_load_error(tmp_path, doc, "type", "monthly")


def test_empty_checks_list_rejected(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0]["checks"] = []
    _expect_load_error(tmp_path, doc, "checks")


def test_missing_checks_rejected(tmp_path: Path) -> None:
    doc = _base_doc()
    del doc["tasks"][0]["checks"]
    _expect_load_error(tmp_path, doc, "checks")


def test_unknown_check_kind_rejected(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0]["checks"][0]["kind"] = "file_exists"
    _expect_load_error(tmp_path, doc, "kind", "file_exists")


def test_check_is_not_a_mapping_rejected(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0]["checks"][0] = "json_key"
    _expect_load_error(tmp_path, doc, "checks[0]")


def test_env_var_lowercase_name_rejected(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0]["checks"][1]["name"] = "agent_browser_flag"
    _expect_load_error(tmp_path, doc, "name")


def test_unit_environment_requires_unit_rejected(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0]["checks"][1] = {
        "kind": "env_var",
        "name": "UNIT_FIXTURE_FLAG",
        "source": "unit-environment",
    }
    _expect_load_error(tmp_path, doc, "unit")


def test_env_file_requires_path_rejected(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0]["checks"][1] = {
        "kind": "env_var",
        "name": "UNIT_FIXTURE_FLAG",
        "source": "env-file",
    }
    _expect_load_error(tmp_path, doc, "path")


def test_unknown_env_source_rejected(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0]["checks"][1]["source"] = "process-env-2"
    _expect_load_error(tmp_path, doc, "source")


def test_env_var_expected_must_be_str_or_null(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0]["checks"][1]["expected"] = True
    _expect_load_error(tmp_path, doc, "expected")


def test_expected_present_must_be_bool(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0]["checks"][0]["expected_present"] = "yes"
    _expect_load_error(tmp_path, doc, "expected_present")


def test_expected_present_absent_is_valid(tmp_path: Path) -> None:
    """The engine applies the documented default (True); the loader
    accepts the field's absence without rewriting the file's dicts."""
    doc = _base_doc()
    del doc["tasks"][0]["checks"][0]["expected_present"]
    catalog = mtc.load_catalog(_write_doc(tmp_path, doc))
    assert "expected_present" not in catalog.tasks[0]["checks"][0]


def test_json_key_expected_must_be_scalar(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0]["checks"][0]["expected"] = {"nested": "map"}
    _expect_load_error(tmp_path, doc, "expected")


def test_dotted_key_with_empty_segment_rejected(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0]["checks"][0]["key"] = "a..b"
    _expect_load_error(tmp_path, doc, "key")


def test_bad_task_id_shapes_rejected(tmp_path: Path) -> None:
    for bad_id in ("Bad_ID", "ab", "-starts-dash", "has space"):
        doc = _base_doc()
        doc["tasks"][0]["id"] = bad_id
        _expect_load_error(tmp_path, doc, "id")


def test_empty_title_rejected(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0]["title"] = "   "
    _expect_load_error(tmp_path, doc, "title")


def test_apply_on_check_config_task_rejected(tmp_path: Path) -> None:
    """A check-config task NEVER mutates — apply is run-once-only."""
    doc = _base_doc()
    doc["tasks"][0]["type"] = "check-config"
    _expect_load_error(tmp_path, doc, "check-config task NEVER mutates")


def test_apply_unknown_kind_rejected(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0]["apply"]["kind"] = "env_write"
    _expect_load_error(tmp_path, doc, "kind")


def test_apply_missing_value_rejected(tmp_path: Path) -> None:
    doc = _base_doc()
    del doc["tasks"][0]["apply"]["value"]
    _expect_load_error(tmp_path, doc, "value")


def test_unknown_task_field_rejected(tmp_path: Path) -> None:
    """Strict schema: a `done` marker must never ride in the catalog —
    done-ness lives in the ledger, NEVER in this file."""
    doc = _base_doc()
    doc["tasks"][0]["done"] = True
    _expect_load_error(tmp_path, doc, "unknown field", "done")


def test_unknown_field_inside_check_rejected(tmp_path: Path) -> None:
    """The HARD RULE at schema level: a check carries no mutating shape."""
    doc = _base_doc()
    doc["tasks"][0]["checks"][0]["apply"] = {"kind": "json_key_write"}
    _expect_load_error(
        tmp_path, doc, "tasks[0].checks[0]", "unknown field"
    )


def test_unknown_top_level_field_rejected(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["runs"] = []
    _expect_load_error(tmp_path, doc, "unknown top-level field")


def test_multiple_issues_reported_together(tmp_path: Path) -> None:
    """The fail-soft collector names EVERY problem in one refusal."""
    doc = _base_doc()
    doc["tasks"][0]["type"] = "monthly"
    doc["tasks"][0]["checks"] = []
    message = _expect_load_error(tmp_path, doc, "monthly", "checks")
    assert "\n  - " in message


# --- container-level failures -----------------------------------------------


def test_missing_file_rejected(tmp_path: Path) -> None:
    with pytest.raises(mtc.CatalogError, match="unreadable"):
        mtc.load_catalog(tmp_path / "absent.yaml")


def test_bad_yaml_rejected(tmp_path: Path) -> None:
    path = tmp_path / "broken.yaml"
    path.write_text("tasks: [unclosed", encoding="utf-8")
    with pytest.raises(mtc.CatalogError, match="YAML parse failed"):
        mtc.load_catalog(path)


def test_non_mapping_top_level_rejected(tmp_path: Path) -> None:
    path = tmp_path / "scalar.yaml"
    path.write_text("just a string", encoding="utf-8")
    with pytest.raises(mtc.CatalogError, match="mapping"):
        mtc.load_catalog(path)


def test_missing_version_rejected(tmp_path: Path) -> None:
    doc = _base_doc()
    del doc["version"]
    _expect_load_error(tmp_path, doc, "version")


def test_unsupported_version_rejected(tmp_path: Path) -> None:
    """This reader refuses a version it does not understand rather than
    silently misinterpreting new fields."""
    doc = _base_doc()
    doc["version"] = 2
    _expect_load_error(tmp_path, doc, "version", "1")


def test_boolean_version_rejected(tmp_path: Path) -> None:
    """True == 1 in Python — the bool guard must not let it through."""
    doc = _base_doc()
    doc["version"] = True
    _expect_load_error(tmp_path, doc, "version")


def test_task_not_a_mapping_rejected(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0] = "a task"
    _expect_load_error(tmp_path, doc, "tasks[0]")


def test_tasks_not_a_list_rejected(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"] = {"id": "not-a-list"}
    _expect_load_error(tmp_path, doc, "tasks")


def test_explicit_path_override_reads_given_file(
    tmp_path: Path,
) -> None:
    real = mtc.default_catalog_path()
    copy_path = tmp_path / "catalog-copy.yaml"
    shutil.copyfile(real, copy_path)
    catalog = mtc.load_catalog(copy_path)
    assert catalog.path == copy_path
    assert catalog.sha256 == mtc.load_catalog(real).sha256


# --- path fork + dataclass contract -----------------------------------------


def test_default_catalog_path_source_tree_shape() -> None:
    path = mtc.default_catalog_path()
    # daemon/services/maintenance_task_catalog.py → parents[2] = repo root
    assert path == Path(mtc.__file__).resolve().parents[2] / mtc.CATALOG_RELPATH
    assert path.name == "one-time-tasks.yaml"
    assert path.parent.name == "maintenancer"
    assert path.parent.parent.name == "agents"
    assert path.is_file()  # the catalog ships in the tree


def test_default_catalog_path_frozen_shape(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_bin = tmp_path / "releases" / "v9.9.9"
    fake_bin.mkdir(parents=True)
    fake_exe = fake_bin / "ensemble-prod"
    fake_exe.write_bytes(b"")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(fake_exe))
    assert mtc.default_catalog_path() == (
        fake_bin / "agents" / "maintenancer" / "one-time-tasks.yaml"
    )


def test_default_catalog_path_source_tree_when_not_frozen(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "frozen", False, raising=False)
    assert "agents/maintenancer" in str(mtc.default_catalog_path())


def test_catalog_dataclass_is_frozen_with_pinned_fields() -> None:
    assert [f.name for f in fields(mtc.Catalog)] == [
        "version",
        "path",
        "tasks",
        "sha256",
    ]
    catalog = mtc.load_catalog()
    with pytest.raises(FrozenInstanceError):
        catalog.version = 2  # type: ignore[misc]
    assert isinstance(catalog.tasks, tuple)  # plain dicts, no custom classes
    assert all(isinstance(t, dict) for t in catalog.tasks)


# --- pid / pidfile selector pins (F1 fix round 2) ---------------------------


def _with_env_check_selector(selector: dict) -> dict:
    """The base doc with `selector` merged into the env_var check."""
    doc = _base_doc()
    doc["tasks"][0]["checks"][1] = {
        **doc["tasks"][0]["checks"][1],
        **selector,
    }
    return doc


def test_env_check_pid_accepted(tmp_path) -> None:
    """A check carrying a positive int `pid` loads clean."""
    catalog = mtc.load_catalog(
        _write_doc(tmp_path, _with_env_check_selector({"pid": 3217783}))
    )
    check = catalog.tasks[0]["checks"][1]
    assert check["pid"] == 3217783


def test_env_check_pidfile_accepted(tmp_path) -> None:
    """A check carrying a str `pidfile` loads clean."""
    catalog = mtc.load_catalog(
        _write_doc(tmp_path, _with_env_check_selector({"pidfile": "/tmp/x.pid"}))
    )
    check = catalog.tasks[0]["checks"][1]
    assert check["pidfile"] == "/tmp/x.pid"


def test_env_check_pid_and_pidfile_together_rejected(tmp_path) -> None:
    """pid and pidfile are MUTUALLY EXCLUSIVE — the error names BOTH."""
    _expect_load_error(
        tmp_path,
        _with_env_check_selector({"pid": 3217783, "pidfile": "/tmp/x.pid"}),
        "pid",
        "pidfile",
        "mutually exclusive",
    )


def test_env_check_pid_must_be_int(tmp_path) -> None:
    _expect_load_error(
        tmp_path,
        _with_env_check_selector({"pid": "abc"}),
        "pid",
        "positive int",
    )


def test_env_check_pid_must_be_positive(tmp_path) -> None:
    _expect_load_error(
        tmp_path,
        _with_env_check_selector({"pid": -1}),
        "pid",
        "positive int",
    )


def test_shipped_catalog_carries_no_pid_selector() -> None:
    """The shipped catalog still loads clean and carries NO pid selector
    (a pid is volatile; the explicit selector is the operator's tool)."""
    catalog = mtc.load_catalog()
    by_id = {t["id"]: t for t in catalog.tasks}
    env_check = by_id["agent-browser-idle-timeout-2h"]["checks"][1]
    assert "pid" not in env_check
    assert "pidfile" not in env_check


# --- ini check kind (fence 1) ------------------------------------------------


def test_ini_check_kind_accepted(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0]["checks"] = [
        {
            "kind": "ini",
            "path": "/etc/systemd/journald.conf",
            "section": "Journal",
            "key": "SystemMaxUse",
            "expected": "1G",
            "expected_present": True,
        }
    ]
    catalog = mtc.load_catalog(_write_doc(tmp_path, doc))
    by_id = {t["id"]: t for t in catalog.tasks}
    assert by_id["unit-fixture-task"]["checks"][0]["kind"] == "ini"


def test_ini_check_without_section_accepted(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0]["checks"] = [
        {"kind": "ini", "path": "/tmp/x.ini", "key": "k", "expected": "v"}
    ]
    mtc.load_catalog(_write_doc(tmp_path, doc))  # no raise


def test_ini_check_unknown_field_rejected(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0]["checks"] = [
        {"kind": "ini", "path": "/tmp/x.ini", "key": "k", "unexpected": "v"}
    ]
    _expect_load_error(tmp_path, doc, "tasks[0].checks[0]", "unknown field")


def test_ini_check_path_must_be_non_empty_str(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0]["checks"] = [{"kind": "ini", "path": "", "key": "k"}]
    _expect_load_error(tmp_path, doc, "tasks[0].checks[0].path")


def test_ini_check_key_must_be_non_empty_str(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0]["checks"] = [{"kind": "ini", "path": "/tmp/x.ini", "key": ""}]
    _expect_load_error(tmp_path, doc, "tasks[0].checks[0].key")


def test_ini_check_section_must_be_non_empty_str_when_present(
    tmp_path: Path,
) -> None:
    for bad in ("", 42):
        doc = _base_doc()
        doc["tasks"][0]["checks"] = [
            {"kind": "ini", "path": "/tmp/x.ini", "key": "k", "section": bad}
        ]
        _expect_load_error(tmp_path, doc, "tasks[0].checks[0].section")


def test_ini_check_expected_must_be_scalar_or_null(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0]["checks"] = [
        {"kind": "ini", "path": "/tmp/x.ini", "key": "k", "expected": {"a": "b"}}
    ]
    _expect_load_error(tmp_path, doc, "tasks[0].checks[0].expected")


def test_ini_check_expected_present_must_be_bool(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0]["checks"] = [
        {"kind": "ini", "path": "/tmp/x.ini", "key": "k", "expected_present": "yes"}
    ]
    _expect_load_error(tmp_path, doc, "tasks[0].checks[0].expected_present")


# --- relaxed task-id charset + id secret-shape guard (fence 2) --------------


def test_task_id_allows_uppercase_after_first_char(tmp_path: Path) -> None:
    """The exact id from the journald task uses upper-case G/B."""
    doc = _base_doc()
    doc["tasks"][0]["id"] = "journald-vacuum-keep-1GiB"
    mtc.load_catalog(_write_doc(tmp_path, doc))  # no raise


def test_task_id_rejects_leading_uppercase(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0]["id"] = "Journald-vacuum-keep-1GiB"
    _expect_load_error(tmp_path, doc, "tasks[0].id")


def test_task_id_rejects_underscore(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0]["id"] = "unit_fixture_task"
    _expect_load_error(tmp_path, doc, "tasks[0].id")


def test_task_id_rejects_too_short(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0]["id"] = "ab"
    _expect_load_error(tmp_path, doc, "tasks[0].id")


def test_task_id_rejects_space(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0]["id"] = "has space"
    _expect_load_error(tmp_path, doc, "tasks[0].id")


def test_old_charset_task_id_is_exempt_from_the_value_scan(
    tmp_path: Path,
) -> None:
    """An id composed ONLY of the OLD charset's characters ([a-z0-9-])
    keeps the ORIGINAL value-scan exemption: by construction it cannot
    encode base64-class material, so the id space is NOT narrowed."""
    doc = _base_doc()
    doc["tasks"][0]["id"] = "sk-" + "0123456789abcdef" * 3
    mtc.load_catalog(_write_doc(tmp_path, doc))  # no raise


def test_uppercase_task_id_provider_key_shaped_rejected(
    tmp_path: Path,
) -> None:
    """The relaxation admits upper-case letters, so an id that carries
    one IS value-scanned in full: a provider-key-shaped id is refused and
    the value is never echoed back."""
    doc = _base_doc()
    doc["tasks"][0]["id"] = "sk-" + "AbCdEfGhIjKlMnOpQrStUvWx"
    message = _expect_load_error(
        tmp_path, doc, "tasks[0].id", "provider api key"
    )
    assert "AbCdEfGhIjKlMnOpQrStUvWx" not in message


def test_uppercase_task_id_opaque_run_rejected(tmp_path: Path) -> None:
    """A long id carrying upper-case material trips the opaque 32+ run
    rule — and the value is never echoed back."""
    doc = _base_doc()
    doc["tasks"][0]["id"] = "journald-vacuum-keep-1GiB-checkConfig"
    message = _expect_load_error(
        tmp_path, doc, "tasks[0].id", "opaque 32+ char run"
    )
    assert "checkConfig" not in message

def test_short_kebab_task_id_loads_clean(tmp_path: Path) -> None:
    doc = _base_doc()
    doc["tasks"][0]["id"] = "agent-browser-idle-timeout-2h"
    mtc.load_catalog(_write_doc(tmp_path, doc))  # no raise
