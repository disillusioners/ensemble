import { Component, input, output, computed, inject, signal, effect, untracked } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatChipsModule } from '@angular/material/chips';
import { MatIconModule } from '@angular/material/icon';
import { MatDividerModule } from '@angular/material/divider';
import { MatTooltipModule } from '@angular/material/tooltip';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { Clipboard } from '@angular/cdk/clipboard';
import { SchedulerService } from '../../services/scheduler.service';
import { SearchableSelectComponent } from '../searchable-select/searchable-select.component';
import type { SearchableSelectOption } from '../searchable-select/searchable-select.component';
import type {
  Schedule,
  ScheduleExecution,
  ScheduleConfiguration,
  ScheduleType,
  SessionMode,
} from '../../models/scheduler.model';
import {
  RUN_NOW_SYSTEM_AFFORDANCE,
  conditionSummaryFor,
  eventDrivenLabel,
  formatApiRefusal,
  isSystemSchedule,
  runNowAffordanceId,
  systemScheduleReadOnlyReason,
  type SystemScheduleVerb,
} from '../../models/system-schedule.model';

@Component({
  selector: 'app-schedule-detail-drawer',
  standalone: true,
  imports: [
    CommonModule,
    FormsModule,
    MatButtonModule,
    MatChipsModule,
    MatIconModule,
    MatDividerModule,
    MatTooltipModule,
    MatFormFieldModule,
    MatInputModule,
    MatProgressSpinnerModule,
    SearchableSelectComponent,
  ],
  templateUrl: './schedule-detail-drawer.component.html',
  styleUrl: './schedule-detail-drawer.component.scss',
})
export class ScheduleDetailDrawerComponent {
  private schedulerService = inject(SchedulerService);
  private clipboard = inject(Clipboard);

  schedule = input<Schedule | null>(null);
  isDrawerMode = input<boolean>(false);

  close = output<void>();
  saved = output<Schedule>();
  deleted = output<Schedule>();

  // Local editing state
  editingName = signal<string>('');
  editingConfig = signal<ScheduleConfiguration | null>(null);
  editingSessionMode = signal<SessionMode>('new_session');

  // Execution history state
  executions = signal<ScheduleExecution[]>([]);
  loadingExecutions = signal(false);
  hasMoreExecutions = signal(true);
  private executionsOffset = signal(0);
  private readonly executionsLimit = 10;

  // UI state
  isEditing = signal(false);
  showDeleteConfirm = signal(false);
  actionLoading = signal(false);
  // The TYPED refusal of the last refused write — the daemon's code and
  // message, verbatim (e.g. "SCHEDULE_SYSTEM_OWNED: REFUSED — ...").
  readonly actionError = signal<string | null>(null);

  /**
   * REFUSE a write to a system-owned row client-side.
   *
   * The daemon is the authority (HTTP 403 + a SYSTEM_SCHEDULE_* refusal
   * code), but the FE must never ISSUE a write it already knows will be
   * refused — the refusal is stated locally, with the typed reason of the
   * verb that was refused.
   */
  private refuseIfSystemOwned(verb: SystemScheduleVerb = 'update'): boolean {
    if (!this.isSystem()) return false;
    this.actionError.set(systemScheduleReadOnlyReason(this.schedule(), verb));
    return true;
  }

  // Computed properties
  statusColor = computed(() => {
    const schedule = this.schedule();
    if (!schedule) return 'primary';
    switch (schedule.status) {
      case 'running':
        return 'primary';
      case 'stopped':
      case 'cancelled':
        // Terminal peers read the same color — cancelled is NOT active
        // (it used to fall through to 'primary' and look live).
        return 'warn';
      default:
        return 'primary';
    }
  });

  statusLabel = computed(() => {
    const schedule = this.schedule();
    if (!schedule) return '';
    return schedule.status.charAt(0).toUpperCase() + schedule.status.slice(1);
  });

