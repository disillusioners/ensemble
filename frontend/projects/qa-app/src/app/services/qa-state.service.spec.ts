// qa-state.service.spec.ts — the notify disable rule + ONE-action contract.
//
// The rule is the frozen template page's (live_view_qa_render.py updateNotify):
//   disabled = (answer_set_hash !== null && answer_set_hash === last_notified_hash)
//              && !unsavedEdits
// Both hashes come from the SERVER; the client compares strings and ADOPTS
// (never computes). The required gate stays server-side: the button stays
// ENABLED when required questions are missing and the click gets the typed 409.

import { TestBed } from '@angular/core/testing';

import { type AnswerAck, type NotifyAck, type QaQuestion, type QaState } from '../models/qa.models';
import { QaApiError, QaApiService } from './qa-api.service';
import { QaStateService } from './qa-state.service';

function makeQuestion(overrides: Partial<QaQuestion> = {}): QaQuestion {
  return {
    id: 'q1',
    ordinal: 1,
    text: 'Which area hurts most?',
    answer_type: 'single',
    required: true,
    recommended_option: null,
    options: ['A', 'B'],
    answer: null,
    saved_at: null,
    has_detail: false,
    detail_short: null,
    detail_visibility: null,
    ...overrides,
  };
}

function makeState(overrides: Partial<QaState> = {}): QaState {
  return {
    view_id: 'viewqaspatest',
    title: 'Q&A',
    creator_agent_id: null,
    questions: [],
    commit: { state: 'none', committed_at: null, answer_set_hash: null },
    required_total: 0,
    required_answered: 0,
    can_commit: true,
    answer_set_hash: null,
    last_notified_hash: null,
    last_notified_at: null,
    ...overrides,
  };
}

interface FakeApi {
  hasSession: boolean;
  state: jest.Mock<Promise<QaState>, []>;
  answer: jest.Mock<Promise<AnswerAck>, [string, unknown]>;
  notify: jest.Mock<Promise<NotifyAck>, []>;
}

