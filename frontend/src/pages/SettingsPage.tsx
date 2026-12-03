import { AnimatePresence } from "framer-motion";
import { CalendarCog, ChevronDown, Loader2, Save, School, ShieldCheck, SlidersHorizontal, Timer, Zap } from "lucide-react";
import { Link } from "react-router-dom";
import { useEffect, useMemo, useState } from "react";
import { Card, CardHeader, ErrorBox, PageHeader, Spinner, Toast } from "../components/ui";
import { api } from "../lib/api";
import { usePerms } from "../lib/me";
import { cn } from "../lib/meta";
import type { SolverPrefs } from "../lib/types4";
import { useAsync } from "../lib/useAsync";

/** "ตั้งค่าการจัดตาราง": the defaults of every generation. Saved once here; the "สร้างตาราง" step uses them
 *  (it can still override the rest rule and break times per run). Admin edits, everyone else reads. */

type Toggle = { key: keyof SolverPrefs; label: string; hint: string };
const TOGGLES: Toggle[] = [
  { key: "auto_joint", label: "วิชาเดียวกัน ครูคนเดียวกัน จัดเรียนรวมเวลาเดียวกันอัตโนมัติ", hint: "ถ้าหลายห้องเรียนวิชาเดียวกันกับครูคนเดียวกัน (จำนวนคาบเท่ากัน) ระบบจะจัดให้เรียนพร้อมกันในห้องเดียวกันเหมือนตารางจริง ไม่ต้องตั้งเรียนรวมทีละชุด (ชุดที่ตั้งเองไว้แล้วยังใช้ตามนั้น) — ถ้าห้องไม่พอให้เปิด “ไม่ตรวจความจุห้อง” ด้วย" },
  { key: "no_student_gaps", label: "ห้ามมีคาบว่างระหว่างวัน (บังคับ)", hint: "นักเรียนเรียนต่อเนื่องในแต่ละวัน ไม่เว้นคาบว่างคั่นกลาง (พักกลางวันไม่นับ) — ถ้าข้อมูลตึงหรือมีคาบตายตัวอาจจัดไม่ได้ ให้ปิดข้อนี้แล้วใช้ “ลดคาบว่างของนักเรียน” แทน และใช้เวลาจัดนานขึ้น" },
  { key: "ignore_joint_capacity", label: "เรียนรวม: ไม่ตรวจว่าห้องจุทุกกลุ่มรวมกัน", hint: "ใช้เมื่อห้องจริงรับนักเรียนรวมได้มากกว่าความจุในข้อมูล — ยังตรวจว่าห้องจุได้อย่างน้อย 1 กลุ่ม (ถ้าห้องแน่นเกินจริง ต้องรับผิดชอบเอง)" },
  { key: "subject_blocks", label: "จัดวิชาเป็นก้อนต่อเนื่อง (ไม่ฉีกคาบ)", hint: "ทดลอง: วิชาทฤษฎีเรียนติดกันทีเดียวทั้งก้อน วิชาปฏิบัติเกิน 2 คาบแบ่งเป็น 2 ก้อน เหมือนตารางที่จัดด้วยมือ — ควรตั้ง “เรียนติดกันได้สูงสุด” เป็นไม่จำกัดหรือมากพอ และใช้เวลาจัดนานขึ้น" },
  { key: "spread_subjects", label: "กระจายวิชาให้ทั่วสัปดาห์", hint: "วิชาเดียวกันไม่ซ้ำวันเดียว และไม่กองรวมในวันเดียว" },
  { key: "reduce_student_gaps", label: "ลดคาบว่างของนักเรียน", hint: "พยายามไม่ให้นักเรียนมีคาบว่างคั่นกลางวัน" },
  { key: "reduce_teacher_gaps", label: "ลดคาบว่างของครู", hint: "พยายามไม่ให้ครูมีคาบว่างคั่นระหว่างคาบสอน" },
  { key: "balance_teacher_day", label: "กระจายภาระครูในแต่ละวัน", hint: "ไม่ให้ครูสอนหนักวันใดวันหนึ่ง" },
  { key: "balance_teacher_load", label: "กระจายภาระระหว่างครู", hint: "วิชาที่มีครูสอนได้หลายคน เลือกคนที่มีคาบน้อยกว่าก่อน" },
  { key: "practice_blocks", label: "จัดวิชาปฏิบัติเป็นช่วงต่อเนื่อง", hint: "คาบปฏิบัติของวิชาเดียวกันอยู่ติดกัน" },
  { key: "fewer_room_changes", label: "ลดการย้ายห้องระหว่างคาบติดกัน", hint: "กลุ่มเรียนไม่ต้องเดินเปลี่ยนห้องบ่อย" },
  { key: "room_fit", label: "เลือกห้องให้เหมาะกับวิชาและขนาดกลุ่ม", hint: "ให้ห้องประเภทและความจุตรงกับวิชา" },
  { key: "short_days", label: "ไม่ให้วันเรียนยาวเกินจำเป็น", hint: "ลดวันที่เรียนเช้าถึงเย็นโดยไม่จำเป็น" },
  { key: "strict_special_rooms", label: "ห้องเฉพาะทางใช้เฉพาะวิชาที่ต้องใช้", hint: "ห้องแล็บ/ห้องสมุด ไม่ให้วิชาทั่วไปมาใช้ (ถ้าห้องไม่พออาจจัดไม่ได้)" },
];
const METHODS: { value: SolverPrefs["method"]; label: string; hint: string }[] = [
  { value: "fast", label: "เร็ว (แนะนำ)", hint: "จัดแบบ Heuristic ได้ตารางภายในไม่กี่วินาที ถ้าจัดไม่ได้ใช้วิธีละเอียดแทน" },
  { value: "balanced", label: "สมดุล", hint: "จัดแบบเร็วก่อน แล้วให้วิธีละเอียดปรับต่อประมาณ 10 วินาที ใช้ตารางที่ดีกว่า" },
  { value: "thorough", label: "ละเอียด", hint: "ใช้วิธีละเอียด (CP-SAT) เต็มเวลา ได้ตารางสวยกว่าแต่ช้า" },
];
const MAX_OPTIONS = [0, 2, 3, 4, 5, 6];
const THEORY_OPTIONS = [2, 3, 4, 5];

