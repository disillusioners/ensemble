import { Injectable, computed, inject, signal } from '@angular/core';

import {
  answerValuesEqual,
  type AnswerValue,
  type QaQuestion,
  type QaState,
} from '../models/qa.models';
import { QaApiError, QaApiService } from './qa-api.service';

/** Transient bar indicator. Per-question failures do NOT live here (see erroredIds). */
export type SaveState = 'idle' | 'saving' | 'saved';

/** Blocking, whole-page states (the shell renders an error panel instead of the form). */
export type FatalKind = 'missing-bootstrap' | 'unauthorized' | 'interstitial' | 'not-found';

export type NoticeKind =
  | 'notify-ok'
  | 'notify-noop'
  | 'notify-retry'
  | 'notify-conflict'
  | 'answer-error'
  | 'rate-limited';

export interface QaNotice {
  readonly kind: NoticeKind;
  readonly message: string;
}

/**
 * Why the notify button is (or is not) blocked, in the frozen template page's
 * exact vocabulary (daemon/services/live_view_qa_render.py ``updateNotify``).
 * The rule decides ONLY the disabled state — the required gate stays
 * SERVER-side: the click hits ``/notify`` and gets the typed 409.
 */
export type NotifyReason =
  | 'no_changes_since_last_notify'
  | 'unsaved_changes'
  | 'required_questions_unanswered'
  | 'changes_not_yet_notified';

/** Visible reason line strings — verbatim from the template page. */
export const NOTIFY_REASON_LABELS: Readonly<Record<NotifyReason, string>> = {
  no_changes_since_last_notify: 'no changes since last notify',
  unsaved_changes: 'unsaved changes',
  required_questions_unanswered: 'required questions unanswered',
  changes_not_yet_notified: 'changes not yet notified',
};

const SAVED_INDICATOR_MS = 2500;
const RETRY_AFTER_FALLBACK_SECONDS = 12;

/** Ordinal/id arrays from a 409 body, defensively (non-arrays ⇒ empty). */
function detailList(detail: Readonly<Record<string, unknown>> | null, key: string): readonly unknown[] {
  const value = detail?.[key];
  return Array.isArray(value) ? value : [];
}

/**
 * The 409 required-gate message: names the server's code and the missing
 * ordinals/ids, and states the two things that did NOT happen. The gate is
 * server-side, so this is the only place the viewer learns what is missing.
 */
export function requiredUnansweredMessage(error: QaApiError): string {
  const ordinals = detailList(error.detail, 'missing_question_ordinals');
  const ids = detailList(error.detail, 'missing_question_ids');
  const parts: string[] = [];
  if (ordinals.length > 0) {
    parts.push(`missing ordinals: ${ordinals.join(', ')}`);
  }
  if (ids.length > 0) {
    parts.push(`missing ids: ${ids.join(', ')}`);
  }
  const suffix = parts.length > 0 ? ` (${parts.join('; ')})` : '';
  const code = error.code ?? error.kind;
  return `${code} — nothing was committed and the creator was not notified${suffix}`;
}

function messageFor(error: unknown, action: 'load' | 'answer' | 'notify'): string {
  if (error instanceof QaApiError) {
    switch (error.kind) {
      case 'rate_limited':
        return 'Too many requests — please wait a moment and try again.';
      case 'conflict':
        // A 409 here is NEVER the notify dedup (that is a 200): the view
        // changed under the viewer, so the honest instruction is a reload.
        return action === 'notify'
          ? 'This view changed elsewhere while you were notifying — reload the page to continue.'
          : 'This view changed elsewhere — reload the page to continue.';
      case 'required_unanswered':
        return requiredUnansweredMessage(error);
      case 'unavailable':
        if (action === 'notify') {
          const committedAt = (error.detail as { committed_at?: unknown } | null)?.committed_at;
          if (typeof committedAt === 'string' && committedAt.trim() !== '') {
            return 'Your answers were committed, but the creator could not be notified — retry the notify.';
          }
        }
        return action === 'notify'
          ? 'The creator could not be notified right now. Retry the notify.'
          : 'The service is temporarily unavailable — your unsaved edits remain on this page; do not close it and try again.';
      case 'bad_request':
        return 'That answer was rejected — please review it and try again.';
      case 'not_found':
        return 'This question no longer exists on the view.';
      case 'network':
        return 'Network unreachable — your unsaved edits remain on this page; do not close it while you reconnect.';
      default:
        return 'Something went wrong. Please try again.';
    }
  }
  return 'Something went wrong. Please try again.';
}