  canStart = computed(() => {
    const schedule = this.schedule();
    // A system-owned row offers NO pause/resume affordance: the daemon
    // refuses both, so the buttons are ABSENT rather than dead.
    return !this.isSystem() && schedule?.status === 'stopped';
  });

  canStop = computed(() => {
    const schedule = this.schedule();
    return !this.isSystem() && schedule?.status === 'running';
  });

  // ── Row class: system-owned ⇒ read-only, no fake next run ────────────
  // The daemon refuses every write to a system-owned row (HTTP 403 +
  // SCHEDULE_SYSTEM_OWNED), so the drawer renders it READ-ONLY and says
  // WHY on every disabled control.
  readonly isSystem = computed(() => isSystemSchedule(this.schedule()));

  /** The owner marker badge ('system'). */
  readonly ownerLabel = computed(() => (this.isSystem() ? 'system' : 'user'));

  /** The typed reason: owner marker + the API refusal code (edit verb). */
  readonly readOnlyReason = computed(() => systemScheduleReadOnlyReason(this.schedule(), 'update'));

  /**
   * The typed reason for the DELETE control.
   *
   * REST DELETE is the CANCEL verb in this daemon
   * (daemon/routers/schedules.py:422 → scheduling_service.cancel_schedule
   * → ``operation="cancel"``), so the code the daemon actually answers is
   * the CANCEL family code — NOT ``SYSTEM_SCHEDULE_DELETE``, which the row
   * class defines but never raises.
   */
  readonly deleteReadOnlyReason = computed(() =>
    systemScheduleReadOnlyReason(this.schedule(), 'cancel'),
  );

  /**
   * The typed reason for RUN NOW.
   *
   * RUN NOW refusal is a TAXONOMY, not one code: the reason names the
   * ``SYSTEM_SCHEDULE_RUN_NOW_*`` family, and the exact code + message the
   * API answers with ride the refusal banner verbatim.
   */
  readonly runNowReadOnlyReason = computed(() =>
    systemScheduleReadOnlyReason(this.schedule(), 'run-now'),
  );

  /** The event-driven line of a condition-driven row — NEVER a timestamp. */
  readonly eventDriven = computed(() => eventDrivenLabel(this.schedule()));

  /** The condition the row fires on (human summary). */
  readonly conditionText = computed(() => conditionSummaryFor(this.schedule()));

  /**
   * Why RUN NOW is unavailable (empty ⇒ it is available).
   *
   * A system row that is not armed must NOT point at "start the schedule
   * first" — a system row cannot be started by hand (that is a dead end).
   */
  /**
   * Why RUN NOW is unavailable (empty ⇒ it is available).
   *
   * M3 (ruling R1): a system row's RUN NOW over HTTP is a GUARANTEED
   * ``SYSTEM_SCHEDULE_RUN_NOW_NOT_PERMITTED`` refusal (the REST route
   * carries no caller identity) — so the control is disabled whatever the
   * row's armed state, and the reason is the Ari affordance, not a
   * dead-end "start the schedule first".
   */
  readonly triggerDisabledReason = computed(() => {
    if (this.isSystem()) return RUN_NOW_SYSTEM_AFFORDANCE;
    if (this.schedule()?.status === 'running') return '';
    return 'To use the trigger feature you need to start the schedule first.';
  });

  /**
   * RUN NOW availability.
   *
   * A system row never offers it (M3); an ordinary row offers it only
   * while armed.
   */
  readonly triggerDisabled = computed(
    () => this.isSystem() || this.schedule()?.status !== 'running',
  );

  /** The DOM id of the RUN NOW affordance text (the a11y description). */
  readonly runNowAffordanceId = computed(() => runNowAffordanceId(this.schedule()));

  /** The RUN NOW affordance text a system row renders (M3). */
  readonly runNowAffordance = RUN_NOW_SYSTEM_AFFORDANCE;

