/** Answer shapes accepted by ``POST .../answer`` (live_view_interactive_service.py:1171-1272). */
export type AnswerType = 'single' | 'multi' | 'text';

/** Custom ("Other") answer for ``single`` / ``multi`` questions — no custom control for ``text``. */
export interface CustomAnswer {
  readonly mode: 'custom';
  readonly text: string;
}

export type AnswerValue = string | readonly string[] | CustomAnswer;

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
}

/** ``POST .../commit`` 200 payload. */
export interface CommitAck {
  readonly committed_at: string;
  readonly answer_set_hash: string;
  readonly answers: ReadonlyArray<{ readonly question_id: string; readonly value: AnswerValue }>;
}

/** ``POST .../notify`` 200 payload (``notified:false`` carries the dedup reason). */
export interface NotifyAck {
  readonly notified: boolean;
  readonly reason?: string | null;
  readonly job_id?: string | null;
  readonly answer_set_hash?: string | null;
  readonly last_notified_hash?: string | null;
  readonly last_notified_at?: string | null;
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
