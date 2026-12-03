// Planning helpers (teacher availability grid, activity templates). Kept in its own file so it does not touch api.ts.
import { API_ROOT, ApiError, getAuth } from "./api";

const HOSTED = !API_ROOT.startsWith("/");

function headers(extra?: Record<string, string>): Record<string, string> {
  const a = getAuth();
  const auth: Record<string, string> = a.token ? { Authorization: `Bearer ${a.token}` } : { "X-Role": a.role, "X-User": a.user || a.role };
  return { ...auth, ...(extra ?? {}) };
}

async function call<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_ROOT}${path}`, {
      method, headers: headers(body !== undefined ? { "Content-Type": "application/json" } : undefined),
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    // Hosted API (Render free) sleeps after 15 idle minutes and needs about a minute to wake up.
    throw new ApiError(0, HOSTED ? "เชื่อมต่อเซิร์ฟเวอร์ไม่ได้ (เซิร์ฟเวอร์อาจกำลังเปิดเครื่อง รอประมาณ 1 นาทีแล้วลองใหม่)"
      : "เชื่อมต่อ Backend ไม่ได้ (ตรวจสอบว่าเปิด FastAPI ที่พอร์ต 8000)");
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const b = await res.json();
      detail = typeof b.detail === "string" ? b.detail : b.detail?.message ?? JSON.stringify(b.detail);
    } catch { /* ignore */ }
    throw new ApiError(res.status, detail);
  }
  return res.json() as Promise<T>;
}

export interface AvailCell { day: string; period: number; constraint_id?: string; note?: string | null }
export interface Availability {
  teacher: { id: string; name: string };
  days: string[];
  periods: number[];
  times: Record<string, string>;
  teaching: string[];
  unavailable: AvailCell[];
  soft_unavailable: AvailCell[];
}

export interface PracticalLimit { id: string; group_id: string | null; day: string | null; max_subjects: number; enabled: boolean }

export interface JointGroup { assignment_id: string; class_id: string; class_name: string; students: number }
export interface JointItem { key?: string; subject_id: string; subject_name: string; teacher_id: string; teacher_name: string; periods: number; groups: JointGroup[]; students: number; problems: string[] }
export interface JointView { sets: JointItem[]; candidates: JointItem[] }

export interface ActivityTemplate {
  key: string; name: string; description: string; day: string; periods: number[]; applied?: boolean;
}
export interface ActivityPreview {
  template: ActivityTemplate & { subject_id: string };
  groups: { class_id: string; name: string; teacher_id: string | null; teacher_name: string | null; status: string; reason?: string }[];
  warnings: string[];
}

export const planningApi = {
  availability: (tid: string) => call<Availability>(`/planning/teachers/${encodeURIComponent(tid)}/availability`),
  saveAvailability: (tid: string, cells: { day: string; period: number }[]) =>
    call<{ saved: number }>(`/planning/teachers/${encodeURIComponent(tid)}/availability`, "PUT", { cells }),
  roomAvailability: (rid: string) => call<Availability>(`/planning/rooms/${encodeURIComponent(rid)}/availability`),
  saveRoomAvailability: (rid: string, cells: { day: string; period: number }[]) =>
    call<{ saved: number }>(`/planning/rooms/${encodeURIComponent(rid)}/availability`, "PUT", { cells }),
  practicalLimits: () => call<{ limits: PracticalLimit[] }>("/planning/practical-limits"),
  savePracticalLimit: (body: { group_id: string | null; day: string | null; max_subjects: number }) =>
    call<{ id: string; warnings: string[] }>("/planning/practical-limits", "PUT", body),
  removePracticalLimit: (id: string) => call<{ removed: string }>(`/planning/practical-limits/${encodeURIComponent(id)}`, "DELETE"),
  jointLessons: () => call<JointView>("/planning/joint-lessons"),
  saveJoint: (sets: string[][]) => call<JointView>("/planning/joint-lessons", "PUT", { sets }),
  removeJoint: (key: string) => call<JointView>(`/planning/joint-lessons/${encodeURIComponent(key)}`, "DELETE"),
  templates: () => call<{ templates: ActivityTemplate[] }>("/planning/activity-templates"),
  previewActivity: (body: { key: string; day?: string; periods?: number[] }) =>
    call<ActivityPreview>("/planning/activity-templates/preview", "POST", body),
  applyActivity: (body: { key: string; day?: string; periods?: number[] }) =>
    call<{ created: Record<string, number>; subject_id: string }>("/planning/activity-templates/apply", "POST", body),
  removeActivity: (key: string) => call<{ removed: number }>(`/planning/activity-templates/${encodeURIComponent(key)}`, "DELETE"),
};
