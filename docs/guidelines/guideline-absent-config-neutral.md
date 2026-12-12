# guideline-absent-config-neutral

**Status:** draft (commission `kingdom-gate-g8-absent-config-neutral`, deliverable 4; lane `g8-rule`).
**Scope:** documentation-only — the criterion of record, the reworded standard this
implementation assumes, the absent-resolution (exception) table, the two scope decisions,
the correction record, and the self-checking pin register. No daemon source is touched by
this guideline; every code site it cites is PINNED (§7) and machine-checked by
`tests/unit/test_guideline_absent_config_neutral_pins.py` (registered as
`guideline_absent_config_neutral_pins_unit_test` in `.agents/tester/PACKS.md`).

Why a repo artifact: a gate criterion living only in a board cannot be acted on by the
lanes that must act — write gate criteria where the lanes work, the repo (house lesson,
POK `kingdom-01-gate-criteria-need-a-store`).

## 1. The criterion of record (verbatim)

> EVERY ABSENT CONFIGURATION RESOLVES TO NEUTRAL, EXCEPT WHERE FAILING CLOSED PREVENTS DESTRUCTIVE ACTION — AND EACH SUCH EXCEPTION IS DOCUMENTED AND EXPOSED.

(board `wi-dda59007`, retrieved via the DB seat. This is the wording of record, not a
paraphrase. The byte-for-byte presence of this string in THIS file is machine-checked by
the pin suite — §7, the criterion token pin.)

## 2. The reworded standard this implementation assumes

The criterion as written covers ONE exception family: fail-closed refusals that prevent a
DESTRUCTIVE action. It does NOT cover the protective-guard family whose fail-closed
direction STARVES the system it guards (the RAM-guard admission-gate family: with the
knob absent, the guard refuses pre-spawn execution — nothing is destroyed, but the house
cannot work). This implementation therefore assumes the REWORDED standard below, which
carries BOTH exception clauses:

> EVERY ABSENT CONFIGURATION RESOLVES TO NEUTRAL, EXCEPT WHERE FAILING CLOSED PREVENTS DESTRUCTIVE ACTION, AND EXCEPT WHERE A PROTECTIVE GUARD'S FAIL-CLOSED DIRECTION REFUSES TO LET THE HOUSE WORK — AND EACH SUCH EXCEPTION IS DOCUMENTED AND EXPOSED.

