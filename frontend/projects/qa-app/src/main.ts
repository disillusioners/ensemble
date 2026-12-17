import { provideZonelessChangeDetection } from '@angular/core';
import { bootstrapApplication } from '@angular/platform-browser';

import { AppComponent } from './app/app.component';
import { QA_BOOTSTRAP, readQaBootstrap } from './app/qa-bootstrap';

/**
 * Boot the Q&A shell.
 *
 * The view id + write token come from the baked bootstrap data block (see
 * ``index.html``); they are read ONCE here and provided as an injection token so
 * the token never becomes a global, an URL parameter, or a log line.
 *
 * Zoneless: the app is signals-based end to end, so no zone.js polyfill is
 * shipped (keeps the initial bundle inside the 400 kB warn budget).
 */
bootstrapApplication(AppComponent, {
  providers: [
    provideZonelessChangeDetection(),
    { provide: QA_BOOTSTRAP, useFactory: readQaBootstrap },
  ],
}).catch((error: unknown) => {
  // Deliberately never serialize the error object: it could transitively carry
  // the bootstrap payload. Only the failure kind is reported.
  console.error('[qa-app] bootstrap failed:', error instanceof Error ? error.name : 'unknown');
});
