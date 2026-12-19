// qa.models.spec.ts — the detail-key normalization contract (qa-detail-ux).
//
// The daemon's router builds the ``/state`` dict with ``dict.get()`` defaults,
// so the ADDITIVE detail keys (``has_detail`` / ``detail_short`` /
// ``detail_visibility``) may arrive MISSING (older daemon), NULL (absent on the
// wire) or wrong-typed. ``normalizeQuestion`` must never throw and never hand a
// component a blank short box: every bad shape normalizes to false / null /
// null. The raw detail markdown NEVER travels in ``/state`` — there is no key
// for it here by design (D2=K).

import {
  QA_MAX_ANSWER_TEXT_CHARS,
  normalizeQuestion,
  type QaQuestion,
} from './qa.models';

function makeRaw(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    id: 'q-1',
    ordinal: 1,
    text: 'Which area hurts most?',
    answer_type: 'single',
    required: true,
    recommended_option: null,
    options: ['A', 'B'],
    answer: null,
    saved_at: null,
    ...overrides,
  };
}

function normalized(raw: Record<string, unknown>): QaQuestion {
  return normalizeQuestion(raw, 0);
}

describe('normalizeQuestion — detail keys (additive, defensive)', () => {
  it('defaults a question with NO detail keys to false / null / null', () => {
    const question = normalized(makeRaw());
    expect(question.has_detail).toBe(false);
    expect(question.detail_short).toBeNull();
    expect(question.detail_visibility).toBeNull();
  });

  it('normalizes null-valued detail keys to false / null / null', () => {
    const question = normalized(
      makeRaw({ has_detail: null, detail_short: null, detail_visibility: null }),
    );
    expect(question.has_detail).toBe(false);
    expect(question.detail_short).toBeNull();
    expect(question.detail_visibility).toBeNull();
  });

  it('normalizes wrong-typed detail keys to false / null / null (never throw)', () => {
    const question = normalized(
      makeRaw({ has_detail: 'yes', detail_short: 42, detail_visibility: true }),
    );
    expect(question.has_detail).toBe(false);
    expect(question.detail_short).toBeNull();
    expect(question.detail_visibility).toBeNull();
  });

  it('passes valid detail values through unchanged', () => {
    const question = normalized(
      makeRaw({
        has_detail: true,
        detail_short: 'Pick the closest; details below.',
        detail_visibility: 'expanded',
      }),
    );
    expect(question.has_detail).toBe(true);
    expect(question.detail_short).toBe('Pick the closest; details below.');
    expect(question.detail_visibility).toBe('expanded');
  });

  it('accepts detail_visibility "collapsed" and rejects unknown values', () => {
    expect(normalized(makeRaw({ detail_visibility: 'collapsed' })).detail_visibility).toBe(
      'collapsed',
    );
    expect(normalized(makeRaw({ detail_visibility: 'open' })).detail_visibility).toBeNull();
  });

  it('normalizes a blank detail_short to null — never a blank box', () => {
    const question = normalized(makeRaw({ has_detail: true, detail_short: '' }));
    expect(question.has_detail).toBe(true);
    expect(question.detail_short).toBeNull();
  });

  it('normalizes a non-object raw question to the all-default shape', () => {
    const question = normalizeQuestion(null, 0);
    expect(question.has_detail).toBe(false);
    expect(question.detail_short).toBeNull();
    expect(question.detail_visibility).toBeNull();
    expect(question.options).toEqual([]);
  });
});

describe('normalizeQuestion — pre-existing contract pins', () => {
  it('still normalizes the core answer fields (regression pin)', () => {
    const question = normalized(makeRaw({ options: null, saved_at: '2026-12-19T00:00:00Z' }));
    expect(question.id).toBe('q-1');
    expect(question.ordinal).toBe(1);
    expect(question.answer_type).toBe('single');
    expect(question.required).toBe(true);
    expect(question.options).toEqual([]);
    expect(question.saved_at).toBe('2026-12-19T00:00:00Z');
  });

  it('still exports the answer-text cap mirror (regression pin)', () => {
    expect(QA_MAX_ANSWER_TEXT_CHARS).toBe(4000);
  });
});
