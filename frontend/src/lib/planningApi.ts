// Planning helpers (teacher availability grid, activity templates). Kept in its own file so it does not touch api.ts.
import { API_ROOT, ApiError, getAuth } from "./api";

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
    throw new ApiError(0, "เชื่อมต่อ Backend ไม่ได้ (ตรวจสอบว่าเปิด FastAPI ที่พอร์ต 8000)");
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
  templates: () => call<{ templates: ActivityTemplate[] }>("/planning/activity-templates"),
  previewActivity: (body: { key: string; day?: string; periods?: number[] }) =>
    call<ActivityPreview>("/planning/activity-templates/preview", "POST", body),
  applyActivity: (body: { key: string; day?: string; periods?: number[] }) =>
    call<{ created: Record<string, number>; subject_id: string }>("/planning/activity-templates/apply", "POST", body),
  removeActivity: (key: string) => call<{ removed: number }>(`/planning/activity-templates/${encodeURIComponent(key)}`, "DELETE"),
};
