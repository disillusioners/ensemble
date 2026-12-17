import {
  ChangeDetectionStrategy,
  Component,
  computed,
  effect,
  input,
  output,
  signal,
  untracked,
} from '@angular/core';

import {
  QA_MAX_ANSWER_TEXT_CHARS,
  answerValuesEqual,
  isCustomAnswer,
  type AnswerValue,
  type QaQuestion,
} from '../../models/qa.models';

const TEXT_DEBOUNCE_MS = 700;

/**
 * One question: choice inputs (single/multi), a custom-answer control for
 * single/multi, a text area for text questions, a recommended hint, and the
 * "More detail" action that opens the detail dialog.
 *
 * Draft/edit discipline: the card owns the in-progress control values and emits a
 * save only when the draft differs from the last server-confirmed answer. A draft
 * is re-seeded from the server only while it is NOT dirty, so a reconcile never
 * overwrites the visitor's unconfirmed input.
 */
@Component({
  selector: 'qa-question-card',
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './question-card.component.html',
  styleUrl: './question-card.component.scss',
})
export class QuestionCardComponent {
  readonly question = input.required<QaQuestion>();
  readonly disabled = input(false);
  readonly saving = input(false);
  /** S1 — THIS card's answer failed to persist (per-question, never a global flag). */
  readonly hasError = input(false);

  readonly save = output<AnswerValue>();
  readonly detail = output<void>();

  protected readonly customMode = signal(false);
  protected readonly customText = signal('');
  protected readonly singleDraft = signal<string | null>(null);
  protected readonly multiDraft = signal<ReadonlySet<string>>(new Set<string>());
  protected readonly textDraft = signal('');

  protected readonly isText = computed(() => this.question().answer_type === 'text');
  protected readonly isMulti = computed(() => this.question().answer_type === 'multi');
  protected readonly hasOptions = computed(() => this.question().options.length > 0);
  protected readonly customAvailable = computed(() => !this.isText());
  protected readonly optionCount = computed(() => this.question().options.length);
  protected readonly multiEmpty = computed(
    () => this.isMulti() && this.multiDraft().size === 0 && !this.customMode(),
  );
  protected readonly typeLabel = computed(() => {
    switch (this.question().answer_type) {
      case 'multi':
        return 'Select all that apply';
      case 'text':
        return 'Free text';
      default:
        return 'Select one';
    }
  });
  protected readonly groupName = computed(() => `qa-q-${this.question().id}`);
  protected readonly textId = computed(() => `qa-answer-${this.question().id}`);
  protected readonly customId = computed(() => `qa-custom-${this.question().id}`);
  protected readonly customLength = computed(() => this.customText().trim().length);
  // N3 — the daemon rejects > QA_MAX_ANSWER_TEXT_CHARS with a 400; the inputs carry
  // the same bound so a draft can never become a retry loop.
  protected readonly maxChars = QA_MAX_ANSWER_TEXT_CHARS;
  protected readonly textLength = computed(() => this.textDraft().length);
  protected readonly customRawLength = computed(() => this.customText().length);
  protected readonly textOverLimit = computed(() => this.textDraft().length > this.maxChars);
  protected readonly customOverLimit = computed(() => this.customText().length > this.maxChars);

  private dirty = false;
  private debounceTimer: ReturnType<typeof setTimeout> | null = null;

  constructor() {
    // Re-seed the controls from the server answer ONLY when the server value (or the
    // in-flight marker) changes — drafts are read untracked so seeding never
    // re-triggers this effect (an effect that reads what it writes would loop).
    effect(() => {
      const question = this.question();
      const saving = this.saving();
      if (saving) {
        return;
      }
      untracked(() => {
        if (this.dirty) {
          if (answerValuesEqual(question.answer, this.pendingValue())) {
            this.dirty = false;
          }
          return;
        }
        this.seed(question.answer);
      });
    });
  }

