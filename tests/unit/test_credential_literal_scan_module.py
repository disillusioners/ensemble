"""tests/unit/test_credential_literal_scan_module.py — the module-move
parity gate (Phase 4 T4.2 · design §6.2 · test-strategy §2.12).

THE MOVE UNDER PARITY: the credential classifier and the ``.ephemeral/``
second enumeration now live in ``daemon/services/credential_literal_scan.py``;
the pytest gate (``tests/unit/test_credential_literal_scan.py``) IMPORTS
from the module — ONE truth. This file pins the parity contract:

  * the nine ``PINNED_NET_SHAPES`` in the module are BYTE-IDENTICAL to the
    set the gate module used to carry (the FORMER literal set is frozen
    below — that copy IS the assertion anchor);
  * ``repo_root`` is a PARAMETER, not a module constant — the module can
    scan a checkout other than its own;
  * the ephemeral enumeration is MERGED, SOURCE-TAGGED, counted in
    SEPARATE census counters, and scanned FRESH on every call (including
    through the session-cached ``tree_scan``); the ``>1000`` non-vacuity
    assertion stays on the TRACKED set;
  * the nine-shape EPHEMERAL control + the NEGATIVE control (untracked,
    non-ephemeral scratch is NOT counted) run through the REAL
    ``scan_tree`` with the enumeration monkeypatch retargeted to the
    MODULE import (M-SWEEP-1's RED leg lives here).

DISCLOSURE (M8): the pinned known-credential DIGEST now SHIPS IN CODE —
in ``daemon/services/credential_literal_scan.py``, verbatim from the gate
it moved out of. It is a SHA-256 of the leaked credential, NOT the secret;
a digest cannot be reversed into the value. This file pins the same
digest list so the move cannot silently change what the pinned net
matches.
"""

from __future__ import annotations

import dataclasses
import inspect
import re
from pathlib import Path

import pytest

from daemon.services import credential_literal_scan as scan_module
from daemon.services.credential_literal_scan import (
    PINNED_CREDENTIAL_SHA256 as MODULE_PINNED,
    PINNED_NET_SHAPES as MODULE_SHAPES,
    classify as module_classify,
    ephemeral_files as module_ephemeral_files,
    scan_tree as module_scan_tree,
    tracked_files as module_tracked_files,
)

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
GATE_PATH = REPO_ROOT / "tests" / "unit" / "test_credential_literal_scan.py"
MODULE_PATH = REPO_ROOT / "daemon" / "services" / "credential_literal_scan.py"

# ── the FORMER literal set — frozen verbatim from the gate at the move ────
# Byte-for-byte the nine shapes ``tests/unit/test_credential_literal_scan.py``
# carried BEFORE the module move (HEAD bb19aef72). This copy is the parity
# anchor: the module's table must equal it exactly.
FORMER_SHAPES: tuple[tuple[str, str], ...] = (
    ("plain-assignment",       'PG_TEST_PASSWORD = "{v}"\n'),
    ("dict-key",               'cfg = {"password": "{v}"}\n'),
    ("url-query-param",        'url = "https://db.example.com/login?password={v}&mode=x"\n'),
    ("bare-kwarg",             'connect(host="h", password={v})\n'),
    ("env-style",              'POSTGRES_PASSWORD={v}\n'),
    ("env-var-read",           'pw = os.environ.get("PG_TEST_PASSWORD", "{v}")\n'),
    ("scheme-full-dsn",        'ENGINE_URL = "postgresql://ensemble:{v}@localhost:5432/ensemble_test"\n'),
    ("scheme-less-dsn",        'ENGINE_URL = "ensemble:{v}@localhost:5432/ensemble_test"\n'),
    ("keyword-elsewhere-dsn-on-other-lines",
     'password = "placeholder-not-a-credential"\n'
     'ENGINE_URL = "postgresql://ensemble:{v}@localhost:5432/ensemble_test"\n'
     'REPLICA_URL = "ensemble:{v}@replica:5432/ensemble_test"\n'),
)

# The FORMER pinned-digest list, frozen verbatim from the gate at the move.
# DISCLOSED per M8: a digest is not the secret and cannot be reversed into it.
FORMER_PINNED: tuple[str, ...] = (
    "8f4de5d2f2a08aa23572e840ad42caa28ed7750f905cbbc63f8a5311d7acb063",
)