  hasChanges = computed(() => {
    const schedule = this.schedule();
    const config = this.editingConfig();
    if (!schedule || !config) return false;
    return (
      this.editingName() !== schedule.name ||
      config.type !== schedule.config.type ||
      config.expression !== schedule.config.expression ||
      config.interval_seconds !== schedule.config.interval_seconds ||
      config.run_at !== schedule.config.run_at ||
      config.agent !== schedule.config.agent ||
      config.message !== schedule.config.message ||
      config.timezone !== schedule.config.timezone ||
      config.project !== schedule.config.project ||
      this.editingSessionMode() !== (schedule.config.session_mode || 'new_session')
    );
  });

  scheduleTypeLabel = computed(() => {
    const config = this.editingConfig();
    if (!config) return 'Unknown';
    return config.type.charAt(0).toUpperCase() + config.type.slice(1);
  });

  // Static source of truth for the schedule-type dropdown. Mapped to the
  // canonical {value,label} shape required by app-searchable-select via the
  // computed signal below so the input reference stays stable per render.
  private static readonly SCHEDULE_TYPE_OPTIONS: ReadonlyArray<{
    value: ScheduleType;
    label: string;
  }> = [
    { value: 'cron', label: 'Cron' },
    { value: 'interval', label: 'Interval' },
    { value: 'one-time', label: 'One-time' },
  ];

  readonly scheduleTypeOptions = computed<SearchableSelectOption<ScheduleType>[]>(
    () =>
      ScheduleDetailDrawerComponent.SCHEDULE_TYPE_OPTIONS.map((o) => ({
        value: o.value,
        label: o.label,
      })),
  );

  intervalDisplay = computed(() => {
    const config = this.editingConfig();
    if (!config?.interval_seconds) return '';
    const seconds = config.interval_seconds;
    if (seconds < 60) return `${seconds} seconds`;
    if (seconds < 3600) return `${Math.floor(seconds / 60)} minutes`;
    return `${Math.floor(seconds / 3600)} hours`;
  });

  // Watch for schedule changes to initialize editing state
  constructor() {
    effect(() => {
      const schedule = this.schedule();
      if (schedule) {
        this.editingName.set(schedule.name);
        this.editingConfig.set({ ...schedule.config });
        this.editingSessionMode.set(schedule.config.session_mode || 'new_session');
        this.executions.set([]);
        this.executionsOffset.set(0);
        this.hasMoreExecutions.set(true);
        this.isEditing.set(false);
        this.actionError.set(null);
        // The EXECUTION HISTORY of the opened row must be populated — the
        // read-only (system-owned) path included: RUN NOW is the only write
        // a system row accepts, and the operator must SEE the past fires.
        this.fetchExecutions(0);
      }
    });
  }

  /**
   * Fetch ONE page of executions for the opened row.
   *
   * Reads NO signal that the constructor effect depends on (the offset is
   * an argument, the in-flight flag is only written) — so the effect can
   * not re-trigger itself through the load it starts.
   */
  private fetchExecutions(offset: number): void {
    const schedule = this.schedule();
    if (!schedule) return;

    this.loadingExecutions.set(true);
    this.schedulerService.getExecutions(schedule.id, this.executionsLimit, offset).subscribe({
      next: (execs) => {
        this.executions.update((current) =>
          offset === 0 ? execs : [...current, ...execs]
        );
        this.hasMoreExecutions.set(execs.length === this.executionsLimit);
        this.loadingExecutions.set(false);
      },
      error: () => {
        this.loadingExecutions.set(false);
      },
    });
  }

  loadExecutions(): void {
    const schedule = this.schedule();
    if (!schedule) return;
    if (untracked(() => this.loadingExecutions())) return;
    this.fetchExecutions(untracked(() => this.executionsOffset()));
  }

  loadMoreExecutions(): void {
    this.executionsOffset.update((offset) => offset + this.executionsLimit);
    this.loadExecutions();
  }

