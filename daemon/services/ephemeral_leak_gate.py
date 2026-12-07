"""I/O wrapper for the commit-intent guard (Phase 1 T1.4)."""
from daemon.tools import _git_commit_guard as _guard


def check_commit_intent(*a, **k):
    return _guard.check(*a, **k)


def check(*a, **k):
    return _guard.check(*a, **k)


# re-export aliases
inspect = _guard.inspect
guard = _guard.guard
