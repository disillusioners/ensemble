// question-card.component.spec.ts — the detail-UX rework contract (qa-detail-ux).
//
// Emperor ruling: the rectangle-with-'i' head button is GONE; a detail ROW sits
// under the question and above the options — [expandable text link] [small icon
// button -> popup]. Collapsed shows the short detail as plain text (max 3
// lines, ellipsis); expanded renders the FULL detail inline as the sanitized
// detail document (iframe, dialog's exact security shape) inside a BOUNDED
// block with internal scroll. A publisher-set ``detail_visibility: "expanded"``
// starts already expanded. A question with no detail renders NO row.
//
// The inline iframe must IGNORE the daemon's ``qa-detail-height`` /
// ``qa-detail-close`` postMessages — no listener of any kind (the close
// contract belongs to the dialog, auto-size is explicitly out ruled).

import { readFileSync } from 'fs';
import { join } from 'path';

import { ComponentFixture, TestBed } from '@angular/core/testing';

import { normalizeQuestion, type QaQuestion } from '../../models/qa.models';
import { QA_BOOTSTRAP } from '../../qa-bootstrap';
import { QuestionCardComponent } from './question-card.component';

const cardDir = join(__dirname, '.');
const templateSrc = readFileSync(join(cardDir, 'question-card.component.html'), 'utf-8');
const componentSrc = readFileSync(join(cardDir, 'question-card.component.ts'), 'utf-8');
const stylesSrc = readFileSync(join(cardDir, 'question-card.component.scss'), 'utf-8');
const appComponentSrc = readFileSync(join(cardDir, '../../app.component.ts'), 'utf-8');

/** Wire-shaped question with a detail, run through the real normalizer. */
function makeQuestion(overrides: Record<string, unknown> = {}): QaQuestion {
  return normalizeQuestion(
    {
      id: 'q-3',
      ordinal: 3,
      text: 'Which area hurts most?',
      answer_type: 'single',
      required: true,
      recommended_option: null,
      options: ['Arm', 'Leg'],
      answer: null,
      saved_at: null,
      has_detail: true,
      detail_short: 'Pick the closest area; the full detail is one click away.',
      detail_visibility: 'collapsed',
      ...overrides,
    },
    2,
  );
}

/** Unwrap a DomSanitizer SafeResourceUrl back to the raw URL string. */
function unwrapUrl(value: unknown): string {
  const wrapped = value as { changingThisBreaksApplicationSecurity?: string } | string;
  return typeof wrapped === 'string' ? wrapped : (wrapped.changingThisBreaksApplicationSecurity ?? '');
}

