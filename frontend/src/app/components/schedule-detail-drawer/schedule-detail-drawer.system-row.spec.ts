// ScheduleDetailDrawerComponent — the SYSTEM-OWNED (event-driven) row.
//
// The drawer is the detail surface of a schedule row. For a system-owned
// row it must:
//
//   * carry the OWNER MARKER ("system");
//   * state the CONDITION the row fires on;
//   * show the EXECUTION HISTORY (the panel the operator checks after a
//     RUN NOW);
//   * keep RUN NOW (Trigger Now) VISIBLE but DISABLED with the Ari
//     affordance (M3: the REST /trigger route carries no caller identity,
//     so an HTTP run-now on a system row is a guaranteed
//     SYSTEM_SCHEDULE_RUN_NOW_NOT_PERMITTED refusal), linked through
//     aria-describedby;
//   * disable every write control (edit, delete) with the typed reason;
//   * offer NO pause/stop affordance;
//   * render NO next-run timestamp for an event-driven row;
//   * surface the daemon's TYPED refusal (code + message) verbatim.
//
// Exercised through the REAL component against HttpTestingController
// (house style — the service precedent is mcps-gateway.service.spec.ts).

import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideNoopAnimations } from '@angular/platform-browser/animations';
import { provideHttpClient, withInterceptorsFromDi } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ScheduleDetailDrawerComponent } from './schedule-detail-drawer.component';
import type { Schedule, ScheduleExecution } from '../../models/scheduler.model';
import {
  RUN_NOW_SYSTEM_AFFORDANCE,
  SYSTEM_SCHEDULE_REFUSAL_CODES,
  SYSTEM_SCHEDULE_RUN_NOW_REFUSAL_CODES,
  runNowAffordanceId,
} from '../../models/system-schedule.model';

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

const EXECUTION: ScheduleExecution = {
  id: 'exec-1',
  schedule_id: 'sys-1',
  status: 'completed',
  started_at: '2026-12-15T18:00:00Z',
  completed_at: '2026-12-15T18:00:05Z',
  instance_id: 'inst-1',
};