/**
 * Signals-based state for the Q&A shell (plan §4.4).
 *
 * Single source of truth for: the ``/state`` snapshot, per-question save state,
 * the ONE notify action (and its hash-based disable reason), rate-limit
 * backoff, and the blocking error states.
 * The write token lives only in ``QaApiService`` — never here.
 */
@Injectable({ providedIn: 'root' })
export class QaStateService {
  private readonly api = inject(QaApiService);

  readonly state = signal<QaState | null>(null);
  readonly loading = signal(true);
  readonly fatal = signal<FatalKind | null>(this.api.hasSession ? null : 'missing-bootstrap');
  readonly saveState = signal<SaveState>('idle');
  readonly savingIds = signal<ReadonlySet<string>>(new Set<string>());
  /**
   * S1 — per-question save failures. A set (not one global flag) so a later save
   * can never clear an earlier card's failure; each id is cleared ONLY when that
   * card saves successfully.
   */
  readonly erroredIds = signal<ReadonlySet<string>>(new Set<string>());
  /** Card-level draft edits (debounce window / dirty flag). Drives "unsaved changes". */
  readonly editedIds = signal<ReadonlySet<string>>(new Set<string>());
  /** Message for the most recent failure (durable state lives in erroredIds / loadError). */
  readonly inlineError = signal<string | null>(null);
  /** S3 — a non-fatal ``/state`` load failure (distinct from "no questions"). */
  readonly loadError = signal<string | null>(null);
  readonly notice = signal<QaNotice | null>(null);
  readonly retryAfterSeconds = signal(0);
  readonly busy = signal(false);
  readonly offline = signal(typeof navigator !== 'undefined' ? !navigator.onLine : false);

  readonly questions = computed<readonly QaQuestion[]>(() => this.state()?.questions ?? []);
  readonly title = computed<string>(() => this.state()?.title ?? 'Q&A');
  readonly requiredAnswered = computed<number>(() => this.state()?.required_answered ?? 0);
  readonly requiredTotal = computed<number>(() => this.state()?.required_total ?? 0);
  readonly commitState = computed<string>(() => this.state()?.commit.state ?? 'none');
  readonly committedAt = computed<string | null>(() => this.state()?.commit.committed_at ?? null);
  readonly lastNotifiedAt = computed<string | null>(() => this.state()?.last_notified_at ?? null);
  // N2: the daemon emits 'none' / 'committed' (never 'open'); anything that is not
  // exactly 'committed' is uncommitted.
  readonly isCommitted = computed<boolean>(() => this.commitState() === 'committed');

  readonly erroredCount = computed<number>(() => this.erroredIds().size);
  readonly hasErroredAnswers = computed<boolean>(() => this.erroredIds().size > 0);
  /** S3: never-loaded (no snapshot yet) vs. a loaded-but-empty view. */
  readonly notLoaded = computed<boolean>(() => this.state() === null);

  readonly remainingRequired = computed<number>(() =>
    Math.max(0, this.requiredTotal() - this.requiredAnswered()),
  );

  readonly progressLabel = computed<string>(() => {
    const total = this.requiredTotal();
    if (total === 0) {
      return 'No required questions';
    }
    return `${this.requiredAnswered()} / ${total} required answered`;
  });

  private readonly rateLimited = computed<boolean>(() => this.retryAfterSeconds() > 0);
  private readonly blocked = computed<boolean>(() => this.busy() || this.rateLimited() || this.offline());

