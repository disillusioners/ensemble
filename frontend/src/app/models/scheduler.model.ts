// Scheduler Models for Frontend

// Schedule status type
// `cancelled` mirrors the wire (daemon/models/source.py SourceStatus —
// ADR-007 terminal state). GET /api/schedules hides cancelled rows by
// default, but the type must still admit the value for wire truth.
export type ScheduleStatus = 'running' | 'stopped' | 'cancelled';

// Schedule type (how the schedule is configured)
export type ScheduleType = 'cron' | 'interval' | 'one-time';

// Schedule execution status type
export type ExecutionStatus = 'pending' | 'running' | 'completed' | 'failed';

// Who owns a schedule row.
// 'system' — minted by a daemon service (system-owned ⇒ read-only);
// 'agent'/'user' — created by an agent/operator.
//
// The daemon's row class owns a CLOSED owner vocabulary of
// "system" | "agent" (daemon/services/schedule_row_class.py); "user" is
// accepted as the synonym the row-class contract was written with.
export type ScheduleOwner = 'system' | 'agent' | 'user';

// Session mode type
export type SessionMode = 'new_session' | 'reuse_session';

// Schedule configuration - what the schedule will run
export interface ScheduleConfiguration {
  type: ScheduleType;            // cron | interval | one-time
  expression?: string;             // Cron expression (e.g., "0 9 * * *") for cron type
  interval_seconds?: number;       // Interval in seconds for interval type
  run_at?: string;                // ISO datetime for one-time execution
  agent: string;                   // Agent name/ID to handle the message
  message: string;                // The message to send to the agent
  timezone?: string;               // Default 'UTC'
  project?: string;               // Optional project context
  session_mode?: SessionMode;     // new_session | reuse_session (default: new_session)
  metadata?: Record<string, any>; // Optional metadata
  // The OPTIONAL fire condition block (the frozen metric-only condition
  // language). A row that carries one is EVENT-DRIVEN: it fires on a
  // condition, not on a clock.
  condition?: Record<string, unknown>;
  // The SYSTEM IDENTITY key of a system-owned row (never the label). A row
  // carrying it is a daemon-minted system row ⇒ read-only.
  system_key?: string;
}

// Main Schedule entity
export interface Schedule {
  id: string;
  name: string;
  config: ScheduleConfiguration;
  status: ScheduleStatus;
  created_at: string;
  updated_at: string;
  last_run_at?: string;
  next_run_at?: string;

  // ── Row class (the "system schedule row class" contract) ─────────────
  // Who owns the row. 'system' ⇒ the row is read-only (the daemon refuses
  // every write to it) — the FE renders it accordingly.
  owner?: ScheduleOwner;
  // The system IDENTITY key of a system-owned row (never the label).
  system_key?: string | null;
  // The PROTECTION flag: the row is system-owned ⇒ read-only.
  system_owned?: boolean;
  // Human summary of the row's fire CONDITION (condition-driven rows).
  condition_summary?: string;
}

// Schedule execution record
export interface ScheduleExecution {
  id: string;
  schedule_id: string;
  status: ExecutionStatus;
  started_at: string;
  completed_at?: string;
  instance_id?: string;   // Resulting instance from execution
  error?: string;        // Error message if failed
}

// Request types for creating/updating schedules
export interface ScheduleCreateRequest {
  name: string;
  config: ScheduleConfiguration;
}

export interface ScheduleUpdateRequest {
  name?: string;
  config?: Partial<ScheduleConfiguration>;
}

// List response types
export interface ScheduleListResponse {
  schedules: Schedule[];
}

export interface ExecutionListResponse {
  executions: ScheduleExecution[];
}

// Helper Functions

export function isScheduleActive(schedule: Schedule): boolean {
  return schedule.status === 'running';
}

export function getScheduleStatusColor(status: ScheduleStatus): string {
  switch (status) {
    case 'running':
      return '#22C55E'; // green-500
    case 'stopped':
      return '#9CA3AF'; // gray-400
    default:
      return '#9CA3AF'; // gray-400
  }
}

export function getExecutionStatusColor(status: ExecutionStatus): string {
  switch (status) {
    case 'pending':
      return '#9CA3AF'; // gray-400
    case 'running':
      return '#3B82F6'; // blue-500
    case 'completed':
      return '#22C55E'; // green-500
    case 'failed':
      return '#EF4444'; // red-500
    default:
      return '#9CA3AF'; // gray-400
  }
}

export function isExecutionTerminal(status: ExecutionStatus): boolean {
  return status === 'completed' || status === 'failed';
}