describe('QuestionCardComponent — detail row presence', () => {
  let fixture: ComponentFixture<QuestionCardComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [QuestionCardComponent],
      providers: [{ provide: QA_BOOTSTRAP, useValue: { viewId: 'viewqaspatest', token: 'tok-a1b2' } }],
    }).compileComponents();
    fixture = TestBed.createComponent(QuestionCardComponent);
  });

  function render(question: QaQuestion): void {
    fixture.componentRef.setInput('question', question);
    // Two passes: the publisher-visibility seed effect runs after the inputs
    // are set, so the second pass lets the DOM reflect the seeded state.
    fixture.detectChanges();
    fixture.detectChanges();
  }

  function queryTestId(testId: string): HTMLElement | null {
    return fixture.nativeElement.querySelector(`[data-testid="${testId}"]`);
  }

  it('renders NO detail row for a question without a detail', () => {
    render(makeQuestion({ has_detail: false, detail_short: null, detail_visibility: null }));
    expect(queryTestId('detail-row')).toBeNull();
    expect(queryTestId('detail-toggle')).toBeNull();
    expect(queryTestId('detail-popup-btn')).toBeNull();
    expect(queryTestId('detail-short')).toBeNull();
    expect(queryTestId('detail-inline')).toBeNull();
    expect(queryTestId('detail-inline-iframe')).toBeNull();
  });

  it('renders the row (toggle + popup) for a question WITH a detail', () => {
    render(makeQuestion());
    expect(queryTestId('detail-row')).not.toBeNull();
    expect(queryTestId('detail-toggle')).not.toBeNull();
    expect(queryTestId('detail-popup-btn')).not.toBeNull();
  });

  it('sits the detail row AFTER the head and BEFORE the answer body', () => {
    render(makeQuestion());
    const card = fixture.nativeElement.querySelector('[data-testid="question-card"]');
    const head = card.querySelector('.card-head');
    const row = queryTestId('detail-row');
    const body = card.querySelector('.card-body');
    expect(row).not.toBeNull();
    expect(head.nextElementSibling.contains(row)).toBe(true);
    expect(row.compareDocumentPosition(body) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});

describe('QuestionCardComponent — collapsed state', () => {
  let fixture: ComponentFixture<QuestionCardComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [QuestionCardComponent],
      providers: [{ provide: QA_BOOTSTRAP, useValue: { viewId: 'viewqaspatest', token: 'tok-a1b2' } }],
    }).compileComponents();
    fixture = TestBed.createComponent(QuestionCardComponent);
  });

  function render(question: QaQuestion): void {
    fixture.componentRef.setInput('question', question);
    fixture.detectChanges();
    fixture.detectChanges();
  }

  function queryTestId(testId: string): HTMLElement | null {
    return fixture.nativeElement.querySelector(`[data-testid="${testId}"]`);
  }

  it('starts collapsed: aria-expanded="false", no inline block', () => {
    render(makeQuestion());
    const toggle = queryTestId('detail-toggle');
    expect(toggle?.getAttribute('aria-expanded')).toBe('false');
    expect(queryTestId('detail-inline')).toBeNull();
    expect(queryTestId('detail-inline-iframe')).toBeNull();
  });

  it('shows the short detail as PLAIN TEXT under the row (no child elements)', () => {
    render(makeQuestion());
    const short = queryTestId('detail-short');
    expect(short).not.toBeNull();
    expect(short?.textContent?.trim()).toBe('Pick the closest area; the full detail is one click away.');
    // Plain interpolation only — never innerHTML rendering of detail markdown.
    expect(short?.querySelectorAll('*').length).toBe(0);
  });

  it('renders the row with NO short text when detail_short is null', () => {
    render(makeQuestion({ detail_short: null }));
    expect(queryTestId('detail-row')).not.toBeNull();
    expect(queryTestId('detail-short')).toBeNull();
  });

  it('toggles the copy between expand and collapse readings', () => {
    render(makeQuestion());
    const toggle = queryTestId('detail-toggle');
    const collapsed = toggle?.textContent?.trim();
    expect(collapsed).toContain('detail');
    (toggle as HTMLButtonElement).click();
    fixture.detectChanges();
    const expanded = queryTestId('detail-toggle')?.textContent?.trim();
    expect(expanded).toContain('detail');
    expect(expanded).not.toBe(collapsed);
  });

  it('keeps the popup icon button VISIBLE and intact while collapsed', () => {
    render(makeQuestion());
    const popup = queryTestId('detail-popup-btn');
    expect(popup).not.toBeNull();
    expect(popup?.getAttribute('aria-label')).toContain('question 3');
    expect(popup?.querySelector('svg')).not.toBeNull();
  });
});

