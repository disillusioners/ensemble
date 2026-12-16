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
  | 'commit-ok'
  | 'commit-conflict'
  | 'commit-error'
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

const SAVED_INDICATOR_MS = 2500;
const RETRY_AFTER_FALLBACK_SECONDS = 12;

function messageFor(error: unknown, action: 'load' | 'answer' | 'commit' | 'notify'): string {
  if (error instanceof QaApiError) {
    switch (error.kind) {
      case 'rate_limited':
        return 'Too many requests — please wait a moment and try again.';
      case 'conflict':
        return action === 'notify'
          ? 'The creator was already notified for this answer set.'
          : 'This view changed elsewhere — reload the page to continue.';
      case 'unavailable':
        return action === 'notify'
          ? 'Your commit was saved, but the creator could not be notified. Retry the notify.'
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
 * the commit/notify bar, rate-limit backoff, and the blocking error states.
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

  readonly canCommit = computed<boolean>(
    () => this.fatal() === null && (this.state()?.can_commit ?? false) && !this.blocked(),
  );
  readonly canNotify = computed<boolean>(
    () => this.fatal() === null && (this.state()?.can_commit ?? false) && !this.blocked(),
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

  /** ``POST .../commit`` — persist the answer set as a commit row. */
  async commit(): Promise<void> {
    if (!this.canCommit()) {
      return;
    }
    this.busy.set(true);
    this.inlineError.set(null);
    this.notice.set(null);
    try {
      const ack = await this.api.commit();
      this.state.update((current) =>
        current === null
          ? current
          : {
              ...current,
              commit: {
                state: 'committed',
                committed_at: ack.committed_at,
                answer_set_hash: ack.answer_set_hash,
              },
              answer_set_hash: ack.answer_set_hash,
            },
      );
      this.notice.set({ kind: 'commit-ok', message: 'Answers committed.' });
      void this.refresh();
    } catch (error) {
      this.handleRateLimit(error);
      if (error instanceof QaApiError && error.kind === 'conflict') {
        this.notice.set({ kind: 'commit-conflict', message: messageFor(error, 'commit') });
        void this.refresh();
      } else {
        this.notice.set({ kind: 'commit-error', message: messageFor(error, 'commit') });
      }
    } finally {
      this.busy.set(false);
    }
  }

  /** ``POST .../notify`` — commit + signal the creator (deduped server-side). */
  async notify(): Promise<void> {
    if (!this.canNotify()) {
      return;
    }
    this.busy.set(true);
    this.inlineError.set(null);
    this.notice.set(null);
    try {
      const ack = await this.api.notify();
      if (ack.notified) {
        this.notice.set({
          kind: 'notify-ok',
          message: 'The creator has been notified.',
        });
      } else {
        this.notice.set({
          kind: 'notify-noop',
          message: 'No changes since the last notify — the creator is already up to date.',
        });
      }
      void this.refresh();
    } catch (error) {
      this.handleRateLimit(error);
      if (error instanceof QaApiError) {
        if (error.kind === 'unavailable') {
          this.notice.set({ kind: 'notify-retry', message: messageFor(error, 'notify') });
        } else if (error.kind === 'conflict') {
          this.notice.set({ kind: 'notify-conflict', message: messageFor(error, 'notify') });
          void this.refresh();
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

  private setStateFromError(error: unknown, action: 'load' | 'answer' | 'commit' | 'notify'): void {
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
