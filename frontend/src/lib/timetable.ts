import { locale } from "./i18n";
// Timetable logic shared by the admin timetable and the public QR viewer.
// The filter rules mirror backend/app/timetable.py (AND across filter types, OR within one type,
// case-insensitive substring search over the same fields) so an export matches what is on screen.
import type { Entry, FilterState } from "./types4";

export const DAY_FULL_TH: Record<string, string> = {
  MON: "จันทร์", TUE: "อังคาร", WED: "พุธ", THU: "พฤหัสบดี", FRI: "ศุกร์", SAT: "เสาร์", SUN: "อาทิตย์",
};
export const COURSE_TH: Record<string, string> = { theory: "ทฤษฎี", practical: "ปฏิบัติ" };

export const EMPTY_FILTERS: FilterState = { groups: [], teachers: [], rooms: [], subjects: [], days: [], periods: [], course_types: [], q: "" };

export function activeFilterCount(f: FilterState): number {
  return f.groups.length + f.teachers.length + f.rooms.length + f.subjects.length + f.days.length + f.periods.length
    + f.course_types.length + (f.q.trim() ? 1 : 0);
}

export function searchText(e: Entry): string {
  return [e.subject_id, e.subject_name, e.class_id, e.class_name, e.teacher_id, e.teacher_name, e.room_id, e.room_name, e.department]
    .join(" ").toLowerCase();
}

export function applyFilters(entries: Entry[], f: FilterState): Entry[] {
  const q = f.q.trim().toLowerCase();
  const sets = {
    g: new Set(f.groups), t: new Set(f.teachers), r: new Set(f.rooms), s: new Set(f.subjects), d: new Set(f.days),
    p: new Set(f.periods), c: new Set(f.course_types),
  };
  return entries.filter((e) =>
    (!sets.g.size || sets.g.has(e.class_id)) && (!sets.t.size || sets.t.has(e.teacher_id)) && (!sets.r.size || sets.r.has(e.room_id))
    && (!sets.s.size || sets.s.has(e.subject_id)) && (!sets.d.size || sets.d.has(e.day)) && (!sets.p.size || sets.p.has(e.period))
    && (!sets.c.size || sets.c.has(e.course_type)) && (!q || searchText(e).includes(q)));
}

export function filtersToParams(f: FilterState): URLSearchParams {
  const p = new URLSearchParams();
  const put = (k: string, v: (string | number)[]) => { if (v.length) p.set(k, v.join(",")); };
  put("group", f.groups); put("teacher", f.teachers); put("room", f.rooms); put("subject", f.subjects);
  put("day", f.days); put("period", f.periods); put("course_type", f.course_types);
  if (f.q.trim()) p.set("q", f.q.trim());
  return p;
}

export function filtersFromParams(p: URLSearchParams): FilterState {
  const list = (k: string) => (p.get(k) || "").split(",").map((x) => x.trim()).filter(Boolean);
  return {
    groups: list("group"), teachers: list("teacher"), rooms: list("room"), subjects: list("subject"), days: list("day"),
    periods: list("period").map(Number).filter((n) => !Number.isNaN(n)), course_types: list("course_type"), q: p.get("q") || "",
  };
}

// ----------------------------------------------------------------------------- cross-highlight
export type HighlightMode = "all" | "teacher" | "group" | "room" | "subject" | "none";
export type Relation = "self" | "teacher" | "group" | "room" | "subject";

/** Relation of each entry to the selected one (first matching relation by priority), or undefined = unrelated. */
export function relations(entries: Entry[], sel: Entry | null, mode: HighlightMode): Map<string, Relation> | null {
  if (!sel || mode === "none") return null;
  const m = new Map<string, Relation>();
  for (const e of entries) {
    if (e.id === sel.id) { m.set(e.id, "self"); continue; }
    const t = e.teacher_id === sel.teacher_id, g = e.class_id === sel.class_id, r = e.room_id === sel.room_id, s = e.subject_id === sel.subject_id;
    if (mode === "teacher" ? t : mode === "group" ? g : mode === "room" ? r : mode === "subject" ? s : false) m.set(e.id, mode as Relation);
    else if (mode === "all") {
      if (t) m.set(e.id, "teacher");
      else if (g) m.set(e.id, "group");
      else if (r) m.set(e.id, "room");
      else if (s) m.set(e.id, "subject");
    }
  }
  return m;
}