describe('QuestionCardComponent — expanded inline block', () => {
  let fixture: ComponentFixture<QuestionCardComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [QuestionCardComponent],
      providers: [{ provide: QA_BOOTSTRAP, useValue: { viewId: 'viewqaspatest', token: 'tok-a1b2' } }],
    }).compileComponents();
    fixture = TestBed.createComponent(QuestionCardComponent);
  });

  function render(question: QaQuestion): void {
    fixture.componentRef.setInput('question', question);
    fixture.detectChanges();
    fixture.detectChanges();
  }

  function queryTestId(testId: string): HTMLElement | null {
    return fixture.nativeElement.querySelector(`[data-testid="${testId}"]`);
  }

  function expand(): void {
    (queryTestId('detail-toggle') as HTMLButtonElement).click();
    fixture.detectChanges();
  }

  it('opens the inline block with the full-detail iframe on toggle', () => {
    render(makeQuestion());
    expand();
    expect(queryTestId('detail-toggle')?.getAttribute('aria-expanded')).toBe('true');
    const wrapper = queryTestId('detail-inline');
    expect(wrapper).not.toBeNull();
    expect(queryTestId('detail-inline-iframe')).not.toBeNull();
    // Expanded replaces the short text — never both.
    expect(queryTestId('detail-short')).toBeNull();
  });

  it('carries the dialog iframe security shape on the inline iframe', () => {
    render(makeQuestion());
    expand();
    const frame = queryTestId('detail-inline-iframe') as HTMLIFrameElement | null;
    expect(frame?.getAttribute('sandbox')).toBe('allow-scripts');
    expect(frame?.getAttribute('referrerpolicy')).toBe('no-referrer');
    expect(frame?.getAttribute('loading')).toBe('lazy');
    expect(frame?.getAttribute('title')).toBe('Detail for question 3');
  });

  it('builds the iframe src from the baked view id + numeric ordinal (embed=inline)', () => {
    render(makeQuestion());
    expand();
    const frame = queryTestId('detail-inline-iframe') as HTMLIFrameElement | null;
    // jsdom may absolutize the src property against the test document base;
    // the load-bearing part is the path derived from the baked id + ordinal.
    expect(unwrapUrl(frame?.src)).toContain(
      '/views/public/interactive/viewqaspatest/detail/3?embed=inline',
    );
  });

  it('collapses back on a second toggle', () => {
    render(makeQuestion());
    expand();
    (queryTestId('detail-toggle') as HTMLButtonElement).click();
    fixture.detectChanges();
    expect(queryTestId('detail-toggle')?.getAttribute('aria-expanded')).toBe('false');
    expect(queryTestId('detail-inline')).toBeNull();
    expect(queryTestId('detail-short')).not.toBeNull();
  });

  it('does NOT re-seed expansion when the question row is replaced after a save', () => {
    render(makeQuestion());
    expand();
    // The state service rebuilds ALL question objects on every refresh; a
    // re-seed would slam a manually expanded block shut mid-answer.
    fixture.componentRef.setInput('question', makeQuestion());
    fixture.detectChanges();
    expect(queryTestId('detail-toggle')?.getAttribute('aria-expanded')).toBe('true');
    expect(queryTestId('detail-inline')).not.toBeNull();
  });
});

describe('QuestionCardComponent — publisher visibility + popup output', () => {
  let fixture: ComponentFixture<QuestionCardComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [QuestionCardComponent],
      providers: [{ provide: QA_BOOTSTRAP, useValue: { viewId: 'viewqaspatest', token: 'tok-a1b2' } }],
    }).compileComponents();
    fixture = TestBed.createComponent(QuestionCardComponent);
  });

  function render(question: QaQuestion): void {
    fixture.componentRef.setInput('question', question);
    fixture.detectChanges();
    fixture.detectChanges();
  }

  function queryTestId(testId: string): HTMLElement | null {
    return fixture.nativeElement.querySelector(`[data-testid="${testId}"]`);
  }

  it('starts ALREADY expanded when the publisher set detail_visibility "expanded"', () => {
    render(makeQuestion({ detail_visibility: 'expanded' }));
    expect(queryTestId('detail-toggle')?.getAttribute('aria-expanded')).toBe('true');
    expect(queryTestId('detail-inline')).not.toBeNull();
    expect(queryTestId('detail-inline-iframe')).not.toBeNull();
    // No short text in the expanded state.
    expect(queryTestId('detail-short')).toBeNull();
  });

  it('starts collapsed for publisher "collapsed" and for a missing key', () => {
    render(makeQuestion({ detail_visibility: 'collapsed' }));
    expect(queryTestId('detail-toggle')?.getAttribute('aria-expanded')).toBe('false');
    render(makeQuestion({ detail_visibility: null }));
    expect(queryTestId('detail-toggle')?.getAttribute('aria-expanded')).toBe('false');
  });

  it('emits the detail output from the popup button (dialog path) and NOT from the toggle', () => {
    render(makeQuestion());
    const emitted: number[] = [];
    fixture.componentInstance.detail.subscribe(() => emitted.push(1));
    (queryTestId('detail-popup-btn') as HTMLButtonElement).click();
    fixture.detectChanges();
    expect(emitted).toHaveLength(1);
    (queryTestId('detail-toggle') as HTMLButtonElement).click();
    fixture.detectChanges();
    // The toggle only flips the inline block — it never opens the dialog.
    expect(emitted).toHaveLength(1);
    expect(queryTestId('detail-inline')).not.toBeNull();
  });
});

