"""credential-literal scan gate — the tree-wide "no credential in a password
position" regression gate for the public repo.

THE CLASSIFIER LIVES IN THE DAEMON MODULE (M8 — ONE truth). Every detector,
enumerator and extractor this gate exercises is IMPORTED from
``daemon/services/credential_literal_scan.py``; this file carries ONLY the
gate legs — the controls and the tree-wide assertions — plus the
``repo_root`` this test SUPPLIES to the parameterised API (the module
carries no root constant of its own). The module's docstring carries the
full positional-detection contract (the PASSWORD / DB-NAME / PROSE rules,
the F1 / F2 false-positive guards, the PINNED digest check, the NINE
shapes, the admission / variant rules, and the fence discipline). The
parity proof that the module move changed nothing behavioural — plus the
nine-shape EPHEMERAL control and the NEGATIVE control — lives in
``tests/unit/test_credential_literal_scan_module.py``.

The gate now covers BOTH enumerations: the tracked tree (git ls-files)
AND the ephemeral tree (a fresh rglob under ``repo_root/.ephemeral/``,
separate census counters) — an ignored directory is no longer invisible
to the sweep (design §6.2).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from daemon.services import credential_literal_scan as scan_module
from daemon.services.credential_literal_scan import (
    PINNED_CREDENTIAL_SHA256,
    PINNED_NET_SHAPES,
    TOKEN,
    TOKEN_RE,
    classify,
    digest_of,
    ephemeral_files,
    find_pinned_credential_hits,
    password_candidates,
    scan_text,
    scan_tree,
    scan_tree_for_pinned_credentials,
    scan_tracked_tree,
    scan_tracked_tree_for_pinned_credentials,
    tracked_files,
    tree_scan,
)

# Repo root = this file at tests/unit/ → up three. The test SUPPLIES the
# root: the module's API takes ``repo_root`` as a PARAMETER (M8).
REPO_ROOT = Path(__file__).resolve().parent.parent.parent

# The repo-wide ini pins ``timeout = 30``; this gate walks the WHOLE tracked
# tree (18k files) twice, so it needs a longer budget of its own. The marker
# overrides the ini value for every test in this module.
pytestmark = pytest.mark.timeout(600)


# ===========================================================================
# Gate 1 — the token-purity gate: ZERO credential hits in the tracked tree
# ===========================================================================
class TestGate1NoCredentialLiteralInAPasswordPosition:
    def test_zero_credential_hits_across_the_tracked_tree(self):
        scan = scan_tracked_tree(REPO_ROOT)
        failures = scan.failures
        assert scan.tracked_files > 0, "the tracked file set is empty — the gate measured nothing"
        assert not failures, (
            "CREDENTIAL LITERAL LEAK — the dev password literal must not sit "
            f"in a PASSWORD position anywhere in the tracked tree; found "
            f"{len(failures)}:\n  " + "\n  ".join(v.where() for v in failures)
        )

    def test_scanned_population_census_is_visible(self):
        """A pass must say WHAT it measured."""
        scan = tree_scan(REPO_ROOT)
        print(
            f"[credential-census] tracked files={scan.tracked_files} "
            f"text files={scan.text_files} binary files skipped={scan.binary_files} "
            f"ephemeral files={scan.ephemeral_files} "
            f"ephemeral text files={scan.ephemeral_text_files} "
            f"token occurrences={scan.occurrences} "
            f"password hits={len(scan.failures)} db-name={len(scan.db_name_hits)} "
            f"prose={len(scan.prose_hits)}"
        )
        assert scan.tracked_files > 1000, (
            f"the tracked file set looks wrong: {scan.tracked_files} files"
        )
        assert scan.text_files + scan.binary_files == scan.tracked_files
        assert scan.occurrences > 0, "the gate found no token occurrence at all — vacuous"
        # The ephemeral enumeration RAN as part of this walk — the predicate
        # is "the enumeration ran", NOT "count > 0" (a tree whose
        # .ephemeral/ is empty, e.g. a stage tree, is legitimate). The
        # SEPARATE counters keep the ephemeral stream out of the tracked
        # census the >1000 assertion reads.
        assert scan.ephemeral_files >= 0
        assert scan.ephemeral_text_files <= scan.ephemeral_files
        assert isinstance(ephemeral_files(REPO_ROOT), list), (
            "the ephemeral enumeration did not run"
        )

    def test_the_gate_itself_carries_no_contiguous_token(self):
        """The detector's own sources must not carry a contiguous token hit.

        After the module move the detector's source is BOTH this gate file
        and the daemon module it imports from — each is checked."""
        for own_path in (
            REPO_ROOT / "tests" / "unit" / "test_credential_literal_scan.py",
            REPO_ROOT / "daemon" / "services" / "credential_literal_scan.py",
        ):
            own = own_path.read_text(encoding="utf-8")
            assert not TOKEN_RE.search(own), (
                f"{own_path.relative_to(REPO_ROOT)} carries a contiguous token "
                "hit — it would flag itself; assemble the token from parts"
            )


# ===========================================================================
# Gate 2 — the detector MUST be able to RED (negative + positive controls)
# ===========================================================================
class TestGate2DetectorControls:
    def test_negative_control_a_synthetic_offender_is_reported(self, tmp_path):
        """A gate that cannot fail is worthless: build an offender, catch it."""
        offender = tmp_path / "offender.py"
        offender.write_text(
            "PG_TEST_PASSWORD = \"" + TOKEN + "\"\n", encoding="utf-8"
        )
        verdicts = scan_text("offender.py", offender.read_text(encoding="utf-8"))
        failures = [v for v in verdicts if v.is_failure]
        assert failures, (
            "NEGATIVE CONTROL FAILED — the detector did NOT report a synthetic "
            "offender that assigns the token to a credential-governed name"
        )
        assert "PG_TEST_PASSWORD" in failures[0].reason

    def test_positive_control_s1_dsn_defaults_tail(self):
        """(S1) host:port/DB/USER/TOKEN — the literal is the password slot."""
        line = "defaults: localhost:5432/ensemble_test/ensemble/" + TOKEN + " — the"
        kind, reason = classify(line, line.index(TOKEN), line.index(TOKEN) + len(TOKEN))
        assert kind == "PASSWORD", f"(S1) not detected as a password position: {reason}"
        assert "dsn-tail" in reason

    def test_positive_control_s2_user_password_pair(self):
        """(S2) user/TOKEN and the backtick-quoted (`user`/`TOKEN`) form."""
        for line in (
            "# test stack: ensemble/" + TOKEN + "). Overridable via env for CI.",
            "the conftest-documented setup credential (`ensemble`/`" + TOKEN + "`)",
        ):
            kind, reason = classify(line, line.index(TOKEN), line.index(TOKEN) + len(TOKEN))
            assert kind == "PASSWORD", f"(S2) not detected as a password position: {reason}"
            assert "user-pair" in reason

    def test_positive_control_s1_malformed_userinfo_is_a_password_position(self):
        """A mistyped userinfo separator still leaves the literal in the
        password slot: scheme://user@TOKEN@host:port."""
        line = "postgresql://ensemble@" + TOKEN + "@localhost:5432/ensemble_cpv2_test"
        kind, reason = classify(line, line.index(TOKEN), line.index(TOKEN) + len(TOKEN))
        assert kind == "PASSWORD", (
            f"(S1 variant) not detected as a password position: {reason}"
        )

    def test_positive_control_s3_credential_headed_value(self):
        """(S3) a credential HEAD word introduces the value."""
        line = "the conftest-documented setup credential (`" + TOKEN + "`)"
        kind, reason = classify(line, line.index(TOKEN), line.index(TOKEN) + len(TOKEN))
        assert kind == "PASSWORD", f"(S3) not detected as a password position: {reason}"
        assert "credential-headed" in reason or "user-pair" in reason

    def test_negative_control_f1_sqlite_file_path_is_not_a_credential(self):
        """(F1) a sqlite PATH named after the database is not a credential."""
        for line in (
            "data/postgres/" + TOKEN + ".db",
            "$ENSEMBLE_DATA_ROOT/" + TOKEN + ".db",
        ):
            kind, reason = classify(line, line.index(TOKEN), line.index(TOKEN) + len(TOKEN))
            assert kind != "PASSWORD", (
                f"(F1) FALSE POSITIVE — a sqlite file path was classified as a "
                f"credential: {reason}"
            )

    def test_negative_control_f2_bare_token_at_host_is_not_a_credential(self):
        """(F2) `TOKEN@host` with no scheme and no colon is a NAME position."""
        for line in (
            "assert the resolved DSN is `" + TOKEN + "@127.0.0.1` before the mint",
            "PG `" + TOKEN + "@127.0.0.1` carries the row",
        ):
            kind, reason = classify(line, line.index(TOKEN), line.index(TOKEN) + len(TOKEN))
            assert kind != "PASSWORD", (
                f"(F2) FALSE POSITIVE — a bare name@host was classified as a "
                f"credential: {reason}"
            )

    def test_positive_control_f2_scheme_less_userinfo_is_a_password_position(self):
        """(F2) a scheme-less `user:TOKEN@host` — the userinfo colon puts
        the literal in the PASSWORD slot, so the NAME guard must NOT fire."""
        for line in (
            "ensemble:" + TOKEN + "@127.0.0.1",
            "the resolved DSN is `ensemble:" + TOKEN + "@127.0.0.1`",
        ):
            kind, reason = classify(line, line.index(TOKEN), line.index(TOKEN) + len(TOKEN))
            assert kind == "PASSWORD", (
                f"(F2) FALSE NEGATIVE — a scheme-less user:TOKEN@host was "
                f"classified {kind}: {reason}"
            )
            assert "userinfo-password" in reason, (
                f"(F2) the password slot must be reported as such: {reason}"
            )

    def test_positive_control_f2_userinfo_colon_is_what_the_rule_tests(self):
        """The (F2) rule tests the COLON, not merely the `@` tail: the same
        `TOKEN@host` shape is a NAME without a colon and a PASSWORD with
        one."""
        name_line = "`" + TOKEN + "@127.0.0.1`"
        pw_line = "`ensemble:" + TOKEN + "@127.0.0.1`"
        name_kind, name_reason = classify(
            name_line, name_line.index(TOKEN), name_line.index(TOKEN) + len(TOKEN)
        )
        pw_kind, pw_reason = classify(
            pw_line, pw_line.index(TOKEN), pw_line.index(TOKEN) + len(TOKEN)
        )
        assert name_kind == "DB-NAME", (
            f"(F2) FALSE POSITIVE — the colon-less name@host must stay a "
            f"NAME position, got {name_kind}: {name_reason}"
        )
        assert pw_kind == "PASSWORD", (
            f"(F2) FALSE NEGATIVE — the colon-carrying user:TOKEN@host must "
            f"be a PASSWORD position, got {pw_kind}: {pw_reason}"
        )

    def test_negative_control_legitimate_db_name_sites(self):
        """The repo's own DB-name / role-name sites are NOT failures."""
        for line in (
            'POSTGRES_DB=' + TOKEN,
            'db=' + TOKEN,
            '"db":"' + TOKEN + '"',
            "os.environ.get(\"POSTGRES_DB\", \"" + TOKEN + "\")",
            "Creating PostgreSQL engine: 127.0.0.1:5432/" + TOKEN,
            '"postgresql+psycopg://ensemble@localhost/' + TOKEN + '"',
            "FORBIDDEN_DB_NAMES = frozenset({\"ensemble_prod\", \"" + TOKEN + "\"})",
        ):
            kind, reason = classify(line, line.index(TOKEN), line.index(TOKEN) + len(TOKEN))
            assert kind != "PASSWORD", (
                f"FALSE POSITIVE — a legitimate database-name position was "
                f"classified as a credential: {reason} ({line})"
            )

    def test_negative_control_role_names_derived_from_the_db_name(self):
        """The role / scratch names DERIVED from the database name are NOT
        the token — a whole-word match must not fire on them."""
        for name in (TOKEN + "_app", TOKEN + "_scratch", TOKEN + "_test_only"):
            assert not TOKEN_RE.search(name), f"{name} must not match the token"

    def test_the_repo_db_name_sites_are_classified_db_name(self):
        """The conftest's live-database deny list stays a DB-NAME position."""
        rel = "tests/postgres/conftest.py"
        path = REPO_ROOT / rel
        if not path.is_file():
            pytest.skip(f"{rel} absent on this tree — broken tree")
        text = path.read_text(encoding="utf-8")
        verdicts = scan_text(rel, text)
        # The live-database DENY LIST names the database as a bare quoted
        # list element ("<db>",) — a database identifier, not a credential.
        bare = ('"' + TOKEN + '",', "'" + TOKEN + "',")
        deny_list = [v for v in verdicts if v.occ.text.strip() in bare]
        assert deny_list, (
            f"{rel} carries no bare database-name list element — the control "
            "is vacuous"
        )
        anchor = text.find("FORBIDDEN_DB_NAMES")
        assert anchor >= 0, f"{rel} has no live-database deny list — broken tree"
        anchor_line = text.count("\n", 0, anchor) + 1
        for verdict in deny_list:
            assert anchor_line < verdict.occ.line < anchor_line + 12, (
                f"the bare database-name element at {rel}:{verdict.occ.line} is "
                "not inside the live-database deny list"
            )
            assert verdict.kind == "DB-NAME", (
                f"FALSE POSITIVE — {rel}:{verdict.occ.line} is a database-name "
                f"site but was classified {verdict.kind}: {verdict.reason}"
            )
        # the deny list must never appear among the tree-wide failures
        failures = [v for v in scan_tracked_tree(REPO_ROOT).failures if v.occ.path == rel]
        assert not any(v in deny_list for v in failures), (
            f"the conftest's live-database deny list was reported as a leak: "
            f"{[v.where() for v in failures]}"
        )


