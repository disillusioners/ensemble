# ENSEMBLE-32: platform-fixture rationale — see docs/runbooks/ram-guard-and-unit-bounds.md "Test-platform census"
"""(e) — the ROOT-FS-SCAN tripwire (``command_is_root_fs_scan`` + ``prepare_spawn``).

**What this pins.**  A ROOT-WIDE RECURSIVE scan (``grep -rl <pat> /``,
``rg <pat> /``, ``ag <pat> /``, ``find / …``) is REFUSED before the spawn
with the typed reason ``root-fs-scan-refused`` — the incident shape (a
``/bin/sh -c`` pipeline) included.  Every NON-root search stays ALLOWED
(the negative controls), and the refusal is scoped to the ROOT ONLY:
``/proc`` and ``/sys`` are NOT refused (that question is pending with
the operator).

**F1 — rg / ag / find traverse BY DEFAULT.**  Only GNU grep needs an
explicit recursion flag (``-r`` / ``-R`` / ``--recursive`` /
``-d recurse``); for the others the ROOT OPERAND alone is the offence.

**Recursion model.**  Interpreter ``-c`` scripts, ``eval`` arguments and
command substitutions are chased to the tripwire's own depth cap; a root
scan inside them is still refused.

**House fences:** pure predicate — no subprocess, no signal, no host
read.  ``prepare_spawn`` is driven with a guard whose every method
RAISES, so a refusal is proven to happen BEFORE the admission.
"""

from __future__ import annotations

import importlib
import json
import logging
from pathlib import Path

import pytest

from daemon.services.ram_guard import spawn as spawn_module
from daemon.services.ram_guard.errors import (
    ENVELOPE_KEYS,
    PRE_SPAWN_REFUSAL_REASONS,
)
from daemon.services.ram_guard.reasons import (
    REASON_ROOT_FS_SCAN_REFUSED,
    REASON_SET,
)
from daemon.services.ram_guard.spawn import (
    command_is_root_fs_scan,
    prepare_spawn,
)

#: A NON-root search root — the negative controls' operand.
#:
#: **DERIVED, NEVER HARDCODED (iteration 002, step 3a).**  This constant
#: used to carry an ABSOLUTE LANE path
#: (``/home/nea/ensemble-src-wt-ramguard-cancel-unit-stop``) — a pin that
#: names one lane's checkout breaks the moment the lane is renamed, moved
#: or run from the main tree, and it silently degrades into a pin that
#: asserts nothing about the path it names.  It is derived from THIS
#: FILE's own location (the repo root), so it is correct in every tree.
#:
#: ``parents[3]`` — the file is ``<root>/tests/unit/services/<file>``:
#: ``[0]=services``, ``[1]=unit``, ``[2]=tests``, ``[3]=<root>``.  The
#: depth is asserted by the pin below (a wrong depth would resolve to
#: ``<root>/tests``, which is still a non-root path and would therefore
#: keep the assertions GREEN while naming the wrong thing).
WORKTREE = str(Path(__file__).resolve().parents[3])