// ── F-5 source pins — the fences live in the SOURCE, the DOM specs live above ──

describe('QuestionCardComponent — source pins (ruling fences)', () => {
  it('the old head "detail-btn" rectangle control is GONE from the template', () => {
    expect(templateSrc).not.toContain('detail-btn');
    expect(templateSrc).not.toContain('More detail</span>');
  });

  it('pins every DOM/test-id contract marker', () => {
    for (const marker of [
      'data-testid="detail-row"',
      'data-testid="detail-toggle"',
      'data-testid="detail-popup-btn"',
      'data-testid="detail-short"',
      'data-testid="detail-inline"',
      'data-testid="detail-inline-iframe"',
    ]) {
      expect(templateSrc).toContain(marker);
    }
  });

  it('never renders detail markdown in-app: no innerHTML binding anywhere', () => {
    expect(templateSrc).not.toContain('innerHTML');
  });

  it('the card IGNORES the daemon postMessage contract (no listener at all)', () => {
    // qa-detail-height (inline auto-size) and qa-detail-close (overlay close)
    // belong to the legacy template page and the dialog — never to the card.
    expect(componentSrc).not.toContain('qa-detail-height');
    expect(componentSrc).not.toContain('qa-detail-close');
    expect(componentSrc).not.toContain("addEventListener('message'");
    expect(templateSrc).not.toContain('qa-detail-height');
  });

  it('the inline iframe src is a trusted RESOURCE_URL derived from the baked view id', () => {
    expect(componentSrc).toContain('bypassSecurityTrustResourceUrl');
    expect(componentSrc).toContain('inlineDetailUrl');
  });

  it('pins the bounded-block ruling in the stylesheet', () => {
    // max-height + overflow-y: auto on the wrapper; the 3-line clamp on the
    // collapsed short text; the row wraps on mobile instead of overflowing.
    const inlineBlock = stylesSrc.slice(stylesSrc.indexOf('.detail-inline {'));
    expect(inlineBlock).toContain('max-height:');
    expect(inlineBlock).toContain('overflow-y: auto');
    const shortBlock = stylesSrc.slice(stylesSrc.indexOf('.detail-short {'));
    expect(shortBlock).toContain('-webkit-line-clamp: 3');
    expect(shortBlock).toContain('overflow: hidden');
    const rowBlock = stylesSrc.slice(stylesSrc.indexOf('.detail-row {'));
    expect(rowBlock).toContain('flex-wrap: wrap');
  });

  it('the dialog popup path in AppComponent stays exactly as it is', () => {
    expect(appComponentSrc).toContain('openDetail');
    expect(appComponentSrc).toContain('detailUrl(question.ordinal)');
  });
});

