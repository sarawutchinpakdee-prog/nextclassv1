import { FlaskConical, Loader2, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { DAY_TH } from "../lib/meta";
import { planningApi, type PracticalLimit as Limit } from "../lib/planningApi";
import { Card, CardHeader, ErrorBox } from "./ui";

const DAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"];

/** Limit on practical subjects per day for one class group (or every group), set BEFORE generating the timetable.
 * Saved as an active constraint, so the next run uses it with no proposal / preview step. */
export default function PracticalLimit({ groupId, groupName, isAdmin }: { groupId: string | null; groupName?: string; isAdmin: boolean }) {
  const [limits, setLimits] = useState<Limit[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [day, setDay] = useState("");
  const [max, setMax] = useState(1);
  const [all, setAll] = useState(groupId === null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  const load = () => { setErr(null); planningApi.practicalLimits().then((r) => setLimits(r.limits)).catch((e) => setErr(e.message)); };
  useEffect(load, []);
  useEffect(() => setAll(groupId === null), [groupId]);

  const save = async () => {
    setBusy(true); setMsg(null);
    try {
      const r = await planningApi.savePracticalLimit({ group_id: all ? null : groupId, day: day || null, max_subjects: max });
      setMsg(r.warnings.length ? `บันทึกแล้ว แต่มีข้อควรระวัง: ${r.warnings.join(" · ")}` : "บันทึกแล้ว — มีผลตอนสั่งจัดตารางครั้งถัดไป");
      load();
    } catch (e) { setMsg(`บันทึกไม่สำเร็จ: ${(e as Error).message}`); } finally { setBusy(false); }
  };
  const remove = async (id: string) => { try { await planningApi.removePracticalLimit(id); load(); } catch (e) { setMsg((e as Error).message); } };

  const label = (l: Limit) => `${l.group_id ? `กลุ่ม ${l.group_id}` : "ทุกกลุ่มเรียน"} · ${l.day ? `วัน${DAY_TH[l.day] ?? l.day}` : "ทุกวัน"} · ไม่เกิน ${l.max_subjects} วิชา`;

  return (
    <Card className="mt-4" delay={0.05}>
      <CardHeader icon={FlaskConical} title="จำกัดวิชาปฏิบัติต่อวัน"
        subtitle={isAdmin ? "ตั้งก่อนสั่งจัดตาราง — เช่น แต่ละกลุ่มมีวิชาปฏิบัติได้ไม่เกิน 1 วิชาต่อวัน (เลือกเฉพาะวันได้)" : "ดูได้อย่างเดียว — เฉพาะผู้ดูแลระบบที่แก้ไขได้"} />
      {err ? <ErrorBox message={err} onRetry={load} /> : (
        <>
          {isAdmin && (
            <div className="flex flex-wrap items-end gap-3 text-sm">
              <label className="grid gap-1 text-xs text-ink-500">ใช้กับ
                <select className="rounded-xl border border-sage-100 bg-white/80 px-2 py-2" value={all ? "all" : "one"} onChange={(e) => setAll(e.target.value === "all")}>
                  <option value="all">ทุกกลุ่มเรียน</option>
                  {groupId && <option value="one">เฉพาะ {groupName ?? groupId}</option>}
                </select>
              </label>
              <label className="grid gap-1 text-xs text-ink-500">วัน
                <select className="rounded-xl border border-sage-100 bg-white/80 px-2 py-2" value={day} onChange={(e) => setDay(e.target.value)}>
                  <option value="">ทุกวัน</option>
                  {DAYS.map((d) => <option key={d} value={d}>{DAY_TH[d] ?? d}</option>)}
                </select>
              </label>
              <label className="grid gap-1 text-xs text-ink-500">ไม่เกิน (วิชา/วัน)
                <input type="number" min={0} max={10} value={max} onChange={(e) => setMax(Math.max(0, Math.min(10, Number(e.target.value) || 0)))}
                  className="w-24 rounded-xl border border-sage-100 bg-white/80 px-2 py-2" />
              </label>
              <button className="btn-primary" disabled={busy} onClick={save}>{busy && <Loader2 size={15} className="animate-spin" />} เพิ่มเงื่อนไข</button>
            </div>
          )}
          {msg && <p className="mt-2 text-xs text-ink-600">{msg}</p>}
          <ul className="mt-3 space-y-1.5 text-sm">
            {limits?.length === 0 && <li className="text-xs text-ink-400">ยังไม่มีเงื่อนไข</li>}
            {limits?.map((l) => (
              <li key={l.id} className="flex items-center justify-between rounded-xl bg-sage-50/70 px-3 py-2">
                <span>{label(l)}</span>
                {isAdmin && <button className="text-rose-500 hover:text-rose-700" title="ลบ" onClick={() => remove(l.id)}><Trash2 size={15} /></button>}
              </li>
            ))}
          </ul>
        </>
      )}
    </Card>
  );
}
