"""The ``instance_supersessions`` repository package (chat-bound instance lifecycle P1).

The DEDICATED supersession record: the state machine (``status``) +
handle list (``released_handles``) + the two routing facts
(predecessor/successor) + the binding key. The ``instance_ops_audit``
row (action ``instance_supersede``) is its ACT-SIDE MIRROR ONLY (plan
§8.2/§8.6) — the fence and the reconcile read THIS table, never the
ledger.

Deliberately re-exports nothing (the husk-recovery package precedent):
consumers import from ``.models`` and ``.repository`` so the record
substrate stays separate from the policy that uses it.
"""
