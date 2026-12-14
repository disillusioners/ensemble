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
now reads in THREE CLAUSES.

**Clause 1 — absence resolves to NEUTRAL** (with its two documented exception families):

> EVERY ABSENT CONFIGURATION RESOLVES TO NEUTRAL, EXCEPT WHERE FAILING CLOSED PREVENTS DESTRUCTIVE ACTION, AND EXCEPT WHERE A PROTECTIVE GUARD'S FAIL-CLOSED DIRECTION REFUSES TO LET THE HOUSE WORK — AND EACH SUCH EXCEPTION IS DOCUMENTED AND EXPOSED.

**Clause 2 — a configuration overridden by a higher precedence tier is REPORTED AS
OVERRIDDEN.** A knob that a higher tier beats must say so in the surface that reports it:
a report that names the losing tier's value describes a system that is not running.

**Clause 3 — A REPORTED VALUE MUST DESCRIBE THE SYSTEM'S BEHAVIOUR.** If the flag reads
`false` while the gauge is served anyway, the surface reporting the flag reports a value
that does NOT describe the system's behaviour — an operator reading it concludes the gate
is off and is wrong.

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
containment; `daemon/config.py:1840-1850` in the CURRENT merged tree says the same in prose — "OFF disables ONLY the
pre-spawn refusal … measure + kill stay armed"). CLAUSE 2 travels with the carve-out: a
configuration overridden by a higher precedence tier is REPORTED AS OVERRIDDEN — and this
carve-out overrides nothing, so it is REPORTED AS A DOCUMENTATION EXCEPTION and never as a
behavioural change. CLAUSE 3 travels with it too: A REPORTED VALUE MUST DESCRIBE THE
SYSTEM'S BEHAVIOUR — the guard's behaviour is UNCHANGED and this document says so, so the
report describes the system as it IS rather than as the carve-out might have made it. All
of it in ONE breath, because a carve-out that reads as a partial fix is worse than no
carve-out. The behaviour half is the commissioning authority's decision, not this lane's.
The rationale stays visible here and in §8: a document that documents an exception WITHOUT
claiming to have fixed it is the only honest shape — and it prevents this artifact being
mistaken later for the behavioural change that never happened (the same trap as "the fix
is in v0.32.57").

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
| 1 | `RAM_GUARD_ADMISSION_GATE` | ON (True) — the pre-spawn refusal is ARMED | PROTECTIVE (the §2 carve-out family) | `daemon/config.py:1840-1850` in the CURRENT merged tree (the pin is now TOKEN-anchored at `admission_gate: bool = Field(` — unique in the file — so a concurrent lane's line shift can no longer rot it; measured here — the original cite said :1825-1837, :1825 is the previous field's closing paren) | the Field description itself ("an empty value binds the ON default; OFF values 0/false/no/off" — token-pinned); this table. DO NOT change anything in this family — no behaviour, no threshold, no floor |
| 2 | `ENSEMBLE_BOOT_AUTO_CONTINUED_PRESERVE` | "1" — the `clear_all` preserve arm (arm 3, the F-1 wedge fix) is ARMED | PROTECTIVE | `daemon/repositories/task/repository.py:195-201` (token-pinned — the g8-discard module edits this file in this merge) | the function docstring VERBATIM: "The default is ON — the F-1 wedge fix is the deliverable; the kill-switch exists for operator opt-out, NOT default-off." (token-pinned); the module comment block above it; this table. This is the exact gate on the preserve arm the g8-discard module sits inside — DO NOT change it |
| 3 | `snapshot_create_enabled` | OFF (False) | NEUTRAL (an opt-in feature resolves to its no-op) | `daemon/services/snapshot_settings_utils.py:47-61` | the docstring ("``False`` otherwise (unset default, unknown value, missing system project, DB error)") |
| 4 | the journal pipeline lock wait | `wait_s=30.0`; on lock-not-acquired the tick is SKIPPED (WARNING + `None`; the next tick retries) | PROTECTIVE (the wait shields the journal CAS from shell-writer clobber; the skip is retryable, so it does not starve the house) | `daemon/tools/upgrade_journal.py:3783` and `daemon/tools/upgrade_journal.py:3844` in the CURRENT merged tree (both pins are now TOKEN-anchored — each anchor is unique in the file — so a concurrent lane's line shift can no longer rot them) | docstrings at both sites ONLY — thin (in-code), which is exactly why it is declared HERE |
| 5 | `SCHEDULE_CONDITION_ON_NO_DATA` | BOTH STATES — the sibling g8-on-no-data module FLIPS the tree default in this same merge, so the literal default value is deliberately NOT pinned: the tree default BEFORE this merge resolved an absent `on_no_data` to "open" — fail-open on a destructive action; the declaration/default is FIXED IN THIS SAME MERGE to the non-authorising direction ("closed"), because UNKNOWN may never authorise (the standing rule from the condition-gated schedules work, `9e3551f8`) | DESTRUCTIVE-leaning (fail-open toward the action, pre-merge) | STABLE TOKENS ONLY (the literal default is never pinned): the condition key allowlist and the allowed-values set in `daemon/services/schedule_condition.py`, and the values enum of the operator-facing declaration in `daemon/models/schedule.py` | instrument (this lane's static source read): `daemon/services/schedule_condition.py` — the dataclass default at :109, the parse default at :169, the gate's open/closed branch at :339 — and `daemon/models/schedule.py:254-264` (the operator-facing declaration). The disk schedule's STORED condition carries an explicit `on_no_data: open` (live row, §4 (b)); both declared, NEITHER changed by this lane |
| 6 | `BLUEPRINT_PEAK_HOURS_WINDOW` | the DEFAULT window 12:00–20:00 GMT+7 is ACTIVE — the scan service skips itself inside it | PROTECTIVE (a quiet-hours suppression the operator never asked for, active by default) | `daemon/services/blueprint_scan_service.py` (the defaults + the absent-fallback + the skip branch, token-pinned), `daemon/routers/settings.py` (the duplicated defaults + the GET, token-pinned), `daemon/routers/schemas.py` (the response model, token-pinned); the OPPOSITE consumer `daemon/services/peak_hours.py` (token-pinned) | LIVE-SURFACE EVIDENCE, measured by the independent gate read dcb20b54 (leader 3e8bb909): 13 skips in 7 days, every skip stamped peak=12-20 tz=GMT+7, and ZERO `blueprint_peak_hours_*` rows stored. CODE SIDE, this lane's static source read: the scan service's default-window fallback at `daemon/services/blueprint_scan_service.py:118-133`, its skip branch + skip log at :162-169, the settings router's defaults at `daemon/routers/settings.py:84-88`, its GET at :643-673, and the OPPOSITE absent-rule of the other consumer at `daemon/services/peak_hours.py:11-17`. The two consumers of the SAME three keys DISAGREE — one ACTIVE-by-default, one neutral-by-absent; both declared here |
| 7 | `POSTGRES_AMBIENT_TIER2_GUARD` | REFUSED (exit 78) — the tier-2 ambient first boot is refused unless `ENSEMBLE_DB_AMBIENT_ALLOW=1` | DESTRUCTIVE (the refusal prevents an accidental ambient-POSTGRES connection) | `daemon/ensemble_config.py:263` (`assert_db_resolution_sanctioned`; token-pinned — the g8-precedence module edits this file in this merge) | the guard's docstring + the refusal MARKER log line ("DB RESOLUTION REFUSED (rogue-containment)…" — token-pinned); this table |
| 8 | `BOOT_DISCARD_EPOCH_REFUSAL` | REFUSED — the boot-recovery discard is refused when a live heartbeat is at/after the boot epoch or the boot epoch is unavailable (reasons `discard_refused:live_heartbeat_at_or_after_boot_epoch` / `discard_refused:boot_epoch_unavailable`) | DESTRUCTIVE (refuses a discard) | the gate LANDS with the g8-discard module (a merge slot ahead of this file) INSIDE `TaskRepository.clear_all` and the `MessageQueueRepository` mirror — both token-pinned at the stable method anchor (`def clear_all`) that survives the landing | the code's own journal line (landing with the module) + this table. The reason strings are declared here VERBATIM and are deliberately NOT pinned (they do not exist in this base) |
| 9 | `ENSEMBLE_POSTGRES_ENV_OVERRIDE` | NO env override — explicit config wins | NEUTRAL (the opt-in is EXPLICIT, so absent is the no-op) | `daemon/ensemble_config.py` (token-pinned at the stable `get_postgres_url` anchor at :244, and at `resolve_postgres_settings` at :102 — both verified in the merged tree); the resolver `resolve_postgres_settings` is PRESENT in the merged tree (`daemon/ensemble_config.py:102`) and `EnsembleConfig.get_postgres_url` still resolves (`:244`) — the register pins the token `daemon/ensemble_config.py :: def get_postgres_url` | the resolver's own docstring (landing with the module) + this table |
| 10 | `MEASUREMENT_SOURCE_NAMED` (document-standard row, not a measured knob) | "a configuration's ABSENCE resolves to NEUTRAL, and a MEASUREMENT's SOURCE is named — the tier, the sample time, and the instrument that read it." | n/a — the rule is stated here; it governs how claims about measurements are made (no code site; no pin) | this table (row 10) + the framing paragraph below |
| 11 | `limits.metrics_enabled` (the metrics kill-switch) | the registry's ladder decides — BUT the gate consults a HIGHER, UNDOCUMENTED tier (`ENSEMBLE_METRICS_ENABLED`) that the registry's reported `source`/`env_value` CANNOT express; with BOTH names unset live there is no live mismatch today | CONFIRMED CAPABILITY GAP (a surface that CANNOT report the tier that wins) — NOT a present falsehood | `daemon/services/metrics_gate.py:104` (the consulted name; line-pinned) + `daemon/services/settings_service.py` (the registry's env-tier read and the published ladder; token-pinned) + `daemon/routers/schemas.py` (the fixed `source` vocabulary; token-pinned) | the HOUSE PRECEDENT the registry's own docstring already names for another key — "init kwargs beat env vars in pydantic-settings — so while a yaml literal exists, ``LIMITS_LLM_CONCURRENCY`` is silently dead today": a documented knob that is silently dead is a known class, not a one-off. SCOPE SPLIT: the IN-FENCE half is the DOCUMENTATION half ("DOCUMENT THE NAME THAT IS CONSULTED" — a sibling module lands that prose in this same merge); the BEHAVIOUR half ("MAKE THE DOCUMENTED NAME THE CONSULTED NAME") is a NAMED OPEN ITEM (§8) |
| 12 | `ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE` | NEUTRAL — no standalone role ⇒ the app behaves exactly as today (no fence, no second process, no mount change) | NEUTRAL | `daemon/config.py` (token-pinned at the field anchor `standalone_role: str \| None = Field(`) | the Field description itself (it STATES the absent-config resolution and names the env var) + the new guideline §2 (`docs/guidelines/guideline-live-views-standalone.md`) + the resolver docstring |
| 13 | `ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST` | NEUTRAL — the public role falls back to `config.daemon.host` | NEUTRAL | `daemon/config.py` (token-pinned at the field anchor `standalone_bind_host: str \| None = Field(`) | the Field description + the new guideline §4 (`docs/guidelines/guideline-live-views-standalone.md`) |
| 14 | `ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT` | NEUTRAL — the public role falls back to `config.daemon.port` (the unit sets 9850 explicitly) | NEUTRAL | `daemon/config.py` (token-pinned at the field anchor `standalone_bind_port: int \| None = Field(`) | the Field description + the new guideline §4 (`docs/guidelines/guideline-live-views-standalone.md`) |
| 15 | `ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT` | NEUTRAL — no front declared ⇒ the forwarded-scheme chain behaves exactly as today (the blind read) | NEUTRAL (the ANCHOR's absence is the no-op; the tightening is opt-in) | `daemon/config.py` (token-pinned at the field anchor `trusted_front: bool = Field(`) + `daemon/services/standalone_mode.py` (token-pinned at `STANDALONE_ROLE_ENV_VAR` and at `def evaluate_mint_base(`) | the Field description + the new guideline §4 (`docs/guidelines/guideline-live-views-standalone.md`) |
| 16 | `INSTANCE_SUPERSESSION_ENABLED` | ON (True) — the supersession ACT is ARMED: a `/new` predecessor is superseded, its wake handles are released and its turns are fenced | **PROTECTIVE** — absent, the Emperor's cost defect (the hidden predecessor keeps consuming event/watch/schedule work) persists; the row is the exposure of that deliberate default. NOT a behaviour change by itself: the row DECLARES the shipped default, it does not introduce one (the chat-bound-instance-lifecycle lane, plan §7.3) | `daemon/services/settings_service.py` — **TOKEN-pinned** at the stable text `key="instance_supersession_enabled"` (this file is edited by sibling modules in this merge, so a LINE/RANGE pin would rot) · the read site `daemon/services/supersession.py` — **TOKEN-pinned** at its stable function anchor | the `ManagedKeySpec.description` itself (the "DEFAULT ON: the absence of the key means supersession is performed" sentence) — token-pinned; this table. OFF is WHOLESALE legacy (`/new` = delete binding → terminate predecessor → mint successor, NO record, NO fence, NO orphan successor); an ALREADY-WRITTEN record keeps fencing its target (the fence reads the RECORD, never the switch) |
| 17 | `INSTANCE_SUPERSESSION_READ_ERROR_MODE` | `fail_open` (NEUTRAL — today's behaviour: a DB read failure must not start refusing turns that used to run); the `fail_closed` OPT-IN is the declared deviation | **NEUTRAL by default**; the OPT-IN deviation is PROTECTIVE (refusing is the safer posture for a superseded target), audited + counted | `daemon/services/settings_service.py` — **TOKEN-pinned** at the stable text `key="instance_supersession_read_error_mode"` (sibling-edited in this merge) · the fence's read site `daemon/services/supersession.py` — **TOKEN-pinned** at its stable function anchor | the `ManagedKeySpec.description` itself (the "DEFAULT fail_open: the absence of the key means the fence fails open" sentence) — token-pinned; this table. The row DECLARES the lever and its `fail_closed` OPT-IN (audited via the `POST /api/settings` write path, counted by the `supersession-read-failed` counter) — it does not introduce the deviation; the deviation exists only when the operator opts in |

Row 10 is a document-standard row, not a measured knob: it states the rule that a
measurement's source must be named (tier, sample time, instrument), which is the lesson
this commission's data-path measurement makes sharp. Framing for row 10 — a METRIC is a
number someone asserts about the world, and an ASSERTION ABOUT A MEASUREMENT CAN LIE
EXACTLY LIKE A DEFAULT CAN — the scanner's absent peak-window resolving ACTIVE while the
Settings GET reports it as set; a metric served but scoped to another tier, or served
from a stale sample, is the SAME SHAPE — a number in a place where a reader expects the
truth. (Note the row above says "the tier" — and this commission's measurement found the
disk gauge is DEVICE-scoped rather than tier-scoped, which is exactly why the row says
the source must be NAMED: tier, sample time, instrument.) WORKED EXAMPLE (beside this
row, verbatim): a threshold named '90' that fires at 95.2 % used is a measurement claim
that lies about its own source.

Row 11 is the metrics kill-switch's key. The mismatch: the PUBLISHED chain
(daemon/services/settings_service.py) reads and REPORTS one name — the ladder is "DB
override > os.environ[env_var] > yaml literal > registry default", the resolver's env tier
reads `os.environ[spec.env_var]` DIRECTLY, the REPORTED `env_value` comes from the SAME
name, the `source` vocabulary is fixed to {db, env, yaml, default}, and the
`limits.metrics_enabled` spec declares `env_var="LIMITS_METRICS_ENABLED"`. The GATE
(daemon/services/metrics_gate.py) consults a DIFFERENT name: `metrics_enabled()` reads
`env_explicit_enabled()` FIRST and returns it; that reads `ENSEMBLE_METRICS_ENABLED`; and
its own docstring says "The env tier wins — NO DB touch at all. When
ENSEMBLE_METRICS_ENABLED is EXPLICITLY set the managed chain is irrelevant". So a HIGHER,
UNDOCUMENTED, UNREPORTABLE TIER EXISTS ABOVE THE DOCUMENTED LADDER: the registry's
`source`/`env_value` can NEVER surface the tier that actually won. LIVE: BOTH names are
UNSET in the live daemon's environment, so both tiers abstain and there is NO live
mismatch today — a CONFIRMED CAPABILITY GAP, not a present falsehood. But the tier
machinery EXISTS: `get_last_applied_resolution()` returns `{key: {value, source, default,
env_value, yaml_value, db_override}}` and the pristine pre-override snapshot is what the
settings router uses — so the reporting surface CAN name tiers; what is wrong is the
PUBLISHED CHAIN for this key (finding A), the spec's surface claim (finding B), and the
fact that the gate's tier is not the one the chain publishes. The scope split and the
clause-2 proposal (the reporting surface must be able to NAME THE TIER IT READ, and a
configuration overridden by a higher precedence tier is REPORTED AS OVERRIDDEN) are
carried as a NAMED OPEN ITEM in §8.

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

**Pin-form rule for THIS merge (the correction of record):** TOKEN pins are the DEFAULT —
every cited file carries a TOKEN pin (an exact substring of the file), because sibling
modules in this same merge edit the cited files and line numbers rot at merge time. LINE
pins are used ONLY for files NO concurrent lane edits
(`daemon/services/snapshot_settings_utils.py`, `daemon/services/ram_guard/guard.py`,
`daemon/services/metrics_gate.py`). A file:line instrument cite in the prose of a
token-pinned file is therefore backed at FILE level: the token is an exact substring of the
file and REDs only if a sibling edit REMOVES the cited content — never because a sibling
added lines above it. No sibling module's NEW test file is cited anywhere in this artifact.

**TWO ROTS, DISCLOSED IN PLACE, AND WHY THE REGISTER IS NOW TOKEN-ANCHORED.** This
register has been re-anchored TWICE tonight, and both times for exactly the same reason —
THREE concurrent lanes are editing the same files, so a LINE pin on a concurrently-edited
file is a promise nobody can keep:

- ROT 1 (the config.py rot): the g8-metrics-tier-doc sibling corrected the SAME false
  surface claim on the config surface (a description-only edit), which shifted
  `admission_gate` 1826 -> 1840 (+14) and `metrics_enabled` 957 -> 962 (+5) — TWO anchors,
  not one;
- ROT 2 (the journal-lock rot): another lane's 27 commits touched
  `daemon/tools/upgrade_journal.py`, shifting the two journal-lock anchors 3768 -> 3783
  (+15) and 3811 -> 3844 (+33).

The DURABLE FIX, not another line re-stamp: the four line pins on those two
concurrently-edited files are now TOKEN pins — `daemon/config.py :: admission_gate: bool =
Field(`, `daemon/config.py :: metrics_enabled: bool = Field(`,
`daemon/tools/upgrade_journal.py :: Acquires the journal pipeline lock with`,
`daemon/tools/upgrade_journal.py :: Acquires the journal's per-env pipeline lock with`.
Each anchor is UNIQUE in its file (1 occurrence each), so each token pin is exactly as
precise as the line pin it replaces, and it is IMMUNE to the line shifts that keep
arriving. The pin COUNT is unchanged BY that re-anchoring (a FORM change, not an
addition — the count moved later, when the rows 12-15 pins landed). The
prose cites below name the CURRENT merged-tree line numbers AND say that the pins are
token-anchored, so a reader can still find the site when the lines move again.

<!-- pin-register: begin -->
# --- row 1: RAM_GUARD_ADMISSION_GATE (the §2 carve-out family; TOKEN-anchored after the two rots — see the pin-form rule above) ---
daemon/config.py :: admission_gate: bool = Field(
daemon/config.py :: an empty value binds the ON
# --- row 1 (cont.): the IMMEDIATE BRAKE's short-circuit — the branch that ADMITS without the pre-spawn refusal when the gate is OFF (LINE-pinned — nobody edits this file in this merge) ---
daemon/services/ram_guard/guard.py:866 :: if not self._enabled or not self._admission_gate:
# --- Block 1's data-path measurement: the managed tier's metrics switch (TOKEN-anchored after the two rots) ---
daemon/config.py :: metrics_enabled: bool = Field(
# --- Block 1's metrics-surface citations: the gate's CONSULTED name + its one-shot receipt (LINE-pinned — no sibling edits this file) ---
daemon/services/metrics_gate.py:104 :: ENV_VAR = "ENSEMBLE_METRICS_ENABLED"
daemon/services/metrics_gate.py:124 :: "`ENSEMBLE_METRICS_ENABLED` unset; deferring to `limits.metrics_enabled`"
# --- row 11: the metrics kill-switch's tier-name mismatch (TOKEN-pinned — the g8-metrics-tier-doc sibling edits settings_service.py's prose, so the file's own TEXT is the anchor) ---
daemon/services/settings_service.py :: os.environ.get(spec.env_var)
daemon/services/settings_service.py :: is silently dead today
daemon/routers/schemas.py :: source: Literal["db", "env", "yaml", "default"]
# --- row 11's citations for findings A/B/C (TOKEN-pinned — the g8-metrics-tier-doc sibling edits settings_service.py's prose, so the files' own TEXT is the anchor) ---
daemon/services/metrics_gate.py :: the authoritative per-request off-switch
daemon/routers/metrics.py :: no filtering, no reshaping
daemon/services/settings_service.py :: get_last_applied_resolution
# --- the three-clause standard's Clause 3, kept byte-exact (TOKEN pin on this document) ---
docs/guidelines/guideline-absent-config-neutral.md :: A REPORTED VALUE MUST DESCRIBE THE SYSTEM'S BEHAVIOUR
# --- row 2: ENSEMBLE_BOOT_AUTO_CONTINUED_PRESERVE (TOKEN-pinned — g8-discard edits this file) ---
daemon/repositories/task/repository.py :: the F-1 wedge fix is the deliverable
daemon/repositories/task/repository.py :: BOOT_AUTO_CONTINUED_PRESERVE_KILL_SWITCH_ENV
# --- row 3: snapshot_create_enabled (LINE-pinned — no sibling edits this file) ---
daemon/services/snapshot_settings_utils.py:47-61 :: async def get_snapshot_create_enabled(repo) -> bool:
# --- row 4: the journal pipeline lock wait, 30 s wait-then-skip (TOKEN-anchored after the two rots) ---
daemon/tools/upgrade_journal.py :: Acquires the journal pipeline lock with
daemon/tools/upgrade_journal.py :: Acquires the journal's per-env pipeline lock with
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
# --- rows 12-15: the live-views STANDALONE role knobs (TOKEN-pinned — the standalone lane edits daemon/config.py, daemon/services/standalone_mode.py and daemon/standalone_public_app.py in this same merge, so line pins would rot) ---
daemon/config.py :: standalone_role: str | None = Field(
daemon/config.py :: standalone_bind_host: str | None = Field(
daemon/config.py :: standalone_bind_port: int | None = Field(
daemon/config.py :: trusted_front: bool = Field(
daemon/services/standalone_mode.py :: STANDALONE_ROLE_ENV_VAR
daemon/services/standalone_mode.py :: def evaluate_mint_base(
daemon/standalone_public_app.py :: PUBLIC_ALLOWLIST
# --- the criterion of record (§1), the carve-out sentence (§2), and the open-items contract (§8) ---
docs/guidelines/guideline-absent-config-neutral.md :: EVERY ABSENT CONFIGURATION RESOLVES TO NEUTRAL, EXCEPT WHERE FAILING CLOSED PREVENTS DESTRUCTIVE ACTION — AND EACH SUCH EXCEPTION IS DOCUMENTED AND EXPOSED.
docs/guidelines/guideline-absent-config-neutral.md :: the carve-out is documented here; the behaviour change awaits the
docs/guidelines/guideline-absent-config-neutral.md :: ruling on the admission rule
docs/guidelines/guideline-absent-config-neutral.md :: Open items, known risks, and the re-stamp obligation
# --- row 16: the supersession act switch (chat-bound-instance-lifecycle Phase 2; TOKEN-pinned — settings_service.py is sibling-edited in this merge, supersession.py is new in this merge so its line numbers are not yet stable) ---
daemon/services/settings_service.py :: key="instance_supersession_enabled"
daemon/services/supersession.py :: DEFAULT ON: the absence of the key means supersession is performed
# --- row 17: the supersession read-error lever (TOKEN-pinned — same reason; the fail_closed OPT-IN is the declared deviation) ---
daemon/services/settings_service.py :: key="instance_supersession_read_error_mode"
daemon/services/supersession.py :: DEFAULT fail_open: the absence of the key means the fence fails open
<!-- pin-register: end -->

The register ships EXACTLY 47 pins = 4 line/range pins + 43 token pins. `EXPECTED_PIN_COUNT`
in the test is 47 (36 shipped + 7 live-views rows 12–15 + 4 chat-bound rows 16 and 17) and is asserted with `==`: deleting any pin REDs, adding any
pin REDs. If the count legitimately changes, the constant changes WITH the register — never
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

**NAMED OPEN ITEMS — ONE BLOCK, TWO OPERATIONS (and one further NAMED OPEN ITEM — the metrics-surface tier name).** All three findings live here; the live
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

<!-- correction-record:operation-a:begin -->
CORRECTION (2026-12-12): the earlier assertion recorded here was WRONG. The sentence
that was asserted (and is quoted verbatim so it stays visible) was:
"OPERATION A IS NO LONGER BLOCKED ON THE DATA PATH — THE MEASURED EVIDENCE UNBLOCKS IT."
It was wrong. OPERATION A REMAINS BLOCKED. THE BLOCK NEVER LIFTED. The three
measurements in Q1–Q4 are real work and stand as measurements; the CONCLUSION they
were used to support does not. The unblock condition is explicit: the measurement path
must produce a REAL, NON-DEGRADED measurement. UNKNOWN may never authorise.
<!-- correction-record:operation-a:end -->
The metrics surface's receipt, in FOUR QUESTIONS, each with its instrument and value. The
derived finding (the threshold is volume-specific where the doctrine requires a ratio)
rides with them.

Q1 — THE DEVICE: settled as a FACT. Instrument: `stat -f` + `findmnt` on BOTH paths (/
and the install's data dir) — same device (/dev/sda1), same fsid `cc60a3140bdd768`,
IDENTICAL stat -f fields (blocks=60,282,730 · bfree=11,183,391 · bavail=11,179,295 ·
bsize=4096), one ext4 device. Independently measured here for the LIVE CONFIGURED data
dir (ENSEMBLE_DATA_DIR/DATA_DIR unset live => `_data_dir()` evaluates inside the daemon
process to its cwd = the install dir): `stat -f -c %i` gives fsid cc60a3140bdd768 and
`stat -c %d` gives 2049 for that path AND for / => the gauge and the `df -B1 /` watch
read ONE VOLUME, and the "different volume" branch is closed BY MEASUREMENT. THE TAP IS
WORKING RIGHT NOW: at 01:08:33Z the volume read avail 45,087,645,696 B; at 01:22:19Z it
read 45,790,392,320 B — UP +702,746,624 B (+670 MiB) in fourteen minutes (a lane retired
trees; the burn REVERSED). A disagreement between the served gauge and `df` AT THE SAME
INSTANT would be the finding; a second-resolution `df` sampling is being taken around the
next hourly evaluation to pair them exactly (the live scheduler's condition-gate receipt
IS the gauge's value at its own instant). Values: `df -B1 /` at 2026-12-12T01:21:07Z =
total 246,918,062,080 B, used 201,108,533,248 B, avail 45,792,751,616 B (82%); the
gauge's own two receipts differ by 11,999,974,688 B over exactly one hour = 11.18 GiB/h.

Q2 — THE FLAG'S EFFECTIVE VALUE AND WHICH TIER WON: the env tier ABSTAINS: zero METRICS
vars in the live process environment — BOTH `ENSEMBLE_METRICS_ENABLED` and
`LIMITS_METRICS_ENABLED` are absent (instrument: a presence-only read of
/proc/<pid>/environ, names only, no values) — so the MANAGED tier won. And the effective
value is OFF, established WITHOUT reading the prod DB and WITHOUT a credential, from the
gate's own one-shot receipt (emitted iff the env is unset AND the managed key is ON) which
is ABSENT from EVERY retained live log INCLUDING the rotations (ensemble.log.1…5, spanning
multiple boots and days) while other INFO lines from the same subsystem ARE present.

Q3 — IS THE GAUGE SERVED WITH THE FLAG FALSE: YES. Instrument, pattern, scope, tree:
`git grep -n "metrics_enabled()" v0.32.57 -- daemon/` (SCOPE: the live release's build
tree; the live release is v0.32.57 = c715d1a7d and the payload ships the BINARY) returns
exactly TWO application sites — daemon/services/metrics_census.py:363 (the census sampler's
DB work) and daemon/services/metrics_listener.py:497 (the metrics listener) — neither is
the host-gauge collection, so the gate is applied NOWHERE on the path that produces the
disk gauge. And `git show v0.32.57:daemon/routers/metrics.py | grep -n
"metrics_enabled\|metrics_gate"` (SCOPE: ONE file, the LIVE BUILD tree) returns EMPTY —
the live build's router never reads the switch either. The live daemon's own
condition-gate receipts corroborate that the gauge was served with the flag FALSE: two
fires an hour apart, `observed 62543024128.0, age_s 3.213205672102049, reason
"comparison_false", decision "skipped"` and `observed 50548285440.0, age_s
19.59524175315164, reason "comparison_false", decision "skipped"` — the reason is
"comparison_false", NOT "no_data_open", and both ages sit inside the freshness window
(default 60s), so the row's `on_no_data: open` HAS BEEN INERT: the condition has been
deciding on REAL free-bytes values all along (the cross-check agrees with the Dec-10
receipt: "fires ONLY when free bytes drop below 11.137 GiB").

Q4 — DOES THE SURFACE THAT REPORTS THE FLAG NAME THE TIER IT READ: YES for the MECHANISM,
but the PUBLISHED CHAIN for this key is WRONG. The tier machinery EXISTS:
`get_last_applied_resolution()` returns `{key: {value, source, default, env_value,
yaml_value, db_override}}` and the pristine pre-override snapshot is what the settings
router uses. That is a DIFFERENT and more valuable outcome than "the surface cannot
report tiers at all" — the surface CAN report tiers; what it reports for THIS key is the
wrong tier, because the published chain names the wrong variable (findings A, B, C below).

=> The data path is VERIFIED, but the three measurements were NEVER the block —
Operation A REMAINS BLOCKED. THE BLOCK NEVER LIFTED. The unblock condition is explicit:
the measurement path must produce a REAL, NON-DEGRADED measurement, and UNKNOWN may never
authorise. Operation A is NOT commissioned by this artifact; the question is carried, not
resolved, and the edit's ONLY behavioural effect (if and when it is ever commissioned) is
the NO-DATA case (fire -> skip) — the direction "UNKNOWN may never authorise" mandates.

One caveat the measurement makes sharp (it belongs to the receipt, which must state the
firing behaviour BEFORE and AFTER): the no-data branch is reached when the metric is
NEVER PUBLISHED or when its age exceeds the freshness window (default 60s). A daemon
RESTART is exactly a never-published window until the sampler's first tick — and
Operation A involves ONE RESTART. So the receipt must state the behaviour in that window
too: with `on_no_data: closed` a restart-window evaluation REFUSES to fire (safe); with
the row's current `open` it would fire on a never-published metric. That is the
concrete reason the edit is protective rather than merely tidy.

**THE SETTINGS-SURFACE FINDINGS — A, B and C, MEASURED:**

A. THE PUBLISHED CHAIN NAMES THE LOSING TIER. The published chain for
`limits.metrics_enabled` names `LIMITS_METRICS_ENABLED` (the registry's tier) while the
gate consults `ENSEMBLE_METRICS_ENABLED` FIRST — the SAME string calls the latter
"authoritative" and publishes a chain that OMITS it. A reader following the published
chain can be wrong.

B. THE SPEC CLAIMS A SURFACE MECHANISM THE CODE DOES NOT HAVE. The same spec claims
("OFF => /metrics serves an empty 200 and the samplers stop ticking"): the served door
renders the registry with "no filtering, no reshaping" and never reads the switch (empty
grep in the LIVE BUILD tree too), and the samplers demonstrably did NOT stop — the host
gauge was published with ages 3.21 s / 19.60 s while the flag was OFF.

C. THE TIER MACHINERY EXISTS. `get_last_applied_resolution()` returns `{key: {value,
source, default, env_value, yaml_value, db_override}}` and the pristine pre-override
snapshot is what the settings router uses => question Q4's answer is "YES for the
mechanism, but the PUBLISHED CHAIN for this key is wrong" — a DIFFERENT and valuable
outcome than "the surface cannot report tiers at all".

**(B) THE THRESHOLD IS VOLUME-SPECIFIC WHERE THE DOCTRINE REQUIRES A RATIO — a PROVEN
FINDING, not a hypothesis, and NOT widening Operation A's scope on its strength — it is
STILL AN INPUT TO THE COMMISSIONED EDIT, NOT THE EDIT:** The proof is arithmetic. Measured
total = 60,282,730 blocks x 4096 = 246,918,062,080 B. Against that total: the emergency
band (< 0.9 %) = 2,222,262,559 B; the caution/normal boundary (5.2 %) = 12,839,739,228 B.
The STORED threshold 11,958,000,000 B = 4.8429 % of total (it fires 881,804,731 B =
0.821 GiB EARLY — it sits INSIDE the caution band, 0.35 points of total below where the
boundary actually is). The INTENDED threshold 12,839,804,731 B = 5.2000 % of total — it
differs from the exact 5.2 % band by 65,503 BYTES (0.0005 %). THE PROOF: the intended
value IS 5.2 % of TODAY'S volume, to within 65 KB. The ruling computed a RATIO and wrote
it down as an ABSOLUTE BYTE VALUE — so the byte value is correct ONLY for a volume of
exactly this size, and on a resized or replaced volume it silently expresses a different
ratio with NOTHING changing in the code. Same defect class as the GB/GiB mislabel: a
number that is correct for one volume and silently wrong for the next. a byte threshold
is volume-specific; a ratio is portable; the schedule carries a byte value that is
mislabelled today and unportable tomorrow. THE BANDS, as the doctrine requires, against a
measured total of 246,918,062,080 B: emergency < 2,222,262,559 B (0.9 %); caution
2,222,262,559 - 12,839,739,228 B (0.9-5.2 %); normal > 12,839,739,228 B (5.2 %).
CHARACTERISE IT AS A ROBUSTNESS ISSUE rather than a current defect: the device is the
same today, so today it is merely mislabelled; tomorrow it is wrong with no code change.
The proof also retires the earlier "90 % line" reading — the intended ratio is 5.2 %, not
10 % free — so what remains open is what the "90" in the row's name denotes at all (the
original ruling's text is not in the repo). Say plainly: the data path is VERIFIED; the
threshold's portability remains an open input to the commissioned edit, and Operation A's
scope is NOT widened on the strength of a derivation.

**(C) THE NEW DOCUMENT-STANDARD ROW — added to the SAME TABLE where the RAM-guard family
is named, VERBATIM:** "a configuration's ABSENCE resolves to NEUTRAL, and a MEASUREMENT's
SOURCE is named — the tier, the sample time, and the instrument that read it." The framing
that belongs beside it: a METRIC is a number someone asserts about the world, and an
ASSERTION ABOUT A MEASUREMENT CAN LIE EXACTLY LIKE A DEFAULT CAN — the scanner's absent
peak-window resolving ACTIVE while the Settings GET reports it as set; a metric served but
scoped to another tier, or served from a stale sample, is the SAME SHAPE — a number in a
place where a reader expects the truth. (Note the row above says "the tier" — and this
commission's measurement found the disk gauge is DEVICE-scoped rather than tier-scoped,
which is exactly why the row says the source must be NAMED: tier, sample time,
instrument.) WORKED EXAMPLE (beside this row, verbatim): a threshold named '90' that fires
at 95.2 % used is a measurement claim that lies about its own source.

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

**NAMED OPEN ITEM — THE METRICS-SURFACE TIER NAME (the BEHAVIOUR half of row 11's scope
split; its own surface, its own receipt).** Predicate: `daemon/services/metrics_gate.py` —
the gate's env tier reads `ENSEMBLE_METRICS_ENABLED` while the registry's tier reads
`LIMITS_METRICS_ENABLED`. PROPOSED CHANGE (the BEHAVIOUR half — "MAKE THE DOCUMENTED NAME
THE CONSULTED NAME", changing the gate's env tier): the gate consults the name the
registry's published ladder documents, so ONE name governs ONE knob. CLAUSE-2 PROPOSAL (the PROPOSAL side of this item — PROPOSE it; do NOT silently
rewire the ladder): a configuration overridden by a higher precedence tier is REPORTED AS
OVERRIDDEN, so the reporting surface must be able to NAME THE TIER IT READ — and the
machinery for that EXISTS (finding C: `get_last_applied_resolution()` returns the tier
fields and the settings router uses the pristine pre-override snapshot). What is missing
is not the mechanism but the CORRECTNESS of the published chain for THIS key (finding A:
it names the losing tier) and the truth of the surface claim (finding B: it claims a
mechanism the code does not have). The proposal is therefore: the published chain names
the CONSULTED name and says it outranks the registry's ladder; the false surface claim is
corrected; the reporting limitation is documented — and the report marks the
configuration OVERRIDDEN by the higher tier rather than reporting the losing tier's
value. The IN-FENCE half is the DOCUMENTATION half — "DOCUMENT THE NAME THAT IS
CONSULTED": the published chain for `limits.metrics_enabled` must name
`ENSEMBLE_METRICS_ENABLED` and say it outranks the registry's ladder — and a sibling
module (g8-metrics-tier-doc) lands that prose in daemon/services/settings_service.py in
this same merge. The BEHAVIOUR half is NOT this lane's: it changes WHAT THE GATE
CONSULTS.

**NAMED OPEN ITEM — THE TRIGGER-MACHINERY DEFECT (OPEN ITEM 6; NO CLOSURE CLAIMED).** A DEFECT
IN THE TRIGGER MACHINERY, not a documentation nicety, declared here and not closed by this
lane. The only instrument that measures RATE rather than LEVEL is the velocity sampler
(`scripts/maintenance/disk_velocity.py`, pure math; its I/O twin is
`scripts/maintenance/disk_inflight_detector.py`); its cadence contract says it runs on "the
house's hourly disk-threshold schedule". MEASURED LIVE (read-only `SELECT` on the live DB's
`source_configs` where `source_type='scheduler'`, plus the live daemon log's own
condition-gate receipts): the ONLY schedule row carrying a condition is
`disk-threshold-maintenance-90` (`7 * * * *`, tz `Asia/Ho_Chi_Minh`,
`{"op":"lt","metric":"ensemble_disk_avail_bytes","threshold":11958000000,"on_no_data":"open"}`,
enabled=true); NO other row carries a condition; that row's message does NOT invoke the
detector or the velocity sampler (0 occurrences of "detector", "velocity" or
"disk_inflight" in its 5,774-byte body). The row is gated on
`ensemble_disk_avail_bytes < 11958000000` (≈95.15 % used on this volume) with
`on_no_data: open`, and its runs come back `skipped_by_condition` — so the instrument that
measures the RATE is gated off across exactly the band the trigger exists to catch, and the
85–95 % band is covered ONLY BY AGENT TICKS. THE SAME BLOCK APPLIES HERE, FOR CONSISTENCY
WITH OPERATION A: while the sampler cannot run across that band, its only possible answer is
UNKNOWN, and UNKNOWN MAY NEVER AUTHORISE — so the velocity trigger CANNOT AUTHORISE ANYTHING
INSIDE THE BAND. This is NOT resolved, NOT proposed as an edit, and does NOT widen
Operation A's scope; NO CLOSURE IS CLAIMED.

**NAMED OPEN ITEM — THE MAIN-ENGINE / BOOT-PROBE DIVERGENCE (DECLARED, NOT CLOSED).**
`daemon/repositories/factory.py:375-382` (`create_postgres_engine`, the main engine every
repository uses) and `daemon/__main__.py:102` (`_preflight_pg_url`, the boot probe) read the
RESOLVER ONLY and do not honour `POSTGRES_URL` at all ⇒ under a `POSTGRES_URL` the daemon
has TWO connection targets, not one. The tier-1 prod-DSN fence now reads the CHECKPOINTER
path's DSN through the connection parsers (commission prod-fence-libpq-fix, 2026-12-12 — the
fence closes the F2 bypass in `daemon/ensemble_config.py`); that does NOT close the
main-engine/boot-probe seam: their two views still diverge, so NO CLOSURE IS CLAIMED on any
path whose two views still diverge. The seam is declared here, not resolved; closing it
means teaching the factory the URL under the same gate — a behaviour change not taken in
this amendment.

**fixed in the tree = the DECLARATION / contract / default; still live and UNEDITED = the
schedule row and its threshold value (Operation A's surface — OPERATION A REMAINS BLOCKED,
THE BLOCK NEVER LIFTED; the unblock condition is a REAL, NON-DEGRADED measurement), and the
settings default (Operation B's surface).**

**Re-stamp obligation.** Sibling modules in this merge edit token-pinned files; a sibling
edit that removes or rewords a pinned TOKEN must RE-STAMP the register in the same change
(the same obligation the census-gate register carries). The two `def clear_all` anchors
and the `def get_postgres_url` anchor are chosen to survive their
modules' edits; if an extraction changes the anchored text, the pin REDs by design —
re-stamp it, do not loosen it.
