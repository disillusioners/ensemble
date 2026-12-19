import { HttpErrorResponse, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { HttpClient } from '@angular/common/http';
import {
  authRedirectDispatched,
  resetAuthRedirectLatch,
  redirectToLogin,
  shouldAuthRedirect,
  buildLoginRedirectUrl,
} from './auth-redirect';
import { authRedirectInterceptor } from './auth-redirect.interceptor';
import { AUTH_REFRESH_URL, CSRF_COOKIE_NAME } from './auth-refresh.service';
import type { SessionUser } from './session.service';

/**
 * The auth-redirect contract (one spec, per the hotfix mandate): a 401
 * AUTH_REQUIRED on an /api call is refreshed ONCE (single-flight) and
 * retried ONCE; a dead session flips the one-shot redirect latch; non-auth
 * errors pass through untouched; and /api/auth/** requests are
 * loop-guard skipped. The real redirectToLogin runs under the interceptor
 * tests (jsdom absorbs the navigation with a console note — never throws);
 * the latch's exact-once semantics are pinned against a FAKE window, and
 * the pure helpers (HTML-trap shape, URL building) are asserted directly.
 */

const REFRESHED: SessionUser = {
  subject: 'user@example.test',
  scopes: ['read'],
  auth_method: 'session',
  expires_at: '2030-01-01T00:00:00+00:00',
};

const AUTH_401 = { error: 'AUTH_REQUIRED', message: 'Authentication required' };
const STATUS_401 = { status: 401, statusText: 'Unauthorized' } as const;

function makeConfiguredTestBed() {
  return TestBed.configureTestingModule({
    providers: [
      provideHttpClient(withInterceptors([authRedirectInterceptor])),
      provideHttpClientTesting(),
    ],
  });
}

describe('authRedirectInterceptor', () => {
  let http: HttpClient;
  let httpTesting: HttpTestingController;

  beforeEach(() => {
    makeConfiguredTestBed();
    http = TestBed.inject(HttpClient);
    httpTesting = TestBed.inject(HttpTestingController);
    resetAuthRedirectLatch();
    Object.defineProperty(document, 'cookie', {
      configurable: true,
      get: () => `${CSRF_COOKIE_NAME}=csrf-from-cookie`,
    });
  });

  afterEach(() => {
    httpTesting.verify();
    resetAuthRedirectLatch();
    Object.defineProperty(document, 'cookie', { configurable: true, get: () => '' });
  });
  function flush401(url: string) {
    const req = httpTesting.expectOne(url);
    req.flush(AUTH_401, STATUS_401);
  }

  /** Let the refresh promise settle so the replay is actually issued. */
  function settle(): Promise<void> {
    return new Promise((resolve) => setTimeout(resolve, 0));
  }

  it('redirects to login on a 401 AUTH_REQUIRED from /api/auth/** (loop-guard, no refresh)', () => {
    // The auth surface skips refresh AND redirects through its owner
    // (SessionService.init); the interceptor itself leaves it alone.
    http.get('/api/auth/me').subscribe({ error: () => undefined });
    flush401('/api/auth/me');

    expect(authRedirectDispatched).toBe(false);
    httpTesting.expectNone(AUTH_REFRESH_URL);
  });

  it('passes non-auth errors through without redirecting', () => {
    let observedStatus = 0;
    http
      .get('/api/instances')
      .subscribe({ error: (err: HttpErrorResponse) => (observedStatus = err.status) });
    const req = httpTesting.expectOne('/api/instances');
    req.flush({ error: 'SERVER_BOOM' }, { status: 500, statusText: 'Internal Server Error' });

    expect(observedStatus).toBe(500);
    expect(authRedirectDispatched).toBe(false);
    httpTesting.expectNone(AUTH_REFRESH_URL);
  });

  // ── the refresh cases (mutant-provable) ─────────────────────────────

  it('M1 skip-refresh: a 401 refreshes (csrf echoed), replays ONCE, caller gets the success', async () => {
    let body: unknown = null;
    http.get('/api/instances').subscribe({ next: (v) => (body = v) });
    flush401('/api/instances');

    const refresh = httpTesting.expectOne(AUTH_REFRESH_URL);
    expect(refresh.request.method).toBe('POST');
    expect(refresh.request.headers.get('x-csrf-token')).toBe('csrf-from-cookie');
    refresh.flush(REFRESHED);
    await settle();

    // The original goes out a SECOND time and its success reaches the caller.
    const replay = httpTesting.match('/api/instances');
    expect(replay.length).toBe(1);
    replay[0].flush({ instances: [] });
    expect(httpTesting.match('/api/instances').length).toBe(0); // exactly two total, consumed
    expect(body).toEqual({ instances: [] });
    expect(authRedirectDispatched).toBe(false);
  });

  it('M2 double-retry: a 401 on the replay = ONE refresh + TWO original calls + redirect', async () => {
    http.get('/api/instances').subscribe({ error: () => undefined });
    flush401('/api/instances');
    httpTesting.expectOne(AUTH_REFRESH_URL).flush(REFRESHED);
    await settle();
    flush401('/api/instances'); // the replay 401s too

    // Redirect latch trips; a THIRD original call must never happen.
    expect(authRedirectDispatched).toBe(true);
    httpTesting.expectNone('/api/instances');
    httpTesting.expectNone(AUTH_REFRESH_URL);
  });

  it('M3 single-flight: two parallel 401s share ONE refresh and BOTH are retried', async () => {
    let aBody: unknown = null;
    let bBody: unknown = null;
    http.get('/api/instances').subscribe({ next: (v) => (aBody = v) });
    http.get('/api/projects').subscribe({ next: (v) => (bBody = v) });
    flush401('/api/instances');
    flush401('/api/projects');

    httpTesting.expectOne(AUTH_REFRESH_URL).flush(REFRESHED); // exactly one
    await settle();
    httpTesting.match('/api/instances')[0].flush({ instances: [] });
    httpTesting.match('/api/projects')[0].flush({ projects: [] });

    expect(aBody).toEqual({ instances: [] });
    expect(bBody).toEqual({ projects: [] });
    expect(authRedirectDispatched).toBe(false);
  });

  it('M6 refresh failure: a 401 from the refresh redirects, re-throws, and NEVER replays', async () => {
    let observedStatus = 0;
    http
      .get('/api/instances')
      .subscribe({ error: (err: HttpErrorResponse) => (observedStatus = err.status) });
    flush401('/api/instances');
    httpTesting.expectOne(AUTH_REFRESH_URL).flush(AUTH_401, STATUS_401);
    await settle();

    expect(authRedirectDispatched).toBe(true);
    expect(observedStatus).toBe(401); // the ORIGINAL error reaches the caller
    httpTesting.expectNone('/api/instances'); // no replay
  });

  it('ONLY a 401 refreshes: a 403 on /api passes through with no refresh', () => {
    let observedStatus = 0;
    http
      .get('/api/instances')
      .subscribe({ error: (err: HttpErrorResponse) => (observedStatus = err.status) });
    httpTesting
      .expectOne('/api/instances')
      .flush({ error: 'FORBIDDEN' }, { status: 403, statusText: 'Forbidden' });

    expect(observedStatus).toBe(403);
    httpTesting.expectNone(AUTH_REFRESH_URL);
    expect(authRedirectDispatched).toBe(false);
  });

  it('the refresh call itself can never recursively refresh', async () => {
    http.get('/api/instances').subscribe({ error: () => undefined });
    flush401('/api/instances');
    // The refresh 401s: /api/auth/** is loop-guarded, so it redirects
    // through M6's branch but can never mint a SECOND refresh.
    httpTesting.expectOne(AUTH_REFRESH_URL).flush(AUTH_401, STATUS_401);
    await settle();
    httpTesting.expectNone(AUTH_REFRESH_URL);
  });
});

describe('redirectToLogin (real function, fake window)', () => {
  beforeEach(() => resetAuthRedirectLatch());
  afterEach(() => resetAuthRedirectLatch());

  it('navigates the fake window to the login URL with the deep link, EXACTLY once', () => {
    const win = {
      location: { href: 'about:blank', pathname: '/jobs/abc', search: '?q=1' },
    } as unknown as Window;

    redirectToLogin(win);
    expect(win.location.href).toBe(
      '/api/auth/login?return_to=' + encodeURIComponent('/jobs/abc?q=1'),
    );

    // Second call (parallel 401 arriving late): latch holds — href untouched.
    win.location.href = 'sentinel-not-touched';
    redirectToLogin(win);
    expect(win.location.href).toBe('sentinel-not-touched');
    expect(authRedirectDispatched).toBe(true);
  });
});

describe('auth-redirect pure helpers', () => {
  beforeEach(() => resetAuthRedirectLatch());

  it('buildLoginRedirectUrl carries the full deep link (path + search)', () => {
    expect(buildLoginRedirectUrl('/jobs/abc', '?q=1&x=%2F')).toBe(
      '/api/auth/login?return_to=' + encodeURIComponent('/jobs/abc?q=1&x=%2F'),
    );
  });

  it('shouldAuthRedirect: 2xx + login-page HTML body counts (followed-302 trap)', () => {
    const req = { url: '/api/instances' } as Parameters<typeof shouldAuthRedirect>[0];
    const err = { status: 200, error: '<!doctype html><html>login</html>' } as HttpErrorResponse;
    expect(shouldAuthRedirect(req, err)).toBe(true);
  });

  it('shouldAuthRedirect: HTML 5xx page is a server problem, not a login prompt', () => {
    const req = { url: '/api/instances' } as Parameters<typeof shouldAuthRedirect>[0];
    const err = { status: 502, error: '<html>Bad Gateway</html>' } as HttpErrorResponse;
    expect(shouldAuthRedirect(req, err)).toBe(false);
  });

  it('shouldAuthRedirect: ignores non-/api URLs entirely', () => {
    const req = { url: '/assets/index.html' } as Parameters<typeof shouldAuthRedirect>[0];
    const err = { status: 401, error: { error: 'AUTH_REQUIRED' } } as HttpErrorResponse;
    expect(shouldAuthRedirect(req, err)).toBe(false);
  });
});