describe('QuestionCardComponent — editing output (draft parity)', () => {
  let fixture: ComponentFixture<QuestionCardComponent>;

  beforeEach(async () => {
    jest.useFakeTimers();
    await TestBed.configureTestingModule({
      imports: [QuestionCardComponent],
      providers: [{ provide: QA_BOOTSTRAP, useValue: { viewId: 'viewqaspatest', token: 'tok-a1b2' } }],
    }).compileComponents();
    fixture = TestBed.createComponent(QuestionCardComponent);
  });

  afterEach(() => {
    jest.useRealTimers();
  });

  function render(question: QaQuestion): void {
    fixture.componentRef.setInput('question', question);
    fixture.detectChanges();
    fixture.detectChanges();
  }

  it('emits editing(true) on a text input before the 700ms debounce fires', () => {
    const q = normalizeQuestion(
      {
        id: 'q-text',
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
      },
      0,
    );
    render(q);
    const editingSpy = jest.fn();
    fixture.componentInstance.editing.subscribe(editingSpy);
    const saveSpy = jest.fn();
    fixture.componentInstance.save.subscribe(saveSpy);

    const textarea = fixture.nativeElement.querySelector('textarea') as HTMLTextAreaElement;
    textarea.value = 'hello';
    textarea.dispatchEvent(new Event('input'));
    fixture.detectChanges();

    expect(editingSpy).toHaveBeenCalledWith(true);
    // before debounce fires, save not yet emitted
    expect(saveSpy).not.toHaveBeenCalled();
    jest.advanceTimersByTime(0);
    expect(editingSpy).toHaveBeenCalledTimes(1);
    jest.advanceTimersByTime(700);
    fixture.detectChanges();
    expect(saveSpy).toHaveBeenCalled();
    // transitions only: no second editing(true)
    expect(editingSpy.mock.calls.filter((c) => c[0] === true)).toHaveLength(1);
  });

  it('emits editing(true) on a single option change', () => {
    const q = normalizeQuestion(
      {
        id: 'q-single',
        ordinal: 1,
        text: 'Pick',
        answer_type: 'single',
        required: false,
        recommended_option: null,
        options: ['A', 'B'],
        answer: null,
        saved_at: null,
        has_detail: false,
        detail_short: null,
        detail_visibility: null,
      },
      0,
    );
    render(q);
    const editingSpy = jest.fn();
    fixture.componentInstance.editing.subscribe(editingSpy);

    (fixture.componentInstance as any).onOptionChange('A', { target: { checked: true } } as unknown as Event);
    fixture.detectChanges();

    expect(editingSpy).toHaveBeenCalledWith(true);
  });

  it('multi: unchecking the LAST option emits editing(true) and no save', () => {
    const q = normalizeQuestion(
      {
        id: 'q-multi',
        ordinal: 1,
        text: 'Pick all',
        answer_type: 'multi',
        required: false,
        recommended_option: null,
        options: ['A', 'B'],
        answer: ['A'],
        saved_at: null,
        has_detail: false,
        detail_short: null,
        detail_visibility: null,
      },
      0,
    );
    render(q);
    const editingSpy = jest.fn();
    fixture.componentInstance.editing.subscribe(editingSpy);
    const saveSpy = jest.fn();
    fixture.componentInstance.save.subscribe(saveSpy);

    (fixture.componentInstance as any).onOptionChange('A', { target: { checked: false } } as unknown as Event);
    fixture.detectChanges();

    expect(editingSpy).toHaveBeenCalledWith(true);
    expect(saveSpy).not.toHaveBeenCalled();
  });

  it('emits editing(false) when the parent answer catches up to the draft', () => {
    const q = normalizeQuestion(
      {
        id: 'q-text2',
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
      },
      0,
    );
    render(q);
    const editingSpy = jest.fn();
    fixture.componentInstance.editing.subscribe(editingSpy);

    // dirty the draft
    const textarea = fixture.nativeElement.querySelector('textarea') as HTMLTextAreaElement;
    textarea.value = 'hello';
    textarea.dispatchEvent(new Event('input'));
    fixture.detectChanges();
    expect(editingSpy).toHaveBeenCalledWith(true);

    // parent updates answer to match the draft
    const q2 = normalizeQuestion(
      {
        id: 'q-text2',
        ordinal: 1,
        text: 'Describe',
        answer_type: 'text',
        required: false,
        recommended_option: null,
        options: [],
        answer: 'hello',
        saved_at: null,
        has_detail: false,
        detail_short: null,
        detail_visibility: null,
      },
      0,
    );
    fixture.componentRef.setInput('question', q2);
    fixture.detectChanges();
    fixture.detectChanges();

    expect(editingSpy).toHaveBeenCalledWith(false);
  });

  it('an unchanged card emits no editing on render', () => {
    const q = normalizeQuestion(
      {
        id: 'q-unchanged',
        ordinal: 1,
        text: 'Describe',
        answer_type: 'text',
        required: false,
        recommended_option: null,
        options: [],
        answer: 'hi',
        saved_at: null,
        has_detail: false,
        detail_short: null,
        detail_visibility: null,
      },
      0,
    );
    const editingSpy = jest.fn();
    fixture.componentInstance.editing.subscribe(editingSpy);
    render(q);
    expect(editingSpy).not.toHaveBeenCalled();
  });
});


