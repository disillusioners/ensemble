// qa-api.service.spec.ts — the wire contract of the ONE notify request.
//
// The server composes required-gate(409) -> dedup(200) -> cap(429) -> commit ->
// signal inside a single POST /notify, so the client's whole job is: send the
// request with the write token in the HEADER only, and map each refusal to the
// typed kind the shell reacts to. The error body (the server's ``error`` slug +
// the missing ids/ordinals) must survive the mapping intact.
//
// jsdom ships no ``Response`` global, so the fetch stub resolves the minimal
// response shape the service actually consumes (ok / status / headers.get /
// json) instead of a real Response instance.

import { TestBed } from '@angular/core/testing';

import { QA_BOOTSTRAP } from '../qa-bootstrap';
import { QaApiError, QaApiService } from './qa-api.service';

interface FakeResponse {
  readonly ok: boolean;
  readonly status: number;
  readonly headers: { get(name: string): string | null };
  json(): Promise<unknown>;
}

function makeResponse(
  status: number,
  body: unknown,
  headers: Record<string, string> = {},
  raw?: string,
): FakeResponse {
  const headerMap = new Map(Object.entries({ 'content-type': 'application/json', ...headers }));
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: (name: string) => headerMap.get(name.toLowerCase()) ?? null },
    json: () =>
      raw !== undefined
        ? Promise.reject(new SyntaxError('not json'))
        : Promise.resolve(body as unknown),
  };
}

type FetchMock = jest.Mock<Promise<FakeResponse>, [string, RequestInit?]>;

describe('QaApiService', () => {
  let service: QaApiService;
  let fetchMock: FetchMock;

  beforeEach(() => {
    fetchMock = jest.fn<Promise<FakeResponse>, [string, RequestInit?]>();
    globalThis.fetch = fetchMock as unknown as typeof fetch;
    TestBed.configureTestingModule({
      providers: [{ provide: QA_BOOTSTRAP, useValue: { viewId: 'viewqaspatest', token: 'tok-a1b2' } }],
    });
    service = TestBed.inject(QaApiService);
  });

  afterEach(() => {
    jest.restoreAllMocks();
  });

  async function failureOf(promise: Promise<unknown>): Promise<QaApiError> {
    try {
      await promise;
    } catch (error) {
      if (error instanceof QaApiError) {
        return error;
      }
      throw error;
    }
    throw new Error('expected the request to reject');
  }

  it('maps the typed 409 required_unanswered with code + detail arrays intact', async () => {
    fetchMock.mockResolvedValueOnce(
      makeResponse(409, {
        error: 'required_unanswered',
        missing_question_ids: ['q1'],
        missing_question_ordinals: [1],
      }),
    );
    const error = await failureOf(service.notify());
    expect(error.kind).toBe('required_unanswered');
    expect(error.status).toBe(409);
    expect(error.code).toBe('required_unanswered');
    expect(error.detail?.['missing_question_ids']).toEqual(['q1']);
    expect(error.detail?.['missing_question_ordinals']).toEqual([1]);
  });

  it('maps any OTHER 409 to conflict, carrying the code and body', async () => {
    fetchMock.mockResolvedValueOnce(makeResponse(409, { error: 'view_changed', reason: 'stale' }));
    const error = await failureOf(service.notify());
    expect(error.kind).toBe('conflict');
    expect(error.code).toBe('view_changed');
    expect(error.detail?.['reason']).toBe('stale');
  });

  it('maps 401 with the write-token code', async () => {
    fetchMock.mockResolvedValueOnce(makeResponse(401, { error: 'write_token_invalid' }));
    const error = await failureOf(service.notify());
    expect(error.kind).toBe('unauthorized');
    expect(error.code).toBe('write_token_invalid');
  });

  it('maps 429 to rate_limited with the Retry-After seconds', async () => {
    fetchMock.mockResolvedValueOnce(
      makeResponse(429, { error: 'notify_rate_limited' }, { 'retry-after': '7' }),
    );
    const error = await failureOf(service.notify());
    expect(error.kind).toBe('rate_limited');
    expect(error.retryAfterSeconds).toBe(7);
  });

  it('maps 503 to unavailable and keeps the body detail', async () => {
    fetchMock.mockResolvedValueOnce(makeResponse(503, { error: 'enqueue_failed', reason: 'door unwired' }));
    const error = await failureOf(service.notify());
    expect(error.kind).toBe('unavailable');
    expect(error.detail?.['reason']).toBe('door unwired');
  });

  it('treats a 200 non-JSON body as the interstitial', async () => {
    fetchMock.mockResolvedValueOnce(
      makeResponse(200, null, { 'content-type': 'text/html' }),
    );
    const error = await failureOf(service.notify());
    expect(error.kind).toBe('interstitial');
  });

  it('survives a non-JSON error body (best effort read, kind still mapped)', async () => {
    fetchMock.mockResolvedValueOnce(
      makeResponse(503, null, { 'content-type': 'text/plain' }, 'upstream boom'),
    );
    const error = await failureOf(service.notify());
    expect(error.kind).toBe('unavailable');
    expect(error.code).toBeNull();
    expect(error.detail).toBeNull();
  });

  it('notify() POSTs to .../notify with the token in the header and credentials omit', async () => {
    fetchMock.mockResolvedValueOnce(
      makeResponse(200, { notified: true, answer_set_hash: 'h2', last_notified_hash: 'h2' }),
    );
    const ack = await service.notify();
    expect(ack.notified).toBe(true);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe('/views/public/interactive/viewqaspatest/notify');
    expect(url).not.toContain('tok-a1b2');
    expect(init?.method).toBe('POST');
    expect(init?.credentials).toBe('omit');
    expect((init?.headers as Record<string, string>)['X-View-Write-Token']).toBe('tok-a1b2');
  });

  it('has no commit() path at all', () => {
    expect('commit' in service).toBe(false);
  });
});
