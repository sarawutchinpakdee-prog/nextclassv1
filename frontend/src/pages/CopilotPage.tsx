import { motion } from "framer-motion";
import { AlertCircle, Bot, CheckCircle2, ChevronDown, History, Loader2, Plug, RefreshCw, Send, ShieldCheck, Sparkles, Undo2, User, XCircle } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import ProposalPreview from "../components/ProposalPreview";
import { useMe } from "../components/UserMenu";
import { Card, CardHeader, ErrorBox, PageHeader, Spinner } from "../components/ui";
import { api } from "../lib/api";
import { cn } from "../lib/meta";
import type { ChatResponse, CopilotStatus, Proposal } from "../lib/types";
import { useAsync } from "../lib/useAsync";

interface Msg { id: number; role: "user" | "ai"; text: string; resp?: ChatResponse }

const STAGE_TH: Record<string, string> = {
  interpretation: "ตีความคำสั่ง (AI)", schema: "ตรวจ Schema", entity: "ตรวจ Entity", permission: "ตรวจสิทธิ์",
  constraint: "ตรวจเงื่อนไข", impact: "วิเคราะห์ผลกระทบ", preview: "Solver + Validator (Preview)",
};

function Stages({ resp }: { resp: ChatResponse }) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {resp.stages.map((s, i) => (
        <span key={i} title={typeof s.detail === "string" ? s.detail : ""} className={cn("chip text-[10px]",
          s.status === "ok" ? "bg-sage-100 text-sage-800" : s.status === "failed" ? "bg-rose-50 text-rose-700" : "bg-ink-300/20 text-ink-400")}>
          {s.status === "ok" ? "✓" : s.status === "failed" ? "✗" : "–"} {STAGE_TH[s.stage] ?? s.stage}
        </span>
      ))}
    </div>
  );
}

function ProposalPanel({ initial, isAdmin, onChanged }: { initial: Proposal; isAdmin: boolean; onChanged: () => void }) {
  const [p, setP] = useState<Proposal>(initial);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (p.status !== "solving") return;
    const t = setInterval(async () => {
      try { setP(await api.proposal(p.id)); } catch (e) { setErr((e as Error).message); }
    }, 1200);
    return () => clearInterval(t);
  }, [p.status, p.id]);

  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true); setErr(null);
    try { await fn(); setP(await api.proposal(p.id)); onChanged(); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };

  const st = p.status;
  return (
    <div className="mt-3 rounded-2xl border border-sage-100 bg-white/60 p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="text-xs font-bold text-ink-900">ข้อเสนอ #{p.id} · <span className="font-semibold text-ink-500">{p.summary}</span></div>
        <span className={cn("chip", st === "ready" ? "bg-sage-100 text-sage-800" : st === "failed" || st === "stale" ? "bg-rose-50 text-rose-700" : st === "applied" ? "bg-sage-600 text-white" : "bg-amber-50 text-amber-700")}>{st}</span>
      </div>
      {st === "draft" && (
        <>
          <p className="mt-2 text-xs text-ink-500">ยังไม่มีการเปลี่ยนแปลงตารางจริง กด Preview เพื่อให้ Solver ทดลองจัดตารางและ Validator ตรวจผล</p>
          <div className="mt-2 flex gap-2">
            <button className="btn-primary" disabled={busy || !isAdmin} onClick={() => run(() => api.preview(p.id))}>{busy && <Loader2 size={14} className="animate-spin" />} Preview Changes</button>
            <button className="btn-ghost" disabled={busy || !isAdmin} onClick={() => run(() => api.reject(p.id))}>Cancel</button>
          </div>
          {!isAdmin && <p className="mt-2 text-xs text-amber-700">เฉพาะ Admin เท่านั้นที่สั่ง Preview / Apply ได้</p>}
        </>
      )}
      {st === "solving" && <div className="mt-2 flex items-center gap-2 text-xs text-ink-500"><Loader2 size={14} className="animate-spin" /> Solver กำลังทดลองจัดตาราง และ Independent Validator จะตรวจผลต่อ…</div>}
      {st === "failed" && (
        <div className="mt-2 rounded-xl bg-rose-50 p-3 text-xs text-rose-700">
          <div className="flex items-center gap-1 font-bold"><XCircle size={14} /> จัดตารางไม่สำเร็จ — ข้อเสนอถูกยกเลิก ตารางปัจจุบันไม่ถูกแก้ไข</div>
          <p className="mt-1">Solver: {p.error?.solver_status ?? "-"} · {p.error?.diagnostics?.solver_message ?? p.error?.message}</p>
          {p.error?.diagnostics?.proven_conflicts?.map((c, i) => <p key={i}>• {c.message}</p>)}
          {p.error?.diagnostics?.certain_causes?.map((c, i) => <p key={i}>• {c.message}</p>)}
        </div>
      )}
      {st === "stale" && <div className="mt-2 rounded-xl bg-amber-50 p-3 text-xs text-amber-800">ข้อมูลหรือตารางปัจจุบันเปลี่ยนไปหลังสร้าง Preview กรุณาสั่งใหม่</div>}
      {st === "rejected" && <div className="mt-2 text-xs text-ink-500">ยกเลิกข้อเสนอแล้ว</div>}
      {st === "applied" && <div className="mt-2 flex items-center gap-1 text-xs font-semibold text-sage-800"><CheckCircle2 size={14} /> ใช้เป็นตารางปัจจุบันแล้ว (บันทึก Audit แล้ว)</div>}
      {(st === "ready" || st === "applied") && p.preview && <ProposalPreview proposalId={p.id} preview={p.preview} />}
      {st === "ready" && (
        <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-sage-100 pt-3">
          <button className="btn-primary" disabled={busy || !isAdmin} onClick={() => run(() => api.apply(p.id))}><CheckCircle2 size={15} /> Confirm & Apply</button>
          <button className="btn-danger" disabled={busy || !isAdmin} onClick={() => run(() => api.reject(p.id))}>Reject</button>
          <span className="text-[11px] text-ink-400">Solver ผ่าน · Independent Validator ผ่าน · รอ Admin ยืนยัน</span>
        </div>
      )}
      {err && <p className="mt-2 text-xs text-rose-600">{err}</p>}
    </div>
  );
}

