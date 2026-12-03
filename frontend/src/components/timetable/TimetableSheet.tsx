import { ImagePlus, Loader2, RotateCcw, Settings2, X } from "lucide-react";
import { Fragment, useEffect, useMemo, useState, type ReactNode } from "react";
import { cn } from "../../lib/meta";
import { DAY_FULL_TH, RELATION_STYLE, type Perspective, type Relation } from "../../lib/timetable";
import type { Entry, SheetInfo, SheetSettings, Slot } from "../../lib/types4";

/** College-style timetable sheet: school header + subject table on top, a day x period grid below.
 *  Rows are days, columns are periods; a lesson that runs over consecutive periods is one merged cell
 *  (colspan). A break that every day has at the same period becomes one tall cell, and the optional
 *  morning-assembly column runs down all days, as on a printed college timetable. */

const DEFAULT_SETTINGS: SheetSettings = { school_name: "", term: "", logo: "", assembly_label: "กิจกรรมหน้าเสาธง", assembly_time: "" };
const BREAK_TH: Record<string, string> = { lunch: "พักกลางวัน", break: "พัก", activity: "กิจกรรม" };
const dayLabel = (d: string) => `วัน${DAY_FULL_TH[d] ?? d}`;

/** The three lines in a cell, like "30000-1604 / 711 / ภูมิดล". What is implied by the sheet's owner is left out. */
function cellLines(e: Entry, p: Perspective): [string, string, string] {
  switch (p) {
    case "teacher": return [e.subject_id, e.room_name, e.class_name];
    case "room": return [e.subject_id, e.class_name, e.teacher_name];
    case "subject": return [e.class_name, e.room_name, e.teacher_name];
    default: return [e.subject_id, e.room_name, e.teacher_name];
  }
}

export interface SheetOwner { id: string; name: string; persp: Perspective }

interface Props {
  owner: SheetOwner;
  entries: Entry[];
  days: string[];
  periods: number[];
  slots: Slot[];
  sheet?: SheetInfo;
  /** A signed-in student: shows "รหัสประจำตัว" and "ชื่อ-สกุล" as on the paper form. */
  viewer?: { id: string; name: string } | null;
  colorOf: (subjectId: string) => string;
  rel?: Map<string, Relation> | null;
  marks?: Record<string, string>;
  onPick: (e: Entry) => void;
  onOpen: (e: Entry) => void;
  /** Admin only: save the header settings (school name, term, logo, assembly column). */
  onSaveSettings?: (v: Partial<SheetSettings>) => Promise<SheetSettings>;
}

