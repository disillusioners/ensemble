import { HttpErrorResponse, HttpClient } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { timeout } from 'rxjs/operators';
import { redirectToLogin } from './auth-redirect';
import { AuthRefreshService } from './auth-refresh.service';

/** The authenticated principal the daemon answers GET /api/auth/me with
 *  (daemon/routers/auth.py:184-201 — FR-15 context probe). */
export interface SessionUser {
  subject: string;
  scopes: string[];
  auth_method: string;
  expires_at: string;
}

/** The session probe URL (the public-401 contract endpoint). */
export const SESSION_ME_URL = '/api/auth/me';

/** The house door budget (the nest-reports 15s precedent). */
const PROBE_TIMEOUT_MS = 15_000;

/** Refresh this long BEFORE the stated expiry (clock skew + request latency). */
export const REFRESH_SKEW_MS = 60_000;

/** Never schedule a refresh closer than this (an already-past-due expiry
 *  would otherwise become a 0ms hot loop). */
export const MIN_REFRESH_DELAY_MS = 5_000;

/**
 * Milliseconds until the proactive refresh for `expiresAt`, or null when
 * the value is missing/unparseable (no timer then). `now` is injectable
 * for the spec.
 */
export function refreshDelayMs(expiresAt: string | null | undefined, now = Date.now()): number | null {
  if (typeof expiresAt !== 'string' || expiresAt.trim() === '') {
    return null;
  }
  const at = Date.parse(expiresAt);
  if (Number.isNaN(at)) {
    return null;
  }
  return Math.max(at - REFRESH_SKEW_MS - now, MIN_REFRESH_DELAY_MS);
}

/**
 * App-start session bootstrap. Wired via provideAppInitializer in
 * app.config.ts so the probe resolves BEFORE the root component renders:
 * a cold/deep-link unauthenticated visit redirects to login instead of
 * flashing raw 401 error states from every page's own API fan-out.
 *
 * After a successful probe it also owns the PROACTIVE refresh timer:
 * armed at expires_at − 60s, re-armed from each refresh response, and
 * paused while the tab is hidden (visibilitychange) so a background tab
 * is not refreshing all day; on becoming visible again a past-due
 * session refreshes immediately.
 */
@Injectable({ providedIn: 'root' })
export class SessionService {
  private readonly http = inject(HttpClient);
  private readonly authRefresh = inject(AuthRefreshService);

  /** The authenticated principal once the probe succeeds; null otherwise. */
  readonly user = signal<SessionUser | null>(null);

  /** The armed proactive-refresh timer (null = disarmed). */
  private refreshTimer: ReturnType<typeof setTimeout> | null = null;
  /** The one visibilitychange listener (installed at most once). */
  private visibilityListener: (() => void) | null = null;

  /**
   * Probe the session exactly once at app start:
   *
   * * 200 + a SessionUser-shaped body → carried on the `user` signal and
   *   the proactive refresh timer is armed;
   * * 401 → login redirect (covers deep links / cold load). This probe
   *   sits ON the auth surface, so the interceptor's loop-guard skips it
   *   — the redirect is issued HERE, through the same shared latch;
   * * anything else (network down, timeout) → leave the app alone.
   *
   * The explicit JSON Accept is NOT decoration: the auth middleware
   * 302s a wildcard-Accept request to an HTML login page (the
   * nest-reports/MetricsService precedent) — explicit
   * application/json pins the 401-JSON contract instead. A 200 whose
   * body is not SessionUser-shaped (the followed-302 HTML trap) is
   * treated as an auth redirect too — the same conservatism as
   * shouldAuthRedirect.
   */
  async init(): Promise<void> {
    try {
      const user = await firstValueFrom(
        this.http
          .get<SessionUser>(SESSION_ME_URL, {
            headers: { Accept: 'application/json' },
          })
          .pipe(timeout(PROBE_TIMEOUT_MS)),
      );
      if (typeof user?.subject === 'string') {
        this.user.set(user);
        this.armRefreshTimer();
        this.watchVisibility();
      } else {
        // Login page HTML (or any non-contract body) behind a 200.
        redirectToLogin();
      }
    } catch (err) {
      if (err instanceof HttpErrorResponse && err.status === 401) {
        redirectToLogin();
      }
    }
  }

  /** Disarm everything (tests / teardown). */
  dispose(): void {
    this.clearRefreshTimer();
    if (this.visibilityListener !== null && typeof document !== 'undefined') {
      document.removeEventListener('visibilitychange', this.visibilityListener);
    }
    this.visibilityListener = null;
  }

  // ── proactive refresh ────────────────────────────────────────────────

  /** (Re)arm the refresh timer from the CURRENT user's expires_at. */
  private armRefreshTimer(): void {
    this.clearRefreshTimer();
    if (this.isHidden()) {
      // Hidden tab: the visibilitychange handler re-evaluates on return.
      return;
    }
    const delay = refreshDelayMs(this.user()?.expires_at);
    if (delay === null) {
      return;
    }
    this.refreshTimer = setTimeout(() => void this.runRefresh(), delay);
  }

  private clearRefreshTimer(): void {
    if (this.refreshTimer !== null) {
      clearTimeout(this.refreshTimer);
      this.refreshTimer = null;
    }
  }

  /** Fire the shared refresh; on success update + RE-ARM, on failure redirect. */
  private async runRefresh(): Promise<void> {
    this.refreshTimer = null;
    try {
      const user = await this.authRefresh.refresh();
      if (typeof user?.subject === 'string') {
        this.user.set(user);
      }
      this.armRefreshTimer();
    } catch {
      // Refresh failure = session gone: same one-shot latch as every 401.
      redirectToLogin();
    }
  }

  // ── visibility ───────────────────────────────────────────────────────

  private isHidden(): boolean {
    return typeof document !== 'undefined' && document.hidden === true;
  }

  /** Is the current expiry already inside the skew window (refresh now)? */
  private isPastDue(now = Date.now()): boolean {
    const delay = refreshDelayMs(this.user()?.expires_at, now);
    // A floor-clamped delay means the due time has passed; null = no expiry.
    return delay === MIN_REFRESH_DELAY_MS;
  }

  /** Install the ONE visibilitychange listener (idempotent). */
  private watchVisibility(): void {
    if (this.visibilityListener !== null || typeof document === 'undefined') {
      return;
    }
    this.visibilityListener = () => {
      if (this.isHidden()) {
        this.clearRefreshTimer();
      } else if (this.isPastDue()) {
        // Visible again on a past-due session: refresh NOW (the floor
        // only governs timer arming, not this resume path).
        void this.runRefresh();
      } else {
        this.armRefreshTimer();
      }
    };
    document.addEventListener('visibilitychange', this.visibilityListener);
  }
}
