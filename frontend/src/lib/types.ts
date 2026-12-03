export type Severity = "error" | "warning" | "info";

export interface Issue {
  severity: Severity;
  code: string;
  dataset: string;
  message: string;
  row: number | null;
  column: string | null;
  value: string | null;
  suggestion: string | null;
}

export interface DatasetReport {
  key: string;
  title_th: string;
  source: "upload" | "database";
  filename: string | null;
  total_rows: number;
  valid_rows: number;
  errors: number;
  warnings: number;
  infos: number;
}

export interface ValidationReport {
  ok: boolean;
  quality_score: number;
  summary: { errors: number; warnings: number; infos: number; datasets: number; rows: number };
  datasets: DatasetReport[];
  issues: Issue[];
  truncated: boolean;
}

export interface ImportResult {
  committed: boolean;
  rows_imported: number;
  datasets: string[];
  message: string;
  report: ValidationReport;
}

export interface ColumnInfo {
  name: string;
  type: string;
  required: boolean;
  description: string;
  enum: string[];
  min: number | null;
  max: number | null;
  references: string | null;
  example: string;
}

export interface DatasetInfo {
  key: string;
  filename: string;
  title: string;
  title_th: string;
  description: string;
  primary_key: string;
  columns: ColumnInfo[];
  count: number;
}

export interface ImportLog {
  id: number;
  created_at: string;
  source: string;
  datasets: string;
  rows_imported: number;
  errors: number;
  warnings: number;
  status: "success" | "rejected";
}

export interface Dashboard {
  counts: Record<string, number>;
  totals: { periods_required: number; class_slots: number; students: number; seats: number };
  quality_score: number;
  issues: ValidationReport["summary"];
  readiness: { key: string; title_th: string; filename: string; count: number; errors: number; warnings: number; ready: boolean }[];
  teacher_load: { id: string; name: string; department: string; assigned: number; max: number; ratio: number }[];
  room_types: { type: string; rooms: number; seats: number; demand: number; supply: number }[];
  departments: { name: string; teachers: number; subjects: number }[];
  class_load: { id: string; name: string; students: number; periods: number; capacity: number }[];
  week_grid: { days: string[]; periods: number[]; cells: Record<string, { type: string; time: string }> };
  recent_imports: ImportLog[];
}

export interface Health {
  status: "ok";
  app: string;
  version: string;
  database: string;
}

