import { AnimatePresence } from "framer-motion";
import { AlertTriangle, ArrowLeftRight, CheckCircle2, ClipboardList, Loader2, MoveRight, Send, Wand2, XCircle } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { api, ApiError } from "../lib/api";
import { DAY_TH, cn } from "../lib/meta";
import { DAY_FULL_TH, fmtDate } from "../lib/timetable";
import type { ChangeRequest, EditTargets, Entry, RequestCheck, RequestStatus, Slot } from "../lib/types4";
import { useAsync } from "../lib/useAsync";
import { EmptyState, Modal } from "./states";
import { Card, CardHeader, Toast } from "./ui";

const STATUS_TH: Record<RequestStatus, string> = { pending: "รออนุมัติ", approved: "อนุมัติแล้ว", rejected: "ไม่อนุมัติ", cancelled: "ยกเลิกแล้ว" };
const STATUS_CLS: Record<RequestStatus, string> = {
  pending: "bg-amber-50 text-amber-700", approved: "bg-sage-100 text-sage-800", rejected: "bg-rose-50 text-rose-700", cancelled: "bg-white text-ink-400 border border-sage-100",
};
export function StatusChip({ s }: { s: RequestStatus }) {
  return <span className={cn("chip", STATUS_CLS[s])}>{STATUS_TH[s]}</span>;
}
const slotText = (x: { day: string | null; period: number | null }) => (x.day ? `${DAY_TH[x.day] ?? x.day} คาบ ${x.period}` : "-");
const errText = (e: unknown) => (e instanceof ApiError ? e.message : String(e));

/** One request as a row: lesson, from -> to, reason, status. */
export function RequestRow({ r, children }: { r: ChangeRequest; children?: React.ReactNode }) {
  return (
    <li className="rounded-2xl border border-sage-100 bg-white/60 p-3">
      <div className="flex flex-wrap items-center gap-2">
        <StatusChip s={r.status} />
        <span className="font-semibold text-ink-900" data-no-i18n>{r.subject_name}</span>
        <span className="text-xs text-ink-500" data-no-i18n>{r.class_name} · {r.teacher_name}</span>
        <span className="ml-auto text-[11px] text-ink-400">{`#${r.id} · ${fmtDate(r.created_at)}`}</span>
      </div>
      <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-sm text-ink-700">
        <span>{slotText(r.from)}</span><span className="text-xs text-ink-400" data-no-i18n>({r.from.room_name})</span>
        {r.swap_entry_id ? <ArrowLeftRight size={14} className="text-sage-600" aria-label="สลับ" /> : <MoveRight size={14} className="text-sage-600" />}
        <span className="font-semibold">{slotText(r.to)}</span><span className="text-xs text-ink-400" data-no-i18n>({r.to.room_name})</span>
        {r.swap_entry_id && <span className="chip bg-sky-50 text-sky-700">สลับกับคาบที่อยู่เดิม</span>}
      </div>
      <div className="mt-1 text-xs text-ink-500"><span className="font-semibold">เหตุผล:</span> <span data-no-i18n>{r.reason}</span></div>
      {r.decision_note && <div className="mt-0.5 text-xs text-ink-500"><span className="font-semibold">หมายเหตุผู้อนุมัติ:</span> <span data-no-i18n>{r.decision_note}</span></div>}
      {r.decided_by && r.status !== "pending" && <div className="mt-0.5 text-[11px] text-ink-400">{`${STATUS_TH[r.status]} โดย ${r.decided_by} · ${fmtDate(r.decided_at)}`}</div>}
      {children && <div className="mt-2 flex flex-wrap gap-2">{children}</div>}
    </li>
  );
}

