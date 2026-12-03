import { AnimatePresence, motion } from "framer-motion";
import { AlertCircle, Bot, CheckCircle2, ChevronDown, Info, Loader2, Maximize2, Paperclip, RotateCcw, Send, User, X, XCircle } from "lucide-react";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";
import ProposalPreview from "./ProposalPreview";
import { useMe } from "./UserMenu";
import { ErrorBox } from "./ui";
import { api } from "../lib/api";
import { cn } from "../lib/meta";
import type { ChatResponse, Proposal } from "../lib/types";
import { useAsync } from "../lib/useAsync";

/** น้องไทม์ AI — the Copilot chat UI. It only talks to the existing backend /copilot/chat, where the scope guard and
 *  the system prompt live; this file just draws it. Used by the floating widget on every staff page and by /copilot. */

export interface Msg { id: number; role: "user" | "ai"; text: string; resp?: ChatResponse }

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
          <span className="text-[11px] text-ink-400">จัดตารางทดลองผ่าน · ตรวจซ้ำผ่าน · รอผู้ดูแลยืนยัน</span>
        </div>
      )}
      {err && <p className="mt-2 text-xs text-rose-600">{err}</p>}
    </div>
  );
}

export function AiBubble({ m, isAdmin, onChanged }: { m: Msg; isAdmin: boolean; onChanged: () => void }) {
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
        {r.analysis && !SIMPLE_PROVIDERS.has(r.provider.name) && (
          <div className="mt-2">
            <button className="flex items-center gap-1 text-xs font-semibold text-ink-500" onClick={() => setOpen((o) => !o)}>ข้อมูลที่ใช้ตอบ (คำนวณจากตารางจริง) <ChevronDown size={13} className={open ? "rotate-180" : ""} /></button>
            {open && <pre className="mt-1 max-h-56 overflow-auto rounded-xl bg-ink-900 p-3 text-[10px] leading-snug text-sage-100 scrollbar-thin">{JSON.stringify(r.analysis, null, 1)}</pre>}
          </div>
        )}
        {!SIMPLE_PROVIDERS.has(r.provider.name) && <div className="mt-3 space-y-1.5 border-t border-sage-100/70 pt-2">
          <Stages resp={r} />
          <div className="text-[10px] text-ink-400">
            ตัวแปลคำสั่ง: {r.provider.name}{r.provider.model ? ` (${r.provider.model})` : ""}
            {r.explanation_by && r.explanation_by !== "template" ? ` · คำอธิบายโดย ${r.explanation_by}` : r.explanation_by ? " · คำอธิบายจากแม่แบบ" : ""}
            {r.provider_note ? ` · ${r.provider_note}` : ""}
          </div>
        </div>}
      </div>
    </div>
  );
}


// ------------------------------------------------------------------ shared conversation (page + floating widget)
export const BOT_NAME = "น้องไทม์ AI";
export const DISCLAIMER = "น้องไทม์ AI อาจตอบผิดพลาดได้ โปรดตรวจสอบข้อมูลสำคัญก่อนใช้งาน";
const GREETING: Record<string, string> = {
  staff: "สวัสดีครับ น้องไทม์ AI พร้อมช่วยเรื่องตารางเรียนในระบบ Next Class ถามได้เลย เช่น ห้องไหนว่างวันพุธ หรือครูคนไหนสอนมากที่สุด ถ้ายังไม่คุ้นกับเว็บ พิมพ์ \"วิธีใช้งานเว็บ\" ได้เลย",
  student: "สวัสดีครับ น้องไทม์ AI ช่วยดูตารางเรียนของกลุ่มคุณได้ เช่น \"วันนี้เรียนอะไร\" หรือ \"วันพุธมีคาบว่างไหม\" และอธิบายวิธีใช้เว็บได้ เช่น \"ดูตารางของฉันยังไง\"",
  teacher: "สวัสดีครับ น้องไทม์ AI ช่วยดูตารางสอนของคุณครูได้ เช่น \"วันนี้สอนอะไร\" หรือ \"วันพุธว่างคาบไหน\" และอธิบายวิธีใช้เว็บได้ เช่น \"ส่งออกตารางยังไง\"",
};
const PLACEHOLDER: Record<string, string> = {
  admin: "เช่น ห้ามครู T03 สอนวันพุธ", viewer: "เช่น มีห้องไหนใช้งานน้อยที่สุด", student: "เช่น วันนี้เรียนอะไร", teacher: "เช่น วันนี้สอนอะไร",
};
/** Answers built from the asker's own data or the built-in how-to text: no need to show the Copilot pipeline details. */
const FILE_ACCEPT = ".csv,.tsv,.txt,.xlsx,.xlsm,.pdf,.png,.jpg,.jpeg,.webp";
const MAX_FILE_MB = 5;
const SIMPLE_PROVIDERS = new Set(["personal", "howto"]);