describe('QuestionCardComponent — hydration of saved answers (qa-shell-hydration)', () => {
  let fixture: ComponentFixture<QuestionCardComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [QuestionCardComponent],
      providers: [{ provide: QA_BOOTSTRAP, useValue: { viewId: 'viewqaspatest', token: 'tok-a1b2' } }],
    }).compileComponents();
    fixture = TestBed.createComponent(QuestionCardComponent);
  });

  function render(question: QaQuestion): void {
    fixture.componentRef.setInput('question', question);
    fixture.detectChanges();
  }

  function querySelector(sel: string): any {
    return fixture.nativeElement.querySelector(sel);
  }

  it('single: saved answer renders as a checked radio', () => {
    const q = normalizeQuestion(
      {
        id: 'q-h-single',
        ordinal: 1,
        text: 'Pick one',
        answer_type: 'single',
        required: false,
        recommended_option: null,
        options: ['Arm', 'Leg'],
        answer: 'Leg',
        saved_at: '2026-01-01T00:00:00Z',
        has_detail: false,
        detail_short: null,
        detail_visibility: null,
      },
      0,
    );
    render(q);
    const checked = querySelector('input[type="radio"][value="Leg"]') as HTMLInputElement;
    const other = querySelector('input[type="radio"][value="Arm"]') as HTMLInputElement;
    expect(checked.checked).toBe(true);
    expect(other.checked).toBe(false);
  });

  it('multi: saved answers render as checked checkboxes (others unchecked)', () => {
    const q = normalizeQuestion(
      {
        id: 'q-h-multi',
        ordinal: 2,
        text: 'Pick many',
        answer_type: 'multi',
        required: false,
        recommended_option: null,
        options: ['A', 'B', 'C'],
        answer: ['A', 'C'],
        saved_at: '2026-01-01T00:00:00Z',
        has_detail: false,
        detail_short: null,
        detail_visibility: null,
      },
      0,
    );
    render(q);
    const checks = Array.from(fixture.nativeElement.querySelectorAll('input[type="checkbox"]')) as HTMLInputElement[];
    const byValue = Object.fromEntries(checks.map((c) => [c.value, c.checked]));
    expect(byValue['A']).toBe(true);
    expect(byValue['B']).toBe(false);
    expect(byValue['C']).toBe(true);
  });

  it('text: saved answer renders in the textarea', () => {
    const q = normalizeQuestion(
      {
        id: 'q-h-text',
        ordinal: 3,
        text: 'Free text',
        answer_type: 'text',
        required: false,
        recommended_option: null,
        options: [],
        answer: 'saved text',
        saved_at: '2026-01-01T00:00:00Z',
        has_detail: false,
        detail_short: null,
        detail_visibility: null,
      },
      0,
    );
    render(q);
    const ta = querySelector('textarea[data-testid="text-input"]') as HTMLTextAreaElement;
    expect(ta.value).toBe('saved text');
  });

  it('custom: saved custom answer renders in custom mode with its text', () => {
    const q = normalizeQuestion(
      {
        id: 'q-h-custom',
        ordinal: 4,
        text: 'Custom',
        answer_type: 'single',
        required: false,
        recommended_option: null,
        options: ['A', 'B'],
        answer: { mode: 'custom', text: 'my custom' },
        saved_at: '2026-01-01T00:00:00Z',
        has_detail: false,
        detail_short: null,
        detail_visibility: null,
      },
      0,
    );
    render(q);
    const toggle = querySelector('[data-testid="custom-toggle"]') as HTMLButtonElement;
    expect(toggle.textContent).toContain('Use a listed option');
    const ci = querySelector('[data-testid="custom-input"]') as HTMLTextAreaElement;
    expect(ci.value).toBe('my custom');
  });
});