class TestTheDetectorRefusesRootWideRecursiveScans:
    """B4 — the mandated shapes, the incident pipeline, and F1."""

    def test_the_derived_worktree_is_the_repo_root(self):
        """(3a) — the DERIVED operand names the ROOT, and it is a root.

        The negative controls use ``WORKTREE`` as a NON-root search root.
        A wrong derivation depth would still yield a non-root path (so
        the refusal assertions would stay green) while naming the wrong
        thing — this pin makes the derivation itself checkable.
        """
        assert (Path(WORKTREE) / "daemon").is_dir(), WORKTREE
        assert (Path(WORKTREE) / "tests").is_dir(), WORKTREE
        assert Path(WORKTREE) != Path("/"), "the operand must not be the root"

    @pytest.mark.parametrize(
        "command",
        [
            "grep -rl needle /",
            "grep -Rl needle /",
            "grep --recursive -l needle /",
            "grep -rln needle //",
            "grep -rl needle /./",
            "grep -rl needle / --include=*.py",
            "grep -rl --include '*.py' needle /",
            "grep -d recurse -l needle /",
            "grep --directories=recurse -l needle /",
            # The LIST (argv) form — the same command, the same refusal.
            ["grep", "-rl", "needle", "/"],
        ],
    )
    def test_recursive_grep_over_the_root_is_refused(self, command):
        assert command_is_root_fs_scan(command) != ""

    @pytest.mark.parametrize(
        "command",
        [
            "rg needle /",
            "rg -j4 needle /",
            "rg --glob '*.py' needle /",
            ["rg", "needle", "/"],
            "ag needle /",
            ["ag", "needle", "/"],
            "find / -name x",
            "find -L / -name x",
            "find -O3 / -name x",
            "find // -name x",
            ["find", "/", "-name", "x"],
        ],
    )
    def test_default_traversing_tools_over_the_root_are_refused(self, command):
        """F1 — rg / ag / find traverse BY DEFAULT: no flag is required."""
        assert command_is_root_fs_scan(command) != ""

    @pytest.mark.parametrize(
        "command",
        [
            # The incident shape (2026-12-21): the root scan hides in a
            # /bin/sh -c pipeline with a redirect and two more stages.
            "/bin/sh -c 'grep -rl \"x\" / 2>/dev/null | grep -v /proc/ | head -40'",
            "sh -c 'grep -rl x /'",
            "bash -lc 'grep -rl x /'",
            "sudo -n grep -rl x /",
            "env -u FOO grep -rl x /",
            "xargs grep -rl x /",
            "echo $(grep -rl x /)",
            "echo `grep -rl x /`",
            "eval 'grep -rl x /'",
            # A later segment — the shell runs it after the first.
            "echo hi; grep -rl x /",
            "echo hi && rg x /",
            "true || find / -name x",
            # An interpreter whose SCRIPT FILE is not modelled, with the
            # scan in its ARGUMENT substitution.
            "sh script.sh $(grep -rl x /)",
        ],
    )
    def test_a_root_scan_hidden_in_a_modelled_class_is_refused(self, command):
        assert command_is_root_fs_scan(command) != ""

    @pytest.mark.parametrize(
        "command",
        [
            # The mandated negative control: the SAME recursive grep over
            # a NON-root tree is ALLOWED.
            f"grep -rl needle {WORKTREE}/daemon",
            f"rg needle {WORKTREE}/x",
            f"ag needle {WORKTREE}/x",
            f"find {WORKTREE} -name x",
            # The mandated shape.
            "find . -name x",
            "find . -maxdepth 2 -name x",
            # grep WITHOUT a recursion flag does not traverse.
            "grep -l needle /",
            "grep needle file.txt",
            # The PATTERN is the only non-option operand ⇒ the search root
            # is the CWD, not /.
            "rg /",
            "ag /",
            "grep -r /",
            "rg -e / .",
            "grep -r --regexp / .",
            # A value letter owns the rest of its cluster: -er is -e r.
            "grep -er x /",
            # Scope (D): the ROOT ONLY — /proc and /sys are NOT refused.
            "grep -rl needle /proc",
            "grep -rl needle /sys",
            "rg needle /proc",
            "find /proc -name x",
            # Not a search tool.
            "ls /",
            "cat /etc/hostname",
            "echo /",
            # A pipeline whose only / is a DATA argument of a non-tool.
            "head -40 /proc/self/status | grep -v /proc/ | wc -l",
        ],
    )
    def test_non_root_and_non_recursive_shapes_are_allowed(self, command):
        assert command_is_root_fs_scan(command) == ""