  protected isOptionChecked(option: string): boolean {
    if (this.isMulti()) {
      return this.multiDraft().has(option);
    }
    return !this.customMode() && this.singleDraft() === option;
  }

  protected onOptionChange(option: string, event: Event): void {
    const target = event.target as HTMLInputElement | null;
    if (this.isMulti()) {
      const next = new Set(this.multiDraft());
      if (target?.checked === true) {
        next.add(option);
      } else {
        next.delete(option);
      }
      this.multiDraft.set(next);
      this.customMode.set(false);
      this.dirty = true;
      if (next.size > 0) {
        this.emitCurrent();
      }
      return;
    }
    this.singleDraft.set(option);
    this.customMode.set(false);
    this.dirty = true;
    this.emitCurrent();
  }

  protected onTextInput(event: Event): void {
    const target = event.target as HTMLTextAreaElement | null;
    this.textDraft.set(target?.value ?? '');
    this.dirty = true;
    this.scheduleSave();
  }

  protected onCustomInput(event: Event): void {
    const target = event.target as HTMLTextAreaElement | null;
    this.customText.set(target?.value ?? '');
    this.customMode.set(true);
    this.dirty = true;
    this.scheduleSave();
  }

  protected toggleCustom(): void {
    const next = !this.customMode();
    this.customMode.set(next);
    this.dirty = true;
    if (!next) {
      // Back to the listed options: re-emit the option draft if one is selected.
      this.emitCurrent();
    }
  }

  protected flush(): void {
    if (this.debounceTimer !== null) {
      clearTimeout(this.debounceTimer);
      this.debounceTimer = null;
    }
    this.emitCurrent();
  }

  private scheduleSave(): void {
    if (this.debounceTimer !== null) {
      clearTimeout(this.debounceTimer);
    }
    this.debounceTimer = setTimeout(() => {
      this.debounceTimer = null;
      this.emitCurrent();
    }, TEXT_DEBOUNCE_MS);
  }

  private emitCurrent(): void {
    const value = this.pendingValue();
    if (value === null) {
      return;
    }
    if (answerValuesEqual(this.question().answer, value)) {
      // The draft already matches the server-confirmed answer: nothing to POST, but
      // the parent still needs to hear it — a stale per-question SAVE ERROR is
      // resolved precisely because the answer IS persisted (S1). The state service
      // suppresses the network call for an unchanged value.
      this.dirty = false;
    }
    this.save.emit(value);
  }

  /** The draft in wire shape, or null when the draft is not submittable yet. */
  private pendingValue(): AnswerValue | null {
    const question = this.question();
    if (question.answer_type === 'text') {
      const text = this.textDraft().trim();
      if (text === '' || this.textDraft().length > QA_MAX_ANSWER_TEXT_CHARS) {
        return null;
      }
      return this.textDraft();
    }
    if (this.customMode()) {
      const text = this.customText().trim();
      if (text === '' || this.customText().length > QA_MAX_ANSWER_TEXT_CHARS) {
        return null;
      }
      return { mode: 'custom' as const, text: this.customText() };
    }
    if (question.answer_type === 'multi') {
      const values = Array.from(this.multiDraft());
      return values.length === 0 ? null : values;
    }
    return this.singleDraft();
  }

  private seed(answer: AnswerValue | null): void {
    if (isCustomAnswer(answer)) {
      this.customMode.set(true);
      this.customText.set(answer.text);
      this.singleDraft.set(null);
      this.multiDraft.set(new Set());
      this.textDraft.set('');
      return;
    }
    this.customMode.set(false);
    this.customText.set('');
    const type = this.question().answer_type;
    if (type === 'text') {
      this.textDraft.set(typeof answer === 'string' ? answer : '');
      return;
    }
    if (type === 'multi') {
      this.multiDraft.set(new Set(Array.isArray(answer) ? answer : []));
      return;
    }
    this.singleDraft.set(typeof answer === 'string' ? answer : null);
  }
}