  onOpenDrawer(): void {
    this.loadExecutions();
  }

  onClose(): void {
    this.close.emit();
  }

  onStartEdit(): void {
    if (this.refuseIfSystemOwned('update')) return;
    const schedule = this.schedule();
    if (schedule) {
      this.editingName.set(schedule.name);
      this.editingConfig.set({ ...schedule.config });
      this.isEditing.set(true);
    }
  }

  onCancelEdit(): void {
    const schedule = this.schedule();
    if (schedule) {
      this.editingName.set(schedule.name);
      this.editingConfig.set({ ...schedule.config });
      this.editingSessionMode.set(schedule.config.session_mode || 'new_session');
    }
    this.isEditing.set(false);
  }

  onSave(): void {
    const schedule = this.schedule();
    const config = this.editingConfig();
    if (!schedule || !config) return;
    if (this.refuseIfSystemOwned('update')) return;

    this.actionLoading.set(true);

    // Update config with session_mode
    const updatedConfig = {
      ...config,
      session_mode: this.editingSessionMode(),
    };
    
    this.schedulerService.updateSchedule(schedule.id, {
      name: this.editingName(),
      config: updatedConfig,
    }).subscribe({
      next: (updated) => {
        this.saved.emit(updated);
        this.isEditing.set(false);
        this.actionLoading.set(false);
      },
      error: (err: unknown) => {
        // Surface the daemon's TYPED refusal (code + message) verbatim.
        this.actionError.set(formatApiRefusal(err) ?? 'Failed to update schedule');
        this.actionLoading.set(false);
      },
    });
  }

  onStart(): void {
    const schedule = this.schedule();
    if (!schedule) return;
    if (this.refuseIfSystemOwned('start')) return;

    this.actionLoading.set(true);
    this.schedulerService.startSchedule(schedule.id).subscribe({
      next: (updated) => {
        this.saved.emit(updated);
        this.actionLoading.set(false);
      },
      error: (err: unknown) => {
        this.actionError.set(formatApiRefusal(err) ?? 'Failed to start schedule');
        this.actionLoading.set(false);
      },
    });
  }

  onStop(): void {
    const schedule = this.schedule();
    if (!schedule) return;
    if (this.refuseIfSystemOwned('stop')) return;

    this.actionLoading.set(true);
    this.schedulerService.stopSchedule(schedule.id).subscribe({
      next: (updated) => {
        this.saved.emit(updated);
        this.actionLoading.set(false);
      },
      error: (err: unknown) => {
        this.actionError.set(formatApiRefusal(err) ?? 'Failed to stop schedule');
        this.actionLoading.set(false);
      },
    });
  }

  onTrigger(): void {
    const schedule = this.schedule();
    if (!schedule) return;

    this.actionLoading.set(true);
    this.schedulerService.triggerSchedule(schedule.id).subscribe({
      next: () => {
        // Refresh executions after trigger
        this.executions.set([]);
        this.executionsOffset.set(0);
        this.loadExecutions();
        this.actionLoading.set(false);
      },
      error: (err: unknown) => {
        this.actionError.set(formatApiRefusal(err) ?? 'Failed to trigger schedule');
        this.actionLoading.set(false);
      },
    });
  }

  onDelete(): void {
    const schedule = this.schedule();
    if (!schedule) return;
    // REST DELETE == the CANCEL verb (daemon answers SYSTEM_SCHEDULE_CANCEL).
    if (this.refuseIfSystemOwned('cancel')) return;

    this.actionLoading.set(true);
    this.schedulerService.deleteSchedule(schedule.id).subscribe({
      next: () => {
        this.deleted.emit(schedule);
        this.showDeleteConfirm.set(false);
        this.actionLoading.set(false);
      },
      error: (err: unknown) => {
        this.actionError.set(formatApiRefusal(err) ?? 'Failed to delete schedule');
        this.actionLoading.set(false);
      },
    });
  }

