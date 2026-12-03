import { History, Loader2, Plug, RefreshCw, ShieldCheck, Sparkles, Undo2 } from "lucide-react";
import { useState } from "react";
import { BOT_NAME, ChatThread, useNongTime } from "../components/NongTime";
import { useMe } from "../components/UserMenu";
import { Card, CardHeader, ErrorBox, PageHeader, Spinner } from "../components/ui";
import { api } from "../lib/api";
import { cn } from "../lib/meta";
import type { CopilotStatus } from "../lib/types";
import { useAsync } from "../lib/useAsync";

function StatusCard() {
  const { data, error, loading, reload } = useAsync<CopilotStatus>(() => api.copilotStatus(false), []);
  const [probe, setProbe] = useState<CopilotStatus | null>(null);
  const [probing, setProbing] = useState(false);
  const s = probe ?? data;
  const dot = !s ? "bg-ink-300" : s.connected ? "bg-sage-500" : s.connected === null ? "bg-amber-400" : s.active_provider === "rule_based" ? "bg-amber-400" : "bg-rose-500";
  return (
    <Card className="p-5">
      <CardHeader icon={Plug} title="API Connection Status" subtitle="บริการ AI ถูกเรียกผ่าน Backend เท่านั้น"
        action={<button className="btn-ghost !px-2.5 !py-1.5" onClick={reload} aria-label="โหลดใหม่"><RefreshCw size={14} className={loading ? "animate-spin" : ""} /></button>} />
      {error ? <p className="text-xs text-rose-600">{error}</p> : !s ? <Spinner /> : (
        <div className="space-y-2 text-xs">
          <div className="flex items-center gap-2 font-semibold text-ink-700"><span className={cn("h-2.5 w-2.5 rounded-full", dot)} />{s.active_provider === "gemini" ? `Gemini · ${s.gemini_model}` : s.active_provider === "openai_compatible" ? `OpenAI-compatible · ${s.active_model ?? s.ai_model ?? ""}` : "Rule-based (ยังไม่มี API key ของ AI)"}</div>
          <p className="text-ink-500">{s.message}</p>
          {s.active_provider !== "rule_based" && (
            <button className="btn-ghost w-full" disabled={probing} onClick={async () => { setProbing(true); try { setProbe(await api.copilotStatus(true)); } finally { setProbing(false); } }}>
              {probing && <Loader2 size={14} className="animate-spin" />} ทดสอบการเชื่อมต่อ AI
            </button>
          )}
        </div>
      )}
    </Card>
  );
}

function SidePanels({ isAdmin, version }: { isAdmin: boolean; version: number }) {
  const cons = useAsync(() => api.dynamicConstraints(), [version]);
  const vers = useAsync(() => api.versions(), [version]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  return (
    <>
      <Card className="p-5" delay={0.05}>
        <CardHeader icon={ShieldCheck} title="เงื่อนไข Dynamic ที่ใช้อยู่" subtitle="เปลี่ยนได้ผ่านข้อเสนอที่ Admin ยืนยันเท่านั้น" />
        {cons.error ? <p className="text-xs text-rose-600">{cons.error}</p> : !cons.data ? <Spinner /> : cons.data.length === 0 ? <p className="text-xs text-ink-400">ยังไม่มีเงื่อนไขเพิ่มเติม</p> : (
          <ul className="space-y-1.5 text-xs">
            {cons.data.map((c) => <li key={c.id} className="rounded-xl bg-white/70 px-3 py-2"><b>{c.id}</b> <span className="chip bg-sage-100 text-sage-800">{c.source}</span><div className="text-ink-500">{c.description}{!c.valid && " (ใช้ไม่ได้กับข้อมูลปัจจุบัน)"}</div></li>)}
          </ul>
        )}
      </Card>
      <Card className="p-5" delay={0.1}>
        <CardHeader icon={History} title="ตารางปัจจุบัน & ประวัติเวอร์ชัน" />
        {vers.error ? <p className="text-xs text-rose-600">{vers.error}</p> : !vers.data ? <Spinner /> : (
          <div className="space-y-2 text-xs">
            {vers.data.current ? <div className="rounded-xl bg-sage-50 p-3"><b>เวอร์ชัน {vers.data.current.version_no}</b> · run #{vers.data.current.run_id} · คะแนน {vers.data.current.total_score ?? "-"}<div className="text-ink-500">{vers.data.current.note ?? vers.data.current.source} · โดย {vers.data.current.created_by}</div></div>
              : vers.data.current_run_id ? <p className="rounded-xl bg-amber-50 p-3 text-amber-800">ใช้ run #{vers.data.current_run_id} เป็นตารางปัจจุบันโดยปริยาย (ยังไม่ได้ยืนยันเป็นเวอร์ชัน) — Apply ข้อเสนอแรกจะสร้างเวอร์ชัน 1 จากตารางนี้</p>
                : <p className="text-ink-400">ยังไม่มีตารางที่ผ่าน Validator — สร้างตารางด้วย POST /api/schedules/generate ก่อน</p>}
            <ul className="space-y-1">{vers.data.versions.slice(0, 5).map((v) => <li key={v.id} className={cn("flex justify-between rounded-lg px-2 py-1", v.is_current ? "bg-sage-100" : "bg-white/60")}><span>v{v.version_no} · {v.source}</span><span className="text-ink-400">{v.total_score ?? "-"}</span></li>)}</ul>
            <button className="btn-ghost w-full" disabled={!isAdmin || busy || !vers.data.current?.id || vers.data.versions.length < 2} onClick={async () => {
              setBusy(true); setErr(null);
              try { await api.undo(); await Promise.all([vers.reload(), cons.reload()]); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
            }}><Undo2 size={14} /> Undo (กลับเวอร์ชันก่อนหน้า)</button>
            {err && <p className="text-rose-600">{err}</p>}
          </div>
        )}
      </Card>
    </>
  );
}

export default function CopilotPage() {
  const { me, err: meErr } = useMe();
  const isAdmin = me?.role === "admin";
  const { version } = useNongTime();

  return (
    <>
      <PageHeader title={BOT_NAME} subtitle="ถามและสั่งงานเรื่องตารางเรียนด้วยภาษาไทย — น้องไทม์แปลคำสั่งเท่านั้น ทุกการเปลี่ยนแปลงต้องผ่าน Solver, Independent Validator และการยืนยันของ Admin" />
      {meErr && <div className="mb-4"><ErrorBox message={meErr} /></div>}
      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="flex h-[calc(100vh-15rem)] min-h-[32rem] flex-col p-0 sm:p-0 lg:col-span-2" delay={0}>
          <div className="flex items-center justify-between border-b border-sage-100/70 px-5 py-3">
            <div className="flex items-center gap-2 text-sm font-bold text-ink-900"><Sparkles size={16} className="text-sage-600" /> แชตกับ{BOT_NAME}</div>
            <span className={cn("chip", isAdmin ? "bg-sage-100 text-sage-800" : "bg-amber-50 text-amber-700")}>{me ? (isAdmin ? "Admin: สั่งงานได้" : "Viewer: ถามและอ่านคำอธิบายเท่านั้น") : "…"}</span>
          </div>
          <ChatThread />
        </Card>
        <div className="space-y-4">
          <StatusCard />
          <SidePanels isAdmin={!!isAdmin} version={version} />
        </div>
      </div>
    </>
  );
}
