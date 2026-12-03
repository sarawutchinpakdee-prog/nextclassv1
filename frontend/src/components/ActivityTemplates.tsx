import { CalendarClock, Check, Loader2, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { DAY_TH, cn } from "../lib/meta";
import { planningApi, type ActivityPreview, type ActivityTemplate } from "../lib/planningApi";
import { AnimatePresence } from "framer-motion";
import { Card, CardHeader, ErrorBox, Spinner, Toast } from "./ui";

type Tpl = ActivityTemplate & { applied?: boolean };

/** One-click fixed-time activities (กิจกรรมองค์การวิชาชีพ, โฮมรูม, ชมรม). Writes ordinary rows: an activity subject,
 * one assignment per group (homeroom teacher) and hard fixed_slot constraints; groups without a usable homeroom
 * teacher get the time reserved (unavailable) instead. */
export default function ActivityTemplates({ isAdmin, onChanged }: { isAdmin: boolean; onChanged?: () => void }) {
  const [list, setList] = useState<Tpl[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [active, setActive] = useState<string | null>(null);
  const [day, setDay] = useState("");
  const [periods, setPeriods] = useState<number[]>([]);
  const [prev, setPrev] = useState<ActivityPreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [toast, setToast] = useState<{ kind: "success" | "error"; message: string } | null>(null);

  const load = () => {
    setErr(null);
    planningApi.templates().then((r) => setList(r.templates as Tpl[])).catch((e) => setErr(e.message));
  };
  useEffect(load, []);

  const pick = (t: Tpl) => {
    setActive(t.key); setDay(t.day); setPeriods(t.periods); setMsg(null); setPrev(null);
  };
  useEffect(() => {
    if (!active) return;
    let stop = false;
    planningApi.previewActivity({ key: active, day, periods }).then((p) => { if (!stop) setPrev(p); })
      .catch((e) => { if (!stop) { setPrev(null); setMsg((e as Error).message); } });
    return () => { stop = true; };
  }, [active, day, periods]);
  const apply = async () => {
    if (!active) return;
    setBusy(true); setMsg(null);
    try {
      const r = await planningApi.applyActivity({ key: active, day, periods });
      setToast({ kind: "success", message: `ใส่แล้ว: ${r.created.assignments ?? 0} กลุ่มมีคาบกิจกรรม (fixed_slot ${r.created.fixed_slot ?? 0} แถว)` +
        ((r.created.reserved ?? 0) ? `, กันเวลา ${r.created.reserved} แถว` : "") + " — สั่งจัดตารางใหม่เพื่อให้มีผล" });
      load(); onChanged?.();
    } catch (e) { setToast({ kind: "error", message: `ใส่ไม่สำเร็จ: ${(e as Error).message}` }); } finally { setBusy(false); }
  };
  const remove = async (key: string) => {
    setBusy(true); setMsg(null);
    try {
      const r = await planningApi.removeActivity(key);
      setToast({ kind: "success", message: `เอาออกแล้ว ${r.removed} แถว` });
      load(); onChanged?.();
    } catch (e) { setToast({ kind: "error", message: `เอาออกไม่สำเร็จ: ${(e as Error).message}` }); } finally { setBusy(false); }
  };

  const allPeriods = Array.from({ length: 12 }, (_, i) => i + 1);
  return (
    <Card className="mt-4" delay={0.05}>
      <CardHeader icon={CalendarClock} title="เทมเพลตกิจกรรมเวลาตายตัว"
        subtitle="เลือกกิจกรรม ปรับวัน/คาบ แล้วกดใส่ทีเดียว ระบบเขียนเป็นเงื่อนไข fixed_slot ให้ทุกกลุ่มเรียน" />
      {err ? <ErrorBox message={err} onRetry={load} /> : !list ? <Spinner /> : (
        <>
          <div className="grid gap-2 sm:grid-cols-3">
            {list.map((t) => (
              <button key={t.key} type="button" onClick={() => pick(t)}
                className={cn("rounded-2xl border p-3 text-left text-sm transition",
                  active === t.key ? "border-sage-300 bg-sage-50" : "border-sage-100 bg-white/70 hover:border-sage-200")}>
                <div className="flex items-center justify-between gap-2 font-semibold text-ink-900">
                  {t.name}
                  {t.applied && <span className="chip bg-sage-100 px-1.5 text-[10px] text-sage-700"><Check size={11} /> ใส่แล้ว</span>}
                </div>
                <div className="mt-0.5 text-xs text-ink-500">{t.description}</div>
                <div className="mt-1 text-xs text-ink-400">ค่าเริ่มต้น: {DAY_TH[t.day] ?? t.day} คาบ {t.periods.join(", ") || "-"}</div>
              </button>
            ))}
          </div>

          {active && (
            <div className="mt-4 space-y-3 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-ink-500">วัน</span>
                {["MON", "TUE", "WED", "THU", "FRI", "SAT"].map((d) => (
                  <button key={d} type="button" onClick={() => setDay(d)} disabled={!isAdmin}
                    className={cn("rounded-xl border px-2.5 py-1 text-xs font-semibold",
                      day === d ? "border-sage-300 bg-sage-100 text-sage-800" : "border-sage-100 bg-white/70 text-ink-500")}>{DAY_TH[d]} {d}</button>
                ))}
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="mr-1 text-ink-500">คาบ</span>
                {allPeriods.map((p) => {
                  const on = periods.includes(p);
                  return (
                    <button key={p} type="button" disabled={!isAdmin}
                      onClick={() => setPeriods((cur) => on ? cur.filter((x) => x !== p) : [...cur, p].sort((a, b) => a - b))}
                      className={cn("h-8 w-8 rounded-lg border text-xs font-semibold",
                        on ? "border-sage-300 bg-sage-100 text-sage-800" : "border-sage-100 bg-white/70 text-ink-400")}>{p}</button>
                  );
                })}
              </div>

              {prev && (
                <div className="rounded-2xl border border-sage-100 bg-white/60 p-3">
                  <div className="mb-2 text-xs font-semibold text-ink-700">
                    ตัวอย่าง: {prev.template.name} · {DAY_TH[prev.template.day]} คาบ {prev.template.periods.join(", ")} · {prev.groups.length} กลุ่มเรียน
                  </div>
                  <ul className="max-h-48 space-y-1 overflow-y-auto text-xs">
                    {prev.groups.map((g) => (
                      <li key={g.class_id} className="flex flex-wrap gap-x-2">
                        <span className="font-semibold text-ink-900">{g.name}</span>
                        {g.status === "assign"
                          ? <span className="text-sage-700">ครูที่ปรึกษา {g.teacher_name ?? g.teacher_id} สอนกิจกรรม</span>
                          : <span className="text-amber-700">{g.reason || "กันเวลาไว้"}</span>}
                      </li>
                    ))}
                  </ul>
                  {prev.warnings.map((w) => <div key={w} className="mt-2 text-xs font-semibold text-amber-700">⚠ {w}</div>)}
                </div>
              )}

              {isAdmin ? (
                <div className="flex flex-wrap gap-2">
                  <button className="btn-primary" disabled={busy || !periods.length || !prev} onClick={apply}>
                    {busy ? <Loader2 size={15} className="animate-spin" /> : <Check size={15} />} ใส่กิจกรรมนี้
                  </button>
                  {list.find((t) => t.key === active)?.applied && (
                    <button className="btn-ghost" disabled={busy} onClick={() => remove(active)}><Trash2 size={15} /> เอาออก</button>
                  )}
                </div>
              ) : <div className="text-xs text-ink-400">เฉพาะผู้ดูแลระบบที่ใส่กิจกรรมได้</div>}
            </div>
          )}
          {msg && <div className="mt-3 text-xs font-semibold text-sage-700">{msg}</div>}
        </>
      )}
      <AnimatePresence>{toast && <Toast {...toast} onClose={() => setToast(null)} />}</AnimatePresence>
    </Card>
  );
}
