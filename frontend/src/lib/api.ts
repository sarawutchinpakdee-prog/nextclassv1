import { filtersToParams } from "./timetable";
import type {
  AnalyticsData, CompareData, ExportFormat, ExportView, FilterState, HistoryData, HistVersion, Overview, PublicData, RunSel,
  ShareCreate, ShareLink, SheetSettings, SolverPrefs, SolverSettingsData, SubjectColors, TimetableData, VersionDetail, Placement, EditCheck, EditTargets,
  ChangeRequest, ChangeRequestList, RequestCheck, Leave, LeaveList, SubCandidate, Substitution, BreakInfo, EditSuggest,
} from "./types4";
import type {
  ChatResponse, CopilotStatus, Dashboard, DatasetInfo, DynamicConstraintRow, Health, ImportLog, ImportResult, Me, Proposal,
  ProposalEntries, Role, ValidationReport, VersionInfo, Account, LoginResult, UsersData, AutofixResult, FixEdit,
} from "./types";

// Access: after login the backend gets "Authorization: Bearer <login token>" (user accounts). Before any account
// exists (local development only) the backend reads X-Role instead. The UI only mirrors the permissions - the backend
// enforces them on every request.
const AUTH_KEY = "nextclass.auth";
export interface AuthState { role: "admin" | "viewer"; token: string; user: string }
export type LoginAs = "admin" | "teacher" | "student";
export function getAuth(): AuthState {
  try {
    const v = JSON.parse(localStorage.getItem(AUTH_KEY) || "null");
    if (v && typeof v === "object") return { role: v.role === "viewer" ? "viewer" : "admin", token: typeof v.token === "string" ? v.token : "", user: v.user || v.role || "admin" };
  } catch { /* ignore */ }
  return { role: "admin", token: "", user: "admin" };
}
export function setAuth(a: AuthState) {
  try { localStorage.setItem(AUTH_KEY, JSON.stringify(a)); } catch { /* ignore */ }
  window.dispatchEvent(new Event("nextclass-auth"));
}
export function setToken(token: string) { setAuth({ ...getAuth(), token }); }
export function clearToken() { if (getAuth().token) setToken(""); }
function authHeaders(): Record<string, string> {
  const a = getAuth();
  if (a.token) return { Authorization: `Bearer ${a.token}` };
  return { "X-Role": a.role, "X-User": a.user || a.role };
}

export type SampleVariant = "clean" | "with_errors" | "small" | "medium" | "large";
const BASE = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, "") || "";
export const API_ROOT = `${BASE}/api`;