interface ChatState {
  msgs: Msg[]; sending: boolean; error: string | null; version: number;
  send: (text: string, file?: File | null) => Promise<void>; bump: () => void; reset: () => void;
}
const ChatCtx = createContext<ChatState | null>(null);

/** One conversation shared by the floating widget and the /copilot page, so switching between them keeps the chat. */
export function NongTimeProvider({ children }: { children: ReactNode }) {
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [conv, setConv] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const idRef = useRef(1);
  const busy = useRef(false);
  const bump = useCallback(() => setVersion((v) => v + 1), []);
  const reset = useCallback(() => { setMsgs([]); setConv(null); setError(null); }, []);
  const send = useCallback(async (text: string, file?: File | null) => {
    const t = text.trim();
    if ((!t && !file) || busy.current) return;
    busy.current = true; setError(null); setSending(true);
    setMsgs((m) => [...m, { id: idRef.current++, role: "user", text: file ? `📎 ${file.name}${t ? `
${t}` : ""}` : t }]);
    try {
      const r = file ? await api.chatFile(t, conv, file) : await api.chat(t, conv);
      setConv(r.conversation_id);
      setMsgs((m) => [...m, { id: idRef.current++, role: "ai", text: r.message, resp: r }]);
    } catch (e) { setError((e as Error).message); } finally { busy.current = false; setSending(false); }
  }, [conv]);
  const value = useMemo(() => ({ msgs, sending, error, version, send, bump, reset }), [msgs, sending, error, version, send, bump, reset]);
  return <ChatCtx.Provider value={value}>{children}</ChatCtx.Provider>;
}

export function useNongTime(): ChatState {
  const c = useContext(ChatCtx);
  if (!c) throw new Error("useNongTime must be used inside NongTimeProvider");
  return c;
}