  onCopyId(): void {
    const schedule = this.schedule();
    if (schedule?.id) {
      this.clipboard.copy(schedule.id);
    }
  }

  // Config field update methods for template binding
  onTypeChange(type: ScheduleType): void {
    const config = this.editingConfig();
    if (config) {
      this.editingConfig.update((c) => {
        if (!c) return c;
        return { ...c, type };
      });
    }
  }

  onExpressionChange(expression: string): void {
    const config = this.editingConfig();
    if (config) {
      this.editingConfig.update((c) => {
        if (!c) return c;
        return { ...c, expression };
      });
    }
  }

  onIntervalChange(intervalStr: string): void {
    const config = this.editingConfig();
    const interval = parseInt(intervalStr, 10);
    if (config && !isNaN(interval)) {
      this.editingConfig.update((c) => {
        if (!c) return c;
        return { ...c, interval_seconds: interval };
      });
    }
  }

  onRunAtChange(runAt: string): void {
    const config = this.editingConfig();
    if (config) {
      this.editingConfig.update((c) => {
        if (!c) return c;
        return { ...c, run_at: runAt };
      });
    }
  }

  onAgentChange(agent: string): void {
    const config = this.editingConfig();
    if (config) {
      this.editingConfig.update((c) => {
        if (!c) return c;
        return { ...c, agent };
      });
    }
  }

  onMessageChange(message: string): void {
    const config = this.editingConfig();
    if (config) {
      this.editingConfig.update((c) => {
        if (!c) return c;
        return { ...c, message };
      });
    }
  }

  onTimezoneChange(timezone: string): void {
    const config = this.editingConfig();
    if (config) {
      this.editingConfig.update((c) => {
        if (!c) return c;
        return { ...c, timezone };
      });
    }
  }

  onProjectChange(project: string): void {
    const config = this.editingConfig();
    if (config) {
      this.editingConfig.update((c) => {
        if (!c) return c;
        return { ...c, project };
      });
    }
  }

  onSessionModeChange(sessionMode: SessionMode): void {
    this.editingSessionMode.set(sessionMode);
  }

  // Session mode helper getters
  get isSessionModeEnabled(): boolean {
    const config = this.editingConfig();
    // Enable session mode selector only when a schedule type is selected
    return !!config?.type;
  }

  get isReuseSessionDisabled(): boolean {
    const config = this.editingConfig();
    return config?.type === 'one-time';
  }

  get showOneTimeSessionHint(): boolean {
    const config = this.editingConfig();
    return config?.type === 'one-time';
  }

  getSessionModeLabel(mode: SessionMode | undefined): string {
    return mode === 'reuse_session' ? 'Reuse Instance' : 'New Instance';
  }

  getSessionModeDescription(mode: SessionMode | undefined): string {
    return mode === 'reuse_session' 
      ? 'Continue from previous run' 
      : 'Start a fresh conversation instance';
  }

  formatDate(dateStr?: string | null): string {
    if (!dateStr) return 'N/A';
    const date = new Date(dateStr);
    return date.toLocaleString();
  }

  formatExecutionDuration(execution: ScheduleExecution): string | null {
    if (!execution.started_at || !execution.completed_at) return null;
    const start = new Date(execution.started_at).getTime();
    const end = new Date(execution.completed_at).getTime();
    const diffMs = end - start;
    if (diffMs < 0) return null;

    const seconds = Math.floor(diffMs / 1000);
    const minutes = Math.floor(seconds / 60);
    const hours = Math.floor(minutes / 60);

    if (hours > 0) {
      return `${hours}h ${minutes % 60}m ${seconds % 60}s`;
    } else if (minutes > 0) {
      return `${minutes}m ${seconds % 60}s`;
    } else {
      return `${seconds}s`;
    }
  }

  getExecutionStatusClass(status: string): string {
    return `status-${status}`;
  }
}