  // ── The notify disable rule (frozen template §8.7, updateNotify) ──
  // Both hashes come from the SERVER (/state top-level fields, /answer acks,
  // /notify responses). The client compares STRINGS and adopts; it never
  // computes a hash.
  readonly answerSetHash = computed<string | null>(() => this.state()?.answer_set_hash ?? null);
  readonly lastNotifiedHash = computed<string | null>(() => this.state()?.last_notified_hash ?? null);
  readonly hashUnchanged = computed<boolean>(() => {
    const current = this.answerSetHash();
    const notified = this.lastNotifiedHash();
    return current !== null && notified !== null && current === notified;
  });
  /**
   * The rule's "unsaved edits" operand: an in-flight or failed auto-save means
   * the server hash does not yet reflect the viewer's content, so the hash
   * equality must not disable the button under them.
   */
  readonly unsavedEdits = computed<boolean>(() => this.savingIds().size > 0 || this.erroredIds().size > 0 || this.editedIds().size > 0);
  readonly notifyDisabledByHash = computed<boolean>(() => this.hashUnchanged() && !this.unsavedEdits());

  /** The template's precedence: disabled-by-hash → unsaved → required → not-yet-notified. */
  readonly notifyReason = computed<NotifyReason>(() => {
    if (this.notifyDisabledByHash()) {
      return 'no_changes_since_last_notify';
    }
    if (this.unsavedEdits()) {
      return 'unsaved_changes';
    }
    if (this.remainingRequired() > 0 || !(this.state()?.can_commit ?? false)) {
      return 'required_questions_unanswered';
    }
    return 'changes_not_yet_notified';
  });
  readonly notifyReasonLabel = computed<string>(() => NOTIFY_REASON_LABELS[this.notifyReason()]);

  // NO can_commit term: "commit answers" is gone, and the required gate is the
  // SERVER's (the click gets the typed 409) — the hash rule decides the rest.
  readonly canNotify = computed<boolean>(
    () => this.fatal() === null && !this.blocked() && !this.notifyDisabledByHash(),
  );
  readonly inputsDisabled = computed<boolean>(() => this.fatal() !== null || this.blocked());

  private savedTimer: ReturnType<typeof setTimeout> | null = null;
  private rateLimitTimer: ReturnType<typeof setInterval> | null = null;

  constructor() {
    if (typeof window !== 'undefined') {
      window.addEventListener('online', () => this.offline.set(false));
      window.addEventListener('offline', () => this.offline.set(true));
    }
  }

  /** Initial ``/state`` load — the bootstrap. */
  async load(): Promise<void> {
    if (this.fatal() === 'missing-bootstrap') {
      this.loading.set(false);
      return;
    }
    this.loading.set(true);
    this.loadError.set(null);
    try {
      const snapshot = await this.api.state();
      this.state.set(snapshot);
      this.fatal.set(null);
      this.loadError.set(null);
      this.editedIds.set(new Set<string>());
    } catch (error) {
      this.handleRateLimit(error);
      if (error instanceof QaApiError) {
        if (error.kind === 'unauthorized') {
          this.fatal.set('unauthorized');
          return;
        }
        if (error.kind === 'interstitial') {
          this.fatal.set('interstitial');
          return;
        }
        if (error.kind === 'not_found') {
          this.fatal.set('not-found');
          return;
        }
      }
      // Non-fatal: the view is NOT loaded (never "no questions"), and Retry is offered.
      this.loadError.set(messageFor(error, 'load'));
    } finally {
      this.loading.set(false);
    }
  }

  /** Silent reconcile after a mutation (keeps the UI honest without a spinner). */
  async refresh(): Promise<void> {
    try {
      const snapshot = await this.api.state();
      this.state.set(snapshot);
    } catch {
      // A failed reconcile is not fatal: the local state already reflects the
      // confirmed write, and the next mutation retries.
    }
  }