export class ApiError extends Error {
  constructor(public status: number, message: string, public code?: string) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_ROOT}${path}`, { ...init, headers: { ...authHeaders(), ...(init?.headers as Record<string, string> | undefined) } });
  } catch {
    // Hosted API (Render free) sleeps after 15 idle minutes and needs about a minute to wake up.
    throw new ApiError(0, BASE ? "เชื่อมต่อเซิร์ฟเวอร์ไม่ได้ (เซิร์ฟเวอร์อาจกำลังเปิดเครื่อง รอประมาณ 1 นาทีแล้วลองใหม่)"
      : "เชื่อมต่อ Backend ไม่ได้ (ตรวจสอบว่าเปิด FastAPI ที่พอร์ต 8000)");
  }
  if (!res.ok) {
    let detail = res.statusText;
    let code: string | undefined;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : body.detail?.message ?? JSON.stringify(body.detail);
      code = typeof body.detail === "object" && body.detail ? body.detail.code : undefined;
    } catch {
      /* ignore */
    }
    if (res.status === 401 && getAuth().token && !path.startsWith("/auth/login")) clearToken();
    throw new ApiError(res.status, detail, code);
  }
  return res.json() as Promise<T>;
}

function json(body: unknown, method = "POST"): RequestInit {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

function form(files: File[]): FormData {
  const fd = new FormData();
  files.forEach((f) => fd.append("files", f, f.name));
  return fd;
}

export const api = {
  health: () => request<Health>("/health"),
  dashboard: () => request<Dashboard>("/dashboard"),
  datasets: () => request<DatasetInfo[]>("/datasets"),
  rows: (key: string, q = "", limit = 500) =>
    request<{ key: string; total: number; rows: Record<string, unknown>[] }>(
      `/datasets/${key}?limit=${limit}${q ? `&q=${encodeURIComponent(q)}` : ""}`,
    ),
  validateFiles: (files: File[]) => request<ValidationReport>("/import/validate", { method: "POST", body: form(files) }),
  /** Repair what is clear in the files and validate again (nothing is saved). */
  convertFiles: (files: File[]) => request<{ files: { filename: string; content: string }[] }>("/import/convert", { method: "POST", body: form(files) }),
  autofixFiles: (files: File[]) => request<AutofixResult>("/import/autofix", { method: "POST", body: form(files) }),
  /** Apply a person's own fixes (set a cell / delete a row) and validate again (nothing is saved). */
  editFiles: (files: File[], edits: FixEdit[]) => {
    const fd = form(files);
    fd.append("edits", JSON.stringify(edits));
    return request<AutofixResult>("/import/edit", { method: "POST", body: fd });
  },
  importFiles: (files: File[]) => request<ImportResult>("/import/commit", { method: "POST", body: form(files) }),
  loadSample: () => request<ImportResult>("/sample/load", { method: "POST" }),
  clear: () => request<{ cleared: boolean }>("/data", { method: "DELETE" }),
  validation: () => request<ValidationReport>("/validation"),
  history: () => request<ImportLog[]>("/import/history"),
  sampleWorkbookUrl: (variant: "template" | "clean" | "small" | "medium" | "large") => `${API_ROOT}/sample/workbook/${variant}`,
  sampleFile: async (variant: SampleVariant, key: string, filename: string): Promise<File> => {
    const res = await fetch(`${API_ROOT}/sample/files/${variant}/${key}`);
    if (!res.ok) throw new ApiError(res.status, `โหลด ${filename} ไม่ได้`);
    return new File([await res.blob()], filename, { type: "text/csv" });
  },
  // ---- Individual students (optional data)
  studentsCheck: (files: File[]) => request<StudentCheck>("/students/check", { method: "POST", body: form(files) }),
  studentsImport: (files: File[]) => request<StudentCheck & { committed: boolean; message: string }>("/students/import", { method: "POST", body: form(files) }),
  students: (q = "") => request<StudentOverview>(`/students?q=${encodeURIComponent(q)}`),
  studentTimetable: (id: string) => request<StudentTimetable>(`/students/${encodeURIComponent(id)}/timetable`),
  studentTimetableCsv: (id: string) => downloadBlob(`${API_ROOT}/students/${encodeURIComponent(id)}/timetable.csv`, true),
  studentSample: async (size: "small" | "medium" | "large", kind: "students" | "enrollments"): Promise<File> => {
    const res = await fetch(`${API_ROOT}/students/sample/${size}/${kind}`, { headers: authHeaders() });
    if (!res.ok) throw new ApiError(res.status, `โหลด ${kind}.csv ไม่ได้`);
    return new File([await res.blob()], `${kind}.csv`, { type: "text/csv" });
  },
  // ---- Accounts
  login: (username: string, password: string, login_as?: LoginAs) =>
    request<LoginResult>("/auth/login", json({ username, password, login_as })),
  logout: () => request<{ logged_out: boolean }>("/auth/logout", { method: "POST" }),
  setupStatus: () => request<{ needs_setup: boolean; allowed: boolean }>("/auth/setup"),
  setupFirstAdmin: (username: string, display_name: string, password: string) =>
    request<LoginResult>("/auth/setup", json({ username, display_name, password })),
  registerOptions: () => request<{ enabled: boolean; classes: { id: string; name: string }[] }>("/auth/register"),
  /** Self-registration. A student is signed in at once (status "active" + token); a teacher waits for an Admin ("pending"). */
  register: (body: { role: "teacher" | "student"; first_name: string; last_name: string; phone: string; email: string; password: string; class_id?: string | null }) =>
    request<{ status: "active" | "pending"; username: string } & Partial<LoginResult>>("/auth/register", json(body)),
  approveUser: (id: number, teacher_id: string) => request<Account>(`/users/${id}/approve`, json({ teacher_id })),
  rejectUser: (id: number) => request<Account>(`/users/${id}/reject`, { method: "POST" }),
  changePassword: (current_password: string, new_password: string) =>
    request<LoginResult>("/auth/change-password", json({ current_password, new_password })),
  users: () => request<UsersData>("/users"),
  createUser: (body: { username: string; display_name: string; role: Role; teacher_id?: string | null; class_id?: string | null; password?: string | null }) =>
    request<{ user: Account; temporary_password: string | null }>("/users", json(body)),
  updateUser: (id: number, body: Partial<{ display_name: string; role: Role; teacher_id: string | null; class_id: string | null; active: boolean }>) =>
    request<Account>(`/users/${id}`, json(body, "PATCH")),
  /** Admin sets another account's password: no body = generate a temporary one (shown once). */
  resetPassword: (id: number, body: { password?: string; must_change?: boolean } = {}) =>
    request<{ user: Account; temporary_password: string | null }>(`/users/${id}/reset-password`, json(body)),
  unlockUser: (id: number) => request<Account>(`/users/${id}/unlock`, { method: "POST" }),
  // ---- Phase 3
  me: () => request<Me>("/auth/me"),
  copilotStatus: (probe = false) => request<CopilotStatus>(`/copilot/status${probe ? "?probe=true" : ""}`),
  suggestions: () => request<{ label: string; mutates: boolean }[]>("/copilot/suggestions"),
  chat: (message: string, conversation_id: string | null) =>
    request<ChatResponse>("/copilot/chat", json({ message, conversation_id })),
  /** Ask about an attached file (CSV / Excel / PDF / image). Staff only. */
  chatFile: (message: string, conversation_id: string | null, file: File) => {
    const fd = new FormData();
    fd.append("message", message);
    if (conversation_id) fd.append("conversation_id", conversation_id);
    fd.append("file", file, file.name);
    return request<ChatResponse>("/copilot/chat-file", { method: "POST", body: fd });
  },
  proposal: (id: number) => request<Proposal>(`/proposals/${id}`),
  preview: (id: number) => request<Proposal>(`/proposals/${id}/preview`, json({})),
  apply: (id: number) => request<{ applied: boolean; version_no: number }>(`/proposals/${id}/apply`, { method: "POST" }),
  reject: (id: number) => request<Proposal>(`/proposals/${id}/reject`, json({})),
  proposalEntries: (id: number, key: string) => request<ProposalEntries>(`/proposals/${id}/entries?view=class&key=${encodeURIComponent(key)}`),
  versions: () => request<{ current: VersionInfo | null; implicit_current: boolean; current_run_id: number | null; versions: VersionInfo[] }>("/versions"),
  adopt: (run_id: number) => request<VersionInfo>("/versions/adopt", json({ run_id })),
  undo: () => request<VersionInfo>("/versions/undo", { method: "POST" }),
  dynamicConstraints: () => request<DynamicConstraintRow[]>("/constraints/dynamic"),
  // ---- Phase 4
  overview: () => request<Overview>("/overview"),
  timetable: (sel: RunSel = {}) => request<TimetableData>(`/timetable${selQS(sel)}`),
  subjectColors: () => request<SubjectColors>("/subject-colors"),
  setSubjectColor: (subjectId: string, color: string | null) =>
    request<SubjectColors>(`/subject-colors/${encodeURIComponent(subjectId)}`, json({ color }, "PUT")),
  sheetSettings: () => request<SheetSettings>("/sheet-settings"),
  setSheetSettings: (v: Partial<SheetSettings>) => request<SheetSettings>("/sheet-settings", json(v, "PUT")),
  analytics: (sel: RunSel = {}) => request<AnalyticsData>(`/analytics${selQS(sel)}`),
  historyList: () => request<HistoryData>("/history"),
  historyDetail: (id: number) => request<VersionDetail>(`/history/${id}`),
  compare: (a: number, b: number) => request<CompareData>(`/history/compare?a=${a}&b=${b}`),
  clearPreview: () => request<{ runs: number; entries: number; versions: number; proposals: number; pinned_links: number; running: number; phrase: string }>("/history/clear-preview"),
  clearAll: (confirm: string) => request<{ cleared: { runs: number; entries: number; versions: number; proposals: number; pinned_links: number } }>("/history/clear", json({ confirm })),
  deleteVersion: (id: number) => request<{ deleted: number; version_no: number; run_deleted: boolean }>(`/history/${id}`, { method: "DELETE" }),
  deleteRun: (id: number) => request<{ deleted: number }>(`/schedules/${id}`, { method: "DELETE" }),
  restore: (id: number, note?: string) => request<HistVersion>(`/history/${id}/restore`, json({ confirm: true, note: note || null })),
  /** Periods with their times and break state, asked before generating. */
  breaks: () => request<BreakInfo>("/schedules/breaks"),
  setBreaks: (breaks: Record<number, boolean>) => request<BreakInfo>("/schedules/breaks", json({ breaks }, "PUT")),
  solverSettings: () => request<SolverSettingsData>("/schedules/settings"),
  setSolverSettings: (prefs: SolverPrefs) => request<SolverSettingsData>("/schedules/settings", json(prefs, "PUT")),
  recommendedTime: () => request<{ seconds: number; periods: number; groups: number; size: string; reason: string }>("/schedules/recommended-time"),
  generate: (body: Record<string, unknown> = {}) => request<{ schedule_id: number; state: string; time_limit_seconds?: number; time_reason?: string | null }>("/schedules/generate", json(body)),
  cancelRun: (id: number) => request<{ schedule_id: number; state: string }>(`/schedules/${id}/cancel`, { method: "POST" }),
  runStatus: (id: number) => request<{ schedule_id: number; state: string; solver_status: string | null; schedule_status: string | null; message: string | null; time_limit_seconds?: number | null; elapsed_seconds?: number | null }>(`/schedules/${id}/status`),
  // ---- Manual edit (drag & drop / swap)
  editCheck: (placements: Placement[], base_version_id: number | null) =>
    request<EditCheck>("/manual-edit/check", json({ placements, base_version_id })),
  editTargets: (entry_id: string, placements: Placement[], base_version_id: number | null) =>
    request<EditTargets>("/manual-edit/targets", json({ entry_id, placements, base_version_id })),
  /** Suggested fix for the conflicts the edits caused (free room / nearest free period / back where it was). */
  editSuggest: (placements: Placement[], base_version_id: number | null) =>
    request<EditSuggest>("/manual-edit/suggest", json({ placements, base_version_id })),
  editApply: (placements: Placement[], base_version_id: number | null, note?: string) =>
    request<{ version_id: number; version_no: number; changes: number }>("/manual-edit/apply", json({ placements, base_version_id, note: note || null })),
  // ---- Teacher change requests
  changeRequests: (status?: string) => request<ChangeRequestList>(`/change-requests${status ? `?status=${status}` : ""}`),
  requestOptions: (entry_id: string) => request<EditTargets>(`/change-requests/options?entry_id=${encodeURIComponent(entry_id)}`),
  requestCheck: (entry_id: string, to_slot_id: string, to_room_id?: string | null) =>
    request<RequestCheck>("/change-requests/check", json({ entry_id, to_slot_id, to_room_id: to_room_id || null })),
  requestCreate: (entry_id: string, to_slot_id: string, reason: string, to_room_id?: string | null) =>
    request<ChangeRequest>("/change-requests", json({ entry_id, to_slot_id, reason, to_room_id: to_room_id || null })),
  requestCancel: (id: number) => request<ChangeRequest>(`/change-requests/${id}/cancel`, { method: "POST" }),
  requestApprove: (id: number, note?: string, useSuggestion = false) =>
    request<ChangeRequest & { version_no: number }>(`/change-requests/${id}/approve`, json({ note: note || null, use_suggestion: useSuggestion })),
  /** A request that now clashes: the suggested fix (free room / nearest free period). */
  requestSuggest: (id: number) => request<EditSuggest & { usable: boolean; to: EditSuggest["placements"][number] | null }>(`/change-requests/${id}/suggest`, { method: "POST" }),
  requestReject: (id: number, note?: string) => request<ChangeRequest>(`/change-requests/${id}/reject`, json({ note: note || null })),
  // ---- Teacher leave & substitute teaching
  leaves: () => request<LeaveList>("/substitutions/leaves"),
  leaveCreate: (body: { teacher_id: string; date: string; periods: number[] | null; reason: string | null }) =>
    request<Leave>("/substitutions/leaves", json(body)),
  leaveCancel: (id: number) => request<Leave>(`/substitutions/leaves/${id}/cancel`, { method: "POST" }),
  subSuggestions: (id: number) => request<{ substitution: Substitution; candidates: SubCandidate[] }>(`/substitutions/${id}/suggestions`),
  subAssign: (id: number, teacher_id: string, note?: string) => request<Substitution>(`/substitutions/${id}/assign`, json({ teacher_id, note: note || null })),
  subUnassign: (id: number) => request<Substitution>(`/substitutions/${id}/unassign`, { method: "POST" }),
  shareList: () => request<ShareLink[]>("/share"),
  shareCreate: (body: ShareCreate) => request<ShareLink>("/share", json(body)),
  shareRevoke: (id: number) => request<ShareLink>(`/share/${id}/revoke`, { method: "POST" }),
  publicView: (token: string) => publicRequest<PublicData>(`/public/${encodeURIComponent(token)}`),
  /** Download an export with the same filter parameters as the timetable (sent with auth headers, saved as a file). */
  exportFile: (fmt: ExportFormat, view: ExportView, filters: FilterState, sel: RunSel = {}) =>
    downloadBlob(`${API_ROOT}/export/${fmt}?${exportQS(view, filters, sel)}`, true),
  publicExport: (token: string, fmt: ExportFormat, filters: FilterState) =>
    downloadBlob(`${API_ROOT}/public/${encodeURIComponent(token)}/export/${fmt}?${exportQS("full", filters, {})}`, false),
  datasetExport: (key: string) => downloadBlob(`${API_ROOT}/datasets/${key}/export`, true),
  templateUrl: (key: string) => `${API_ROOT}/datasets/${key}/template`,
  exportUrl: (key: string) => `${API_ROOT}/datasets/${key}/export`,
};

function selQS(sel: RunSel): string {
  const p = new URLSearchParams();
  if (sel.version_id != null) p.set("version_id", String(sel.version_id));
  if (sel.run_id != null) p.set("run_id", String(sel.run_id));
  const s = p.toString();
  return s ? `?${s}` : "";
}

function exportQS(view: ExportView, filters: FilterState, sel: RunSel): string {
  const p = filtersToParams(filters);
  p.set("view", view);
  if (sel.version_id != null) p.set("version_id", String(sel.version_id));
  return p.toString();
}

/** Public viewer requests never carry role headers or tokens. */
async function publicRequest<T>(path: string): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_ROOT}${path}`);
  } catch {
    throw new ApiError(0, "เชื่อมต่อเซิร์ฟเวอร์ไม่ได้ ตรวจสอบอินเทอร์เน็ตแล้วลองใหม่");
  }
  if (!res.ok) {
    let msg = res.statusText;
    let code: string | undefined;
    try { const b = await res.json(); msg = b.detail?.message ?? b.detail ?? msg; code = b.detail?.code; } catch { /* ignore */ }
    throw new ApiError(res.status, msg, code);
  }
  return res.json() as Promise<T>;
}

