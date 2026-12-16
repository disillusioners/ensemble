// System-owned schedule rows — the FE half of the "system schedule row
// class" contract.
//
// WHY THIS EXISTS
// ---------------
// The daemon mints SYSTEM-OWNED schedule rows (``system_owned`` TRUE on the
// source_configs row — the disk-watchdog hourly backstop is the motivating
// row). The Emperor's ruling: such a row is NOT agent-mutable. The daemon's
// SERVICE guard (``scheduling_service.assert_system_owned_writable``)
// refuses every write — pause, stop, cancel, rename, re-message — and the
// REST layer maps that refusal to HTTP 403 with a TYPED code:
//
//     403 {"detail": {"code": "SCHEDULE_SYSTEM_OWNED", "message": "REFUSED — ..."}}
//
// The FE therefore renders these rows READ-ONLY, and it does so DEFENSIVELY:
// ``owner === 'system'`` ⇒ read-only regardless of what else the payload
// says. A row that carries only ``system_owned === true`` is treated the same
// way — the column is server-defaulted FALSE and only a daemon-side write
// path sets it TRUE, so it is a trustworthy secondary signal.
//
// THE HONEST NEXT-RUN
// -------------------
// A condition-driven row fires on a CONDITION, not on a clock: there is no
// next-fire instant to show. The FE never renders a "Next run:" timestamp
// for such a row — it renders the event-driven line instead. A timestamp on
// a conditional row is a promise the daemon never made.
//
// SOURCE OF THE CONTRACT
// ----------------------
// daemon/routers/schedules.py (the ``SystemOwnedScheduleError`` branch →
// 403 + ``{"code": "SCHEDULE_SYSTEM_OWNED", "message": ...}``),
// daemon/services/scheduling_service.py (``assert_system_owned_writable``),
// daemon/services/schedule_condition.py (the frozen metric-only condition
// language), daemon/repositories/source/models.py (the ``system_owned``
// column).

import type { Schedule } from './scheduler.model';

/**
 * The refusal codes the daemon answers a system-owned write with.
 *
 * The daemon's row class (daemon/services/schedule_row_class.py) owns a
 * CLOSED vocabulary: ONE reason code per refused verb family. The FE
 * mirrors it so the pre-flight reason it shows names the code the daemon
 * will answer with.
 *
 * NOTE: the daemon's REFUSAL MESSAGE embeds the code too
 * (``build_refusal_message`` renders ``... is SYSTEM-OWNED (protected)
 * [SYSTEM_SCHEDULE_CANCEL]: ...``), so the code is visible even while a
 * REST route still maps the envelope to the legacy
 * ``SCHEDULE_SYSTEM_OWNED`` alias. Whatever code the daemon answers with
 * is what the FE surfaces (``formatApiRefusal``) — the FE never rewrites
 * it.
 *
 * TWO ATTRIBUTION TRAPS the map alone does not capture:
 *
 *   * ``delete`` (``SYSTEM_SCHEDULE_DELETE``) exists in the daemon's
 *     vocabulary but has NO raise site — the REST DELETE route
 *     (daemon/routers/schedules.py:422) invokes
 *     ``scheduling_service.cancel_schedule`` which guards with
 *     ``operation="cancel"``, so the daemon answers the CANCEL code. A
 *     delete control must therefore use the ``'cancel'`` verb.
 *   * ``run-now`` (``SYSTEM_SCHEDULE_RUN_NOW_FENCE_REFUSED``) is only the
 *     generic ANCHOR of a TAXONOMY — see
 *     ``SYSTEM_SCHEDULE_RUN_NOW_REFUSAL_CODES``; one request answers
 *     exactly ONE member.
 */