**Branch taken: CARVE-OUT-IN-PROSE.** The standard is reworded and the protective-guard
family is DECLARED (table row 1) — it is NOT made neutral-by-absent-with-opt-in.
Rationale, stated plainly: making the RAM family neutral-by-absent would be a BEHAVIOUR
change to a guard this commission explicitly fences ("Do NOT change
RAM_GUARD_ADMISSION_GATE's behaviour, its thresholds, or its floor") and would DISABLE a
protective guard rather than document it. The carve-out is a RULE-WORDING +
EXCEPTION-TABLE act only; zero code changes ride it. Stated verbatim, byte for byte:

> the carve-out is documented here; the behaviour change awaits the Emperor's ruling on the admission rule

The carve-out is DOCUMENTATION AND TABLE ONLY, and the guard's BEHAVIOUR IS UNCHANGED —
the guard was not neutralised, it was documented. The behaviour change AWAITS THE
EMPEROR'S RULING on the admission rule — the options being release reservations for dead
instances, or make a negative fleet budget degrade to NEUTRAL. The IMMEDIATE BRAKE in the
meantime is `RAM_GUARD_ADMISSION_GATE=0`: it disables ONLY the pre-spawn refusal and does
NOT disarm containment — `daemon/services/ram_guard/guard.py:866` is the gate-OFF
short-circuit, the branch that admits without the pre-spawn refusal when the gate is OFF
(measured in this tree: the admission-gate flag is read at exactly two places — its
assignment and that decision — and the containment axis is governed separately by the
containment mode and the master enable switch, so the brake provably does NOT disarm
containment; `daemon/config.py:1826-1837` says the same in prose — "OFF disables ONLY the
pre-spawn refusal … measure + kill stay armed"). The behaviour half is the commissioning
authority's decision, not this lane's. The rationale stays visible here and in §8: a
document that documents an exception WITHOUT claiming to have fixed it is the only honest
shape — and it prevents this artifact being mistaken later for the behavioural change that
never happened (the same trap as "the fix is in v0.32.57").

## 3. The absent-resolution (exception) table

Framing: the table declares EVERY absent-configuration resolution this lane measured,
each row carrying its direction. NEUTRAL rows are the standard's compliers (absent
resolves to the no-op); PROTECTIVE and DESTRUCTIVE rows are the EXCEPTIONS the standard
requires to be documented and exposed. **This table is PARTIAL BY CONSTRUCTION — see §6.**
Pin-form rule: LINE/RANGE pins only for files NO sibling module edits in this merge;
TOKEN pins for every other cited file (§7). Every claim below is AS MEASURED WITH ITS
INSTRUMENT NAMED (§4).

| # | Knob | ABSENT => | Direction | Code site (pinned) | DOCUMENTED + EXPOSED by |
|---|------|-----------|-----------|--------------------|-------------------------|
| 1 | `RAM_GUARD_ADMISSION_GATE` | ON (True) — the pre-spawn refusal is ARMED | PROTECTIVE (the §2 carve-out family) | `daemon/config.py:1826-1837` (the `admission_gate` Field; measured here — the original cite said :1825-1837, :1825 is the previous field's closing paren) | the Field description itself ("an empty value binds the ON default; OFF values 0/false/no/off" — token-pinned); this table. DO NOT change anything in this family — no behaviour, no threshold, no floor |
| 2 | `ENSEMBLE_BOOT_AUTO_CONTINUED_PRESERVE` | "1" — the `clear_all` preserve arm (arm 3, the F-1 wedge fix) is ARMED | PROTECTIVE | `daemon/repositories/task/repository.py:184-197` (token-pinned — the g8-discard module edits this file in this merge) | the function docstring VERBATIM: "The default is ON — the F-1 wedge fix is the deliverable; the kill-switch exists for operator opt-out, NOT default-off." (token-pinned); the module comment block above it; this table. This is the exact gate on the preserve arm the g8-discard module sits inside — DO NOT change it |
| 3 | `snapshot_create_enabled` | OFF (False) | NEUTRAL (an opt-in feature resolves to its no-op) | `daemon/services/snapshot_settings_utils.py:47-61` | the docstring ("``False`` otherwise (unset default, unknown value, missing system project, DB error)") |
| 4 | the journal pipeline lock wait | `wait_s=30.0`; on lock-not-acquired the tick is SKIPPED (WARNING + `None`; the next tick retries) | PROTECTIVE (the wait shields the journal CAS from shell-writer clobber; the skip is retryable, so it does not starve the house) | `daemon/tools/upgrade_journal.py:3768-3773` and `daemon/tools/upgrade_journal.py:3811-3834` | docstrings at both sites ONLY — thin (in-code), which is exactly why it is declared HERE |
| 5 | `SCHEDULE_CONDITION_ON_NO_DATA` | BOTH STATES — the sibling g8-on-no-data module FLIPS the tree default in this same merge, so the literal default value is deliberately NOT pinned: the tree default BEFORE this merge resolved an absent `on_no_data` to "open" — fail-open on a destructive action; the declaration/default is FIXED IN THIS SAME MERGE to the non-authorising direction ("closed"), because UNKNOWN may never authorise (the standing rule from the condition-gated schedules work, `9e3551f8`) | DESTRUCTIVE-leaning (fail-open toward the action, pre-merge) | STABLE TOKENS ONLY (the literal default is never pinned): the condition key allowlist and the allowed-values set in `daemon/services/schedule_condition.py`, and the values enum of the operator-facing declaration in `daemon/models/schedule.py` | instrument (this lane's static source read): `daemon/services/schedule_condition.py` — the dataclass default at :109, the parse default at :169, the gate's open/closed branch at :339 — and `daemon/models/schedule.py:254-264` (the operator-facing declaration). The disk schedule's STORED condition carries an explicit `on_no_data: open` (live row, §4 (b)); both declared, NEITHER changed by this lane |
| 6 | `BLUEPRINT_PEAK_HOURS_WINDOW` | the DEFAULT window 12:00–20:00 GMT+7 is ACTIVE — the scan service skips itself inside it | PROTECTIVE (a quiet-hours suppression the operator never asked for, active by default) | `daemon/services/blueprint_scan_service.py` (the defaults + the absent-fallback + the skip branch, token-pinned), `daemon/routers/settings.py` (the duplicated defaults + the GET, token-pinned), `daemon/routers/schemas.py` (the response model, token-pinned); the OPPOSITE consumer `daemon/services/peak_hours.py` (token-pinned) | LIVE-SURFACE EVIDENCE, measured by the independent gate read dcb20b54 (leader 3e8bb909): 13 skips in 7 days, every skip stamped peak=12-20 tz=GMT+7, and ZERO `blueprint_peak_hours_*` rows stored. CODE SIDE, this lane's static source read: the scan service's default-window fallback at `daemon/services/blueprint_scan_service.py:118-133`, its skip branch + skip log at :141-147, the settings router's defaults at `daemon/routers/settings.py:84-88`, its GET at :643-673, and the OPPOSITE absent-rule of the other consumer at `daemon/services/peak_hours.py:11-17`. The two consumers of the SAME three keys DISAGREE — one ACTIVE-by-default, one neutral-by-absent; both declared here |
| 7 | `POSTGRES_AMBIENT_TIER2_GUARD` | REFUSED (exit 78) — the tier-2 ambient first boot is refused unless `ENSEMBLE_DB_AMBIENT_ALLOW=1` | DESTRUCTIVE (the refusal prevents an accidental ambient-POSTGRES connection) | `daemon/ensemble_config.py:138` (`assert_db_resolution_sanctioned`; token-pinned — the g8-precedence module edits this file in this merge) | the guard's docstring + the refusal MARKER log line ("DB RESOLUTION REFUSED (rogue-containment)…" — token-pinned); this table |
| 8 | `BOOT_DISCARD_EPOCH_REFUSAL` | REFUSED — the boot-recovery discard is refused when a live heartbeat is at/after the boot epoch or the boot epoch is unavailable (reasons `discard_refused:live_heartbeat_at_or_after_boot_epoch` / `discard_refused:boot_epoch_unavailable`) | DESTRUCTIVE (refuses a discard) | the gate LANDS with the g8-discard module (a merge slot ahead of this file) INSIDE `TaskRepository.clear_all` and the `MessageQueueRepository` mirror — both token-pinned at the stable method anchor (`def clear_all`) that survives the landing | the code's own journal line (landing with the module) + this table. The reason strings are declared here VERBATIM and are deliberately NOT pinned (they do not exist in this base) |
| 9 | `ENSEMBLE_POSTGRES_ENV_OVERRIDE` | NO env override — explicit config wins | NEUTRAL (the opt-in is EXPLICIT, so absent is the no-op) | `daemon/ensemble_config.py` (token-pinned at the stable `get_postgres_url` anchor); the resolver `resolve_postgres_settings` LANDS with the g8-precedence module — in THIS base the same absent-wins rule lives inline in `EnsembleConfig.get_postgres_url` | the resolver's own docstring (landing with the module) + this table |
| 10 | `MEASUREMENT_SOURCE_NAMED` (document-standard row, not a measured knob) | "a configuration's ABSENCE resolves to NEUTRAL, and a MEASUREMENT's SOURCE is named — the tier, the sample time, and the instrument that read it." | n/a — the rule is stated here; it governs how claims about measurements are made (no code site; no pin) | this table (row 10) + the framing paragraph below |

Row 10 is a document-standard row, not a measured knob: it states the rule that a
measurement's source must be named (tier, sample time, instrument), which is the lesson
this commission's data-path measurement makes sharp. Framing for row 10 — a METRIC is a
number someone asserts about the world, and an ASSERTION ABOUT A MEASUREMENT CAN LIE
EXACTLY LIKE A DEFAULT CAN — the scanner's absent peak-window resolving ACTIVE while the
Settings GET reports it as set; a metric served but scoped to another tier, or served
from a stale sample, is the SAME SHAPE — a number in a place where a reader expects the
truth. (Note the row above says "the tier" — and this commission's measurement found the
disk gauge is DEVICE-scoped rather than tier-scoped, which is exactly why the row says
the source must be NAMED: tier, sample time, instrument.)

## 4. Scope decisions on the two operator-surface lies

Criterion applied, stated plainly: a purely REPORTING/DECLARATION fix is DONE in this
commission; a live GATE-BEHAVIOUR change is carried as a NAMED OPEN ITEM and relayed
upward. Every claim is AS MEASURED WITH ITS INSTRUMENT NAMED — a claim without a named
instrument is not a measurement.

**(a) Blueprint peak hours.** The LIVE-SURFACE evidence — 13 skips in 7 days, every skip
stamped peak=12-20 tz=GMT+7, ZERO `blueprint_peak_hours_*` rows stored — is measured by
the independent gate read dcb20b54 (leader 3e8bb909); this lane did not measure the live
surface itself. The CODE side is this lane's static source read, with the file:line named
in row 6. The REPORTING half is TAKEN — a default presented as a set value is a reporting
lie; the g8-peak-reporting module makes the settings GET and the skip record carry the
window's provenance. The BEHAVIOUR half is DECLINED — carried in Operation B of the
open-item block (§8, item (c)): absent => the default window is ACTIVE for the scan
service (predicate: `daemon/services/blueprint_scan_service.py:118-133`); proposed change:
absent => NO window for the scan service (neutral-by-absent). Declined because it changes
WHEN a background scanner runs — an operator-facing behaviour decision, not a documentation fix.

**(b) Schedule `on_no_data`.** The instrument is this lane's source read of
`daemon/services/schedule_condition.py` (the dataclass default at :109, the parse default
at :169, the gate's open/closed branch at :339) and `daemon/models/schedule.py:254-264`
(the operator-facing declaration). The DECLARATION is TAKEN (row 5), and the tree default
is FIXED IN THIS SAME MERGE by the sibling g8-on-no-data module to the non-authorising
direction ("closed") — UNKNOWN may never authorise (the standing rule from the
condition-gated schedules work, `9e3551f8`). The LIVE ROW is NOT edited and REMAINS open —
carried in Operation A of the open-item block (§8, items (a) and (b)), with its identifiers
VERBATIM:

- row: `disk-threshold-maintenance-90`
- condition: `ensemble_disk_avail_bytes < 11958000000`
- `on_no_data: open`

The LIVE ROW's contents are attributed to the independent gate read dcb20b54 (leader
3e8bb909) — this lane did not read the live row itself. Changing that live row is a
live-system change OUTSIDE this lane's fence, to be commissioned deliberately later with
a receipt.

## 5. Correction record: cn 135dec36b's detector claim

cn 135dec36b's claim about the census-gate detector is CORRECTED: the detector's degraded
path has been HONEST since `00fda63df` / v0.32.35; the pass-shaped degraded behaviour was
real for <= v0.32.33; the live v0.32.57 payload is byte-identical to origin/latest. The
full dated correction section lives in
`docs/guidelines/guideline-fail-closed-census-gate.md` (the section the g8-census module
adds) — cross-referenced here, NOT duplicated, and NOT edited by this lane.

## 6. Partial by construction

The front door's 16 DOCUMENTED exceptions are NOT re-derived by this lane — this lane has
no read of the front door's sweep artifact. THIS TABLE IS PARTIAL BY CONSTRUCTION: it
carries the four rows the front door's independent gate read missed (rows 1–4), the rows
this lane measured (rows 5–9), and nothing else. Whoever holds the front door's read must
MERGE its 16 rows into this table.

## 7. The pin register

Format (the house shape — checked by
`tests/unit/test_guideline_absent_config_neutral_pins.py`):

- `<path>:<line> :: <anchor>` — LINE pin: the anchor must be an exact substring of THAT
  line (the file must exist and have at least that many lines);
- `<path>:<start>-<end> :: <anchor>` — RANGE pin (this register's documented extension of
  the house format): the file must have at least `<end>` lines and the anchor must be an
  exact substring of line `<start>`;
- `<path> :: <token>` — TOKEN pin: the token must appear byte-for-byte somewhere in the
  file;
- the separator is EXACTLY `" :: "` (one space, two colons, one space); lines whose first
  non-space character is `#` are comments, not pins; EXACTLY ONE register block.

**Pin-form rule for THIS merge (the correction of record):** LINE/RANGE pins are used
ONLY for files NO sibling module edits in this merge (`daemon/config.py`,
`daemon/services/snapshot_settings_utils.py`, `daemon/tools/upgrade_journal.py`); EVERY
other cited file carries TOKEN pins, because sibling modules in this same merge edit
those files and line numbers rot at merge time. A file:line instrument cite in the prose
of a token-pinned file is therefore backed at FILE level: the token is an exact substring
of the file and REDs if a sibling edit removes the cited content. No sibling module's NEW
test file is cited anywhere in this artifact.

<!-- pin-register: begin -->
# --- row 1: RAM_GUARD_ADMISSION_GATE (the §2 carve-out family; LINE-pinned — no sibling edits this file) ---
daemon/config.py:1826-1837 :: admission_gate: bool = Field(
daemon/config.py :: an empty value binds the ON
# --- row 1 (cont.): the IMMEDIATE BRAKE's short-circuit — the branch that ADMITS without the pre-spawn refusal when the gate is OFF (LINE-pinned — nobody edits this file in this merge) ---
daemon/services/ram_guard/guard.py:866 :: if not self._enabled or not self._admission_gate:
# --- Block 1's data-path measurement: the managed tier's metrics switch (LINE-pinned — no sibling edits this file) ---
daemon/config.py:957-965 :: metrics_enabled: bool = Field(
# --- row 2: ENSEMBLE_BOOT_AUTO_CONTINUED_PRESERVE (TOKEN-pinned — g8-discard edits this file) ---
daemon/repositories/task/repository.py :: the F-1 wedge fix is the deliverable
daemon/repositories/task/repository.py :: BOOT_AUTO_CONTINUED_PRESERVE_KILL_SWITCH_ENV
# --- row 3: snapshot_create_enabled (LINE-pinned — no sibling edits this file) ---
daemon/services/snapshot_settings_utils.py:47-61 :: async def get_snapshot_create_enabled(repo) -> bool:
# --- row 4: the journal pipeline lock wait, 30 s wait-then-skip (LINE-pinned — no sibling edits this file) ---
daemon/tools/upgrade_journal.py:3768-3773 :: Acquires the journal pipeline lock with
daemon/tools/upgrade_journal.py:3811-3834 :: Acquires the journal's per-env pipeline lock with
# --- row 5: SCHEDULE_CONDITION_ON_NO_DATA (TOKEN-pinned — the g8-on-no-data module flips the default in this merge; the literal default value is NEVER pinned) ---
daemon/services/schedule_condition.py :: _ALLOWED_KEYS = {"type", "metric", "op", "threshold", "on_no_data"
daemon/services/schedule_condition.py :: ON_NO_DATA_VALUES
daemon/models/schedule.py :: 'on_no_data': 'open|closed'
# --- row 6: BLUEPRINT_PEAK_HOURS_WINDOW (TOKEN-pinned — g8-peak-reporting edits these files) ---
daemon/services/blueprint_scan_service.py :: _DEFAULT_PEAK_START
daemon/services/blueprint_scan_service.py :: skipping scan during peak hours
daemon/routers/settings.py :: _PEAK_HOURS_START_KEY = "blueprint_peak_hours_start"
daemon/routers/settings.py :: Default peak-hours window when no metadata has been stored yet
daemon/routers/schemas.py :: class BlueprintPeakHoursResponse
daemon/services/peak_hours.py :: ABSENT-WINDOW RULE (fail-OPEN)
# --- row 7: POSTGRES_AMBIENT_TIER2_GUARD (TOKEN-pinned — g8-precedence edits this file) ---
daemon/ensemble_config.py :: def assert_db_resolution_sanctioned
daemon/ensemble_config.py :: DB RESOLUTION REFUSED (rogue-containment)
# --- rows 8 + 9: the gates that LAND with sibling modules (TOKEN-pinned at stable anchors) ---
daemon/repositories/task/repository.py :: def clear_all
daemon/repositories/message_queue/repository.py :: def clear_all
daemon/ensemble_config.py :: def get_postgres_url
# --- the criterion of record (§1), the carve-out sentence (§2), and the open-items contract (§8) ---
docs/guidelines/guideline-absent-config-neutral.md :: EVERY ABSENT CONFIGURATION RESOLVES TO NEUTRAL, EXCEPT WHERE FAILING CLOSED PREVENTS DESTRUCTIVE ACTION — AND EACH SUCH EXCEPTION IS DOCUMENTED AND EXPOSED.
docs/guidelines/guideline-absent-config-neutral.md :: the carve-out is documented here; the behaviour change awaits the
docs/guidelines/guideline-absent-config-neutral.md :: ruling on the admission rule
docs/guidelines/guideline-absent-config-neutral.md :: Open items, known risks, and the re-stamp obligation
<!-- pin-register: end -->

The register ships EXACTLY 27 pins = 6 line/range pins + 21 token pins. `EXPECTED_PIN_COUNT`
in the test is 27 and is asserted with `==`: deleting any pin REDs, adding any pin REDs.
If the count legitimately changes, the constant changes WITH the register — never
silently loosened.

## 8. Open items, known risks, and the re-stamp obligation

**Why this artifact only DOCUMENTS and does not fix.** A document that documents an
exception WITHOUT claiming to have fixed it is the only honest shape — and it prevents
this artifact being mistaken later for the behavioural change that never happened (the
same trap as "the fix is in v0.32.57"). The RAM carve-out is exactly that shape: §2
records the verbatim sentence, and the behaviour half — release reservations for dead
instances; make a negative fleet budget degrade to NEUTRAL; `RAM_GUARD_ADMISSION_GATE=0`
as the brake — is the commissioning authority's decision, relayed upward with this
artifact. Nothing here softened, disabled, or neutralised the guard.

**NAMED OPEN ITEMS — ONE BLOCK, TWO OPERATIONS.** All three findings live here; the live
surfaces stay UNEDITED. The refined rule (it replaces the earlier "one receipt per
surface" framing, which was too strong): a receipt that spans surfaces must state each
surface's state SEPARATELY, so a PARTIAL application is visible in the receipt rather
than hidden behind one "ok." A receipt MAY legitimately name several surfaces — the
defect is NOT multiplicity, it is a receipt whose SINGLE VERDICT conceals which surfaces
actually changed. So: do not refuse to put two surfaces in one document; do refuse to let
one "ok" stand for two surfaces. (The earlier single-item framing — G8-OPEN-1 the
peak-hours behaviour half, G8-OPEN-2 the live on_no_data row — is folded into these
operations: (a) and (b) are Operation A; (c) is Operation B.) Each operation's live
change is commissioned SEPARATELY, with its own receipt, and is NOT folded into this
standards lane.

**OPERATION A — THE DESTRUCTIVE SURFACE.** Carries (a) and (b) TOGETHER — same row, same
evaluator, one live-row edit + ONE RESTART + a receipt stating the FIRING BEHAVIOUR
BEFORE AND AFTER.

Identifiers (verbatim):

- row: `disk-threshold-maintenance-90`
- condition: `ensemble_disk_avail_bytes < 11958000000`
- `on_no_data: open`

**(a) THE on_no_data CONTRACT.** House rule, verbatim: "UNKNOWN may never authorise." A
destructive action must not fire because its metric was absent. INTENDED: `on_no_data`
must NEVER authorise — the non-authorising direction ("closed"). The tree default is
fixed in this same merge by the g8-on-no-data module; the LIVE row is NOT edited and
keeps its fail-open direction.

**(b) THE THRESHOLD VALUE.** `11958000000` => `12,839,804,731 B` (the 11.958 GiB caution
line; the current value is 11.137 GiB, ~0.82 GiB early; SAFE but MISLABELLED — GB and
GiB were conflated at the moment of the ruling, so the row keeps MORE headroom than
intended; it is NOT dangerous). Arithmetic re-derived independently in this lane:
11.958 GiB = 11.958 x 1,073,741,824 = 12,839,804,731.392 B, i.e. 12,839,804,731 B
(floor); the row's 11,958,000,000 B = 11.136755 GiB; the difference is 881,804,731 B =
0.8212 GiB. The row's contents are attributed to the independent gate read dcb20b54
(leader 3e8bb909) — this lane did not read the live row itself.

The receipt must state BOTH what changed AND the firing behaviour BEFORE and AFTER.

OPERATION A IS NO LONGER BLOCKED ON THE DATA PATH — THE MEASURED EVIDENCE UNBLOCKS IT.
The data path IS VERIFIED, with its instrument named. Three answers:

(1) IS THE GAUGE PRODUCED BY A PATH THAT IGNORES `limits.metrics_enabled`? YES. Instrument:
the live daemon's own condition-gate receipts (two fires an hour apart), for condition
{"metric":"ensemble_disk_avail_bytes","op":"lt","threshold":11958000000.0}:

  observed 62543024128.0  age_s 3.213205672102049   reason "comparison_false"  decision "skipped"
  observed 50548285440.0  age_s 19.59524175315164   reason "comparison_false"  decision "skipped"

The reason token is "comparison_false" — NOT "no_data_open", and both ages sit inside the
freshness window (default 60s), so the row's `on_no_data: open` HAS BEEN INERT: the
condition has been deciding on REAL free-bytes values all along, and the cross-check
agrees with the Dec-10 receipt ("fires ONLY when free bytes drop below 11.137 GiB").
Code: the disk readers carry no gate check (the metrics_query wiring's disk-availability
gauge); the sampler that drives the pull adapters starts UNCONDITIONALLY (the metrics
sampler starts at boot); the gate's applied sites in daemon/ are exactly TWO — the census
sampler's DB work and the metrics listener — neither is the host-gauge collection. The
metrics DOOR never reads the switch (it is NEVER switch-gated; its lever is token
revocation) and that file contains NO `metrics_enabled`/`metrics_gate` reference at all.
Also: the flag's nominal lever, the TEXTFILE EXPORTER, does not exist as a component in
this tree — `limits.metrics_textfile_dir` is declared (and registered as a managed key),
but NO module writes it.

(2) IS THE GAUGE TIER-SCOPED, AND WHICH TIER DOES THE CONDITION READ? It is
DEVICE-scoped, not tier-scoped: the gauge reads `os.statvfs(_data_dir())`, and the live
daemon has ENSEMBLE_DATA_DIR and DATA_DIR UNSET, so `_data_dir()` resolves "." against the
daemon cwd = the install dir. DEVICE: `stat -c %d` gives 2049 for the install dir AND 2049
for "/" — the SAME device (/dev/sda1 ext4), so the gauge and the house's `df -B1 /` watch
read ONE volume and the comparison between them is meaningful (no two-volume artefact). The
alerting seam the condition consumes (the condition's reader -> the checkpoint_metrics
registry) reads THAT gauge — the same volume the watch reads — so there is NO tier
mismatch for this metric. Values: `df -B1 /` at 2026-12-12T01:21:07Z = total
246,918,062,080 B, used 201,108,533,248 B, avail 45,792,751,616 B (82%); the gauge's
own two receipts differ by 11,999,974,688 B over exactly one hour = 11.18 GiB/h.

(3) DOES THE SETTINGS GET REPORT THE EFFECTIVE VALUE OF THE METRIC, OR A CONFIGURED
DEFAULT? There is NO Settings surface reporting that metric at all; the metric's EFFECTIVE
value is served on the metrics door (`GET /api/metrics/snapshot` = "the current published
values", via the provider = the registry's published readings), which is the effective
value, not a configured default. The same lie CLASS on the Settings surface is the
peak-window GET — a configured default reported as if set — which this merge fixes (the
`source` field).

=> Operation A's data-path block is ANSWERED. Operation A is commissioned WITH THAT
QUESTION RESOLVED, not carried, and the edit's ONLY behavioural effect is the NO-DATA case
(fire -> skip) — the direction "UNKNOWN may never authorise" mandates.

What REMAINS UNREAD (and is IMMATERIAL to this data path): the managed tier's live value.
The env tier abstains — the live daemon's process environment (pid 3187682, the
ensemble-prod on :9797) contains ZERO variables matching "METRICS", so
`ENSEMBLE_METRICS_ENABLED` is UNSET for the live daemon and cannot override anything
(instrument: a presence-only read of /proc/<pid>/environ, names only, no values). The
gate's one-shot boot receipt ("[Metrics] `ENSEMBLE_METRICS_ENABLED` unset; deferring to
`limits.metrics_enabled`") is absent from every retained live log (the daemon booted
18:19; the retained daemon log starts 22:54; launcher.log starts 2026-11-01), and the
metrics route answers 302 (auth). I did NOT read the prod DB and did NOT use a
credential; the managed tier's live value was NOT read. It is immaterial because that
value gates the census DB work and the tool-usage family, not the host gauges.

One caveat the measurement makes sharp (it belongs to the receipt, which must state the
firing behaviour BEFORE and AFTER): the no-data branch is reached when the metric is
NEVER PUBLISHED or when its age exceeds the freshness window (default 60s). A daemon
RESTART is exactly a never-published window until the sampler's first tick — and
Operation A involves ONE RESTART. So the receipt must state the behaviour in that window
too: with `on_no_data: closed` a restart-window evaluation REFUSES to fire (safe); with
the row's current `open` it would fire on a never-published metric. That is the
concrete reason the edit is protective rather than merely tidy.

**(B) THE THRESHOLD-SEMANTICS QUESTION — a NAMED OPEN QUESTION INSIDE OPERATION A,
REPORTED AS A HYPOTHESIS WITH THE ARITHMETIC SHOWN (NOT AS A FACT), and NOT widening
Operation A's scope on its strength — it is an INPUT to the commissioned edit, not the
edit:** On the live volume (`df -B1 /` @ 2026-12-12T01:21:07Z, total 246,918,062,080 B):
the row's CURRENT threshold 11,958,000,000 B = 4.843% free = 95.157% used; the INTENDED
byte value 12,839,804,731 B = 5.200% free = 94.800% used; the watch's 90% line (10% free)
= 24,691,806,208 B = 23.00 GiB; the gap 90%-line -> intended threshold =
11,852,001,477 B = 11.04 GiB, which at the gauge's own measured 11.18 GiB/h is ~59
MINUTES — i.e. the schedule would fire ~59 min later than the watch's 90% caution line.
=> THE HYPOTHESIS: the row named `disk-threshold-maintenance-90` does NOT sit on the 90%
line, and the GB/GiB correction ALONE MAY NOT RESTORE THE INTENDED SEMANTICS — a
PERCENTAGE expressed as a FIXED ABSOLUTE byte value DRIFTS as the volume fills (the same
number sits at ~95% used on a fuller volume than when it was ruled). Two readings remain
OPEN: (i) the intended condition was the 90% line (10% free = 24,691,806,208 B on THIS
volume — and that too would drift, so it should be a RATIO), or (ii) the "90" in the
row's name is not a percentage at all (a cadence or an id). This lane cannot settle which
from the tree (the original ruling's text is not in the repo). Say plainly: the data path
is VERIFIED; the threshold's intended SEMANTICS remain an open input to the commissioned
edit, and Operation A's scope is unchanged.

**(C) THE NEW DOCUMENT-STANDARD ROW — added to the SAME TABLE where the RAM-guard family
is named, VERBATIM:** "a configuration's ABSENCE resolves to NEUTRAL, and a
MEASUREMENT's SOURCE is named — the tier, the sample time, and the instrument that read
it." The framing that belongs beside it: a METRIC is a number someone asserts about the
world, and an ASSERTION ABOUT A MEASUREMENT CAN LIE EXACTLY LIKE A DEFAULT CAN — the
scanner's absent peak-window resolving ACTIVE while the Settings GET reports it as set; a
metric served but scoped to another tier, or served from a stale sample, is the SAME
SHAPE — a number in a place where a reader expects the truth. (Note the row above says
"the tier" — and this commission's measurement found the disk gauge is DEVICE-scoped
rather than tier-scoped, which is exactly why the row says the source must be NAMED:
tier, sample time, instrument.)

**OPERATION B — THE OBSERVABILITY SURFACE.** Carries (c) ALONE — NO restart semantics,
NO destructive surface, ITS OWN RECEIPT, and that receipt MUST STATE EACH OF THE TWO
SURFACES SEPARATELY: a fix to the DEFAULT with the GET still lying is a PARTIAL
APPLICATION and must be VISIBLE as partial in the receipt. Two surfaces, two states, never
one "ok."

**(c) THE OPERATOR-SURFACE LIE.** The scanner's absent peak-window resolves to ACTIVE
while the Settings GET reports that default AS IF IT WERE SET (13 skips in 7 days, every
one stamped peak=12-20 tz=GMT+7, ZERO `blueprint_peak_hours_*` rows; instrument: the
independent gate read dcb20b54, leader 3e8bb909). NEITHER is the disk schedule's row;
NEITHER affects when the disk schedule fires — bundling them would put a blueprint-scan
default and a disk-schedule condition under ONE receipt.

What it IS: an OPERATOR-SURFACE LIE — the surface that REPORTS the effective value is
not the surface that COMPUTES it. It deserves its own receipt precisely because it is a
lie about a setting, and a lie that PERSISTS AFTER ITS OWN FIX: this merge fixed the
REPORTING half only (the GET and the skip log now carry the window's provenance,
`source="default"|"stored"`); the DEFAULT VALUE and the scanner's ACTIVE-by-default
behaviour remain live.

absent => ACTIVE is the defect; the fix is the DEFAULT. The scanner's default must resolve
to NEUTRAL (or the setting must exist and be set); the Settings GET must report a
default AS A DEFAULT. a surface that reports a default as if it were set is a surface NO
READER CAN TRUST — and every other gate in the house reads its values through it.

**fixed in the tree = the DECLARATION / contract / default; still live and UNEDITED = the
schedule row and its threshold value (Operation A's surface), and the settings default
(Operation B's surface).**

**Re-stamp obligation.** Sibling modules in this merge edit token-pinned files; a sibling
edit that removes or rewords a pinned TOKEN must RE-STAMP the register in the same change
(the same obligation the census-gate register carries). The two `def clear_all` anchors
and the `def get_postgres_url` anchor are chosen to survive their
modules' edits; if an extraction changes the anchored text, the pin REDs by design —
re-stamp it, do not loosen it.
