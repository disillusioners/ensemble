// ScheduleCardComponent — the SYSTEM-OWNED (event-driven) row.
//
// The daemon mints system-owned schedule rows and REFUSES every write to
// them (HTTP 403 + SCHEDULE_SYSTEM_OWNED). The card therefore renders such
// a row READ-ONLY and honestly:
//
//   * NO fake "next run" — an event-driven row fires on a CONDITION, so
//     there is no next-fire instant to show;
//   * the OWNER MARKER badge ("system");
//   * NO pause/stop affordance (the daemon refuses both);
//   * edit + delete DISABLED, carrying the typed reason (owner marker +
//     API refusal code) on their tooltip;
//   * RUN NOW VISIBLE but DISABLED with the Ari affordance (M3: the REST
//     /trigger route carries no caller identity, so an HTTP run-now on a
//     system row is a guaranteed SYSTEM_SCHEDULE_RUN_NOW_NOT_PERMITTED
//     refusal), linked through aria-describedby.
//
// Exercised through the REAL component (house style — the page-level
// precedent is schedules.terminal-followup.spec.ts).

import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideNoopAnimations } from '@angular/platform-browser/animations';
import { ScheduleCardComponent } from './schedule-card.component';
import type { Schedule } from '../../models/scheduler.model';
import {
  RUN_NOW_SYSTEM_AFFORDANCE,
  SYSTEM_SCHEDULE_REFUSAL_CODES,
  SYSTEM_SCHEDULE_RUN_NOW_REFUSAL_CODES,
  runNowAffordanceId,
  systemScheduleReadOnlyReason,
} from '../../models/system-schedule.model';

/** A system-owned, condition-driven row (the disk-watchdog backstop shape). */
function makeSystemRow(overrides: Partial<Schedule> = {}): Schedule {
  return {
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
    ...overrides,
  };
}

/** An ordinary user-owned, time-driven row. */
function makeUserRow(overrides: Partial<Schedule> = {}): Schedule {
  return {
    id: 'usr-1',
    name: 'Morning briefing',
    status: 'running',
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
    config: { type: 'cron', agent: 'ari', message: 'brief me' },
    owner: 'user',
    system_owned: false,
    next_run_at: '2026-12-15T19:00:00Z',
    ...overrides,
  };
}

