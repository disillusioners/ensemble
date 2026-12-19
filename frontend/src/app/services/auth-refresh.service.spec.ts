import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import {
  AUTH_REFRESH_URL,
  AuthRefreshService,
  CSRF_COOKIE_NAME,
  CSRF_HEADER_NAME,
  readCsrfCookie,
} from './auth-refresh.service';
import type { SessionUser } from './session.service';

/**
 * AuthRefreshService contract: single-flight (N parallel callers → ONE
 * HTTP call), the csrf cookie echoed per call (read at CALL time), the
 * in-flight slot cleared on settle (success AND failure), and any
 * non-2xx rejecting every sharer with the original error.
 *
 * Mutant-provable: dropping the shared-promise guard makes the
 * single-flight case RED (two requests); caching the csrf value at
 * construction makes the second call carry a stale token.
 */

function sessionUser(expiresAt: string): SessionUser {
  return {
    subject: 'user@example.test',
    scopes: ['read'],
    auth_method: 'session',
    expires_at: expiresAt,
  };
}

function setCookie(value: string): void {
  Object.defineProperty(document, 'cookie', {
    configurable: true,
    get: () => `${CSRF_COOKIE_NAME}=${value}; other=1`,
  });
}

describe('AuthRefreshService', () => {
  let service: AuthRefreshService;
  let httpTesting: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    service = TestBed.inject(AuthRefreshService);
    httpTesting = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    httpTesting.verify();
    Object.defineProperty(document, 'cookie', { configurable: true, get: () => '' });
  });

  it('single-flight: two parallel callers share ONE POST /api/auth/refresh', async () => {
    setCookie('csrf-value-1');

    const first = service.refresh();
    const second = service.refresh();
    expect(service.refreshInFlight).toBe(true);

    const req = httpTesting.expectOne(AUTH_REFRESH_URL);
    expect(req.request.method).toBe('POST');
    expect(req.request.headers.get(CSRF_HEADER_NAME)).toBe('csrf-value-1');
    expect(req.request.headers.get('Accept')).toBe('application/json');
    req.flush(sessionUser('2030-01-01T00:00:00+00:00'));

    const [a, b] = await Promise.all([first, second]);
    expect(a.subject).toBe('user@example.test');
    expect(b).toBe(a); // the same settled promise for both
    expect(service.refreshInFlight).toBe(false);
  });

  it('the csrf cookie is read at CALL time (a reissued cookie is picked up)', async () => {
    setCookie('csrf-value-1');
    const first = service.refresh();
    httpTesting.expectOne(AUTH_REFRESH_URL).flush(sessionUser('2030-01-01T00:00:00+00:00'));
    await first;

    // The daemon reissued the cookie with the refreshed session.
    setCookie('csrf-value-2');
    const second = service.refresh();
    const req = httpTesting.expectOne(AUTH_REFRESH_URL);
    expect(req.request.headers.get(CSRF_HEADER_NAME)).toBe('csrf-value-2');
    req.flush(sessionUser('2030-01-01T00:00:00+00:00'));
    await second;
  });

  it('a failed refresh rejects every sharer and clears the slot for the next call', async () => {
    const first = service.refresh();
    const second = service.refresh();
    httpTesting
      .expectOne(AUTH_REFRESH_URL)
      .flush({ error: 'AUTH_REQUIRED' }, { status: 401, statusText: 'Unauthorized' });

    await expect(first).rejects.toMatchObject({ status: 401 });
    await expect(second).rejects.toMatchObject({ status: 401 });
    expect(service.refreshInFlight).toBe(false);

    // The NEXT refresh is a fresh HTTP call, not the settled rejection.
    const third = service.refresh();
    httpTesting.expectOne(AUTH_REFRESH_URL).flush(sessionUser('2030-01-01T00:00:00+00:00'));
    await expect(third).resolves.toMatchObject({ subject: 'user@example.test' });
  });

  it('a network error rejects with the original error', async () => {
    const refresh = service.refresh();
    httpTesting.expectOne(AUTH_REFRESH_URL).error(new ProgressEvent('error'));
    await expect(refresh).rejects.toBeTruthy();
  });
});

describe('readCsrfCookie', () => {
  it('extracts the named cookie, surviving "=" inside values and spacing noise', () => {
    expect(readCsrfCookie(`a=1;  ${CSRF_COOKIE_NAME}=abc==; b=2`)).toBe('abc==');
  });

  it('returns "" when the cookie is absent', () => {
    expect(readCsrfCookie('a=1; b=2')).toBe('');
    expect(readCsrfCookie('')).toBe('');
  });
});
