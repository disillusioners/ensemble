// SchedulesComponent — the SYSTEM-OWNED row at the page level.
//
// The daemon refuses every write to a system-owned row (HTTP 403 +
// SCHEDULE_SYSTEM_OWNED). The PAGE therefore never issues such a write: the
// refusal is stated locally, with the typed reason (owner marker + API
// refusal code), and no request leaves the browser.
//
// Exercised through the REAL component against HttpTestingController
// (house style — the precedent is schedules.terminal-followup.spec.ts),
// plus source-grep pins for the wire contract (house style — the precedent
// is schedules.terminal-pins.spec.ts).

// Stub ngx-markdown (transitive dep of the barrel → chat-interface) so
// jest can transform the heavy component graph under test without the
// marked ESM export problem. The stubs are minimal Angular-shaped —
// the house precedent is schedules.terminal-followup.spec.ts.
jest.mock('ngx-markdown', () => {
  const { Component, NgModule } = require('@angular/core');
  @Component({ selector: 'markdown', template: '' })
  class MarkdownComponent {}
  @NgModule({ declarations: [MarkdownComponent], exports: [MarkdownComponent] })
  class MarkdownModule {}
  return { MarkdownModule, MarkdownComponent };
});

import { readFileSync } from 'fs';
import { join } from 'path';
import { TestBed } from '@angular/core/testing';
import { provideNoopAnimations } from '@angular/platform-browser/animations';
import { provideHttpClient, withInterceptorsFromDi } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { MatSnackBar } from '@angular/material/snack-bar';
import { of } from 'rxjs';
import { SchedulesComponent } from './schedules.component';
import { ApiService } from '../../services/api.service';
import type { Schedule, ScheduleListResponse } from '../../models/scheduler.model';
import {
  SYSTEM_SCHEDULE_REFUSAL_CODES,
  eventDrivenLabel,
  formatApiRefusal,
  isEventDrivenSchedule,
  isSystemSchedule,
} from '../../models/system-schedule.model';

// ── Fixtures ───────────────────────────────────────────────────────────

/** A system-owned, condition-driven row. */
const SYSTEM_ROW: Schedule = {
  id: 'sys-1',
  name: 'Disk watchdog backstop',
  status: 'running',
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z',
  config: { type: 'cron', agent: 'ari', message: 'run the watchdog' },
  owner: 'system',
  system_owned: true,
  system_key: 'disk-watchdog-backstop',
  condition_summary: 'disk.used_ratio ≥ 0.9',
};

/** An ordinary user-owned row. */
const USER_ROW: Schedule = {
  id: 'usr-1',
  name: 'Morning briefing',
  status: 'running',
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z',
  config: { type: 'cron', agent: 'ari', message: 'brief me' },
  owner: 'user',
  system_owned: false,
  next_run_at: '2026-12-15T19:00:00Z',
};

const PAGE: ScheduleListResponse = { schedules: [SYSTEM_ROW, USER_ROW] };

/** The protected handlers the template binds; exposed for direct invocation. */
type HandledComponent = SchedulesComponent & {
  onEditSchedule(schedule: Schedule): void;
  onDeleteSchedule(schedule: Schedule): void;
  onTriggerSchedule(schedule: Schedule): void;
  onToggleScheduleStatus(event: { schedule: Schedule; action: 'start' | 'stop' }): void;
};

// ── Wire-contract pins (source greps — house style) ────────────────────

const modelSrc = readFileSync(
  join(__dirname, '..', '..', 'models', 'scheduler.model.ts'),
  'utf-8',
);
const systemModelSrc = readFileSync(
  join(__dirname, '..', '..', 'models', 'system-schedule.model.ts'),
  'utf-8',
);
const pageSrc = readFileSync(join(__dirname, '.', 'schedules.component.ts'), 'utf-8');