# ===========================================================================
# Gate 3 — the PINNED known-credential check (hash-only, self-contained)
# ===========================================================================
class TestGate3PinnedKnownCredentialDigest:
    def test_the_pinned_digest_list_is_well_formed(self):
        assert PINNED_CREDENTIAL_SHA256, "the pinned digest list is empty — the gate is vacuous"
        for digest in PINNED_CREDENTIAL_SHA256:
            assert len(digest) == 64 and all(c in "0123456789abcdef" for c in digest), (
                f"not a sha256 hex digest: {digest!r}"
            )

    def test_the_pinned_digest_check_reds_on_a_synthetic_offender(self, tmp_path):
        """The comparison accepts an injected digest — prove it can RED."""
        secret = "SYNTHETIC-" + "control-value-9f3a21"
        digest = digest_of(secret)
        offender = tmp_path / "offender.py"
        offender.write_text(f'PG_TEST_PASSWORD = "{secret}"\n', encoding="utf-8")
        text = offender.read_text(encoding="utf-8")

        hits = find_pinned_credential_hits(text, digests=(digest,))
        assert hits, (
            "NON-VACUITY RED — the pinned-digest check did NOT report a "
            "synthetic offender whose candidate hashes to the injected digest"
        )
        assert hits[0][0] == secret
        # The SAME synthetic value must NOT trip the REAL pin list.
        assert not find_pinned_credential_hits(text), (
            "the pinned-digest check fired on a value that is not the pinned one"
        )

    def test_the_pinned_digest_check_reds_on_an_s1_dsn_tail_offender(self, tmp_path):
        """(S1) the DSN-defaults tail: the value sits in the password slot
        of `host:port/DB/USER/VALUE`. The digest check used to harvest
        NOTHING from this shape, so a credential re-committed in it stayed
        GREEN — the positive control that pins the fix."""
        secret = "SYNTHETIC-" + "dsn-tail-control-4b7c10"
        digest = digest_of(secret)
        offender = tmp_path / "offender.py"
        offender.write_text(
            'defaults = "localhost:5432/ensemble_test/ensemble/' + secret + '"\n',
            encoding="utf-8",
        )
        text = offender.read_text(encoding="utf-8")

        hits = find_pinned_credential_hits(text, digests=(digest,))
        assert hits, (
            "NON-VACUITY RED — the pinned-digest check did NOT harvest the "
            "(S1) DSN-defaults tail shape (host:port/DB/USER/VALUE)"
        )
        assert secret in [hit[0] for hit in hits], (
            f"the harvested candidate is not the offending value: {hits!r}"
        )
        assert not find_pinned_credential_hits(text), (
            "the pinned-digest check fired on a value that is not the pinned one"
        )

    def test_the_pinned_digest_check_reds_on_an_s2_user_pair_offender(self, tmp_path):
        """(S2) the user/password pair: the value sits in the password slot
        of `user/VALUE` (and of the backtick-quoted form)."""
        secret = "SYNTHETIC-" + "user-pair-control-5c8d21"
        digest = digest_of(secret)
        for body in (
            "stack: ensemble/" + secret + "). Overridable via env for CI.\n",
            "(`ensemble`/`" + secret + "`)\n",
        ):
            offender = tmp_path / "offender.py"
            offender.write_text(body, encoding="utf-8")
            text = offender.read_text(encoding="utf-8")

            hits = find_pinned_credential_hits(text, digests=(digest,))
            assert hits, (
                "NON-VACUITY RED — the pinned-digest check did NOT harvest the "
                f"(S2) user/password pair shape: {body!r}"
            )
            assert secret in [hit[0] for hit in hits], (
                f"the harvested candidate is not the offending value: {hits!r}"
            )
            assert not find_pinned_credential_hits(text), (
                "the pinned-digest check fired on a value that is not the pinned one"
            )

    def test_the_digest_extractor_and_the_detector_agree_on_the_password_shapes(self):
        """The two instruments must not drift: for every POSITIONAL shape
        the detector calls a PASSWORD position, the digest extractor must
        harvest a candidate from the same line."""
        for line in (
            "defaults: localhost:5432/ensemble_test/ensemble/" + TOKEN + " — the",
            "# test stack: ensemble/" + TOKEN + "). Overridable via env for CI.",
            "the conftest-documented setup credential (`ensemble`/`" + TOKEN + "`)",
            'PG_TEST_PASSWORD = "' + TOKEN + '"',
            'ENGINE_URL = "postgresql://ensemble:' + TOKEN + '@localhost:5432/ensemble_test"',
            'ENGINE_URL = "ensemble:' + TOKEN + '@localhost:5432/ensemble_test"',
            'url = "https://db.example.com/login?password=' + TOKEN + '&mode=x"',
            'connect(host="h", password=' + TOKEN + ')',
        ):
            kind, _reason = classify(line, line.index(TOKEN), line.index(TOKEN) + len(TOKEN))
            assert kind == "PASSWORD", f"the shape is not a password position: {line}"
            harvested = password_candidates(line)
            assert harvested, (
                "the digest extractor harvested NOTHING from a password "
                f"position the detector reports: {line}"
            )
            assert any(value == TOKEN for value, _lineno, _reason in harvested), (
                "the digest extractor did not harvest the literal itself: "
                f"{[v for v, _l, _r in harvested]}"
            )

    def test_the_pinned_net_catches_all_nine_shapes(self, tmp_path, monkeypatch):
        """The PINNED net must catch a pinned credential in each of the NINE
        enumerated shapes through the REAL scan_tree() path (both admission
        layers included)."""
        secret = "SYNTH-" + "nine-shape-control-7d2e90"
        digest = digest_of(secret)
        pairs = []
        for name, template in PINNED_NET_SHAPES:
            rel = name + ".py"
            (tmp_path / rel).write_text(template.replace("{v}", secret), encoding="utf-8")
            pairs.append((name, rel))

        real_pin = scan_module.PINNED_CREDENTIAL_SHA256
        # M8 retarget: the enumeration is patched on the MODULE (the one
        # truth scan_tree reads through), no longer on this gate file's own
        # globals — and scan_tree() itself is FRESH by construction. The
        # cache dict is cleared anyway so the control stays immune to any
        # future cache-routing change.
        monkeypatch.setattr(
            scan_module, "tracked_files", lambda root: [rel for _n, rel in pairs]
        )
        monkeypatch.setattr(scan_module, "PINNED_CREDENTIAL_SHA256", (digest,))
        monkeypatch.setattr(scan_module, "_TREE_SCAN_CACHE", {})

        hits = scan_tree(tmp_path).pinned_hits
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

        # NEGATIVE: the widened admission invents nothing.
        monkeypatch.setattr(scan_module, "PINNED_CREDENTIAL_SHA256", real_pin)
        hits2 = scan_tree(tmp_path).pinned_hits
        assert len(hits2) == 0, (
            "widened admission invented a hit on the real pin list: "
            + repr(hits2)
        )

    def test_the_pinned_digest_check_is_green_on_the_clean_tree(self):
        hits = scan_tracked_tree_for_pinned_credentials(REPO_ROOT)
        assert not hits, (
            "KNOWN-CREDENTIAL LEAK — a password-position value in the tracked "
            "tree hashes to a PINNED credential digest; "
            f"{len(hits)} hit(s):\n  "
            + "\n  ".join(f"{path}:{lineno} [{reason}] digest={digest}" for path, lineno, reason, digest in hits)
        )

    def test_the_pinned_digest_check_measures_a_population(self):
        """The digest check must not be vacuous: it must actually scan."""
        files = tracked_files(REPO_ROOT)
        assert len(files) > 1000, f"tracked file set looks wrong: {len(files)}"
        # at least one tracked file yields candidates (the census of the
        # extractor itself)
        probed = 0
        for rel in files[:200]:
            try:
                text = (REPO_ROOT / rel).read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            probed += 1
            if password_candidates(text):
                break
        assert probed, "no tracked file could be read — the check measured nothing"