// ---------------------------------------------------------------- Phase 3
export type Role = "admin" | "viewer" | "teacher" | "student";
export interface AccountScope { type: "teacher" | "group"; id: string | null; name: string | null; found: boolean; related_groups?: string[] }
export interface Me {
  user: string;
  username?: string | null;
  role: Role;
  role_th?: string;
  mode: "token" | "dev" | "account";
  account_id?: number | null;
  must_change_password?: boolean;
  scope?: AccountScope | null;
  permissions: Permissions;
}
export interface LoginResult { access_token: string; token_type: string; expires_at: string; me: Me }
export interface Account {
  id: number; username: string; display_name: string; role: Role; role_th: string; teacher_id: string | null; class_id: string | null;
  scope: AccountScope | null; active: boolean; must_change_password: boolean; locked: boolean; locked_until: string | null;
  last_login_at: string | null; created_at: string; created_by: string | null;
  phone?: string | null; email?: string | null; approval?: "pending" | "rejected" | null;
}
export interface UsersData { users: Account[]; teachers: { id: string; name: string }[]; classes: { id: string; name: string }[]; roles: { id: Role; name: string }[] }
export interface Permissions {
  [k: string]: boolean | string[];
  manage_data: boolean; generate_schedule: boolean; apply_ai: boolean; restore_version: boolean; manage_share: boolean;
  view_audit: boolean; manage_users: boolean; export_formats: string[]; analytics_sections: string[];
}
export interface CopilotStatus {
  configured_provider: string;
  gemini_key_configured: boolean;
  gemini_model: string;
  ai_key_configured?: boolean;
  ai_base_url?: string;
  ai_model?: string;
  active_model?: string | null;
  active_provider: string;
  connected: boolean | null;
  message: string;
}
export interface Stage { stage: string; status: "ok" | "failed" | "skipped"; detail: unknown }
export interface InterpItem { label: string; value: string }
export interface Interpretation { title: string; items: InterpItem[]; impact?: string; actions?: string[] }
export interface ConstraintSummary { id: string; type: string; name: string; hard: boolean; weight: number; description: string }
export interface Impact {
  has_current_schedule: boolean;
  violations_in_current: number;
  lessons_affected: number;
  teachers: string[];
  groups: string[];
  rooms: string[];
  text: string;
  constraints: ConstraintSummary[];
  conflict_hints: string[];
}
export interface Change {
  assignment_id: string; subject_id: string; class_id: string;
  from: { day: string; period: number; room_id: string; teacher_id: string } | null;
  to: { day: string; period: number; room_id: string; teacher_id: string } | null;
  fields: string[];
}
export interface SoftRow { constraint_id: string; label: string; weight: number; before?: number | null; after: number; delta?: number | null }
export interface Preview {
  after: { run_id: number; solver_status: string; runtime_seconds: number; hard_passed: boolean; total_score: number; entry_count: number };
  before: { run_id: number; hard_passed_under_new_constraints: boolean; hard_violations: number; soft_score: number } | null;
  hard_constraint_status: { constraint_id: string; label: string; passed: boolean; violations: number; dynamic?: boolean }[];
  soft_scores: SoftRow[];
  score_delta?: number;
  diff: { changes: Change[]; summary: { changed: number; moved_slot: number; room_changed: number; teacher_changed: number; unchanged: number; lessons_after: number; teachers_affected: string[]; groups_affected: string[] } };
}
export interface Proposal {
  id: number;
  status: "draft" | "solving" | "ready" | "failed" | "applied" | "rejected" | "stale";
  summary: string | null;
  source: string;
  can_apply: boolean;
  error: { code: string; message?: string; solver_status?: string; diagnostics?: { solver_message?: string; proven_conflicts?: { message: string }[]; certain_causes?: { message: string }[] } } | null;
  impact?: Impact;
  preview?: Preview | null;
}
export interface ChatResponse {
  interaction_id: number;
  conversation_id: string;
  status: "answered" | "proposal_draft" | "clarify" | "rejected" | "error" | "no_schedule" | "out_of_scope";
  message: string;
  intent: string | null;
  provider: { name: string; model: string | null };
  provider_note?: string | null;
  stages: Stage[];
  error: { code: string; message: string; details: string[] } | null;
  interpretation?: Interpretation;
  proposal?: Proposal;
  analysis?: Record<string, unknown>;
  explanation_by?: string;
}
export interface VersionInfo { id: number; version_no: number; run_id: number; created_by: string; source: string; is_current: boolean; total_score: number | null; note: string | null; created_at: string }
export interface DynamicConstraintRow { id: string; type: string; description: string | null; hard: boolean; source: string; created_by: string | null; valid: boolean }
export interface Grid { [slot: string]: { subject_id: string; room_id: string; teacher_id: string } }
export interface ProposalEntries { before: Record<string, Grid>; after: Record<string, Grid> }

/** POST /import/autofix — repaired files, every change made, and the errors left for a person (with the reason). */
export interface AutoFix { dataset: string; filename: string; row: number | null; column: string | null; before: string; after: string; reason: string }
export interface AutofixResult {
  fixes: AutoFix[];
  before: ValidationReport["summary"];
  report: ValidationReport;
  manual: ManualIssue[];
  files: { filename: string; content: string }[];
  /** every row of every file with its line number, so the page can show and edit all of them */
  tables: EditTable[];
}
export interface EditTable { dataset: string; filename: string; columns: string[]; rows: { line: number; values: Record<string, string> }[]; truncated: boolean }

/** A file row a person can edit to fix an error left over by auto-fix (line = line in the file as sent). */
export interface FixRow { dataset: string; filename: string; line: number; values: Record<string, string>; focus: string | null }
export interface FixSuggestion { filename: string; line: number; set: Record<string, string>; label: string }
export type ManualIssue = Issue & { reason: string; rows: FixRow[]; suggestions: FixSuggestion[]; guidance: string[] };
export type FixEdit = { filename: string; line: number; column: string; value: string } | { filename: string; line: number; delete: true };
