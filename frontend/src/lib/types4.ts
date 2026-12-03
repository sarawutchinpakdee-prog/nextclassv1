import type { AccountScope } from "./types";
// Phase 4 types — mirror backend/app/routers/phase4.py
import type { Permissions } from "./types";

export type CourseType = "theory" | "practical";
export interface Entry {
  id: string;
  assignment_id: string;
  slot_id: string;
  day: string;
  period: number;
  start_time: string;
  end_time: string;
  subject_id: string;
  subject_name: string;
  department: string;
  course_type: CourseType;
  class_id: string;
  class_name: string;
  teacher_id: string;
  teacher_name: string;
  room_id: string;
  room_name: string;
  room_type: string;
  building: string;
}
export interface Slot { slot_id: string; day: string; period: number; start_time: string; end_time: string; slot_type: string }
export interface Opt { id: string; name: string }
export interface Options { groups: Opt[]; teachers: Opt[]; rooms: Opt[]; subjects: Opt[]; course_types: Opt[] }
export interface VersionRef { run_id: number; version_id: number | null; version_no: number | null; is_current: boolean; total_score: number | null; solver_status: string | null; created_at: string }
export interface TimetableData extends VersionRef {
  entries: Entry[]; total: number; filtered: boolean; days: string[]; periods: number[]; slots: Slot[]; options: Options;
  scope?: AccountScope | null;
  /** subject_id -> palette key (lib/subjectColors.ts) */
  subject_colors?: Record<string, string>;
  /** substitute teaching in the next 14 days (current timetable only) */
  substitutions?: Substitution[];
  sheet?: SheetInfo;
}
/** Header of the printed-style timetable sheet — mirrors backend/app/sheet.py */
export interface SheetSettings { school_name: string; term: string; logo: string; assembly_label: string; assembly_time: string }
export interface SheetInfo {
  settings: SheetSettings;
  subjects: Record<string, { credits: string; periods_per_week: number }>;
  groups: Record<string, { grade_level: string; student_count: number; homeroom_teacher_id: string; homeroom_teacher_name: string }>;
  teachers: Record<string, { department: string }>;
}
export interface SubjectColors { colors: Record<string, string>; custom: string[]; palette: string[] }
export interface RunSel { version_id?: number | null; run_id?: number | null }

export interface FilterState {
  groups: string[]; teachers: string[]; rooms: string[]; subjects: string[]; days: string[]; periods: number[];
  course_types: string[]; q: string;
}
export type ExportFormat = "csv" | "xlsx" | "pdf";
export type ExportView = "full" | "group" | "teacher" | "room" | "raw";

export interface Activity { at: string; kind: "audit" | "import" | "run"; action: string; title: string; user: string | null; outcome: string }
export interface WorkloadRow { id: string; name: string; periods: number; max: number; load_pct: number }
export interface RoomTypeUse { type: string; rooms: number; uses: number; available: number; utilization: number }
export interface Overview {
  counts: Record<string, number>;
  has_dataset: boolean;
  dataset: null | { fingerprint: string; quality_score: number; issues: { errors: number; warnings: number; infos: number }; ok: boolean; required_periods: number; class_slots: number; last_import: { at: string; source: string; rows: number } | null };
  schedule: null | (VersionRef & {
    implicit: boolean; hard_passed: boolean | null; scheduled_periods: number; required_periods: number; completion_pct: number;
    dataset_changed: boolean; per_day: Record<string, number>; course_types: Record<CourseType, number>;
    workload: WorkloadRow[] | null; workload_distribution: { range: string; teachers: number }[];
    workload_summary: { mean: number; stdev: number; min: number; max: number; workload_balance: number; teaching: number; teachers: number; over_max: number };
    room_utilization: { overall: number; by_type: RoomTypeUse[]; most_used: RoomRow[]; unused: number };
    compactness: number; group_gaps: number;
  });
  latest_run: null | { id: number; state: string; solver_status: string | null; schedule_status: string | null; created_at: string; total_score: number | null };
  versions: number;
  share_links_active: number | null;
  recent_activity: Activity[];
  permissions: Permissions;
  role: string;
}

