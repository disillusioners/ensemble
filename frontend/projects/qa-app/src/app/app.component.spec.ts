// app.component.spec.ts — the ONE-action footer contract.
//
// The shell renders exactly ONE action button (notify), a always-visible reason
// line, and the inline error region. The state service is faked from REAL
// signals (mirroring question-card.component.spec.ts's TestBed pattern) so the
// template bindings are exercised against the real signal semantics; MatDialog
// and DomSanitizer are injected by AppComponent and come from TestBed.

import { signal, type WritableSignal } from '@angular/core';
import { TestBed } from '@angular/core/testing';

import { AppComponent } from './app.component';
import { QA_BOOTSTRAP } from './qa-bootstrap';
import { QaStateService, type NotifyReason } from './services/qa-state.service';
import { QaApiService } from './services/qa-api.service';

interface FakeState {
  fatal: WritableSignal<string | null>;
  loading: WritableSignal<boolean>;
  notLoaded: WritableSignal<boolean>;
  loadError: WritableSignal<string | null>;
  offline: WritableSignal<boolean>;
  inlineError: WritableSignal<string | null>;
  notice: WritableSignal<{ kind: string; message: string } | null>;
  questions: WritableSignal<readonly unknown[]>;
  canNotify: WritableSignal<boolean>;
  busy: WritableSignal<boolean>;
  notifyReason: WritableSignal<NotifyReason>;
  notifyReasonLabel: WritableSignal<string>;
  retryAfterSeconds: WritableSignal<number>;
  erroredCount: WritableSignal<number>;
  saveState: WritableSignal<string>;
  remainingRequired: WritableSignal<number>;
  requiredTotal: WritableSignal<number>;
  requiredAnswered: WritableSignal<number>;
  lastNotifiedAt: WritableSignal<string | null>;
  inputsDisabled: WritableSignal<boolean>;
  title: WritableSignal<string>;
  progressLabel: WritableSignal<string>;
  dismissNotice: jest.Mock<void, []>;
  isSaving: jest.Mock<boolean, [string]>;
  hasError: jest.Mock<boolean, [string]>;
  load: jest.Mock<Promise<void>, []>;
  notify: jest.Mock<Promise<void>, []>;
  setEdited: jest.Mock<void, [string, boolean]>;
}

function makeFakeState(): FakeState {
  const notifyReason = signal<NotifyReason>('changes_not_yet_notified');
  return {
    fatal: signal<string | null>(null),
    loading: signal(false),
    notLoaded: signal(false),
    loadError: signal<string | null>(null),
    offline: signal(false),
    inlineError: signal<string | null>(null),
    notice: signal<{ kind: string; message: string } | null>(null),
    questions: signal<readonly unknown[]>([]),
    canNotify: signal(true),
    busy: signal(false),
    notifyReason,
    notifyReasonLabel: signal('changes not yet notified'),
    retryAfterSeconds: signal(0),
    erroredCount: signal(0),
    saveState: signal('idle'),
    remainingRequired: signal(0),
    requiredTotal: signal(0),
    requiredAnswered: signal(0),
    lastNotifiedAt: signal<string | null>(null),
    inputsDisabled: signal(false),
    title: signal('Q&A'),
    progressLabel: signal('No required questions'),
    dismissNotice: jest.fn<void, []>(),
    isSaving: jest.fn<boolean, [string]>(() => false),
    hasError: jest.fn<boolean, [string]>(() => false),
    load: jest.fn<Promise<void>, []>(() => Promise.resolve()),
    notify: jest.fn<Promise<void>, []>(() => Promise.resolve()),
    setEdited: jest.fn<void, [string, boolean]>(),
  };
}

describe('AppComponent — ONE action, hash-driven reason line', () => {
  let fake: FakeState;

  beforeEach(async () => {
    fake = makeFakeState();
    await TestBed.configureTestingModule({
      imports: [AppComponent],
      providers: [
        { provide: QA_BOOTSTRAP, useValue: { viewId: 'viewqaspatest', token: 'tok-a1b2' } },
        { provide: QaStateService, useValue: fake },
      ],
    }).compileComponents();
  });

  function create(): ReturnType<typeof TestBed.createComponent<AppComponent>> {
    const fixture = TestBed.createComponent(AppComponent);
    fixture.detectChanges();
    return fixture;
  }

  function query(fixture: ReturnType<typeof create>, testId: string): HTMLElement | null {
    return fixture.nativeElement.querySelector(`[data-testid="${testId}"]`);
  }

  it('renders NO commit button', () => {
    const fixture = create();
    expect(query(fixture, 'commit-btn')).toBeNull();
  });

  it('renders exactly one notify button labelled "Notify the creator"', () => {
    const fixture = create();
    const buttons = fixture.nativeElement.querySelectorAll('[data-testid="notify-btn"]');
    expect(buttons).toHaveLength(1);
    expect((buttons[0] as HTMLElement).textContent?.trim()).toBe('Notify the creator');
  });

  it('the notify button disabled state tracks canNotify', () => {
    const fixture = create();
    const button = query(fixture, 'notify-btn') as HTMLButtonElement;
    expect(button.disabled).toBe(false);

    fake.canNotify.set(false);
    fixture.detectChanges();
    expect(button.disabled).toBe(true);

    fake.canNotify.set(true);
    fixture.detectChanges();
    expect(button.disabled).toBe(false);
  });

  it('clicking the enabled button calls notify exactly once', () => {
    const fixture = create();
    (query(fixture, 'notify-btn') as HTMLButtonElement).click();
    fixture.detectChanges();
    expect(fake.notify).toHaveBeenCalledTimes(1);
  });

  it('a disabled button never calls notify', () => {
    const fixture = create();
    fake.canNotify.set(false);
    fixture.detectChanges();
    (query(fixture, 'notify-btn') as HTMLButtonElement).click();
    expect(fake.notify).not.toHaveBeenCalled();
  });

  it('while busy: text is "Working…" and aria-busy is "true"', () => {
    const fixture = create();
    fake.busy.set(true);
    fixture.detectChanges();
    const button = query(fixture, 'notify-btn') as HTMLButtonElement;
    expect(button.textContent?.trim()).toBe('Working…');
    expect(button.getAttribute('aria-busy')).toBe('true');
  });

  it('the reason line is present, labelled, and announced politely', () => {
    const fixture = create();
    const reason = query(fixture, 'notify-reason');
    expect(reason).not.toBeNull();
    expect(reason?.textContent?.trim()).toBe('changes not yet notified');
    expect(reason?.getAttribute('aria-live')).toBe('polite');
    expect(reason?.id).toBe('notify-reason');
  });

  it('the notify button is described by the reason line', () => {
    const fixture = create();
    expect(query(fixture, 'notify-btn')?.getAttribute('aria-describedby')).toBe('notify-reason');
  });

  it('renders the inline error region with role="alert" when inlineError is set', () => {
    const fixture = create();
    fake.inlineError.set(
      'required_unanswered — nothing was committed and the creator was not notified (missing ordinals: 1)',
    );
    fixture.detectChanges();
    const region = query(fixture, 'inline-error');
    expect(region).not.toBeNull();
    expect(region?.getAttribute('role')).toBe('alert');
    expect(region?.textContent).toContain('required_unanswered');
  });
});

