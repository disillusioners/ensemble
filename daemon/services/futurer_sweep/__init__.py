"""THE FUTURER OVERNIGHT SWEEP — the dormant, contract-pinned provider.

This package is the CODE half of the futurer's overnight sweep (plan §2.1
S3).  It ships DORMANT: no engine ``JobSpec``, no timer, no asyncio task,
no ``source_configs`` row, no file write, no import-time side effect beyond
the registry's dict.

THE MODULES
------------

``registry``      the provider-neutral, string-keyed riding-block registry
                  (the seam the spine calls BY ID at render time);
``contract_pack`` the vendored contract — pure data, stdlib only;
``flags``         the ONE arm switch (``ENSEMBLE_FUTURER_SWEEP_ENABLED``,
                  default OFF, read at call time);
``subjects``      the daemon-side, read-only subject selection;
``consult``       the ONE-job consult dispatch on an existing queue;
``writer``        the ONLY writer of sweep outputs (board first, POK second);
``delivery``      the LIVE delivery route (posts to the Ari room);
``provider``      the block producer + its SELF-REGISTRATION.

NO IMPORT-TIME SIDE EFFECTS
---------------------------

This ``__init__`` imports NOTHING from the submodules on purpose: importing
the package must not register a provider, start a timer or touch a store.
The provider registers ITSELF when ``daemon.services.futurer_sweep.provider``
is imported — and the SPINE never imports the provider (it resolves the
block by STRING at render time, which is what makes the pre-merge window
safe).
"""