function AiBubble({ m, isAdmin, onChanged }: { m: Msg; isAdmin: boolean; onChanged: () => void }) {
  const r = m.resp!;
  const [open, setOpen] = useState(false);
  const tone = r.status === "rejected" || r.status === "error" ? "border-rose-100" : "border-white/80";
  return (
    <div className="flex gap-2">
      <span className="mt-1 grid h-8 w-8 shrink-0 place-items-center rounded-xl bg-sage-600 text-white"><Bot size={16} /></span>
      <div className={cn("min-w-0 flex-1 rounded-3xl border bg-white/80 p-4 text-sm shadow-glass", tone)}>
        {r.status === "rejected" || r.status === "error" ? (
          <div className="flex items-start gap-2 text-rose-700"><AlertCircle size={16} className="mt-0.5 shrink-0" /><div><b>ดำเนินการไม่ได้</b> <span className="chip bg-rose-50 text-rose-700">{r.error?.code}</span><p className="mt-1 [overflow-wrap:anywhere]">{r.message}</p>
            {r.error?.details && r.error.details.length > 0 && <ul className="mt-1 list-disc pl-4 text-xs">{r.error.details.slice(0, 5).map((d, i) => <li key={i}>{d}</li>)}</ul>}</div></div>
        ) : <p className="whitespace-pre-wrap [overflow-wrap:anywhere]">{r.message}</p>}

        {r.interpretation && (
          <div className="mt-3 rounded-2xl bg-sage-50 p-3 text-xs">
            <div className="font-bold text-sage-800">คำสั่งที่เข้าใจ · {r.interpretation.title}</div>
            <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
              {r.interpretation.items.map((it, i) => (<div key={i} className="contents"><dt className="text-ink-400">{it.label}</dt><dd className="font-semibold text-ink-700 [overflow-wrap:anywhere]">{it.value}</dd></div>))}
            </dl>
            {r.interpretation.impact && <p className="mt-2 text-ink-600"><b>ผลกระทบ:</b> {r.interpretation.impact}</p>}
            {r.interpretation.actions && <ul className="mt-2 space-y-0.5 text-ink-500">{r.interpretation.actions.map((a, i) => <li key={i}>• {a}</li>)}</ul>}
          </div>
        )}
        {r.proposal?.impact && r.proposal.impact.constraints.length > 0 && (
          <div className="mt-2 rounded-2xl bg-white/70 p-3 text-xs">
            <div className="label mb-1">Constraint Summary</div>
            {r.proposal.impact.constraints.map((c) => (<div key={c.id} className="flex flex-wrap items-center gap-1"><b>{c.id}</b><span className={cn("chip", c.hard ? "bg-sage-100 text-sage-800" : "bg-amber-50 text-amber-700")}>{c.hard ? "Hard" : `Soft ${c.weight}`}</span><span className="text-ink-500">{c.description}</span></div>))}
            {r.proposal.impact.conflict_hints.map((h, i) => <p key={i} className="mt-1 text-amber-700">⚠ {h}</p>)}
          </div>
        )}
        {r.proposal && <ProposalPanel initial={r.proposal} isAdmin={isAdmin} onChanged={onChanged} />}
        {r.analysis && (
          <div className="mt-2">
            <button className="flex items-center gap-1 text-xs font-semibold text-ink-500" onClick={() => setOpen((o) => !o)}>ข้อมูลที่ใช้ตอบ (คำนวณจากตารางจริง) <ChevronDown size={13} className={open ? "rotate-180" : ""} /></button>
            {open && <pre className="mt-1 max-h-56 overflow-auto rounded-xl bg-ink-900 p-3 text-[10px] leading-snug text-sage-100 scrollbar-thin">{JSON.stringify(r.analysis, null, 1)}</pre>}
          </div>
        )}
        <div className="mt-3 space-y-1.5 border-t border-sage-100/70 pt-2">
          <Stages resp={r} />
          <div className="text-[10px] text-ink-400">
            ตัวแปลคำสั่ง: {r.provider.name}{r.provider.model ? ` (${r.provider.model})` : ""}
            {r.explanation_by && r.explanation_by !== "template" ? ` · คำอธิบายโดย ${r.explanation_by}` : r.explanation_by ? " · คำอธิบายจากแม่แบบ" : ""}
            {r.provider_note ? ` · ${r.provider_note}` : ""}
          </div>
        </div>
      </div>
    </div>
  );
}

