// Subject colours in the timetable. The backend stores palette KEYS (see backend/app/subject_colors.py); the
// shades for each key live in index.css (.sc-<key>, with separate light and dark values) so every colour stays
// readable in both themes.
export const SUBJECT_PALETTE = [
  { key: "rose", label: "ชมพูกุหลาบ" }, { key: "orange", label: "ส้ม" }, { key: "amber", label: "เหลืองอำพัน" },
  { key: "lime", label: "เขียวมะนาว" }, { key: "emerald", label: "เขียวมรกต" }, { key: "teal", label: "เขียวน้ำทะเล" },
  { key: "cyan", label: "ฟ้าอมเขียว" }, { key: "sky", label: "ฟ้า" }, { key: "indigo", label: "คราม" },
  { key: "violet", label: "ม่วง" }, { key: "fuchsia", label: "บานเย็น" }, { key: "stone", label: "เทา" },
] as const;
export type SubjectColorKey = (typeof SUBJECT_PALETTE)[number]["key"];
const KEYS = new Set<string>(SUBJECT_PALETTE.map((p) => p.key));

/** Fallback when the server sent no colour for a subject (older API): stable hash of the subject code. */
function hashColor(id: string): SubjectColorKey {
  let h = 0;
  for (let i = 0; i < id.length; i++) h = (h * 31 + id.charCodeAt(i)) | 0;
  return SUBJECT_PALETTE[Math.abs(h) % SUBJECT_PALETTE.length].key;
}

export function subjectColor(id: string, colors?: Record<string, string> | null): SubjectColorKey {
  const c = colors?.[id];
  return c && KEYS.has(c) ? (c as SubjectColorKey) : hashColor(id);
}

export function colorLabel(key: string): string {
  return SUBJECT_PALETTE.find((p) => p.key === key)?.label ?? key;
}
