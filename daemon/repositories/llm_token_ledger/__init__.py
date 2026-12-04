"""M1 token-ledger repository package (learning-engine Phase 3, T3.1).

Deliberately re-exports nothing: consumers import from ``.models`` and
``.repository`` so the table definition and the write surface stay
separate from the policy that uses them (the husk-recovery package
precedent).

* :mod:`daemon.repositories.llm_token_ledger.models` — the ``M1``
  SQLModel declaration (the PINNED schema contract).
* :mod:`daemon.repositories.llm_token_ledger.repository` — the
  ``M1Repository`` batch-write surface (the drainer's ONLY caller).
"""
