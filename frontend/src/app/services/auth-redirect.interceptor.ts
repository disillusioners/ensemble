import { HttpErrorResponse, HttpHandlerFn, HttpRequest } from '@angular/common/http';
import { inject } from '@angular/core';
import { catchError, from, switchMap, throwError } from 'rxjs';
import { isAuthSurfaceUrl, redirectToLogin, shouldAuthRedirect } from './auth-redirect';
import { AuthRefreshService } from './auth-refresh.service';

/**
 * Functional HTTP interceptor: turns daemon auth denials into a
 * REFRESH-THEN-RETRY, and only a dead session into the ONE
 * full-navigation login redirect (registered in app.config.ts via
 * ``provideHttpClient(withInterceptors([authRedirectInterceptor]))``).
 *
 * Flow for a 401 on an /api call (never the /api/auth/** surface):
 *
 * 1. ask AuthRefreshService for a refresh — single-flight, so a burst
 *    of parallel 401s shares ONE POST /api/auth/refresh;
 * 2. on success RE-SEND the original request exactly ONCE;
 * 3. a 401 on the replay, or a failed refresh, claims the one-shot
 *    redirect latch (redirectToLogin); the caller keeps its error path.
 *
 * Preserved contracts: every error is RE-THROWN (this interceptor never
 * swallows); non-auth errors pass through untouched; the auth-surface
 * loop-guard keeps /api/auth/** (including the refresh itself) from
 * recursing; the followed-302 HTML-on-2xx trap still redirects; and
 * ONLY a 401 triggers a refresh.
 */
export function authRedirectInterceptor(req: HttpRequest<unknown>, next: HttpHandlerFn) {
  const authRefresh = inject(AuthRefreshService);

  return next(req).pipe(
    catchError((err: unknown) => {
      if (!(err instanceof HttpErrorResponse)) {
        return throwError(() => err);
      }
      if (!isRefreshable401(req, err)) {
        // The HTML-on-2xx trap (and any other auth-denial shape): the
        // pre-refresh conservatism is unchanged.
        if (shouldAuthRedirect(req, err)) {
          redirectToLogin();
        }
        return throwError(() => err);
      }
      return from(authRefresh.refresh()).pipe(
        // Refresh failed (401/403/5xx/network): the session is gone.
        // The ORIGINAL error is what the caller sees.
        catchError(() => {
          redirectToLogin();
          return throwError(() => err);
        }),
        // Refresh succeeded: replay the original request exactly once.
        switchMap(() =>
          next(req).pipe(
            catchError((retryErr: unknown) => {
              if (retryErr instanceof HttpErrorResponse && retryErr.status === 401) {
                // Reissued cookies still rejected: the session is dead.
                redirectToLogin();
              }
              return throwError(() => retryErr);
            }),
          ),
        ),
      );
    }),
  );
}

/**
 * Is this failure the refresh-triggering shape: a 401 on a daemon API
 * call outside the auth surface? The auth-surface guard is also the
 * recursion fence for the refresh request itself.
 */
function isRefreshable401(req: HttpRequest<unknown>, err: HttpErrorResponse): boolean {
  return err.status === 401 && req.url.startsWith('/api/') && !isAuthSurfaceUrl(req.url);
}