# ═════════════════════════════════════════════════════════════════════════
# the parity anchor
# ═════════════════════════════════════════════════════════════════════════
def test_module_shapes_equal_the_test_former_literal_set():
    """The nine ``PINNED_NET_SHAPES`` in the daemon module are BYTE-IDENTICAL
    to the set the gate module used to carry — the parity proof that the
    module move changed nothing behavioural.

    DISCLOSURE (M8): the PINNED known-credential digest below (and in the
    module) SHIPS IN CODE — it is a SHA-256 of the leaked credential, not
    the secret; a digest cannot be reversed into the value. The former
    digest list is pinned here the same way so the move cannot silently
    change what the pinned net matches.
    """
    assert MODULE_SHAPES == FORMER_SHAPES, (
        "the module's PINNED_NET_SHAPES drifted from the gate's former "
        "literal set — the move is no longer behaviour-preserving"
    )
    assert isinstance(MODULE_SHAPES, tuple) and len(MODULE_SHAPES) == 9
    assert all(
        isinstance(name, str) and isinstance(tpl, str) and "{v}" in tpl
        for name, tpl in MODULE_SHAPES
    ), "a shape template lost its {v} value slot"
    assert MODULE_PINNED == FORMER_PINNED, (
        "the module's PINNED_CREDENTIAL_SHA256 drifted from the pinned list"
    )
    assert len(FORMER_PINNED[0]) == 64 and all(
        c in "0123456789abcdef" for c in FORMER_PINNED[0]
    )


def test_test_imports_the_classifier_from_the_daemon_module():
    """ONE truth: the gate imports the classifier from the daemon module
    and no longer carries (re-defines) any of it."""
    gate_src = GATE_PATH.read_text(encoding="utf-8")
    assert "from daemon.services.credential_literal_scan import" in gate_src
    assert "from daemon.services import credential_literal_scan" in gate_src
    for pattern in (
        r"^PINNED_NET_SHAPES\s*[:=]",
        r"^TOKEN\s*=",
        r"^TOKEN_RE\s*=",
        r"^PINNED_CREDENTIAL_SHA256\s*=",
        r"^def classify\(",
        r"^def scan_text\(",
        r"^def scan_tree\(",
        r"^def tracked_files\(",
        r"^def tree_scan\(",
        r"^def password_candidates\(",
        r"^def scan_tree_for_pinned_credentials\(",
        r"^class TreeScan\b",
        r"^_TREE_SCAN\b",
    ):
        assert re.search(pattern, gate_src, re.M) is None, (
            f"the gate re-defines {pattern!r} locally — the truth is doubled"
        )


def test_module_exposes_the_public_function_names():
    """M8: the module's public API is pinned by NAME, so the daemon and the
    gate call the SAME functions."""
    for name in (
        "classify",
        "find_occurrences",
        "scan_text",
        "tracked_files",
        "ephemeral_files",
        "scan_tree",
        "tree_scan",
        "password_candidates",
        "digest_of",
        "find_pinned_credential_hits",
        "scan_tree_for_pinned_credentials",
        "SourceTagged",
        "TreeScan",
        "PINNED_NET_SHAPES",
        "PINNED_CREDENTIAL_SHA256",
        "TOKEN",
    ):
        assert hasattr(scan_module, name), f"the module no longer exposes {name}"
    # the classifier carries the pinned net's contracted shapes as its
    # keyword-only default (M8) — and it is THE pinned table object
    assert module_classify.__kwdefaults__.get("shapes") is MODULE_SHAPES, (
        "classify's shapes default is not the pinned PINNED_NET_SHAPES table"
    )


