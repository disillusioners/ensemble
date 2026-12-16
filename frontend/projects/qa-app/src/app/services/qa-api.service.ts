import { Injectable, inject } from '@angular/core';

import type {
  AnswerAck,
  AnswerValue,
  CommitAck,
  NotifyAck,
  QaState,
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

  /** Anonymous detail document URL (iframe target inside the detail dialog). */
  detailUrl(ordinal: number): string {
    return `${this.basePath}/detail/${encodeURIComponent(String(ordinal))}`;
  }

  /** Anonymous embed document URL (consumed by the detail document itself). */
  embedUrl(ordinal: number, embedIndex: number): string {
    return `${this.basePath}/embed/${encodeURIComponent(String(ordinal))}/${encodeURIComponent(String(embedIndex))}`;
  }

  state(): Promise<QaState> {
    return this.request<QaState>('GET', '/state', undefined, true);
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
    let response: Response;
    try {
      response = await fetch(this.basePath + path, {
        method,
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
        credentials: 'omit',
        cache: 'no-store',
      });
    } catch {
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
      return (await response.json()) as T;
    } catch {
      throw new QaApiError('invalid_response', response.status);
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