export interface GroupRow { id: string; name: string; periods_week: number; hours_week: number; per_day: Record<string, number>; heaviest_day: string | null; heaviest_day_periods: number; lightest_day: string | null; free_slots: number; gaps: number; gap_detail: { day: string; gaps: number; free_periods: number[] }[]; compactness: number; balance: number }
export interface TeacherRow { id: string; name: string; department: string; periods_week: number; hours_week: number; max_periods_week: number; load_pct: number; per_day: Record<string, number>; max_per_day: number; max_consecutive: number; gaps: number; free_periods: number; teaching_days: number; balance: number | null; groups: number; subjects: number }
export interface RoomRow { id: string; name: string; room_type: string; building: string; capacity: number; uses: number; utilization: number; per_day: Record<string, number> }
export interface AnalyticsData extends VersionRef {
  allowed_sections: string[];
  group: null | { days: string[]; capacity_per_week: number; groups: GroupRow[]; summary: { groups: number; total_gaps: number; avg_periods_week: number; compactness: number; groups_with_gaps: number } };
  teacher: null | { days: string[]; teachers: TeacherRow[]; distribution: { range: string; teachers: number }[]; summary: { teachers: number; teaching: number; mean: number; stdev: number; min: number; max: number; workload_balance: number; daily_balance: number; over_max: number; total_gaps: number; max_consecutive: number } };
  room: null | { days: string[]; periods: number[]; capacity_per_room: number; rooms: RoomRow[]; heatmap: Record<string, Record<string, number>>; room_count: number; by_type: RoomTypeUse[]; most_used: RoomRow[]; least_used: RoomRow[]; unused: string[]; summary: { rooms: number; uses: number; utilization: number; peak: [string, string, number] | null } };
  quality: null | {
    hard_passed: boolean | null; hard_checks: { id: string; label: string; passed: boolean; violations: number }[];
    soft_scores: { id: string; label: string; score: number; weight: number; penalty: number }[];
    total_score: number | null; soft_score: number | null; compactness: number;
    gap_analysis: { group_gaps: number; groups_with_gaps: number; teacher_gaps: number };
    workload_balance: number; daily_balance: number; solver_status: string | null; runtime_seconds: number | null;
    metrics: { constraint_satisfaction?: { pct: number; hard_passed: number; hard_total: number }; teacher_workload_balance?: number; student_gap_score?: number; schedule_compactness?: number; practical_block_quality?: number; room_utilization?: { pct: number } };
  };
}

export interface HistVersion {
  id: number; version_no: number; run_id: number; created_at: string; created_by: string; source: string; note: string | null;
  proposal_id: number | null; parent_version_id: number | null; is_current: boolean; total_score: number | null;
  solver_status: string | null; hard_passed: boolean | null; runtime_seconds: number | null; entries: number; snapshot_available: boolean;
  constraint_summary: { hard_checks: number; hard_passed: number; dynamic: number; dynamic_hard: number; dynamic_soft: number };
}
export interface RunRow { id: number; state: string; solver_status: string | null; schedule_status: string | null; total_score: number | null; created_at: string; runtime_seconds: number | null; message: string | null; in_version: boolean }
export interface HistoryData { current_version_id: number | null; can_undo: boolean; versions: HistVersion[]; runs: RunRow[]; permissions: { restore: boolean; generate: boolean } }
export interface VersionDetail extends HistVersion {
  hard_checks: { id: string; label: string; passed: boolean; violations: number }[];
  soft_scores: { id: string; label: string; score: number; weight: number }[];
  constraints: { id: string; type: string; label?: string; hard?: boolean }[];
  snapshot: { entries: number; groups: number; teachers: number; rooms: number; per_day: Record<string, number> };
}
export interface Loc { day: string; period: number; slot_id: string; room_id: string; teacher_id: string; teacher_name?: string; room_name?: string }
export interface Change { assignment_id: string; subject_id: string; subject_name: string; class_id: string; class_name: string; from: Loc | null; to: Loc | null; fields: string[] }
export interface CompareData {
  a: HistVersion; b: HistVersion; score_delta: number | null; same_snapshot: boolean;
  diff: { changes: Change[]; summary: { lessons_before: number; lessons_after: number; changed: number; moved_slot: number; room_changed: number; teacher_changed: number; unchanged: number; teachers_affected: string[]; groups_affected: string[] } };
  constraints: { added: { id: string; type: string; label?: string }[]; removed: { id: string; type: string; label?: string }[] };
}

export interface ShareLink {
  id: number; token: string; path: string; scope_type: "group" | "teacher" | "room" | "all"; scope_id: string | null; scope_name: string | null;
  label: string | null; allow_export: boolean; state: "active" | "revoked" | "expired"; pinned_version_no: number | null;
  created_by: string; created_at: string; expires_at: string | null; revoked_at: string | null; access_count: number; last_accessed_at: string | null;
}
export interface ShareCreate { scope_type: ShareLink["scope_type"]; scope_id: string | null; label: string | null; expires_in_days: number | null; never_expires: boolean; allow_export: boolean; pin_current_version: boolean }
export interface PublicData {
  link: { scope_type: ShareLink["scope_type"]; scope_id: string | null; scope_name: string | null; label: string | null; allow_export: boolean; expires_at: string | null };
  version_no: number | null; updated_at: string; entries: Entry[]; total: number; days: string[]; periods: number[]; slots: Slot[]; options: Options; read_only: true;
  subject_colors?: Record<string, string>;
  sheet?: SheetInfo;
}