class TestTheClusteredWrapperFlagIsRefusedLikeItsSpacedTwin:
    """(iteration 002, step 2) — the ATTACHED value flag, and its twin.

    **THE DEFECT.**  ``_segment_root_fs_scan`` DISCARDED the candidate
    list the wrapper scan returns (``i, _extra = …`` — never read), while
    the unit-spawn scan in the SAME file KEPT it (``positions.extend(extra)``).
    A wrapper whose value flag is ATTACHED (``nice -n5``) therefore moved
    the payload out of the refusal's reach, while its SPACE-SEPARATED twin
    (``nice -n 5``) was refused — the same command, two verdicts, and the
    unit-spawn detector caught the very same shape.

    **THE PAIRS.**  Every wrapper is pinned as a PAIR: the clustered form
    AND the space-separated form are BOTH refused.  A pin of one form only
    would have passed under the pre-fix code for the clustered side.

    **THE NEGATIVE CONTROLS.**  The same clustered wrappers over a
    TARGETED path stay ALLOWED — the fix must not refuse a targeted
    ``du`` merely because a flag was attached.
    """

    #: ``(wrapper, clustered form, space-separated form)``.
    WRAPPER_PAIRS = [
        ("nice", "nice -n5 du -sh /", "nice -n 5 du -sh /"),
        ("stdbuf", "stdbuf -oL du -sh /", "stdbuf -o L du -sh /"),
        ("timeout", "timeout -s9 5 du -sh /", "timeout -s 9 5 du -sh /"),
        ("ionice", "ionice -c3 du -sh /", "ionice -c 3 du -sh /"),
        ("taskset", "taskset -c0 du -sh /", "taskset -c 0 du -sh /"),
        ("xargs", "xargs -n1 du -sh /", "xargs -n 1 du -sh /"),
    ]

    @pytest.mark.parametrize(
        "wrapper,clustered,spaced",
        WRAPPER_PAIRS,
        ids=[pair[0] for pair in WRAPPER_PAIRS],
    )
    def test_both_forms_of_the_pair_are_refused(self, wrapper, clustered, spaced):
        assert command_is_root_fs_scan(clustered) != "", (
            "the clustered form slipped past the refusal: %r" % clustered
        )
        assert command_is_root_fs_scan(spaced) != "", (
            "the space-separated form is no longer refused: %r" % spaced
        )

    @pytest.mark.parametrize(
        "wrapper,clustered,spaced",
        WRAPPER_PAIRS,
        ids=[pair[0] for pair in WRAPPER_PAIRS],
    )
    def test_both_forms_of_the_pair_are_refused_over_a_targeted_path(
        self, wrapper, clustered, spaced
    ):
        """The negative control — a TARGETED path stays ALLOWED, both forms."""
        assert command_is_root_fs_scan(clustered.replace(" /", " /var/log")) == ""
        assert command_is_root_fs_scan(spaced.replace(" /", " /var/log")) == ""

    @pytest.mark.parametrize(
        "clustered",
        [
            "nice -n5 grep -rl needle /",
            "nice -n5 rg needle /",
            "nice -n5 ag needle /",
            "nice -n5 find / -name x",
        ],
    )
    def test_the_other_search_tools_are_refused_behind_a_clustered_flag(
        self, clustered
    ):
        assert command_is_root_fs_scan(clustered) != "", clustered

    def test_the_refusal_names_the_tool_behind_the_clustered_flag(self):
        """The refusal is NAMEABLE — the tool is the clustered one."""
        off, tool = spawn_module._root_scan_offense("nice -n5 du -sh /")
        assert off != ""
        assert tool == "du", tool

    def test_the_unit_spawn_detector_still_catches_the_clustered_form(self):
        """The MIRROR leg — the unit-spawn detector's half of the pair.

        The unit-spawn scan KEPT the candidates all along
        (``positions.extend(extra)``) — that asymmetry is what made the
        root-scan hole visible.  This leg pins that behaviour so the
        shared wrapper scan cannot lose it.
        """
        from daemon.services.ram_guard.spawn import command_mints_unit

        assert command_mints_unit("nice -n5 systemd-run --unit=x true") != ""
        assert command_mints_unit("nice -n 5 systemd-run --unit=x true") != ""


class TestTheCandidatePositionsAreCarriedInTheSource:
    """The SECONDARY, NARROW source-level pin (step 3c).

    It re-derives TWO facts from the source of the root-scan segment scan:
    the wrapper's candidate positions are COLLECTED (not discarded), and a
    candidate position is TESTED against the root-scan tool set.

    **It is NOT a general guard.**  An ``IfExp`` / ``if`` reintroduction of
    the discarded shape EVADES it — it re-derives the SHAPE of the fix, not
    its behaviour.  The BEHAVIOURAL pins above (the refusal pairs) are the
    primary proof; this layer survives a refactor of those assertions.
    """

    def _segment_root_fs_scan_node(self):
        import ast

        source = Path(spawn_module.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)
        return next(
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef)
            and node.name == "_segment_root_fs_scan"
        )

    def test_the_candidate_positions_are_collected_not_discarded(self):
        import ast

        fn = self._segment_root_fs_scan_node()
        filled = [
            node
            for node in ast.walk(fn)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in ("extend", "append")
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "candidates"
        ]
        assert filled, "the candidate positions are never filled"

    def test_a_candidate_position_is_tested_against_the_tool_set(self):
        import ast

        fn = self._segment_root_fs_scan_node()
        tested = []
        for node in ast.walk(fn):
            if not isinstance(node, ast.Compare):
                continue
            if not isinstance(node.left, ast.Name) or node.left.id != "candidate_base":
                continue
            if not any(isinstance(op, ast.NotIn) for op in node.ops):
                continue
            names = [
                comp.id for comp in node.comparators if isinstance(comp, ast.Name)
            ]
            if "_ROOT_FS_SCAN_TOOLS" in names:
                tested.append(node)
        assert tested, "the candidate positions are never tested against the tool set"