/** Message list + suggested prompts + input. `compact` is the small widget version. */
export function ChatThread({ compact = false, autoFocus = false }: { compact?: boolean; autoFocus?: boolean }) {
  const { me } = useMe();
  const isAdmin = me?.role === "admin";
  const personal = me?.role === "teacher" || me?.role === "student";
  const { msgs, sending, error, send, bump } = useNongTime();
  const [input, setInput] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [fileErr, setFileErr] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const sug = useAsync(() => api.suggestions(), [me?.role]);
  useEffect(() => { bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [msgs, sending]);
  useEffect(() => { if (autoFocus) inputRef.current?.focus(); }, [autoFocus]);
  const submit = (t: string) => {
    if ((!t.trim() && !file) || sending) return;
    const f = file;
    setInput(""); setFile(null);
    void send(t, f);
  };
  const pick = (f: File | undefined) => {
    setFileErr(null);
    if (!f) return;
    if (f.size > MAX_FILE_MB * 1024 * 1024) { setFileErr(`ไฟล์ใหญ่เกิน ${MAX_FILE_MB} MB`); return; }
    setFile(f);
  };

  return (
    <>
      <div className={cn("flex-1 space-y-4 overflow-y-auto py-4 scrollbar-thin", compact ? "px-3" : "px-4 sm:px-5")} aria-live="polite">
        <div className="flex gap-2">
          <span className="mt-1 grid h-8 w-8 shrink-0 place-items-center rounded-xl bg-sage-600 text-white"><Bot size={16} /></span>
          <div className="min-w-0 flex-1 rounded-3xl border border-white/80 bg-white/80 p-3 text-sm text-ink-700 shadow-glass">
            {GREETING[personal ? me!.role : "staff"]}
            {me && personal && <p className="mt-1 text-xs text-sage-700">น้องไทม์ตอบได้เฉพาะข้อมูลตารางของคุณเอง</p>}
            {me && !isAdmin && !personal && <p className="mt-1 text-xs text-amber-700">บัญชีของคุณถามและอ่านคำอธิบายได้อย่างเดียว (สั่งแก้ตารางได้เฉพาะ Admin)</p>}
          </div>
        </div>
        {msgs.map((m) => m.role === "user" ? (
          <motion.div key={m.id} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} className="flex justify-end gap-2">
            <div className="max-w-[85%] rounded-3xl bg-sage-600 px-4 py-2.5 text-sm text-white whitespace-pre-wrap [overflow-wrap:anywhere]">{m.text}</div>
            {!compact && <span className="mt-1 grid h-8 w-8 shrink-0 place-items-center rounded-xl bg-sage-100 text-sage-700"><User size={16} /></span>}
          </motion.div>
        ) : (
          <motion.div key={m.id} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }}><AiBubble m={m} isAdmin={!!isAdmin} onChanged={bump} /></motion.div>
        ))}
        {sending && <div className="flex items-center gap-2 text-sm text-ink-500"><Loader2 size={16} className="animate-spin" /> น้องไทม์กำลังคิด…</div>}
        {error && <ErrorBox message={error} />}
        <div ref={bottom} />
      </div>
      <div className={cn("border-t border-sage-100/70", compact ? "p-2.5" : "p-3 sm:p-4")}>
        <div className="mb-2 flex gap-2 overflow-x-auto pb-1 scrollbar-thin" aria-label="คำถามแนะนำ">
          {(sug.data ?? []).map((s) => (
            <button key={s.label} onClick={() => submit(s.label)} disabled={sending} className="shrink-0 rounded-full border border-sage-100 bg-white/80 px-3 py-1.5 text-xs font-medium text-ink-600 hover:border-sage-300 disabled:opacity-50">{s.label}</button>
          ))}
        </div>
        {file && (
          <div className="mb-2 flex items-center justify-between gap-2 rounded-xl bg-sage-50 px-3 py-1.5 text-xs text-ink-700">
            <span className="flex min-w-0 items-center gap-1.5"><Paperclip size={13} className="shrink-0" /><span className="truncate">{file.name}</span></span>
            <button type="button" className="shrink-0 text-ink-400 hover:text-rose-600" onClick={() => setFile(null)} aria-label="เอาไฟล์ออก"><X size={14} /></button>
          </div>
        )}
        {fileErr && <p className="mb-2 text-xs font-semibold text-rose-600">{fileErr}</p>}
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); submit(input); }}>
          {!personal && (
            <>
              <input ref={fileRef} type="file" hidden accept={FILE_ACCEPT} onChange={(e) => { pick(e.target.files?.[0]); e.target.value = ""; }} />
              <button type="button" className="btn-ghost px-3" disabled={sending} onClick={() => fileRef.current?.click()}
                aria-label="แนบไฟล์" title="แนบไฟล์ (CSV, Excel, PDF, รูปภาพ)"><Paperclip size={16} /></button>
            </>
          )}
          <input ref={inputRef} value={input} onChange={(e) => setInput(e.target.value)} maxLength={1000} disabled={sending}
            placeholder={PLACEHOLDER[me?.role ?? "viewer"] ?? PLACEHOLDER.viewer}
            className="min-w-0 flex-1 rounded-2xl border border-sage-100 bg-white px-4 py-2.5 text-sm outline-none focus:border-sage-400" aria-label={`พิมพ์ถาม${BOT_NAME}`} />
          <button className="btn-primary" disabled={sending || (!input.trim() && !file)} aria-label="ส่ง"><Send size={16} />{!compact && <span className="hidden sm:inline">ส่ง</span>}</button>
        </form>
        <p className="mt-1.5 flex items-center gap-1 text-[10px] text-ink-400"><Info size={11} className="shrink-0" />{DISCLAIMER}{!personal && " · ไฟล์ที่แนบจะถูกส่งไปยังบริการ AI ภายนอก (ชื่อในไฟล์ข้อความจะถูกแทนด้วยรหัส แต่รูปภาพไม่ถูกปกปิด)"}</p>
      </div>
    </>
  );
}