// ---- Manual edit (drag & drop / swap) — mirrors backend/app/manual_edit.py
export interface Placement { entry_id: string; slot_id: string; room_id?: string | null }
export interface EditViolation { constraint_id: string; severity: string; description: string; day: string | null; period: number | null; entry_ids: string[] }
export interface EditChange {
  assignment_id: string; subject_id: string; class_id: string; fields: string[];
  from: { day: string; period: number; slot_id: string; room_id: string; teacher_id: string } | null;
  to: { day: string; period: number; slot_id: string; room_id: string; teacher_id: string } | null;
}
export interface EditCheck {
  ok: boolean; base_version_id: number | null; base_run_id: number; placements: Placement[];
  diff: { changes: EditChange[]; summary: { changed: number; moved_slot: number; room_changed: number } };
  violations: EditViolation[]; hard_violation_count: number; score_before: number; score_after: number; score_delta: number;
}
export interface EditTarget { status: "ok" | "conflict" | "current"; mode?: "move" | "swap"; partner?: string | null; room_id?: string; room_name?: string; room_changed?: boolean; reasons?: { constraint_id: string; description: string }[] }
export interface EditTargets { entry_id: string; slots: Record<string, EditTarget> }

// ---- Teacher change requests — mirrors backend/app/change_requests.py
export type RequestStatus = "pending" | "approved" | "rejected" | "cancelled";
export interface ReqSlot { slot_id: string; day: string | null; period: number | null; label: string; time: string; room_id: string; room_name: string }
export interface ChangeRequest {
  id: number; created_at: string; status: RequestStatus; requested_by: string; teacher_id: string; teacher_name: string;
  subject_id: string; subject_name: string; class_id: string; class_name: string; entry_id: string;
  from: ReqSlot; to: ReqSlot; swap_entry_id: string | null; reason: string;
  check: { ok: boolean; violations: EditViolation[]; score_delta: number } | null;
  decided_by: string | null; decided_at: string | null; decision_note: string | null; applied_version_id: number | null;
}
export interface ChangeRequestList { requests: ChangeRequest[]; counts: Record<RequestStatus, number>; can_decide: boolean; can_request: boolean }
export interface RequestCheck extends EditCheck { swap_entry_id: string | null; to_room_id: string | null }

// ---- Teacher leave & substitute teaching — mirrors backend/app/substitutions.py
export interface Substitution {
  id: number; leave_id: number; date: string; slot_id: string; day: string; period: number; start_time: string; end_time: string;
  entry_id: string; assignment_id: string; subject_id: string; subject_name: string; class_id: string; class_name: string;
  room_id: string; room_name: string; original_teacher_id: string; original_teacher_name: string;
  substitute_teacher_id: string | null; substitute_teacher_name: string | null; status: "open" | "confirmed" | "cancelled";
  note: string | null; confirmed_by: string | null; confirmed_at: string | null;
  /** set when this substitution no longer fits the current timetable (lesson moved, substitute now busy) */
  conflict?: string | null;
}
export interface Leave {
  id: number; teacher_id: string; teacher_name: string; date: string; day: string; periods: number[] | null; reason: string | null;
  status: "active" | "cancelled"; created_by: string; created_at: string; substitutions: Substitution[]; open: number; confirmed: number;
  conflicts?: number; reopened?: number[];
}
export interface LeaveList { start: string; end: string; today: string; leaves: Leave[]; open: number; conflicts?: number; teachers: Opt[]; periods: number[] }
export interface SubCandidate { teacher_id: string; teacher_name: string; department: string; score: number; reasons: string[]; day_periods: number; week_substitutions: number; over_weekly_max: boolean }

/** GET /schedules/breaks — "break" = a break on every day, "mixed" = on some days only. */
export interface BreakPeriod { period: number; start_time: string; end_time: string; state: "break" | "mixed" | "class"; activity: boolean }
export interface SolverPrefs {
  max_consecutive_periods: number; max_consecutive_theory: number; strict_special_rooms: boolean;
  spread_subjects: boolean; reduce_student_gaps: boolean; reduce_teacher_gaps: boolean; balance_teacher_day: boolean;
  balance_teacher_load: boolean; practice_blocks: boolean; fewer_room_changes: boolean; room_fit: boolean; short_days: boolean; subject_blocks: boolean; ignore_joint_capacity: boolean; no_student_gaps: boolean; auto_joint: boolean;
  method: "fast" | "balanced" | "thorough";
  time_limit_seconds: number; random_seed: number | null; num_workers: number | null;
}
export interface SolverSettingsData { prefs: SolverPrefs; configured: boolean; hard_constraints: { id: string; label: string }[] }
export interface BreakInfo { periods: BreakPeriod[]; max_consecutive_periods: number }

/** POST /manual-edit/suggest — how = "room" (free room, same period) | "move" (nearest free period) | "revert". */
export interface EditPos { slot_id: string; day: string; period: number; room_id: string; room_name: string }
export interface EditSuggest {
  ok: boolean;
  changes: { entry_id: string; subject_id: string; class_id: string; how: "room" | "move" | "revert"; from: EditPos; to: EditPos }[];
  placements: { entry_id: string; slot_id: string; room_id: string; room_name: string }[];
}