def test_repo_root_is_a_parameter_not_a_module_constant(tmp_path, monkeypatch):
    """M8: the location-derived module-level ``REPO_ROOT`` is retired —
    every tree-level function takes ``repo_root: Path``, and the module
    can scan a checkout OTHER than its own."""
    module_src = MODULE_PATH.read_text(encoding="utf-8")
    assert re.search(r"^REPO_ROOT\s*=", module_src, re.M) is None, (
        "the module carries a root constant — repo_root must be a PARAMETER"
    )
    for fn in (
        scan_module.tracked_files,
        scan_module.scan_tree,
        scan_module.tree_scan,
        scan_module.scan_tree_for_pinned_credentials,
        scan_module.ephemeral_files,
    ):
        params = inspect.signature(fn).parameters
        assert "repo_root" in params, f"{fn.__name__} lost the repo_root parameter"
        assert params["repo_root"].default is inspect.Parameter.empty, (
            f"{fn.__name__}'s repo_root must be required, not defaulted"
        )
    # FUNCTIONAL: the parameterised module scans a FOREIGN root — a tmp
    # directory that is neither a git repo nor this checkout.
    body = 'PG_TEST_PASSWORD = "' + scan_module.TOKEN + '"\n'
    (tmp_path / "offender.py").write_text(body, encoding="utf-8")
    monkeypatch.setattr(scan_module, "tracked_files", lambda root: ["offender.py"])
    scan = module_scan_tree(tmp_path)
    assert scan.tracked_files == 1
    failures = scan.failures
    assert failures and failures[0].occ.path == "offender.py", (
        "the parameterised module failed to scan a foreign root"
    )


def test_control_monkeypatch_retargets_to_the_module(tmp_path, monkeypatch):
    """M8: the nine-shape control's ``tracked_files`` monkeypatch targets
    the MODULE's function — patching a local gate symbol is gone."""
    gate_src = GATE_PATH.read_text(encoding="utf-8")
    assert re.search(
        r'monkeypatch\.setattr\(\s*scan_module,\s*"tracked_files"', gate_src
    ), (
        "the gate's nine-shape control no longer patches the module's "
        "tracked_files — the retarget regressed"
    )
    assert re.search(r'monkeypatch\.setattr\(me, "tracked_files"', gate_src) is None, (
        "the gate still patches its own module object for tracked_files"
    )
    # FUNCTIONAL: the retargeted patch drives the REAL scan_tree.
    body = 'PG_TEST_PASSWORD = "' + scan_module.TOKEN + '"\n'
    (tmp_path / "offender.py").write_text(body, encoding="utf-8")
    monkeypatch.setattr(scan_module, "tracked_files", lambda root: ["offender.py"])
    scan = module_scan_tree(tmp_path)
    assert scan.tracked_files == 1
    assert scan.failures, "the real scan_tree missed the retargeted enumeration's offender"


def test_token_stays_parts_assembled():
    """M8: the TOKEN remains parts-assembled in the SHIPPED module — the
    literal must not appear contiguously in the source (the gate's
    own-source leg reads both files, so this file stays clean too)."""
    expected = "ensemble_" + "dev"
    assert scan_module.TOKEN == expected
    module_src = MODULE_PATH.read_text(encoding="utf-8")
    assert expected not in module_src, (
        "the module source carries the contiguous token literal"
    )
    assert '"ensemble_" + "dev"' in module_src, (
        "the parts-assembly line is gone from the module"
    )
    assert expected not in Path(__file__).read_text(encoding="utf-8"), (
        "this parity file carries the contiguous token literal"
    )


def test_pinned_digest_ships_in_code_and_is_disclosed():
    """M8: the pinned digest SHIPS IN CODE in the daemon module, and the
    disclosure is part of the contract (module docstring + this file's
    docstring): it is a SHA-256, not the secret."""
    assert scan_module.PINNED_CREDENTIAL_SHA256 == FORMER_PINNED
    module_src = MODULE_PATH.read_text(encoding="utf-8")
    assert FORMER_PINNED[0] in module_src, "the digest no longer ships in code"
    for needle in ("DISCLOSED", "not the secret", "SHA-256"):
        assert needle in module_src, f"the module's disclosure is missing: {needle!r}"


