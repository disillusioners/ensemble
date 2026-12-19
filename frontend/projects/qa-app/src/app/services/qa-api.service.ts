import { Injectable, inject } from '@angular/core';

import {
  normalizeQaState,
  type AnswerAck,
  type AnswerValue,
  type CommitAck,
  type NotifyAck,
  type QaState,
} from '../models/qa.models';
import { QA_BOOTSTRAP } from '../qa-bootstrap';

/** Wire-level failure taxonomy the UI reacts to (plan §4.3 error model). */
export type QaErrorKind =
  | 'unauthorized'
  | 'not_found'
  | 'bad_request'
  | 'conflict'
  | 'rate_limited'
  | 'unavailable'
  | 'interstitial'
  | 'network'
  | 'invalid_response';

export class QaApiError extends Error {
  constructor(
    readonly kind: QaErrorKind,
    readonly status: number,
    readonly retryAfterSeconds: number | null = null,
  ) {
    super(`qa-api ${kind} (${status})`);
    this.name = 'QaApiError';
  }
}

const TOKEN_HEADER = 'X-View-Write-Token';
const API_PREFIX = '/views/public/interactive';
/** Abort deadline (S2): a hung request must never leave the UI disabled forever. */
const REQUEST_TIMEOUT_MS = 15_000;

function parseRetryAfter(value: string | null): number | null {
  if (value === null || value.trim() === '') {
    return null;
  }
  const seconds = Number(value);
  if (Number.isFinite(seconds) && seconds >= 0) {
    return Math.ceil(seconds);
  }
  const date = Date.parse(value);
  if (!Number.isNaN(date)) {
    return Math.max(0, Math.ceil((date - Date.now()) / 1000));
  }
  return null;
}

/**
 * Client for the six interactive endpoints (D2=K — unchanged server surface).
 *
 * Invariants:
 *  - every request is same-origin, ``credentials: 'omit'``, ``cache: 'no-store'``;
 *  - the write token travels ONLY in the ``X-View-Write-Token`` header — never in
 *    a URL, never in storage, never in a log line;
 *  - an HTML 200 is the grant-absence interstitial, not state.
 */
@Injectable({ providedIn: 'root' })
export class QaApiService {
  private readonly bootstrap = inject(QA_BOOTSTRAP);

  private readonly basePath: string =
    this.bootstrap === null ? '' : `${API_PREFIX}/${encodeURIComponent(this.bootstrap.viewId)}`;

  get hasSession(): boolean {
    return this.bootstrap !== null;
  }

  /**
   * Anonymous detail document URL (iframe target inside the detail dialog).
   *
   * ``?embed=overlay`` is REQUIRED (N1, leader ruling Option A): without it the
   * daemon serves the TOP-LEVEL document whose CSP carries
   * ``frame-ancestors 'none'`` — unframable. The overlay variant serves the embed
   * CSP (``_QA_DETAIL_EMBED_CSP_TEMPLATE``, live_view_qa_render.py:1298).
   */
  detailUrl(ordinal: number): string {
    return `${this.basePath}/detail/${encodeURIComponent(String(ordinal))}?embed=overlay`;
  }

  /**
   * Anonymous inline detail document URL — the ``?embed=inline`` sibling of
   * ``detailUrl``, consumed by the question card's INLINE detail block.
   *
   * Same embed CSP family as the overlay variant (``frame-ancestors 'self'`` is
   * checked against the ANCESTOR origin, so the sandboxed (opaque-origin) child
   * frame still loads). The inline document posts ``qa-detail-height`` to the
   * parent; the card must IGNORE it — the ruling is a bounded block with internal
   * scroll, never auto-size.
   */
  inlineDetailUrl(ordinal: number): string {
    return `${this.basePath}/detail/${encodeURIComponent(String(ordinal))}?embed=inline`;
  }

  /** Anonymous embed document URL (consumed by the detail document itself). */
  embedUrl(ordinal: number, embedIndex: number): string {
    return `${this.basePath}/embed/${encodeURIComponent(String(ordinal))}/${encodeURIComponent(String(embedIndex))}`;
  }

  state(): Promise<QaState> {
    // N4: the daemon's router defaults missing JSON keys to None — normalize the
    // payload so ``options`` is always an array and ``recommended_option`` always
    // string|null before it reaches the components.
    return this.request<QaState>('GET', '/state', undefined, true).then(normalizeQaState);
  }

  answer(questionId: string, value: AnswerValue): Promise<AnswerAck> {
    return this.request<AnswerAck>('POST', '/answer', { question_id: questionId, value }, true);
  }

  commit(): Promise<CommitAck> {
    return this.request<CommitAck>('POST', '/commit', undefined, true);
  }

  notify(): Promise<NotifyAck> {
    return this.request<NotifyAck>('POST', '/notify', undefined, true);
  }

  private async request<T>(
    method: 'GET' | 'POST',
    path: string,
    body: unknown,
    auth: boolean,
  ): Promise<T> {
    if (this.bootstrap === null) {
      throw new QaApiError('unauthorized', 401);
    }
    const headers: Record<string, string> = { Accept: 'application/json' };
    if (body !== undefined) {
      headers['Content-Type'] = 'application/json';
    }
    if (auth) {
      headers[TOKEN_HEADER] = this.bootstrap.token;
    }
    const controller = new AbortController();
    const deadline = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
    try {
      let response: Response;
      try {
        response = await fetch(this.basePath + path, {
          method,
          headers,
          body: body === undefined ? undefined : JSON.stringify(body),
          credentials: 'omit',
          cache: 'no-store',
          signal: controller.signal,
        });
      } catch {
        // S2: a deadline abort and a connection failure are the same UI state.
        throw new QaApiError('network', 0);
      }
      if (!response.ok) {
        throw this.mapStatus(response);
      }
      const contentType = (response.headers.get('content-type') ?? '').toLowerCase();
      if (!contentType.includes('application/json')) {
        // 200 + HTML == the passcode interstitial (grant absent), never state.
        throw new QaApiError('interstitial', response.status);
      }
      try {
        // The deadline stays ARMED through the body read: a stall after the
        // response headers aborts the stream instead of pinning the caller forever.
        return (await response.json()) as T;
      } catch (error) {
        if (error instanceof QaApiError) {
          throw error;
        }
        if (controller.signal.aborted) {
          throw new QaApiError('network', 0);
        }
        throw new QaApiError('invalid_response', response.status);
      }
    } finally {
      clearTimeout(deadline);
    }
  }

  private mapStatus(response: Response): QaApiError {
    const status = response.status;
    const retryAfter = parseRetryAfter(response.headers.get('retry-after'));
    switch (status) {
      case 400:
        return new QaApiError('bad_request', status);
      case 401:
        return new QaApiError('unauthorized', status);
      case 404:
        return new QaApiError('not_found', status);
      case 409:
        return new QaApiError('conflict', status);
      case 429:
        return new QaApiError('rate_limited', status, retryAfter);
      case 503:
        return new QaApiError('unavailable', status, retryAfter);
      default:
        return new QaApiError(status >= 500 ? 'unavailable' : 'bad_request', status, retryAfter);
    }
  }
}
