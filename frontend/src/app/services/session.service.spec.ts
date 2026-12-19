import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { AUTH_REFRESH_URL } from './auth-refresh.service';
import {
  MIN_REFRESH_DELAY_MS,
  REFRESH_SKEW_MS,
  SESSION_ME_URL,
  SessionService,
  refreshDelayMs,
} from './session.service';
import { authRedirectDispatched, resetAuthRedirectLatch } from './auth-redirect';

/**
 * SessionService proactive-refresh contract: after a successful /me
 * probe a timer is armed at expires_at − 60s (floor 5s), each refresh
 * RE-ARMS from the NEW expires_at, a hidden tab pauses the timer and a
 * visible tab re-evaluates (past due ⇒ refresh now), and exactly ONE
 * visibilitychange listener is installed.
 *
 * Mutant-provable: not re-arming after a refresh leaves the SECOND
 * refresh missing; skipping the hidden-tab pause fires while hidden.
 */

const NOW = Date.parse('2026-12-19T02:00:00.000Z');

function isoIn(ms: number): string {
  return new Date(NOW + ms).toISOString();
}

function sessionUser(expiresAt: string) {
  return { subject: 'user@example.test', scopes: ['read'], auth_method: 'session', expires_at: expiresAt };
}

function setHidden(hidden: boolean): void {
  Object.defineProperty(document, 'hidden', { configurable: true, get: () => hidden });
  document.dispatchEvent(new Event('visibilitychange'));
}

describe('refreshDelayMs', () => {
  it('is expires_at − skew, floored at the minimum', () => {
    expect(refreshDelayMs(isoIn(10 * 60_000), NOW)).toBe(10 * 60_000 - REFRESH_SKEW_MS);
    expect(refreshDelayMs(isoIn(10_000), NOW)).toBe(MIN_REFRESH_DELAY_MS); // past the skew
    expect(refreshDelayMs(isoIn(-60_000), NOW)).toBe(MIN_REFRESH_DELAY_MS); // past due
  });

  it('is null when expires_at is missing or unparseable (no timer)', () => {
    expect(refreshDelayMs(undefined, NOW)).toBeNull();
    expect(refreshDelayMs('', NOW)).toBeNull();
    expect(refreshDelayMs('not-a-date', NOW)).toBeNull();
  });
});

