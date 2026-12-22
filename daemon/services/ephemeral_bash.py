"""Bash write-side instrument (Phase 2 T2.5 — design.md §2.8 (a)/(b)).

Two complementary mechanisms on the bash seam:

(a) **Pre-call TRIGGER-ONLY tripwire** — a pure, execution-position-aware
scan of the command text that asks ONE question: does the command carry a
write shape into an ephemeral-class ``.agents/`` path, or any ``.agents``
literal at all?  Because EVERY manifest pattern is ``.agents/``-rooted,
the literal disjunct subsumes the ephemeral-class disjunct — the trigger
is therefore "a peeled, quote-respecting ``.agents`` token appears".
The tripwire NEVER prevents: it is the COST GATE for the reconciler
(unmatched commands pay nothing — no enumeration).

(b) **Post-call reconciler** — after the command completes, ONE scoped
``git status --porcelain -uall -- .agents`` delta is reconciled with two
arms:

  * NEW untracked ephemeral-shaped files ⇒ RELOCATE into the mirrored
    path (``os.replace``, same-filesystem, under the filesystem module's
    ``_canonical_path_lock``) and report
    ``[ephemeral-reconciled] <orig> → <mirror>``;
  * MODIFIED tracked ⇒ REPORT-ONLY with the exact
    ``cp → mirror`` + ``git checkout --`` instruction (NO auto-restore
    under a possibly-running writer).

Idempotent (a relocated file is gone from ``.agents`` — the second run
finds nothing).  Never touches a durable path.  Bound to BL-1's ONE
activation predicate — the reconciler runs ONLY in an adopting checkout
and consults ``ephemeral_leak_gate.checkout_is_adopting`` (no second
check).  Kill-switch: ``ENSEMBLE_EPHEMERAL_REDIRECT=0`` ⇒ reconciler OFF
(the tripwire stays TRIGGER-ONLY — it still fires, it never prevents).

EXECUTION-SEAT switch (the loop-starve fix): the reconciler's cost is
O(delta) — ONE scoped ``git status`` plus a per-path classify — and it
used to run INLINE on the daemon's event loop (13/22 wedge captures: the
loop starved 15–25 s at a time).  It now runs OFF-LOOP by default (the
bash tool awaits it in a worker thread).  Its OWN switch —
``ENSEMBLE_EPHEMERAL_RECONCILE_OFFLOOP`` — is INDEPENDENT of
``ENSEMBLE_EPHEMERAL_REDIRECT``: the reconciler can be ON while its seat
is off-loop (default) or back on-loop.  Read at CALL TIME (no restart):
absent ⇒ off-loop; the stripped, lowercased value in
``{0, false, no, off}`` ⇒ ON-LOOP (today's inline behavior, byte
identical); anything else ⇒ off-loop.  (The reconciler's own switch
keeps its NO-STRIP exact-"0" grammar — this one gates WHERE the work
runs, not WHETHER it runs.)

Roster note (design §2.8 R1'): the filesystem router covers the
write_file/edit_file agents; **exactly 13 agents are bash-only writers**
(aegis, approver, approver[v2], ari, canary, cracker, developer,
developer[v2], hacker, sonic-developer, sonic-leader, sonic-reviewer,
sweeper) and **3 deny bash as well** (maintenancer, project-manager,
skill-keeper) with no file-write path at all — pinned by the roster test.
"""
from __future__ import annotations

import errno
import logging
import os
from pathlib import Path

from daemon.services import ephemeral_leak_gate as _elg
from daemon.services.ephemeral_manifest import (
    classify_path_detailed,
    load_manifest_cached,
)

logger = logging.getLogger(__name__)

#: The anchor's literal — any token carrying it TRIGGERS (see module doc).
AGENTS_LITERAL = ".agents"


# ── (a) the tripwire — TRIGGER ONLY ─────────────────────────────────────────