describe('ScheduleCardComponent — system-owned (event-driven) row', () => {
  let fixture: ComponentFixture<ScheduleCardComponent>;
  let component: ScheduleCardComponent;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [ScheduleCardComponent],
      providers: [provideNoopAnimations()],
    }).compileComponents();

    fixture = TestBed.createComponent(ScheduleCardComponent);
    component = fixture.componentInstance;
  });

  function render(schedule: Schedule): HTMLElement {
    fixture.componentRef.setInput('schedule', schedule);
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  function button(selector: string): HTMLButtonElement | null {
    return (fixture.nativeElement as HTMLElement).querySelector(selector) as HTMLButtonElement | null;
  }

  // ── Owner marker ─────────────────────────────────────────────────────
  describe('owner badge', () => {
    it('renders the owner badge ("system") for a system-owned row', () => {
      const el = render(makeSystemRow());
      const badge = el.querySelector('.owner-badge');
      expect(badge).not.toBeNull();
      expect(badge!.textContent).toContain('system');
      expect(badge!.getAttribute('data-owner')).toBe('system');
    });

    it('renders NO owner badge for an ordinary user row', () => {
      const el = render(makeUserRow());
      expect(el.querySelector('.owner-badge')).toBeNull();
    });

    it('treats a row that carries only system_owned=true as system-owned', () => {
      const el = render(makeSystemRow({ owner: undefined, system_owned: true }));
      expect(el.querySelector('.owner-badge')).not.toBeNull();
    });

    it('treats a row that carries only the system identity key as system-owned', () => {
      const el = render(
        makeSystemRow({
          owner: undefined,
          system_owned: undefined,
          system_key: undefined,
          config: {
            type: 'cron',
            agent: 'ari',
            message: 'run the watchdog',
            system_key: 'disk-watchdog-backstop',
          },
        }),
      );
      expect(el.querySelector('.owner-badge')).not.toBeNull();
    });
  });

  // ── The honest next run ──────────────────────────────────────────────
  describe('no fake "next run" for an event-driven row', () => {
    it('renders NO next-run text when the event-driven row has next_run_at null', () => {
      const el = render(makeSystemRow());
      expect(el.textContent).not.toContain('Next run');
      expect(el.textContent).not.toContain('Not scheduled');
    });

    it('renders NO next-run TIMESTAMP even when the payload carries next_run_at (the condition governs)', () => {
      const el = render(makeSystemRow({ next_run_at: '2026-12-15T19:00:00Z' }));
      expect(el.textContent).not.toContain('Next run');
    });

    it('renders the event-driven line with the condition', () => {
      const el = render(makeSystemRow());
      const value = el.querySelector('.event-driven-value');
      expect(value).not.toBeNull();
      expect(value!.textContent).toContain('event-driven');
      expect(value!.textContent).toContain('disk.used_ratio');
    });

    it('falls back to the stored condition when the API summarised none', () => {
      const el = render(
        makeSystemRow({
          condition_summary: undefined,
          config: {
            type: 'cron',
            agent: 'ari',
            message: 'run the watchdog',
            condition: { type: 'metric', metric: 'disk.used_ratio', op: 'gte', threshold: 0.9 },
          },
        }),
      );
      const value = el.querySelector('.event-driven-value');
      expect(value!.textContent).toContain('disk.used_ratio');
      expect(value!.textContent).toContain('0.9');
    });

    it('keeps the ordinary next-run rendering for a time-driven user row', () => {
      const el = render(makeUserRow());
      expect(el.textContent).toContain('Next run');
      expect(el.querySelector('.event-driven-value')).toBeNull();
    });
  });

  // ── Read-only controls ───────────────────────────────────────────────
  describe('read-only controls', () => {
    it('offers NO pause/stop control for a system-owned row', () => {
      render(makeSystemRow());
      expect(button('.start-btn')).toBeNull();
      expect(button('.stop-btn')).toBeNull();
    });

    it('disables edit and delete on a system-owned row', () => {
      render(makeSystemRow());
      expect(button('.edit-btn')!.disabled).toBe(true);
      expect(button('.delete-btn')!.disabled).toBe(true);
    });

    it('the typed reason carries the owner marker AND the API refusal code', () => {
      render(makeSystemRow());
      expect(component.readOnlyReason()).toContain('owner=system');
      expect(component.readOnlyReason()).toContain(SYSTEM_SCHEDULE_REFUSAL_CODES['update']);
    });

    it('the DELETE control names the CANCEL code (REST DELETE == cancel verb)', () => {
      render(makeSystemRow());
      // The daemon answers a system-owned DELETE with the CANCEL family
      // code (routers/schedules.py:422 → cancel_schedule → operation="cancel"),
      // NOT the defined-but-unraised SYSTEM_SCHEDULE_DELETE.
      expect(component.deleteReadOnlyReason()).toContain(SYSTEM_SCHEDULE_REFUSAL_CODES['cancel']);
      expect(component.deleteReadOnlyReason()).not.toContain(
        SYSTEM_SCHEDULE_REFUSAL_CODES['delete'],
      );
    });

    it('the run-now reason names the Ari ACTION, and the family stays documented in the model', () => {
      render(makeSystemRow({ status: 'stopped' }));
      // M3: the reason is the affordance (an HTTP run-now is a guaranteed
      // refusal whatever the fence taxonomy says).
      expect(component.triggerDisabledReason()).toBe(RUN_NOW_SYSTEM_AFFORDANCE);
      // The run-now refusal is still a TAXONOMY, not one code — the model's
      // typed reason keeps naming the whole family for any real banner.
      const typed = systemScheduleReadOnlyReason(makeSystemRow(), 'run-now');
      expect(typed).toContain('ONE OF');
      for (const code of SYSTEM_SCHEDULE_RUN_NOW_REFUSAL_CODES) {
        expect(typed).toContain(code);
      }
      expect(SYSTEM_SCHEDULE_RUN_NOW_REFUSAL_CODES.length).toBeGreaterThan(1);
    });

    it('the typed reason names the system identity when the row carries one', () => {
      render(makeSystemRow());
      expect(component.readOnlyReason()).toContain('key=disk-watchdog-backstop');
    });

    it('leaves edit and delete enabled on an ordinary user row', () => {
      render(makeUserRow());
      expect(button('.edit-btn')!.disabled).toBe(false);
      expect(button('.delete-btn')!.disabled).toBe(false);
    });
  });

  // ── RUN NOW ──────────────────────────────────────────────────────────
  describe('RUN NOW', () => {
    it('stays VISIBLE but DISABLED on a system row, with the Ari affordance', () => {
      render(makeSystemRow());
      const trigger = button('.trigger-btn');
      expect(trigger).not.toBeNull();
      expect(trigger!.disabled).toBe(true);
      expect(trigger!.getAttribute('aria-label')).toBe('Run now');
    });

    it('is disabled even on an ARMED system row (an HTTP run-now is a guaranteed refusal)', () => {
      render(makeSystemRow({ status: 'running' }));
      expect(button('.trigger-btn')!.disabled).toBe(true);
    });

    it('renders the affordance text and links it through aria-describedby', () => {
      render(makeSystemRow());
      const trigger = button('.trigger-btn')!;
      const describedBy = trigger.getAttribute('aria-describedby');
      expect(describedBy).toBe(runNowAffordanceId(makeSystemRow()));
      const text = (fixture.nativeElement as HTMLElement).querySelector(`#${describedBy}`);
      expect(text).not.toBeNull();
      expect(text!.textContent).toContain(RUN_NOW_SYSTEM_AFFORDANCE);
      expect(RUN_NOW_SYSTEM_AFFORDANCE).toBe('Run Now is an Ari action — ask Ari');
    });

    it('names the Ari affordance as the reason, never a "start the schedule first" dead end', () => {
      render(makeSystemRow({ status: 'stopped' }));
      expect(component.triggerDisabledReason()).toBe(RUN_NOW_SYSTEM_AFFORDANCE);
      expect(component.triggerDisabledReason()).not.toContain('start the schedule first');
    });

    it('keeps an ordinary row\u2019s RUN NOW enabled while armed, with no affordance', () => {
      const el = render(makeUserRow());
      expect(button('.trigger-btn')!.disabled).toBe(false);
      expect(button('.trigger-btn')!.getAttribute('aria-describedby')).toBeNull();
      expect(el.querySelector('.run-now-affordance')).toBeNull();
    });
  });
});