export const SYSTEM_SCHEDULE_REFUSAL_CODES = {
  'create-as-system': 'SYSTEM_SCHEDULE_CREATE_AS_SYSTEM',
  update: 'SYSTEM_SCHEDULE_UPDATE',
  'condition-edit': 'SYSTEM_SCHEDULE_CONDITION_EDIT',
  pause: 'SYSTEM_SCHEDULE_PAUSE',
  resume: 'SYSTEM_SCHEDULE_RESUME',
  stop: 'SYSTEM_SCHEDULE_STOP',
  start: 'SYSTEM_SCHEDULE_START',
  cancel: 'SYSTEM_SCHEDULE_CANCEL',
  delete: 'SYSTEM_SCHEDULE_DELETE',
  'enable-disable-toggle': 'SYSTEM_SCHEDULE_ENABLE_DISABLE',
  'config-replace': 'SYSTEM_SCHEDULE_CONFIG_REPLACE',
  'run-now': 'SYSTEM_SCHEDULE_RUN_NOW_FENCE_REFUSED',
} as const satisfies Record<string, string>;

/**
 * The daemon's RUN-NOW refusal TAXONOMY — the FAMILY, not one code.
 *
 * The run-now chokepoint maps each refusal shape onto exactly ONE member
 * (``daemon/services/schedule_row_class.py`` ``run_now_refusal_code``).
 * ``SYSTEM_SCHEDULE_RUN_NOW_FENCE_REFUSED`` is the generic FENCE anchor,
 * but a given request answers one of these codes; the FE never presents
 * the anchor as "the" run-now code. The arriving code + message are
 * surfaced verbatim by ``formatApiRefusal``.
 */
export const SYSTEM_SCHEDULE_RUN_NOW_REFUSAL_CODES = [
  'SYSTEM_SCHEDULE_RUN_NOW_FENCE_REFUSED',
  'SYSTEM_SCHEDULE_RUN_NOW_LANE_IN_FLIGHT',
  'SYSTEM_SCHEDULE_RUN_NOW_LANE_WINDOW',
  'SYSTEM_SCHEDULE_RUN_NOW_BACKOFF',
  'SYSTEM_SCHEDULE_RUN_NOW_NOT_AUTHORISED',
  'SYSTEM_SCHEDULE_RUN_NOW_CONFIG_DEGRADED',
  'SYSTEM_SCHEDULE_RUN_NOW_NOT_PERMITTED',
  'SYSTEM_SCHEDULE_RUN_NOW_UNAVAILABLE',
] as const;

/** The verb families of the daemon's closed refusal vocabulary. */
export type SystemScheduleVerb = keyof typeof SYSTEM_SCHEDULE_REFUSAL_CODES;

/**
 * The LEGACY alias some REST routes still put in the refusal envelope
 * (``{"code": "SCHEDULE_SYSTEM_OWNED"}``) — the pre-row-class mapping.
 * The FE surfaces whatever arrives; this constant names the alias for
 * readers of the code.
 */
export const LEGACY_SYSTEM_SCHEDULE_REFUSAL_CODE = 'SCHEDULE_SYSTEM_OWNED';

/**
 * The condition language's operators, rendered readably. The frozen
 * condition language is metric-only (``type`` must be ``metric``).
 */
const OPERATOR_SYMBOLS: Readonly<Record<string, string>> = {
  lt: '<',
  lte: '≤',
  gt: '>',
  gte: '≥',
  eq: '=',
};

/**
 * TRUE when the row is SYSTEM-owned ⇒ read-only.
 *
 * ``owner === 'system'`` decides it on its own ("regardless of payload
 * details"); ``system_owned === true`` is the secondary signal for a row
 * whose owner marker has not been mapped yet; and the SYSTEM IDENTITY KEY
 * is the third — a row that carries ``config.system_key`` IS a system row
 * (the key is the system's own identity: the daemon's write path refuses
 * a user row carrying one, and the listing masks only ``webhook_secret``
 * out of the config, so the key rides through).
 */
export function isSystemSchedule(schedule: Schedule | null | undefined): boolean {
  if (!schedule) return false;
  return (
    schedule.owner === 'system' ||
    schedule.system_owned === true ||
    readSystemKey(schedule) !== null
  );
}