# ═════════════════════════════════════════════════════════════════════════
# the ephemeral second enumeration — merged, tagged, separate, fresh
# ═════════════════════════════════════════════════════════════════════════
def test_ephemeral_enumeration_is_merged_and_source_tagged(tmp_path, monkeypatch):
    """The SECOND enumeration is merged into ``scan_tree`` and its entries
    are SOURCE-TAGGED — a tracked file and an ``.ephemeral/`` file are
    both scanned in one walk, each stream keeping its own provenance."""
    (tmp_path / "tracked.py").write_text("doc = 'plain tracked file'\n", encoding="utf-8")
    offender = 'PG_TEST_PASSWORD = "' + scan_module.TOKEN + '"\n'
    eph = tmp_path / ".ephemeral" / "lane" / "scratch.py"
    eph.parent.mkdir(parents=True)
    eph.write_text(offender, encoding="utf-8")
    # the enumeration itself: repo-root-relative, the .ephemeral/ prefix kept
    rels = module_ephemeral_files(tmp_path)
    assert rels == [".ephemeral/lane/scratch.py"]
    tag = scan_module.SourceTagged(rels[0], "ephemeral")
    assert tag.rel == rels[0] and tag.source == "ephemeral"
    # the MERGE: the tracked stream monkeypatched to one file, the ephemeral
    # stream enumerated for real — BOTH classified in one walk
    monkeypatch.setattr(scan_module, "tracked_files", lambda root: ["tracked.py"])
    scan = module_scan_tree(tmp_path)
    assert scan.tracked_files == 1 and scan.ephemeral_files == 1
    eph_failures = [v for v in scan.failures if v.occ.path == rels[0]]
    assert eph_failures, "the ephemeral occurrence was not classified in the merged walk"
    assert eph_failures[0].reason.startswith("credential-governor")


def test_separate_census_counters(tmp_path, monkeypatch):
    """The ephemeral stream keeps its OWN census counters; ephemeral churn
    never moves the tracked census (and the fields are distinct)."""
    (tmp_path / "tracked.py").write_text("x = 1\n", encoding="utf-8")
    eph_dir = tmp_path / ".ephemeral"
    eph_dir.mkdir()
    (eph_dir / "a.md").write_text("scratch a\n", encoding="utf-8")
    monkeypatch.setattr(scan_module, "tracked_files", lambda root: ["tracked.py"])
    scan1 = module_scan_tree(tmp_path)
    assert (scan1.tracked_files, scan1.text_files) == (1, 1)
    assert (scan1.ephemeral_files, scan1.ephemeral_text_files) == (1, 1)
    # a second ephemeral file moves ONLY the ephemeral counters
    (eph_dir / "b.md").write_text("scratch b\n", encoding="utf-8")
    scan2 = module_scan_tree(tmp_path)
    assert (scan2.tracked_files, scan2.text_files) == (1, 1)
    assert (scan2.ephemeral_files, scan2.ephemeral_text_files) == (2, 2)
    # a binary ephemeral file counts as a file but not as a text file
    (eph_dir / "blob.bin").write_bytes(b"\x00\xff")
    scan3 = module_scan_tree(tmp_path)
    assert scan3.ephemeral_files == 3 and scan3.ephemeral_text_files == 2
    field_names = {f.name for f in dataclasses.fields(scan_module.TreeScan)}
    assert {"ephemeral_files", "ephemeral_text_files"} <= field_names


def test_ephemeral_scanned_fresh_each_call(tmp_path, monkeypatch):
    """The ephemeral set is scanned FRESH on every call — INCLUDING through
    the session-cached ``tree_scan``: adding an ephemeral file between
    calls changes the ephemeral census while the tracked census stays
    cached; a credential written into ``.ephemeral/`` mid-session is
    CAUGHT by the next cached walk."""
    (tmp_path / "tracked.py").write_text("x = 1\n", encoding="utf-8")
    eph_dir = tmp_path / ".ephemeral"
    eph_dir.mkdir()
    (eph_dir / "a.md").write_text("scratch a\n", encoding="utf-8")
    monkeypatch.setattr(scan_module, "tracked_files", lambda root: ["tracked.py"])
    fresh1 = module_scan_tree(tmp_path)
    assert fresh1.ephemeral_files == 1
    cached1 = scan_module.tree_scan(tmp_path)
    assert cached1.ephemeral_files == 1
    (eph_dir / "late.md").write_text("written mid-session\n", encoding="utf-8")
    fresh2 = module_scan_tree(tmp_path)
    cached2 = scan_module.tree_scan(tmp_path)
    assert fresh2.ephemeral_files == 2
    assert cached2.ephemeral_files == 2, (
        "the cached walk froze the ephemeral set — the cache must not go "
        "stale on the ephemeral enumeration"
    )
    assert cached2.tracked_files == cached1.tracked_files == 1, (
        "the tracked half lost its session cache"
    )
    (eph_dir / "late.md").write_text(
        'PG_TEST_PASSWORD = "' + scan_module.TOKEN + '"\n', encoding="utf-8"
    )
    cached3 = scan_module.tree_scan(tmp_path)
    assert cached3.failures, (
        "a mid-session ephemeral leak was missed by the cached walk — the "
        "freshness is load-bearing, not cosmetic"
    )


