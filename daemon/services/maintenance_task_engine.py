"""Maintenance task SELECTION ENGINE — which task to run, and why.

WHY THIS MODULE EXISTS
----------------------
The one-time / config-check task ledger has three halves: the CATALOG
(what the tasks ARE), the LEDGER (what HAS RUN), and the ENGINE (this
module).  The engine is the BRAIN: it reads the catalog's plain task
dicts and the ledger's duck-typed repository, and for every weekly run
decides, PER TASK, whether the task should be selected and why.  It also
executes the selected tasks (verifying first, applying only when a
verification fails and an ``apply`` block is declared) and records the
outcome, and it seeds the ledger (evidence-gated registration) and prunes
the window history.

The engine is PURE LOGIC over plain dicts and a duck-typed repo — it
imports neither the catalog module, the ledger model, nor the ledger
repository.  The repo answers exactly: ``get_row(task_id, window_key)``,
``list_rows(task_id|None)``, ``upsert(**kwargs)``, ``latest_success(task_id)``,
``prune(keep_windows=..., now_iso=...)``, ``count()``.

SELECTION ALGORITHM
-------------------
run-once:
    * a ``done`` row exists (``latest_success(task_id)`` is not None) ->
      NOT selected, reason ``verified-done``, next_action ``skip``.
      Never re-applied (the never-re-apply guarantee, VERIFIED-done only).
    * else a ``failed`` row with ``attempts >= MAX_RUN_ONCE_ATTEMPTS`` ->
      NOT selected, reason ``retry-exhausted``, next_action ``escalate``.
    * else -> selected, reason ``never-verified`` (no done row yet) or
      ``retry-after-failure``, next_action ``run``, window_key ``once``.
check-config:
    * ``latest_success(task_id)`` is None -> selected, reason ``never-checked``.
    * else ``age = now - completed_at``; ``age < CHECK_INTERVAL_DAYS`` ->
      NOT selected, reason ``checked-recently`` (detail carries the age in days).
    * ``age >= CHECK_INTERVAL_DAYS`` -> selected, reason ``check-due``.
    * window_key of a selected check-config = the current monthly window
      ``YYYY-MM`` (UTC).

RUN SEMANTICS (a task is DONE because it was VERIFIED, not because it ran)
---------------------------------------------------------------------------
1. VERIFY FIRST: run every check.  All pass -> ``done``, ``completed_at=now``,
   evidence = the per-check proof, APPLY NOTHING (never clobber a working
   config).
2. A check fails AND the task is run-once with an ``apply`` block -> apply
   the declared change, then RE-VERIFY.  All pass -> ``done``; else
   ``failed``.
3. A check fails and there is no ``apply`` block (check-config, or run-once
   without apply) -> ``failed``, ``last_error`` naming the failing check(s).
   A check-config NEVER mutates.
4. ``attempts`` increments on every attempt.  An attempt = a verification
   pass that ran (a task that verifies successfully without applying still
   counts as one attempt).
5. On failure: ``failed``, ``last_error`` set, ``completed_at`` stays NULL,
   evidence records the per-check results (observed value + which source
   was read).
6. Evidence dict: PER CHECK -> kind, target, ok, observed, source, error.
   A secret-shaped checked name yields ``{"present": bool}`` instead of
   the value.

7. A task that declares NO checks has had NOTHING verified, so it is NEVER
   ``done``: ``run()`` reports it ``failed`` (and attempts no apply — there
   is nothing to prove broken), ``seed()`` registers it ``unverified`` and
   ``check_task()`` reports it ``failed``.  The catalog loader requires at
   least one check; this is defence in depth for a direct API caller.

DRY RUN (plan mode must provably mutate NOTHING)
-------------------------------------------------
``run(..., dry_run=True)`` performs the CHECKS ONLY.  It NEVER calls
``apply_change`` (no file is written) and NEVER calls ``repo.upsert`` (no
ledger row is written).  Its outcomes describe what WOULD have happened:
``reason`` is ``"dry-run"``, ``status`` is NEVER ``"done"`` (nothing was
verified-and-recorded) and the ``detail`` names the check outcome and says
that the apply was withheld.

SEED SEMANTICS (evidence-gated registration — the first-class deliverable)
---------------------------------------------------------------------------
``seed()`` registers the catalog's tasks in the ledger.  For each task it
VERIFIES FIRST (same verifiers) and:
    * all checks pass -> ``done``, ``completed_at=now``, evidence = proof.
    * any check fails -> ``unverified`` (registered, NOT proven, NOT failed;
      no attempt was made), ``last_error`` naming the failing check(s) and
      the measured gap, evidence = per-check results.  NEVER ``done``,
      NEVER ``failed``.
    * an existing ``done`` row is NEVER downgraded by a later seed (a seed
      may only fill a gap); an existing ``failed`` row keeps ``failed``.
``seed()`` NEVER applies anything — it proves, it does not mutate.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any

CHECK_INTERVAL_DAYS = 30
MAX_RUN_ONCE_ATTEMPTS = 3

#: The message used whenever a task declares NO checks.  A task with no
#: checks has had NOTHING verified, so it can never be recorded ``done``.
_NO_CHECKS_DETAIL = "task declares no checks; nothing was verified"

_SECRET_NAME_RE = None
try:
    from daemon.services.maintenance_task_verifiers import _SECRET_NAME_RE as _snr
    _SECRET_NAME_RE = _snr
except Exception:  # pragma: no cover - verifiers always importable here
    import re

    _SECRET_NAME_RE = re.compile(
        r"password|passwd|secret|token|api[_-]?key|credential|"
        r"private[_-]?key|access[_-]?key|bearer|cookie|salt|signature",
        re.IGNORECASE,
    )


@dataclass(frozen=True)
class Decision:
    task_id: str
    task_type: str
    selected: bool
    reason: str
    detail: str
    window_key: str
    attempts: int
    last_success_at: str | None
    next_action: str  # "run" | "skip" | "escalate"


@dataclass(frozen=True)
class RunOutcome:
    task_id: str
    task_type: str
    status: str
    reason: str
    detail: str
    evidence: dict
    window_key: str
    attempts: int


# ── helpers ────────────────────────────────────────────────────────────────


def _monthly_window(now_iso: str) -> str:
    dt = datetime.fromisoformat(str(now_iso).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m")


def _parse_iso(s: Any) -> datetime:
    dt = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _age_days(now_iso: str, completed_at: str) -> float:
    delta = _parse_iso(now_iso) - _parse_iso(completed_at)
    return delta.total_seconds() / 86400.0


def _is_secret_name(name: Any) -> bool:
    if not isinstance(name, str):
        return False
    try:
        return bool(_SECRET_NAME_RE.search(name))
    except Exception:
        return False


def _checked_name(check: dict) -> str | None:
    if not isinstance(check, dict):
        return None
    if check.get("kind") == "json_key":
        return check.get("key")
    if check.get("kind") == "env_var":
        return check.get("name")
    return None


def _failing_summary(checks: list[dict], results: list) -> str:
    parts = []
    for c, r in zip(checks, results):
        if getattr(r, "ok", False):
            continue
        err = getattr(r, "error", None)
        if not err:
            err = f"expected {c.get('expected')!r}, observed {getattr(r, 'observed', None)!r}"
        parts.append(f"{c.get('kind')} {getattr(r, 'target', '')}: {err}")
    if not parts:
        return ""
    return "; ".join(parts)


def _build_evidence(checks: list[dict], results: list) -> dict:
    entries = []
    for c, r in zip(checks, results):
        name = _checked_name(c)
        secret = _is_secret_name(name)
        observed = getattr(r, "observed", None)
        if secret and not isinstance(observed, dict):
            # Derive a present/absent marker without leaking the value.
            present = observed not in (None, "absent", "unreadable")
            observed = {"present": bool(present)}
        entry = {
            "kind": getattr(r, "kind", c.get("kind")),
            "target": getattr(r, "target", ""),
            "ok": bool(getattr(r, "ok", False)),
            "observed": observed,
            "source": getattr(r, "source", ""),
            "error": getattr(r, "error", None),
        }
        entries.append(entry)
    return {"checks": entries}


def _run_checks(task: dict, *, now_iso: str, daemon_pid=None):
    from daemon.services.maintenance_task_verifiers import run_check

    checks = task.get("checks") or []
    results = [run_check(c, now_iso=now_iso, daemon_pid=daemon_pid) for c in checks]
    return checks, results


# ── plan ───────────────────────────────────────────────────────────────────


def plan(tasks: list[dict], repo, *, now_iso: str) -> list[Decision]:
    """Pure read-only selection plan.  Never mutates the repo or files."""
    out: list[Decision] = []
    for task in tasks or []:
        task_id = task["id"]
        task_type = task["type"]
        if task_type == "run-once":
            latest = repo.latest_success(task_id)
            if latest is not None:
                completed_at = latest.get("completed_at")
                out.append(
                    Decision(
                        task_id=task_id,
                        task_type=task_type,
                        selected=False,
                        reason="verified-done",
                        detail="verified-done: a done row exists; never re-applied",
                        window_key="once",
                        attempts=int(latest.get("attempts") or 0),
                        last_success_at=completed_at,
                        next_action="skip",
                    )
                )
                continue
            row = repo.get_row(task_id, "once")
            attempts = int(row.get("attempts") or 0) if row else 0
            if row is not None and row.get("status") == "failed" and attempts >= MAX_RUN_ONCE_ATTEMPTS:
                out.append(
                    Decision(
                        task_id=task_id,
                        task_type=task_type,
                        selected=False,
                        reason="retry-exhausted",
                        detail=f"retry-exhausted: {attempts} attempts >= {MAX_RUN_ONCE_ATTEMPTS}",
                        window_key="once",
                        attempts=attempts,
                        last_success_at=None,
                        next_action="escalate",
                    )
                )
                continue
            if row is not None and row.get("status") == "failed":
                reason = "retry-after-failure"
                detail = "retry-after-failure: previous attempt failed"
            else:
                reason = "never-verified"
                detail = "never-verified: no done row yet"
            out.append(
                Decision(
                    task_id=task_id,
                    task_type=task_type,
                    selected=True,
                    reason=reason,
                    detail=detail,
                    window_key="once",
                    attempts=attempts,
                    last_success_at=None,
                    next_action="run",
                )
            )
        else:  # check-config
            monthly = _monthly_window(now_iso)
            latest = repo.latest_success(task_id)
            if latest is None:
                out.append(
                    Decision(
                        task_id=task_id,
                        task_type=task_type,
                        selected=True,
                        reason="never-checked",
                        detail="never-checked: no successful check yet",
                        window_key=monthly,
                        attempts=0,
                        last_success_at=None,
                        next_action="run",
                    )
                )
                continue
            completed_at = latest.get("completed_at")
            attempts = int(latest.get("attempts") or 0)
            if completed_at is None:
                # Malformed success row — treat as due.
                out.append(
                    Decision(
                        task_id=task_id,
                        task_type=task_type,
                        selected=True,
                        reason="check-due",
                        detail="check-due: no completed_at stamp",
                        window_key=monthly,
                        attempts=attempts,
                        last_success_at=None,
                        next_action="run",
                    )
                )
                continue
            age = _age_days(now_iso, completed_at)
            if age < CHECK_INTERVAL_DAYS:
                out.append(
                    Decision(
                        task_id=task_id,
                        task_type=task_type,
                        selected=False,
                        reason="checked-recently",
                        detail=f"checked-recently: age={age:.2f} days",
                        window_key=monthly,
                        attempts=attempts,
                        last_success_at=completed_at,
                        next_action="skip",
                    )
                )
            else:
                out.append(
                    Decision(
                        task_id=task_id,
                        task_type=task_type,
                        selected=True,
                        reason="check-due",
                        detail=f"check-due: age={age:.2f} days",
                        window_key=monthly,
                        attempts=attempts,
                        last_success_at=completed_at,
                        next_action="run",
                    )
                )
    return out


# ── run ────────────────────────────────────────────────────────────────────


def run(tasks: list[dict], repo, *, now_iso: str, dry_run: bool = False, daemon_pid=None) -> list[RunOutcome]:
    decisions = plan(tasks, repo, now_iso=now_iso)
    dec_by_id = {d.task_id: d for d in decisions}
    out: list[RunOutcome] = []
    for task in tasks or []:
        task_id = task["id"]
        task_type = task["type"]
        decision = dec_by_id.get(task_id)
        window_key = decision.window_key if decision else ("once" if task_type == "run-once" else _monthly_window(now_iso))
        if decision is None or not decision.selected:
            # Not selected — skip without mutation.
            out.append(
                RunOutcome(
                    task_id=task_id,
                    task_type=task_type,
                    status="skipped",
                    reason=decision.reason if decision else "not-selected",
                    detail=decision.detail if decision else "not selected",
                    evidence={},
                    window_key=window_key,
                    attempts=decision.attempts if decision else 0,
                )
            )
            continue

        # Selected — execute.
        existing = repo.get_row(task_id, window_key)
        prev_attempts = int(existing.get("attempts") or 0) if existing else 0
        new_attempts = prev_attempts + 1
        first_attempted = (existing.get("first_attempted_at") if existing else None) or now_iso
        last_attempted = now_iso

        checks, results = _run_checks(task, now_iso=now_iso, daemon_pid=daemon_pid)
        # A task with NO checks has verified NOTHING - it is never "done".
        all_pass = bool(checks) and all(getattr(r, "ok", False) for r in results)

        apply_block = task.get("apply")
        is_run_once = task_type == "run-once"

        status = None
        completed_at = None
        last_error = None
        final_results = results
        final_checks = checks
        reason = None
        detail = None
        # A dry run counts NO attempt (nothing is recorded).
        attempts = prev_attempts if dry_run else new_attempts

        if not checks:
            # Nothing was verified: never "done".  No apply is attempted -
            # there is nothing to prove broken.
            status = "failed"
            completed_at = None
            if dry_run:
                reason = "dry-run"
                detail = (
                    f"{_NO_CHECKS_DETAIL}; apply withheld (dry run); "
                    "no attempt counted and no ledger row written (dry run)"
                )
            else:
                reason = "no-checks"
                detail = _NO_CHECKS_DETAIL
            last_error = _NO_CHECKS_DETAIL
        elif all_pass:
            if dry_run:
                # DRY RUN: nothing applied, nothing recorded, never "done".
                status = "unverified"
                completed_at = None
                reason = "dry-run"
                detail = (
                    "all checks passed; apply withheld (nothing applied); "
                    "no attempt counted and no ledger row written (dry run); "
                    "would be recorded as done"
                )
            else:
                status = "done"
                completed_at = now_iso
                last_error = ""
                reason = "verified"
                detail = "all checks passed; nothing applied (never clobber)"
        else:
            # A check failed.
            if is_run_once and apply_block is not None:
                if dry_run:
                    # DRY RUN: the apply is WITHHELD - apply_change is NEVER
                    # called, so a dry run cannot touch the filesystem.
                    failing = _failing_summary(checks, results)
                    status = "failed"
                    completed_at = None
                    reason = "dry-run"
                    detail = (
                        f"check failed: {failing}; apply withheld (dry run); "
                        "no attempt counted and no ledger row written (dry run)"
                    )
                    last_error = failing
                else:
                    # Apply then re-verify.
                    try:
                        from daemon.services.maintenance_task_verifiers import apply_change

                        ok_apply, src_apply, err_apply = apply_change(apply_block, now_iso=now_iso)
                    except Exception as exc:  # pragma: no cover - defensive
                        ok_apply, err_apply = False, str(exc)
                    checks2, results2 = _run_checks(task, now_iso=now_iso, daemon_pid=daemon_pid)
                    final_checks = checks2
                    final_results = results2
                    # A re-verify with NO checks proves nothing.
                    all_pass2 = bool(checks2) and all(getattr(r, "ok", False) for r in results2)
                    if all_pass2:
                        status = "done"
                        completed_at = now_iso
                        last_error = ""
                        reason = "verified-after-apply"
                        detail = "apply fixed the failing check(s)"
                    else:
                        status = "failed"
                        completed_at = None
                        reason = "apply-did-not-fix"
                        detail = "apply did not make all checks pass"
                        last_error = (
                            _failing_summary(checks2, results2) if checks2 else _NO_CHECKS_DETAIL
                        )
                        if err_apply and not ok_apply:
                            last_error = (last_error + "; apply error: " + str(err_apply)).strip("; ")
            else:
                status = "failed"
                completed_at = None
                if dry_run:
                    failing = _failing_summary(checks, results)
                    reason = "dry-run"
                    detail = (
                        f"check failed: {failing}; apply withheld (dry run) - "
                        "the task declares no apply block; no attempt counted "
                        "and no ledger row written (dry run)"
                    )
                    last_error = failing
                else:
                    reason = "check-failed"
                    detail = "one or more checks failed"
                    last_error = _failing_summary(checks, results)

        if status == "failed" and not last_error:
            last_error = _failing_summary(final_checks, final_results)

        evidence = _build_evidence(final_checks, final_results) if final_checks else {"checks": []}
        if status == "done" and not all_pass and not (is_run_once and apply_block):
            pass

        # Dry run: do not mutate (no ledger row is written at all).
        if not dry_run:
            repo.upsert(
                task_id=task_id,
                window_key=window_key,
                task_type=task_type,
                status=status,
                attempts=new_attempts,
                first_attempted_at=first_attempted,
                last_attempted_at=last_attempted,
                completed_at=completed_at,
                last_error=last_error,
                evidence=evidence,
                now_iso=now_iso,
            )

        out.append(
            RunOutcome(
                task_id=task_id,
                task_type=task_type,
                status=status,
                reason=reason or status,
                detail=detail or "",
                evidence=evidence,
                window_key=window_key,
                attempts=attempts,
            )
        )
    return out


# ── seed ───────────────────────────────────────────────────────────────────


def seed(tasks: list[dict], repo, *, now_iso: str, daemon_pid=None) -> list[RunOutcome]:
    out: list[RunOutcome] = []
    for task in tasks or []:
        task_id = task["id"]
        task_type = task["type"]
        window_key = "once" if task_type == "run-once" else _monthly_window(now_iso)
        checks, results = _run_checks(task, now_iso=now_iso, daemon_pid=daemon_pid)
        # A task with NO checks has proven NOTHING - it is never "done".
        all_pass = bool(checks) and all(getattr(r, "ok", False) for r in results)
        evidence = _build_evidence(checks, results) if checks else {"checks": []}

        existing = repo.get_row(task_id, window_key)
        existing_status = existing.get("status") if existing else None

        if all_pass:
            # Never downgrade an existing done row (already done). Fill gap otherwise.
            if existing_status == "done":
                out.append(
                    RunOutcome(
                        task_id=task_id,
                        task_type=task_type,
                        status="done",
                        reason="already-done",
                        detail="existing done row preserved; seed does not downgrade",
                        evidence=existing.get("evidence") or existing.get("evidence_json") or evidence,
                        window_key=window_key,
                        attempts=int(existing.get("attempts") or 0),
                    )
                )
                continue
            # If existing failed, keep failed (seed never overwrites a failure with done? 
            # Brief: existing failed row keeps failed. But all checks pass now...
            # "an existing 'failed' row keeps 'failed'." So do not upgrade failed to done via seed?
            # Brief seed: all checks pass -> done. But also "an existing 'failed' row stays 'failed'."
            # These conflict only if a failed row exists but checks now pass. Keep failed per explicit rule.
            if existing_status == "failed":
                out.append(
                    RunOutcome(
                        task_id=task_id,
                        task_type=task_type,
                        status="failed",
                        reason="existing-failed-preserved",
                        detail="existing failed row preserved by seed",
                        evidence=existing.get("evidence") or existing.get("evidence_json") or evidence,
                        window_key=window_key,
                        attempts=int(existing.get("attempts") or 0),
                    )
                )
                continue
            # Upsert done.
            prev_attempts = int(existing.get("attempts") or 0) if existing else 0
            repo.upsert(
                task_id=task_id,
                window_key=window_key,
                task_type=task_type,
                status="done",
                attempts=prev_attempts,
                first_attempted_at=(existing.get("first_attempted_at") if existing else None),
                last_attempted_at=(existing.get("last_attempted_at") if existing else None),
                completed_at=now_iso,
                last_error="",
                evidence=evidence,
                now_iso=now_iso,
            )
            out.append(
                RunOutcome(
                    task_id=task_id,
                    task_type=task_type,
                    status="done",
                    reason="verified",
                    detail="all checks passed; registered as done",
                    evidence=evidence,
                    window_key=window_key,
                    attempts=prev_attempts,
                )
            )
        else:
            failing = _failing_summary(checks, results) if checks else _NO_CHECKS_DETAIL
            # Existing done row never downgraded.
            if existing_status == "done":
                out.append(
                    RunOutcome(
                        task_id=task_id,
                        task_type=task_type,
                        status="done",
                        reason="already-done",
                        detail="existing done row preserved; seed does not downgrade",
                        evidence=existing.get("evidence") or existing.get("evidence_json") or evidence,
                        window_key=window_key,
                        attempts=int(existing.get("attempts") or 0),
                    )
                )
                continue
            # Existing failed row stays failed.
            if existing_status == "failed":
                out.append(
                    RunOutcome(
                        task_id=task_id,
                        task_type=task_type,
                        status="failed",
                        reason="existing-failed-preserved",
                        detail="existing failed row preserved by seed",
                        evidence=existing.get("evidence") or existing.get("evidence_json") or evidence,
                        window_key=window_key,
                        attempts=int(existing.get("attempts") or 0),
                    )
                )
                continue
            # Otherwise register as unverified (no attempt made).
            prev_attempts = int(existing.get("attempts") or 0) if existing else 0
            repo.upsert(
                task_id=task_id,
                window_key=window_key,
                task_type=task_type,
                status="unverified",
                attempts=prev_attempts,
                first_attempted_at=(existing.get("first_attempted_at") if existing else None),
                last_attempted_at=(existing.get("last_attempted_at") if existing else None),
                completed_at=None,
                last_error=failing,
                evidence=evidence,
                now_iso=now_iso,
            )
            out.append(
                RunOutcome(
                    task_id=task_id,
                    task_type=task_type,
                    status="unverified",
                    reason="no-checks" if not checks else "unverified",
                    detail=(
                        _NO_CHECKS_DETAIL
                        if not checks
                        else f"checks failed: {failing}"
                    ),
                    evidence=evidence,
                    window_key=window_key,
                    attempts=prev_attempts,
                )
            )
    return out


# ── prune ──────────────────────────────────────────────────────────────────


def prune(*args, tasks=None, repo=None, now_iso=None, keep_windows: int = 12, **kwargs):
    """Delegate to the repo.  Accepts tasks positionally or by keyword
    (tasks is unused — the repo owns the retention logic)."""
    if len(args) >= 1 and tasks is None:
        tasks = args[0]
    if len(args) >= 2 and repo is None:
        repo = args[1]
    if now_iso is None:
        now_iso = kwargs.get("now_iso")
    if now_iso is None:
        # fall back to utc now
        now_iso = datetime.now(timezone.utc).isoformat()
    return repo.prune(keep_windows=keep_windows, now_iso=now_iso)


# ── single-task check (CLI support) ────────────────────────────────────────


def check_task(task, *, now_iso: str = "", repo=None, daemon_pid=None, **kwargs):
    checks, results = _run_checks(task if isinstance(task, dict) else {}, now_iso=now_iso, daemon_pid=daemon_pid)
    # A task with NO checks has proven NOTHING - it is never "done".
    all_pass = bool(checks) and all(getattr(r, "ok", False) for r in results)
    evidence = _build_evidence(checks, results) if checks else {"checks": []}
    if not checks:
        status, reason, detail = "failed", "no-checks", _NO_CHECKS_DETAIL
    elif all_pass:
        status, reason, detail = "done", "verified", "all checks passed"
    else:
        status, reason, detail = "failed", "check-failed", _failing_summary(checks, results)
    return RunOutcome(
        task_id=(task.get("id") if isinstance(task, dict) else str(task)),
        task_type=(task.get("type") if isinstance(task, dict) else "check"),
        status=status,
        reason=reason,
        detail=detail,
        evidence=evidence,
        window_key="once",
        attempts=0,
    )


# Aliases for the CLI's single-task check lookup.
check = check_task
verify_task = check_task
run_checks = check_task