describe('QaStateService', () => {
  let fake: FakeApi;
  let service: QaStateService;

  function boot(state: QaState): void {
    fake = {
      hasSession: true,
      state: jest.fn(() => Promise.resolve(state)),
      answer: jest.fn(),
      notify: jest.fn(),
    };
    TestBed.configureTestingModule({
      providers: [{ provide: QaApiService, useValue: fake }],
    });
    service = TestBed.inject(QaStateService);
    service.state.set(state);
    service.loading.set(false);
  }

  /** Let pending microtasks (the void refresh(), the save's finally) settle. */
  async function flush(): Promise<void> {
    await Promise.resolve();
    await Promise.resolve();
    await Promise.resolve();
  }

  // ── (1) never notified ──────────────────────────────────────────
  it('never-notified view: canNotify true, reason "changes not yet notified"', () => {
    boot(makeState({ answer_set_hash: 'h1', last_notified_hash: null }));
    expect(service.canNotify()).toBe(true);
    expect(service.notifyReason()).toBe('changes_not_yet_notified');
    expect(service.notifyReasonLabel()).toBe('changes not yet notified');
  });

  // ── (2) equal hashes, clean ─────────────────────────────────────
  it('equal hashes and no unsaved edits: disabled, "no changes since last notify"', () => {
    boot(makeState({ answer_set_hash: 'h1', last_notified_hash: 'h1' }));
    expect(service.hashUnchanged()).toBe(true);
    expect(service.canNotify()).toBe(false);
    expect(service.notifyReasonLabel()).toBe('no changes since last notify');
  });

  // ── (3) equal hashes + an in-flight save, then a NEW ack hash ───
  it('equal hashes with an in-flight save: enabled "unsaved changes"; a new ack hash re-enables', async () => {
    boot(
      makeState({
        questions: [makeQuestion()],
        answer_set_hash: 'h1',
        last_notified_hash: 'h1',
      }),
    );
    // The real server would reconcile to the post-save hash; keep that honest so
    // the ack adoption below (not the refresh) is what the assertion proves.
    fake.state.mockResolvedValue(
      makeState({ questions: [makeQuestion()], answer_set_hash: 'h3', last_notified_hash: 'h1' }),
    );
    let resolveSave: (ack: AnswerAck) => void = () => undefined;
    fake.answer.mockReturnValueOnce(
      new Promise<AnswerAck>((resolve) => {
        resolveSave = resolve;
      }),
    );
    const save = service.saveAnswer('q1', 'A');
    expect(service.unsavedEdits()).toBe(true);
    expect(service.canNotify()).toBe(true);
    expect(service.notifyReasonLabel()).toBe('unsaved changes');

    // Assert on the ack adoption BEFORE the reconcile settles.
    resolveSave({
      saved_at: '2026-12-20T00:00:00Z',
      answer_count: 1,
      required_total: 1,
      required_answered: 1,
      can_commit: true,
      answer_set_hash: 'h3',
    });
    await Promise.resolve();
    await Promise.resolve();
    expect(service.answerSetHash()).toBe('h3');
    await save;
    expect(service.canNotify()).toBe(true);
    expect(service.notifyReasonLabel()).toBe('changes not yet notified');
  });

  // ── (4) equal hashes + an errored answer ────────────────────────
  it('equal hashes with an errored answer: enabled "unsaved changes"', async () => {
    boot(
      makeState({
        questions: [makeQuestion()],
        answer_set_hash: 'h1',
        last_notified_hash: 'h1',
      }),
    );
    fake.answer.mockRejectedValueOnce(new QaApiError('bad_request', 400));
    await service.saveAnswer('q1', 'A');
    expect(service.erroredIds().has('q1')).toBe(true);
    expect(service.canNotify()).toBe(true);
    expect(service.notifyReasonLabel()).toBe('unsaved changes');
  });

  // ── (5) required gate stays SERVER-side ─────────────────────────
  it('never-notified + required missing: still ENABLED, "required questions unanswered"', () => {
    boot(
      makeState({
        questions: [makeQuestion()],
        required_total: 2,
        required_answered: 1,
        can_commit: false,
        answer_set_hash: 'h1',
        last_notified_hash: null,
      }),
    );
    expect(service.canNotify()).toBe(true);
    expect(service.notifyReasonLabel()).toBe('required questions unanswered');
  });

  // ── (6) notify success adopts the server hashes ────────────────
  it('notify success adopts both hashes + timestamps, notices ok, commit "committed"', async () => {
    boot(makeState({ answer_set_hash: 'h2', last_notified_hash: null }));
    // The reconcile must not mask the adoption: make refresh() fail.
    fake.state.mockRejectedValue(new Error('reconcile down'));
    fake.notify.mockResolvedValueOnce({
      notified: true,
      committed: true,
      committed_at: '2026-12-20T01:00:00Z',
      answer_set_hash: 'h2',
      last_notified_hash: 'h2',
      notified_at: '2026-12-20T01:00:05Z',
      last_notified_at: '2026-12-20T01:00:05Z',
    });
    await service.notify();
    expect(service.answerSetHash()).toBe('h2');
    expect(service.lastNotifiedHash()).toBe('h2');
    expect(service.lastNotifiedAt()).toBe('2026-12-20T01:00:05Z');
    expect(service.commitState()).toBe('committed');
    expect(service.committedAt()).toBe('2026-12-20T01:00:00Z');
    expect(service.notice()?.kind).toBe('notify-ok');
    expect(service.notice()?.message).toBe('The creator has been notified.');
    expect(service.canNotify()).toBe(false);
  });

  // ── (7) after (6) an answer ack with a new hash re-enables ─────
  it('after a notify, an answer ack carrying a NEW answer_set_hash re-enables', async () => {
    boot(makeState({ questions: [makeQuestion()], answer_set_hash: 'h2', last_notified_hash: null }));
    fake.state.mockRejectedValue(new Error('reconcile down'));
    fake.notify.mockResolvedValueOnce({
      notified: true,
      answer_set_hash: 'h2',
      last_notified_hash: 'h2',
    });
    await service.notify();
    expect(service.canNotify()).toBe(false);

    fake.answer.mockResolvedValueOnce({
      saved_at: '2026-12-20T01:01:00Z',
      answer_count: 1,
      required_total: 1,
      required_answered: 1,
      can_commit: true,
      answer_set_hash: 'h3',
    });
    await service.saveAnswer('q1', 'A');
    await flush();
    expect(service.answerSetHash()).toBe('h3');
    expect(service.lastNotifiedHash()).toBe('h2');
    expect(service.canNotify()).toBe(true);
  });

  // ── (8) the dedup 200 ──────────────────────────────────────────
  it('dedup 200 (notified:false) notices noop, adopts hashes, disables', async () => {
    boot(makeState({ answer_set_hash: 'h1', last_notified_hash: null }));
    fake.notify.mockResolvedValueOnce({
      notified: false,
      reason: 'no_changes_since_last_notify',
      answer_set_hash: 'h2',
      last_notified_hash: 'h2',
      last_notified_at: '2026-12-20T02:00:00Z',
    });
    await service.notify();
    expect(service.notice()?.kind).toBe('notify-noop');
    expect(service.answerSetHash()).toBe('h2');
    expect(service.lastNotifiedHash()).toBe('h2');
    expect(service.canNotify()).toBe(false);
  });

  // ── (9) the typed 409 required gate ────────────────────────────
  it('409 required_unanswered: inline error names the code + missing ids/ordinals, no notice, no commit()', async () => {
    boot(makeState({ answer_set_hash: 'h1', last_notified_hash: null }));
    fake.notify.mockRejectedValueOnce(
      new QaApiError('required_unanswered', 409, null, 'required_unanswered', {
        missing_question_ids: ['q1'],
        missing_question_ordinals: [1],
      }),
    );
    await service.notify();
    const inline = service.inlineError() ?? '';
    expect(inline).toContain('required_unanswered');
    expect(inline).toContain('q1');
    expect(inline).toContain('missing ordinals: 1');
    expect(inline).not.toContain('already notified');
    expect(inline).toContain('nothing was committed and the creator was not notified');
    expect(service.notice()).toBeNull();
    expect(typeof (service as unknown as Record<string, unknown>)['commit']).toBe('undefined');
  });

  // ── (10) 429 ───────────────────────────────────────────────────
  it('429: rate-limited notice, a countdown, and a disabled button', async () => {
    jest.useFakeTimers();
    try {
      boot(makeState({ answer_set_hash: 'h1', last_notified_hash: null }));
      fake.notify.mockRejectedValueOnce(new QaApiError('rate_limited', 429, 5));
      await service.notify();
      expect(service.notice()?.kind).toBe('rate-limited');
      expect(service.retryAfterSeconds()).toBeGreaterThan(0);
      expect(service.canNotify()).toBe(false);
    } finally {
      jest.useRealTimers();
    }
  });

  // ── (11) 503 ───────────────────────────────────────────────────
  it('503: notify-retry notice (the commit may have landed; the signal did not)', async () => {
    boot(makeState({ answer_set_hash: 'h1', last_notified_hash: null }));
    fake.notify.mockRejectedValueOnce(
      new QaApiError('unavailable', 503, null, 'enqueue_failed', { reason: 'door unwired' }),
    );
    await service.notify();
    expect(service.notice()?.kind).toBe('notify-retry');
  });

  // ── (12) busy while in flight ───────────────────────────────────
  it('while the notify promise is pending: busy true and canNotify false', async () => {
    boot(makeState({ answer_set_hash: 'h1', last_notified_hash: null }));
    let resolveNotify: (ack: NotifyAck) => void = () => undefined;
    fake.notify.mockReturnValueOnce(
      new Promise<NotifyAck>((resolve) => {
        resolveNotify = resolve;
      }),
    );
    const pending = service.notify();
    expect(service.busy()).toBe(true);
    expect(service.canNotify()).toBe(false);
    resolveNotify({ notified: true, answer_set_hash: 'h1', last_notified_hash: 'h1' });
    await pending;
    expect(service.busy()).toBe(false);
  });

  // ── (13) offline ───────────────────────────────────────────────
  it('offline blocks the button', () => {
    boot(makeState({ answer_set_hash: 'h1', last_notified_hash: null }));
    service.offline.set(true);
    expect(service.canNotify()).toBe(false);
  });

  // ── (14) disabled ⇒ zero API calls ─────────────────────────────
  it('notify() when !canNotify makes ZERO api calls', async () => {
    boot(makeState({ answer_set_hash: 'h1', last_notified_hash: 'h1' }));
    expect(service.canNotify()).toBe(false);
    await service.notify();
    expect(fake.notify).not.toHaveBeenCalled();
  });

  // ── F1: notify 404 → load() re-check, no fatal swap ─────────────
  it('notify 404: load() re-runs, fatal stays null, a notice is set', async () => {
    boot(makeState({ answer_set_hash: 'h1', last_notified_hash: null }));
    fake.state.mockResolvedValue(makeState({ answer_set_hash: 'h1', last_notified_hash: null }));
    fake.notify.mockRejectedValueOnce(new QaApiError('not_found', 404, null, null, null));
    await service.notify();
    expect(fake.state).toHaveBeenCalled();
    expect(service.fatal()).toBeNull();
    expect(service.notice()?.kind).toBe('notify-conflict');
  });

  it('notify 404 where /state also 404s: fatal becomes not-found', async () => {
    boot(makeState({ answer_set_hash: 'h1', last_notified_hash: null }));
    fake.state.mockRejectedValueOnce(new QaApiError('not_found', 404, null, null, null));
    fake.notify.mockRejectedValueOnce(new QaApiError('not_found', 404, null, null, null));
    await service.notify();
    // load() is fire-and-forget inside notify(); let it settle.
    await Promise.resolve();
    await Promise.resolve();
    await Promise.resolve();
    expect(service.fatal()).toBe('not-found');
  });

  it('notify unauthorized escalates to fatal (unchanged)', async () => {
    boot(makeState({ answer_set_hash: 'h1', last_notified_hash: null }));
    fake.notify.mockRejectedValueOnce(new QaApiError('unauthorized', 401, null, null, null));
    await service.notify();
    expect(service.fatal()).toBe('unauthorized');
  });

  // ── F2: editedIds ───────────────────────────────────────────────
  it('setEdited(true) enables the button with "unsaved changes"', () => {
    boot(makeState({ answer_set_hash: 'h1', last_notified_hash: 'h1' }));
    service.setEdited('q1', true);
    expect(service.canNotify()).toBe(true);
    expect(service.notifyReason()).toBe('unsaved_changes');
  });

  it('setEdited(false) returns to the hash gate', () => {
    boot(makeState({ answer_set_hash: 'h1', last_notified_hash: 'h1' }));
    service.setEdited('q1', true);
    service.setEdited('q1', false);
    expect(service.canNotify()).toBe(false);
    expect(service.notifyReason()).toBe('no_changes_since_last_notify');
  });

  it('a successful load() clears editedIds', async () => {
    boot(makeState({ answer_set_hash: 'h1', last_notified_hash: null }));
    service.setEdited('q1', true);
    expect(service.editedIds().has('q1')).toBe(true);
    fake.state.mockResolvedValue(makeState({ answer_set_hash: 'h1', last_notified_hash: null }));
    await service.load();
    expect(service.editedIds().size).toBe(0);
  });

  // ── F3: 503 committed_at text ────────────────────────────────────
  it('503 with committed_at: notice message says committed + could not be notified', async () => {
    boot(makeState({ answer_set_hash: 'h1', last_notified_hash: null }));
    fake.notify.mockRejectedValueOnce(
      new QaApiError('unavailable', 503, null, 'enqueue_failed', {
        committed_at: '2026-12-20T05:00:00+00:00',
      }),
    );
    await service.notify();
    const msg = service.notice()?.message ?? '';
    expect(msg).toContain('committed');
    expect(msg).toContain('could not be notified');
  });

  it('503 with null detail: neutral message (no committed)', async () => {
    boot(makeState({ answer_set_hash: 'h1', last_notified_hash: null }));
    fake.notify.mockRejectedValueOnce(new QaApiError('unavailable', 503, null, 'enqueue_failed', null));
    await service.notify();
    const msg = service.notice()?.message ?? '';
    expect(msg).not.toContain('committed');
  });
});
