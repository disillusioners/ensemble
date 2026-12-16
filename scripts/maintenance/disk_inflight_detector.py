#!/usr/bin/env python3
"""In-flight disk-cleanup DETECTOR — is a disk / worktree-reclaim lane already running?

WHY THIS EXISTS
---------------
The Emperor's standing order (2026-12-01): "when disk reach 90% cap -> run
maintenance task for disk right away; check every hour; if threshold match ->
trigger/create cleanup task (parallel queue)".  The hourly alert rule was
rewritten THREE times and each rewrite MOVED the failure instead of removing
it: it kept claiming "work already in flight" because of UNRELATED jobs.  A
guard written from one example is not a guard.  So the detector is a FUNCTION,
the counter-examples are TEST FIXTURES, and CI catches the regression instead
of an hourly alarm.

SCOPE (applied FIRST — before any message is touched)
------------------------------------------------------
A candidate row is IN SCOPE iff::

    project_id == <--project-id>  AND  agent_id IN (<--agents>)

Defaults: project ``83da04de-a410-4fb5-9e92-251a99d28a52`` (agents-ensemble),
agents ``leader`` / ``maintenancer``.

The scope filter is applied in SQL — a NON-SCOPED row is NEVER fetched and
NEVER influences the verdict in EITHER direction (whatever its status or its
message text says).  The candidate query carries NO status filter: liveness is
evaluated per row AFTER the scope filter, in Python (see LIVENESS below).

LIVENESS (Leader ruling, 2026-12-01 — final; AMENDED 2026-12-01, item d2)
-------------------------------------------------------------------------
THE IN-FLIGHT CLAIM IS BOUND TO THE OWNER — the instance that actually runs
the lane — NOT to a state on the job row.  THE SAFETY DIRECTION (the gate
suppresses a DESTRUCTIVE action): a FALSE POSITIVE blocks a sweep (safe, but
a permanent lock); a FALSE NEGATIVE runs a destructive pass against a live
lane (that is the incident).  So the HOLD is the DEFAULT, every exclusion
needs POSITIVE PROOF that the row cannot be, or become, a destructive pass,
and when liveness cannot be determined the row COUNTS AS IN FLIGHT.

A scoped row is LIVE (in flight) iff::

    the OWNER probe says LIVE or UNKNOWN        # F1: the OWNER decides FIRST
    OR ( owner DEAD / ABSENT / NONE
         AND deleted_at IS NULL                # F1: a tombstone never re-selects
         AND the leg below holds )

    # (A) TERMINAL job row — the APPROVED leg, UNCHANGED:
    (admission_state IN ('done', 'dead')
     AND the bound instance is ENGAGED
     AND age(instances.last_activity_at) <= --idle-grace-s)   # default 6h
    # (B) NON-TERMINAL job row — the OWNER leg (2026-12-01 amendment):
    (admission_state NOT IN ('done', 'dead')
     AND the bound instance is ENGAGED and fresh)  # the OWNER is the lane

* THE OWNER IS PROBED FIRST (F1 review round).  Deleting the JOB row does
  NOT stop the INSTANCE: ``job_delete`` has no terminality guard
  (daemon/tools/job_queue.py:2046) and ``JobRepository.soft_delete`` writes
  ``deleted_at`` with no admission_state check, so an operator who
  soft-deletes an ACTIVE cleanup lane's job must NOT release the gate while
  the lane is still running its pass.  ``deleted_at`` excludes a row ONLY on
  positive proof that it can neither be running now nor be selected again:
  EVERY queue selection / recovery query filters ``deleted_at IS NULL``
  (repository.py:1927, :1949, :2025 for the QUEUED claim path and
  :1971-1972 for the ACTIVE recovery path) and ``start_job_atomic`` relies
  on exactly that (repository.py:3738-3741).
* (A) is the APPROVED leg, UNCHANGED.  A terminal job row is over; only a
  POSITIVELY engaged+fresh instance keeps it alive (the ordering asymmetry
  below).  An unreadable owner there does NOT resurrect the row: the job row
  is terminal, so it cannot become a destructive pass — and neither does an
  ABSENT owner, because the daemon's recovery selection is
  ``admission_state == 'active'`` ONLY (repository.py:1971-1972), so a
  terminal job is never re-spawned.
* (B) is the 2026-12-01 AMENDMENT (item d2).  For a NON-TERMINAL job row the
  row's own state is NOT the claim.  ``admission_state IN ('queued','active')``
  used to mean LIVE with NO age bound and NO owner check, so a stuck row held
  the gate FOREVER.  Now the OWNER decides.
* OWNER LIVENESS (the probe) — the bound instance:
    - ENGAGED (``running`` / ``waiting_children`` / ``idle`` / ``paused``) and
      fresh -> the owner is a LIVE lane;
    - ``paused`` -> LIVE WHATEVER THE STAMP SAYS: a paused instance's
      ``last_activity_at`` FREEZES at pause time (no turns run while paused),
      and the house's pattern is Pause-First-Then-Quiesce — a forgotten pause
      is a VISIBLE, human-clearable lock (terminate the instance), the safe
      direction.  Clearing the gate for it would be the false-negative class
      (the sweep runs, and the paused lane runs its own pass on resume);
    - ``running`` with a FROZEN stamp (older than ``--idle-grace-s``, the
      PRE-EXISTING 6 h window — now load-bearing for non-terminal rows too,
      NOT an invented window) -> DEAD: this is the house's wedge tell and the
      13-hour blueprinter's REAL shape (POK
      ``verify-01-never-started-detector``: running + zero checkpoints +
      pending never-started TASK).  It is the ONE staleness-based exclusion
      in the DEAD set — a DELIBERATE trade;
    - ``waiting_children`` / ``idle`` with a stale stamp -> NOT positive
      proof of death (a waiting_children owner may have children mid-pass; an
      idle owner with a non-terminal row is a never-started shape) -> liveness
      UNKNOWN -> the row COUNTS AS IN FLIGHT (fail closed) + a warning;
    - TERMINAL (``completed`` / ``terminated`` / ``error`` / ``failed``) -> the
      owner is DEAD: the row does NOT count;
    - the instance ROW IS ABSENT (a bound ``instance_id`` with no instance
      row) -> LEG-DEPENDENT (F2 review round): the daemon stamps
      ``instance_id`` in the same UPDATE that makes the job ACTIVE
      (repository.py:3727-3744) and creates the instance row only afterwards
      (job_processor.py:1686), and its recovery path treats the shape as
      RE-SPAWNABLE (job_processor.py:1290).  So on a NON-TERMINAL job row it
      HOLDS (the row can still become a destructive pass), and on a TERMINAL
      job row it is proof of death (never re-spawned).  RESIDUAL, bounded by
      the daemon's own policy: a non-terminal row whose re-spawn keeps
      failing holds the gate until the daemon dead-letters the job
      (``dead`` => leg A => cleared) or an operator cancels / soft-deletes it
      (a cancellation lands in ``done`` => leg A; a soft-delete is cleared by
      the tombstone rule on the same queue-filter proof);
    - NOT ENGAGED (``waiting`` / ``queued``) -> the owner is not running
      anything: the row does NOT count;
    - UNREADABLE / UNRECOGNIZED -> liveness is UNKNOWN -> the row COUNTS AS
      IN FLIGHT (fail closed) and a warning names the row.
* NEVER-STARTED HUSK — the ONLY place an age ceiling may stand in for the
  liveness probe: a row that never bound an instance AND is older than the
  never-started window is a stuck husk (it will never start), so it does NOT
  count — BUT ONLY IF NEITHER PAUSE LEVEL HOLDS IT.  The ceiling is the one
  place this predicate can clear a row that will still be dispatched, and a
  paused queue is exactly that case: the row is not a husk, it is WAITING,
  and it dispatches the moment the queue unpauses.  THE DAEMON HAS TWO
  PERSISTED, DISPATCH-BLOCKING LEVELS and honours them identically
  (job_processor.py:1024-1027 Level 2 "if queue.is_paused: continue", then
  :1029-1057 Level 1 the project master pause; the two-level design is stated
  at :66-67 and :952-954), so the gate must too:
    - the PROJECT queue (``projects.job_queue_paused``) is PAUSED -> the row
      COUNTS AS IN FLIGHT (+ a warning naming the PROJECT level), whatever
      its age;
    - the PROJECT pause state is UNREADABLE -> treated as PAUSED -> the row
      COUNTS AS IN FLIGHT (+ a warning).  It DOMINATES every queue state, and
      it DELIBERATELY diverges from the daemon's own dispatch path, which
      fails OPEN on a lookup error (job_processor.py:1046-1052, "treating as
      unpaused"): the queue must keep making progress, but the gate must not
      release on an unknown;
    - the project is readable and NOT paused, and THE ROW'S OWN QUEUE
      (``job_queues.is_paused``, reached via ``job_queue_items.queue_id``) is
      PAUSED -> the row COUNTS AS IN FLIGHT (+ a warning naming the QUEUE
      level);
    - the row's own queue is attached but its pause state is UNREADABLE (the
      join found no ``job_queues`` row) -> treated as PAUSED -> the row
      COUNTS AS IN FLIGHT (+ a warning);
    - NO QUEUE IS ATTACHED (``queue_id`` is NULL — the model's own
      "None = skip queue, execute immediately") -> the QUEUE LEVEL IS
      INAPPLICABLE, i.e. "not paused".  It is NOT "unreadable": treating it
      that way would make every ownerless row hold forever — the exact
      permanent-lock class this amendment set out to remove;
    - neither level paused (or no queue attached) and older than the window
      -> NOT in flight.
  The window is 45 minutes, aligned to the house's existing stuck-detection
  notion (POK ``verify-01-never-started-detector``: never-started-running =
  running + zero checkpoints + pending never-started TASK aged > 45 min).
  The row's own ``created_at`` is the age proxy: a never-started job row's
  creation instant IS its task's creation instant.  WITHIN the window the
  row COUNTS AS IN FLIGHT (fail closed — it may still start).  THE AGE
  CEILING NEVER REPLACES THE OWNER PROBE: a row WITH a bound instance is
  judged by the owner alone.
  RESIDUAL (named, not fixed): this covers the OPERATOR-PAUSE case only (at
  EITHER level).  A queued row stalled by SCHEDULER-DOWN or by BACKPRESSURE
  still clears after the window, because age alone is not proof the row will
  never be dispatched — the blast radius is not fully closed; the window
  remains a bounded-loss trade, not a proof.

* ENGAGED instance states: ``running``, ``waiting_children``, ``idle`` (plus
  ``paused`` if it ever appears).  Vocabulary census — FROZEN SNAPSHOT,
  measured 2026-12-01 (a live-population count, NOT a commit-anchored fact;
  it drifts as rows move — never cite it as present-state, T3 rule): 5886
  live ``instances`` rows: completed 5769, terminated 88, error 13, running
  11, waiting_children 4, idle 1; ``processing`` / ``paused`` / ``waiting`` /
  ``queued`` / ``failed`` have ZERO rows at the snapshot (documented as
  UNOBSERVED).
* TERMINAL instance states: completed, terminated, error, failed.
* NO linked instance (``instance_id IS NULL``) -> there is no owner to probe,
  so the NEVER-STARTED-HUSK rule above applies (the age ceiling is the only
  thing that may stand in for the owner probe, and only here).
* Otherwise (terminal job + non-engaged or stale instance) -> NOT in flight
  and its messages are NEVER read.
* ORDERING ASYMMETRY (deliberate): the INSTANCE row moves BEFORE the job row
  in both directions (a maintenancer lane's instance completed at 05:51:44Z
  and only THEN did the job row flip to done; a leader lane's instance was
  still ``waiting_children`` while its job row was already done).  The
  instance leg is therefore the fresher truth — in BOTH directions now: a
  terminal job row can still be LIVE (leg A), and a NON-terminal job row
  whose owner is terminal is NOT (leg B).
* UNRECOGNIZED / absent ``admission_state`` -> treated as NON-TERMINAL: the
  row goes through leg (B) — the OWNER decides — and a ``warnings`` entry
  names the row and the unrecognized value.
* ``task.status`` is PER-TURN and is NEVER consulted for terminality (leader
  ruling 2026-12-01: 30f1ca18 was active/completed while its job was still
  running; 1417bb79 was active/cancelled while its instance kept emitting
  reports).  It is captured as EVIDENCE only — it never feeds the verdict,
  and the candidate query does not even select it.
* A PAUSED row counts as IN FLIGHT (it holds the claim) — ``paused`` is not a
  terminal state in the repo's canonical vocabulary
  (``daemon/services/work_status.py`` ``is_terminal``).

THE CENSUS IS A TWO-LEDGER READ
------------------------------
A dispatch lives in BOTH ledgers: the parent-facing ``job_queue_items`` row
AND the child-facing live ``message_queue`` row (status pending / ready /
processing / retrying).  ``attribute_child_dispatches`` pairs them (a child
dispatch is attributed to the job row its ``source=internal_agent:<parent>``
names; a dispatch mirrored into both tables is de-duplicated), because a
``send_message(load_skill=...)`` dispatch appends a ``<meta>`` trailer AFTER
its typed kind token and the child dispatch is the only place that token
survives.  CONSEQUENCE FOR PRIVILEGES: a DB role without SELECT on
``message_queue`` makes the WHOLE census fail closed (``measurement:
degraded``, ``in_flight: null``, ``suppression_reason: ledger_read_failed``,
EXIT_FAILURE) — a blind census must never read as "nothing in flight".  The
role needs SELECT on ``job_queue_items``, ``instances``, ``projects``,
``job_queues``, ``event`` and ``message_queue``.

INSTRUCTION MATCHING (only for scoped + LIVE rows)
----------------------------------------------------
THE LEGACY FALLBACK IS A STEM MATCH, NOT A BARE-WORD MATCH (ruling 1,
board note 1112).  A row matches when ANY USER-role carrier's FULL text
STARTS WITH the stem::

    COMMISSION — worktree        (em dash / en dash / hyphen; word boundary
                                  after "worktree": space, "/" or end-of-line)

The carriers (USER-role content only):

  (i)   the FULL ``job_queue_items.message`` column — the commission
        instruction carried on the job row.  Populated for 7594/7594 rows
        across every dispatch path (api, scheduler, auto-scan, agent:ari,
        discord bots, experience, skill_evolution) — FROZEN SNAPSHOT,
        measured 2026-12-01 (a live-population count, NOT a commit-anchored
        fact; it drifts as rows move — never cite it as present-state).
  (ii)  FULL-content ``event`` rows with ``kind='message_received'`` and
        ``data->>'role' = 'user'`` — the role-tagged SQL-readable analogue of
        the tool's user-role message stream.  This carrier holds FOLLOW-UP
        instructions that the ``limit=12`` window drops (the 05:33:19Z
        "FOLLOW-UP PASS ... Reclaim ..." on the leader lane has NO
        ``job_queue_items`` counterpart — it is EVENT-ONLY).
  (iii) ``job_messages(job_id, limit=12)`` — the checkpoint-derived view of
        ``daemon/tools/job_queue.py::job_messages``.  This detector does NOT
        decode the LangGraph ``messages`` channel (it is MSGPACK inside
        ``checkpoint_blobs`` and is not SQL-readable), so carrier (iii) is not
        available on this path.

A BARE-WORD match ("the text mentions worktree OR reclaim ANYWHERE") is
FORBIDDEN: it classified any scoped leader whose brief merely MENTIONS the
word (measured: 73a6bbdb "NEW worktree", 63dbdad1 "skill WORKTREE-RECLAIM")
as a reclaim lane.  Matching is done on the FULL text — matching a 200-char
truncated snippet is FORBIDDEN (defect 344c71bf): the ``job_messages`` view
cuts each message to 200 chars, but a keyword can sit past the cut.

REPORTING PRECEDENCE (deep review F15)
--------------------------------------
LIVENESS IS COMPUTED FIRST, THEN THE LANE KIND.  The two are independent
questions and the payload answers both:

* a row that is NOT live is reported ``live=False`` — it is neither in flight
  nor blocking, whatever its text says;
* a row that IS live but is NOT a cleanup lane (a post-cutoff token-less
  maintenancer, a non-cleanup typed token) is reported as
  "not a cleanup lane" — NEVER as dead.  Its liveness is not the claim; the
  claim is that it does not hold a cleanup claim.

THE TYPED TOKEN IS READ FROM THE ROW'S OWN COMMISSION ONLY (F16 — LEADER
RULING, KEEP THE CARRIER RESTRICTION)
-----------------------------------------------------------------------------
Note 1112 authorises the ``kind=`` token on the DISPATCH TEXT ONLY — the
row's own commission (``job_queue_items.message``).  It authorises NO other
carrier.  The detector therefore NEVER parses a token out of the
instance-scoped event stream.  This is MEASURED, not accidental: the skill
lane's instance stream contains the RULING'S OWN TEXT ("kind=worktree-reclaim
=> RECLAIM lane", quoted in the dispatch that briefed this lane), so
scanning the event stream would make the detector match the very ruling
that describes it and classify the skill lane as a RECLAIM lane — the
inverse of the ruling.  The STEM fallback (a DIFFERENT rule, the pre-vocabulary
one) legitimately reads the event stream, because a follow-up lane's stem
arrives there (be373df2).

KIND — the TYPED TOKEN WINS OVER WORDING (board note 1112, 2026-12-01)
--------------------------------------------------------------------
1. the row's own commission carries ``kind=worktree-reclaim`` -> IN FLIGHT,
   kind ``reclaim``;
2. it carries ``kind=disk-cleanup`` -> IN FLIGHT, kind ``disk``;
3. it carries ANY OTHER typed token (e.g. ``kind=skill-authoring``) -> the
   row is NOT a cleanup lane: EXCLUDED from the verdict entirely — neither in
   flight nor blocking, and its messages are never read;
4. NO typed token -> the LEGACY fallback (lanes dispatched BEFORE the
   vocabulary existed):
   * ``agent_id == 'maintenancer'`` -> IN FLIGHT, kind ``disk`` (matching
     text is NOT required);
   * ``agent_id == 'leader'`` AND the instruction matches -> IN FLIGHT, kind
     ``reclaim``;
   * scoped + LIVE + instruction UNREADABLE (no carrier readable — fetch
     error or zero user-role messages on every carrier) -> IN FLIGHT, kind
     ``unknown`` (conservative).

A typed token also beats unreadability: a token-classified row needs no
instruction.  The token is read from the row's OWN commission (the
``job_message`` carrier) — never from the instance-scoped event stream, which
carries other lanes' traffic (measured: the skill lane's instance received
the ruling's own text, which contains ``kind=worktree-reclaim``).

TWO-SAMPLE RULE
---------------
``disk_pct`` is the Use% of the filesystem holding the project home, computed
with ``os.statvfs`` (df semantics)::

    total = f_blocks * f_frsize
    used  = (f_blocks - f_bfree) * f_frsize
    avail = f_bavail * f_frsize
    pct   = 100 * used / (used + avail)

Each run persists its sample to a state file (atomic tmp + ``os.replace``).
``sustained_pct`` is ``min(previous_sample, current_sample)`` when a previous
sample exists AND is fresh (age < ``--max-sample-age-s``, default 2h); else
``None`` (no sustained evidence).

``action_needed``  = sustained_pct is not None AND sustained_pct >= threshold
                     AND in_flight == []
``relay_needed``   = the same expression against ``--relay-threshold``.  This
                     is the HUMAN-RELAY gate and it is deliberately SEPARATE
                     from ``action_needed``: a higher bar for paging a human
                     than for queueing a cleanup task.  LEADER RULING
                     (2026-12-01, RECORDED): BOTH keep the ``in_flight == []``
                     conjunct — it is conservative and matches the ruling;
                     changing it is a semantics change that would need its own
                     round.  This decision is mirrored in the fixture's
                     ``schema_notes`` (relay_needed_ruling_2026_12_01) for the
                     Phase-2 skill lane; the Phase-2 skill FILES are a separate
                     commission (do not write them from the detector lane).

VELOCITY TRIGGER (the burst the level trigger cannot see)
-------------------------------------------------------
On 2026-12-05 the filesystem holding the project home fell from 71.15 GiB free
to 52.57 GiB free inside 34 minutes, peaking at 13.9 GiB/h — and the driver
ENDED before 90% was reached.  The LEVEL trigger never fired, and it CANNOT:
a level trigger is structurally blind to a burst that starts AND finishes
between two samples.  So the detector grew a SECOND trigger, on the VELOCITY
of the free bytes.

THE RULES (the math lives in ``scripts/maintenance/disk_velocity.py`` — PURE
functions, no I/O; this file is the wiring):

* FREE-BYTES SAMPLING: every sample carries the filesystem's FREE BYTES
  (bytes, never a percentage) with the sample's OWN timestamp.  ONE sampler:
  ``disk_usage_pct`` returns a float that ALSO carries the byte counts of the
  SAME ``statvfs`` call, so the percentage and the free bytes can never
  disagree and the tree is never counted twice.
* A RATE IS A BAND, NEVER A POINT: the same event reads as 7.63 GiB/h in one
  window and 1.26 GiB/h net in another (df sawtooths; one 209-second window
  moved -143 KB net).  Every rate is reported as ``low..high`` WITH the
  window and the sample count stated alongside.
* A RATE FROM ONE INTERVAL IS FORBIDDEN: the window must hold at least
  ``VELOCITY_MIN_SAMPLES`` (4) samples, and the peak leg must span at least
  2 adjacent intervals.  Below the floor the rate is ``None`` — unknown,
  never a guess.
* THE ACTION SELECTS ON BYTES: the threshold is derived in bytes (the
  percentage is the ceiling, never the selector).
* THE TRIGGER THRESHOLD IS DERIVED, NOT INVENTED: the reference peak is the
  measured 13.9 GiB/h of the 2026-12-05 event, and the stated headroom is
  half of it, so the trigger fires at 6.95 GiB/h of SUSTAINED depletion (or
  at a projection that reaches 90% within 6 h, or at 6.95 GiB of
  event-attributed consumption).  A trigger pinned AT the reference peak
  would have missed the very event it was derived from; the headroom is
  what makes the reference peak a TRIGGER and not a memorial.
* The VELOCITY trigger is a SECOND, ADDITIVE trigger: it ORs into
  ``action_needed`` (still with the ``in_flight == []`` conjunct, so two
  destructive passes can never overlap).  It does NOT touch ``relay_needed``:
  the relay stays the human-facing level gate at >= 95%, and the velocity
  trigger exists precisely so the ACTION happens WITHOUT waiting for a human.

EVENT-DRIVEN TRIGGER INPUTS: the detector CONSUMES an event-input file
(``--events-file``; default ``$XDG_STATE_HOME/ensemble/disk-events.json``)
carrying the four inputs the system knows about — a lane cut a new stage
tree, a run completed leaving residue, a test leaking faster than the
recency floor, and a stage tree superseded by a successful promote.  Each
event contributes DETERMINISTICALLY to the trigger (a byte floor, a rate
floor, or a reclamation).  This is an INPUT SURFACE, not a new dispatcher.
An unknown event kind is EXCLUDED, never coerced.

POLLING CADENCE CONTRACT: the detector runs on the house's hourly disk
threshold schedule.  That cadence is a MEASUREMENT cadence, not a watch: the
periodic check exists ONLY to IMPROVE THE SYSTEM, it is NOT the mechanism.
The mechanism is the system's own detector, which drives the action itself.
Nothing here may become another manual periodic-check pattern, and the skill
must not depend on a HUMAN WATCH: no human is required to notice anything
and no human is required to run the check.

REPORTING-ONLY FIELD (``recent_reclaim_lanes``)
----------------------------------------------
``recent_reclaim_lanes`` lists the cleanup lanes (kind ``reclaim`` or
``disk``) CREATED within the last 24 h.  It is computed from the rows the
candidate query ALREADY returned — ``created_at`` and the row's own
``message`` are both on the row — so it costs ZERO new DB round-trips,
ZERO event fetches and NO fetch for a row the detector currently skips.

It is a REPORT: it NEVER influences ``in_flight``, ``action_needed`` or
``relay_needed``.  Its purpose is to make the "at most one reclaim lane per
24h" guard STRUCTURAL (checked against job rows) instead of board-note
based (defect 1286fc64).  A row whose kind is UNDETERMINABLE (empty own
message, no typed token, no keyword) is EXCLUDED — never guessed.
``--no-recent-lanes`` suppresses the field entirely.

DB TARGET FENCE (mandatory)
---------------------------
The script refuses to touch a database it was not told to touch.  The target
is resolved from an explicit ``--db-url`` OR the ambient ``DATABASE_URL`` /
``POSTGRES_*`` env, and the resolved DATABASE NAME must appear in
``--allow-db`` (repeatable; default empty => REFUSE, exit 2, JSON error
naming the resolved target).  After connecting, the name is VERIFIED against
the server (``SELECT current_database()``) and the session is pinned
READ-ONLY.  A fence that cannot verify is not a fence.

DEDUPE CORRECTION (T3, commit-anchored — 2026-12-01)
-----------------------------------------------------
The round-5 dedupe commit message 416d8599a claimed '3 tests x2 -> x1'. That
claim is WRONG. True figures at that commit: 103 test definitions / 95 unique
names / 8 duplicated names; the dedupe removed 6 duplicate copies, and removed
NO test name. The earlier claim is recorded here rather than edited out, so
the wrong claim stays visible next to the right one (precedent: the RAG
correction posted as a THIRD COMMENT rather than an edit).  Counts are
HISTORICAL, COMMIT-ANCHORED facts only.  A present-state count is NOT a
fact: the note once said 2 duplicated pairs REMAINED after the dedupe —
true at 4b79459d2, false at HEAD, and 0 once the AST duplicate-name census
guard landed.  Never cite a present-state count as a fact.

OVER-COUNT DISCLOSURE (alarm-silencing direction)
--------------------------------------------------
A sibling's stem reaching a SHARED instance can make an UNRELATED row look
like a cleanup lane — the alarm-SILENCING direction (the inverse of the
over-count/under-count the docstring already discloses).  The row-only typed
token wins once the dispatch side stamps it (mitigation).  Live example:
be373df2.  (The docstring's existing disclosure covers the INVERSE direction
only; this paragraph closes the gap.)

RELAY RULING (Leader ruling, recorded, NOT changed)
---------------------------------------------------
``relay_needed`` KEEPS the ``in_flight == []`` conjunct — it is conservative
and matches the ruling.  Changing it is a semantics change that would need its
own round.  The Phase-2 skill lane reads this ruling from the detector
docstring + the fixture's ``schema_notes``; the Phase-2 skill FILES are a
separate commission, so this is the handoff surface (do not write the skills
from this lane).  Both ``action_needed`` and ``relay_needed`` retain the
``in_flight == []`` conjunct.

EXIT CODES
----------
    0  success (JSON on stdout, ``measurement: "ok"``)
    2  failure / refusal (JSON on stdout with ``error``; the census fields
       ``disk_pct`` / ``sustained_pct`` / ``in_flight`` / ``action_needed``
       are NULL and ``measurement`` is ``"degraded"`` — never a pass-shaped
       ``[]`` / ``false`` / ``0.0``).  Never a bare traceback; the exception
       type + message are logged to stderr with any DSN / password scrubbed
       — and the SAME string is scrubbed before it lands in the stdout
       ``error`` field (a credential-shaped exception message must never
       reach stdout).

MEASUREMENT CONTRACT (2026-12-05 — blindness may never read as health)
----------------------------------------------------------------------
Every payload carries ``measurement``:

``"ok"``       a REAL read: the dispatch ledger was queried AND rows were
               scanned.  This token is EXCLUSIVE to that path.
``"capture"``  the ``--dump-fixture`` path: the ledger WAS read but NO
               census verdict was produced (``suppression_reason:
               "not_a_census"``).  ``disk_pct`` is a real statvfs
               measurement; the census fields are null.
``"degraded"`` EVERY blind path (fail-closed default in ``emit``): no
               ledger read happened, or the read failed, or the disk
               measurement itself failed.  The census fields
               (``disk_pct`` / ``sustained_pct`` / ``in_flight`` /
               ``action_needed``) are NULL — NEVER ``[]`` / ``false`` /
               ``0.0``.  A degraded reading must never satisfy an in-flight
               gate: a consumer that cannot distinguish "measured empty"
               from "could not measure" must refuse on
               ``measurement != "ok"`` (``not None`` is True in Python —
               the null fields alone do NOT protect a truthiness-based
               consumer).  Where statvfs DID run, the real reading is
               preserved under ``disk_pct_measured``; where it never ran,
               that key is absent.

USAGE
-----
    # hourly schedule invocation (see the report for the exact line):
    python3 scripts/maintenance/disk_inflight_detector.py \
        --allow-db ensemble_prod --db-url "$DATABASE_URL"

    # dry run (no state write):
    python3 scripts/maintenance/disk_inflight_detector.py --no-state-write ...

    # re-capture the CI fixture (read-only, fenced):
    python3 scripts/maintenance/disk_inflight_detector.py \
        --allow-db ensemble_prod --dump-fixture tests/fixtures/disk_inflight_detector/live_jobs.json

The script is standalone: stdlib + ``psycopg`` only.  It never imports the
``daemon`` package, so it runs on the release venv's python or on system
python3 with psycopg installed.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
import tempfile
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Protocol, Sequence

# ─────────────────────────────────────────────────────────────────────────────
# Constants DERIVED from the repo's models (do NOT hardcode vocabulary here).
#   daemon/repositories/job_queue/models.py
#     :21-46   AdmissionState (queued / active / done / dead)
#     :59-62   ACTIVE_ADMISSION_STATES
#     :88-93   _ADMISSION_TO_LEGACY_STATUS
#     :101-104 _VALID_LEGACY_STATUSES
#   daemon/services/work_status.py
#     :67-171  _STATUS_CANONICAL_MAP
#     :196-205 _TERMINAL_STATUSES
#   daemon/repositories/instance/models.py (Instance.status vocabulary)
# The transcription below is pinned by
# tests/unit/test_disk_inflight_detector.py::test_model_vocabulary_matches_daemon
# — if the daemon's vocabulary moves, that test goes RED.
# ─────────────────────────────────────────────────────────────────────────────

ADMISSION_QUEUED = "queued"
ADMISSION_ACTIVE = "active"
ADMISSION_DONE = "done"
ADMISSION_DEAD = "dead"

#: models.py:59-62 (ACTIVE_ADMISSION_STATES) — the non-terminal admission set.
NON_TERMINAL_ADMISSION_STATES = frozenset({ADMISSION_QUEUED, ADMISSION_ACTIVE})
#: models.py:21-46 (AdmissionState) — every recognized admission value.
KNOWN_ADMISSION_STATES = frozenset(
    {ADMISSION_QUEUED, ADMISSION_ACTIVE, ADMISSION_DONE, ADMISSION_DEAD}
)
#: models.py:88-93 (_ADMISSION_TO_LEGACY_STATUS).
ADMISSION_TO_LEGACY_STATUS = {
    "queued": "pending",
    "active": "processing",
    "done": "completed",   # lossy: completed/failed/cancelled all map here
    "dead": "dead_letter",
}
#: models.py:101-104 (_VALID_LEGACY_STATUSES).
VALID_LEGACY_STATUSES = frozenset({
    "pending", "processing", "completed", "settled", "failed",
    "cancelled", "dead_letter", "paused",
})
#: work_status.py:196-205 (_TERMINAL_STATUSES).
TERMINAL_STATUSES = frozenset({
    "completed", "settled", "failed", "cancelled", "dead_letter", "orphaned_no_task",
})
#: work_status.py:67-171 (_STATUS_CANONICAL_MAP) — the subset this detector
#: needs (source status -> canonical status).
CANONICAL_STATUS_MAP = {
    "pending": "pending",
    "running": "processing",
    "paused": "paused",
    "completed": "completed",
    "failed": "failed",
    "cancelled": "cancelled",
    "idle": "processing",
    "waiting": "processing",
    "waiting_children": "processing",
    "queued": "processing",
    "error": "failed",
    "terminated": "cancelled",
    "task_terminal_mismatch_failed": "failed",
    "task_terminal_mismatch_cancelled": "cancelled",
    "dead": "dead_letter",
    "aborted": "cancelled",
    "orphan_retired": "cancelled",
    "orphaned_no_task": "orphaned_no_task",
}

#: Instance.status vocabulary (daemon/repositories/instance/models.py).  The
#: ENGAGED set is the Leader ruling; TERMINAL_INSTANCE_STATES are the
#: terminal counterpart.  ``paused`` is ENGAGED (it holds the claim).
ENGAGED_INSTANCE_STATES = frozenset({"running", "waiting_children", "idle", "paused"})
#: The two ENGAGED states the liveness probe treats SPECIALLY (members of
#: :data:`ENGAGED_INSTANCE_STATES` — named here so the probe reads as prose,
#: not as string literals; the vocabulary test pins the SET, not these names).
INSTANCE_STATUS_RUNNING = "running"
INSTANCE_STATUS_PAUSED = "paused"
TERMINAL_INSTANCE_STATES = frozenset({"completed", "terminated", "error", "failed"})
#: In the InstanceStatus enum but neither engaged nor terminal — an idle lane
#: that is waiting for input / holding queued messages.  NOT live, and NOT an
#: anomaly (so no warning).
KNOWN_NON_ENGAGED_INSTANCE_STATES = frozenset({"waiting", "queued"})
#: Vocabulary census — FROZEN SNAPSHOT, measured 2026-12-01 (live-population
#: count, NOT commit-anchored; drifts as rows move): 5886 live rows:
#: completed 5769, terminated 88, error 13, running 11, waiting_children 4,
#: idle 1.  UNOBSERVED at the snapshot (zero rows): processing, paused,
#: waiting, queued, failed.
OBSERVED_INSTANCE_STATES = frozenset({
    "completed", "terminated", "error", "running", "waiting_children", "idle",
})
UNOBSERVED_INSTANCE_STATES = frozenset({
    "processing", "paused", "waiting", "queued", "failed",
})

#: The keyword rule (case-insensitive) that classifies a leader lane.
# The LEGACY fallback (rule 4, no typed kind token) is a STEM match, not a
# bare-word match: the mandated stem "COMMISSION — worktree" at the START of
# the row's own instruction (board note 1112, ruling 1).  The bare-word match
# classifies any scoped leader whose brief MENTIONS worktree/reclaim as a
# reclaim lane — measured: 73a6bbdb (journal fix, "NEW worktree"), 63dbdad1
# (skill lane, brief names the skill WORKTREE-RECLAIM), the four 33af26ef rows.
# The typed token (KIND_TOKEN_PATTERNS) STILL TAKES PRECEDENCE over this stem.
STEM_RE = re.compile(
    r"^COMMISSION\s*[\u2014\u2013-]+\s*worktree(?=[\s/]|$)",
    re.IGNORECASE,
)


def stem_matches(text: str | None) -> bool:
    """Legacy-fallback STEM match (ruling 1): 'COMMISSION — worktree' at the
    start of the instruction, after stripping leading whitespace.  Accepts the
    dash variants the dispatch templates could plausibly emit (em dash, en
    dash, hyphen(s) with optional spaces) and requires the word boundary after
    'worktree' (space / '/' / end)."""
    if not text:
        return False
    stripped = text.lstrip()
    return bool(STEM_RE.match(stripped))

DEFAULT_PROJECT_ID = "83da04de-a410-4fb5-9e92-251a99d28a52"
DEFAULT_AGENTS = ("leader", "maintenancer")
DEFAULT_PATH = "/home/nea"
DEFAULT_THRESHOLD_PCT = 90.0
DEFAULT_RELAY_THRESHOLD_PCT = 95.0
DEFAULT_MAX_SAMPLE_AGE_S = 2 * 3600
DEFAULT_IDLE_GRACE_S = 6 * 3600
#: The NEVER-STARTED-HUSK window (2026-12-01 amendment, item d2).  This is the
#: ONLY age ceiling in the liveness predicate, and it applies ONLY to a row
#: that never bound an instance (there is no owner to probe).  It is ALIGNED
#: to the house's existing stuck-detection notion — POK
#: ``verify-01-never-started-detector``: never-started-running = running +
#: zero checkpoints + pending never-started TASK aged > 45 min.  A job row
#: that never started and is older than this window will never start, so it
#: must not hold the cleanup gate forever.  WITHIN the window the row still
#: counts as in flight (fail closed: it may still start).
DEFAULT_NEVER_STARTED_MAX_AGE_S = 45 * 60
# NOTE: there is deliberately NO --message-limit knob on this path.  The
# ``job_messages`` limit (12) windows the CHECKPOINT view, which this detector
# does not read (the LangGraph messages channel is MSGPACK and not
# SQL-readable).  The SQL carriers are matched on the FULL text: matching a
# truncated snippet is forbidden (defect 344c71bf).
DEFAULT_DUMP_WINDOW_HOURS = 72
#: The ``recent_reclaim_lanes`` window: the cleanup lanes CREATED within the
#: last 24 h.  The "at most one reclaim lane per 24h" guard is checked
#: against BOARD NOTES today, which has already failed in the field (defect
#: 1286fc64: "the 24h limit in (D) checks board notes, which the Code lane's
#: dispatch did not record").  With typed kinds the fact is DERIVABLE from
#: the JOB ROWS, so the guard can become structural.
RECENT_LANE_WINDOW_HOURS = 24
#: The warnings list is bounded: the detector scans the project's WHOLE scoped
#: history (no status filter in SQL), so a pruned-instance sweep could emit
#: thousands of notes.  The first N are kept; the rest are counted.
MAX_WARNINGS = 50

EXIT_OK = 0
EXIT_FAILURE = 2

# ─────────────────────────────────────────────────────────────────────────────
# LEGACY WINDOW (board note 1112, 2026-12-01T05:52:43.970991Z - vocabulary adoption).
# The agent clause (maintenancer -> disk) is the LOOSE rule that misfires on
# read-only maintenancer lanes (e.g. 5e748243 "READ-ONLY fence-readiness
# commission - deletes nothing, will not sweep").  It applies ONLY to rows
# created BEFORE this cutoff.  Rows created after it must carry a typed token
# (or the legacy stem, for leaders) to be a cleanup lane.
# FIELD COMPARED: job_queue_items.created_at (UTC, as stored - if the driver
# returns a tz-aware datetime it is used as-is; if naive it is treated as UTC
# - see _parse_iso).  EXACT comparison, no hysteresis, no fuzzy band.
# ─────────────────────────────────────────────────────────────────────────────
LEGACY_AGENT_CLAUSE_UNTIL = datetime(2026, 12, 1, 5, 52, 43, 970991, tzinfo=timezone.utc)
LEGACY_AGENT_CLAUSE_UNTIL_ISO = "2026-12-01T05:52:43.970991+00:00"

KIND_DISK = "disk"
KIND_RECLAIM = "reclaim"
KIND_UNKNOWN = "unknown"


def in_legacy_window(created_at: str | None, legacy_cutoff: datetime) -> bool:
    """THE legacy-window predicate — ONE copy (deep review F4 / T11).

    A row created BEFORE the vocabulary-adoption cutoff is in the LEGACY
    window: the coarse "maintenancer -> disk" agent clause still applies to
    it.  A row created AT or AFTER the cutoff is not: it must carry a typed
    token (or, for a leader, the legacy stem) to be a cleanup lane.

    EXACT comparison, no hysteresis, no fuzzy band.  This used to be copied
    into three functions (classify / lane_kind / detect); a copy that drifts
    is a copy that is silently wrong, so there is now exactly ONE of it and
    exactly one boundary test.
    """
    created = _parse_iso(created_at)
    return created is not None and created < legacy_cutoff

# ─────────────────────────────────────────────────────────────────────────────
# The TYPED KIND TOKEN (board note 1112, 2026-12-01 — binding ruling)
#
#   "a typed token WINS over wording — kind=worktree-reclaim => reclaim lane;
#    kind=disk-cleanup => disk lane; ANY OTHER kind (e.g. kind=skill-authoring)
#    => not a cleanup lane; the legacy stem is only a fallback for lanes
#    dispatched BEFORE the vocabulary existed."
#
# WHERE THE TOKEN LIVES (measured): there is NO ``kind`` column on
# ``job_queue_items`` (live schema verified) and the ``kind`` that ``job_list``
# exposes is the WORK kind ("job" / "task" / "turn" / "report") of the
# WorkRecord — not a cleanup-lane kind.  The typed cleanup kind travels in the
# DISPATCH INSTRUCTION text.  It is recognised ONLY as the FINAL NON-EMPTY
# LINE of that instruction, standing ALONE on that line::
#
#     ...the message ends with the bare token line:
#     kind=worktree-reclaim
#     ...or:
#     kind=disk-cleanup
#
# The MID-STRING form is SILENTLY NON-MATCHING — it is NOT a token and it
# never raises an error::
#
#     COMMISSION — kind=worktree-reclaim — <rest of the commission>   # NO
#     COMMISSION — kind=disk-cleanup — Threshold trigger: ...          # NO
#
# (Those two lines are what the detector's own examples USED to show — the
# one shape that can never work.  Until 18:49Z both of the threshold row's
# dispatch templates embedded the token mid-string, so the row's A1 check had
# never been able to see the lanes the row itself dispatches.)
#
# so the token is parsed from the row's OWN commission (the ``job_message``
# carrier) with the anchor below.
#
# FALSE-POSITIVE ANALYSIS (measured over the live rows):
#   * "the rule differs by kind: for a registered WORKTREE"  -> prose, COLON
#     form -> not a token (the anchors require ``kind=``).
#   * "kind = worktree" (spaces around '=') in a completion report -> the
#     anchors require ``kind=`` with no space before '=' AND the FINAL
#     non-empty line -> not a token.
#   * "KIND: agent_id", "kind:schedule-fire", "kind:area" -> colon form -> no.
#   * A token on a line that is NOT the final non-empty line -> not a token.
#   * The ruling's own text ("kind=worktree-reclaim  => RECLAIM lane", at a
#     line start) WOULD match the line-anchored form — which is exactly why
#     the token is read from the row's OWN commission and NEVER from the
#     instance-scoped event stream (the skill lane's instance received that
#     text at 06:26:43Z; a token parse over the event stream would classify
#     the skill lane as a RECLAIM lane — the inverse of the ruling).
# ─────────────────────────────────────────────────────────────────────────────
KIND_TOKEN_RECLAIM = "worktree-reclaim"
KIND_TOKEN_DISK = "disk-cleanup"
#: The typed cleanup kinds that ARE cleanup lanes.  Any other token value is
#: a typed NON-cleanup lane and is EXCLUDED from the verdict entirely.
CLEANUP_KIND_TOKENS = frozenset({KIND_TOKEN_RECLAIM, KIND_TOKEN_DISK})
# The contract's anchor (FINAL non-empty line only):
#     ^kind=([a-z][a-z-]*)$
# token is lowercase letters and hyphens ONLY (no digits, no underscores, no
# dots).  Nothing before it, nothing after it on that line.  Trailing
# whitespace is accepted (the line is rstrip()-ed).  A token on any line that
# is NOT the final non-empty line does NOT count.
# NOTE: the anchor lives ONCE, in ``extract_kind_token`` below — a second
# copy of the pattern is a second place for the grammar to drift (deep review
# F13: the old ``KIND_TOKEN_PATTERNS`` tuple was never referenced).

#: The CONTROL-PLANE trailer a dispatch may carry AFTER its typed token line.
#: ``send_message(load_skill=...)`` appends ``<meta>{"load_skill": ...}</meta>``
#: to the message it dispatches (daemon/tools/instance.py), so a load_skill
#: dispatch can NEVER end on its token line.  A WHOLE ``<meta>…</meta>``
#: trailer block at the TAIL is stripped — one or more tags, whitespace-
#: tolerant, on the token's own line OR on separate lines — before the
#: final-line test; the token must still be the final non-empty line of
#: WHAT REMAINS, standing alone (anchored) there.  Byte-for-byte the
#: daemon's ``_TRAILING_META_RE`` (daemon/services/disk_watchdog/fences.py):
#: the production envelope runs this script ALONE from a pinned commit
#: blob, so it MUST stay import-free — the regex is replicated here and
#: the parity is pinned by
#: tests/unit/services/disk_watchdog/test_census_carriers.py::
#: test_cli_mirror_grammar_agrees.
_TRAILING_META_RE = re.compile(r"(?s)(?:\s*<meta>.*?</meta>)+\s*$")


def extract_kind_token(text: str | None) -> str | None:
    """Extract the typed kind token from a dispatch instruction (or None).

    AMENDMENT ROUND 5 (Ari's tightened grammar): the token is recognised
    ONLY in the FINAL NON-EMPTY LINE of the instruction.  Trailing
    whitespace, trailing blank lines and a trailing control-plane
    ``<meta>…</meta>`` block — one or more tags, on the token's own line
    OR on separate lines (appended by ``send_message(load_skill=...)``) —
    are stripped first; the final line must match ``^kind=[a-z][a-z-]*$``
    EXACTLY - nothing before it, nothing after it.  A ``kind=`` mention
    anywhere else (mid-message, mid-line, or alone on a line that is NOT
    the final one) DOES NOT COUNT.  The token is lowercase letters and
    hyphens ONLY (no digits, no underscores).
    """
    if not text:
        return None
    stripped = _TRAILING_META_RE.sub("", text.rstrip())
    lines = stripped.splitlines()
    while lines and not lines[-1].strip():
        lines.pop()
    if not lines:
        return None
    final = lines[-1].rstrip()
    match = re.fullmatch(r"kind=([a-z][a-z-]*)", final)
    if match:
        return match.group(1)
    return None


#: The ``message_queue`` statuses that mean a dispatch is IN FLIGHT (the
#: same set the daemon census uses — daemon/services/disk_watchdog/storage.py
#: ``MQ_LIVE_STATUSES``): pending/ready are the pre-pickup states,
#: processing the running turn, retrying the backoff between attempts;
#: completed/failed are terminal and never in flight.
MQ_LIVE_STATUSES = ("pending", "ready", "processing", "retrying")

#: The child-dispatch provenance marker (daemon/tools/instance.py:
#: ``source=f"internal_agent:{caller_instance_id}"``).  A job-event ping
#: (``internal_agent:job_event:``) is NOT a dispatch.
_INTERNAL_AGENT_SOURCE = "internal_agent:"


def mq_parent_instance(source) -> str | None:
    """The dispatching parent instance id carried by a message_queue source.

    ``internal_agent:<uuid>`` -> the uuid; ``internal_agent:job_event:…``
    (a ping, not a dispatch) and every other shape -> None.
    """
    if not isinstance(source, str) or not source.startswith(_INTERNAL_AGENT_SOURCE):
        return None
    rest = source[len(_INTERNAL_AGENT_SOURCE):]
    if rest.startswith("job_event:"):
        return None
    token = rest.split(":", 1)[0].strip()
    if len(token) == 36 and token.count("-") == 4:
        return token
    return None


def attribute_child_dispatches(rows, mq_rows):
    """Attach the live child dispatches to their parent lane rows (in place
    of nothing — returns the rows).

    THE SECOND LEDGER (anomaly 6c7690f6): a dispatch lives in BOTH
    ``job_queue_items`` (the parent-facing row) and ``message_queue`` (the
    child-facing enqueue).  A child dispatch is attributed to the LIVE job
    row whose ``instance_id`` the child's ``source`` names
    (``internal_agent:<parent_instance_id>`` — the dispatching parent), so
    the lane's typed kind can arrive on its child dispatch.  A message_queue
    row that MIRRORS a job row's own dispatch (same instance_id + identical
    text) is THE SAME DISPATCH recorded twice and is DROPPED here — never
    counted twice.  A child with no live scoped parent row stays
    unattributed (the CLI is a SCOPED tool; the cross-project guarantee is
    the daemon fence's job).

    ``rows`` are :class:`CandidateRow`s; ``mq_rows`` are mappings/objects
    exposing ``instance_id`` / ``content`` / ``source`` (the shape BOTH
    adapters' ``message_queue`` fetch returns).  Mutates ``rows``
    (``child_messages``) and returns them for chaining.
    """
    def _text(mq):
        value = mq.get("content") if hasattr(mq, "get") else getattr(mq, "content", None)
        return value or ""

    def _instance(mq):
        return mq.get("instance_id") if hasattr(mq, "get") else getattr(mq, "instance_id", None)

    def _source(mq):
        return mq.get("source") if hasattr(mq, "get") else getattr(mq, "source", None)

    mirror_keys = {(r.instance_id, r.job_message or "") for r in rows}
    children_by_parent: dict = {}
    for mq in mq_rows or []:
        key = (_instance(mq), _text(mq))
        if key in mirror_keys:
            continue  # the same dispatch recorded in both ledgers
        parent = mq_parent_instance(_source(mq))
        if parent:
            children_by_parent.setdefault(parent, []).append(_text(mq))
    if not children_by_parent:
        return rows
    out = []
    for row in rows:
        children = tuple(children_by_parent.get(row.instance_id, ()))
        if children and not row.child_messages:
            out.append(replace(row, child_messages=children))
        else:
            out.append(row)
    return out


def _effective_kind_token(row: CandidateRow) -> str | None:
    """The lane's typed token, by LANE-LEVEL priority.

    A dispatch lives in BOTH ledgers (anomaly 6c7690f6): the parent job row
    (``job_queue_items``) and the child dispatch (``message_queue``,
    attributed to the parent by ``source=internal_agent:<parent_instance_id>``
    in :func:`attribute_child_dispatches`).  A ``send_message(load_skill=...)``
    dispatch appends a ``<meta>`` control trailer AFTER its typed token, so
    the token is stripped from the trailer before the anchored final-line
    test (see :func:`extract_kind_token`).

    THE PRECEDENCE, exactly as coded (``disk-cleanup`` outranks
    ``worktree-reclaim`` on the CLI's single-token surface):

      1. the OWN token is ``disk-cleanup``                     -> disk-cleanup
      2. ANY child dispatch carries ``disk-cleanup``           -> disk-cleanup
      3. the OWN token is ``worktree-reclaim``                 -> worktree-reclaim
      4. ANY child dispatch carries ``worktree-reclaim``       -> worktree-reclaim
      5. the OWN token is any other (non-cleanup) kind         -> that token
      6. the FIRST kinded child dispatch (in dispatch order)   -> its token
      7. otherwise                                            -> None
         (``classify()`` then applies the legacy fallback)

    Steps 1-4 are the parity requirement: a lane that dispatches BOTH
    cleanup kinds must be REPORTED as a cleanup lane whichever token it
    carries itself, because a reclaim trigger fired beside a cleanup child
    (or the reverse) is the "never two destructive passes at once"
    violation the detector exists to prevent.

    STATED DIVERGENCE from the daemon
    (``daemon/services/disk_watchdog/fences.py::classify_census_carriers``):
    the daemon counts EACH distinct cleanup kind separately (a both-kinds
    lane is two in-flight entries); the CLI emits ONE detection per row,
    carrying the higher-priority cleanup kind (``disk-cleanup``).  The
    SUPPRESSION GATE is identical: any non-empty ``in_flight`` blocks both
    ``action_needed`` and ``relay_needed``; only the reported kind set is
    partial.

    The token is read ONLY from the row's own commission and its attributed
    child dispatches, NEVER from the instance-scoped event stream.
    """
    own = extract_kind_token(row.job_message)
    children = [extract_kind_token(text) for text in row.child_messages]
    # 1. own disk-cleanup
    if own == KIND_TOKEN_DISK:
        return own
    # 2. any child disk-cleanup
    if KIND_TOKEN_DISK in children:
        return KIND_TOKEN_DISK
    # 3. own worktree-reclaim
    if own == KIND_TOKEN_RECLAIM:
        return own
    # 4. any child worktree-reclaim
    if KIND_TOKEN_RECLAIM in children:
        return KIND_TOKEN_RECLAIM
    # 5. own non-cleanup token
    if own is not None:
        return own
    # 6. the first kinded child (any kind)
    for token in children:
        if token is not None:
            return token
    # 7. nothing anywhere
    return None


# ─────────────────────────────────────────────────────────────────────────────
# Small helpers
# ─────────────────────────────────────────────────────────────────────────────

def canonicalize_status(status: str | None) -> str | None:
    """Mirror ``daemon/services/work_status.py::canonicalize_status``.

    VOCABULARY MIRROR ONLY: the legacy-status fallback that used it was
    removed by the 2026-12-01 ruling (``task.status`` is per-turn and must
    never decide terminality).  The mirrored constants are still pinned
    against the daemon by the unit test.
    """
    if status is None:
        return None
    return CANONICAL_STATUS_MAP.get(status, status)


def is_terminal_status(status: str | None) -> bool:
    """Mirror ``daemon/services/work_status.py::is_terminal`` (unknown => False).

    VOCABULARY MIRROR ONLY — see ``canonicalize_status``.
    """
    if status is None:
        return False
    return status in TERMINAL_STATUSES


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def _parse_iso(value: str | datetime | None) -> datetime | None:
    """Parse an ISO-8601 string (or a DB-native datetime) into an aware UTC datetime."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


#: Credential SHAPES only.  The previous rule matched ordinary prose
#: ("for user " / "user " + ANY word), which turned the sentence
#: "one notify_user fires" into "one notify_user <redacted>" and made the
#: committed fixture UNREPRODUCIBLE from its live source (deep review F3).
#: A scrub rule that eats prose is a scrub rule that lies about what it
#: captured.  These shapes are CREDENTIALS, never prose:
#:     for user "someone"      (libpq prose, quoted)
#:     user=someone             (key=value form)
#:     password=... passwd=... pwd=... api_key=... secret=... token=...
#:     postgresql://user:pass@host/db
_SCRUB_CREDENTIAL_RULES = (
    # (pattern, replacement) — the DSN rule keeps the userinfo shape.
    (re.compile(r"(?i)(postgres(?:ql)?://[^\s:@/]+):[^\s@/]+@"), r"\1:***@"),
    (re.compile(r'(?i)(for\s+user\s+)"[^"]*"'), r'\1"<redacted>"'),
    (re.compile(r'(?i)(for\s+user\s+)(?!")\S+'), r"\1<redacted>"),
    (re.compile(r"(?i)\b(user)\s*=\s*\S+"), r"\1=<redacted>"),
    (re.compile(r"(?i)(password|passwd|pwd|api[_-]?key|secret|token)\s*[=:]\s*\S+"),
     r"\1=<redacted>"),
)

#: libpq PROSE that names the endpoint (deep review F6).  Not a secret, but
#: it reaches the machine-readable contract the hourly rule consumes:
#:     connection to server at "127.0.0.1", port 5432 failed: ...
#:     connection to server on "/tmp/.s.PGSQL.5432" failed: ...
_SCRUB_ENDPOINT_RULES = (
    (re.compile(r'(?i)(connection to server (?:at|on) )"[^"]*"'), r'\1"<redacted>"'),
    (re.compile(r"(?i)(connection to server (?:at|on) )[^,\n]*"), r"\1<redacted>"),
    (re.compile(r'(?i)(socket path )"[^"]*"'), r'\1"<redacted>"'),
    (re.compile(r"(?i)(,\s*port\s+)\d+"), r"\1<redacted>"),
)


def scrub_secrets(text: str) -> str:
    """Remove anything that looks like a CREDENTIAL (or a libpq endpoint)
    from a log line.  CREDENTIAL SHAPES ONLY — see ``_SCRUB_CREDENTIAL_RULES``."""
    if not text:
        return ""
    out = text
    for pattern, replacement in _SCRUB_ENDPOINT_RULES:
        out = pattern.sub(replacement, out)
    for pattern, replacement in _SCRUB_CREDENTIAL_RULES:
        out = pattern.sub(replacement, out)
    return out


def _dsn_password(dsn: str | None) -> str:
    """The PASSWORD literal of a DSN (never printed, only used to redact)."""
    if not dsn:
        return ""
    if "://" in dsn:
        tail = dsn.split("://", 1)[1]
        userinfo = tail.split("@", 1)[0]
        if ":" in userinfo:
            return userinfo.split(":", 1)[1]
        return ""
    for token in dsn.split():
        if token.lower().startswith("password="):
            return token.split("=", 1)[1]
    return ""


def redact_dsn_secrets(text: str, dsn: str | None) -> str:
    """Remove the DSN's OWN credential literal from a diagnostic string.

    A MALFORMED DSN makes the driver echo the offending password fragment
    ("unexpected spaces found in \"a b'c\"d\"").  No shape rule can know
    that the quoted text IS the password, so the only reliable redaction is
    to remove the DSN's own secret LITERALS (deep review T4).

    LIMITATION (documented): the redaction is WHOLE-LITERAL only.  The
    boundary anchors (``(?<![A-Za-z0-9])`` / ``(?![A-Za-z0-9])``) refuse a
    replacement INSIDE a longer alphanumeric token, so a driver that echoes
    the secret as a FRAGMENT of a larger string (e.g. ``xxabcyy`` where
    ``abc`` is the password) is NOT redacted.  Whole-literal occurrences
    anywhere in the text ARE.
    """
    if not text or not dsn:
        return text
    for secret in (_dsn_password(dsn), dsn):
        if not secret:
            continue
        # BOUNDARY-ANCHORED literal replacement: a bare ``str.replace`` of a
        # short secret corrupts unrelated text (a 1-char password turned
        # "postgresql" into "<redacted>ostgresql").  The secret must stand
        # ALONE (not inside a longer word) to be replaced.
        pattern = re.compile(r"(?<![A-Za-z0-9])" + re.escape(secret) + r"(?![A-Za-z0-9])")
        text = pattern.sub("<redacted>", text)
    return text


def safe_diagnostic(text: str, dsn: str | None = None) -> str:
    """Scrub + DSN-redact a diagnostic string (the stdout/stderr boundary)."""
    return redact_dsn_secrets(scrub_secrets(text or ""), dsn)


def escape_log_text(text: str) -> str:
    """Escape a stderr diagnostic so it stays ONE line and cannot break the
    surrounding quoted context (deep review T4: stderr was UNESCAPED, so a
    malformed DSN echoed a raw quote and a raw newline)."""
    out: list[str] = []
    for ch in text:
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            out.append("\\x%02x" % ord(ch))
        else:
            out.append(ch)
    return "".join(out)


# ─────────────────────────────────────────────────────────────────────────────
# Data model
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class Message:
    """One USER-role (or other-role) instruction carrier entry."""

    role: str
    content: str
    carriers: tuple[str, ...] = ()
    source_ids: tuple[str, ...] = ()


@dataclass
class CandidateRow:
    """A scoped job row plus the joined instance / task evidence."""

    work_id: str
    project_id: str | None
    agent_id: str
    admission_state: str | None
    terminal_reason: str | None = None
    deleted_at: str | None = None
    instance_id: str | None = None
    job_message: str | None = None
    instance_status: str | None = None
    instance_last_activity_at: str | None = None
    #: The PROJECT's job-queue pause state (``projects.job_queue_paused`` —
    #: migration 20240101_000001_add_job_queue_paused.sql:7; the model field
    #: is daemon/repositories/project/models.py:402).  ``True`` = the project
    #: queue is PAUSED (master override: every queue of the project stops, so
    #: the row will dispatch on unpause and HOLDS the gate); ``False`` = the
    #: project is running; ``None`` = UNREADABLE (no project row, a NULL
    #: column, or a probe error) — treated as PAUSED (fail closed).
    project_paused: bool | None = None
    #: The row's OWN queue id (``job_queue_items.queue_id`` — migration
    #: 20260409_000001_add_job_queues_table.sql:34, model
    #: daemon/repositories/job_queue/models.py:338).  NULLABLE BY DESIGN and
    #: unset by default (``create(queue_id=None)`` — repository.py:527; the
    #: model's comment: "None = skip queue, execute immediately").  THE
    #: TRI-STATE MATTERS: ``None`` means NO QUEUE IS ATTACHED, so the QUEUE
    #: level is INAPPLICABLE (i.e. "not paused") — NOT "unreadable".  Reading
    #: it as unreadable would make every ownerless row hold forever, which is
    #: the permanent-lock class this whole amendment removes.
    queue_id: str | None = None
    #: The row's OWN queue's pause state (``job_queues.is_paused`` —
    #: migration 20260409_000001_add_job_queues_table.sql:22: ``BOOLEAN NOT
    #: NULL DEFAULT 0``; operator-settable via
    #: daemon/services/job_queue_mgmt_service.py:528
    #: ``update_queue(..., is_paused=True)``).  ``True`` = that queue is
    #: PAUSED (its rows are not dispatched and WILL be on unpause ⇒ hold);
    #: ``False`` = running; ``None`` = UNREADABLE (``queue_id`` is set but the
    #: join found no ``job_queues`` row) ⇒ hold (fail closed).  IGNORED when
    #: ``queue_id`` is None.  The daemon honours BOTH levels identically:
    #: daemon/services/job_processor.py:1024-1027 (Level 2: "if
    #: queue.is_paused: continue") and :1029-1057 (Level 1: the project
    #: master pause) — the two-level design is stated at :66-67 and :952-954.
    queue_paused: bool | None = None
    #: EVIDENCE ONLY — the latest ``task.status`` of the work item.  It is
    #: PER-TURN and NEVER feeds the liveness verdict (leader ruling,
    #: 2026-12-01); the candidate query does not even select it.  The fixture
    #: capture keeps it as provenance for the captured population.
    task_status: str | None = None
    created_at: str | None = None
    job_type: str | None = None
    source: str | None = None
    #: The CHILD DISPATCH texts attributed to this lane (anomaly 6c7690f6
    #: round 2): live ``message_queue`` rows whose ``source`` names this
    #: row's own instance (``internal_agent:<parent_instance_id>``).  A
    #: load_skill dispatch appends the ``<meta>`` control trailer AFTER the
    #: typed kind token, and the child dispatch lives in ``message_queue`` —
    #: a lane whose OWN text carries no bare token but whose child dispatch
    #: does IS a lane of that kind.  Filled by
    #: :func:`attribute_child_dispatches` after the candidate fetch; the
    #: mirrored dispatch (same instance + identical text) is de-duplicated
    #: there.  The token is parsed from these texts with the SAME anchored
    #: grammar as ``job_message`` — never from the instance-scoped event
    #: stream.
    child_messages: tuple[str, ...] = ()


@dataclass
class Scope:
    """The scope filter.  Applied in SQL — non-scoped rows are never fetched."""

    project_id: str
    agents: tuple[str, ...] = DEFAULT_AGENTS

    def sql_agents(self) -> list[str]:
        return list(self.agents)


@dataclass
class LivenessVerdict:
    live: bool
    reason: str
    warning: str | None = None


@dataclass
class RecentLanes:
    """Collector for the REPORTING-ONLY ``recent_reclaim_lanes`` field.

    The field is a REPORT: it never influences ``in_flight``,
    ``action_needed`` or ``relay_needed``.  It exists so the "at most one
    reclaim lane per 24h" guard can be checked against JOB ROWS (structural)
    instead of board notes (which the Code lane's dispatch did not record).
    """

    lanes: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class Detection:
    """The detector's verdict for one scoped row."""

    work_id: str
    kind: str | None
    live: bool
    reason: str
    agent_id: str
    matched: bool = False
    unreadable: bool = False
    #: True when the row carries a typed NON-cleanup kind token (e.g.
    #: ``kind=skill-authoring``): it is EXCLUDED from the verdict entirely —
    #: neither in flight nor blocking.
    excluded: bool = False
    #: The typed kind token observed on the row's own commission (or None).
    kind_token: str | None = None


# ─────────────────────────────────────────────────────────────────────────────
# Adapter (injectable — the tests never touch a database)
# ─────────────────────────────────────────────────────────────────────────────

class Adapter(Protocol):
    """The data-access seam.  Two calls, both read-only."""

    def list_rows(self, scope: Scope) -> list[CandidateRow]:
        """Return the SCOPED candidate rows (scope filter applied in SQL)."""

    def fetch_messages(self, row: CandidateRow) -> list[Message]:
        """Return the instruction carriers for ONE scoped row.

        Raises on an unreadable carrier; an empty list means "no readable
        user-role instruction" (which the caller treats as UNREADABLE).
        """


# ─────────────────────────────────────────────────────────────────────────────
# LIVENESS + CLASSIFICATION (pure functions — unit tested without a DB)
# ─────────────────────────────────────────────────────────────────────────────

#: The owner-liveness states produced by ``_owner_liveness``.
OWNER_LIVE = "live"          # the bound instance is ENGAGED and fresh
OWNER_DEAD = "dead"          # the bound instance is TERMINAL
OWNER_ABSENT = "absent"      # a bound instance_id with NO instance row (F2)
OWNER_UNKNOWN = "unknown"    # the owner exists but its liveness cannot be read
OWNER_NONE = "none"          # the row never bound an instance at all


def _owner_liveness(
    row: CandidateRow,
    *,
    now: datetime,
    idle_grace_s: int,
) -> tuple[str, str, str | None]:
    """Probe the OWNER of a scoped row — the instance that runs the lane.

    Returns ``(state, reason, warning)``; ``state`` is one of
    :data:`OWNER_LIVE`, :data:`OWNER_DEAD`, :data:`OWNER_ABSENT`,
    :data:`OWNER_UNKNOWN` or :data:`OWNER_NONE`.

    THE SAFETY DIRECTION (the gate suppresses a DESTRUCTIVE action): a FALSE
    POSITIVE blocks a sweep — safe, but a permanent lock; a FALSE NEGATIVE
    runs a destructive pass against a live lane — that is the incident.  So
    this probe returns DEAD only on POSITIVE PROOF, and there are exactly
    three DEAD reasons:

    1. the instance's own status is TERMINAL (completed/terminated/error/
       failed) — the lane is over;
    2. the instance status is a KNOWN NON-ENGAGED state (waiting/queued) —
       it is not running anything;
    3. the instance is ``running`` with a FROZEN stamp (older than the
       PRE-EXISTING ``--idle-grace-s``) — the house's wedge tell, and the
       13-hour blueprinter's real shape.  This is the ONE staleness-based
       exclusion, and it is a DELIBERATE trade; the other ENGAGED states
       (``paused``, ``waiting_children``, ``idle``) do NOT get it.

    A bound ``instance_id`` with NO instance row is its OWN state
    (:data:`OWNER_ABSENT`) and is NOT a DEAD verdict here: its meaning is
    LEG-DEPENDENT (see the inline comment below).  Anything the probe cannot
    read is UNKNOWN — and UNKNOWN HOLDS the gate (fail closed).
    """
    if not row.instance_id:
        return OWNER_NONE, "no instance is bound to this row", None
    status = (row.instance_status or "").strip().lower()
    if not status:
        # The LEFT JOIN found NO instance row for a bound instance_id.  This
        # is its OWN state (F2 review round) because its meaning is
        # LEG-DEPENDENT, not absolute: the daemon stamps ``instance_id`` in
        # the same UPDATE that makes the job ACTIVE
        # (repository.py:3727-3744) and creates the instance row only
        # afterwards (job_processor.py:1686), and its recovery path treats
        # the shape as RE-SPAWNABLE — job_processor.py:1290 "Instance
        # genuinely crashed or missing — re-spawn".  So on a NON-TERMINAL
        # job row this is "can become a destructive pass" (HOLD); on a
        # TERMINAL job row it is proof of death (a terminal job is never
        # re-spawned — the recovery selection is ``admission_state ==
        # 'active'`` only, repository.py:1971-1972).  ``evaluate_liveness``
        # makes that call; this probe does not.
        return (
            OWNER_ABSENT,
            "the bound instance row is absent (the daemon re-spawns this "
            "shape on a non-terminal job — job_processor.py:1290)",
            None,
        )
    if status in TERMINAL_INSTANCE_STATES:
        return OWNER_DEAD, f"the owner instance status={status!r} is terminal", None
    if status in ENGAGED_INSTANCE_STATES:
        # (A1) PAUSED — the owner holds the claim BY DESIGN, whatever its
        #     stamp says.  A paused instance's ``last_activity_at`` FREEZES at
        #     pause time (no turns run while paused; the stamp bumps only via
        #     ActivityCallbackHandler), so a pause longer than the idle grace
        #     is the NORMAL shape, NOT a dead lane.  The house's own pattern
        #     is Pause-First-Then-Quiesce: a forgotten pause is a VISIBLE,
        #     human-clearable lock (terminate the instance) — the safe
        #     direction.  Clearing the gate for it would be the FALSE
        #     NEGATIVE class: the sweep runs, and the paused lane runs its
        #     own pass on resume.
        if status == INSTANCE_STATUS_PAUSED:
            return (
                OWNER_LIVE,
                "the owner instance is paused (it holds the claim by design)",
                None,
            )
        last_activity = _parse_iso(row.instance_last_activity_at)
        if last_activity is None:
            return (
                OWNER_UNKNOWN,
                "the owner instance is engaged but has no last_activity_at",
                f"{row.work_id[:8]}: engaged instance without last_activity_at — "
                "liveness UNKNOWN (held)",
            )
        age_s = (now - last_activity).total_seconds()
        if age_s > idle_grace_s:
            if status == INSTANCE_STATUS_RUNNING:
                # (A2) RUNNING + a FROZEN stamp -> DEAD.  This is the house's
                #     wedge tell (a running instance whose stamp never moves)
                #     and it IS the 13-hour blueprinter's real shape: the
                #     instance existed, was not terminal, and its stamp had
                #     not moved for 13 hours (the house's never-started
                #     detector: "running + zero checkpoints + pending
                #     never-started TASK" — POK
                #     ``verify-01-never-started-detector`` /
                #     ``wedge-detect-01-never-started-running``).
                #     THE WINDOW IS THE PRE-EXISTING ``--idle-grace-s`` (6 h),
                #     now load-bearing for NON-TERMINAL rows as well — NOT an
                #     invented window.  This is the ONE exclusion in the DEAD
                #     set that rests on staleness rather than on a terminal
                #     status: it is a DELIBERATE trade, because a running
                #     instance whose stamp never moves is not executing a
                #     pass.  The other ENGAGED states do NOT get it (A3).
                return (
                    OWNER_DEAD,
                    f"the owner instance is running with a frozen stamp "
                    f"({int(age_s)}s > {idle_grace_s}s)",
                    None,
                )
            # (A3) ``waiting_children`` / ``idle`` + a stale stamp is NOT
            #     positive proof of death: a waiting_children owner may have
            #     CHILDREN mid-pass, and an idle owner with a non-terminal row
            #     is a never-started shape, not a dead one.  -> UNKNOWN ->
            #     HOLD (fail closed) + a warning.
            return (
                OWNER_UNKNOWN,
                f"the owner instance status={status!r} has a stale stamp "
                f"({int(age_s)}s > {idle_grace_s}s)",
                f"{row.work_id[:8]}: stale {status!r} owner — liveness UNKNOWN (held)",
            )
        return (
            OWNER_LIVE,
            f"the owner instance is engaged and fresh (status={status}, age={int(age_s)}s)",
            None,
        )
    if status in KNOWN_NON_ENGAGED_INSTANCE_STATES:
        return OWNER_DEAD, f"the owner instance status={status!r} is not engaged", None
    return (
        OWNER_UNKNOWN,
        f"the owner instance status={status!r} is unrecognized",
        f"{row.work_id[:8]}: unrecognized instance status {status!r} — "
        "liveness UNKNOWN (held)",
    )


def evaluate_liveness(
    row: CandidateRow,
    *,
    now: datetime,
    idle_grace_s: int = DEFAULT_IDLE_GRACE_S,
    never_started_max_age_s: int = DEFAULT_NEVER_STARTED_MAX_AGE_S,
) -> LivenessVerdict:
    """Apply the liveness predicate to one scoped row.

    THE PREDICATE (2026-12-01 amendment, item d2; F1/F2 review round) —
    see the module docstring's LIVENESS section for the full statement::

        owner is LIVE or UNKNOWN                       # the OWNER decides FIRST
        OR (owner is DEAD/ABSENT/NONE AND deleted_at IS NULL AND terminal-leg-holds)

    The in-flight claim is bound to the OWNER (the instance that runs the
    lane), NOT to a state on the job row.  Before the amendment a row whose
    ``admission_state`` was ``queued``/``active`` counted as LIVE with NO age
    bound and NO owner check — so a stuck row held the cleanup gate FOREVER.
    That is the permanent-lock class the 13-hour blueprinter row burned us on.
    """
    admission = (row.admission_state or "").strip().lower()
    owner_state, owner_reason, owner_warning = _owner_liveness(
        row, now=now, idle_grace_s=idle_grace_s
    )

    # (0) SOFT-DELETED — the OWNER still decides (F1 review round).
    #     Deleting the JOB row does NOT stop the INSTANCE: an operator who
    #     soft-deletes an ACTIVE cleanup lane's job (``job_delete`` has no
    #     terminality guard — daemon/tools/job_queue.py:2046;
    #     ``JobRepository.soft_delete`` writes ``deleted_at`` with no
    #     admission_state check) must NOT release the gate while the lane is
    #     still running its destructive pass.  So ``deleted_at`` may exclude a
    #     row ONLY on positive proof that the row can neither be running NOW
    #     nor be selected AGAIN — and the queue gives that proof: EVERY
    #     selection / recovery query filters ``deleted_at IS NULL``
    #     (repository.py:1927 and :1949 and :2025 for the QUEUED claim path,
    #     :1971-1972 for the ACTIVE recovery path), and
    #     ``start_job_atomic`` relies on exactly that
    #     (repository.py:3738-3741).  A tombstoned row can therefore never be
    #     claimed or re-spawned.
    if (row.deleted_at or "").strip():
        if owner_state in (OWNER_LIVE, OWNER_UNKNOWN):
            reason = (
                "the row is soft-deleted but its owner is still live"
                if owner_state == OWNER_LIVE
                else "the row is soft-deleted and its owner's liveness is unknown"
            )
            return LivenessVerdict(
                True,
                f"{reason} — deleting the job row does not stop the instance",
                warning=owner_warning,
            )
        # OWNER_DEAD / OWNER_ABSENT / OWNER_NONE: positive proof on BOTH legs
        # (the owner is gone AND the tombstone keeps the queue from ever
        # selecting the row again).
        return LivenessVerdict(
            False,
            f"the row is soft-deleted (deleted_at is set) — {owner_reason}",
        )

    if admission in (ADMISSION_DONE, ADMISSION_DEAD):
        # (A) TERMINAL job row — the APPROVED leg, UNCHANGED.  A terminal job
        # row is over; only a POSITIVELY engaged+fresh instance keeps it
        # alive (the instance row moves BEFORE the job row in both directions
        # and is therefore the fresher truth).  An UNREADABLE owner does NOT
        # resurrect the row: the job row is terminal, so it cannot become a
        # destructive pass.  An ABSENT owner does NOT resurrect it either —
        # the daemon's recovery selection is ``admission_state == 'active'``
        # ONLY (repository.py:1971-1972), so a terminal job is never
        # re-spawned.
        if owner_state == OWNER_NONE:
            return LivenessVerdict(False, f"admission_state={admission}, no linked instance")
        if owner_state == OWNER_LIVE:
            return LivenessVerdict(
                True,
                f"admission_state={admission} but engaged+fresh instance "
                f"(status={(row.instance_status or '').strip().lower()})",
            )
        if owner_state == OWNER_UNKNOWN:
            return LivenessVerdict(
                False,
                f"admission_state={admission}, {owner_reason}",
                warning=owner_warning,
            )
        return LivenessVerdict(False, f"admission_state={admission}, {owner_reason}")

    # (B) NON-TERMINAL job row — the OWNER leg (the 2026-12-01 amendment).
    # The row's own state is NOT the claim any more; the OWNER is.
    if owner_state == OWNER_LIVE:
        return LivenessVerdict(True, f"admission_state={admission}; {owner_reason}")
    if owner_state == OWNER_UNKNOWN:
        # FAIL CLOSED: liveness could not be determined -> the row COUNTS AS
        # IN FLIGHT (unknown holds the gate — it may still become a live
        # destructive lane).
        return LivenessVerdict(
            True,
            f"admission_state={admission}; {owner_reason} — treated as live (conservative)",
            warning=owner_warning,
        )
    if owner_state == OWNER_DEAD:
        # POSITIVE PROOF that the owner is gone -> the row does NOT count.
        return LivenessVerdict(False, f"admission_state={admission}, {owner_reason}")
    if owner_state == OWNER_ABSENT:
        # (F2 review round) the bound instance row is ABSENT but the job row
        # is NON-TERMINAL: ``instance_id`` is stamped in the same UPDATE that
        # makes the job ACTIVE (repository.py:3727-3744) while the instance
        # row is created only afterwards (job_processor.py:1686), and the
        # daemon's own recovery path treats this shape as RE-SPAWNABLE —
        # job_processor.py:1290 "Instance genuinely crashed or missing —
        # re-spawn".  So the row CAN become a destructive pass: HOLD.
        # RESIDUAL (deliberate, bounded by the daemon's own policy): a row
        # whose re-spawn keeps failing holds the gate until the daemon
        # dead-letters the job (admission_state -> 'dead' => leg A => absent
        # => cleared) or an operator cancels / soft-deletes it (a
        # cancellation lands in 'done' => leg A; a soft-delete is cleared by
        # the (0) branch on the same queue-filter proof).
        return LivenessVerdict(
            True,
            f"admission_state={admission}; {owner_reason} — treated as live "
            "(the daemon re-spawns this shape)",
            warning=(
                f"{row.work_id[:8]}: bound instance row is ABSENT on a "
                "non-terminal job — the daemon re-spawns this shape "
                "(job_processor.py:1290), so the gate is HELD"
            ),
        )

    # (B2) NEVER-STARTED HUSK — no owner to probe.  This is the ONLY place an
    # age ceiling may stand in for the liveness probe.  The window is aligned
    # to the house's existing stuck-detection notion (POK
    # ``verify-01-never-started-detector``): a row that never started and is
    # older than the never-started window will never start, so it must not
    # hold the gate forever.  WITHIN the window it still counts (fail closed).
    created = _parse_iso(row.created_at)
    if created is not None:
        age_s = (now - created).total_seconds()
        if age_s > never_started_max_age_s:
            # THE QUEUE-PAUSE EXCEPTION (the 2026-12-01 follow-up ruling, now
            # TWO-LEVEL): the husk ceiling is the ONE place this predicate can
            # clear a row that will still be dispatched — and a paused queue
            # is exactly that case.  The row is not a husk, it is WAITING: it
            # dispatches the moment the queue unpauses, and a destructive
            # sweep running then is the "never two destructive passes at once"
            # violation.  So the ceiling applies ONLY when NEITHER level is
            # paused.  The daemon honours BOTH levels identically
            # (job_processor.py:1024-1027 Level 2 queue pause, :1029-1057
            # Level 1 project master pause), so the gate must too.
            if row.project_paused:
                return LivenessVerdict(
                    True,
                    f"admission_state={admission}, never-started (no bound instance) "
                    f"aged {int(age_s)}s BUT the PROJECT queue is PAUSED — "
                    "the row dispatches on unpause, so it is treated as live (conservative)",
                    warning=(
                        f"{row.work_id[:8]}: the PROJECT job queue is PAUSED — a "
                        "never-started row still dispatches on unpause, so the "
                        "gate is HELD"
                    ),
                )
            if row.project_paused is None:
                # UNREADABLE PROJECT pause state (no project row / NULL column
                # / probe error) -> treated as PAUSED -> HOLD (fail closed).
                # It DOMINATES every queue state: if the project level cannot
                # be read we cannot know whether the whole project is stopped.
                # NOTE the deliberate DIVERGENCE from the daemon's own
                # dispatch path, which fails OPEN on a lookup error
                # (job_processor.py:1046-1052, "treating as unpaused"): the
                # queue must keep making progress, but the GATE must not
                # release on an unknown.
                return LivenessVerdict(
                    True,
                    f"admission_state={admission}, never-started (no bound instance) "
                    f"aged {int(age_s)}s and the PROJECT queue's pause state is "
                    "UNREADABLE — treated as paused, so it is treated as live (conservative)",
                    warning=(
                        f"{row.work_id[:8]}: the PROJECT queue's pause state is "
                        "UNREADABLE — treated as paused, so the gate is HELD"
                    ),
                )
            # The project level is readable and NOT paused.  Now the ROW'S OWN
            # queue level decides — with the TRI-STATE that is the whole point:
            #
            #   queue_id is None  => NO QUEUE IS ATTACHED (the model's own
            #       "None = skip queue, execute immediately") => the queue
            #       level is INAPPLICABLE, i.e. "not paused".  It is NOT
            #       "unreadable": reading it that way would make every
            #       ownerless row hold forever — the permanent-lock class this
            #       amendment exists to remove.
            #   queue_id set, is_paused NULL => the join found no job_queues
            #       row => UNREADABLE => HOLD (fail closed).
            #   queue_id set, is_paused True  => that queue is paused => HOLD.
            if row.queue_id is not None:
                if row.queue_paused:
                    return LivenessVerdict(
                        True,
                        f"admission_state={admission}, never-started (no bound instance) "
                        f"aged {int(age_s)}s BUT THE ROW'S OWN QUEUE is PAUSED — "
                        "the row dispatches on unpause, so it is treated as live (conservative)",
                        warning=(
                            f"{row.work_id[:8]}: the row's OWN job queue "
                            f"{str(row.queue_id)[:8]}... is PAUSED — it still "
                            "dispatches on unpause, so the gate is HELD"
                        ),
                    )
                if row.queue_paused is None:
                    return LivenessVerdict(
                        True,
                        f"admission_state={admission}, never-started (no bound instance) "
                        f"aged {int(age_s)}s and the row's own queue's pause state is "
                        "UNREADABLE — treated as paused, so it is treated as live (conservative)",
                        warning=(
                            f"{row.work_id[:8]}: the row's own queue "
                            f"{str(row.queue_id)[:8]}... has an UNREADABLE pause "
                            "state — treated as paused, so the gate is HELD"
                        ),
                    )
            # Neither level is paused (or no queue is attached) -> the husk
            # ceiling applies.
            return LivenessVerdict(
                False,
                f"admission_state={admission}, never-started husk (no bound instance) "
                f"aged {int(age_s)}s > {never_started_max_age_s}s",
            )
        return LivenessVerdict(
            True,
            f"admission_state={admission}, never-started (no bound instance) "
            f"aged {int(age_s)}s — within the window, treated as live (conservative)",
        )

    # Absent / unrecognized admission_state -> treated as NON-TERMINAL: the
    # row goes through the OWNER leg above (never-started husk, no age
    # evidence) and a warning names the row and the unrecognized value.
    #
    # ``task.status`` is NEVER consulted here (leader ruling, 2026-12-01):
    # it is PER-TURN, so a "completed" task row says nothing about whether
    # the JOB is still running (30f1ca18 = active/completed while the job
    # was still running; 1417bb79 = active/cancelled while its instance kept
    # emitting reports).  The row's ``task_status`` is EVIDENCE ONLY — it is
    # carried in the fixture for provenance and never feeds this verdict.
    unrecognized_warning = (
        f"{row.work_id[:8]}: unrecognized admission_state {admission or '<null>'!r} — "
        "treated as NON-terminal (conservative)"
    )
    return LivenessVerdict(
        True,
        f"admission_state={admission or '<null>'!r} unrecognized — treated as live (conservative)",
        warning=unrecognized_warning,
    )


def instruction_matches(messages: Sequence[Message]) -> bool:
    """Legacy-fallback STEM rule over USER-role content only, on the FULL
    text (ruling 1).  A row matches if ANY user-role carrier starts with the
    stem 'COMMISSION — worktree'."""
    for message in messages:
        if (message.role or "").strip().lower() != "user":
            continue
        if stem_matches(message.content):
            return True
    return False


def classify(
    row: CandidateRow,
    messages: Sequence[Message],
    liveness: LivenessVerdict,
    *,
    legacy_cutoff: datetime | None = None,
) -> Detection:
    """Apply the KIND precedence to a scoped row.

    Precedence (board note 1112 — a typed token WINS over wording):

    1. ``kind=worktree-reclaim``  -> reclaim lane (in flight)
    2. ``kind=disk-cleanup``       -> disk lane (in flight)
    3. ANY OTHER typed token       -> NOT a cleanup lane -> EXCLUDED (the row
       is neither in flight nor blocking)
    4. NO token                    -> the LEGACY fallback:
       maintenancer -> disk (text not required); leader whose USER-role text
       matches worktree|reclaim -> reclaim; scoped + live + unreadable
       instruction -> unknown (in flight, conservative).

    THE LIVENESS GATE COMES FIRST (2026-12-01 amendment, item d2): a row that
    is NOT live is NOT in flight, whatever its kind token says.  Before this
    the typed-token branches below answered "live" on their own, so a
    DEAD-OWNER cleanup row could still hold the gate (the starvation case the
    orchestrator named).  ``detect()`` already screened liveness before
    calling this function; the gate is repeated here so the pure function
    cannot be used to resurrect a dead row.
    """
    if not liveness.live:
        return Detection(row.work_id, None, False, liveness.reason, row.agent_id)
    token = _effective_kind_token(row)
    if token is not None:
        if token == KIND_TOKEN_RECLAIM:
            return Detection(
                row.work_id, KIND_RECLAIM, True,
                f"{liveness.reason}; typed kind token {token!r}",
                row.agent_id, matched=True, kind_token=token,
            )
        if token == KIND_TOKEN_DISK:
            return Detection(
                row.work_id, KIND_DISK, True,
                f"{liveness.reason}; typed kind token {token!r}",
                row.agent_id, kind_token=token,
            )
        return Detection(
            row.work_id, None, False,
            f"typed kind token {token!r} is not a cleanup lane -> EXCLUDED",
            row.agent_id, excluded=True, kind_token=token,
        )

    if not liveness.live:
        return Detection(row.work_id, None, False, liveness.reason, row.agent_id)

    if legacy_cutoff is None:
        legacy_cutoff = LEGACY_AGENT_CLAUSE_UNTIL
    agent = (row.agent_id or "").strip().lower()
    if agent == "maintenancer" and in_legacy_window(row.created_at, legacy_cutoff):
        return Detection(row.work_id, KIND_DISK, True, liveness.reason, row.agent_id)

    readable = [m for m in messages if (m.role or "").strip().lower() == "user"]
    if not readable:
        # No carrier readable -> UNREADABLE -> conservative IN FLIGHT.
        return Detection(
            row.work_id, KIND_UNKNOWN, True,
            f"{liveness.reason}; instruction unreadable", row.agent_id, unreadable=True,
        )

    if instruction_matches(messages):
        return Detection(
            row.work_id, KIND_RECLAIM, True,
            f"{liveness.reason}; instruction matched the legacy stem 'COMMISSION - worktree'",
            row.agent_id, matched=True,
        )
    return Detection(
        row.work_id, None, False,
        f"{liveness.reason}; instruction did not match the legacy stem 'COMMISSION - worktree'",
        row.agent_id,
    )


# ─────────────────────────────────────────────────────────────────────────────
# The lane kind of a row, INDEPENDENT of liveness (reporting only)
# ─────────────────────────────────────────────────────────────────────────────

def lane_kind(row: CandidateRow, *, legacy_cutoff: datetime | None = None) -> str | None:
    """The row's lane kind, or None when the kind is UNDETERMINABLE.

    The same precedence ``classify()`` applies, minus the liveness gate:

    1. ``kind=worktree-reclaim`` -> ``reclaim``
    2. ``kind=disk-cleanup``      -> ``disk``
    3. ANY OTHER typed token       -> None (a different lane kind — e.g.
       ``kind=skill-authoring`` — is NOT a cleanup lane)
    4. NO token -> the legacy fallback: ``maintenancer`` -> ``disk``;
       ``leader`` whose OWN message matches worktree|reclaim -> ``reclaim``

    The token and the keyword are read from the row's OWN commission
    (``job_queue_items.message``) and its attributed child dispatches
    (``message_queue``, anomaly 6c7690f6) ONLY — never from the
    instance-scoped event stream.  An UNDETERMINABLE kind (empty own
    message, no token, no keyword) is None: it is NEVER guessed.
    """
    token = _effective_kind_token(row)
    if token is not None:
        if token == KIND_TOKEN_RECLAIM:
            return KIND_RECLAIM
        if token == KIND_TOKEN_DISK:
            return KIND_DISK
        return None
    if legacy_cutoff is None:
        legacy_cutoff = LEGACY_AGENT_CLAUSE_UNTIL
    agent = (row.agent_id or "").strip().lower()
    if agent == "maintenancer" and in_legacy_window(row.created_at, legacy_cutoff):
        return KIND_DISK
    if agent == "leader" and stem_matches(row.job_message):
        return KIND_RECLAIM
    return None


def in_scope(row: CandidateRow, scope: Scope) -> bool:
    """The scope predicate, stated ONCE (was duplicated at collect_recent_lanes
    AND detect — one copy drifting is a scope-filter bug class)."""
    return (
        row.project_id == scope.project_id
        and row.agent_id in scope.agents
    )


def collect_recent_lanes(
    rows: Sequence[CandidateRow],
    scope: Scope,
    *,
    now: datetime,
    window_hours: int = RECENT_LANE_WINDOW_HOURS,
    legacy_cutoff: datetime | None = None,
) -> list[dict[str, Any]]:
    """The cleanup lanes CREATED within the last ``window_hours`` (default 24h).

    REPORTING ONLY — this NEVER influences ``in_flight``, ``action_needed``
    or ``relay_needed``.  It is computed from the rows the candidate query
    ALREADY returned (``created_at`` + the row's own ``message`` are both on
    the row): ZERO new DB round-trips, ZERO event fetches, and NO fetch for
    a row the detector currently skips.

    The scope filter is applied AGAIN here (the candidate SQL applies it
    too): a non-scoped row is never reported.  A row whose kind is
    UNDETERMINABLE is EXCLUDED — never guessed.
    """
    cutoff = now - timedelta(hours=window_hours)
    out: list[dict[str, Any]] = []
    for row in rows:
        if not in_scope(row, scope):
            continue
        created = _parse_iso(row.created_at)
        if created is None or created < cutoff:
            continue
        kind = lane_kind(row, legacy_cutoff=legacy_cutoff)
        if kind is None:
            continue
        out.append({"work_id": row.work_id, "kind": kind, "created_at": row.created_at})
    out.sort(key=lambda entry: (str(entry.get("created_at") or ""), str(entry["work_id"])))
    return out


# ─────────────────────────────────────────────────────────────────────────────
# Detector driver
# ─────────────────────────────────────────────────────────────────────────────

def detect(
    scope: Scope,
    adapter: Adapter,
    *,
    now: datetime,
    idle_grace_s: int = DEFAULT_IDLE_GRACE_S,
    recent: RecentLanes | None = None,
    legacy_cutoff: datetime | None = None,
) -> tuple[list[Detection], list[str], dict[str, int], list[dict[str, Any]]]:
    """Run the detector.  Returns (detections, warnings, token_coverage, seam)."""
    if legacy_cutoff is None:
        legacy_cutoff = LEGACY_AGENT_CLAUSE_UNTIL
    seam_window = timedelta(minutes=5)
    warnings: list[str] = []
    detections: list[Detection] = []
    total_scoped = 0
    stamped = 0
    unstamped = 0
    inside_window = 0
    outside_window = 0
    seam: list[dict[str, Any]] = []
    seam_candidates: list[tuple[CandidateRow, datetime]] = []
    rows = adapter.list_rows(scope)
    if recent is not None:
        recent.lanes = collect_recent_lanes(rows, scope, now=now, legacy_cutoff=legacy_cutoff)
    for row in rows:
        if not in_scope(row, scope):
            continue
        total_scoped += 1
        # THE LANE'S TYPED TOKEN: the row's own commission, or the kind its
        # child dispatch carries (message_queue attribution, anomaly
        # 6c7690f6).  The pre-screen below must see the SAME token classify()
        # uses — otherwise a post-boundary row whose kind arrives on its
        # child dispatch is skipped as "not a cleanup lane" before the
        # attribution can matter.
        token = _effective_kind_token(row)
        created = _parse_iso(row.created_at)
        in_window = in_legacy_window(row.created_at, legacy_cutoff)
        if in_window:
            inside_window += 1
        else:
            outside_window += 1
        if token is not None:
            stamped += 1
        else:
            unstamped += 1
            if not in_window:
                warnings.append(
                    f"{row.work_id[:8]}: scoped row created after {legacy_cutoff.isoformat()} "
                    "carries no typed kind token (not a cleanup lane)"
                )
        if created is not None and abs((created - legacy_cutoff).total_seconds()) <= seam_window.total_seconds():
            seam_candidates.append((row, created))
        if token is not None and token not in CLEANUP_KIND_TOKENS:
            detections.append(
                Detection(
                    row.work_id, None, False,
                    f"typed kind token {token!r} is not a cleanup lane -> EXCLUDED",
                    row.agent_id, excluded=True, kind_token=token,
                )
            )
            continue
        # LEGACY FALLBACK: for rows with NO typed token, determine whether the
        # row could be a cleanup lane BEFORE fetching its messages.
        if token is None:
            agent = (row.agent_id or "").strip().lower()
            if agent == "maintenancer" and not in_window:
                detections.append(
                    Detection(row.work_id, None, False,
                              "maintenancer outside the legacy window - not a cleanup lane",
                              row.agent_id)
                )
                continue
        liveness = evaluate_liveness(row, now=now, idle_grace_s=idle_grace_s)
        if liveness.warning:
            warnings.append(liveness.warning)
        if not liveness.live:
            detections.append(
                Detection(row.work_id, None, False, liveness.reason, row.agent_id)
            )
            continue
        messages = []
        try:
            messages = list(adapter.fetch_messages(row))
        except Exception as exc:
            warnings.append(
                f"{row.work_id[:8]}: message carrier unreadable ({type(exc).__name__})"
            )
            messages = []
        detection = classify(row, messages, liveness, legacy_cutoff=legacy_cutoff)
        if detection.unreadable:
            warnings.append(f"{row.work_id[:8]}: instruction unreadable - counted as in flight")
        detections.append(detection)
    # Build the seam report from the SAME verdicts classify() produced, so the
    # seam never disagrees with the in-flight verdict.  (Consistency fix: the
    # previous seam builder only inspected row.job_message's stem; classify()
    # inspects ALL user-role carriers including the event carrier.)
    for seam_row, seam_created in seam_candidates:
        side = "before" if seam_created < legacy_cutoff else "after"
        det = next((d for d in detections if d.work_id == seam_row.work_id), None)
        seam.append({
            "work_id": seam_row.work_id,
            "created_at": seam_row.created_at,
            "side": side,
            "verdict": det.kind if det is not None else None,
        })

    token_coverage = {
        "total_scoped": total_scoped,
        "stamped": stamped,
        "unstamped": unstamped,
        "inside_legacy_window": inside_window,
        "outside_legacy_window": outside_window,
        "legacy_window_cutoff": legacy_cutoff.isoformat(),
    }
    return detections, warnings, token_coverage, seam

# ─────────────────────────────────────────────────────────────────────────────
# Disk usage + state file
# ─────────────────────────────────────────────────────────────────────────────

class DiskUsagePct(float):
    """The Use% of a filesystem, carrying the FREE BYTES of the SAME sample.

    It IS a float — every existing comparison, ``min()`` and JSON encoding
    behaves exactly as before — but it also carries the byte counts the ONE
    ``statvfs`` call produced.  The free bytes MUST come from the same
    sample as the percentage: a second sampler would count the same tree
    twice and could disagree with the first by the bytes written between the
    two calls.
    """

    free_bytes: int
    used_bytes: int
    total_bytes: int
    avail_bytes: int

    def __new__(
        cls,
        pct: float,
        *,
        free_bytes: int,
        used_bytes: int,
        total_bytes: int,
        avail_bytes: int,
    ) -> "DiskUsagePct":
        obj = super().__new__(cls, pct)
        obj.free_bytes = int(free_bytes)
        obj.used_bytes = int(used_bytes)
        obj.total_bytes = int(total_bytes)
        obj.avail_bytes = int(avail_bytes)
        return obj


def disk_usage_pct(path: str) -> float:
    """Use% of the filesystem holding ``path`` (df semantics, statvfs).

    ONE sampler: the returned float ALSO carries the free bytes, the used
    bytes and the total bytes of the SAME ``statvfs`` call (see
    :class:`DiskUsagePct`).  The percentage is a CEILING; the action selects
    on BYTES.
    """
    stat = os.statvfs(path)
    total = stat.f_blocks * stat.f_frsize
    used = (stat.f_blocks - stat.f_bfree) * stat.f_frsize
    avail = stat.f_bavail * stat.f_frsize
    denominator = used + avail
    if denominator <= 0:
        raise OSError(f"statvfs on {path!r} reported an empty filesystem")
    pct = round(100.0 * used / denominator, 1)
    return DiskUsagePct(
        pct,
        free_bytes=avail,
        used_bytes=used,
        total_bytes=total,
        avail_bytes=avail,
    )


def default_state_file() -> str:
    """``$XDG_STATE_HOME/ensemble/...`` else ``~/.local/state/ensemble/...``."""
    xdg = os.environ.get("XDG_STATE_HOME")
    base = xdg if xdg else os.path.join(os.path.expanduser("~"), ".local", "state")
    return os.path.join(base, "ensemble", "disk-inflight-state.json")


def read_state_status(path: str) -> tuple[dict[str, Any], str]:
    """Read the sample state file, distinguishing ABSENT from CORRUPT.

    Returns ``(state, status)`` where status is ``"ok"`` | ``"absent"`` |
    ``"corrupt"``.  The distinction is load-bearing (deep review T9): an
    ABSENT file means "no evidence yet" (the two-sample rule has not
    produced a sustained value); a CORRUPT file means "the evidence we
    would have used is unreadable".  The old code swallowed every OSError
    and ValueError, so a corrupt state file was INDISTINGUISHABLE from an
    absent one and the detector failed TOWARD "never alarm" — silently.
    A corrupt file is now a LOUD warning, never a silent absent.
    """
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        return {}, "absent"
    except (OSError, ValueError):
        return {}, "corrupt"
    if not isinstance(data, dict):
        return {}, "corrupt"
    return data, "ok"


def read_state(path: str) -> dict[str, Any]:
    """The state file's contents (``{}`` when absent OR corrupt)."""
    state, _status = read_state_status(path)
    return state


def write_state(path: str, payload: dict[str, Any]) -> None:
    """Atomic write (tmp file in the same directory + ``os.replace``)."""
    directory = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(directory, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=directory, prefix=".disk-inflight-state.", suffix=".tmp",
        delete=False,
    )
    tmp_path = handle.name
    try:
        with handle:
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def sustained_pct(
    previous: dict[str, Any],
    current_pct: float,
    *,
    now: datetime,
    max_sample_age_s: int,
) -> float | None:
    """``min(prev, cur)`` when a fresh previous sample exists, else ``None``."""
    if not previous:
        return None
    raw_prev = previous.get("disk_pct")
    if raw_prev is None:
        return None
    try:
        prev_pct = float(raw_prev)
    except (TypeError, ValueError):
        return None
    prev_at = _parse_iso(previous.get("sampled_at"))
    if prev_at is None:
        return None
    age_s = (now - prev_at).total_seconds()
    if age_s < 0 or age_s >= max_sample_age_s:
        return None
    return round(min(prev_pct, current_pct), 1)


# ─────────────────────────────────────────────────────────────────────────────
# The VELOCITY half: the sibling module, the free-bytes history, the events
# ─────────────────────────────────────────────────────────────────────────────

#: The contract version this detector speaks.  A sibling module carrying a
#: different version is REFUSED: a stale installed copy must never be mixed
#: silently with a newer detector.
VELOCITY_CONTRACT_VERSION = "disk-velocity/v1"

#: The cadence contract, stated HERE as well as in the velocity module.  The
#: velocity module is PURE and must not import the detector, so the sentence
#: lives in both files — and a unit test pins the two copies EQUAL (two
#: copies that drift are a contract that lies).
CADENCE_CONTRACT = (
    "the periodic check IMPROVES the system; it is NOT the mechanism — the "
    "system's own detector drives the action. The cadence is a MEASUREMENT "
    "cadence, not a human watch: no human is required to notice anything and "
    "no human is required to run the check."
)

#: The free-bytes HISTORY the state file keeps.  The window matches the
#: analysis window (the state file must not keep evidence the analysis
#: would refuse) and the cap bounds the file's size.
VELOCITY_HISTORY_WINDOW_S = 6 * 3600
VELOCITY_HISTORY_MAX_ROWS = 32


def state_history(state: dict[str, Any]) -> list[dict[str, Any]]:
    """The free-bytes sample HISTORY carried by the state file.

    A state file written before the velocity lane existed carries no
    free-bytes history: the runway then starts from zero and the rate stays
    UNKNOWN until the samples accumulate.  It is never back-filled from
    anywhere else — an invented sample would be invented evidence.
    """
    rows = state.get("samples")
    if isinstance(rows, list):
        return [row for row in rows if isinstance(row, dict)]
    if state.get("free_bytes") is not None:
        return [{
            "sampled_at": state.get("sampled_at"),
            "disk_pct": state.get("disk_pct"),
            "free_bytes": state.get("free_bytes"),
        }]
    return []


def velocity_history_rows(
    previous_rows: list[dict[str, Any]],
    *,
    sampled_at: str,
    disk_pct: float,
    free_bytes: int | None,
    window_s: int = VELOCITY_HISTORY_WINDOW_S,
    max_rows: int = VELOCITY_HISTORY_MAX_ROWS,
) -> list[dict[str, Any]]:
    """The free-bytes history to persist: the previous rows (PRUNED) plus
    the CURRENT sample.

    Pruning is by the sample's OWN timestamp: a row older than the window
    is evidence the analysis would refuse, so keeping it would grow the
    state file with rows nobody may quote.
    """
    rows: list[tuple[datetime, dict[str, Any]]] = []
    for row in previous_rows or ():
        if not isinstance(row, dict):
            continue
        stamp = _parse_iso(row.get("sampled_at"))
        if stamp is None:
            continue
        rows.append((stamp, dict(row)))
    current: dict[str, Any] = {"sampled_at": sampled_at, "disk_pct": disk_pct}
    if free_bytes is not None:
        current["free_bytes"] = int(free_bytes)
    rows.append((_parse_iso(sampled_at) or datetime.now(timezone.utc), current))
    rows.sort(key=lambda item: item[0])
    newest = rows[-1][0]
    pruned: list[dict[str, Any]] = []
    for stamp, row in rows:
        if (newest - stamp).total_seconds() > window_s:
            continue
        pruned.append({
            key: row[key]
            for key in ("sampled_at", "disk_pct", "free_bytes")
            if key in row
        })
    return pruned[-max_rows:]


def default_events_file(state_path: str) -> str:
    """The event-input file: BESIDE the state file.

    The state file lives at ``$XDG_STATE_HOME/ensemble/disk-inflight-state.json``,
    so the event file is ``$XDG_STATE_HOME/ensemble/disk-events.json`` — the
    same directory.  Deriving it from the state path (instead of reading the
    environment a second time) keeps ONE place that knows where the detector
    keeps its evidence.
    """
    directory = os.path.dirname(os.path.abspath(state_path)) or "."
    return os.path.join(directory, "disk-events.json")


def read_event_records(path: str | None, *, state_path: str) -> tuple[list[Any], list[str]]:
    """Read the event-input file.  Returns ``(records, warnings)``.

    An ABSENT file is the NORMAL case (no events) — never a warning.  A
    CORRUPT file is a LOUD warning: the evidence we would have used is
    unreadable, and swallowing that would hide an event input.
    """
    target = path if path else default_events_file(state_path)
    try:
        with open(target, "r", encoding="utf-8") as handle:
            body = json.load(handle)
    except FileNotFoundError:
        return [], []
    except (OSError, ValueError) as exc:
        return [], [
            f"event file {target!r} is CORRUPT ({type(exc).__name__}) — the event "
            "inputs are IGNORED (the evidence we would have used is unreadable)"
        ]
    if isinstance(body, dict):
        rows = body.get("events")
    elif isinstance(body, list):
        rows = body
    else:
        rows = None
    if not isinstance(rows, list):
        return [], [
            f"event file {target!r} does not carry an event list — the event inputs are IGNORED"
        ]
    return list(rows), []


def _velocity_candidate_paths(override: str | None = None) -> list[tuple[str, str]]:
    """``(source-label, path)`` candidates for the sibling velocity module.

    The production envelope (``run_disk_inflight_detector.sh``) extracts the
    detector from a pinned commit and runs it ALONE, so the sibling is not
    beside it.  The resolver therefore searches, in order: an explicit
    ``--velocity-module`` override, the tree the detector itself lives in,
    and the INSTALLED tree (where the sibling ships next to the detector).
    The source that was used is REPORTED in the output, so a skew between a
    pinned detector and an installed sibling is VISIBLE rather than silent.

    No environment variable is read here on purpose: the script's env reads
    are budgeted (the script must never go fishing through the environment),
    and an explicit flag is auditable where an env var is not.
    """
    candidates: list[tuple[str, str]] = []
    if override:
        candidates.append(("cli:--velocity-module", override))
    try:
        here = os.path.dirname(os.path.abspath(__file__))
    except NameError:  # pragma: no cover - __file__ is always set in practice
        here = ""
    if here:
        candidates.append(("sibling", os.path.join(here, "disk_velocity.py")))
    candidates.append((
        "installed",
        "/home/nea/agents-ensemble/current/scripts/maintenance/disk_velocity.py",
    ))
    return candidates


def load_velocity_module(override: str | None = None) -> tuple[Any | None, str, list[str]]:
    """Load the sibling velocity module.  Returns ``(module, source, warnings)``.

    A sibling that will not load, or that carries a different contract
    version, is REFUSED with a warning — the level trigger is then
    UNAFFECTED and the velocity block says so out loud.  A missing sibling
    must never crash the detector: the level trigger is the older, live
    behaviour and it keeps working.
    """
    warnings: list[str] = []
    for label, path in _velocity_candidate_paths(override):
        if not os.path.isfile(path):
            continue
        try:
            spec = importlib.util.spec_from_file_location("disk_velocity_runtime", path)
            if spec is None or spec.loader is None:
                continue
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            spec.loader.exec_module(module)
        except Exception as exc:  # noqa: BLE001 - a sibling that will not load is a warning, not a crash
            warnings.append(
                f"velocity module at {path!r} failed to load: {type(exc).__name__}"
            )
            continue
        version = getattr(module, "VELOCITY_CONTRACT_VERSION", None)
        if version != VELOCITY_CONTRACT_VERSION:
            warnings.append(
                f"velocity module at {path!r} carries contract {version!r}, expected "
                f"{VELOCITY_CONTRACT_VERSION!r} -> REFUSED"
            )
            continue
        return module, f"{label}:{path}", warnings
    warnings.append(
        "the velocity module (disk_velocity.py) could not be located — the VELOCITY "
        "trigger did not run (the level trigger is unaffected)"
    )
    return None, "", warnings


def velocity_unavailable_payload(reason: str) -> dict[str, Any]:
    """The velocity block when the sibling module could not be loaded.

    The shape is the SAME as a measured verdict (a consumer never has to
    special-case a missing key) and it says plainly that the velocity
    trigger did NOT run: silence would read as "no burst".
    """
    return {
        "status": "module_unavailable",
        "band": None,
        "projection": None,
        "trigger": {
            "fired": False,
            "reasons": [],
            "trigger_rate_bytes_per_hour": None,
            "trigger_rate_gib_per_hour": None,
            "trigger_bytes": None,
            "horizon_s": None,
            "threshold_pct": None,
        },
        "events": {
            "count": 0,
            "applied_count": 0,
            "superseded_count": 0,
            "consumed_bytes": 0,
            "reclaimed_bytes": 0,
            "net_bytes": 0,
            "rate_bytes_per_hour": 0.0,
            "rate_gib_per_hour": 0.0,
            "applied": [],
            "superseded": [],
        },
        "window_s": None,
        "window_hours": None,
        "min_samples_required": None,
        "min_sustained_intervals": None,
        "sample_count": 0,
        "sampling_cadence_s": None,
        "sampling_interval_hours": None,
        "cadence_contract": CADENCE_CONTRACT,
        "human_watch_required": False,
        "notes": [reason],
    }


# ─────────────────────────────────────────────────────────────────────────────
# DB target resolution + fence
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class DbTarget:
    """A resolved database target.  ``name`` is the DATABASE NAME only."""

    name: str
    dsn: str
    origin: str


def _dsn_db_name(dsn: str) -> str:
    """Extract the database name from a postgres DSN/URL (name only, no creds)."""
    if not dsn:
        return ""
    if "://" in dsn:
        tail = dsn.split("://", 1)[1]
        tail = tail.split("@", 1)[-1]
        path = tail.split("?", 1)[0]
        segments = [seg for seg in path.split("/") if seg]
        if segments:
            return segments[-1].split("?", 1)[0]
        return ""
    for token in dsn.split():
        if token.startswith("dbname="):
            return token.split("=", 1)[1]
    return ""


def read_env_file(path: str) -> dict[str, str]:
    """Read KEY=VALUE pairs from an env file (docker ``--env-file`` style).

    Used to source the DSN from the daemon's own env file WITHOUT putting a
    password in argv / in the crontab.  Values are never logged.
    """
    values: dict[str, str] = {}
    with open(path, "r", encoding="utf-8") as handle:
        for raw in handle:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            if key.startswith("export "):
                key = key[len("export "):].strip()
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                value = value[1:-1]
            values[key] = value
    return values


def resolve_db_target(
    *,
    db_url: str | None,
    env: dict[str, str],
) -> DbTarget:
    """Resolve the target from ``--db-url`` or the ambient env (never guess)."""
    if db_url:
        name = _dsn_db_name(db_url)
        return DbTarget(name=name, dsn=db_url, origin="--db-url")

    database_url = env.get("DATABASE_URL")
    if database_url:
        name = _dsn_db_name(database_url)
        return DbTarget(name=name, dsn=database_url, origin="DATABASE_URL")

    host = env.get("POSTGRES_HOST")
    port = env.get("POSTGRES_PORT", "5432")
    database = env.get("POSTGRES_DB")
    user = env.get("POSTGRES_USER")
    password = env.get("POSTGRES_PASSWORD")
    if not (host and database):
        raise DbResolutionError(
            "no database target: pass --db-url or set DATABASE_URL / POSTGRES_HOST+POSTGRES_DB"
        )
    parts = [f"host={host}", f"port={port}", f"dbname={database}"]
    if user:
        parts.append(f"user={user}")
    if password:
        parts.append(f"password={password}")
    return DbTarget(name=database, dsn=" ".join(parts), origin="POSTGRES_* env")


class DbResolutionError(RuntimeError):
    """The database target could not be resolved."""


class FenceRefused(RuntimeError):
    """The resolved database name is not in the allow-list."""


def check_fence(target: DbTarget, allowed: Sequence[str]) -> None:
    """Refuse unless the resolved database NAME is explicitly allowed."""
    if not allowed:
        raise FenceRefused(
            f"refusing to touch database {target.name!r}: no --allow-db given "
            f"(resolved from {target.origin})"
        )
    if target.name not in allowed:
        raise FenceRefused(
            f"refusing to touch database {target.name!r}: not in --allow-db "
            f"({', '.join(sorted(allowed))})"
        )


# ─────────────────────────────────────────────────────────────────────────────
# PostgreSQL adapter (read-only)
# ─────────────────────────────────────────────────────────────────────────────

def _is_uuid(value):
    return bool(value) and bool(re.fullmatch(
        r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}",
        str(value)))


def _is_uuidish(value):
    return bool(value) and bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", str(value)))


def _dsn_to_pgenv(dsn):
    """Parse a DSN into PG* env vars for the psql client (never printed)."""
    env = {}
    if "://" in dsn:
        from urllib.parse import urlsplit
        u = urlsplit(dsn)
        if u.hostname:
            env["PGHOST"] = u.hostname
        if u.port:
            env["PGPORT"] = str(u.port)
        if u.path and u.path.strip("/"):
            env["PGDATABASE"] = u.path.strip("/").split("/")[0]
        if u.username:
            env["PGUSER"] = u.username
        if u.password:
            env["PGPASSWORD"] = u.password
        return env
    for token in dsn.split():
        if "=" not in token:
            continue
        key, value = token.split("=", 1)
        key = key.strip().lower()
        value = value.strip()
        if key in ("host", "hostname"):
            env["PGHOST"] = value
        elif key == "port":
            env["PGPORT"] = value
        elif key in ("dbname", "database"):
            env["PGDATABASE"] = value
        elif key == "user":
            env["PGUSER"] = value
        elif key == "password":
            env["PGPASSWORD"] = value
    return env


def _psql_query(pgenv, sql, timeout_s, runner=None, dsn=None):
    """Run one SQL statement through psql and return the parsed JSON."""
    import subprocess
    env = dict(os.environ)
    env.update(pgenv)
    env["PGOPTIONS"] = "-c default_transaction_read_only=on"
    run = runner or subprocess.run
    try:
        proc = run(
            ["psql", "-A", "-t", "-q", "-v", "ON_ERROR_STOP=1", "-c", sql],
            capture_output=True, text=True, timeout=timeout_s, env=env,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("psql client not found on PATH") from exc
    except Exception as exc:
        if isinstance(exc, __import__("subprocess").TimeoutExpired):
            raise RuntimeError("psql timed out after %ds" % timeout_s) from exc
        raise
    if proc.returncode != 0:
        raise RuntimeError("psql failed: " + safe_diagnostic(proc.stderr.strip(), dsn))
    text = (proc.stdout or "").strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except (json.JSONDecodeError, ValueError) as exc:
        raise RuntimeError("psql returned non-JSON output: " + safe_diagnostic(text[:200], dsn)) from exc


#: The second-ledger fetch (the psql transport): live ``message_queue``
#: rows ONLY — the child dispatches (anomaly 6c7690f6).  The IN-list is
#: DERIVED from MQ_LIVE_STATUSES (the one source of truth) and interpolated
#: as quoted literals: the tuple's values are fixed lowercase identifiers,
#: never user input, so the psql transport's interpolation is safe here
#: (the psycopg transport binds the same tuple as placeholders).  Adding a
#: status to the tuple reaches BOTH transports (the parity test pins the
#: psql literal list against the tuple).
_MQ_STATUS_LITERALS_SQL = ",".join("'" + s + "'" for s in MQ_LIVE_STATUSES)
_MQ_SQL_PSQL = (
    "SELECT coalesce(json_agg(t), '[]'::json) FROM ("
    "SELECT m.message_id, m.instance_id, m.source, m.content "
    "FROM message_queue m "
    f"WHERE m.status IN ({_MQ_STATUS_LITERALS_SQL}) "
    "ORDER BY m.enqueued_at, m.message_id) t;"
)

_MQ_COLUMNS = ("message_id", "instance_id", "source", "content")


_POSTGRES_CANDIDATE_SQL = """
            SELECT j.job_id, j.project_id, j.agent_id, j.admission_state, j.terminal_reason,
                   j.deleted_at, j.instance_id, j.message, j.created_at, j.job_type, j.source,
                   i.status, i.last_activity_at,
                   p.job_queue_paused, j.queue_id, q.is_paused
            FROM job_queue_items j
            LEFT JOIN instances i ON i.instance_id = j.instance_id
            LEFT JOIN projects p ON p.project_id = j.project_id
            LEFT JOIN job_queues q ON q.queue_id = j.queue_id
            WHERE j.project_id = %s AND j.agent_id = ANY(%s)
            ORDER BY j.created_at, j.job_id
        """

_POSTGRES_EVENT_MESSAGES_SQL = """
            SELECT e.data::jsonb->>'role', e.data::jsonb->>'content', e.id, e.created_at
            FROM event e
            WHERE e.instance_id = %s AND e.kind = 'message_received'
            ORDER BY e.created_at, e.id
        """

_POSTGRES_DUMP_SQL = """
            SELECT j.job_id, j.project_id, j.agent_id, j.admission_state, j.terminal_reason,
                   j.deleted_at, j.instance_id, j.message, j.created_at, j.job_type, j.source,
                   i.status, i.last_activity_at,
                   (SELECT t.status FROM task t WHERE t.work_id = j.job_id
                     ORDER BY t.created_at DESC LIMIT 1)
            FROM job_queue_items j
            LEFT JOIN instances i ON i.instance_id = j.instance_id
            WHERE (
                    (j.project_id = %s
                     AND ((j.agent_id = ANY(%s) AND j.created_at >= %s)
                          OR j.admission_state IN ('queued', 'active')))
                    OR j.job_id = ANY(%s)   -- explicitly requested rows (any project)
                  )
            ORDER BY j.created_at, j.job_id
        """


def psycopg_bind_sites(scope: "Scope", *,
                       instance_id: str = "00000000-0000-4000-8000-000000000000",
                       cutoff: str = "2026-01-01T00:00:00+00:00",
                       include_job_ids: Sequence[str] = ()) -> list[tuple[str, str, tuple]]:
    """EVERY psycopg SQL/param pair the adapter can build, as (name, sql,
    params).

    THE BIND-PARITY SURFACE (round-2 review finding 1): the placeholder count
    of each SQL text and the arity of the params tuple are two numbers that
    MUST agree — a mismatch is a ProgrammingError at run time (``the query
    has 4 placeholders but 1 parameters were passed``), which on the default
    transport degraded the whole census.  The hermetic test walks THIS list
    through psycopg's own converter, so the adapter cannot build a pair the
    test does not see.
    """
    return [
        ("candidate_list_rows", _POSTGRES_CANDIDATE_SQL,
         (scope.project_id, scope.sql_agents())),
        ("message_queue_live_rows", _mq_sql_psycopg(), tuple(MQ_LIVE_STATUSES)),
        ("event_message_received", _POSTGRES_EVENT_MESSAGES_SQL, (instance_id,)),
        ("dump_rows", _POSTGRES_DUMP_SQL,
         (scope.project_id, scope.sql_agents(), cutoff, list(include_job_ids))),
    ]


def _mq_sql_psycopg():
    """The psycopg second-ledger fetch (parameterized, same status set)."""
    placeholders = ",".join("%s" for _ in MQ_LIVE_STATUSES)
    return (
        "SELECT m.message_id, m.instance_id, m.source, m.content "
        f"FROM message_queue m WHERE m.status IN ({placeholders}) "
        "ORDER BY m.enqueued_at, m.message_id"
    )


class PsqlAdapter:
    """Read-only psql transport (stdlib-only: shells out to the psql client)."""

    def __init__(self, dsn, *, timeout_s=30, runner=None):
        self._dsn = dsn
        self._timeout_s = timeout_s
        self._pgenv = _dsn_to_pgenv(dsn)
        self._target_name = _dsn_db_name(dsn)
        self._runner = runner

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return None

    def verify_database_name(self):
        import subprocess
        env = dict(os.environ)
        env.update(self._pgenv)
        env["PGOPTIONS"] = "-c default_transaction_read_only=on"
        run = self._runner or subprocess.run
        proc = run(
            ["psql", "-A", "-t", "-q", "-v", "ON_ERROR_STOP=1", "-c", "SELECT current_database();"],
            capture_output=True, text=True, timeout=self._timeout_s, env=env,
        )
        if proc.returncode != 0:
            raise RuntimeError("psql failed: " + safe_diagnostic(proc.stderr.strip(), self._dsn))
        return (proc.stdout or "").strip()

    def _run(self, sql):
        return _psql_query(self._pgenv, sql, self._timeout_s, runner=self._runner, dsn=self._dsn)

    def fetch_mq_rows(self):
        """THE SECOND LEDGER (anomaly 6c7690f6): live ``message_queue`` rows.

        Same status set as the daemon census
        (``daemon/services/disk_watchdog/storage.py::MQ_LIVE_STATUSES``).
        Read-ONLY.  A database whose ``message_queue`` table is absent
        fails LOUD (the whole run degrades) — a census that cannot read one
        of its two ledgers is UNKNOWN, never a clean "nothing in flight".
        """
        data = self._run(_MQ_SQL_PSQL)
        return list(data or [])

    def list_rows(self, scope):
        agents_sql = "ARRAY[" + ",".join("'" + a.replace("'", "''") + "'" for a in scope.sql_agents()) + "]"
        if not _is_uuid(scope.project_id):
            raise ValueError("refusing to interpolate a non-UUID project_id: %r" % scope.project_id)
        # TRANSPORT PARITY (deep review F7): this candidate query selects the
        # SAME columns as the psycopg one — INCLUDING NOT selecting
        # task.status (it is PER-TURN evidence and must never feed the
        # liveness verdict).  The fixture capture (``dump_rows``) still reads
        # it, as EVIDENCE only, on BOTH transports.
        sql = (
            "SELECT coalesce(json_agg(t), '[]'::json) FROM ("
            "SELECT j.job_id, j.project_id, j.agent_id, j.admission_state, j.terminal_reason, "
            "j.deleted_at, j.instance_id, j.message, j.created_at, j.job_type, j.source, "
            "i.status AS instance_status, i.last_activity_at AS instance_last_activity_at, "
            "p.job_queue_paused AS project_paused, j.queue_id AS queue_id, "
            "q.is_paused AS queue_paused "
            "FROM job_queue_items j "
            "LEFT JOIN instances i ON i.instance_id = j.instance_id "
            "LEFT JOIN projects p ON p.project_id = j.project_id "
            "LEFT JOIN job_queues q ON q.queue_id = j.queue_id "
            "WHERE j.project_id = '%s' AND j.agent_id = ANY(%s) "
            "ORDER BY j.created_at, j.job_id) t;" % (scope.project_id, agents_sql)
        )
        data = self._run(sql)
        out = []
        for row in (data or []):
            out.append(CandidateRow(
                work_id=str(row["job_id"]), project_id=row.get("project_id"),
                agent_id=str(row["agent_id"]), admission_state=row.get("admission_state"),
                terminal_reason=row.get("terminal_reason"), deleted_at=row.get("deleted_at"),
                instance_id=row.get("instance_id"), job_message=row.get("message"),
                created_at=row.get("created_at"), job_type=row.get("job_type"),
                source=row.get("source"), instance_status=row.get("instance_status"),
                instance_last_activity_at=row.get("instance_last_activity_at"),
                task_status=row.get("task_status"),
                project_paused=row.get("project_paused"),
                queue_id=row.get("queue_id"),
                queue_paused=row.get("queue_paused"),
            ))
        return attribute_child_dispatches(out, self.fetch_mq_rows())

    def fetch_messages(self, row):
        if not row.instance_id or not _is_uuidish(row.instance_id):
            return []
        sql = (
            "SELECT coalesce(json_agg(t), '[]'::json) FROM ("
            "SELECT e.data::jsonb->>'role' AS role, e.data::jsonb->>'content' AS content, "
            "e.id AS event_id, e.created_at "
            "FROM event e "
            "WHERE e.instance_id = '%s' AND e.kind = 'message_received' "
            "ORDER BY e.created_at, e.id) t;" % row.instance_id
        )
        data = self._run(sql)
        out = []
        for r in (data or []):
            out.append(Message(role=r.get("role") or "unknown",
                              content=r.get("content") or "",
                              carriers=("event",),
                              source_ids=(str(r.get("event_id")),)))
        if (row.job_message or "").strip():
            out.insert(0, Message(role="user", content=(row.job_message or "").strip(),
                                 carriers=("job_message",), source_ids=(row.work_id,)))
        return out

    def dump_rows(self, scope, *, window_hours=DEFAULT_DUMP_WINDOW_HOURS,
                  now=None, include_job_ids=()):
        cutoff = ((now or datetime.now(timezone.utc)) - timedelta(hours=window_hours)).isoformat()
        agents_sql = "ARRAY[" + ",".join("'" + a.replace("'", "''") + "'" for a in scope.sql_agents()) + "]"
        if not _is_uuid(scope.project_id):
            raise ValueError("refusing to interpolate a non-UUID project_id: %r" % scope.project_id)
        if include_job_ids:
            job_ids_sql = "ARRAY[" + ",".join("'" + str(j).replace("'", "''") + "'" for j in include_job_ids) + "]"
        else:
            job_ids_sql = "ARRAY[]::text[]"
        sql = (
            "SELECT coalesce(json_agg(t), '[]'::json) FROM ("
            "SELECT j.job_id, j.project_id, j.agent_id, j.admission_state, j.terminal_reason, "
            "j.deleted_at, j.instance_id, j.message, j.created_at, j.job_type, j.source, "
            "i.status AS instance_status, i.last_activity_at AS instance_last_activity_at, "
            "(SELECT t.status FROM task t WHERE t.work_id = j.job_id "
            "ORDER BY t.created_at DESC LIMIT 1) AS task_status "
            "FROM job_queue_items j "
            "LEFT JOIN instances i ON i.instance_id = j.instance_id "
            "WHERE (j.project_id = '%s' "
            "AND ((j.agent_id = ANY(%s) AND j.created_at >= '%s') "
            "OR j.admission_state IN ('queued', 'active'))) "
            "OR j.job_id = ANY(%s) "
            "ORDER BY j.created_at, j.job_id) t;" % (scope.project_id, agents_sql, cutoff, job_ids_sql)
        )
        data = self._run(sql)
        out = []
        for row in (data or []):
            out.append(CandidateRow(
                work_id=str(row["job_id"]), project_id=row.get("project_id"),
                agent_id=str(row["agent_id"]), admission_state=row.get("admission_state"),
                terminal_reason=row.get("terminal_reason"), deleted_at=row.get("deleted_at"),
                instance_id=row.get("instance_id"), job_message=row.get("message"),
                created_at=row.get("created_at"), job_type=row.get("job_type"),
                source=row.get("source"), instance_status=row.get("instance_status"),
                instance_last_activity_at=row.get("instance_last_activity_at"),
                task_status=row.get("task_status"),
            ))
        return out

class PostgresAdapter:
    """Read-only psycopg adapter.

    The candidate query carries the SCOPE filter (project + agent) and NO
    status filter — liveness is evaluated per row after the scope filter.
    """

    def __init__(self, dsn: str, *, timeout_s: int = 15) -> None:
        self._dsn = dsn
        self._timeout_s = timeout_s
        self._conn = None

    # -- lifecycle ---------------------------------------------------------
    def __enter__(self) -> "PostgresAdapter":
        try:
            import psycopg  # noqa: PLC0415 - optional dependency, imported lazily
        except ImportError as exc:  # pragma: no cover - environment dependent
            raise RuntimeError(
                "psycopg is required for the database path "
                "(pip install 'psycopg[binary]' or use the repo venv)"
            ) from exc
        self._conn = psycopg.connect(self._dsn, autocommit=False, connect_timeout=self._timeout_s)
        with self._conn.cursor() as cur:
            cur.execute("SET TRANSACTION READ ONLY")
        return self

    def __exit__(self, *exc_info) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            finally:
                self._conn = None

    # -- helpers -----------------------------------------------------------
    def verify_database_name(self) -> str:
        """Return the server's current database name (the fence's second leg)."""
        assert self._conn is not None, "adapter used outside its context manager"
        with self._conn.cursor() as cur:
            cur.execute("SELECT current_database()")
            row = cur.fetchone()
        return str(row[0]) if row else ""

    def _fetchall(self, sql: str, params: Sequence[Any]) -> list[tuple]:
        assert self._conn is not None, "adapter used outside its context manager"
        with self._conn.cursor() as cur:
            cur.execute(sql, params)
            return list(cur.fetchall())

    # -- Adapter protocol --------------------------------------------------
    def list_rows(self, scope: Scope) -> list[CandidateRow]:
        """SCOPED candidate rows.  No status filter: liveness is per-row.

        The query does NOT select ``task.status``: it is PER-TURN and must
        never feed the liveness verdict (leader ruling, 2026-12-01).  The
        fixture capture (``dump_rows``) still reads it, as EVIDENCE only.
        """
        rows = self._fetchall(
            _POSTGRES_CANDIDATE_SQL, (scope.project_id, scope.sql_agents()))
        out: list[CandidateRow] = []
        for row in rows:
            out.append(
                CandidateRow(
                    work_id=str(row[0]),
                    project_id=row[1],
                    agent_id=str(row[2]),
                    admission_state=row[3],
                    terminal_reason=row[4],
                    deleted_at=row[5],
                    instance_id=row[6],
                    job_message=row[7],
                    created_at=row[8],
                    job_type=row[9],
                    source=row[10],
                    instance_status=row[11],
                    instance_last_activity_at=row[12],
                    project_paused=row[13],
                    queue_id=row[14],
                    queue_paused=row[15],
                )
            )
        return attribute_child_dispatches(out, self.fetch_mq_rows())

    def fetch_messages(self, row: CandidateRow) -> list[Message]:
        """The instruction carriers for ONE scoped row.

        Carrier (ii): the FULL ``job_queue_items.message`` (the commission).
        Carrier (iii): the role-tagged ``event.message_received`` user rows
        (the SQL-readable analogue of the tool's user-role message stream).

        The checkpoint-derived ``job_messages`` view (carrier (i)) is NOT
        available here: the LangGraph ``messages`` channel is MSGPACK inside
        ``checkpoint_blobs`` and is not SQL-readable.
        """
        messages: list[Message] = []
        job_message = (row.job_message or "").strip()
        if job_message:
            messages.append(
                Message(role="user", content=job_message, carriers=("job_message",),
                        source_ids=(row.work_id,))
            )
        if row.instance_id:
            for role, content, event_id, created_at in self._fetch_event_messages(row.instance_id):
                messages.append(
                    Message(role=role, content=content, carriers=("event",),
                            source_ids=(str(event_id),))
                )
        return messages

    def _fetch_event_messages(self, instance_id: str) -> list[tuple]:
        return self._fetchall(_POSTGRES_EVENT_MESSAGES_SQL, (instance_id,))

    def fetch_mq_rows(self) -> list[dict]:
        """THE SECOND LEDGER (anomaly 6c7690f6): live ``message_queue`` rows.

        Same status set as the daemon census
        (``daemon/services/disk_watchdog/storage.py::MQ_LIVE_STATUSES``).
        Read-ONLY (the adapter's transaction is already READ ONLY).  A
        database whose ``message_queue`` table is absent fails LOUD (the
        whole run degrades) — a census that cannot read one of its two
        ledgers is UNKNOWN, never a clean "nothing in flight".
        """
        # PARAM SHAPE (round-2 review finding 1): the SQL carries ONE ``%s``
        # per status (four placeholders); psycopg expands a SEQUENCE of
        # params positionally.  Passing ``([...4 statuses...],)`` bound a
        # SINGLE param to four placeholders and psycopg raised
        # ProgrammingError ("the query has 4 placeholders but 1 parameters
        # were passed") — the fetch failed on the DEFAULT transport and the
        # whole run degraded.  Four SCALARS is the correct shape (an
        # ``ANY(%s)`` form with one list param is NOT: psycopg adapts a
        # Python list to a composite, not a text[]).  Pinned (hermetically,
        # no DB) by tests/unit/test_disk_inflight_detector.py::
        # test_psycopg_bind_parity_every_adapter_site and its two siblings.
        rows = self._fetchall(_mq_sql_psycopg(), tuple(MQ_LIVE_STATUSES))
        return [dict(zip(_MQ_COLUMNS, row)) for row in rows]

    # -- fixture capture ---------------------------------------------------
    def dump_rows(self, scope: Scope, *, window_hours: int = DEFAULT_DUMP_WINDOW_HOURS,
                  now: datetime | None = None,
                  include_job_ids: Sequence[str] = ()) -> list[CandidateRow]:
        """BROADER than the scope: the project's LIVE POPULATION.

        The fixture must be broader than the scope so the test proves the
        SCOPING, not just the keyword matching.  The population is bounded to
        keep the fixture small and re-capturable:

        * every row created within ``window_hours`` (default 72h), plus
        * every NON-TERMINAL row (queued/active) regardless of age — that is
          the set the liveness predicate could ever consider live.
        """
        cutoff = ((now or datetime.now(timezone.utc)) - timedelta(hours=window_hours)).isoformat()
        rows = self._fetchall(
            _POSTGRES_DUMP_SQL,
            (scope.project_id, scope.sql_agents(), cutoff, list(include_job_ids)),
        )
        out: list[CandidateRow] = []
        for row in rows:
            out.append(
                CandidateRow(
                    work_id=str(row[0]), project_id=row[1], agent_id=str(row[2]),
                    admission_state=row[3], terminal_reason=row[4], deleted_at=row[5],
                    instance_id=row[6], job_message=row[7], created_at=row[8],
                    job_type=row[9], source=row[10], instance_status=row[11],
                    instance_last_activity_at=row[12], task_status=row[13],
                )
            )
        return out


# ─────────────────────────────────────────────────────────────────────────────
# Fixture capture (read-only, sanitizing)
# ─────────────────────────────────────────────────────────────────────────────

#: Annotation keys preserved across a re-capture (the ground truth is hand-set
#: from the commission brief; a re-capture must not silently drop it).
PRESERVED_ANNOTATIONS = (
    # The PINNED status (ground truth) + why it was pinned.
    "status", "status_pinned", "status_pin_reason",
    # The hand-set ground truth from the commission brief.
    "expected_in_flight", "expected_kind", "ground_truth_source", "note",
    # Hand-set ID provenance (e.g. the event-id discrepancy record).  It is
    # hand-set evidence, not a captured value, so a re-capture must keep it.
    "event_id_provenance",
    # The DISCLOSURE of an expectation flip: the prior expectation, kept
    # verbatim so a re-capture can never silently drop it (deep review F1 —
    # the tuple's docstring promised "a re-capture must not silently drop
    # it" and did NOT deliver).
    "ground_truth_history",
    # The typed token / kind the row was annotated with (deep review T5).
    "kind", "kind_token",
)
# NOTE: ``status_captured`` is NOT preserved — it always carries the value of
# the LATEST live capture, so a re-capture refreshes it.  ``captured_at`` is
# likewise NOT preserved: every row carries the capture timestamp of the dump
# it came from (ONE timestamp per dump, applied to every row of that dump —
# never a per-row fabricated time).


#: Truncation guard ONLY — decides whether a captured message longer than
#: ``limit`` must be kept whole so the fixture does not lose a keyword
#: occurrence.  NOT a classification rule: classification uses the typed
#: token and the legacy STEM (see KIND_TOKEN_PATTERNS / STEM_RE).  Do NOT
#: wire this into classify()/detect() — a bare-word match there was the
#: defect class this commission exists to kill.
KEYWORD_RE = re.compile(r"worktree|reclaim", re.IGNORECASE)


#: A CREDENTIAL shape in a captured text is reported at capture time (deep
#: review F3).  The capture itself stores the SOURCE text verbatim — a
#: scrubbed capture cannot be reproduced from its live source, and a silent
#: divergence between a committed fixture and the row it was captured from is
#: the credibility class this commission exists to end.  The scrub happens at
#: the stdout/stderr boundary instead; a credential-shaped capture is LOUD.
_CREDENTIAL_SHAPE_RE = re.compile(
    r"(?i)(for\s+user\s+\S+|\buser\s*=\s*\S+|"
    r"(?:password|passwd|pwd|api[_-]?key|secret|token)\s*[=:]\s*\S+)"
)


def looks_like_credential(text: str | None) -> bool:
    """True when a text carries a CREDENTIAL shape (reported, never applied
    to the captured text)."""
    if not text:
        return False
    return bool(_CREDENTIAL_SHAPE_RE.search(text))


def _sanitize_text(text: str, limit: int = 4000) -> str:
    """Bound a captured text.  Never cut a keyword occurrence.

    The captured text is the SOURCE text, verbatim (deep review F3): the
    scrub rule runs at the stdout/stderr boundary, not here, so a captured
    message always equals its source text and a re-capture is byte-identical
    to the row it came from.
    """
    raw = text or ""
    if len(raw) <= limit:
        return raw
    head = raw[:limit]
    if KEYWORD_RE.search(raw[limit:]):
        # A keyword lives past the cut -> keep the whole text (the fixture must
        # carry the keyword verbatim).
        return raw
    return head + f"\n[... truncated {len(raw) - limit} chars]"


def _jsonable(value: Any) -> Any:
    """Coerce DB-native values (datetime/date) into JSON-safe strings."""
    if isinstance(value, datetime):
        return _iso(value)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def capture_fixture(
    adapter: PostgresAdapter,
    scope: Scope,
    *,
    captured_at: datetime,
    db_target_name: str,
    window_hours: int = DEFAULT_DUMP_WINDOW_HOURS,
    include_job_ids: Sequence[str] = (),
) -> dict[str, Any]:
    """Capture the fixture payload (rows + their carriers + annotations)."""
    rows = adapter.dump_rows(
        scope, window_hours=window_hours, now=captured_at, include_job_ids=include_job_ids
    )
    payload_rows: list[dict[str, Any]] = []
    for row in rows:
        messages: list[dict[str, Any]] = []
        job_message = (row.job_message or "").strip()
        if job_message and looks_like_credential(job_message):
            log(
                f"capture: row {row.work_id[:8]} carries a CREDENTIAL-SHAPED commission; "
                "the text is captured VERBATIM (scrubbing happens at the stdout/stderr "
                "boundary) — review this row before committing the fixture"
            )
        if job_message:
            messages.append({
                "role": "user",
                "content": _sanitize_text(job_message),
                "carriers": ["job_message"],
                "source_ids": [row.work_id],
            })
        event_messages: list[dict[str, Any]] = []
        if row.instance_id:
            for role, content, event_id, created_at in adapter._fetch_event_messages(row.instance_id):
                if looks_like_credential(content):
                    log(
                        f"capture: row {row.work_id[:8]} carries a CREDENTIAL-SHAPED event "
                        "message; the text is captured VERBATIM — review this row before "
                        "committing the fixture"
                    )
                event_messages.append({
                    "role": role or "unknown",
                    "content": _sanitize_text(content or ""),
                    "carriers": ["event"],
                    "source_ids": [str(event_id)],
                    "created_at": str(created_at),
                })
        # Dedupe identical (role, content) pairs — the commission is carried
        # by BOTH carriers byte-for-byte.
        seen: set[tuple[str, str]] = set()
        for message in event_messages:
            key = (message["role"], message["content"])
            if key in seen:
                for existing_msg in messages:
                    if existing_msg["role"] == key[0] and existing_msg["content"] == key[1]:
                        existing_msg["carriers"] = sorted(
                            set(existing_msg["carriers"]) | set(message["carriers"])
                        )
                        existing_msg["source_ids"] = sorted(
                            set(existing_msg["source_ids"]) | set(message["source_ids"])
                        )
                        break
                continue
            seen.add(key)
            messages.append(message)

        payload_rows.append({
            "work_id": row.work_id,
            "project_id": row.project_id,
            "agent_id": row.agent_id,
            "admission_state": _jsonable(row.admission_state),
            "terminal_reason": _jsonable(row.terminal_reason),
            "deleted_at": _jsonable(row.deleted_at),
            "instance_id": row.instance_id,
            "instance_status": _jsonable(row.instance_status),
            "instance_last_activity_at": _jsonable(row.instance_last_activity_at),
            "task_status": _jsonable(row.task_status),
            "job_type": row.job_type,
            "source": row.source,
            "created_at": _jsonable(row.created_at),
            "status": _jsonable(row.admission_state),
            "status_captured": _jsonable(row.admission_state),
            "status_pinned": False,
            "expected_in_flight": None,
            "expected_kind": None,
            "ground_truth_source": None,
            "note": None,
            "messages": messages,
            "captured_at": _iso(captured_at),
        })
    return {
        "schema": "disk_inflight_detector/fixture/v1",
        "captured_at": _iso(captured_at),
        "db_target": db_target_name,
        "scope": {"project_id": scope.project_id, "agents": list(scope.agents)},
        "message_carriers": {
            "job_message": "job_queue_items.message — the FULL commission instruction",
            "event": "event(kind='message_received') — role-tagged, FULL content",
            "not_available": (
                "job_messages(job_id, limit=12) — checkpoint-derived; the LangGraph "
                "'messages' channel is MSGPACK in checkpoint_blobs and is not SQL-readable"
            ),
        },
        "rows": payload_rows,
    }


def merge_annotations(payload: dict[str, Any], previous: dict[str, Any]) -> dict[str, Any]:
    """Carry the hand-set ground-truth annotations across a re-capture."""
    previous_rows = {r.get("work_id"): r for r in previous.get("rows", []) if isinstance(r, dict)}
    for row in payload.get("rows", []):
        old = previous_rows.get(row.get("work_id"))
        if not old:
            continue
        for key in PRESERVED_ANNOTATIONS:
            if key in old and old[key] is not None:
                row[key] = old[key]
    return payload


# ─────────────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="disk_inflight_detector",
        description="Detect in-flight disk-cleanup / worktree-reclaim lanes for a project.",
    )
    parser.add_argument("--project-id", default=DEFAULT_PROJECT_ID,
                        help="project id in scope (default: %(default)s)")
    parser.add_argument("--agents", default=",".join(DEFAULT_AGENTS),
                        help="comma separated agent ids in scope (default: %(default)s)")
    parser.add_argument("--path", default=DEFAULT_PATH,
                        help="path whose filesystem usage is measured (default: %(default)s)")
    parser.add_argument("--state-file", default=None,
                        help="sample state file (default: $XDG_STATE_HOME/ensemble/...)")
    parser.add_argument("--events-file", default=None, metavar="PATH",
                        help=("event-input file (JSON) the VELOCITY trigger consumes: the "
                              "stage-tree cut, the run residue, the test leak, the "
                              "superseded tree (default: $XDG_STATE_HOME/ensemble/"
                              "disk-events.json; an absent file means NO events)"))
    parser.add_argument("--velocity-module", default=None, metavar="PATH",
                        help=("explicit path to the sibling velocity module "
                              "(disk_velocity.py); by default it is looked up beside "
                              "the detector and in the installed tree"))
    parser.add_argument("--no-state-write", action="store_true",
                        help="dry run: do not persist the sample")
    parser.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD_PCT,
                        help="action threshold in %% (default: %(default)s)")
    parser.add_argument("--relay-threshold", type=float, default=DEFAULT_RELAY_THRESHOLD_PCT,
                        help="human-relay threshold in %% (default: %(default)s)")
    parser.add_argument("--max-sample-age-s", type=int, default=DEFAULT_MAX_SAMPLE_AGE_S,
                        help="previous sample freshness window in seconds (default: %(default)s)")
    parser.add_argument("--legacy-agent-clause-until", default=LEGACY_AGENT_CLAUSE_UNTIL_ISO,
                        help="legacy window cutoff (ISO-8601) for the maintenancer agent clause "
                             "(default: %s)" % LEGACY_AGENT_CLAUSE_UNTIL_ISO)
    parser.add_argument("--idle-grace-s", type=int, default=DEFAULT_IDLE_GRACE_S,
                        help="engaged-instance grace window in seconds (default: %(default)s)")
    parser.add_argument("--db-url", default=None,
                        help="explicit DSN (overrides the ambient env)")
    parser.add_argument("--db-env-file", default=None, metavar="PATH",
                        help=("read DATABASE_URL / POSTGRES_* from this env file "
                              "(the daemon's own .env) so no password lands in argv"))
    parser.add_argument("--transport", choices=("auto", "psycopg", "psql"), default="auto",
                        help="database transport (default: auto = psycopg if importable else psql)")
    parser.add_argument("--allow-db", action="append", default=[], metavar="NAME",
                        help="database NAME this run may touch (repeatable; default: none)")
    parser.add_argument("--dump-fixture", metavar="PATH", default=None,
                        help="capture the CI fixture (read-only) and exit")
    parser.add_argument("--dump-window-hours", type=int, default=DEFAULT_DUMP_WINDOW_HOURS,
                        help="fixture capture window in hours (default: %(default)s)")
    parser.add_argument("--dump-include-job", action="append", default=[], metavar="JOB_ID",
                        help="also capture this job id (repeatable) — e.g. rows of ANOTHER project")
    parser.add_argument("--now", default=None,
                        help="override the reference time (ISO-8601) — for tests")
    parser.add_argument("--no-recent-lanes", action="store_true",
                        help=("suppress the REPORTING-ONLY 'recent_reclaim_lanes' field "
                              "(the verdict is identical either way)"))
    return parser


def emit(payload: dict[str, Any]) -> None:
    """Print the JSON contract to stdout (logs go to stderr).

    ``suppression_reason`` is ALWAYS present — even on an error path —
    because the machine-readable contract must never carry a bare
    ``action_needed=false`` with no reason (deep review T8).

    BLINDNESS IS NEVER HEALTH (2026-12-05 contract).  ``measurement`` is
    ALWAYS present and FAILS CLOSED to ``"degraded"``: an emit site that
    forgets to label itself is treated as NOT a measurement, never as a
    clean one.  ``"ok"`` is EXCLUSIVE to a real read (ledger read AND rows
    scanned); ``"capture"`` marks the --dump-fixture path (ledger read, no
    census verdict).  Likewise the ``suppression_reason`` default can never
    claim a sample was attempted — ``no_sustained_sample`` means a sample
    WAS attempted and found nothing sustained, so it is SET EXPLICITLY by
    the success path only; the fallback below names the blind truth.
    """
    payload.setdefault("suppression_reason", "degraded_no_sample_attempted")
    payload.setdefault("measurement", "degraded")
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, sort_keys=False) + "\n")
    sys.stdout.flush()