function parseTerm(t: string | undefined): { term: string; year: string } {
  const m = /^\s*(\d)\s*\/\s*(\d{4})\s*$/.exec(t ?? "");
  return m ? { term: m[1], year: m[2] } : { term: "1", year: String(new Date().getFullYear() + 543) };
}

function Switch({ on, onChange, disabled, label }: { on: boolean; onChange: (v: boolean) => void; disabled?: boolean; label: string }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={label} disabled={disabled} onClick={() => onChange(!on)}
      className={cn("relative h-6 w-11 shrink-0 rounded-full transition", on ? "bg-sage-600" : "bg-sage-200", disabled && "opacity-60")}>
      <span className={cn("absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all", on ? "left-[22px]" : "left-0.5")} />
    </button>
  );
}

export default function SettingsPage() {
  const perms = usePerms();
  const canEdit = perms.isAdmin;
  const solver = useAsync(() => api.solverSettings(), []);
  const breaks = useAsync(() => api.breaks(), []);
  const sheet = useAsync(() => api.sheetSettings(), []);

  const [prefs, setPrefs] = useState<SolverPrefs | null>(null);
  const [pick, setPick] = useState<Record<number, boolean>>({});
  const [year, setYear] = useState("");
  const [term, setTerm] = useState("1");
  const [school, setSchool] = useState({ school_name: "", assembly_label: "", assembly_time: "" });
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState<{ kind: "success" | "error"; message: string } | null>(null);

  useEffect(() => { if (solver.data) setPrefs(solver.data.prefs); }, [solver.data]);
  useEffect(() => {
    if (breaks.data) setPick(Object.fromEntries(breaks.data.periods.map((p) => [p.period, p.state === "break"])));
  }, [breaks.data]);
  useEffect(() => {
    if (sheet.data) { const t = parseTerm(sheet.data.term); setYear(t.year); setTerm(t.term);
      setSchool({ school_name: sheet.data.school_name, assembly_label: sheet.data.assembly_label, assembly_time: sheet.data.assembly_time }); }
  }, [sheet.data]);

  // periods that are "mixed" (break on some days only) are left alone: only a tap changes them
  const touched = useMemo(() => new Set<number>(), []);
  const [, force] = useState(0);

  async function save() {
    if (!prefs) return;
    if (!/^\d{4}$/.test(year)) { setToast({ kind: "error", message: "ปีการศึกษาต้องเป็นตัวเลข 4 หลัก เช่น 2569" }); return; }
    setBusy(true);
    try {
      const changes: Record<number, boolean> = {};
      for (const p of breaks.data?.periods ?? []) if (touched.has(p.period)) changes[p.period] = pick[p.period];
      if (Object.keys(changes).length) await api.setBreaks(changes);
      await api.setSheetSettings({ term: `${term}/${year}`, ...school });
      await api.setSolverSettings(prefs);
      localStorage.setItem("nc_settings_confirmed", "1");   // lets the next generation start (cleared when it starts)
      touched.clear();
      await Promise.all([solver.reload(), breaks.reload(), sheet.reload()]);
      setToast({ kind: "success", message: "บันทึกการตั้งค่าแล้ว — ไปที่ “ตรวจสอบ → สร้างตาราง” ได้เลย" });
    } catch (e) {
      setToast({ kind: "error", message: e instanceof Error ? e.message : String(e) });
    } finally { setBusy(false); }
  }

  const err = solver.error ?? breaks.error ?? sheet.error;
  if (err) return <ErrorBox message={err} onRetry={() => { void solver.reload(); void breaks.reload(); void sheet.reload(); }} />;
  if (!prefs || !solver.data || !breaks.data) return <Spinner label="กำลังโหลดการตั้งค่า…" />;

  const set = <K extends keyof SolverPrefs>(k: K, v: SolverPrefs[K]) => setPrefs({ ...prefs, [k]: v });
  const periods = breaks.data.periods;
  const teaching = periods.filter((p) => !pick[p.period]).length;

  return (
    <>
      <PageHeader title="ตั้งค่าการจัดตาราง" subtitle="เงื่อนไขที่ใช้ตอนสร้างตาราง — ตั้งครั้งเดียว ใช้กับทุกครั้งที่กด “สร้างตาราง”"
        actions={canEdit ? <button className="btn-primary" onClick={save} disabled={busy}>
          {busy ? <Loader2 size={16} className="animate-spin" /> : <Save size={16} />} บันทึกการตั้งค่า
        </button> : undefined} />
      {canEdit && !solver.data.configured && <p className="mb-4 rounded-xl bg-amber-50 px-4 py-2 text-sm text-amber-800">ยังไม่เคยบันทึกการตั้งค่า — ตรวจค่าด้านล่างแล้วกด “บันทึกการตั้งค่า” ก่อนจึงจะสร้างตารางได้</p>}
      {!canEdit && <p className="mb-4 rounded-xl bg-amber-50 px-4 py-2 text-sm text-amber-800">ดูได้อย่างเดียว — เฉพาะผู้ดูแลระบบ (Admin) ที่แก้การตั้งค่าได้</p>}

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_340px] lg:items-start">
        <div className="space-y-4">
          <Card>
            <CardHeader icon={CalendarCog} title="ภาคเรียนและโครงตาราง" subtitle="ภาคเรียนใช้ที่หัวตารางและไฟล์ส่งออก · จำนวนวัน/คาบมาจากข้อมูลคาบเวลาที่นำเข้า" />
            <div className="grid gap-4 sm:grid-cols-2">
              <label className="block text-xs font-semibold text-ink-500">ปีการศึกษา (พ.ศ.)
                <input value={year} onChange={(e) => setYear(e.target.value.replace(/\D/g, "").slice(0, 4))} disabled={!canEdit} inputMode="numeric"
                  className="mt-1 w-full rounded-xl border border-sage-100 bg-white px-3 py-2 text-sm" />
              </label>
              <label className="block text-xs font-semibold text-ink-500">ภาคเรียน
                <select value={term} onChange={(e) => setTerm(e.target.value)} disabled={!canEdit}
                  className="mt-1 w-full rounded-xl border border-sage-100 bg-white px-3 py-2 text-sm">
                  <option value="1">ภาคเรียนที่ 1</option>
                  <option value="2">ภาคเรียนที่ 2</option>
                  <option value="3">ภาคฤดูร้อน</option>
                </select>
              </label>
            </div>

            <h4 className="mt-5 text-xs font-bold text-ink-700">คาบพัก <span className="font-normal text-ink-500">— เลือกคาบที่เป็นเวลาพัก (ทุกวัน) จะไม่มีวิชาถูกจัดลงช่วงนี้</span></h4>
            <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-4">
              {periods.map((p) => {
                const on = pick[p.period];
                const mixed = p.state === "mixed" && !touched.has(p.period);
                return (
                  <button key={p.period} type="button" aria-pressed={on} disabled={!canEdit}
                    onClick={() => { touched.add(p.period); setPick((x) => ({ ...x, [p.period]: !x[p.period] })); force((n) => n + 1); }}
                    className={cn("rounded-xl border px-2 py-2 text-left text-xs transition",
                      on ? "border-amber-400 bg-amber-50 text-amber-900" : mixed ? "border-dashed border-amber-300 bg-white text-ink-700" : "border-sage-100 bg-white text-ink-700 hover:border-sage-300")}>
                    <div className="font-bold">คาบ {p.period}{on && " · พัก"}</div>
                    <div className="tabular-nums text-ink-500">{p.start_time} - {p.end_time}</div>
                    {mixed && <div className="text-[10px] text-amber-700">พักบางวัน (คงเดิม)</div>}
                  </button>
                );
              })}
            </div>
            <p className="mt-2 text-xs text-ink-500">{periods.length} คาบต่อวัน · เรียนได้ {teaching} คาบ · พัก {periods.length - teaching} คาบ</p>

            <h4 className="mt-5 text-xs font-bold text-ink-700">เรียนติดกันได้สูงสุดกี่คาบ?</h4>
            <div className="mt-2 flex flex-wrap gap-2">
              {MAX_OPTIONS.map((n) => (
                <button key={n} type="button" aria-pressed={prefs.max_consecutive_periods === n} disabled={!canEdit} onClick={() => set("max_consecutive_periods", n)}
                  className={cn("rounded-xl border px-3 py-1.5 text-sm transition", prefs.max_consecutive_periods === n ? "border-sage-500 bg-sage-600 text-white" : "border-sage-100 bg-white text-ink-700 hover:border-sage-300")}>
                  {n === 0 ? "ไม่จำกัด" : `${n} คาบ`}
                </button>
              ))}
            </div>
            <h4 className="mt-4 text-xs font-bold text-ink-700">เรียนทฤษฎีติดกันได้สบาย ๆ ไม่เกินกี่คาบ? <span className="font-normal text-ink-500">(เกินแล้วระบบพยายามเลี่ยง)</span></h4>
            <div className="mt-2 flex flex-wrap gap-2">
              {THEORY_OPTIONS.map((n) => (
                <button key={n} type="button" aria-pressed={prefs.max_consecutive_theory === n} disabled={!canEdit} onClick={() => set("max_consecutive_theory", n)}
                  className={cn("rounded-xl border px-3 py-1.5 text-sm transition", prefs.max_consecutive_theory === n ? "border-sage-500 bg-sage-600 text-white" : "border-sage-100 bg-white text-ink-700 hover:border-sage-300")}>
                  {n} คาบ
                </button>
              ))}
            </div>
          </Card>

          <Card>
            <CardHeader icon={Zap} title="วิธีจัดตาราง" subtitle="ทุกวิธีตรวจกฎบังคับซ้ำก่อนใช้ — ถ้าวิธีเร็วจัดไม่ได้ ระบบจะใช้วิธีละเอียดแทนให้เอง" />
            <div className="grid gap-2 sm:grid-cols-3">
              {METHODS.map((m) => (
                <button key={m.value} type="button" aria-pressed={prefs.method === m.value} disabled={!canEdit} onClick={() => set("method", m.value)}
                  className={cn("rounded-xl border p-3 text-left transition", prefs.method === m.value ? "border-sage-500 bg-sage-50" : "border-sage-100 bg-white hover:border-sage-300")}>
                  <div className="text-sm font-bold text-ink-800">{m.label}</div>
                  <div className="mt-1 text-xs text-ink-500">{m.hint}</div>
                </button>
              ))}
            </div>
          </Card>

          <Card>
            <CardHeader icon={Timer} title="เวลาคิดของ AI" subtitle="ใช้เมื่อระบบต้องใช้วิธีละเอียด (CP-SAT) — ค่าเริ่มต้นของปุ่ม “สร้างตาราง” เปลี่ยนเฉพาะครั้งนั้นได้" />
            <select value={prefs.time_limit_seconds} onChange={(e) => set("time_limit_seconds", Number(e.target.value))} disabled={!canEdit}
              className="w-full rounded-xl border border-sage-100 bg-white px-3 py-2 text-sm sm:max-w-sm">
              <option value={0}>อัตโนมัติตามขนาดข้อมูล (แนะนำ)</option>
              {[30, 60, 120, 300, 600].map((n) => <option key={n} value={n}>{n} วินาที</option>)}
            </select>
          </Card>

          <Card>
            <CardHeader icon={School} title="หัวตารางและไฟล์ส่งออก" subtitle="แสดงที่หัวตารางเรียน, PDF และไฟล์ส่งออก (โลโก้ตั้งที่หน้าตารางเรียน → ตั้งค่าหัวตาราง)" />
            <div className="grid gap-4 sm:grid-cols-2">
              <label className="block text-xs font-semibold text-ink-500 sm:col-span-2">ชื่อโรงเรียน
                <input value={school.school_name} maxLength={200} onChange={(e) => setSchool({ ...school, school_name: e.target.value })} disabled={!canEdit}
                  className="mt-1 w-full rounded-xl border border-sage-100 bg-white px-3 py-2 text-sm" />
              </label>
              <label className="block text-xs font-semibold text-ink-500">ชื่อกิจกรรมหน้าเสาธง
                <input value={school.assembly_label} maxLength={60} onChange={(e) => setSchool({ ...school, assembly_label: e.target.value })} disabled={!canEdit}
                  className="mt-1 w-full rounded-xl border border-sage-100 bg-white px-3 py-2 text-sm" />
              </label>
              <label className="block text-xs font-semibold text-ink-500">เวลากิจกรรมหน้าเสาธง
                <input value={school.assembly_time} maxLength={20} placeholder="07:40-08:00" onChange={(e) => setSchool({ ...school, assembly_time: e.target.value })} disabled={!canEdit}
                  className="mt-1 w-full rounded-xl border border-sage-100 bg-white px-3 py-2 text-sm" />
                <span className="mt-1 block text-[11px] font-normal text-ink-500">เว้นว่าง = ไม่แสดงคอลัมน์นี้ในตาราง</span>
              </label>
            </div>
          </Card>

          <Card>
            <CardHeader icon={SlidersHorizontal} title="เงื่อนไขการจัดคาบ" subtitle="เปิด = ให้ AI พยายามทำให้ได้ · ปิด = ไม่นำมาคิด (ข้อที่ปิดอาจทำให้ตารางสวยน้อยลงแต่จัดง่ายขึ้น)" />
            <ul className="divide-y divide-sage-100">
              {TOGGLES.map((t) => (
                <li key={t.key} className="flex items-center justify-between gap-4 py-3">
                  <div className="min-w-0">
                    <div className="text-sm font-semibold text-ink-800">{t.label}</div>
                    <div className="text-xs text-ink-500">{t.hint}</div>
                  </div>
                  <Switch on={prefs[t.key] as boolean} onChange={(v) => set(t.key, v as never)} disabled={!canEdit} label={t.label} />
                </li>
              ))}
            </ul>
          </Card>

          <Card>
            <CardHeader icon={SlidersHorizontal} title="ข้อมูลที่ตั้งที่หน้าอื่น" subtitle="เป็นข้อมูลรายครู/รายกลุ่ม จึงตั้งที่หน้าเฉพาะของมัน" />
            <ul className="space-y-1.5 text-sm text-ink-700">
              <li>• ช่วงเวลาที่ครูไม่ว่างสอน และกิจกรรมคาบตายตัว (โฮมรูม ชุมนุม) — <Link className="font-semibold text-sage-700 underline" to="/data">ไปหน้าจัดการข้อมูล</Link></li>
              <li>• จำนวนวันเรียนและคาบต่อวัน มาจากไฟล์คาบเวลาที่นำเข้า — <Link className="font-semibold text-sage-700 underline" to="/import">ไปหน้านำเข้าข้อมูล</Link></li>
              <li>• สีของวิชา — ตั้งที่หน้า <Link className="font-semibold text-sage-700 underline" to="/timetable">ดูตารางเรียน</Link></li>
            </ul>
          </Card>

          <Card>
            <details>
              <summary className="flex cursor-pointer list-none items-center justify-between text-sm font-bold text-ink-800">ขั้นสูง <ChevronDown size={16} /></summary>
              <p className="mt-2 text-xs text-ink-500">ปกติไม่ต้องแก้ — เว้นว่างไว้ให้ระบบใช้ค่ามาตรฐาน</p>
              <div className="mt-3 grid gap-4 sm:grid-cols-2">
                <label className="block text-xs font-semibold text-ink-500">เลขสุ่มเริ่มต้น (random seed)
                  <input type="number" min={0} value={prefs.random_seed ?? ""} disabled={!canEdit}
                    onChange={(e) => set("random_seed", e.target.value === "" ? null : Math.max(0, Math.floor(Number(e.target.value))))}
                    className="mt-1 w-full rounded-xl border border-sage-100 bg-white px-3 py-2 text-sm" />
                  <span className="mt-1 block text-[11px] font-normal text-ink-500">เปลี่ยนเลขเพื่อให้ AI ลองจัดตารางคนละแบบ</span>
                </label>
                <label className="block text-xs font-semibold text-ink-500">จำนวนแกนประมวลผลที่ใช้
                  <input type="number" min={1} max={64} value={prefs.num_workers ?? ""} disabled={!canEdit}
                    onChange={(e) => set("num_workers", e.target.value === "" ? null : Math.min(64, Math.max(1, Math.floor(Number(e.target.value)))))}
                    className="mt-1 w-full rounded-xl border border-sage-100 bg-white px-3 py-2 text-sm" />
                  <span className="mt-1 block text-[11px] font-normal text-ink-500">เครื่องที่ช้าหรือใช้ร่วมกับงานอื่นให้ลดลง</span>
                </label>
              </div>
            </details>
          </Card>
        </div>

        <Card className="lg:sticky lg:top-4">
          <CardHeader icon={ShieldCheck} title="เงื่อนไขที่ใช้เสมอ" subtitle="กฎบังคับ — ปิดไม่ได้ ตารางที่ผิดกฎจะไม่ถูกยอมรับ" />
          <ul className="space-y-1.5 text-sm text-ink-700">
            {solver.data.hard_constraints.map((h) => (
              <li key={h.id} className="flex gap-2"><span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-sage-500" /><span>{h.label}</span></li>
            ))}
          </ul>
          <p className="mt-4 border-t border-sage-100 pt-3 text-[11px] text-ink-500">ก่อนสร้างตาราง ตรวจข้อมูลครู วิชา ห้อง กลุ่มเรียน และความจุห้องให้ครบ จะช่วยลดโอกาสจัดตารางไม่ได้</p>
        </Card>
      </div>
      <AnimatePresence>{toast && <Toast {...toast} onClose={() => setToast(null)} />}</AnimatePresence>
    </>
  );
}