describe('AppComponent — editing binding', () => {
  it('calls state.setEdited(questionId, boolean) when a card emits editing', async () => {
    const fake = makeFakeState();
    const question = {
      id: 'q1',
      ordinal: 1,
      text: 'Describe',
      answer_type: 'text',
      required: false,
      recommended_option: null,
      options: [],
      answer: null,
      saved_at: null,
      has_detail: false,
      detail_short: null,
      detail_visibility: null,
    };
    fake.questions.set([question] as unknown as readonly unknown[]);
    await TestBed.configureTestingModule({
      imports: [AppComponent],
      providers: [
        { provide: QA_BOOTSTRAP, useValue: { viewId: 'viewqaspatest', token: 'tok-a1b2' } },
        { provide: QaStateService, useValue: fake },
      ],
    }).compileComponents();
    const fixture = TestBed.createComponent(AppComponent);
    fixture.detectChanges();
    fixture.detectChanges();

    const textarea = fixture.nativeElement.querySelector('textarea') as HTMLTextAreaElement;
    textarea.value = 'hello';
    textarea.dispatchEvent(new Event('input'));
    fixture.detectChanges();

    expect(fake.setEdited).toHaveBeenCalledWith('q1', true);
  });
});

describe('AppComponent — real-service notify busy DOM', () => {
  it('disables the button + aria-busy + Working… while notify is pending, then clears', async () => {
    const question = {
      id: 'q1',
      ordinal: 1,
      text: 'Describe',
      answer_type: 'text',
      required: false,
      recommended_option: null,
      options: [],
      answer: null,
      saved_at: null,
      has_detail: false,
      detail_short: null,
      detail_visibility: null,
    };
    const snapshot = {
      view_id: 'viewqaspatest',
      title: 'Q&A',
      creator_agent_id: null,
      questions: [question],
      commit: { state: 'none', committed_at: null, answer_set_hash: null },
      required_total: 0,
      required_answered: 0,
      can_commit: true,
      answer_set_hash: 'h0',
      last_notified_hash: null,
      last_notified_at: null,
    };

    let resolveNotify!: (ack: unknown) => void;
    const notifyPromise = new Promise((resolve) => {
      resolveNotify = resolve;
    });
    const fakeApi = {
      hasSession: true,
      state: jest.fn(() => Promise.resolve(snapshot)),
      answer: jest.fn(),
      notify: jest.fn(() => notifyPromise),
    };

    await TestBed.configureTestingModule({
      imports: [AppComponent],
      providers: [
        { provide: QA_BOOTSTRAP, useValue: { viewId: 'viewqaspatest', token: 'tok-a1b2' } },
        { provide: QaApiService, useValue: fakeApi },
      ],
    }).compileComponents();
    const fixture = TestBed.createComponent(AppComponent);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();

    const button = () => fixture.nativeElement.querySelector('[data-testid="notify-btn"]') as HTMLButtonElement;
    expect(button().disabled).toBe(false);

    button().click();
    fixture.detectChanges();
    await Promise.resolve();
    fixture.detectChanges();

    expect(button().disabled).toBe(true);
    expect(button().getAttribute('aria-busy')).toBe('true');
    expect(button().textContent?.trim()).toBe('Working…');

    resolveNotify({
      notified: true,
      committed: true,
      committed_at: '2026-12-20T05:00:00+00:00',
      answer_set_hash: 'h1',
      last_notified_hash: 'h1',
      notified_at: '2026-12-20T05:00:01+00:00',
    });
    await fixture.whenStable();
    fixture.detectChanges();

    expect(button().disabled).toBe(true);
    expect(button().textContent?.trim()).toBe('Notify the creator');
  });
});