def test_more_than_1000_stays_on_the_tracked_set():
    """The ``>1000`` non-vacuity assertion stays on the TRACKED set — the
    gate asserts it on ``scan.tracked_files``, never on a combined count."""
    gate_src = GATE_PATH.read_text(encoding="utf-8")
    assert "scan.tracked_files > 1000" in gate_src, (
        "the gate census lost the tracked >1000 non-vacuity assertion"
    )
    assert re.search(
        r"ephemeral_files\s*\+\s*scan\.tracked_files\s*>\s*1000|"
        r"scan\.tracked_files\s*\+\s*scan\.ephemeral_files\s*>\s*1000",
        gate_src,
    ) is None, "the >1000 assertion was widened to the combined set"
    # FUNCTIONAL: the real tracked enumeration is the >1000 population
    tracked = module_tracked_files(REPO_ROOT)
    assert len(tracked) > 1000, f"tracked file set looks wrong: {len(tracked)}"
    assert isinstance(module_ephemeral_files(REPO_ROOT), list)


def test_ephemeral_assertion_predicate_is_enumeration_ran():
    """The ephemeral gate assertion is 'the enumeration RAN', NOT
    'count > 0' — a tree whose ``.ephemeral/`` is empty (e.g. a stage
    tree) is legitimate; the census must not demand ephemeral files."""
    gate_src = GATE_PATH.read_text(encoding="utf-8")
    assert re.search(r"scan\.ephemeral_files\s*>\s*0", gate_src) is None, (
        "the gate demands a non-empty ephemeral set — the predicate must be "
        "'the enumeration ran'"
    )
    assert "ephemeral files={scan.ephemeral_files}" in gate_src, (
        "the census no longer reports the ephemeral counters"
    )
    ran = module_ephemeral_files(REPO_ROOT)
    assert isinstance(ran, list), "the ephemeral enumeration did not run"