def tripwire(command, workdir=None) -> bool:
    """True when the command text carries a ``.agents`` literal — or (F5)
    the command is WRITE-ISH and the cwd is already INSIDE `.agents/` (a
    relative write there carries no token at all).

    Execution-position-aware: the command is lexed with the
    ``_systemctl_guard`` machinery (``_scan`` — quote-aware, ``$()``/
    backtick-aware; Q-A's reuse shape), segments split on operators, and
    wrapper verbs (``env``, ``nohup``, ``timeout``, ``sudo``, ``bash -c``,
    ``eval``…) peeled so a redirected target or a peeled operand is seen
    as a command TOKEN, not prose.  No raw-substring test: a quoted
    sentence mentioning ``.agents`` is one TOKEN and still triggers — an
    acceptable false-positive (the trigger only costs the cheap
    enumeration; it can never refuse).

    Lexer unavailable ⇒ a bounded whitespace-token fallback that errs
    TOWARD firing.  Never raises.
    """
    if workdir and cwd_under_agents(workdir) and is_write_ish(command):
        return True
    text = command if isinstance(command, str) else " ".join(str(c) for c in command)
    try:
        from daemon.tools._systemctl_guard import _scan

        segments = _scan(text)
    except Exception:
        # Fallback: whitespace tokens (quote-imperfect, documented) —
        # trigger-only, so over-firing costs at most one cheap enumeration.
        return _token_carries_agents(text.split())
    for segment in segments:
        for word in segment:
            # _Part is (kind, text); a merged word is one part (or a few).
            token = "".join(t for _kind, t in word)
            if AGENTS_LITERAL in token:
                return True
    return False


def _token_carries_agents(tokens) -> bool:
    return any(AGENTS_LITERAL in t for t in tokens)


#: The WRITE-ISH markers a command must carry for the reconciliation to act
#: (F5): a read that merely MENTIONS `.agents` must never relocate anything.
_WRITEISH_MARKERS = (
    "touch ", "tee ", "sed -i", "truncate ", "mkdir ", "rmdir ", "unlink ",
    "chmod ", "chown ", "mv ", "cp ", "rm ", "dd ", "install ", "apply ",
)


def is_write_ish(command) -> bool:
    """True when the command plausibly WRITES (a redirect, or a write verb)."""
    text = command if isinstance(command, str) else " ".join(str(c) for c in command)
    if ">" in text:
        return True
    return any(marker in text for marker in _WRITEISH_MARKERS)


def cwd_under_agents(workdir) -> bool:
    """True when ``workdir`` is INSIDE an `.agents/` tree (F5)."""
    if not workdir:
        return False
    text = str(workdir).replace("\\", "/")
    return f"{AGENTS_LITERAL}/" in f"{text}/" or text.rstrip("/").endswith(AGENTS_LITERAL)


# ── (b) the post-call reconciler ────────────────────────────────────────────


#: The EXECUTION-SEAT switch (the loop-starve fix) — its OWN env var,
#: INDEPENDENT of ``ENSEMBLE_EPHEMERAL_REDIRECT`` (the reconciler's own
#: switch).  Read at CALL TIME: flipping it flips the seat on the NEXT
#: bash call, no restart.
EPHEMERAL_RECONCILE_OFFLOOP_ENV_VAR = "ENSEMBLE_EPHEMERAL_RECONCILE_OFFLOOP"

#: The OFF words (stripped + lowercased).  Deliberately friendlier than
#: the reconciler's own NO-STRIP exact-"0": this switch gates WHERE the
#: work runs, not WHETHER it runs.
_RECONCILE_OFFLOOP_OFF_WORDS = frozenset({"0", "false", "no", "off"})


def reconcile_offload_enabled() -> bool:
    """True (default) — the reconciler runs OFF the event loop.

    ``ENSEMBLE_EPHEMERAL_RECONCILE_OFFLOOP`` is read at CALL TIME (no
    restart): absent ⇒ OFF-LOOP; the stripped, lowercased value in
    ``{0, false, no, off}`` ⇒ ON-LOOP (the pre-fix inline behavior,
    byte-identical); ANY other value ⇒ OFF-LOOP (a garbage value must
    not silently move the work back onto the loop).

    Never raises: an unreadable environment defaults to OFF-LOOP (the
    fix's own direction — the seat is only moved back ON deliberately).
    """
    try:
        raw = os.environ.get(EPHEMERAL_RECONCILE_OFFLOOP_ENV_VAR)
    except Exception:
        return True
    if raw is None:
        return True
    return raw.strip().lower() not in _RECONCILE_OFFLOOP_OFF_WORDS


