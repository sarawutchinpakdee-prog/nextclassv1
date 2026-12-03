import { Coffee, Loader2, Play } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { cn } from "../lib/meta";
import type { BreakInfo } from "../lib/types4";
import { Modal } from "./states";

/** Asked before every timetable generation: which periods are break time (every day), and how many periods a
 *  group may study back-to-back before it must get a break. Break times are saved to the timeslots data, so the
 *  timetable, exports and later checks all show them; the rest rule is kept with the run. */

const MAX_KEY = "nextclass.maxConsecutive";
const MAX_OPTIONS = [0, 2, 3, 4, 5, 6];

function savedMax(fallback: number): number {
  try {
    const v = localStorage.getItem(MAX_KEY);
    if (v !== null && MAX_OPTIONS.includes(Number(v))) return Number(v);
  } catch { /* storage blocked */ }
  return fallback;
}

export default function GenerateDialog({ open, onClose, onStart }: {
  open: boolean; onClose: () => void; onStart: (body: { max_consecutive_periods: number; breaks: Record<number, boolean> }) => Promise<void>;
}) {
  const [info, setInfo] = useState<BreakInfo | null>(null);
  const [err, setErr] = useState<string | null>(null);
  // period -> break? (null = some days only, left as it is)
  const [pick, setPick] = useState<Record<number, boolean | null>>({});
  const [maxRun, setMaxRun] = useState(4);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    setInfo(null); setErr(null);
    api.breaks().then((b) => {
      setInfo(b);
      setPick(Object.fromEntries(b.periods.map((p) => [p.period, p.state === "break" ? true : p.state === "mixed" ? null : false])));
      setMaxRun(savedMax(b.max_consecutive_periods || 4));
    }).catch((e) => setErr(e instanceof Error ? e.message : String(e)));
  }, [open]);

  const initial = (p: number) => {
    const s = info?.periods.find((x) => x.period === p)?.state;
    return s === "break" ? true : s === "mixed" ? null : false;
  };
  const chosen = info?.periods.filter((p) => pick[p.period] === true) ?? [];

  async function start() {
    const breaks: Record<number, boolean> = {};
    for (const [k, v] of Object.entries(pick)) if (v !== null && v !== initial(Number(k))) breaks[Number(k)] = v;
    try { localStorage.setItem(MAX_KEY, String(maxRun)); } catch { /* storage blocked */ }
    setBusy(true);
    try { await onStart({ max_consecutive_periods: maxRun, breaks }); onClose(); }
    catch (e) { setErr(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(false); }
  }

  return (
    <Modal open={open} onClose={onClose} wide title={<span className="inline-flex items-center gap-2"><Coffee size={18} /> ก่อนสร้างตาราง: ตั้งเวลาพัก</span>}
      footer={<>
        <button className="btn-ghost" onClick={onClose} disabled={busy}>ยกเลิก</button>
        <button className="btn-primary" onClick={start} disabled={busy || !info}>
          {busy ? <Loader2 size={16} className="animate-spin" /> : <Play size={16} />} สร้างตาราง
        </button>
      </>}>
      {err && <p className="mb-3 rounded-xl bg-rose-50 px-3 py-2 text-sm text-rose-700">{err}</p>}
      {!info ? (!err && <p className="flex items-center gap-2 text-sm text-ink-500"><Loader2 size={16} className="animate-spin" /> กำลังโหลดคาบเวลา…</p>) : (
        <div className="space-y-5">
          <section>
            <h3 className="text-sm font-bold text-ink-800">1. พักกี่โมง? <span className="font-normal text-ink-500">เลือกคาบที่เป็นเวลาพัก (ทุกวัน) — กดซ้ำเพื่อยกเลิก</span></h3>
            <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-4">
              {info.periods.map((p) => {
                const v = pick[p.period];
                return (
                  <button key={p.period} type="button" aria-pressed={v === true}
                    onClick={() => setPick((x) => ({ ...x, [p.period]: !(x[p.period] === true) }))}
                    className={cn("rounded-xl border px-2 py-2 text-left text-xs transition",
                      v === true ? "border-amber-400 bg-amber-50 text-amber-900" : v === null ? "border-dashed border-amber-300 bg-white text-ink-700" : "border-sage-100 bg-white text-ink-700 hover:border-sage-300")}>
                    <div className="font-bold">คาบ {p.period}{v === true && " · พัก"}</div>
                    <div className="tabular-nums text-ink-500">{p.start_time} - {p.end_time}</div>
                    {v === null && <div className="text-[10px] text-amber-700">พักบางวัน (คงเดิม)</div>}
                    {p.activity && <div className="text-[10px] text-ink-400">มีกิจกรรมบางวัน</div>}
                  </button>
                );
              })}
            </div>
            <p className="mt-2 text-xs text-ink-500">
              {chosen.length ? <>เวลาพัก: <b>{chosen.map((p) => `${p.start_time}-${p.end_time}`).join(", ")}</b> — ไม่มีวิชาไหนถูกจัดลงช่วงนี้</>
                : <span className="text-amber-700">ยังไม่ได้เลือกเวลาพัก — ตารางอาจมีเรียนตลอดทั้งวัน</span>}
            </p>
          </section>

          <section>
            <h3 className="text-sm font-bold text-ink-800">2. เรียนติดกันได้สูงสุดกี่คาบ?</h3>
            <div className="mt-2 flex flex-wrap gap-2">
              {MAX_OPTIONS.map((n) => (
                <button key={n} type="button" aria-pressed={maxRun === n} onClick={() => setMaxRun(n)}
                  className={cn("rounded-xl border px-3 py-1.5 text-sm transition", maxRun === n ? "border-sage-500 bg-sage-600 text-white" : "border-sage-100 bg-white text-ink-700 hover:border-sage-300")}>
                  {n === 0 ? "ไม่จำกัด" : `${n} คาบ`}
                </button>
              ))}
            </div>
            <p className="mt-2 text-xs text-ink-500">{maxRun ? `เรียนครบ ${maxRun} คาบติดกันแล้ว ต้องมีคาบว่างหรือเวลาพักก่อนเรียนต่อ` : "ไม่บังคับให้มีคาบว่างระหว่างวัน"}</p>
          </section>

          <p className="rounded-xl bg-sage-50 px-3 py-2 text-[11px] text-ink-500">
            เวลาพักที่เลือกจะบันทึกลงข้อมูลคาบเวลา (ใช้กับตารางที่สร้างครั้งต่อไปด้วย และแสดงเป็นช่อง “พัก” ในตาราง/PDF) · ถ้าเงื่อนไขเข้มเกินจนจัดไม่ได้ ระบบจะแจ้งสาเหตุ
          </p>
        </div>
      )}
    </Modal>
  );
}