async function downloadBlob(url: string, withAuth: boolean): Promise<{ filename: string; rows: number | null }> {
  let res: Response;
  try {
    res = await fetch(url, withAuth ? { headers: authHeaders() } : undefined);
  } catch {
    throw new ApiError(0, "เชื่อมต่อ Backend ไม่ได้");
  }
  if (!res.ok) {
    let msg = res.statusText;
    try { const b = await res.json(); msg = typeof b.detail === "string" ? b.detail : b.detail?.message ?? msg; } catch { /* ignore */ }
    throw new ApiError(res.status, msg);
  }
  const cd = res.headers.get("Content-Disposition") || "";
  const m = /filename\*=UTF-8''([^;]+)/i.exec(cd) || /filename="([^"]+)"/i.exec(cd);
  const filename = m ? decodeURIComponent(m[1]) : "next-class-export";
  const blob = await res.blob();
  const href = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = href;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(href), 4000);
  const rows = res.headers.get("X-Export-Rows");
  return { filename, rows: rows ? Number(rows) : null };
}

export interface StudentIssue { severity: "error" | "warning"; file: string; row: number; message: string }
export interface StudentCheck { ok: boolean; errors: number; warnings: number; students: number; enrollments: number; issues: StudentIssue[] }
export interface StudentRow { student_id: string; name: string; class_id: string; class_name: string; periods: number; extra_subjects: number; clashes: number }
export interface StudentOverview { total: number; with_enrollments: number; students_with_clashes: number; run_id: number | null; students: StudentRow[] }
export interface StudentLesson { slot_id: string; day: string; period: number; start_time: string; end_time: string; subject_id: string; subject_name: string;
  class_id: string; class_name: string; teacher_name: string; room_name: string; source: "group" | "enrolled" }
export interface StudentTimetable {
  student: { student_id: string; name: string; class_id: string; class_name: string };
  enrollments: { subject_id: string; section_class_id: string }[];
  run_id: number | null; entries: StudentLesson[];
  clashes: { slot_id: string; day: string; period: number; lessons: string[] }[];
}