/**
 * The SYSTEM IDENTITY KEY of a row: the row-class field when the listing
 * carries it, else the stored ``config.system_key``.
 */
export function readSystemKey(schedule: Schedule | null | undefined): string | null {
  if (!schedule) return null;
  const top = schedule.system_key;
  if (typeof top === 'string' && top.trim().length > 0) return top.trim();
  const config = schedule.config as unknown as Record<string, unknown> | undefined;
  const nested = config?.['system_key'];
  if (typeof nested === 'string' && nested.trim().length > 0) return nested.trim();
  return null;
}

/**
 * TRUE when the row fires on a CONDITION (event-driven), not on a clock.
 *
 * A system-owned row is event-driven by class; a user row that carries a
 * fire condition is event-driven too.
 */
export function isEventDrivenSchedule(schedule: Schedule | null | undefined): boolean {
  if (!schedule) return false;
  if (isSystemSchedule(schedule)) return true;
  if (typeof schedule.condition_summary === 'string' && schedule.condition_summary.trim().length > 0) {
    return true;
  }
  return readCondition(schedule) !== null;
}

/**
 * The condition summary of the row.
 *
 * The API's ``condition_summary`` wins; when it is absent the summary is
 * DERIVED from the stored condition block the listing already echoes (the
 * frozen shape: ``type``/``metric``/``op``/``threshold``). Nothing is
 * invented: a row with neither yields ``null``.
 */
export function conditionSummaryFor(schedule: Schedule | null | undefined): string | null {
  if (!schedule) return null;
  const api = schedule.condition_summary;
  if (typeof api === 'string' && api.trim().length > 0) return api.trim();
  return deriveConditionSummary(schedule);
}

/**
 * The event-driven line for a condition-driven row — NEVER a timestamp.
 *
 * Returns ``null`` for a time-driven row (the ordinary "Next run" value
 * applies there).
 */
export function eventDrivenLabel(schedule: Schedule | null | undefined): string | null {
  if (!isEventDrivenSchedule(schedule)) return null;
  const summary = conditionSummaryFor(schedule);
  return summary
    ? `event-driven · fires on ${summary}`
    : 'event-driven · fires on an unreported condition';
}

/**
 * The affordance text a system row's RUN NOW carries (M3).
 *
 * Ruling R1: the REST ``/trigger`` route carries no caller identity, so a
 * system row's RUN NOW over HTTP is a guaranteed
 * ``SYSTEM_SCHEDULE_RUN_NOW_NOT_PERMITTED`` refusal. The UI therefore stops
 * offering an action that can only fail: the control stays VISIBLE but
 * DISABLED, and this text names who can actually run it.
 */
export const RUN_NOW_SYSTEM_AFFORDANCE = 'Run Now is an Ari action — ask Ari';

/**
 * The DOM id of the RUN NOW affordance text of a row.
 *
 * Per-row (the schedule id rides it) because MANY cards render at once on
 * the /schedules grid — a shared id would make ``aria-describedby`` point
 * at the first card's text for every card.
 */
export function runNowAffordanceId(schedule: Schedule | null | undefined): string {
  return `run-now-affordance-${schedule?.id ?? 'unknown'}`;
}

/**
 * The typed reason rendered on a disabled control of a system row: the
 * OWNER MARKER plus the API REFUSAL CODE the daemon answers that verb
 * with.
 *
 * The verb decides the code (a stop refusal is ``SYSTEM_SCHEDULE_STOP``, a
 * cancel refusal ``SYSTEM_SCHEDULE_CANCEL``) — the daemon's row class owns
 * ONE code per verb family. The ONE exception is RUN NOW: its refusal is a
 * TAXONOMY, so the reason names the whole ``SYSTEM_SCHEDULE_RUN_NOW_*``
 * family rather than pretending the anchor is the answer.
 */