describe('SchedulesComponent — system-owned row', () => {
  let fixture: ReturnType<typeof TestBed.createComponent<SchedulesComponent>>;
  let component: HandledComponent;
  let httpMock: HttpTestingController;
  let snackBar: MatSnackBar;

  beforeEach(async () => {
    window.localStorage.clear();
    await TestBed.configureTestingModule({
      imports: [SchedulesComponent],
      providers: [
        provideNoopAnimations(),
        provideHttpClient(withInterceptorsFromDi()),
        provideHttpClientTesting(),
        {
          provide: ApiService,
          useValue: { listAgents: () => of({ agents: [] }) },
        },
      ],
    }).compileComponents();

    httpMock = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(SchedulesComponent);
    component = fixture.componentInstance as HandledComponent;
    // The component's MatSnackBar is its OWN instance (a standalone
    // component's NgModule imports register their providers in the
    // COMPONENT's injector, shadowing the TestBed root) — the spy must
    // therefore be installed on THAT instance.
    snackBar = (component as unknown as { snackBar: MatSnackBar }).snackBar;
    jest.spyOn(snackBar, 'open').mockImplementation(() => undefined as never);
  });

  afterEach(() => {
    fixture.destroy();
    httpMock.verify();
    window.localStorage.clear();
    jest.restoreAllMocks();
  });

  function mount(): HandledComponent {
    fixture.detectChanges();
    httpMock.expectOne('/api/schedules').flush(PAGE);
    fixture.detectChanges();
    return component;
  }

  /** A write that must never leave the browser for a system-owned row. */
  function expectNoWrite(): void {
    httpMock.expectNone(
      (r) => r.method === 'PUT' || r.method === 'POST' || r.method === 'DELETE',
    );
  }

  // ── The page never writes to a system-owned row ──────────────────────
  describe('writes to a system-owned row are refused client-side', () => {
    it('EDIT issues no request and states the typed reason', () => {
      mount();
      component.onEditSchedule(SYSTEM_ROW);
      expectNoWrite();
      const message = (snackBar.open as jest.Mock).mock.calls[0][0] as string;
      expect(message).toContain('owner=system');
      expect(message).toContain(SYSTEM_SCHEDULE_REFUSAL_CODES['update']);
    });

    it('DELETE issues no request and states the typed reason', () => {
      mount();
      const confirmSpy = jest.spyOn(window, 'confirm').mockReturnValue(true);
      component.onDeleteSchedule(SYSTEM_ROW);
      expectNoWrite();
      expect(confirmSpy).not.toHaveBeenCalled();
      const message = (snackBar.open as jest.Mock).mock.calls[0][0] as string;
      expect(message).toContain('owner=system');
      expect(message).toContain(SYSTEM_SCHEDULE_REFUSAL_CODES['cancel']);
    });

    it('PAUSE/RESUME issues no request and states the typed reason', () => {
      mount();
      component.onToggleScheduleStatus({ schedule: SYSTEM_ROW, action: 'stop' });
      expectNoWrite();
      const message = (snackBar.open as jest.Mock).mock.calls[0][0] as string;
      expect(message).toContain('owner=system');
      expect(message).toContain(SYSTEM_SCHEDULE_REFUSAL_CODES['stop']);
    });

    it('a USER row is NOT refused (the guard is scoped to system-owned rows)', () => {
      mount();
      component.onToggleScheduleStatus({ schedule: USER_ROW, action: 'stop' });
      const req = httpMock.expectOne('/api/schedules/usr-1/stop');
      expect(req.request.method).toBe('POST');
      req.flush(USER_ROW);
    });
  });

  // ── RUN NOW is an Ari action on a system row (M3) ───────────────────
  // Ruling R1: REST /trigger carries no caller identity, so a system row's
  // Run Now over HTTP is a guaranteed SYSTEM_SCHEDULE_RUN_NOW_NOT_PERMITTED
  // refusal. The UI stops offering it (card + drawer render it disabled
  // with the affordance) and no spec clicks it expecting a 403.
  describe('RUN NOW (Ari action on a system row)', () => {
    it('the card and drawer render RUN NOW disabled with the Ari affordance', () => {
      mount();
      const cardSrc = readFileSync(
        join(__dirname, '..', '..', 'components', 'schedule-card', 'schedule-card.component.html'),
        'utf-8',
      );
      const drawerSrc = readFileSync(
        join(__dirname, '..', '..', 'components', 'schedule-detail-drawer', 'schedule-detail-drawer.component.html'),
        'utf-8',
      );
      for (const src of [cardSrc, drawerSrc]) {
        expect(src).toContain('run-now-affordance');
        expect(src).toContain('[attr.aria-describedby]="isSystem() ? runNowAffordanceId() : null"');
      }
    });

    it('the page keeps formatApiRefusal for a REAL refusal banner (unchanged path)', () => {
      // The handler still renders the daemon's typed code + message when a
      // refusal actually arrives.
      expect(pageSrc).toContain('formatApiRefusal(err)');
    });
  });

  // ── The wire contract ────────────────────────────────────────────────
  describe('wire contract (model pins)', () => {
    it('the Schedule row carries the row-class fields', () => {
      expect(modelSrc).toContain('owner?: ScheduleOwner');
      expect(modelSrc).toContain('system_key?: string | null');
      expect(modelSrc).toContain('system_owned?: boolean');
      expect(modelSrc).toContain('condition_summary?: string');
    });

    it('the refusal vocabulary mirrors the daemon row class (one code per verb)', () => {
      expect(SYSTEM_SCHEDULE_REFUSAL_CODES['update']).toBe('SYSTEM_SCHEDULE_UPDATE');
      expect(SYSTEM_SCHEDULE_REFUSAL_CODES['delete']).toBe('SYSTEM_SCHEDULE_DELETE');
      expect(SYSTEM_SCHEDULE_REFUSAL_CODES['cancel']).toBe('SYSTEM_SCHEDULE_CANCEL');
      expect(SYSTEM_SCHEDULE_REFUSAL_CODES['stop']).toBe('SYSTEM_SCHEDULE_STOP');
      expect(SYSTEM_SCHEDULE_REFUSAL_CODES['start']).toBe('SYSTEM_SCHEDULE_START');
      expect(systemModelSrc).toContain('SYSTEM_SCHEDULE_REFUSAL_CODES');
    });

    it('the page binds the typed reason to every write handler', () => {
      expect(pageSrc).toContain('private refuseSystemOwnedWrite(');
      expect(pageSrc).toContain("refuseSystemOwnedWrite(schedule, 'update')");
      expect(pageSrc).toContain("refuseSystemOwnedWrite(schedule, 'cancel')");
      expect(pageSrc).toContain("action === 'start' ? 'start' : 'stop'");
    });
  });

  // ── The model helpers (pure) ─────────────────────────────────────────
  describe('model helpers', () => {
    it('owner === "system" decides read-only on its own', () => {
      expect(isSystemSchedule({ owner: 'system' } as Schedule)).toBe(true);
      expect(isSystemSchedule({ owner: 'user' } as Schedule)).toBe(false);
    });

    it('the system identity key in the config marks a system row (the key rides in the config)', () => {
      expect(
        isSystemSchedule({
          config: { type: 'cron', agent: 'ari', message: 'm', system_key: 'disk-watchdog-backstop' },
        } as unknown as Schedule),
      ).toBe(true);
    });

    it('a system-owned row is event-driven and never shows a next run', () => {
      expect(isEventDrivenSchedule(SYSTEM_ROW)).toBe(true);
      expect(eventDrivenLabel(SYSTEM_ROW)).toContain('event-driven');
      expect(eventDrivenLabel(SYSTEM_ROW)).toContain('disk.used_ratio');
    });

    it('a time-driven user row carries no event-driven label', () => {
      expect(isEventDrivenSchedule(USER_ROW)).toBe(false);
      expect(eventDrivenLabel(USER_ROW)).toBeNull();
    });

    it('the refusal is rendered as code + message', () => {
      const refusal = formatApiRefusal({
        error: {
          detail: {
            code: SYSTEM_SCHEDULE_REFUSAL_CODES['delete'],
            message: 'REFUSED — protected',
          },
        },
      });
      expect(refusal).toContain(SYSTEM_SCHEDULE_REFUSAL_CODES['delete']);
      expect(refusal).toContain('REFUSED');
    });
  });
});