export const RELATION_STYLE: Record<Relation, { ring: string; dot: string; label: string }> = {
  self: { ring: "ring-2 ring-sage-600 bg-sage-100", dot: "bg-sage-600", label: "รายการที่เลือก" },
  teacher: { ring: "ring-2 ring-sky-400 bg-sky-50", dot: "bg-sky-400", label: "ครูคนเดียวกัน" },
  group: { ring: "ring-2 ring-amber-400 bg-amber-50", dot: "bg-amber-400", label: "กลุ่มเดียวกัน" },
  room: { ring: "ring-2 ring-violet-400 bg-violet-50", dot: "bg-violet-400", label: "ห้องเดียวกัน" },
  subject: { ring: "ring-2 ring-rose-300 bg-rose-50", dot: "bg-rose-300", label: "วิชาเดียวกัน" },
};

export function relationCounts(entries: Entry[], sel: Entry | null): Record<Exclude<Relation, "self">, number> {
  const c = { teacher: 0, group: 0, room: 0, subject: 0 };
  if (!sel) return c;
  for (const e of entries) {
    if (e.id === sel.id) continue;
    if (e.teacher_id === sel.teacher_id) c.teacher++;
    if (e.class_id === sel.class_id) c.group++;
    if (e.room_id === sel.room_id) c.room++;
    if (e.subject_id === sel.subject_id) c.subject++;
  }
  return c;
}

export type Perspective = "group" | "teacher" | "room" | "subject";
export const PERSPECTIVE: Record<Perspective, { label: string; idKey: keyof Entry; nameKey: keyof Entry; filterKey: keyof FilterState }> = {
  group: { label: "กลุ่มเรียน", idKey: "class_id", nameKey: "class_name", filterKey: "groups" },
  teacher: { label: "ครู", idKey: "teacher_id", nameKey: "teacher_name", filterKey: "teachers" },
  room: { label: "ห้อง", idKey: "room_id", nameKey: "room_name", filterKey: "rooms" },
  subject: { label: "วิชา", idKey: "subject_id", nameKey: "subject_name", filterKey: "subjects" },
};

/** Secondary text on a lesson card: the fields NOT implied by the perspective. */
export function secondary(e: Entry, p: Perspective): string {
  switch (p) {
    case "group": return `${e.teacher_name} · ${e.room_name}`;
    case "teacher": return `${e.class_name} · ${e.room_name}`;
    case "room": return `${e.class_name} · ${e.teacher_name}`;
    default: return `${e.class_name} · ${e.teacher_name}`;
  }
}

/** The three lines in a timetable-sheet cell, like "30000-1604 / 711 / ภูมิดล". What is implied by the sheet's owner
 *  is left out. Shared by the sheet view and the manual editor so both look the same. */
export function sheetLines(e: Entry, p: Perspective): [string, string, string] {
  switch (p) {
    case "teacher": return [e.subject_id, e.room_name, e.class_name];
    case "room": return [e.subject_id, e.class_name, e.teacher_name];
    case "subject": return [e.class_name, e.room_name, e.teacher_name];
    default: return [e.subject_id, e.room_name, e.teacher_name];
  }
}

/** Label of a non-teaching slot. */
export const BREAK_TH: Record<string, string> = { lunch: "พักกลางวัน", break: "พัก", activity: "กิจกรรม" };

export function fmtDate(s: string | null | undefined): string {
  if (!s) return "-";
  const d = new Date(s.endsWith("Z") || /[+-]\d\d:\d\d$/.test(s) ? s : `${s}Z`);
  return d.toLocaleString(locale(), { dateStyle: "medium", timeStyle: "short" });
}