  /** Save one answer. No-op when the value already matches the confirmed answer. */
  async saveAnswer(questionId: string, value: AnswerValue): Promise<void> {
    const snapshot = this.state();
    if (snapshot === null) {
      return;
    }
    const question = snapshot.questions.find((item) => item.id === questionId);
    if (question === undefined) {
      return;
    }
    if (answerValuesEqual(question.answer, value)) {
      this.markSaved();
      this.markErrored(questionId, false);
      return;
    }
    this.inlineError.set(null);
    this.markSaving(questionId, true);
    this.saveState.set('saving');
    try {
      const ack = await this.api.answer(questionId, value);
      this.state.update((current) =>
        current === null
          ? current
          : {
              ...current,
              questions: current.questions.map((item) =>
                item.id === questionId ? { ...item, answer: value, saved_at: ack.saved_at } : item,
              ),
              required_total: ack.required_total,
              required_answered: ack.required_answered,
              can_commit: ack.can_commit,
              // Contract E: the refreshed server hash rides every /answer ack
              // (additive) — adopt it, never compute. The refresh() below
              // reconciles the rest; this keeps the notify rule honest even
              // if that reconcile fails.
              answer_set_hash: ack.answer_set_hash ?? current.answer_set_hash,
            },
      );
      this.markSaved();
      // S1: only THIS card's error clears on THIS card's success.
      this.markErrored(questionId, false);
      void this.refresh();
    } catch (error) {
      this.markErrored(questionId, true);
      this.inlineError.set(messageFor(error, 'answer'));
      this.handleRateLimit(error);
      if (error instanceof QaApiError && (error.kind === 'unauthorized' || error.kind === 'interstitial')) {
        this.setStateFromError(error, 'answer');
      }
    } finally {
      this.markSaving(questionId, false);
    }
  }

  /**
   * ``POST .../notify`` — ONE request composes required-gate (409) → dedup
   * (200) → cap (429) → commit → signal server-side. There is deliberately NO
   * client-side commit→notify sequence and no client hash computation.
   */
  async notify(): Promise<void> {
    if (!this.canNotify()) {
      return;
    }
    this.busy.set(true);
    this.inlineError.set(null);
    this.notice.set(null);
    try {
      const ack = await this.api.notify();
      // The server has just written (or re-confirmed) last_notified to the
      // current answer_set_hash: both 200 branches guarantee the equality.
      // Adopt, never compute (the template's adoptServerHashes rule).
      const adopted = ack.answer_set_hash ?? null;
      this.state.update((current) =>
        current === null
          ? current
          : {
              ...current,
              ...(adopted === null ? {} : { answer_set_hash: adopted, last_notified_hash: adopted }),
              last_notified_at: ack.last_notified_at ?? ack.notified_at ?? current.last_notified_at,
              ...(ack.committed_at === undefined || ack.committed_at === null
                ? {}
                : {
                    commit: {
                      state: ack.committed === false ? current.commit.state : 'committed',
                      committed_at: ack.committed_at,
                      answer_set_hash: adopted ?? current.commit.answer_set_hash,
                    },
                  }),
            },
      );
      this.notice.set(
        ack.notified
          ? { kind: 'notify-ok', message: 'The creator has been notified.' }
          : {
              kind: 'notify-noop',
              message: 'No changes since the last notify — the creator is already up to date.',
            },
      );
      void this.refresh();
    } catch (error) {
      this.handleRateLimit(error);
      if (error instanceof QaApiError) {
        if (error.kind === 'required_unanswered') {
          // The SERVER's required gate refused: surface the missing ordinals
          // in the inline error region and nothing else (no notice banner).
          this.inlineError.set(requiredUnansweredMessage(error));
          void this.refresh();
        } else if (error.kind === 'unavailable') {
          this.notice.set({ kind: 'notify-retry', message: messageFor(error, 'notify') });
        } else if (error.kind === 'conflict') {
          this.notice.set({ kind: 'notify-conflict', message: messageFor(error, 'notify') });
          void this.refresh();
        } else if (error.kind === 'not_found') {
          // A notify 404 is ambiguous: the server fails closed to 404 for ANY
          // untyped exception in read_state / the required gate / hash
          // computation on the notify route. A transient fault must NOT render
          // the fatal "view no longer exists" panel or drop the form. Re-check
          // the current state via load(); a genuine deletion re-404s on
          // /state and reaches the fatal 'not-found' panel through load()'s
          // existing path.
          this.notice.set({
            kind: 'notify-conflict',
            message: 'The view was not found (404) — re-checking the current state. If the view was removed, this page will update.',
          });
          void this.load();
        } else if (
          error.kind === 'unauthorized' ||
          error.kind === 'interstitial'
        ) {
          // Session/blocking failures take the same route as saveAnswer's.
          this.setStateFromError(error, 'notify');
        } else if (error.kind === 'rate_limited') {
          // handleRateLimit already set the rate-limited notice + countdown;
          // overwriting it with a conflict banner would hide the retry clock.
        } else {
          this.notice.set({ kind: 'notify-conflict', message: messageFor(error, 'notify') });
        }
      } else {
        this.notice.set({ kind: 'notify-conflict', message: messageFor(error, 'notify') });
      }
    } finally {
      this.busy.set(false);
    }
  }