describe('QuestionCardComponent — hydration — synchronous derivation (N5)', () => {
  let fixture: ComponentFixture<QuestionCardComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [QuestionCardComponent],
      providers: [{ provide: QA_BOOTSTRAP, useValue: { viewId: 'viewqaspatest', token: 'tok-a1b2' } }],
    }).compileComponents();
    fixture = TestBed.createComponent(QuestionCardComponent);
  });

  it('single: draft derives synchronously from saved answer before detectChanges', () => {
    const q = normalizeQuestion(
      {
        id: 'q-n5-single',
        ordinal: 1,
        text: 'Pick one',
        answer_type: 'single',
        required: false,
        recommended_option: null,
        options: ['Arm', 'Leg'],
        answer: 'Leg',
        saved_at: '2026-01-01T00:00:00Z',
        has_detail: false,
        detail_short: null,
        detail_visibility: null,
      },
      0,
    );
    fixture.componentRef.setInput('question', q);
    const comp = fixture.componentInstance as any;
    expect(comp.singleDraft()).toBe('Leg');
    expect(comp.customMode()).toBe(false);
    fixture.detectChanges();
    const checked = fixture.nativeElement.querySelector('input[type="radio"][value="Leg"]') as HTMLInputElement;
    expect(checked.checked).toBe(true);
  });

  it('multi: draft derives synchronously from saved answer before detectChanges', () => {
    const q = normalizeQuestion(
      {
        id: 'q-n5-multi',
        ordinal: 2,
        text: 'Pick many',
        answer_type: 'multi',
        required: false,
        recommended_option: null,
        options: ['A', 'B', 'C'],
        answer: ['A', 'C'],
        saved_at: '2026-01-01T00:00:00Z',
        has_detail: false,
        detail_short: null,
        detail_visibility: null,
      },
      0,
    );
    fixture.componentRef.setInput('question', q);
    const comp = fixture.componentInstance as any;
    expect(Array.from(comp.multiDraft()).sort()).toEqual(['A', 'C']);
    fixture.detectChanges();
    const checks = Array.from(fixture.nativeElement.querySelectorAll('input[type="checkbox"]')) as HTMLInputElement[];
    const byValue = Object.fromEntries(checks.map((c) => [c.value, c.checked]));
    expect(byValue['A']).toBe(true);
    expect(byValue['B']).toBe(false);
    expect(byValue['C']).toBe(true);
  });

  it('text: draft derives synchronously from saved answer before detectChanges', () => {
    const q = normalizeQuestion(
      {
        id: 'q-n5-text',
        ordinal: 3,
        text: 'Free text',
        answer_type: 'text',
        required: false,
        recommended_option: null,
        options: [],
        answer: 'saved text',
        saved_at: '2026-01-01T00:00:00Z',
        has_detail: false,
        detail_short: null,
        detail_visibility: null,
      },
      0,
    );
    fixture.componentRef.setInput('question', q);
    const comp = fixture.componentInstance as any;
    expect(comp.textDraft()).toBe('saved text');
    fixture.detectChanges();
    const ta = fixture.nativeElement.querySelector('textarea[data-testid="text-input"]') as HTMLTextAreaElement;
    expect(ta.value).toBe('saved text');
  });

  it('custom: draft derives synchronously from saved answer before detectChanges', () => {
    const q = normalizeQuestion(
      {
        id: 'q-n5-custom',
        ordinal: 4,
        text: 'Custom',
        answer_type: 'single',
        required: false,
        recommended_option: null,
        options: ['A', 'B'],
        answer: { mode: 'custom', text: 'my custom' },
        saved_at: '2026-01-01T00:00:00Z',
        has_detail: false,
        detail_short: null,
        detail_visibility: null,
      },
      0,
    );
    fixture.componentRef.setInput('question', q);
    const comp = fixture.componentInstance as any;
    expect(comp.customMode()).toBe(true);
    expect(comp.customText()).toBe('my custom');
    expect(comp.singleDraft()).toBeNull();
    fixture.detectChanges();
    const toggle = fixture.nativeElement.querySelector('[data-testid="custom-toggle"]') as HTMLButtonElement;
    expect(toggle.textContent).toContain('Use a listed option');
    const ci = fixture.nativeElement.querySelector('[data-testid="custom-input"]') as HTMLTextAreaElement;
    expect(ci.value).toBe('my custom');
  });
});