function StatusCard() {
  const { data, error, loading, reload } = useAsync<CopilotStatus>(() => api.copilotStatus(false), []);
  const [probe, setProbe] = useState<CopilotStatus | null>(null);
  const [probing, setProbing] = useState(false);
  const s = probe ?? data;
  const dot = !s ? "bg-ink-300" : s.connected ? "bg-sage-500" : s.connected === null ? "bg-amber-400" : s.active_provider === "rule_based" ? "bg-amber-400" : "bg-rose-500";
  return (
    <Card className="p-5">
      <CardHeader icon={Plug} title="API Connection Status" subtitle="Gemini ถูกเรียกผ่าน Backend เท่านั้น"
        action={<button className="btn-ghost !px-2.5 !py-1.5" onClick={reload} aria-label="โหลดใหม่"><RefreshCw size={14} className={loading ? "animate-spin" : ""} /></button>} />
      {error ? <p className="text-xs text-rose-600">{error}</p> : !s ? <Spinner /> : (
        <div className="space-y-2 text-xs">
          <div className="flex items-center gap-2 font-semibold text-ink-700"><span className={cn("h-2.5 w-2.5 rounded-full", dot)} />{s.active_provider === "gemini" ? `Gemini · ${s.gemini_model}` : "Rule-based (ไม่มี Gemini API key)"}</div>
          <p className="text-ink-500">{s.message}</p>
          {s.gemini_key_configured && (
            <button className="btn-ghost w-full" disabled={probing} onClick={async () => { setProbing(true); try { setProbe(await api.copilotStatus(true)); } finally { setProbing(false); } }}>
              {probing && <Loader2 size={14} className="animate-spin" />} ทดสอบการเชื่อมต่อ Gemini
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
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [conv, setConv] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const bottom = useRef<HTMLDivElement>(null);
  const sug = useAsync(() => api.suggestions(), [me?.role]);
  const idRef = useRef(1);

  useEffect(() => { bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [msgs, sending]);
  const bump = useCallback(() => setVersion((v) => v + 1), []);

  async function send(text: string) {
    const t = text.trim();
    if (!t || sending) return;
    setInput(""); setError(null); setSending(true);
    setMsgs((m) => [...m, { id: idRef.current++, role: "user", text: t }]);
    try {
      const r = await api.chat(t, conv);
      setConv(r.conversation_id);
      setMsgs((m) => [...m, { id: idRef.current++, role: "ai", text: r.message, resp: r }]);
    } catch (e) { setError((e as Error).message); } finally { setSending(false); }
  }

  return (
    <>
      <PageHeader title="AI Copilot" subtitle="สั่งงานและวิเคราะห์ตารางด้วยภาษาธรรมชาติ — AI แปลคำสั่งเท่านั้น ทุกการเปลี่ยนแปลงต้องผ่าน Solver, Independent Validator และการยืนยันของ Admin" />
      {meErr && <div className="mb-4"><ErrorBox message={meErr} /></div>}
      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="flex h-[calc(100vh-15rem)] min-h-[32rem] flex-col p-0 sm:p-0 lg:col-span-2" delay={0}>
          <div className="flex items-center justify-between border-b border-sage-100/70 px-5 py-3">
            <div className="flex items-center gap-2 text-sm font-bold text-ink-900"><Sparkles size={16} className="text-sage-600" /> Chat History</div>
            <span className={cn("chip", isAdmin ? "bg-sage-100 text-sage-800" : "bg-amber-50 text-amber-700")}>{me ? (isAdmin ? "Admin: สั่งงานได้" : "Viewer: ถามและอ่านคำอธิบายเท่านั้น") : "…"}</span>
          </div>
          <div className="flex-1 space-y-4 overflow-y-auto px-4 py-4 scrollbar-thin sm:px-5" aria-live="polite">
            {msgs.length === 0 && (
              <div className="grid h-full place-items-center text-center text-sm text-ink-400">
                <div><Bot size={34} className="mx-auto mb-2 text-sage-400" />ลองพิมพ์คำสั่งภาษาไทยหรืออังกฤษ หรือเลือกจาก Suggested Prompts ด้านล่าง</div>
              </div>
            )}
            {msgs.map((m) => m.role === "user" ? (
              <motion.div key={m.id} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} className="flex justify-end gap-2">
                <div className="max-w-[85%] rounded-3xl bg-sage-600 px-4 py-2.5 text-sm text-white [overflow-wrap:anywhere]">{m.text}</div>
                <span className="mt-1 grid h-8 w-8 shrink-0 place-items-center rounded-xl bg-sage-100 text-sage-700"><User size={16} /></span>
              </motion.div>
            ) : (
              <motion.div key={m.id} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }}><AiBubble m={m} isAdmin={!!isAdmin} onChanged={bump} /></motion.div>
            ))}
            {sending && <div className="flex items-center gap-2 text-sm text-ink-500"><Loader2 size={16} className="animate-spin" /> AI กำลังตีความคำสั่ง…</div>}
            {error && <ErrorBox message={error} />}
            <div ref={bottom} />
          </div>
          <div className="border-t border-sage-100/70 p-3 sm:p-4">
            <div className="mb-2 flex gap-2 overflow-x-auto pb-1 scrollbar-thin" aria-label="Suggested Prompts">
              {(sug.data ?? []).map((s) => (
                <button key={s.label} onClick={() => send(s.label)} disabled={sending} className="shrink-0 rounded-full border border-sage-100 bg-white/80 px-3 py-1.5 text-xs font-medium text-ink-600 hover:border-sage-300 disabled:opacity-50">{s.label}</button>
              ))}
            </div>
            <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); void send(input); }}>
              <input value={input} onChange={(e) => setInput(e.target.value)} maxLength={1000} disabled={sending}
                placeholder={isAdmin ? "เช่น ห้ามครู T03 สอนวันพุธ" : "เช่น มีห้องไหนใช้งานน้อยที่สุด"}
                className="min-w-0 flex-1 rounded-2xl border border-sage-100 bg-white px-4 py-2.5 text-sm outline-none focus:border-sage-400" aria-label="คำสั่ง" />
              <button className="btn-primary" disabled={sending || !input.trim()} aria-label="ส่ง"><Send size={16} /><span className="hidden sm:inline">ส่ง</span></button>
            </form>
          </div>
        </Card>
        <div className="space-y-4">
          <StatusCard />
          <SidePanels isAdmin={!!isAdmin} version={version} />
        </div>
      </div>
    </>
  );
}
