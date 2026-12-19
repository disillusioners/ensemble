import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import type { SessionUser } from './session.service';

/** The daemon's session reissue endpoint (POST; CSRF-guarded). */
export const AUTH_REFRESH_URL = '/api/auth/refresh';

/** The readable double-submit cookie the refresh must echo
 *  (daemon/auth/cookie.py: CSRF_COOKIE_NAME = 'ensemble_csrf'). */
export const CSRF_COOKIE_NAME = 'ensemble_csrf';

/** The header the daemon's CSRF guard compares the cookie against
 *  (validate_csrf_header, daemon/auth/cookie.py). */
export const CSRF_HEADER_NAME = 'x-csrf-token';

/**
 * Read one cookie's value out of a `document.cookie` string.
 *
 * `document.cookie` is `name=value; name2=value2`; split on `;`, trim,
 * then take everything after the FIRST `=` of the matching pair (cookie
 * values may legally contain `=`). Returns '' when absent.
 */
export function readCsrfCookie(cookieString: string = document.cookie): string {
  for (const part of cookieString.split(';')) {
    const eq = part.indexOf('=');
    if (eq === -1) {
      continue;
    }
    if (part.slice(0, eq).trim() === CSRF_COOKIE_NAME) {
      return part.slice(eq + 1).trim();
    }
  }
  return '';
}

/**
 * Single-flight session refresh.
 *
 * The daemon session (ensemble_sid) expires; this service reissues it
 * through POST /api/auth/refresh, presenting the readable
 * ensemble_csrf cookie as the x-csrf-token header (double submit). The
 * browser stores the reissued cookies from the response automatically
 * — nothing here touches them.
 *
 * SINGLE-FLIGHT is the core contract: N callers arriving while a
 * refresh is in flight share ONE HTTP request (the in-flight promise),
 * so a burst of parallel 401s can never mint parallel refreshes. Every
 * caller settles with the same outcome; the shared slot is cleared on
 * settle, so the NEXT refresh (after a later expiry) is a fresh call.
 *
 * ANY non-2xx (401/403/5xx) or network error rejects the shared
 * promise with the original error. There is deliberately NO timeout
 * here: the endpoint is same-origin and the interceptor retry must not
 * be abandoned mid-flight.
 */
@Injectable({ providedIn: 'root' })
export class AuthRefreshService {
  private readonly http = inject(HttpClient);

  /** The in-flight refresh, shared by every concurrent caller. */
  private inFlight: Promise<SessionUser> | null = null;

  /**
   * Refresh the session, sharing one HTTP call across concurrent
   * callers. A fresh call is made when none is in flight; otherwise
   * the existing promise is returned.
   */
  refresh(): Promise<SessionUser> {
    if (this.inFlight === null) {
      this.inFlight = firstValueFrom(
        this.http.post<SessionUser>(AUTH_REFRESH_URL, null, {
          headers: {
            Accept: 'application/json',
            // Read at CALL time, never cached: the cookie is reissued on
            // every refresh, so a stale echo would fail the next one.
            [CSRF_HEADER_NAME]: readCsrfCookie(),
          },
        }),
      ).finally(() => {
        this.inFlight = null;
      });
    }
    return this.inFlight;
  }

  /** True while a refresh is in flight (diagnostics / test hook). */
  get refreshInFlight(): boolean {
    return this.inFlight !== null;
  }
}