describe('SessionService proactive refresh', () => {
  let service: SessionService;
  let httpTesting: HttpTestingController;
  let addSpy: jest.SpyInstance;
  let removeSpy: jest.SpyInstance;

  beforeEach(() => {
    jest.useFakeTimers();
    jest.setSystemTime(NOW);
    resetAuthRedirectLatch();
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    service = TestBed.inject(SessionService);
    httpTesting = TestBed.inject(HttpTestingController);
    addSpy = jest.spyOn(document, 'addEventListener');
    removeSpy = jest.spyOn(document, 'removeEventListener');
  });

  afterEach(() => {
    service.dispose();
    httpTesting.verify();
    resetAuthRedirectLatch();
    jest.useRealTimers();
    jest.restoreAllMocks();
    Object.defineProperty(document, 'hidden', { configurable: true, get: () => false });
  });

  /** Probe /me successfully with an expiry `expiresInMs` from NOW. */
  async function probed(expiresInMs: number): Promise<void> {
    const init = service.init();
    httpTesting
      .expectOne(SESSION_ME_URL)
      .flush(sessionUser(isoIn(expiresInMs)), { headers: { 'Content-Type': 'application/json' } });
    await init;
  }

  it('arms at expires_at − 60s, refreshes, then RE-ARMS from the NEW expiry', async () => {
    await probed(10 * 60_000); // due in 9 minutes
    httpTesting.expectNone(AUTH_REFRESH_URL);

    jest.advanceTimersByTime(10 * 60_000 - REFRESH_SKEW_MS - 1);
    httpTesting.expectNone(AUTH_REFRESH_URL); // not yet

    jest.advanceTimersByTime(1);
    const firstRefresh = httpTesting.expectOne(AUTH_REFRESH_URL);
    firstRefresh.flush(sessionUser(isoIn(10 * 60_000)), {
      headers: { 'Content-Type': 'application/json' },
    });
    await Promise.resolve();
    expect(service.user()?.expires_at).toBe(isoIn(10 * 60_000));

    // RE-ARMED from the new expiry: the second window fires the SECOND refresh.
    jest.advanceTimersByTime(10 * 60_000 - REFRESH_SKEW_MS);
    httpTesting.expectOne(AUTH_REFRESH_URL).flush(sessionUser(isoIn(10 * 60_000)), {
      headers: { 'Content-Type': 'application/json' },
    });
    await Promise.resolve();
  });

  it('a hidden tab pauses the timer; becoming visible past-due refreshes', async () => {
    await probed(10 * 60_000);

    setHidden(true); // pause FIRST, then let the due time pass while hidden
    jest.advanceTimersByTime(20 * 60_000);
    httpTesting.expectNone(AUTH_REFRESH_URL); // paused while hidden

    setHidden(false); // past due now ⇒ refresh immediately on resume
    httpTesting.expectOne(AUTH_REFRESH_URL).flush(sessionUser(isoIn(10 * 60_000)), {
      headers: { 'Content-Type': 'application/json' },
    });
    await Promise.resolve();
  });

  it('the pause is real: hidden past the due time but NOT past due on return stays quiet', async () => {
    await probed(10 * 60_000); // due in 9 minutes

    setHidden(true);
    jest.advanceTimersByTime(5 * 60_000); // 4 minutes to go, timer would have been due later
    httpTesting.expectNone(AUTH_REFRESH_URL); // the armed timer was cleared by the pause

    setHidden(false); // not past due ⇒ re-arm only, no immediate refresh
    httpTesting.expectNone(AUTH_REFRESH_URL);

    jest.advanceTimersByTime(10 * 60_000 - REFRESH_SKEW_MS - 5 * 60_000);
    httpTesting.expectOne(AUTH_REFRESH_URL).flush(sessionUser(isoIn(10 * 60_000)), {
      headers: { 'Content-Type': 'application/json' },
    });
    await Promise.resolve();
  });

  it('becoming visible NOT past due re-arms without an immediate refresh', async () => {
    await probed(10 * 60_000);

    setHidden(true);
    setHidden(false);
    httpTesting.expectNone(AUTH_REFRESH_URL); // still 9 minutes to go

    jest.advanceTimersByTime(10 * 60_000 - REFRESH_SKEW_MS);
    httpTesting.expectOne(AUTH_REFRESH_URL).flush(sessionUser(isoIn(10 * 60_000)), {
      headers: { 'Content-Type': 'application/json' },
    });
    await Promise.resolve();
  });

  it('installs exactly ONE visibilitychange listener (no duplicates across re-probes)', async () => {
    await probed(10 * 60_000);
    await probed(10 * 60_000); // a second successful probe must not double-listen

    const visibilityAdds = addSpy.mock.calls.filter(([type]) => type === 'visibilitychange');
    expect(visibilityAdds.length).toBe(1);
  });

  it('a 401 on the proactive refresh trips the redirect latch', async () => {
    await probed(10 * 60_000);

    jest.advanceTimersByTime(10 * 60_000 - REFRESH_SKEW_MS);
    httpTesting
      .expectOne(AUTH_REFRESH_URL)
      .flush({ error: 'AUTH_REQUIRED' }, { status: 401, statusText: 'Unauthorized' });
    await Promise.resolve();
    await Promise.resolve();

    // The latch is the observable: jsdom's location.href setter is
    // real (and non-configurable), so the navigation itself is jsdom's
    // "not implemented" note; the one-shot claim is what matters.
    expect(authRedirectDispatched).toBe(true);
  });

  it('a missing expires_at arms NO timer', async () => {
    const init = service.init();
    httpTesting.expectOne(SESSION_ME_URL).flush(
      { subject: 'user@example.test', scopes: [], auth_method: 'session' },
      { headers: { 'Content-Type': 'application/json' } },
    );
    await init;

    jest.advanceTimersByTime(60 * 60_000);
    httpTesting.expectNone(AUTH_REFRESH_URL);
  });
});
