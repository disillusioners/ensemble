/** Answer shapes accepted by ``POST .../answer`` (live_view_interactive_service.py:1171-1272). */
export type AnswerType = 'single' | 'multi' | 'text';

/** Custom ("Other") answer for ``single`` / ``multi`` questions — no custom control for ``text``. */
export interface CustomAnswer {
  readonly mode: 'custom';
  readonly text: string;
}

export type AnswerValue = string | readonly string[] | CustomAnswer;

/**
 * Publisher-set initial visibility for a question's detail block
 * (``GET .../state`` → ``detail_visibility``). ``null`` = key absent
 * or wrong-typed — the collapsed default applies.
 */
export type QaDetailVisibility = 'collapsed' | 'expanded';

export interface QaQuestion {
  readonly id: string;
  readonly ordinal: number;
  readonly text: string;
  readonly answer_type: AnswerType;
  readonly required: boolean;
  readonly recommended_option: string | null;
  readonly options: readonly string[];
  readonly answer: AnswerValue | null;
  readonly saved_at: string | null;
  /** True iff the question carries a non-blank detail (daemon-derived, additive). */
  readonly has_detail: boolean;
  /**
   * Effective SHORT detail text (publisher short text, else a server-derived
   * plain-text excerpt). May be null even when ``has_detail`` — the row then
   * renders without a short line. NEVER the raw markdown: the full detail is
   * only reachable through the detail document (iframe lanes).
   */
  readonly detail_short: string | null;
  /** Publisher-set initial visibility; ``null``/missing ⇒ collapsed default. */
  readonly detail_visibility: QaDetailVisibility | null;
}

export interface QaCommitState {
  readonly state: string;
  readonly committed_at: string | null;
  readonly answer_set_hash: string | null;
}

/** ``GET .../state`` — the SPA bootstrap payload. */
export interface QaState {
  readonly view_id: string;
  readonly title: string;
  readonly creator_agent_id: string | null;
  readonly questions: readonly QaQuestion[];
  readonly commit: QaCommitState;
  readonly required_total: number;
  readonly required_answered: number;
  readonly can_commit: boolean;
  readonly answer_set_hash: string | null;
  readonly last_notified_hash: string | null;
  readonly last_notified_at: string | null;
}

/** ``POST .../answer`` 200 payload. */
export interface AnswerAck {
  readonly saved_at: string;
  readonly answer_count: number;
  readonly required_total: number;
  readonly required_answered: number;
  readonly can_commit: boolean;
  /**
   * The server-side hash of the CURRENT answer set (C7 envelope, additive).
   * The FE never computes a hash: it adopts this into state so the notify
   * disable rule sees the post-save hash without waiting for a refresh.
   */
  readonly answer_set_hash?: string | null;
}

/**
 * ``POST .../notify`` 200 payload. ONE request composes required-gate →
 * dedup → cap → commit → signal server-side; ``notified:false`` is the
 * idempotent short-circuit and carries the dedup reason.
 */
export interface NotifyAck {
  readonly notified: boolean;
  readonly reason?: string | null;
  readonly job_id?: string | null;
  readonly committed?: boolean | null;
  readonly committed_at?: string | null;
  readonly answer_set_hash?: string | null;
  readonly last_notified_hash?: string | null;
  readonly last_notified_at?: string | null;
  readonly notified_at?: string | null;
}

/** Structural equality for the three answer shapes (used for no-op suppression). */
export function answerValuesEqual(a: AnswerValue | null, b: AnswerValue | null): boolean {
  if (a === b) {
    return true;
  }
  if (a === null || b === null) {
    return false;
  }
  if (typeof a === 'string' || typeof b === 'string') {
    return false;
  }
  if (Array.isArray(a) || Array.isArray(b)) {
    if (!Array.isArray(a) || !Array.isArray(b) || a.length !== b.length) {
      return false;
    }
    const left = [...a].sort();
    const right = [...b].sort();
    return left.every((value, index) => value === right[index]);
  }
  const leftCustom = a as CustomAnswer;
  const rightCustom = b as CustomAnswer;
  return leftCustom.mode === rightCustom.mode && leftCustom.text === rightCustom.text;
}

