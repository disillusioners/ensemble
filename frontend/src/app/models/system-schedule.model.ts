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
 * The typed refusal code the daemon returns for a write to a system-owned
 * row (HTTP 403). Mirrors the REST mapping in daemon/routers/schedules.py.
 */
export const SYSTEM_SCHEDULE_REFUSAL_CODE = 'SCHEDULE_SYSTEM_OWNED';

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
 * The typed reason rendered on every disabled control of a system row: the
 * OWNER MARKER plus the API REFUSAL CODE the daemon would answer with.
 */
export function systemScheduleReadOnlyReason(schedule: Schedule | null | undefined): string {
  const key = readSystemKey(schedule);
  const keyPart = key ? `, key=${key}` : '';
  return (
    `System-owned schedule — read-only ` +
    `(owner=system${keyPart}, code=${SYSTEM_SCHEDULE_REFUSAL_CODE}).`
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