def log(message: str, dsn: str | None = None) -> None:
    """Write ONE scrubbed + escaped diagnostic line to stderr."""
    sys.stderr.write(escape_log_text(safe_diagnostic(message, dsn)) + "\n")


def main(argv: Sequence[str] | None = None, adapter_factory=None) -> int:
    """Entry point.

    ``adapter_factory`` is the injection seam used by the unit tests: it
    receives the resolved DSN and must return a context manager exposing the
    Adapter protocol (``list_rows`` / ``fetch_messages``).  The default
    factory builds the real read-only PostgreSQL adapter.
    """
    args = build_parser().parse_args(argv)
    now = _parse_iso(args.now) if args.now else datetime.now(timezone.utc)
    legacy_cutoff = _parse_iso(args.legacy_agent_clause_until)
    if legacy_cutoff is None:
        # DEGRADED, not a measurement: no ledger was read, nothing was
        # scanned — [] / False here would read as "nothing in flight".
        emit({"disk_pct": None, "sustained_pct": None, "in_flight": None, "action_needed": None,
              "measurement": "degraded",
              "error": f"invalid --legacy-agent-clause-until value: {args.legacy_agent_clause_until!r}",
              "suppression_reason": "invalid_arguments",
              "transport": "unknown"})
        return EXIT_FAILURE
    if now is None:
        emit({"disk_pct": None, "sustained_pct": None, "in_flight": None, "action_needed": None,
              "measurement": "degraded",
              "error": f"invalid --now value: {args.now!r}",
              "suppression_reason": "invalid_arguments"})
        return EXIT_FAILURE

    scope = Scope(
        project_id=args.project_id,
        agents=tuple(a.strip() for a in args.agents.split(",") if a.strip()),
    )

    # -- resolve + fence BEFORE any connection --------------------------------
    # PRECEDENCE (deep review F14):  --db-url  >  --db-env-file  >  ambient
    # DATABASE_URL  >  ambient POSTGRES_*.  An env file is resolved ALONE —
    # it is NOT merged key-wise into the ambient env, because a merged env
    # let an ambient DATABASE_URL win over an env file that defines only
    # POSTGRES_* (the env file would then be silently ignored).
    env = dict(os.environ)
    if args.db_env_file:
        try:
            env = read_env_file(args.db_env_file)
        except OSError as exc:
            emit({"disk_pct": None, "sustained_pct": None, "in_flight": None, "action_needed": None,
                  "measurement": "degraded",
                  "error": f"cannot read --db-env-file {args.db_env_file!r}: {type(exc).__name__}",
                  "db_target": None,
                  "suppression_reason": "db_target_unresolved"})
            return EXIT_FAILURE
    try:
        target = resolve_db_target(db_url=args.db_url, env=env)
    except DbResolutionError as exc:
        emit({"disk_pct": None, "sustained_pct": None, "in_flight": None, "action_needed": None,
              "measurement": "degraded",
              "error": str(exc), "db_target": None,
              "suppression_reason": "db_target_unresolved"})
        return EXIT_FAILURE
    try:
        check_fence(target, args.allow_db)
    except FenceRefused as exc:
        emit({"disk_pct": None, "sustained_pct": None, "in_flight": None, "action_needed": None,
              "measurement": "degraded",
              "error": str(exc), "db_target": target.name or None,
              "suppression_reason": "db_fence_refused"})
        return EXIT_FAILURE

    state_path = args.state_file or default_state_file()
    warnings: list[str] = []

    try:
        usage = disk_usage_pct(args.path)
    except OSError as exc:
        # statvfs NEVER ran to completion here: ``disk_pct: 0.0`` was a
        # FABRICATED sentinel (the defect this contract fixes).  A failed
        # disk measurement is degraded with NO number at all — not a
        # pass-shaped zero.
        emit({"disk_pct": None, "sustained_pct": None, "in_flight": None, "action_needed": None,
              "measurement": "degraded",
              "error": f"statvfs failed on {args.path!r}: {type(exc).__name__}",
              "db_target": target.name or None, "warnings": warnings,
              "suppression_reason": "disk_measurement_failed"})
        return EXIT_FAILURE
    # ONE sampler: the percentage and the free bytes come from the SAME
    # statvfs call, so they cannot disagree and the tree is never counted
    # twice.  A patched sampler that carries no bytes yields ``None``.
    pct = float(usage)
    free_bytes = getattr(usage, "free_bytes", None)
    used_bytes = getattr(usage, "used_bytes", None)

    if args.transport == "psycopg":
        factory = adapter_factory or (lambda dsn: PostgresAdapter(dsn))
        transport = "psycopg"
    elif args.transport == "psql":
        factory = adapter_factory or (lambda dsn: PsqlAdapter(dsn))
        transport = "psql"
    else:
        try:
            import psycopg as _ps  # noqa: F401
            factory = adapter_factory or (lambda dsn: PostgresAdapter(dsn))
            transport = "psycopg"
        except ImportError:
            factory = adapter_factory or (lambda dsn: PsqlAdapter(dsn))
            transport = "psql"
    # REPORTING ONLY: the collector for 'recent_reclaim_lanes'.  None means
    # the field is suppressed (--no-recent-lanes) — the verdict is identical.
    recent: RecentLanes | None = None if args.no_recent_lanes else RecentLanes()
    try:
        with factory(target.dsn) as adapter:
            verify = getattr(adapter, "verify_database_name", None)
            verified = verify() if callable(verify) else target.name
            if verified and target.name and verified != target.name:
                # DEGRADED: connected, ZERO rows scanned.  The disk number is
                # real (statvfs already ran) but the in-flight fields never
                # were — they are null, with the real disk reading preserved
                # under an explicitly-named key.
                emit({"disk_pct": None, "sustained_pct": None, "in_flight": None, "action_needed": None,
                      "measurement": "degraded",
                      "error": (f"database fence: resolved target {target.name!r} but the server "
                                f"reports {verified!r}"),
                      "db_target": verified, "warnings": warnings,
                      "disk_pct_measured": pct,
                      "suppression_reason": "db_fence_refused"})
                return EXIT_FAILURE

            if args.dump_fixture:
                payload = capture_fixture(
                    adapter, scope, captured_at=now, db_target_name=verified,
                    window_hours=args.dump_window_hours,
                    include_job_ids=args.dump_include_job,
                )
                previous: dict[str, Any] = {}
                if os.path.exists(args.dump_fixture):
                    try:
                        with open(args.dump_fixture, "r", encoding="utf-8") as handle:
                            previous = json.load(handle)
                    except (OSError, ValueError):
                        previous = {}
                payload = merge_annotations(payload, previous if isinstance(previous, dict) else {})
                directory = os.path.dirname(os.path.abspath(args.dump_fixture)) or "."
                os.makedirs(directory, exist_ok=True)
                write_state(args.dump_fixture, payload)  # atomic tmp + replace
                os.chmod(args.dump_fixture, 0o644)
                log(f"fixture written: {args.dump_fixture} ({len(payload['rows'])} rows)")
                # CAPTURE, not a census: the ledger WAS read (the fixture
                # rows) but NO in-flight verdict was produced, so the
                # census-shaped fields are null — an empty ``in_flight`` with
                # ``action_needed: false`` here was the same pass-shaped lie.
                # ``disk_pct`` IS a real measurement — it stays.
                emit({"disk_pct": pct, "sustained_pct": None, "in_flight": None, "action_needed": None,
                      "measurement": "capture",
                      "db_target": verified, "transport": transport,
                      "fixture": os.path.abspath(args.dump_fixture),
                      "fixture_rows": len(payload["rows"]),
                      "suppression_reason": "not_a_census"})
                return EXIT_OK

            detections, warnings, token_coverage, seam = detect(
                scope, adapter, now=now, idle_grace_s=args.idle_grace_s,
                recent=recent, legacy_cutoff=legacy_cutoff,
            )
    except Exception as exc:  # noqa: BLE001 - the contract is "never a bare traceback"
        log(f"disk_inflight_detector: {type(exc).__name__}: {exc}", dsn=target.dsn)
        # The stdout ``error`` field is part of the machine-readable contract:
        # it is SCRUBBED, so an exception message carrying a password / DSN /
        # URL-with-credentials can never reach stdout (the stderr log is
        # scrubbed by ``log()``).  The exception TYPE is kept — the scrubbed
        # string stays informative.
        # THE GATE HOLDS: a failed query produces NO verdict, so the empty
        # ``in_flight`` must never be read as "no lane is running" (that
        # would be the false-negative direction).  Say so explicitly.
        warnings.append(
            "the candidate/owner query FAILED — the gate is HELD: no verdict was "
            "produced (in_flight is null because nothing was read, NOT because "
            "no lane is running)"
        )
        emit({"disk_pct": None, "sustained_pct": None, "in_flight": None, "action_needed": None,
              "measurement": "degraded",
              "error": safe_diagnostic(f"{type(exc).__name__}: {exc}", target.dsn),
              "db_target": target.name or None,
              "warnings": warnings,
              "disk_pct_measured": pct,
              "suppression_reason": "ledger_read_failed"})
        return EXIT_FAILURE

    # CROSS-KIND SUPPRESSION IS INTENDED POLICY (2026-12-01, item d1 — the
    # orchestrator's ruling, kept as a ruling, NOT "fixed"): there is NO kind
    # filter here, and there must NOT be one.  Both kinds are DESTRUCTIVE —
    # ``worktree-reclaim`` deletes worktrees, ``disk-cleanup`` deletes files —
    # so the invariant is "never two destructive passes at once": a live
    # disk-cleanup row suppresses a reclaim trigger and vice versa.  The
    # coupling's failure mode is bounded by LIVENESS: a row whose owner is
    # DEAD does not hold the gate (the (d2) owner-binding), so a dead-owner
    # disk-cleanup row can never starve a reclaim trigger.
    in_flight = [
        {"work_id": detection.work_id, "kind": detection.kind}
        for detection in detections
        if detection.live and detection.kind
    ]

    previous_state, state_status = read_state_status(state_path)
    if state_status == "corrupt":
        warnings.append(
            f"state file {state_path!r} is CORRUPT — the previous sample could not be "
            "read (treated as NO evidence; the two-sample rule restarts)"
        )
    sustained = sustained_pct(previous_state, pct, now=now, max_sample_age_s=args.max_sample_age_s)

    # ── the VELOCITY half (the burst the LEVEL trigger cannot see) ─────────
    # The math lives in the sibling module (PURE functions); this is the
    # wiring.  A sibling that cannot be loaded leaves the LEVEL trigger
    # untouched and says so out loud — silence would read as "no burst".
    velocity_module, velocity_source, velocity_warnings = load_velocity_module(
        getattr(args, "velocity_module", None)
    )
    warnings.extend(velocity_warnings)
    velocity_payload: dict[str, Any]
    velocity_action = False
    if velocity_module is None:
        velocity_payload = velocity_unavailable_payload(
            "the velocity module could not be loaded — the VELOCITY trigger did not run"
        )
    else:
        history = state_history(previous_state)
        # The CURRENT sample is part of the band: the window must end at the
        # newest evidence, not one sample before it.  A sampler that carries
        # no free bytes contributes no sample (it is not evidence).
        current_row: dict[str, Any] = {"sampled_at": _iso(now), "disk_pct": pct}
        if free_bytes is not None:
            current_row["free_bytes"] = int(free_bytes)
        event_records, event_warnings = read_event_records(
            args.events_file, state_path=state_path
        )
        warnings.extend(event_warnings)
        parsed_events, parse_warnings = velocity_module.parse_events(event_records)
        warnings.extend(parse_warnings)
        # THE EVENT LINE: the newest PERSISTED sample (the previous run's
        # measurement).  An event reported after it has not been counted by
        # an earlier run; an event at or before it HAS been, and counting it
        # again would make the trigger fire on the same report for ever.
        persisted = velocity_module.parse_samples(history)
        event_boundary = persisted[-1].sampled_at if persisted else None
        try:
            verdict = velocity_module.evaluate_velocity(
                samples=velocity_module.parse_samples(history + [current_row]),
                events=parsed_events,
                event_boundary=event_boundary,
                now=now,
                used_bytes=used_bytes,
                free_bytes=free_bytes,
                threshold_pct=args.threshold,
            )
        except Exception as exc:  # noqa: BLE001 - a broken sibling must not take the level trigger down
            warnings.append(f"the velocity evaluation FAILED ({type(exc).__name__}) — the trigger did not run")
            velocity_payload = velocity_unavailable_payload(
                f"the velocity evaluation failed ({type(exc).__name__}) — the VELOCITY trigger did not run"
            )
        else:
            velocity_payload = verdict.as_dict()
            velocity_payload["module_source"] = velocity_source
            velocity_action = bool(verdict.trigger_fired)

    # THE VELOCITY TRIGGER IS A SECOND, ADDITIVE TRIGGER.  It ORs into
    # ``action_needed``; the ``in_flight == []`` conjunct is KEPT, so a
    # velocity burst can never start a second destructive pass beside a live
    # one.  ``relay_needed`` is NOT touched: the relay stays the human-facing
    # LEVEL gate at >= 95%, and the velocity trigger exists precisely so the
    # ACTION happens without waiting for a human.
    action_needed = bool(
        (sustained is not None and sustained >= args.threshold) or velocity_action
    ) and not in_flight
    relay_needed = bool(sustained is not None and sustained >= args.relay_threshold and not in_flight)
    # LEADER RULING (2026-12-01, recorded) — THIS LINE keeps the
    # ``not in_flight`` conjunct: ``relay_needed`` is conservative and matches
    # the ruling; changing it is a semantics change that would need its own
    # round.  Full ruling: module docstring "RELAY RULING" section + the live
    # fixture's schema_notes (relay_needed_ruling_2026_12_01) — the Phase-2
    # skill lane's handoff surfaces.
    # WHY the action was NOT taken (deep review T8).  "action_needed=false" is
    # AMBIGUOUS without it: "no previous sample", "below threshold" and "a
    # lane is already running" are three different worlds and the hourly
    # rule consumes exactly this verdict.
    if in_flight:
        suppression_reason = "cleanup_in_flight"
    elif velocity_action:
        suppression_reason = "velocity_trigger"
    elif sustained is None:
        suppression_reason = "no_sustained_sample"
    elif sustained < args.threshold:
        suppression_reason = "below_threshold"
    else:
        suppression_reason = "none"

    if not args.no_state_write:
        try:
            write_state(state_path, {
                "sampled_at": _iso(now),
                "disk_pct": pct,
                # THE FREE BYTES of the SAME sample (one sampler).  The
                # history is what the VELOCITY band rests on; the two-sample
                # rule above keeps reading the top-level keys.
                "free_bytes": free_bytes,
                "samples": velocity_history_rows(
                    state_history(previous_state),
                    sampled_at=_iso(now),
                    disk_pct=pct,
                    free_bytes=free_bytes,
                ),
                "db_target": target.name,
                "in_flight": in_flight,
            })
        except OSError as exc:
            warnings.append(f"state file write failed: {type(exc).__name__}")

    warnings_out = warnings[:MAX_WARNINGS]
    warnings_dropped = len(warnings) - len(warnings_out)
    payload: dict[str, Any] = {
        "disk_pct": pct,
        # THE FREE BYTES of the same sample (bytes, not a percentage).
        "free_bytes": free_bytes,
        # "ok" is EXCLUSIVE to a real read: the ledger WAS read AND rows
        # were scanned.  Every other emit site is "degraded" or "capture";
        # a truthiness-based consumer must gate on THIS token, because
        # ``not None`` is True and null fields alone cannot save it.
        "measurement": "ok",
        "transport": transport,
        "token_coverage": token_coverage,
        "legacy_boundary_seam": seam,
        "sustained_pct": sustained,
        "in_flight": in_flight,
        "action_needed": action_needed,
        "suppression_reason": suppression_reason,
        "state_status": state_status,
        "threshold_pct": args.threshold,
        "relay_threshold_pct": args.relay_threshold,
        "relay_needed": relay_needed,
        "sustained": sustained is not None,
        "sampled_at": _iso(now),
        "prev_sample_at": previous_state.get("sampled_at"),
        "state_file": state_path,
        "db_target": target.name,
        "idle_grace_s": args.idle_grace_s,
        "scope": {"project_id": scope.project_id, "agents": list(scope.agents)},
        "scanned_rows": len(detections),
        "warnings": warnings_out,
        "warnings_dropped": warnings_dropped,
        "detections": [
            {
                "work_id": d.work_id, "agent_id": d.agent_id, "live": d.live,
                "kind": d.kind, "reason": d.reason,
            }
            for d in detections if d.live
        ],
        # THE VELOCITY TRIGGER: the band, the projection, the trigger, and the
        # EVIDENCE they rest on (the window and the sample count).  A rate
        # without its window and its sample count is not a claim.
        "velocity": velocity_payload,
    }
    if recent is not None:
        # REPORTING ONLY — the cleanup lanes CREATED in the last 24 h.  It is
        # NOT part of the verdict: in_flight / action_needed / relay_needed
        # are computed above, from the detections, and never from this field.
        payload["recent_reclaim_lanes"] = recent.lanes
    emit(payload)
    return EXIT_OK


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