/** Normalize a server answer into the value the controls expect. */
export function isCustomAnswer(value: AnswerValue | null): value is CustomAnswer {
  return (
    typeof value === 'object' &&
    value !== null &&
    !Array.isArray(value) &&
    (value as CustomAnswer).mode === 'custom'
  );
}

/**
 * Per-answer TEXT cap, mirrored from the daemon
 * (``QA_MAX_ANSWER_TEXT_CHARS``, daemon/services/live_view_interactive_service.py:61).
 * Inputs carry ``maxlength`` at this bound so a draft can never become a 400 loop.
 */
export const QA_MAX_ANSWER_TEXT_CHARS = 4000;

/** Conservative view-id shape (O3): anything else cannot be a daemon-minted id. */
export const QA_VIEW_ID_PATTERN = /^[A-Za-z0-9_-]{1,128}$/;

function asString(value: unknown, fallback = ''): string {
  return typeof value === 'string' ? value : fallback;
}

function asOptionalString(value: unknown): string | null {
  return typeof value === 'string' && value !== '' ? value : null;
}

function asNumber(value: unknown, fallback = 0): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : fallback;
}

/**
 * N4 — normalize ONE question from the wire.
 *
 * The daemon's router builds its state dict with ``dict.get()`` defaults, so a
 * missing key arrives as ``null`` (e.g. ``options``). Components must never see a
 * null options list: it would throw on ``.length``.
 */
export function normalizeQuestion(raw: unknown, index: number): QaQuestion {
  const record = (typeof raw === 'object' && raw !== null ? raw : {}) as Record<string, unknown>;
  const rawType = record['answer_type'];
  const answerType: AnswerType = rawType === 'single' || rawType === 'multi' || rawType === 'text' ? rawType : 'text';
  const rawOptions = record['options'];
  const options = Array.isArray(rawOptions) ? rawOptions.filter((item): item is string => typeof item === 'string') : [];
  const answer = record['answer'];
  return {
    id: asString(record['id'], `q-`),
    ordinal: asNumber(record['ordinal'], index + 1),
    text: asString(record['text']),
    answer_type: answerType,
    required: record['required'] === true,
    recommended_option: asOptionalString(record['recommended_option']),
    options,
    answer: answer === undefined || answer === null ? null : (answer as AnswerValue),
    saved_at: asOptionalString(record['saved_at']),
    // Detail keys are ADDITIVE and may be absent on an older daemon: missing or
    // wrong-typed ⇒ false / null / null (never throw, never a blank short box —
    // an empty-string short normalizes to null like any other blank).
    has_detail: record['has_detail'] === true,
    detail_short: asOptionalString(record['detail_short']),
    detail_visibility:
      record['detail_visibility'] === 'collapsed' || record['detail_visibility'] === 'expanded'
        ? record['detail_visibility']
        : null,
  };
}

/** N4 — normalize the whole ``/state`` payload before it reaches any component. */
export function normalizeQaState(raw: QaState | null | undefined): QaState {
  const record = (typeof raw === 'object' && raw !== null ? raw : {}) as unknown as Record<string, unknown>;
  const rawQuestions = record['questions'];
  const questions = Array.isArray(rawQuestions) ? rawQuestions.map((item, index) => normalizeQuestion(item, index)) : [];
  const rawCommit = (typeof record['commit'] === 'object' && record['commit'] !== null ? record['commit'] : {}) as Record<string, unknown>;
  return {
    view_id: asString(record['view_id']),
    title: asString(record['title'], 'Q&A'),
    creator_agent_id: asOptionalString(record['creator_agent_id']),
    questions,
    commit: {
      state: asString(rawCommit['state'], 'none'),
      committed_at: asOptionalString(rawCommit['committed_at']),
      answer_set_hash: asOptionalString(rawCommit['answer_set_hash']),
    },
    required_total: asNumber(record['required_total']),
    required_answered: asNumber(record['required_answered']),
    can_commit: record['can_commit'] === true,
    answer_set_hash: asOptionalString(record['answer_set_hash']),
    last_notified_hash: asOptionalString(record['last_notified_hash']),
    last_notified_at: asOptionalString(record['last_notified_at']),
  };
}
