import { AnimatePresence } from "framer-motion";
import { ArrowRight, CircleX, Loader2, Play, Settings, Wand2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { cn, statusTh } from "../lib/meta";
import { useAsync } from "../lib/useAsync";
import GenerateDialog from "./GenerateDialog";
import { Card, CardHeader, Toast } from "./ui";

/** Second half of step 2 of the admin flow: "สร้างตาราง". Shown right under the data check, so the button appears at the moment the
 *  data is known to be good. Owns the whole run lifecycle (start, progress, cancel) and, when a run finishes,
 *  points to the version page where the result is confirmed. */
export default function GenerateCard({ ready, blockedReason }: { ready: boolean; blockedReason?: string }) {
  const [limit, setLimit] = useState(0);   // 0 = auto: the server picks the time from the size of the data
  const rec = useAsync(() => api.recommendedTime().catch(() => null), []);
  // the settings page must be saved once before the first generation
  const cfg = useAsync(() => api.solverSettings().catch(() => null), []);
  // the solver time starts from the saved default (settings page); the list here only changes this run
  useEffect(() => { if (cfg.data) setLimit(cfg.data.prefs.time_limit_seconds); }, [cfg.data]);
  // the settings page must be checked and saved before EVERY generation (the flag is cleared when a run starts)
  const confirmed = localStorage.getItem("nc_settings_confirmed") === "1";
  const needSettings = !!cfg.data && (!cfg.data.configured || !confirmed);
  const [askBreaks, setAskBreaks] = useState(false);
  const [gen, setGen] = useState<{ id: number; state: string; message?: string | null; elapsed?: number | null; limit?: number | null } | null>(null);
  const [done, setDone] = useState<{ id: number; ok: boolean } | null>(null);
  const [toast, setToast] = useState<{ kind: "success" | "error"; message: string } | null>(null);
  const fail = (e: unknown) => setToast({ kind: "error", message: e instanceof Error ? e.message : String(e) });

  // coming back to the page while a run is still going: pick it up again
  useEffect(() => {
    api.historyList().then((h) => {
      const r = h.runs.find((x) => x.state === "queued" || x.state === "running");
      if (r) setGen({ id: r.id, state: r.state });
    }).catch(() => undefined);
  }, []);

  async function generate(opts: { max_consecutive_periods: number; breaks: Record<number, boolean> }) {
    localStorage.removeItem("nc_settings_confirmed");
    const r = await api.generate(limit ? { time_limit_seconds: limit, ...opts } : { auto_time: true, ...opts });
    setDone(null);
    setGen({ id: r.schedule_id, state: r.state });
    if (r.time_reason) setToast({ kind: "success", message: `เริ่มจัดตาราง #${r.schedule_id} — ${r.time_reason}` });
  }

  useEffect(() => {
    if (!gen || !["queued", "running"].includes(gen.state)) return;
    const t = setTimeout(async () => {
      try {
        const s = await api.runStatus(gen.id);
        setGen({ id: gen.id, state: s.state, message: s.message, elapsed: s.elapsed_seconds, limit: s.time_limit_seconds });
        if (!["queued", "running"].includes(s.state)) {
          const ok = s.schedule_status === "ready";
          setDone({ id: gen.id, ok });
          setToast(ok
            ? { kind: "success", message: `สร้างตาราง #${gen.id} สำเร็จ (${statusTh(s.solver_status)}) — ไปขั้นที่ 3 เพื่อตรวจและยืนยัน` }
            : s.state === "cancelled" ? { kind: "success", message: `ยกเลิกการจัดตาราง #${gen.id} แล้ว — กด “สร้างตาราง” เพื่อลองใหม่ได้ทันที` }
            : { kind: "error", message: `ตาราง #${gen.id}: ${statusTh(s.schedule_status ?? s.state)} ${s.message ?? ""}` });
        }
      } catch (e) { fail(e); setGen(null); }
    }, 1200);
    return () => clearTimeout(t);
  }, [gen]);

  async function cancelGen() {
    if (!gen) return;
    try { await api.cancelRun(gen.id); } catch (e) { fail(e); }
  }

  const running = !!gen && ["queued", "running"].includes(gen.state);
  return (
    <Card delay={0.06} className={cn("mb-4 border-2 border-sage-400 shadow-lg", ready && "ring-4 ring-sage-200/70")}>
      <CardHeader icon={Wand2} title="สร้างตาราง" subtitle={ready ? "ข้อมูลพร้อมแล้ว — ให้ AI จัดตาราง (OR-Tools) แล้วตรวจซ้ำอัตโนมัติ" : "แก้ข้อมูลให้ผ่านการตรวจสอบก่อน จึงจะสร้างตารางได้"} />
      <div className="grid gap-4 md:grid-cols-[minmax(0,1fr)_auto] md:items-end">
        <label className="block text-xs font-semibold text-ink-500">เวลาให้ AI คิด
          <select value={limit} onChange={(e) => setLimit(Number(e.target.value))} disabled={!ready || running}
            className="mt-1 w-full rounded-xl border border-sage-100 bg-white px-3 py-2 text-sm">
            <option value={0}>อัตโนมัติตามขนาดข้อมูล (แนะนำ){rec.data ? ` ≈ ${rec.data.seconds} วินาที` : ""}</option>
            {[30, 60, 120, 300, 600].map((s) => <option key={s} value={s}>{s} วินาที</option>)}
          </select>
          {limit === 0 && rec.data && <span className="mt-1 block text-[11px] font-normal text-ink-500">{rec.data.reason}</span>}
        </label>
        <div className="flex flex-col gap-2 sm:flex-row md:flex-col">
          {needSettings && ready && !running ? (
            <Link className="btn-primary" to="/settings"><Settings size={16} /> ไปตั้งค่าการจัดตารางก่อน</Link>
          ) : (
            <button className="btn-primary" onClick={() => setAskBreaks(true)} disabled={!ready || running || cfg.loading} title={!ready ? blockedReason : undefined}>
              {running ? <><Loader2 size={16} className="animate-spin" /> กำลังจัดตาราง #{gen!.id} ({statusTh(gen!.state)})</> : <><Play size={16} /> สร้างตาราง</>}
            </button>
          )}
          {running && <button className="btn-ghost text-rose-700" onClick={cancelGen}><CircleX size={16} /> ยกเลิกการคำนวณ</button>}
        </div>
      </div>
      {running && <Progress state={gen!.state} elapsed={gen!.elapsed} limit={gen!.limit} />}
      {needSettings && ready && <p className="mt-3 rounded-xl bg-amber-50 px-3 py-2 text-xs font-semibold text-amber-800">ก่อนสร้างตารางทุกครั้ง ต้องไปตรวจและกด “บันทึกการตั้งค่า” ที่หน้า ตั้งค่าการจัดตาราง ก่อน</p>}
      {!ready && blockedReason && <p className="mt-3 text-xs font-semibold text-rose-600">{blockedReason}</p>}
      {done?.ok && (
        <div className="mt-4 flex flex-wrap items-center justify-between gap-2 rounded-2xl bg-sage-50 px-4 py-3 text-sm">
          <span className="font-semibold text-sage-800">ตาราง #{done.id} จัดเสร็จแล้ว ยังไม่ถูกใช้จนกว่าจะกดยืนยัน</span>
          <Link className="btn-primary px-3 py-1.5 text-xs" to="/history">ไปตรวจและยืนยันตาราง <ArrowRight size={14} /></Link>
        </div>
      )}
      <p className="mt-3 text-[11px] text-ink-400">ใช้เงื่อนไขจาก <Link className="underline" to="/settings">ตั้งค่าการจัดตาราง</Link> · ระบบจะถามเวลาพักก่อนเริ่ม · ตารางใหม่ยังไม่ถูกใช้จนกว่าจะกด “ใช้เป็นตารางปัจจุบัน”</p>
      <GenerateDialog open={askBreaks} onClose={() => setAskBreaks(false)} onStart={generate} />
      <AnimatePresence>{toast && <Toast {...toast} onClose={() => setToast(null)} />}</AnimatePresence>
    </Card>
  );
}

/** Time-based progress bar: the solver searches up to `limit` seconds and may stop earlier once it is done,
 *  so the bar is capped at 95% until the run really finishes. */
function Progress({ state, elapsed, limit }: { state: string; elapsed?: number | null; limit?: number | null }) {
  const queued = state === "queued" || elapsed == null;
  const pct = queued || !limit ? 0 : Math.min(95, Math.round((elapsed! / limit) * 100));
  return (
    <div className="mt-4" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct}>
      <div className="mb-1 flex justify-between text-xs font-semibold text-ink-500">
        <span>{queued ? "รอคิวเริ่มคำนวณ…" : "AI กำลังจัดตาราง…"}</span>
        <span>{queued || !limit ? "" : `${pct}% · ${Math.round(elapsed!)} / สูงสุด ${Math.round(limit)} วินาที`}</span>
      </div>
      <div className="h-3 overflow-hidden rounded-full bg-sage-100">
        <div className={cn("h-full rounded-full bg-sage-500 transition-all duration-1000 ease-linear", queued && "w-1/4 animate-pulse")}
          style={queued ? undefined : { width: `${pct}%` }} />
      </div>
      {!queued && <p className="mt-1 text-[11px] text-ink-400">ถ้าจัดได้เร็วกว่าเวลาสูงสุด ระบบจะจบก่อนและหลอดจะเต็มทันที</p>}
    </div>
  );
}