/** Floating chat button (bottom-right) + small chat window. Staff pages only; hidden on /copilot, which shows the full chat. */
export function NongTimeWidget({ personal = false }: { personal?: boolean }) {
  const loc = useLocation();
  const [open, setOpen] = useState(false);
  const { reset, msgs } = useNongTime();
  const onCopilotPage = !personal && loc.pathname.startsWith("/copilot");
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);
  useEffect(() => { if (onCopilotPage) setOpen(false); }, [onCopilotPage]);
  if (onCopilotPage) return null;

  return (
    <div className="print:hidden">
      <AnimatePresence>
        {open && (
          <motion.section role="dialog" aria-label={BOT_NAME}
            initial={{ opacity: 0, y: 16, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: 16, scale: 0.98 }} transition={{ duration: 0.18 }}
            className={cn("glass-strong fixed inset-x-2 top-20 z-50", personal ? "bottom-20" : "bottom-[9.5rem]", " flex flex-col overflow-hidden p-0 md:inset-x-auto md:bottom-24 md:right-6 md:top-auto md:h-[min(36rem,calc(100vh-8rem))] md:w-[24rem]")}>
            <header className="flex items-center justify-between gap-2 border-b border-sage-100/70 px-3 py-2.5">
              <div className="flex min-w-0 items-center gap-2">
                <span className="grid h-8 w-8 shrink-0 place-items-center rounded-xl bg-sage-600 text-white"><Bot size={16} /></span>
                <div className="min-w-0 leading-tight">
                  <div className="truncate text-sm font-bold text-ink-900">{BOT_NAME}</div>
                  <div className="truncate text-[11px] text-ink-400">ผู้ช่วยตารางเรียน Next Class</div>
                </div>
              </div>
              <div className="flex items-center gap-0.5">
                {msgs.length > 0 && <button className="rounded-xl p-2 text-ink-400 hover:bg-white/70 hover:text-ink-700" onClick={reset} aria-label="เริ่มบทสนทนาใหม่" title="เริ่มบทสนทนาใหม่"><RotateCcw size={15} /></button>}
                {!personal && <NavLink to="/copilot" className="rounded-xl p-2 text-ink-400 hover:bg-white/70 hover:text-ink-700" aria-label="เปิดหน้าเต็ม" title="เปิดหน้าเต็ม (สถานะ AI, เงื่อนไข, เวอร์ชัน)"><Maximize2 size={15} /></NavLink>}
                <button className="rounded-xl p-2 text-ink-400 hover:bg-white/70 hover:text-ink-700" onClick={() => setOpen(false)} aria-label="ปิดหน้าต่างแชต"><X size={16} /></button>
              </div>
            </header>
            <ChatThread compact autoFocus />
          </motion.section>
        )}
      </AnimatePresence>
      <button onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-label={open ? `ปิด${BOT_NAME}` : `เปิดแชต${BOT_NAME}`} title={BOT_NAME}
        className={cn("fixed right-4 z-50 flex", personal ? "bottom-4" : "bottom-[5.75rem]", " h-12 items-center gap-2 rounded-full bg-sage-600 px-3.5 text-white shadow-lg ring-4 ring-white/70 transition hover:bg-sage-700 md:bottom-6 md:right-6 md:h-14 md:px-4")}>
        {open ? <X size={20} /> : <Bot size={20} />}
        <span className="hidden text-sm font-bold lg:inline">{open ? "ปิด" : BOT_NAME}</span>
      </button>
    </div>
  );
}