  isSaving(questionId: string): boolean {
    return this.savingIds().has(questionId);
  }

  /** S1 — drives the per-card "Not saved" chip. */
  hasError(questionId: string): boolean {
    return this.erroredIds().has(questionId);
  }

  setEdited(questionId: string, edited: boolean): void {
    this.editedIds.update((current) => {
      const next = new Set(current);
      if (edited) {
        next.add(questionId);
      } else {
        next.delete(questionId);
      }
      return next;
    });
  }

  private markErrored(questionId: string, errored: boolean): void {
    this.erroredIds.update((current) => {
      const next = new Set(current);
      if (errored) {
        next.add(questionId);
      } else {
        next.delete(questionId);
      }
      return next;
    });
  }

  dismissNotice(): void {
    this.notice.set(null);
  }

  private markSaving(questionId: string, saving: boolean): void {
    this.savingIds.update((current) => {
      const next = new Set(current);
      if (saving) {
        next.add(questionId);
      } else {
        next.delete(questionId);
      }
      return next;
    });
  }

  private markSaved(): void {
    this.saveState.set('saved');
    if (this.savedTimer !== null) {
      clearTimeout(this.savedTimer);
    }
    this.savedTimer = setTimeout(() => {
      this.saveState.set('idle');
      this.savedTimer = null;
    }, SAVED_INDICATOR_MS);
  }

  private setStateFromError(error: unknown, action: 'load' | 'answer' | 'notify'): void {
    this.handleRateLimit(error);
    if (error instanceof QaApiError) {
      if (error.kind === 'unauthorized') {
        this.fatal.set('unauthorized');
        return;
      }
      if (error.kind === 'interstitial') {
        this.fatal.set('interstitial');
        return;
      }
      if (error.kind === 'not_found') {
        this.fatal.set('not-found');
        return;
      }
    }
    this.inlineError.set(messageFor(error, action));
  }

  private handleRateLimit(error: unknown): void {
    if (!(error instanceof QaApiError) || error.kind !== 'rate_limited') {
      return;
    }
    const seconds = error.retryAfterSeconds ?? RETRY_AFTER_FALLBACK_SECONDS;
    this.notice.set({
      kind: 'rate-limited',
      message: `Rate limited — retry in ${seconds}s.`,
    });
    this.startRateLimitCountdown(seconds);
  }

  private startRateLimitCountdown(seconds: number): void {
    this.retryAfterSeconds.set(seconds);
    if (this.rateLimitTimer !== null) {
      clearInterval(this.rateLimitTimer);
    }
    if (seconds <= 0) {
      return;
    }
    this.rateLimitTimer = setInterval(() => {
      const next = this.retryAfterSeconds() - 1;
      if (next <= 0) {
        this.retryAfterSeconds.set(0);
        if (this.rateLimitTimer !== null) {
          clearInterval(this.rateLimitTimer);
          this.rateLimitTimer = null;
        }
        // S3: nothing loaded yet ⇒ the countdown expiring IS the retry signal.
        if (this.state() === null && this.fatal() === null && !this.loading()) {
          void this.load();
        }
        return;
      }
      this.retryAfterSeconds.set(next);
    }, 1000);
  }
}