export function systemScheduleReadOnlyReason(
  schedule: Schedule | null | undefined,
  verb: SystemScheduleVerb = 'update',
): string {
  const key = readSystemKey(schedule);
  const keyPart = key ? `, key=${key}` : '';
  const codePart =
    verb === 'run-now'
      ? 'code=ONE OF the run-now fence codes (' +
        SYSTEM_SCHEDULE_RUN_NOW_REFUSAL_CODES.join(', ') +
        ')'
      : `code=${SYSTEM_SCHEDULE_REFUSAL_CODES[verb]}`;
  return (
    `System-owned schedule — read-only ` +
    `(owner=system${keyPart}, ${codePart}).`
  );
}

/**
 * The typed refusal rendered when the daemon REFUSES a write: the code and
 * the message, verbatim. Returns ``null`` when the envelope carries neither.
 */
export function formatApiRefusal(err: unknown): string | null {
  const code = extractApiErrorCode(err);
  const message = extractApiErrorMessage(err);
  if (code && message) return `${code}: ${message}`;
  if (code) return code;
  return message;
}

/** The typed code of an API error envelope, or ``null``. */
export function extractApiErrorCode(err: unknown): string | null {
  const code = errorEnvelope(err)['code'];
  return typeof code === 'string' && code.trim().length > 0 ? code.trim() : null;
}

/** The message of an API error envelope, or ``null``. */
export function extractApiErrorMessage(err: unknown): string | null {
  const envelope = errorEnvelope(err);
  const message = envelope['message'];
  if (typeof message === 'string' && message.trim().length > 0) return message.trim();
  const detail = envelope['detail'];
  if (typeof detail === 'string' && detail.trim().length > 0) return detail.trim();
  const fallback = (err as { message?: unknown } | null)?.message;
  if (typeof fallback === 'string' && fallback.trim().length > 0) return fallback.trim();
  return null;
}

/**
 * The error envelope of an HttpErrorResponse.
 *
 * FastAPI wraps a dict ``detail`` as ``{"detail": {"code": ..., "message":
 * ...}}``; a plain-string detail stays ``{"detail": "..."}``. Both shapes
 * are unwrapped to the inner object so one lookup finds the code.
 */
function errorEnvelope(err: unknown): Record<string, unknown> {
  if (!err || typeof err !== 'object') return {};
  const outer = err as Record<string, unknown>;
  const body = outer['error'];
  if (body && typeof body === 'object') {
    const inner = body as Record<string, unknown>;
    const detail = inner['detail'];
    if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
      return detail as Record<string, unknown>;
    }
    return inner;
  }
  const detail = outer['detail'];
  if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
    return detail as Record<string, unknown>;
  }
  return {};
}

/** The stored condition block of a row (the listing echoes it verbatim). */
function readCondition(schedule: Schedule): Record<string, unknown> | null {
  const config = schedule.config as unknown as Record<string, unknown> | undefined;
  const condition = config?.['condition'];
  if (!condition || typeof condition !== 'object' || Array.isArray(condition)) return null;
  return condition as Record<string, unknown>;
}

/** Derive a human summary from the stored condition block. */
function deriveConditionSummary(schedule: Schedule): string | null {
  const condition = readCondition(schedule);
  if (!condition) return null;
  const metric = condition['metric'];
  if (typeof metric !== 'string' || metric.trim().length === 0) return null;
  const name = metric.trim();
  const op = typeof condition['op'] === 'string' ? (condition['op'] as string).trim() : '';
  const rawThreshold = condition['threshold'];
  const threshold = typeof rawThreshold === 'number' ? rawThreshold : null;
  if (threshold === null) return name;
  const symbol = OPERATOR_SYMBOLS[op];
  if (symbol !== undefined) return `${name} ${symbol} ${threshold}`;
  return op ? `${name} ${op} ${threshold}` : `${name} ${threshold}`;
}