describe('ScheduleDetailDrawerComponent — system-owned (event-driven) row', () => {
  let fixture: ComponentFixture<ScheduleDetailDrawerComponent>;
  let component: ScheduleDetailDrawerComponent;
  let httpMock: HttpTestingController;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [ScheduleDetailDrawerComponent],
      providers: [
        provideNoopAnimations(),
        provideHttpClient(withInterceptorsFromDi()),
        provideHttpClientTesting(),
      ],
    }).compileComponents();

    httpMock = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(ScheduleDetailDrawerComponent);
    component = fixture.componentInstance;
  });

  afterEach(() => {
    fixture.destroy();
    httpMock.verify();
  });

  /** Mount the drawer on a row and flush the executions page it loads. */
  function render(schedule: Schedule, executions: ScheduleExecution[] = []): HTMLElement {
    fixture.componentRef.setInput('schedule', schedule);
    fixture.detectChanges();
    const req = httpMock.expectOne(
      (r) => r.url === `/api/schedules/${schedule.id}/executions`,
    );
    req.flush({ executions });
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  function button(selector: string): HTMLButtonElement | null {
    return (fixture.nativeElement as HTMLElement).querySelector(selector) as HTMLButtonElement | null;
  }

  // ── Owner marker + condition ─────────────────────────────────────────
  describe('owner marker and condition', () => {
    it('renders the owner chip ("system")', () => {
      const el = render(SYSTEM_ROW);
      const chip = el.querySelector('.owner-chip');
      expect(chip).not.toBeNull();
      expect(chip!.textContent).toContain('system');
      expect(chip!.getAttribute('data-owner')).toBe('system');
    });

    it('renders the condition the row fires on', () => {
      const el = render(SYSTEM_ROW);
      expect(el.textContent).toContain('Fires when');
      expect(el.textContent).toContain('disk.used_ratio');
    });
  });

  // ── The honest next run ──────────────────────────────────────────────
  describe('no fake "next run"', () => {
    it('renders NO next-run row for an event-driven system row', () => {
      const el = render(SYSTEM_ROW);
      expect(el.textContent).not.toContain('Next Run');
      expect(el.textContent).toContain('Fires when');
    });
  });

  // ── Executions + RUN NOW ─────────────────────────────────────────────
  describe('executions panel and RUN NOW', () => {
    it('shows the execution history of the row', () => {
      const el = render(SYSTEM_ROW, [EXECUTION]);
      expect(el.textContent).toContain('Execution History');
      expect(el.querySelectorAll('.execution-item').length).toBe(1);
      expect(el.textContent).toContain('inst-1');
    });

    it('keeps RUN NOW (Trigger Now) VISIBLE but DISABLED with the Ari affordance', () => {
      render(SYSTEM_ROW);
      const trigger = Array.from(
        (fixture.nativeElement as HTMLElement).querySelectorAll('button'),
      ).find((b) => (b.textContent ?? '').includes('Trigger Now')) as HTMLButtonElement | undefined;
      expect(trigger).toBeDefined();
      expect(trigger!.disabled).toBe(true);
      const describedBy = trigger!.getAttribute('aria-describedby');
      expect(describedBy).toBe(runNowAffordanceId(SYSTEM_ROW));
      const text = (fixture.nativeElement as HTMLElement).querySelector('#' + describedBy);
      expect(text).not.toBeNull();
      expect(text!.textContent).toContain(RUN_NOW_SYSTEM_AFFORDANCE);
    });
  });

  // ── Read-only controls ───────────────────────────────────────────────
  describe('read-only controls', () => {
    it('offers NO pause/stop button for a system-owned row', () => {
      render(SYSTEM_ROW);
      const labels = Array.from(
        (fixture.nativeElement as HTMLElement).querySelectorAll('button'),
      ).map((b) => (b.textContent ?? '').trim());
      expect(labels).not.toContain('Start');
      expect(labels).not.toContain('Stop');
    });

    it('disables edit and delete', () => {
      render(SYSTEM_ROW);
      const edit = Array.from(
        (fixture.nativeElement as HTMLElement).querySelectorAll('button'),
      ).find((b) => (b.textContent ?? '').includes('Edit')) as HTMLButtonElement | undefined;
      const del = Array.from(
        (fixture.nativeElement as HTMLElement).querySelectorAll('button'),
      ).find((b) => (b.textContent ?? '').includes('Delete')) as HTMLButtonElement | undefined;
      expect(edit).toBeDefined();
      expect(edit!.disabled).toBe(true);
      expect(del).toBeDefined();
      expect(del!.disabled).toBe(true);
    });

    it('the typed reason carries the owner marker AND the API refusal code', () => {
      render(SYSTEM_ROW);
      expect(component.readOnlyReason()).toContain('owner=system');
      expect(component.readOnlyReason()).toContain(SYSTEM_SCHEDULE_REFUSAL_CODES['update']);
    });

    it('the DELETE control names the CANCEL code (REST DELETE == cancel verb)', () => {
      render(SYSTEM_ROW);
      // The daemon answers a system-owned DELETE with the CANCEL family
      // code (routers/schedules.py:422 → cancel_schedule → operation="cancel"),
      // NOT the defined-but-unraised SYSTEM_SCHEDULE_DELETE.
      expect(component.deleteReadOnlyReason()).toContain(
        SYSTEM_SCHEDULE_REFUSAL_CODES['cancel'],
      );
      expect(component.deleteReadOnlyReason()).not.toContain(
        SYSTEM_SCHEDULE_REFUSAL_CODES['delete'],
      );
    });

    it('REFUSES a local write and names the CANCEL code (REST DELETE == cancel)', () => {
      render(SYSTEM_ROW);
      component.onDelete();
      fixture.detectChanges();
      httpMock.expectNone((r) => r.method === 'DELETE');
      const banner = (fixture.nativeElement as HTMLElement).querySelector('.action-error');
      expect(banner).not.toBeNull();
      expect(banner!.textContent).toContain(SYSTEM_SCHEDULE_REFUSAL_CODES['cancel']);
    });

    it('REFUSES entering edit mode on a system-owned row', () => {
      render(SYSTEM_ROW);
      component.onStartEdit();
      fixture.detectChanges();
      expect(component.isEditing()).toBe(false);
    });
  });

  // ── The real refusal path stays intact ───────────────────────────────
  // M3 disables RUN NOW on a system row, so no spec CLICKS it expecting a
  // 403. The `formatApiRefusal` banner code path is unchanged and is
  // covered by the local-write refusal above (the typed code + message)
  // and by the page-level spec (an arriving envelope surfaces verbatim).
});