class TestTheRefusalIsWiredIntoPrepareSpawn:
    """The typed reason rides ``prepare_spawn`` — BEFORE the admission."""

    class _TripGuard:
        """A guard whose EVERY method raises — it must never be reached."""

        def admit(self, **_kwargs):
            raise AssertionError("the admission ran for a refused root scan")

        def resolve_enforcer(self, _mode=None):
            raise AssertionError("the enforcer ran for a refused root scan")

    def test_a_root_scan_is_refused_before_the_admission(self):
        prepared = prepare_spawn(
            guard=self._TripGuard(),
            tracking_id="t-root-scan",
            instance_id="i-1",
            lane="bash",
            command="grep -rl needle /",
        )
        assert prepared.admitted is False
        assert prepared.reason == REASON_ROOT_FS_SCAN_REFUSED

    def test_a_non_root_scan_is_not_refused_by_the_tripwire(self):
        """The negative control: the SAME shape over a non-root tree passes."""
        prepared = prepare_spawn(
            guard=None,
            tracking_id="t-not-root-scan",
            instance_id="i-1",
            lane="bash",
            command=f"grep -rl needle {WORKTREE}/daemon",
        )
        # guard=None ⇒ the guard is OFF ⇒ admitted with no containment;
        # the point is that the TRIPWIRE did not refuse it.
        assert prepared.admitted is True
        assert prepared.reason != REASON_ROOT_FS_SCAN_REFUSED

    def test_the_reason_is_in_the_vocabulary(self):
        assert REASON_ROOT_FS_SCAN_REFUSED == "root-fs-scan-refused"
        assert REASON_ROOT_FS_SCAN_REFUSED in REASON_SET
        assert REASON_ROOT_FS_SCAN_REFUSED in PRE_SPAWN_REFUSAL_REASONS


class TestTheHelperSurfaceIsOneName:
    """F3 — ONE exported name; the alias cluster is gone."""

    def test_no_alias_cluster(self):
        for alias in (
            "command_root_fs_scan",
            "root_fs_scan",
            "is_root_fs_scan",
            "command_scans_root_fs",
        ):
            assert not hasattr(spawn_module, alias), alias
        assert "command_is_root_fs_scan" in spawn_module.__all__


# ── (C-4) — the ``du`` operand walker + the NAMEABLE refusal ──────────────