// ----------------------------------------------------------------------------- teacher: make a request
function RequestModal({ open, onClose, lessons, days, periods, slots, onSent }: {
  open: boolean; onClose: () => void; lessons: Entry[]; days: string[]; periods: number[]; slots: Slot[]; onSent: (r: ChangeRequest) => void;
}) {
  const [eid, setEid] = useState("");
  const [opts, setOpts] = useState<EditTargets | null>(null);
  const [to, setTo] = useState<string | null>(null);
  const [chk, setChk] = useState<RequestCheck | null>(null);
  const [busy, setBusy] = useState<"opts" | "check" | "send" | null>(null);
  const [reason, setReason] = useState("");
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { if (open) { setEid(lessons[0]?.id ?? ""); setTo(null); setChk(null); setReason(""); setErr(null); } }, [open, lessons]);
  useEffect(() => {
    if (!open || !eid) return;
    setOpts(null); setTo(null); setChk(null); setBusy("opts");
    api.requestOptions(eid).then(setOpts).catch((e) => setErr(errText(e))).finally(() => setBusy(null));
  }, [open, eid]);
  useEffect(() => {
    if (!to || !eid) return;
    setChk(null); setBusy("check");
    api.requestCheck(eid, to).then(setChk).catch((e) => setErr(errText(e))).finally(() => setBusy(null));
  }, [to, eid]);
  const slotAt = useMemo(() => new Map(slots.map((s) => [`${s.day}-${s.period}`, s])), [slots]);
  const me = lessons.find((l) => l.id === eid);

  async function send() {
    if (!to) return;
    setBusy("send"); setErr(null);
    try { onSent(await api.requestCreate(eid, to, reason.trim())); onClose(); } catch (e) { setErr(errText(e)); } finally { setBusy(null); }
  }
  return (
    <Modal open={open} onClose={onClose} wide title="ขอเปลี่ยนคาบ"
      footer={<>
        <button className="btn-ghost" onClick={onClose} disabled={busy === "send"}>ยกเลิก</button>
        <button className="btn-primary" onClick={send} disabled={!chk?.ok || reason.trim().length < 3 || busy !== null}>
          {busy === "send" ? <Loader2 size={16} className="animate-spin" /> : <Send size={16} />} ส่งคำขอให้ผู้ดูแลอนุมัติ
        </button>
      </>}>
      <div className="space-y-3 text-sm">
        <label className="block text-xs font-semibold text-ink-600">1. เลือกคาบที่ต้องการเปลี่ยน
          <select className="mt-1 w-full rounded-xl border border-sage-100 bg-white/80 px-3 py-2 text-sm text-ink-800" value={eid} onChange={(e) => setEid(e.target.value)} data-no-i18n>
            {lessons.map((l) => <option key={l.id} value={l.id}>{`${DAY_TH[l.day]} ${l.period} · ${l.subject_name} · ${l.class_name} · ${l.room_name}`}</option>)}
          </select>
        </label>
        <div>
          <div className="mb-1 text-xs font-semibold text-ink-600">2. เลือกคาบใหม่ (สีเขียว = ว่างไม่ชน · สีแดง = ชน)</div>
          {busy === "opts" && <div className="flex items-center gap-2 text-xs text-ink-500"><Loader2 size={14} className="animate-spin" /> กำลังตรวจคาบที่ว่าง...</div>}
          {opts && (
            <div className="overflow-x-auto scrollbar-thin">
              <table className="w-full min-w-[460px] table-fixed border-separate border-spacing-1 text-xs">
                <thead><tr><th className="w-14" />{days.map((d) => <th key={d} className="font-bold text-ink-600">{DAY_TH[d] ?? d}</th>)}</tr></thead>
                <tbody>
                  {periods.map((p) => (
                    <tr key={p}>
                      <th className="text-left font-semibold text-ink-500">{`คาบ ${p}`}</th>
                      {days.map((d) => {
                        const s = slotAt.get(`${d}-${p}`);
                        const o = s ? opts.slots[s.slot_id] : undefined;
                        if (!s || !o) return <td key={d} className="h-8 rounded-lg bg-sage-50/50" />;
                        const sel = to === s.slot_id;
                        return (
                          <td key={d} className="p-0">
                            <button type="button" disabled={o.status !== "ok"} onClick={() => setTo(s.slot_id)}
                              title={o.status === "conflict" ? o.reasons?.map((r) => r.description).join("\n") : o.mode === "swap" ? "สลับกับคาบที่อยู่เดิม" : undefined}
                              className={cn("flex h-8 w-full items-center justify-center rounded-lg border text-[11px] font-semibold transition",
                                o.status === "current" && "border-sage-600 bg-sage-600 text-white",
                                o.status === "ok" && (sel ? "border-sage-700 bg-sage-200 text-sage-900 ring-2 ring-sage-600" : "border-sage-200 bg-sage-50 text-sage-700 hover:bg-sage-100"),
                                o.status === "conflict" && "cursor-not-allowed border-rose-100 bg-rose-50 text-rose-400")}>
                              {o.status === "current" ? "เดิม" : o.status === "ok" ? (o.mode === "swap" ? "สลับ" : "✓") : "×"}
                            </button>
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
        {to && (
          <div className="rounded-2xl border border-sage-100 bg-white/70 p-3">
            {busy === "check" ? <div className="flex items-center gap-2 text-xs text-ink-500"><Loader2 size={14} className="animate-spin" /> กำลังตรวจการชน...</div> : chk && (
              chk.ok ? (
                <div className="space-y-1">
                  <div className="flex items-center gap-2 font-semibold text-sage-800"><CheckCircle2 size={16} /> ไม่ชน ส่งคำขอได้</div>
                  {me && <div className="text-xs text-ink-600" data-no-i18n>{`${me.subject_name}: ${DAY_FULL_TH[me.day]} ${me.period} → ${slotText(slots.find((s) => s.slot_id === to) ?? { day: null, period: null })}`}</div>}
                  {chk.swap_entry_id && <div className="text-xs text-sky-700">คาบนี้มีวิชาอื่นของกลุ่ม/ครูอยู่แล้ว ระบบจะสลับสองคาบนี้ให้</div>}
                  {chk.to_room_id && me && chk.to_room_id !== me.room_id && <div className="text-xs text-ink-500" data-no-i18n>{`ห้องใหม่: ${chk.to_room_id}`}</div>}
                </div>
              ) : (
                <ul className="space-y-1 text-xs text-rose-700">
                  {chk.violations.map((v, i) => <li key={i} className="flex gap-1"><AlertTriangle size={12} className="mt-0.5 shrink-0" />{v.description}</li>)}
                </ul>
              )
            )}
          </div>
        )}
        <label className="block text-xs font-semibold text-ink-600">3. เหตุผล
          <textarea className="mt-1 w-full rounded-xl border border-sage-100 bg-white/80 px-3 py-2 text-sm" rows={2} maxLength={500}
            value={reason} onChange={(e) => setReason(e.target.value)} placeholder="เช่น ติดประชุมกรรมการ / ไปอบรม" />
        </label>
        {err && <div className="rounded-xl bg-rose-50 px-3 py-2 text-xs text-rose-700">{err}</div>}
      </div>
    </Modal>
  );
}

/** Teacher home: "ขอเปลี่ยนคาบ" button and the teacher's own requests with their status. */
export function TeacherRequests({ teacherId, entries, days, periods, slots }: { teacherId: string; entries: Entry[]; days: string[]; periods: number[]; slots: Slot[] }) {
  const { data, error, reload } = useAsync(() => api.changeRequests(), []);
  const [open, setOpen] = useState(false);
  const [toast, setToast] = useState<{ kind: "success" | "error"; message: string } | null>(null);
  const lessons = useMemo(() => entries.filter((e) => e.teacher_id === teacherId), [entries, teacherId]);
  async function cancel(id: number) {
    try { await api.requestCancel(id); setToast({ kind: "success", message: "ยกเลิกคำขอแล้ว" }); reload(); } catch (e) { setToast({ kind: "error", message: errText(e) }); }
  }
  return (
    <Card className="mt-4">
      <CardHeader icon={ClipboardList} title="คำขอเปลี่ยนคาบของฉัน" subtitle="ส่งคำขอย้ายคาบสอน ระบบตรวจการชนให้ก่อนส่ง แล้วรอผู้ดูแลอนุมัติ"
        action={lessons.length ? <button className="btn-primary" onClick={() => setOpen(true)}><Send size={16} /> ขอเปลี่ยนคาบ</button> : undefined} />
      {error ? <div className="text-sm text-rose-600">{error}</div> : !data ? <Loader2 size={18} className="animate-spin text-ink-400" /> :
        data.requests.length === 0 ? <EmptyState icon={ClipboardList} title="ยังไม่มีคำขอ" body="กด ขอเปลี่ยนคาบ เพื่อส่งคำขอย้ายคาบสอน" /> : (
          <ul className="space-y-2">
            {data.requests.map((r) => (
              <RequestRow key={r.id} r={r}>
                {r.status === "pending" && <button className="btn-ghost px-3 py-1.5 text-xs" onClick={() => cancel(r.id)}><XCircle size={14} /> ยกเลิกคำขอ</button>}
              </RequestRow>
            ))}
          </ul>
        )}
      <RequestModal open={open} onClose={() => setOpen(false)} lessons={lessons} days={days} periods={periods} slots={slots}
        onSent={(r) => { setToast({ kind: "success", message: `ส่งคำขอ #${r.id} แล้ว รอผู้ดูแลอนุมัติ` }); reload(); }} />
      <AnimatePresence>{toast && <Toast {...toast} onClose={() => setToast(null)} />}</AnimatePresence>
    </Card>
  );
}

/** Admin: pending requests to approve / reject, and the decided ones. */
export function AdminRequests({ onChanged }: { onChanged?: () => void }) {
  const [filter, setFilter] = useState<RequestStatus | "all">("pending");
  const { data, error, loading, reload } = useAsync(() => api.changeRequests(filter === "all" ? undefined : filter), [filter]);
  const [deciding, setDeciding] = useState<{ r: ChangeRequest; approve: boolean } | null>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState<{ kind: "success" | "error"; message: string } | null>(null);
  // the timetable changed after the request was sent and it now clashes: offer the suggested fix
  const [clash, setClash] = useState<{ message: string; sug: Awaited<ReturnType<typeof api.requestSuggest>> | null } | null>(null);
  const close = () => { setDeciding(null); setClash(null); };
  async function decide(useSuggestion = false) {
    if (!deciding) return;
    setBusy(true);
    try {
      if (deciding.approve) {
        const r = await api.requestApprove(deciding.r.id, note.trim(), useSuggestion);
        setToast({ kind: "success", message: `อนุมัติคำขอ #${r.id} แล้ว ตารางเปลี่ยนเป็นเวอร์ชัน ${r.version_no}` + (useSuggestion ? " (ปรับตามการแก้ไขที่แนะนำ)" : "") });
      } else {
        await api.requestReject(deciding.r.id, note.trim());
        setToast({ kind: "success", message: `ปฏิเสธคำขอ #${deciding.r.id} แล้ว` });
      }
      close(); setNote(""); reload(); onChanged?.();
    } catch (e) {
      if (deciding.approve && !useSuggestion && e instanceof ApiError && e.code === "conflict") {
        const message = errText(e);
        setClash({ message, sug: null });
        try { setClash({ message, sug: await api.requestSuggest(deciding.r.id) }); } catch { /* keep the message only */ }
      } else {
        close();
        setToast({ kind: "error", message: errText(e) });
      }
      reload();
    } finally { setBusy(false); }
  }
  const counts = data?.counts;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-1.5">
        {(["pending", "approved", "rejected", "cancelled", "all"] as const).map((k) => (
          <button key={k} onClick={() => setFilter(k)}
            className={cn("chip border px-3 py-1", filter === k ? "border-sage-300 bg-sage-100 text-sage-800" : "border-sage-100 bg-white/70 text-ink-500")}>
            {k === "all" ? "ทั้งหมด" : STATUS_TH[k]}{k !== "all" && counts ? ` (${counts[k] ?? 0})` : ""}
          </button>
        ))}
      </div>
      {error ? <div className="text-sm text-rose-600">{error}</div> : loading && !data ? <Loader2 size={18} className="animate-spin text-ink-400" /> :
        !data?.requests.length ? <EmptyState icon={ClipboardList} title={filter === "pending" ? "ไม่มีคำขอที่รออนุมัติ" : "ไม่มีคำขอ"} /> : (
          <ul className="space-y-2">
            {data.requests.map((r) => (
              <RequestRow key={r.id} r={r}>
                {r.status === "pending" && <>
                  <button className="btn-primary px-3 py-1.5 text-xs" onClick={() => setDeciding({ r, approve: true })}><CheckCircle2 size={14} /> อนุมัติ</button>
                  <button className="btn-ghost px-3 py-1.5 text-xs" onClick={() => setDeciding({ r, approve: false })}><XCircle size={14} /> ปฏิเสธ</button>
                </>}
              </RequestRow>
            ))}
          </ul>
        )}
      <Modal open={!!deciding} onClose={() => !busy && close()} title={deciding?.approve ? "อนุมัติคำขอเปลี่ยนคาบ" : "ปฏิเสธคำขอเปลี่ยนคาบ"}
        footer={<>
          <button className="btn-ghost" onClick={close} disabled={busy}>ยกเลิก</button>
          {clash ? (
            <button className="btn-primary" onClick={() => decide(true)} disabled={busy || !clash.sug?.usable}>
              <Wand2 size={16} /> {busy ? "กำลังดำเนินการ..." : "อนุมัติตามการแก้ไขที่แนะนำ"}
            </button>
          ) : (
            <button className={deciding?.approve ? "btn-primary" : "btn bg-rose-600 text-white hover:bg-rose-700"} onClick={() => decide()} disabled={busy}>
              {busy ? "กำลังดำเนินการ..." : deciding?.approve ? "อนุมัติและปรับตาราง" : "ปฏิเสธคำขอ"}
            </button>
          )}
        </>}>
        {clash && (
          <div className="mb-3 space-y-2 rounded-xl border border-amber-200 bg-amber-50/80 p-3 text-xs text-amber-900">
            <div className="flex items-start gap-1.5 font-semibold"><AlertTriangle size={14} className="mt-0.5 shrink-0" /> {clash.message}</div>
            {!clash.sug ? <div className="flex items-center gap-1.5 text-ink-500"><Loader2 size={13} className="animate-spin" /> กำลังหาเวลา/ห้องที่ว่าง...</div>
              : clash.sug.usable && clash.sug.to ? (
                <div className="rounded-lg bg-white/80 px-2.5 py-2 text-ink-700">
                  <div className="font-bold text-sage-800">การแก้ไขที่แนะนำ (ไม่ชนกัน)</div>
                  {clash.sug.changes.map((c) => (
                    <div key={c.entry_id} className="mt-0.5" data-no-i18n>
                      {c.subject_id}: {DAY_TH[c.from.day]} {c.from.period} · {c.from.room_name} → <b>{DAY_TH[c.to.day]} {c.to.period} · {c.to.room_name}</b>
                    </div>
                  ))}
                </div>
              ) : <div className="text-rose-700">ไม่พบเวลา/ห้องที่ว่างสำหรับคำขอนี้ — ปฏิเสธแล้วให้ครูเลือกคาบใหม่</div>}
          </div>
        )}
        <p className="text-sm text-ink-700">{deciding?.approve ? "ระบบจะตรวจการชนกับตารางปัจจุบันอีกครั้ง แล้วบันทึกเป็นเวอร์ชันใหม่ (ย้อนกลับได้ที่หน้าประวัติ)" : "ครูจะเห็นสถานะ ไม่อนุมัติ พร้อมหมายเหตุนี้"}</p>
        <label className="mt-3 block text-xs font-semibold text-ink-600">หมายเหตุถึงครู (ไม่บังคับ)
          <input className="mt-1 w-full rounded-xl border border-sage-100 bg-white/80 px-3 py-2 text-sm" maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
        </label>
      </Modal>
      <AnimatePresence>{toast && <Toast {...toast} onClose={() => setToast(null)} />}</AnimatePresence>
    </div>
  );
}