def _repo_root_for(workdir: str | None) -> str | None:
    """The repository root for ``workdir`` (cached git derivation)."""
    try:
        from daemon.services.ephemeral_router import _git_repo_root

        base = workdir or os.getcwd()
        return _git_repo_root(base)
    except Exception:
        return None


def _porcelain_delta(root: str) -> list[tuple[str, str]]:
    """ONE scoped enumeration: ``git status --porcelain -uall -- .agents``.

    Returns ``(status, repo_relative_path)`` pairs (rename/copy arrows
    resolved to their NEW path).  Any git failure ⇒ empty (best-effort).

    PATHSPEC UNCHANGED by the loop-starve fix (deliberate): the spec
    stays ``-- .agents``.  A statically narrower spec (e.g. only the
    manifest's ephemeral subtrees) CANNOT be proven equivalent to the
    dynamic per-project manifest layer — the vocabulary is DATA and can
    change between calls — so per the commission's rule the narrowing is
    DROPPED.  The cost is addressed at the SEAT (off-loop) and at the
    CLASSIFY (lexical-first anchor), not at the enumeration.
    """
    import subprocess

    try:
        proc = subprocess.run(
            # I8: -z — the records are NUL separated and RAW (a path with a
            # SPACE is not split, and a C-quoted path is never quoted).  The
            # v1 parser split on whitespace, so a path with a space lost its
            # prefix and the relocation hit a non-existent source.
            ["git", "status", "--porcelain", "-uall", "-z", "--", AGENTS_LITERAL],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=10.0,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if proc.returncode != 0:
        return []
    pairs: list[tuple[str, str]] = []
    for record in (proc.stdout or "").split("\0"):
        if len(record) < 3:
            continue
        status = record[:2]
        path = record[3:]
        # a rename/copy record is "R  <new>\0<old>\0" — the NEW path is
        # the live one and the OLD path follows in the next NUL record
        pairs.append((status, path))
    return pairs


def _mirror_rel(repo_rel: str) -> str | None:
    """``.agents/<rest>`` → ``.ephemeral/<rest>``; None when not anchored."""
    normalized = repo_rel.replace("\\", "/")
    if normalized == AGENTS_LITERAL:
        return ".ephemeral"
    if normalized.startswith(AGENTS_LITERAL + "/"):
        return ".ephemeral/" + normalized[len(AGENTS_LITERAL) + 1:]
    return None


def _relocate(root: str, repo_rel: str, mirror_rel: str) -> str:
    """Atomically move ``root/<repo_rel>`` → ``root/<mirror_rel>``.

    Same-filesystem ``os.replace`` under the filesystem module's
    ``_canonical_path_lock`` (the same per-path serialization the write
    tools use — a concurrent write_file to the same logical path
    contends on ONE lock key).

    Returns ``""`` on success, else the REASON the relocation was
    declined ("mirror-exists", "writer-active", "too-large",
    "cross-device", "failed").  The reason is REPORTED — a decline must
    never be silent, and it must never be reported as a success (F4: the
    note must not overclaim what happened).
    """
    src = Path(root) / repo_rel
    dst = Path(root) / mirror_rel
    try:
        import hashlib

        # F4: COPY-VERIFY-DELETE.  A direct os.replace splits content under a
        # concurrent writer: the copy lands PARTIAL (12 of 40 lines measured)
        # and the writer re-creates the source under .agents/.  The arm now
        # COPIES to the mirror, re-hashes the SOURCE, and deletes it ONLY
        # when the source is unchanged (same size + same hash) — otherwise
        # the source is LEFT in place for the writer to finish and the
        # report says so ("writer active; relocate manually").
        if dst.exists():
            # N2: a mirror file already exists — the relocating arm never
            # CLOBBERS router-written evidence silently.  The relocation
            # declines (the source stays put) and the conflict is logged.
            logger.warning(
                "ephemeral reconciler: mirror %s already exists — the "
                "relocation of %s is declined (a writer or the router "
                "already wrote it)",
                mirror_rel, repo_rel,
            )
            return "mirror-exists"
        # B3: streaming copy + size cap (no 3x RAM read). Hash via
        # hashlib.file_digest (streaming). Cap: refuse above 64 MiB.
        _SIZE_CAP = 64 * 1024 * 1024
        before_size = src.stat().st_size
        if before_size > _SIZE_CAP:
            logger.warning(
                "ephemeral reconciler: %s too large (%d bytes) — relocate "
                "manually", repo_rel, before_size,
            )
            return "too-large"
        h = hashlib.sha256()
        with open(src, "rb") as _f:
            for _chunk in iter(lambda: _f.read(65536), b""):
                h.update(_chunk)
        before_hash = h.hexdigest()
        dst.parent.mkdir(parents=True, exist_ok=True)
        # stream copy
        with open(src, "rb") as _s, open(dst, "wb") as _d:
            import shutil as _shutil
            _shutil.copyfileobj(_s, _d, length=65536)
        after_size = src.stat().st_size
        h2 = hashlib.sha256()
        with open(src, "rb") as _f:
            for _chunk in iter(lambda: _f.read(65536), b""):
                h2.update(_chunk)
        after_hash = h2.hexdigest()
        # F4 (mirror check): the copy itself must be byte-identical to the
        # source as it was at copy start.  A real background writer can
        # append DURING the copy so the mirror captures only a prefix while
        # the before/after source hashes still... no: before!=after catches
        # that.  The mirror check closes the remaining hole where the copy
        # is partial but the source happens to be unchanged between the two
        # hashes (e.g. a slow/truncated copy, or a writer that lands after
        # the after-hash).  In every such case the note must NOT claim a
        # relocation that did not fully happen.
        mirror_size = dst.stat().st_size
        mh = hashlib.sha256()
        with open(dst, "rb") as _f:
            for _chunk in iter(lambda: _f.read(65536), b""):
                mh.update(_chunk)
        mirror_hash = mh.hexdigest()
        copy_incomplete = (mirror_size, mirror_hash) != (before_size, before_hash)
        writer_active = (before_size, before_hash) != (after_size, after_hash)
        if copy_incomplete or writer_active:
            # A writer is still appending, or the copy was partial: LEAVE
            # the source alone and remove any partial mirror copy.
            try:
                dst.unlink()
            except OSError:
                pass
            logger.info(
                "ephemeral reconciler: writer active on %s — the file was "
                "left in place; relocate manually (F4)",
                repo_rel,
            )
            return "writer-active"
        try:
            from daemon.tools.filesystem import _canonical_path_lock

            _src_canon, lock = _canonical_path_lock(src)
        except Exception:
            lock = None
        if lock is not None:
            with lock:
                os.replace(src, dst)
        else:
            os.replace(src, dst)
        return ""
    except OSError as exc:
        # B4: EXDEV leaves an orphan mirror copy — remove it so the next
        # reconcile can retry.
        try:
            if dst.exists():
                dst.unlink()
        except OSError:
            pass
        logger.warning(
            "ephemeral reconciler: relocate failed for %s (%s: %s) — the "
            "file stays put; the commit-intent guard remains the last layer",
            repo_rel, type(exc).__name__, exc,
        )
        return (
            "cross-device"
            if getattr(exc, "errno", None) == errno.EXDEV
            else "failed"
        )


def _unstage_and_relocate(root: str, repo_rel: str, mirror_rel: str) -> bool:
    """Unstage a STAGED-NEW path and relocate it (I8).

    ``git rm --cached -- <path>`` drops the INDEX entry (the file stays on
    disk), then the file is relocated into the mirror.  Order matters: the
    unstage first, so the relocation never leaves a tracked copy behind.
    """
    import subprocess

    try:
        proc = subprocess.run(
            ["git", "rm", "--cached", "--", repo_rel],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=10.0,
        )
        if proc.returncode != 0:
            return False
    except (OSError, subprocess.TimeoutExpired):
        return False
    return not _relocate(root, repo_rel, mirror_rel)


def reconcile(*, workdir: str | None = None) -> str | None:
    """Post-call reconciliation. Returns a report note, or None.

    Arms (design §2.8 (b)): untracked ephemeral-shaped files are
    RELOCATED and reported; tracked-modified ephemeral-shaped files are
    REPORT-ONLY with the exact manual instruction.  Inert unless: the
    checkout is ADOPTING (the gate's ONE predicate), the kill-switch is
    not "0", and the delta carries an ephemeral-shaped path.
    """
    # Kill-switch arm: reconciler OFF at exactly "0".
    try:
        from daemon.config import ephemeral_redirect_enabled

        if not ephemeral_redirect_enabled():
            return None
    except Exception:
        return None

    root = _repo_root_for(workdir)
    if not root or not os.path.isdir(root):
        return None
    # BL-1 — the ONE activation set.  Consulted THROUGH the gate's
    # module namespace so the shared binding is provable (flipping the
    # gate's predicate flips the reconciler — no second check).
    if not _elg.checkout_is_adopting(root):
        return None

    merged, broken, _token = load_manifest_cached(root)
    if broken or merged is None:
        return None  # no vocabulary ⇒ route nothing, relocate nothing

    notes: list[str] = []
    # The PER-RECONCILE classify memo (the loop-starve fix): ONE dict
    # per invocation, keyed by the anchored REST string (the FULL rest —
    # a directory-prefix-only key is invalid: siblings under one
    # directory can match different patterns).  Thread-safety is by
    # construction — one worker thread per reconcile, NO module-level
    # cache and NO locks (CPython's dict get/set is GIL-atomic, and a
    # lost read-modify-write race would only cost a recomputation of an
    # identical result).
    memo: dict = {}
    for status, repo_rel in _porcelain_delta(root):
        mirror_rel = _mirror_rel(repo_rel)
        if mirror_rel is None:
            continue  # not root-anchored (e.g. legacy/.agents) — never touched
        if status.strip().startswith("D"):
            continue  # a deleted path is not a leak (porcelain " D" / "D ")
        try:
            durability, class_id, _pending = classify_path_detailed(
                os.path.join(root, repo_rel), merged, memo=memo
            )
        except Exception:
            durability, class_id = "durable", None
        if durability != "ephemeral":
            continue  # never touch a durable path
        if status == "??":
            reason = _relocate(root, repo_rel, mirror_rel)
            if not reason:
                notes.append(
                    f"[ephemeral-reconciled] {repo_rel} → {mirror_rel}  "
                    f"(class={class_id})"
                )
            else:
                # The decline is REPORTED with its reason — never silently,
                # and NEVER as a 'reconciled' (F4: the note must not
                # overclaim what happened).
                notes.append(
                    f"[ephemeral-declined] {repo_rel} — {reason}; "
                    f"relocate manually"
                )
        elif status == "A ":
            # STAGED-NEW (the file was created and `git add`ed in the SAME
            # call): the index entry must GO and the file must move.  The old
            # report-only arm handed out `git checkout -- <path>`, which
            # CANNOT succeed for a path that is absent from HEAD (I8).
            if _unstage_and_relocate(root, repo_rel, mirror_rel):
                notes.append(
                    f"[ephemeral-reconciled] {repo_rel} → {mirror_rel}  "
                    f"(class={class_id}; unstaged)"
                )
            else:
                _mdir = mirror_rel.rsplit("/", 1)[0] if "/" in mirror_rel else "."
                notes.append(
                    f"[ephemeral-leak] {repo_rel} is staged and new — "
                    f"relocate manually: git rm --cached -- {repo_rel} && "
                    f"mkdir -p {_mdir} && mv {repo_rel} {mirror_rel}"
                )
        else:
            # MODIFIED TRACKED ⇒ REPORT-ONLY: no auto-restore under a
            # possibly-running writer.  The exact manual instruction.
            notes.append(
                f"[ephemeral-leak] {repo_rel} is tracked and modified — "
                f"relocate manually: cp {repo_rel} {mirror_rel} && "
                f"git checkout -- {repo_rel}"
            )
    if not notes:
        return None
    return "\n".join(notes)