class TestTheDuOperandWalker:
    """(C-4) — ``du`` joins the search-tool set, with its OWN walker.

    **The operator ruling.**  ``du`` is a whole-filesystem traversal tool,
    so it joins the search-tool set and gets a ``du`` operand walker
    built on the existing ``os.path.normpath`` normaliser.  The **ROOT
    SET STAYS ``/`` ONLY** (settled: the port_holder's own ``/proc/*/fd``
    walk must stay legal), the ROOT OPERAND alone is the offence (the
    same rule as ``rg`` / ``ag`` / ``find`` — ``du`` takes no pattern and
    recurses by default), and the refusal must be **LOUD AND NAMEABLE**
    with the **SCOPED ALTERNATIVE** carried in its message.

    **The ``-x`` nuance, stated.**  ``-x`` / ``--one-file-system`` does
    NOT make the ROOT operand legal: the alternative the refusal names
    is a **TARGETED PATH** (``du -shx <path>``), not a flag.

    **The DEPTH-BOUND carve-out (the front-door ruling, 2026-12-23).**  A
    ``du`` that carries an EXPLICIT DEPTH BOUND is not a full recursive
    scan, so the ROOT operand is not an offence for it — see
    :class:`TestTheDepthBoundDuIsAllowed`.  The shapes that carry the
    bound therefore live in that class, NOT in the refuse leg below.
    """

    @pytest.mark.parametrize(
        "command",
        [
            "du -sh /",
            "du -s /",
            "du /",
            "du -sh //",
            "du -sh /./",
            "du -shx /",
            # ── ``-x`` DOES NOT DISCHARGE THE REFUSAL ──
            # ``-x`` / ``--one-file-system`` bounds the FILESYSTEM, not
            # the DEPTH: ``du -x /`` still walks the whole root
            # filesystem and stays REFUSED.
            "du -x /",
            "du --one-file-system /",
            "du --exclude foo /",
            # ── THE ``--time`` MISCLASSIFICATION (the 🔴 gap) ──
            # ``--time`` takes an OPTIONAL argument (``--time=WORD``); bare
            # ``--time`` consumes NOTHING.  It used to be listed as
            # value-consuming, so the walker ate the ``/`` and the shape
            # below was ALLOWED while real ``du`` walked the whole
            # filesystem.
            "du --time /",
            # The ``=`` form of the optional argument — never broken, kept
            # as a regression pin for the ``partition("=")`` branch.
            "du --time=atime /",
            # ── THE SIBLING FIXES (each REQUIRES a value; each was missing
            # from the walker, which over-refused ``du -B /`` &c.) ──
            "du --time-style long-iso /",
            "du -B 1M /",
            "du -t 1M /",
            "du -X /home/nea/patterns.txt /",
            "sudo -n du -sh /",
            "/bin/sh -c 'du -sh / 2>/dev/null | head -5'",
            ["du", "-sh", "/"],
        ],
    )
    def test_a_du_over_the_root_is_refused(self, command):
        """THE REFUSE LEG — the ROOT operand is the offence."""
        assert command_is_root_fs_scan(command) != ""

    @pytest.mark.parametrize(
        "command",
        [
            # The mandated negative control: a TARGETED path is ALLOWED —
            # with the ``-x`` flag, as the ruling names it.
            "du -shx /home/nea/ensemble-src-wt-ramguard-cancel-unit-stop",
            "du -sh /home/nea/x",
            "du -h --max-depth=1 /home/nea/x",
            "du -d 1 /home/nea/x",
            "du --exclude foo /home/nea/x",
            # ── THE SEPARATE-TOKEN ALLOWED-SIDE CONTROL ──
            # The skip-next logic must have an ALLOWED-side pin too: the
            # value is consumed as its own token, and the TARGETED path
            # after it is still seen (never mistaken for the value).
            "du --max-depth 1 /home/nea/x",
            "du --time-style long-iso /home/nea/x",
            "du -B 1M /home/nea/x",
            "du -t 1M /home/nea/x",
            "du -X /home/nea/patterns.txt /home/nea/x",
            # ``--time`` consumes NOTHING: the TARGETED path after it is
            # still seen (this is the allowed side of the ``--time`` fix).
            "du --time /home/nea/x",
            "du --max-depth 1 --time /home/nea/x",
            # The scope fence: the ROOT SET is ``/`` ONLY — the
            # port_holder's own ``/proc/*/fd`` walk stays LEGAL.
            "du -sh /proc/1234/fd",
            "du -sh /sys",
            # No operand at all.
            "du -sh",
            "du -sh .",
        ],
    )
    def test_a_du_over_a_targeted_path_is_allowed(self, command):
        """THE NEGATIVE CONTROL LEG — a targeted path is not refused."""
        assert command_is_root_fs_scan(command) == ""

    def test_the_refusal_is_nameable_and_carries_the_scoped_alternative(self, caplog):
        """LOUD AND NAMEABLE — the typed reason, the tool, the alternative."""
        with caplog.at_level(
            logging.ERROR, logger="daemon.services.ram_guard.spawn"
        ):
            prepared = prepare_spawn(
                guard=None,
                tracking_id="t-du-root",
                instance_id="i-1",
                lane="bash",
                command="du -sh /",
            )
        assert prepared.admitted is False
        # NAMEABLE — the typed reason rides the refusal.
        assert prepared.reason == REASON_ROOT_FS_SCAN_REFUSED
        # The SCOPED ALTERNATIVE rides the refusal.
        assert "du -shx" in prepared.refusal_hint
        assert "TARGETED path" in prepared.refusal_hint
        # LOUD — the daemon log names the reason, the TOOL and the
        # alternative.
        messages = [record.getMessage() for record in caplog.records]
        assert any(REASON_ROOT_FS_SCAN_REFUSED in m for m in messages), messages
        assert any("tool=du" in m for m in messages), messages
        assert any("du -shx" in m for m in messages), messages

    def test_the_refusal_envelope_carries_the_scoped_alternative(self):
        """The AGENT-VISIBLE message carries the alternative."""
        from daemon.services.ram_guard.errors import build_refusal_envelope

        raw = build_refusal_envelope(
            REASON_ROOT_FS_SCAN_REFUSED,
            surface="bash.exec",
            hint="use a TARGETED path instead (e.g. `du -shx <path>`)",
        )
        payload = json.loads(raw)
        assert payload["reason"] == REASON_ROOT_FS_SCAN_REFUSED
        assert "du -shx <path>" in payload["message"]
        # The 38-key envelope shape is UNCHANGED — the hint rides the
        # message TAIL, it never adds a key.
        assert tuple(payload.keys()) == ENVELOPE_KEYS

    def test_the_du_walker_is_the_code_under_test(self, monkeypatch):
        """MUTATION PROOF — the walker was really REACHED.

        The module under test is resolved with ``importlib`` (a bare
        ``import daemon.services.ram_guard.spawn as s`` has bitten this
        repo before: a mutation applied to the wrong object is silently
        discarded and the suite reports a FALSE GREEN).  The walker is
        intercepted with a COUNTING spy and the count is asserted ``> 0``
        — a spy that was never reached cannot pass as a proof.
        """
        spawn = importlib.import_module("daemon.services.ram_guard.spawn")
        calls: list = []
        real = spawn._root_scan_du_paths

        def _counting(args):
            calls.append(list(args))
            return real(args)

        monkeypatch.setattr(spawn, "_root_scan_du_paths", _counting)
        assert command_is_root_fs_scan("du -sh /") != ""
        assert len(calls) > 0, (
            "the du walker was NEVER reached — the interception cannot "
            "prove anything"
        )
        assert calls[-1] == ["-sh", "/"], calls

    def test_a_negative_control_runs_the_same_walker_over_a_targeted_path(
        self, monkeypatch
    ):
        """THE NEGATIVE CONTROL — the SAME walker, a NON-root operand.

        The walker MUST run (it is what computes the operands), so the
        negative control is not "the walker was skipped" but "the walker
        found a TARGETED path and nothing was refused".
        """
        spawn = importlib.import_module("daemon.services.ram_guard.spawn")
        calls: list = []
        real = spawn._root_scan_du_paths

        def _counting(args):
            calls.append(list(args))
            return real(args)

        monkeypatch.setattr(spawn, "_root_scan_du_paths", _counting)
        assert command_is_root_fs_scan("du -sh /home/nea/x") == ""
        assert len(calls) > 0, (
            "the du walker was NEVER reached — the interception cannot "
            "prove anything"
        )
        # The walker saw the TARGETED path, never the ROOT.
        assert calls[-1] == ["-sh", "/home/nea/x"], calls
        assert "/" not in calls[-1], calls

