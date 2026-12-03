import { Loader2, Users2, X } from "lucide-react";
import { useEffect, useState } from "react";
import { planningApi, type JointItem, type JointView } from "../lib/planningApi";
import { Card, CardHeader, ErrorBox } from "./ui";

/** Joint lessons (เรียนรวม): groups that study the same subject with the same teacher are timetabled together —
 * same periods, one room that holds them all, one teacher who teaches once. Set before generating the timetable. */
export default function JointLessons({ isAdmin, onChanged }: { isAdmin: boolean; onChanged?: () => void }) {
  const [view, setView] = useState<JointView | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  const load = () => { setErr(null); planningApi.jointLessons().then(setView).catch((e) => setErr(e.message)); };
  useEffect(load, []);

  const run = async (fn: () => Promise<JointView>, ok: string) => {
    setBusy(true); setMsg(null);
    try { setView(await fn()); setMsg(ok); onChanged?.(); } catch (e) { setMsg(`ทำไม่สำเร็จ: ${(e as Error).message}`); } finally { setBusy(false); }
  };
  const ids = (c: JointItem) => c.groups.map((g) => g.assignment_id);
  const label = (c: JointItem) => `${c.subject_id} ${c.subject_name} · ${c.teacher_name} · ${c.periods} คาบ · ${c.groups.map((g) => g.class_name).join(" + ")} (${c.students} คน)`;

  const okCands = view ? view.candidates.filter((c) => c.problems.length === 0) : [];
  const badSets = view ? view.sets.filter((c) => c.problems.length > 0) : [];

  return (
    <Card className="mt-4" delay={0.05}>
      <CardHeader icon={Users2} title="เรียนรวม (หลายกลุ่มเรียนพร้อมกัน)"
        subtitle="วิชาเดียวกัน ครูคนเดียวกัน จำนวนคาบเท่ากัน ของหลายกลุ่ม จะถูกจัดให้เรียนช่วงเวลาเดียวกันในห้องเดียว (ห้องต้องจุทุกกลุ่มรวมกัน) — ตั้งก่อนสร้างตาราง"
        action={isAdmin && view && okCands.length > 0 ? (
          <button className="btn-primary" disabled={busy} onClick={() => run(() => planningApi.saveJoint(okCands.map(ids)), `ตั้งเรียนรวม ${okCands.length} วิชาแล้ว`)}>
            {busy && <Loader2 size={15} className="animate-spin" />} ตั้งเรียนรวมทั้งหมดที่ทำได้ ({okCands.length})
          </button>
        ) : undefined} />
      {err ? <ErrorBox message={err} onRetry={load} /> : !view ? null : (
        <>
          {msg && <p className="mb-2 text-xs text-ink-600">{msg}</p>}
          {badSets.length > 0 && <p className="mb-2 rounded-xl bg-rose-50 px-3 py-2 text-xs font-semibold text-rose-700">มีชุดเรียนรวม {badSets.length} ชุดที่จัดไม่ได้ ทำให้สร้างตารางไม่สำเร็จ — กด X ยกเลิกชุดที่มีแถบสีแดงด้านล่าง</p>}
          <h4 className="mb-1.5 text-xs font-bold text-ink-500">เรียนรวมอยู่แล้ว ({view.sets.length})</h4>
          <ul className="mb-3 space-y-1.5 text-sm">
            {view.sets.length === 0 && <li className="text-xs text-ink-400">ยังไม่มี</li>}
            {view.sets.map((c) => (
              <li key={c.key} className={`flex items-center justify-between gap-2 rounded-xl px-3 py-2 ${c.problems.length ? "bg-rose-50" : "bg-emerald-50"}`}>
                <span>{label(c)}{c.problems.map((m, k) => <span key={k} className="mt-0.5 block text-xs font-semibold text-rose-700">⚠ {m}</span>)}</span>
                {isAdmin && <button className="text-rose-500 hover:text-rose-700" title="ยกเลิกเรียนรวม" disabled={busy}
                  onClick={() => run(() => planningApi.removeJoint(c.key!), "ยกเลิกแล้ว")}><X size={15} /></button>}
              </li>
            ))}
          </ul>
          <h4 className="mb-1.5 text-xs font-bold text-ink-500">ที่ระบบเห็นว่าเรียนรวมได้ ({view.candidates.length})</h4>
          <ul className="space-y-1.5 text-sm">
            {view.candidates.length === 0 && <li className="text-xs text-ink-400">ไม่มีวิชาที่ซ้ำกันข้ามกลุ่ม</li>}
            {view.candidates.map((c, i) => (
              <li key={i} className="flex items-center justify-between gap-2 rounded-xl bg-sage-50/70 px-3 py-2">
                <span>{label(c)}{c.problems.map((m, k) => <span key={k} className="mt-0.5 block text-xs font-semibold text-amber-700">เรียนรวมไม่ได้: {m}{m.includes("จุ") && " (ถ้าห้องจริงรับได้ เปิดตัวเลือก “ไม่ตรวจว่าห้องจุทุกกลุ่มรวมกัน” ที่หน้าตั้งค่าการจัดตาราง)"}</span>)}</span>
                {isAdmin && <button className="btn-ghost px-2 py-1 text-xs" disabled={busy || c.problems.length > 0}
                  onClick={() => run(() => planningApi.saveJoint([ids(c)]), "ตั้งเรียนรวมแล้ว — มีผลตอนสร้างตารางครั้งถัดไป")}>เรียนรวม</button>}
              </li>
            ))}
          </ul>
        </>
      )}
    </Card>
  );
}
