import { CalendarX2, Loader2, RotateCcw, Save } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { DAY_TH, cn } from "../lib/meta";
import { planningApi, type Availability } from "../lib/planningApi";
import { AnimatePresence } from "framer-motion";
import { Card, CardHeader, ErrorBox, Spinner, Toast } from "./ui";

const key = (d: string, p: number) => `${d}-${p}`;

/** Grid (days x periods) for one teacher: click or drag over the periods the teacher cannot teach, then save.
 * Saved as ordinary hard "unavailable" rows of constraints.csv, which the solver and validator already read. */
export default function TeacherAvailability({ teacherId, isAdmin, kind = "teacher" }: { teacherId: string; isAdmin: boolean; kind?: "teacher" | "room" }) {
  const room = kind === "room";
  const [data, setData] = useState<Availability | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [saved, setSaved] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState<{ kind: "success" | "error"; message: string } | null>(null);
  const drag = useRef<null | boolean>(null);   // true = selecting, false = clearing

  const load = () => {
    setErr(null); setData(null);
    (room ? planningApi.roomAvailability(teacherId) : planningApi.availability(teacherId)).then((d) => {
      const s = new Set(d.unavailable.map((c) => key(c.day, c.period)));
      setData(d); setSel(new Set(s)); setSaved(s);
    }).catch((e) => setErr(e.message));
  };
  useEffect(load, [teacherId, kind]);
  useEffect(() => {
    const up = () => { drag.current = null; };
    window.addEventListener("mouseup", up);
    return () => window.removeEventListener("mouseup", up);
  }, []);

  const teaching = useMemo(() => new Set(data?.teaching ?? []), [data]);
  const soft = useMemo(() => new Set((data?.soft_unavailable ?? []).map((c) => key(c.day, c.period))), [data]);
  const dirty = sel.size !== saved.size || [...sel].some((k) => !saved.has(k));

  const paint = (k: string, on: boolean) => setSel((prev) => {
    const n = new Set(prev);
    if (on) n.add(k); else n.delete(k);
    return n;
  });
  const toggleDay = (d: string) => {
    if (!data || !isAdmin) return;
    const ks = data.periods.map((p) => key(d, p)).filter((k) => teaching.has(k));
    const all = ks.every((k) => sel.has(k));
    setSel((prev) => { const n = new Set(prev); ks.forEach((k) => (all ? n.delete(k) : n.add(k))); return n; });
  };

  const allKeys = useMemo(() => [...teaching], [teaching]);
  const allClosed = allKeys.length > 0 && allKeys.every((k) => sel.has(k));
  const toggleAll = () => setSel(allClosed ? new Set() : new Set(allKeys));

  const save = async () => {
    setBusy(true);
    try {
      const cells = [...sel].map((k) => { const i = k.lastIndexOf("-"); return { day: k.slice(0, i), period: Number(k.slice(i + 1)) }; });
      const r = await (room ? planningApi.saveRoomAvailability(teacherId, cells) : planningApi.saveAvailability(teacherId, cells));
      setSaved(new Set(sel));
      setToast({ kind: "success", message: `บันทึกแล้ว ${room ? "ปิดห้อง" : "ไม่ว่าง"} ${r.saved} คาบ — มีผลตอนสั่งจัดตารางครั้งถัดไป` });
    } catch (e) {
      setToast({ kind: "error", message: `บันทึกไม่สำเร็จ: ${(e as Error).message}` });
    } finally { setBusy(false); }
  };

  return (
    <Card className="mt-4" delay={0.05}>
      <CardHeader icon={CalendarX2} title={data ? `${room ? "เปิด/ปิดห้อง" : "เวลาที่ไม่ว่าง"} — ${data.teacher.name} (${data.teacher.id})` : room ? "เปิด/ปิดห้อง" : "เวลาที่ไม่ว่างของครู"}
        subtitle={isAdmin ? (room ? "คลิกหรือลากผ่านช่องคาบที่ปิดห้อง (คลิกชื่อวันเพื่อปิดทั้งวัน หรือกด \"ปิดห้องตลอดเทอม\" — ตารางสอนใช้ซ้ำทุกสัปดาห์ จึงปิดทุกคาบ = ปิดตลอดเทอม) แล้วกดบันทึก" : "คลิกหรือลากผ่านช่องคาบที่ครูไม่ว่าง (คลิกชื่อวันเพื่อเลือกทั้งวัน) แล้วกดบันทึก") : "ดูได้อย่างเดียว — เฉพาะผู้ดูแลระบบที่แก้ไขได้"}
        action={isAdmin && data ? (
          <div className="flex gap-2">
            {room && <button className="btn-ghost" disabled={busy} onClick={toggleAll}>{allClosed ? "เปิดห้องใช้งานตามปกติ" : "ปิดห้องตลอดเทอม"}</button>}
            <button className="btn-ghost" disabled={!dirty || busy} onClick={() => setSel(new Set(saved))}><RotateCcw size={15} /> ยกเลิก</button>
            <button className="btn-primary" disabled={!dirty || busy} onClick={save}>
              {busy ? <Loader2 size={15} className="animate-spin" /> : <Save size={15} />} บันทึก
            </button>
          </div>
        ) : undefined} />
      {err ? <ErrorBox message={err} onRetry={load} /> : !data ? <Spinner /> : data.days.length === 0 ? (
        <div className="py-8 text-center text-sm text-ink-400">ยังไม่มีคาบเรียนในข้อมูลคาบเวลา (timeslots)</div>
      ) : (
        <>
          {room && (
            <div className="mb-3 flex flex-wrap items-center gap-2 text-xs">
              <span className="font-semibold text-ink-600">ปิดทั้งวัน:</span>
              {data.days.map((d) => {
                const ks = data.periods.map((p) => key(d, p)).filter((k) => teaching.has(k));
                const closed = ks.length > 0 && ks.every((k) => sel.has(k));
                return (
                  <button key={d} type="button" disabled={!isAdmin} aria-pressed={closed} onClick={() => toggleDay(d)}
                    className={cn("rounded-full border px-3 py-1.5 font-semibold transition",
                      closed ? "border-rose-300 bg-rose-100 text-rose-700" : "border-sage-200 bg-white/70 text-ink-600 hover:bg-sage-50")}>
                    {DAY_TH[d] ?? d}{closed ? " · ปิด" : ""}
                  </button>
                );
              })}
              <span className="text-ink-500">
                ปิดแล้ว {data.days.filter((d) => { const ks = data.periods.map((p) => key(d, p)).filter((k) => teaching.has(k)); return ks.length > 0 && ks.every((k) => sel.has(k)); }).length}/{data.days.length} วัน
              </span>
            </div>
          )}
          <div className="scrollbar-thin overflow-x-auto select-none">
            <table className="text-center text-xs">
              <thead>
                <tr>
                  <th className="px-2 py-1.5" />
                  {data.periods.map((p) => (
                    <th key={p} className="px-1 py-1.5 font-semibold text-ink-500">
                      <div>คาบ {p}</div>
                      <div className="text-[10px] font-normal text-ink-400">{data.times[String(p)] ?? ""}</div>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.days.map((d) => (
                  <tr key={d}>
                    <th className="whitespace-nowrap px-2 py-1 text-left">
                      <button type="button" disabled={!isAdmin} onClick={() => toggleDay(d)}
                        className={cn("rounded-lg px-2 py-1 font-semibold text-ink-700", isAdmin && "hover:bg-sage-50")}>{DAY_TH[d] ?? d} {d}</button>
                    </th>
                    {data.periods.map((p) => {
                      const k = key(d, p);
                      if (!teaching.has(k)) return <td key={p} className="p-0.5"><div className="h-9 w-14 rounded-lg bg-ink-100/40" title="ไม่ใช่คาบเรียน" /></td>;
                      const on = sel.has(k);
                      return (
                        <td key={p} className="p-0.5">
                          <button type="button" aria-pressed={on} disabled={!isAdmin}
                            title={on ? (room ? "ปิด" : "ไม่ว่าง") : soft.has(k) ? "ไม่สะดวก (soft)" : room ? "เปิด" : "ว่าง"}
                            onMouseDown={(e) => { e.preventDefault(); drag.current = !on; paint(k, !on); }}
                            onMouseEnter={() => { if (drag.current !== null) paint(k, drag.current); }}
                            onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); paint(k, !on); } }}
                            className={cn("relative h-9 w-14 rounded-lg border text-[11px] font-semibold transition",
                              on ? "border-rose-300 bg-rose-100 text-rose-700" : "border-sage-100 bg-white/70 text-ink-400",
                              isAdmin && !on && "hover:border-rose-200 hover:bg-rose-50")}>
                            {on ? (room ? "ปิด" : "ไม่ว่าง") : ""}
                            {soft.has(k) && <span className="absolute right-1 top-1 h-1.5 w-1.5 rounded-full bg-amber-400" />}
                          </button>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-ink-500">
            <span><span className="mr-1 inline-block h-2.5 w-2.5 rounded bg-rose-200 align-middle" />{room ? "ปิดห้อง" : "ไม่ว่าง"} ({sel.size} คาบ)</span>
            {soft.size > 0 && <span><span className="mr-1 inline-block h-2 w-2 rounded-full bg-amber-400 align-middle" />ไม่สะดวกแบบ soft (แก้ใน constraints.csv)</span>}
            {room && allClosed && <span className="font-semibold text-rose-600">ห้องนี้ปิดตลอดเทอม (ทุกคาบ)</span>}
            {dirty && <span className="font-semibold text-amber-600">ยังไม่ได้บันทึก</span>}
          </div>
        </>
      )}
      <AnimatePresence>{toast && <Toast {...toast} onClose={() => setToast(null)} />}</AnimatePresence>
    </Card>
  );
}
