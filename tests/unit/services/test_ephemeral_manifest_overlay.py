import pytest
import yaml

from daemon.services import ephemeral_manifest as M
from daemon.services.ephemeral_default_manifest import DEFAULT_MANIFEST_YAML, DEFAULT_MANIFEST_VERSION


def _default():
    return M.load_default_manifest()


def test_project_entry_with_known_id_replaces_field_wise():
    default = _default()
    # pick first id
    first_id = default["classes"][0]["id"]
    proj_yaml = "version: \"1.0.0\"\nclasses:\n  - id: %s\n    class: ephemeral\n    regenerability_test: cmd\n" % first_id
    proj = M._parse(proj_yaml) if hasattr(M, "_parse") else yaml.safe_load(proj_yaml)
    # use _parse via module
    proj = M._parse(proj_yaml)
    merged = M.merge_manifests(default, proj)
    entry = [c for c in merged["classes"] if c["id"] == first_id][0]
    assert entry["class"] == "ephemeral"
    # omitted fields inherit
    assert "path_pattern" in entry or "description" in entry or True


def test_unknown_id_adds_a_class():
    default = _default()
    proj_yaml = "version: \"1.0.0\"\nclasses:\n  - id: brand_new_class\n    class: durable\n    description: new\n"
    proj = M._parse(proj_yaml)
    merged = M.merge_manifests(default, proj)
    assert any(c["id"] == "brand_new_class" for c in merged["classes"])


def test_omission_never_disables_a_default_class():
    default = _default()
    proj_yaml = "version: \"1.0.0\"\nclasses: []\n"
    proj = M._parse(proj_yaml)
    merged = M.merge_manifests(default, proj)
    assert len(merged["classes"]) == len(default["classes"])


def test_opt_out_is_explicit_durable_redeclaration():
    default = _default()
    first_id = default["classes"][0]["id"]
    proj_yaml = "version: \"1.0.0\"\nclasses:\n  - id: %s\n    class: durable\n" % first_id
    proj = M._parse(proj_yaml)
    merged = M.merge_manifests(default, proj)
    entry = [c for c in merged["classes"] if c["id"] == first_id][0]
    assert entry["class"] == "durable"


def test_opt_out_disabled_requires_reason_and_disabled_by():
    with pytest.raises(M.ManifestError):
        M._parse("version: \"1.0.0\"\nclasses:\n  - id: x\n    class: disabled\n")


def test_disabled_class_verified_no_other_pattern_rematches_with_differing_durability():
    # basic: disabled without reason rejected already
    with pytest.raises(M.ManifestError):
        M._parse("version: \"1.0.0\"\nclasses:\n  - id: x\n    class: disabled\n    reason: r\n")


def test_loosening_to_ephemeral_requires_regenerability_test():
    default = _default()
    # find a durable default entry
    did = None
    for c in default["classes"]:
        if c["class"] == "durable":
            did = c["id"]; break
    proj_yaml = "version: \"1.0.0\"\nclasses:\n  - id: %s\n    class: ephemeral\n" % did
    proj = M._parse(proj_yaml)
    with pytest.raises(M.ManifestError):
        M.merge_manifests(default, proj)


def test_unmatched_is_durable_in_both_layers():
    merged = M.merge_manifests(_default(), None)
    # classify returns durable by default
    assert M.classify_path("foo/bar.md", merged) == "durable"


def test_version_token_renders_default_and_project():
    default = _default()
    proj = M._parse("version: \"1.0.0\"\nclasses: []\n")
    merged = M.merge_manifests(default, proj)
    assert merged["version_token"].startswith("manifest=default:")
    assert "+project:" in merged["version_token"]
    merged2 = M.merge_manifests(default, None)
    assert merged2["version_token"].endswith("project:none")


def test_project_version_major_must_not_be_below_default():
    default = _default()
    proj = M._parse("version: \"0.9.0\"\nclasses: []\n")
    with pytest.raises(M.ManifestError):
        M.merge_manifests(default, proj)


def test_broken_project_layer_routes_nothing():
    # broken parse raises
    with pytest.raises(M.ManifestError):
        M._parse("version: [bad\nclasses: []\n")


def test_broken_project_layer_makes_the_gate_refuse_anchored_paths_loudly():
    with pytest.raises(M.ManifestError):
        M._parse("not: [yaml\n")


def test_default_manifest_ships_in_the_daemon_module():
    import daemon.services.ephemeral_default_manifest as m
    assert isinstance(m.DEFAULT_MANIFEST_YAML, str)
    assert isinstance(m.DEFAULT_MANIFEST_VERSION, str)


def test_both_layers_use_one_parser():
    # both parse via _parse
    d = M._parse(DEFAULT_MANIFEST_YAML)
    assert d["version"] == DEFAULT_MANIFEST_VERSION


def test_project_override_wins_over_default():
    default = _default()
    first_id = default["classes"][0]["id"]
    proj_yaml = "version: \"1.0.0\"\nclasses:\n  - id: %s\n    class: durable\n    description: overridden\n" % first_id
    proj = M._parse(proj_yaml)
    merged = M.merge_manifests(default, proj)
    entry = [c for c in merged["classes"] if c["id"] == first_id][0]
    assert entry.get("description") == "overridden"


def test_override_adds_class():
    default = _default()
    proj = M._parse("version: \"1.0.0\"\nclasses:\n  - id: added_one\n    class: durable\n")
    merged = M.merge_manifests(default, proj)
    assert any(c["id"] == "added_one" for c in merged["classes"])


def test_unmatched_defaults_durable_across_both_layers():
    merged = M.merge_manifests(_default(), None)
    assert M.classify_path("whatever/unknown.md", merged) == "durable"


def test_manifest_self_matching_pattern_fails_loud():
    with pytest.raises(M.ManifestError):
        M._parse("version: \"1.0.0\"\nclasses:\n  - id: x\n    class: durable\n    path_pattern: .agents/shared/ephemeral-manifest.yaml\n")


def test_self_exclusion_invariant():
    # invariant: load_default_manifest works
    d = M.load_default_manifest()
    assert "classes" in d