export default function TimetableSheet({ owner, entries, days, periods, slots, sheet, viewer, colorOf, rel, marks, onPick, onOpen, onSaveSettings }: Props) {
  const [settings, setSettings] = useState<SheetSettings>({ ...DEFAULT_SETTINGS, ...sheet?.settings });
  useEffect(() => { setSettings({ ...DEFAULT_SETTINGS, ...sheet?.settings }); }, [sheet?.settings]);
  const [editing, setEditing] = useState(false);

  const slotMeta = useMemo(() => {
    const m = new Map<string, Slot>();
    for (const s of slots) m.set(`${s.day}-${s.period}`, s);
    return m;
  }, [slots]);
  const periodTime = (p: number) => {
    const s = slots.find((x) => x.period === p && x.slot_type === "class") ?? slots.find((x) => x.period === p);
    return s ? `${s.start_time} - ${s.end_time}` : "";
  };
  const byCell = useMemo(() => {
    const m = new Map<string, Entry[]>();
    for (const e of entries) {
      const k = `${e.day}-${e.period}`;
      const a = m.get(k);
      if (a) a.push(e); else m.set(k, [e]);
    }
    for (const a of m.values()) a.sort((x, y) => x.subject_id.localeCompare(y.subject_id) || x.class_id.localeCompare(y.class_id));
    return m;
  }, [entries]);
  // a period that is the same kind of break on every day, with no lessons: drawn once, down all days
  const colBreak = useMemo(() => {
    const m = new Map<number, string>();
    for (const p of periods) {
      const types = days.map((d) => slotMeta.get(`${d}-${p}`)?.slot_type);
      const t = types[0];
      if (t && t !== "class" && types.every((x) => x === t) && days.every((d) => !byCell.has(`${d}-${p}`))) m.set(p, t);
    }
    return m;
  }, [periods, days, slotMeta, byCell]);

  const cellKey = (es: Entry[] | undefined) => (es?.length ? es.map((e) => `${e.assignment_id}|${e.room_id}`).join(",") : "");
  /** Cells of one day row: [first period index, colspan, entries]. Same lessons in consecutive periods merge. */
  const runs = (d: string) => {
    const out: { i: number; span: number; es: Entry[] }[] = [];
    for (let i = 0; i < periods.length;) {
      const es = byCell.get(`${d}-${periods[i]}`) ?? [];
      let j = i;
      const k = cellKey(es);
      if (k) while (j + 1 < periods.length && periods[j + 1] === periods[j] + 1 && cellKey(byCell.get(`${d}-${periods[j + 1]}`)) === k) j++;
      out.push({ i, span: j - i + 1, es });
      i = j + 1;
    }
    return out;
  };

  // subject table: one row per subject, ท. / ป. counted from theory / practical-room periods, น. = credits
  const subjects = useMemo(() => {
    const m = new Map<string, { id: string; name: string; t: number; p: number }>();
    for (const e of entries) {
      const r = m.get(e.subject_id) ?? { id: e.subject_id, name: e.subject_name, t: 0, p: 0 };
      if (e.course_type === "practical") r.p++; else r.t++;
      m.set(e.subject_id, r);
    }
    return [...m.values()].sort((a, b) => a.id.localeCompare(b.id)).map((r) => {
      const cr = sheet?.subjects[r.id]?.credits ?? "";
      return { ...r, credits: cr, hours: r.t + r.p };
    });
  }, [entries, sheet]);
  const num = (s: string) => { const n = Number(s); return Number.isFinite(n) ? n : 0; };
  const fmtN = (n: number) => (Number.isInteger(n) ? String(n) : n.toFixed(1));
  const total = {
    t: subjects.reduce((a, r) => a + r.t, 0), p: subjects.reduce((a, r) => a + r.p, 0),
    c: subjects.reduce((a, r) => a + num(r.credits), 0), h: subjects.reduce((a, r) => a + r.hours, 0),
  };
  const half = Math.ceil(subjects.length / 2);
  const cols = subjects.length > 6 ? [subjects.slice(0, half), subjects.slice(half)] : [subjects];

  // who this sheet is for
  const g = owner.persp === "group" ? sheet?.groups[owner.id] : undefined;
  const firstEntry = entries[0];
  const info: [string, ReactNode][] = [["ภาคเรียนที่", settings.term || "-"]];
  if (owner.persp === "group") {
    if (viewer) info.push(["รหัสประจำตัว", viewer.id], ["ชื่อ-สกุล", viewer.name]);
    info.push(["กลุ่มเรียน", owner.name]);
    if (g?.grade_level) info.push(["ระดับชั้น", g.grade_level]);
    info.push(["ครูที่ปรึกษา", g?.homeroom_teacher_name || "-"]);
  } else if (owner.persp === "teacher") {
    info.push(["ชื่อ-สกุล", owner.name], ["รหัสครู", owner.id]);
    const dep = sheet?.teachers[owner.id]?.department;
    if (dep) info.push(["แผนก", dep]);
  } else if (owner.persp === "room") {
    info.push(["ห้อง", owner.name]);
    if (firstEntry?.building) info.push(["อาคาร", firstEntry.building]);
  } else {
    info.push(["วิชา", `${owner.id} ${owner.name}`]);
  }

  const assembly = settings.assembly_time.trim();
  const bd = "border border-ink-300";

  return (
    <div className="ttsheet rounded-2xl bg-white/90 p-2 text-ink-900 sm:p-3 print:rounded-none print:bg-white print:p-0" data-sheet>
      {onSaveSettings && (
        <div className="mb-2 flex justify-end print:hidden">
          <button type="button" className="btn-ghost px-3 py-1.5 text-xs" onClick={() => setEditing((x) => !x)} aria-expanded={editing}>
            <Settings2 size={14} /> ตั้งค่าหัวตาราง
          </button>
        </div>
      )}
      {editing && onSaveSettings && (
        <SettingsForm value={settings} onClose={() => setEditing(false)}
          onSave={async (v) => { const s = await onSaveSettings(v); setSettings({ ...DEFAULT_SETTINGS, ...s }); setEditing(false); }} />
      )}
      <div className="overflow-x-auto scrollbar-thin print:overflow-visible">
        <div className="min-w-[960px] print:min-w-0">
          {/* header: school + owner on the left, subject table on the right */}
          <div className={cn("grid grid-cols-[260px_1fr]", bd)}>
            <div className="flex flex-col gap-2 border-r border-ink-300 p-3">
              <div className="flex flex-col items-center gap-1.5 text-center">
                <img src={settings.logo || "/logo-mark.png"} alt="" className="h-16 w-16 object-contain" />
                <div className="text-sm font-bold leading-snug">{settings.school_name || "Next Class"}</div>
              </div>
              <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-xs">
                {info.map(([k, v]) => (
                  <Fragment key={k}>
                    <dt className="font-bold">{k}</dt>
                    <dd className="min-w-0 truncate" data-no-i18n>{v}</dd>
                  </Fragment>
                ))}
              </dl>
            </div>
            <div className={cn("grid", cols.length > 1 ? "grid-cols-2" : "grid-cols-1")}>
              {cols.map((list, ci) => (
                <table key={ci} className={cn("w-full table-fixed border-collapse text-[11px]", ci > 0 && "border-l border-ink-300")}>
                  <colgroup><col className="w-[84px]" /><col /><col className="w-6" /><col className="w-6" /><col className="w-6" /><col className="w-7" /></colgroup>
                  <thead>
                    <tr className="border-b border-ink-300">
                      <th className="px-1 py-1 text-center">รหัสวิชา</th>
                      <th className="border-l border-ink-200 px-1 py-1 text-center">ชื่อรายวิชา</th>
                      {["ท.", "ป.", "น.", "ชม."].map((h) => <th key={h} className="border-l border-ink-200 px-0.5 py-1 text-center">{h}</th>)}
                    </tr>
                  </thead>
                  <tbody>
                    {list.map((r) => (
                      <tr key={r.id} className="border-b border-ink-200 last:border-b-0">
                        <td className="px-1 py-[3px] tabular-nums" data-no-i18n>
                          <span className="inline-flex items-center gap-1"><span className={cn("sc-dot h-2 w-2 shrink-0 rounded-full print:hidden", `sc-${colorOf(r.id)}`)} aria-hidden />{r.id}</span>
                        </td>
                        <td className="truncate border-l border-ink-200 px-1 py-[3px]" title={r.name} data-no-i18n>{r.name}</td>
                        <td className="border-l border-ink-200 text-center tabular-nums">{r.t}</td>
                        <td className="border-l border-ink-200 text-center tabular-nums">{r.p}</td>
                        <td className="border-l border-ink-200 text-center tabular-nums" data-no-i18n>{r.credits || "-"}</td>
                        <td className="border-l border-ink-200 text-center tabular-nums">{r.hours}</td>
                      </tr>
                    ))}
                    {ci === cols.length - 1 && (
                      <tr className="border-t border-ink-300 font-bold">
                        <td colSpan={2} className="px-2 py-[3px] text-right">รวม</td>
                        <td className="border-l border-ink-200 text-center tabular-nums">{total.t}</td>
                        <td className="border-l border-ink-200 text-center tabular-nums">{total.p}</td>
                        <td className="border-l border-ink-200 text-center tabular-nums">{fmtN(total.c)}</td>
                        <td className="border-l border-ink-200 text-center tabular-nums">{total.h}</td>
                      </tr>
                    )}
                  </tbody>
                </table>
              ))}
            </div>
          </div>

          {/* grid: days x periods */}
          <table className="mt-2 w-full table-fixed border-collapse text-[11px]" aria-label="ตารางเรียนรายสัปดาห์">
            <colgroup>
              <col className="w-[84px]" />
              {assembly && <col className="w-[76px]" />}
              {periods.map((p) => <col key={p} />)}
            </colgroup>
            <thead>
              <tr>
                <th className={cn(bd, "py-2 font-bold")}>เวลา</th>
                {assembly && <th className={cn(bd, "px-0.5 py-2 font-semibold tabular-nums")} data-no-i18n>{assembly.replace(/\s*-\s*/, " - ")}</th>}
                {periods.map((p) => <th key={p} className={cn(bd, "px-0.5 py-2 font-semibold tabular-nums")}>{periodTime(p)}</th>)}
              </tr>
            </thead>
            <tbody>
              <tr>
                <th className={cn(bd, "py-2 font-bold")}>วัน/คาบ</th>
                {assembly && (
                  <td rowSpan={days.length + 1} className={cn(bd, "align-middle")}>
                    <div className="mx-auto rotate-180 text-center text-xs font-semibold [writing-mode:vertical-rl]">{settings.assembly_label || "กิจกรรมหน้าเสาธง"}</div>
                  </td>
                )}
                {periods.map((p) => <th key={p} className={cn(bd, "py-2 text-xs font-bold")}>{p}</th>)}
              </tr>
              {days.map((d, di) => (
                <tr key={d}>
                  <th className={cn(bd, "h-[68px] px-1 text-xs font-bold")}>{dayLabel(d)}</th>
                  {runs(d).map(({ i, span, es }) => {
                    const p = periods[i];
                    const cb = colBreak.get(p);
                    if (cb) {
                      if (di > 0) return null;
                      return (
                        <td key={p} rowSpan={days.length} className={cn(bd, "bg-ink-50/60 align-middle")}>
                          <div className="mx-auto rotate-180 text-center text-xs font-semibold text-ink-500 [writing-mode:vertical-rl]">{BREAK_TH[cb] ?? cb}</div>
                        </td>
                      );
                    }
                    const st = slotMeta.get(`${d}-${p}`);
                    if (!es.length) {
                      return (
                        <td key={p} className={cn(bd, !st && "bg-ink-50/50")}>
                          {st && st.slot_type !== "class" && <div className="text-center text-[10px] font-semibold text-ink-400">{BREAK_TH[st.slot_type] ?? st.slot_type}</div>}
                        </td>
                      );
                    }
                    return (
                      <td key={p} colSpan={span} className={cn(bd, "p-0 align-middle")}>
                        <div className={cn("flex h-full min-h-[66px] flex-col", es.length > 1 && "divide-y divide-ink-200")}>
                          {es.map((e) => <SheetCell key={e.id} e={e} persp={owner.persp} color={colorOf(e.subject_id)} rel={rel?.get(e.id)}
                            dim={!!rel && !rel.has(e.id)} mark={marks?.[e.id]} onPick={onPick} onOpen={onOpen} />)}
                        </div>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

function SheetCell({ e, persp, color, rel, dim, mark, onPick, onOpen }: {
  e: Entry; persp: Perspective; color: string; rel?: Relation; dim: boolean; mark?: string; onPick: (e: Entry) => void; onOpen: (e: Entry) => void;
}) {
  const [a, b, c] = cellLines(e, persp);
  return (
    <button type="button" onClick={() => onPick(e)} onDoubleClick={() => onOpen(e)}
      onKeyDown={(ev) => { if (ev.key === "Enter" && ev.shiftKey) onOpen(e); }}
      aria-pressed={rel === "self"} title={`${e.subject_id} ${e.subject_name} · ${e.class_name} · ${e.teacher_name} · ${e.room_name}`}
      className={cn("flex w-full flex-1 flex-col items-center justify-center border-0 px-1 py-1 text-center leading-tight transition focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-sage-400",
        rel ? `${RELATION_STYLE[rel].ring} ring-inset` : `sc-card sc-${color}`, dim && "opacity-25 saturate-0")} data-no-i18n>
      <span className="max-w-full truncate font-bold tabular-nums text-ink-900">{a}</span>
      <span className="max-w-full truncate text-ink-700">{b}</span>
      <span className="max-w-full truncate text-ink-700">{c}</span>
      {mark && <span className="mt-0.5 max-w-full truncate rounded bg-amber-100/80 px-1 text-[10px] font-semibold text-amber-800">{mark}</span>}
    </button>
  );
}

function SettingsForm({ value, onSave, onClose }: { value: SheetSettings; onSave: (v: Partial<SheetSettings>) => Promise<void>; onClose: () => void }) {
  const [v, setV] = useState<SheetSettings>(value);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const set = (k: keyof SheetSettings) => (ev: { target: { value: string } }) => setV((x) => ({ ...x, [k]: ev.target.value }));
  async function pickLogo(f: File | undefined) {
    if (!f) return;
    if (f.size > 290_000) { setErr("ไฟล์โลโก้ใหญ่เกินไป (ไม่เกินประมาณ 280 KB)"); return; }
    const url = await new Promise<string>((res, rej) => { const r = new FileReader(); r.onload = () => res(String(r.result)); r.onerror = rej; r.readAsDataURL(f); });
    setV((x) => ({ ...x, logo: url }));
  }
  async function save() {
    setBusy(true); setErr(null);
    try { await onSave(v); } catch (e) { setErr(e instanceof Error ? e.message : String(e)); } finally { setBusy(false); }
  }
  const field = "w-full rounded-xl border border-sage-100 bg-white px-3 py-1.5 text-sm text-ink-900 outline-none focus:border-sage-300";
  return (
    <div className="mb-3 rounded-2xl border border-sage-100 bg-white/80 p-3 print:hidden">
      <div className="mb-2 flex items-center justify-between">
        <span className="text-sm font-bold text-ink-700">หัวตารางเรียน (ใช้กับทุกตาราง)</span>
        <button type="button" className="rounded-lg p-1 text-ink-400 hover:bg-sage-50" onClick={onClose} aria-label="ปิด"><X size={15} /></button>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="text-xs font-semibold text-ink-500">ชื่อสถานศึกษา<input className={field} value={v.school_name} onChange={set("school_name")} /></label>
        <label className="text-xs font-semibold text-ink-500">ภาคเรียน/ปีการศึกษา (เช่น 2/2569)<input className={field} value={v.term} onChange={set("term")} /></label>
        <label className="text-xs font-semibold text-ink-500">ชื่อช่องกิจกรรมก่อนคาบแรก<input className={field} value={v.assembly_label} onChange={set("assembly_label")} /></label>
        <label className="text-xs font-semibold text-ink-500">เวลากิจกรรม (เว้นว่าง = ไม่แสดงช่องนี้)<input className={field} value={v.assembly_time} onChange={set("assembly_time")} placeholder="07:40-08:00" /></label>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <img src={v.logo || "/logo-mark.png"} alt="" className="h-12 w-12 rounded-lg border border-sage-100 bg-white object-contain" />
        <label className="btn-ghost cursor-pointer px-3 py-1.5 text-xs"><ImagePlus size={14} /> เลือกโลโก้สถานศึกษา
          <input type="file" accept="image/png,image/jpeg,image/webp,image/svg+xml" className="sr-only" onChange={(e) => pickLogo(e.target.files?.[0])} />
        </label>
        {v.logo && <button type="button" className="btn-ghost px-3 py-1.5 text-xs" onClick={() => setV((x) => ({ ...x, logo: "" }))}><RotateCcw size={13} /> ใช้โลโก้เดิม</button>}
        <div className="ml-auto flex gap-2">
          <button type="button" className="btn-ghost px-3 py-1.5 text-xs" onClick={onClose}>ยกเลิก</button>
          <button type="button" className="btn-primary px-3 py-1.5 text-xs" onClick={save} disabled={busy}>{busy && <Loader2 size={13} className="animate-spin" />} บันทึก</button>
        </div>
      </div>
      {err && <p className="mt-2 text-xs text-rose-600">{err}</p>}
    </div>
  );
}