# ── (CONDITION 1, front-door ruling 2026-12-23) — the DEPTH BOUND ───────────


class TestTheDepthBoundDuIsAllowed:
    """(CONDITION 1) — a DEPTH-BOUNDED ``du`` is not a full recursive scan.

    **THE RULING (Ari c0bf0f34, 2026-12-23, the front door).**  The house's
    disk lanes measure with ``du`` against the root — ``du -x -d1 /`` is
    the census whose timeout once read as an empty population and cost the
    house its reclaim lever (board **wi-5d91c60d**).  A DEPTH-BOUNDED
    (non-recursive) ``du`` at the root must NOT be refused: the ROOT
    operand is only an offence for a FULL-RECURSIVE scan.

    **THE SHAPE.**  The depth bound is ``-d N`` (the value in the NEXT
    token), ``-dN`` (attached), ``--max-depth N`` (next token) or
    ``--max-depth=N`` (attached).  The bound is detected in the SAME token
    walk that finds the operands (the walker's own short-cluster scan: a
    ``d`` letter inside the cluster counts — ``-d1``, ``-xd1`` — and a
    value-taking letter BEFORE the ``d`` ends the scan — ``-Bd1`` is
    ``-B`` with the value ``d1`` and carries NO depth bound).

    **``-x`` DOES NOT DISCHARGE IT.**  ``-x`` / ``--one-file-system``
    bounds the FILESYSTEM, not the DEPTH: ``du -x /`` still walks the
    whole root filesystem and stays REFUSED.  The census command
    ``du -x -d1 /`` is ALLOWED because of the ``-d1``, NOT because of
    the ``-x``.
    """

    @pytest.mark.parametrize(
        "command",
        [
            # The census command (board wi-5d91c60d) — the house's own
            # disk-measurement instrument.
            "du -x -d1 /",
            "du -d 1 /",
            "du -d1 /",
            "du --max-depth 1 /",
            "du --max-depth=1 /",
            "du -d0 /",
            # Depth-bounded even with a trailing option: the bound lives
            # in the same argv, so the ROOT operand is still discharged.
            "du --max-depth 1 --time /",
        ],
    )
    def test_a_depth_bounded_du_over_the_root_is_allowed(self, command):
        """THE ALLOWED LEG — the ROOT operand is not an offence."""
        assert command_is_root_fs_scan(command) == "", command

    @pytest.mark.parametrize(
        "command",
        [
            "du -sh /",
            "du /",
            "du -x /",
            "du --time /",
        ],
    )
    def test_a_depth_unbounded_du_over_the_root_stays_refused(
        self, command
    ):
        """THE REFUSED CONTROL — these MUST stay refused."""
        assert command_is_root_fs_scan(command) != "", command

    @pytest.mark.parametrize(
        "command",
        [
            # THE BOUNDARY — the cap is INCLUSIVE.
            "du -d 3 /",
            "du --max-depth=3 /",
            "du --max-depth 3 /",
        ],
    )
    def test_a_depth_bound_at_the_cap_is_allowed(self, command):
        """THE CAP BOUNDARY — ``N <= ROOT_SCAN_MAX_DEPTH`` is ALLOWED."""
        assert command_is_root_fs_scan(command) == "", command

    @pytest.mark.parametrize(
        "command",
        [
            # ONE LEVEL OVER THE CAP — a bound is a bound only if it is
            # SMALL: above the cap it is NO bound at all.
            "du -d 4 /",
            "du --max-depth=4 /",
            "du --max-depth 4 /",
            # THE DISGUISE — an unbounded scan wearing a depth bound.
            "du -d 1000 /",
            "du --max-depth=1000 /",
            # THE MAX RULE — a later small ``-d`` can never launder an
            # earlier huge one.
            "du -d 1000 -d 1 /",
            "du --max-depth=1000 --max-depth=1 /",
            # THE UNREADABLE VALUES — no bound (the safe direction).
            "du --max-depth=-1 /",
            "du -d -1 /",
            "du --max-depth=abc /",
            "du -d abc /",
            "du --max-depth= /",
            # A MISSING value (the bound is the last token) — no bound.
            # The ROOT operand comes FIRST, so the invocation still
            # names the root while carrying an UNREADABLE bound.
            "du / -d",
            "du / --max-depth",
        ],
    )
    def test_a_depth_bound_above_the_cap_stays_refused(self, command):
        """THE CAP — above it, there is NO bound and the refusal stands."""
        assert command_is_root_fs_scan(command) != "", command

    def test_the_cap_is_the_named_constant(self):
        """THE CAP IS A NAMED CONSTANT (never a literal in a predicate).

        A later change to the cap is ONE edit here (the constant) plus
        ONE test edit — the constant is the only place the number lives.
        """
        from daemon.services.ram_guard.spawn import ROOT_SCAN_MAX_DEPTH

        assert ROOT_SCAN_MAX_DEPTH == 3, ROOT_SCAN_MAX_DEPTH

    def test_the_depth_bound_is_detected_in_the_du_walker(self):
        """The walker reports the bound from the SAME token walk.

        The depth-bound detection lives in :func:`_root_scan_du_paths`
        (the operand walker), so the bound and the operands can never
        disagree — the two are computed in one pass.
        """
        spawn = importlib.import_module("daemon.services.ram_guard.spawn")
        paths, depth_bound = spawn._root_scan_du_paths(["-d1", "/"])
        assert paths == ["/"], paths
        assert depth_bound == 1, depth_bound
        paths2, depth_bound2 = spawn._root_scan_du_paths(["-sh", "/"])
        assert paths2 == ["/"], paths2
        assert depth_bound2 is None, depth_bound2
        # ``-x`` alone never discharges the refusal (it bounds the
        # FILESYSTEM, not the DEPTH).
        paths3, depth_bound3 = spawn._root_scan_du_paths(["-x", "/"])
        assert paths3 == ["/"], paths3
        assert depth_bound3 is None, depth_bound3
        # A value-taking letter BEFORE the ``d`` ends the scan: ``-Bd1``
        # is ``-B`` with the value ``d1`` — no depth bound.
        paths4, depth_bound4 = spawn._root_scan_du_paths(
            ["-Bd1", "/"]
        )
        assert depth_bound4 is None, depth_bound4
        # The long form, attached value.
        paths5, depth_bound5 = spawn._root_scan_du_paths(
            ["--max-depth=1", "/"]
        )
        assert paths5 == ["/"], paths5
        assert depth_bound5 == 1, depth_bound5
        # THE MAX RULE — the effective bound is the MAXIMUM of the
        # specifications the invocation carries.
        paths6, depth_bound6 = spawn._root_scan_du_paths(
            ["-d", "1000", "-d", "1", "/"]
        )
        assert depth_bound6 == 1000, depth_bound6
        # AN UNREADABLE VALUE POISONS THE INVOCATION (a bound the guard
        # cannot read is never a bound).
        paths7, depth_bound7 = spawn._root_scan_du_paths(
            ["-d", "abc", "/"]
        )
        assert depth_bound7 is None, depth_bound7
        # A MISSING value (the bound is the last token) — no bound.
        paths8, depth_bound8 = spawn._root_scan_du_paths(["-d"])
        assert depth_bound8 is None, depth_bound8