# ═════════════════════════════════════════════════════════════════════════
# the controls (T4.2) — through the REAL scan_tree, enumeration retargeted
# ═════════════════════════════════════════════════════════════════════════
class TestEphemeralEnumerationControls:
    """The nine-shape EPHEMERAL control + the NEGATIVE control.

    Both run through the REAL ``scan_tree`` with the tracked enumeration
    monkeypatched EMPTY on the MODULE import — the ephemeral stream is
    enumerated for real (the rglob under ``tmp/.ephemeral/``), so these
    legs prove the SECOND enumeration end-to-end. M-SWEEP-1: dropping the
    ephemeral enumeration REDs ``test_nine_shape_ephemeral_control`` while
    the tracked census stays UNCHANGED — that contrast is the point.
    """

    def test_nine_shape_ephemeral_control(self, tmp_path, monkeypatch):
        """The PINNED net must catch a pinned credential in each of the
        NINE enumerated shapes through the REAL ``scan_tree`` path when
        the file lives under ``.ephemeral/``."""
        secret = "SYNTH-" + "nine-shape-ephemeral-8c4d31"
        digest = scan_module.digest_of(secret)
        eph = tmp_path / ".ephemeral"
        pairs = []
        for name, template in MODULE_SHAPES:
            target = eph / (name + ".py")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(template.replace("{v}", secret), encoding="utf-8")
            pairs.append((name, ".ephemeral/" + name + ".py"))

        real_pin = scan_module.PINNED_CREDENTIAL_SHA256
        monkeypatch.setattr(scan_module, "tracked_files", lambda root: [])
        monkeypatch.setattr(scan_module, "PINNED_CREDENTIAL_SHA256", (digest,))
        monkeypatch.setattr(scan_module, "_TREE_SCAN_CACHE", {})

        scan = module_scan_tree(tmp_path)
        hits = scan.pinned_hits
        # the tracked census is EMPTY and UNCHANGED by the ephemeral stream
        assert scan.tracked_files == 0
        assert (scan.ephemeral_files, scan.ephemeral_text_files) == (9, 9)
        missing = [name for name, rel in pairs if not any(h[0] == rel for h in hits)]
        assert not missing, "missing: " + repr(missing)
        assert all(h[3] == digest for h in hits), (
            "a reported hit does not carry the injected digest: "
            + repr([(h[0], h[3]) for h in hits])
        )
        # scheme-full's reason starts with "uri-userinfo"
        sf_rel = dict(pairs)["scheme-full-dsn"]
        sf_hits = [h for h in hits if h[0] == sf_rel]
        assert sf_hits and sf_hits[0][2].startswith("uri-userinfo"), (
            "scheme-full-dsn reason does not start with uri-userinfo: "
            + repr(sf_hits)
        )
        # scheme-less's reason starts with "userinfo-password"
        sl_rel = dict(pairs)["scheme-less-dsn"]
        sl_hits = [h for h in hits if h[0] == sl_rel]
        assert sl_hits and sl_hits[0][2].startswith("userinfo-password"), (
            "scheme-less-dsn reason does not start with userinfo-password: "
            + repr(sl_hits)
        )
        # keyword-elsewhere file has >=2 hits (BOTH DSN lines harvested)
        ke_rel = dict(pairs)["keyword-elsewhere-dsn-on-other-lines"]
        ke_hits = [h for h in hits if h[0] == ke_rel]
        assert len(ke_hits) >= 2, (
            "keyword-elsewhere file did not harvest both DSN lines: "
            + repr(ke_hits)
        )
        # NEGATIVE: the real pin list is not invented against
        monkeypatch.setattr(scan_module, "PINNED_CREDENTIAL_SHA256", real_pin)
        hits2 = module_scan_tree(tmp_path).pinned_hits
        assert len(hits2) == 0, (
            "widened admission invented a hit on the real pin list: " + repr(hits2)
        )

    def test_negative_control_untracked_non_ephemeral_not_counted(
        self, tmp_path, monkeypatch
    ):
        """The SAME nine shapes written to an untracked, NON-ephemeral
        scratch path are NOT counted — the non-vacuity proof that the scan
        scope is the ENUMERATION, not 'everything on disk'. The contrast
        file under ``.ephemeral/`` IS the only thing counted."""
        secret = "SYNTH-" + "untracked-scratch-2e9b47"
        digest = scan_module.digest_of(secret)
        scratch = tmp_path / "untracked-scratch"
        for name, template in MODULE_SHAPES:
            target = scratch / (name + ".py")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(template.replace("{v}", secret), encoding="utf-8")
        # ...and the SAME offending bytes under .ephemeral/ ARE caught
        eph = tmp_path / ".ephemeral"
        eph.mkdir(parents=True, exist_ok=True)
        (eph / "one-shape.py").write_text(
            MODULE_SHAPES[0][1].replace("{v}", secret), encoding="utf-8"
        )
        monkeypatch.setattr(scan_module, "tracked_files", lambda root: [])
        monkeypatch.setattr(scan_module, "PINNED_CREDENTIAL_SHA256", (digest,))
        monkeypatch.setattr(scan_module, "_TREE_SCAN_CACHE", {})
        scan = module_scan_tree(tmp_path)
        assert scan.tracked_files == 0
        assert scan.ephemeral_files == 1, (
            "the ephemeral enumeration scope is wrong: "
            f"{scan.ephemeral_files} files"
        )
        counted = [h[0] for h in scan.pinned_hits]
        assert not any(h.startswith("untracked-scratch/") for h in counted), (
            "an untracked NON-ephemeral scratch file was counted — the scan "
            "leaked past its enumeration"
        )
        assert counted == [".ephemeral/one-shape.py"], (
            "the ephemeral contrast file was not the only counted file: "
            + repr(counted)
        )


def test_write_time_detector_precondition_is_met_but_still_deferred():
    """A3: the module move SATISFIES the write-time detector's precondition
    (the classifier is importable as daemon code) while the write-time
    refusal itself REMAINS A NAMED FOLLOW-UP — no daemon write-path module
    imports the sweep yet."""
    # precondition MET: the classifier lives in daemon/services/
    assert MODULE_PATH.parent.name == "services"
    assert MODULE_PATH.parent.parent.name == "daemon"
    # the deferral is real: the daemon WRITE path does not import the sweep
    for writer in (
        REPO_ROOT / "daemon" / "tools" / "filesystem.py",
        REPO_ROOT / "daemon" / "tools" / "view_write.py",
    ):
        src = writer.read_text(encoding="utf-8")
        assert "credential_literal_scan" not in src, (
            f"{writer.name} imports the sweep — the write-time refusal is no "
            "longer deferred; update this leg"
        )