class TestTheDepthBoundIsCarriedInTheSource:
    """The SECONDARY, NARROW source-level pin (CONDITION 1).

    It re-derives ONE fact from the source of the du walker: the depth
    bound is detected in the same walker that finds the operands.  It is
    NOT a general guard.
    """

    def _du_walker_node(self):
        import ast

        source = Path(spawn_module.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)
        return next(
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef)
            and node.name == "_root_scan_du_paths"
        )

    def test_the_walker_returns_the_depth_flag(self):
        import ast

        fn = self._du_walker_node()
        # The walker returns a 2-tuple: (paths, depth_bound).
        returns = [
            n for n in ast.walk(fn) if isinstance(n, ast.Return)
        ]
        assert returns, "the du walker must return"
        assert any(
            isinstance(ret.value, ast.Tuple) and len(ret.value.elts) == 2
            for ret in returns
        ), "the du walker must return the depth bound alongside the paths"

    def test_the_segment_offender_consults_the_depth_flag(self):
        import ast

        source = Path(spawn_module.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)
        fn = next(
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef)
            and node.name == "_root_scan_segment_offends"
        )
        source_lines = source.splitlines()
        fn_source = "\n".join(source_lines[fn.lineno - 1 : fn.end_lineno])
        assert "depth_bound" in fn_source, (
            "the segment offender must consult the depth bound"
        )

    def test_the_cap_is_the_named_constant_in_the_predicate(self):
        """THE CAP IS NEVER A LITERAL INSIDE A PREDICATE.

        The predicate compares the depth bound against
        :data:`ROOT_SCAN_MAX_DEPTH` — the constant, so a later change is
        one edit (the constant) plus one test edit.
        """
        import ast

        source = Path(spawn_module.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)
        fn = next(
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef)
            and node.name == "_root_scan_segment_offends"
        )
        names = {
            node.id
            for node in ast.walk(fn)
            if isinstance(node, ast.Name)
        }
        assert "ROOT_SCAN_MAX_DEPTH" in names, (
            "the predicate must compare against the named constant"
        )
