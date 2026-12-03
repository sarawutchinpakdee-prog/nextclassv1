import { AnimatePresence } from "framer-motion";
import { AlertTriangle, CalendarX2, Loader2, Plus, UserCheck, UserRoundX, Users, X } from "lucide-react";
import { useEffect, useState } from "react";
import { api, ApiError } from "../lib/api";
import { locale } from "../lib/i18n";
import { cn } from "../lib/meta";
import type { Leave, SubCandidate, Substitution } from "../lib/types4";
import { useAsync } from "../lib/useAsync";
import { EmptyState, Modal } from "./states";
import { Card, CardHeader, Toast } from "./ui";

const errText = (e: unknown) => (e instanceof ApiError ? e.message : String(e));
/** "จ. 30 พ.ย." / "Mon 30 Nov" — follows the TH/EN switch through Intl. */
export function fmtDay(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(locale(), { weekday: "short", day: "numeric", month: "short" });
}
function isoToday(): string {
  const t = new Date(Date.now() + 7 * 3600 * 1000);   // Thai time, same as the server
  return t.toISOString().slice(0, 10);
}

/** Labels for lessons in the weekly grid that have substitute teaching in the next 7 days (entry id -> text). */
export function substitutionMarks(subs: Substitution[] | undefined): Record<string, string> {
  const out: Record<string, string> = {};
  if (!subs?.length) return out;
  const today = isoToday();
  const [y, m, d] = today.split("-").map(Number);
  const limit = new Date(Date.UTC(y, m - 1, d + 6)).toISOString().slice(0, 10);
  for (const s of subs) {
    if (s.status === "cancelled" || s.date < today || s.date > limit) continue;
    const [, mm, dd] = s.date.split("-").map(Number);
    const when = new Date(2000, mm - 1, dd).toLocaleDateString(locale(), { day: "numeric", month: "short" });
    out[s.entry_id] = s.substitute_teacher_id ? `สอนแทน ${when}: ${s.substitute_teacher_name}` : `ครูลา ${when}`;
  }
  return out;
}

/** Teacher / student: upcoming substitute teaching that concerns them. */
export function SubstitutionList({ subs, teacherId }: { subs: Substitution[] | undefined; teacherId?: string | null }) {
  if (!subs?.length) return null;
  return (
    <Card className="mt-4">
      <CardHeader icon={UserCheck} title="คาบสอนแทน (14 วันข้างหน้า)" subtitle="คาบที่ครูผู้สอนลา และครูที่สอนแทน" />
      <ul className="space-y-2">
        {subs.map((s) => {
          const covering = teacherId && s.substitute_teacher_id === teacherId;
          const away = teacherId && s.original_teacher_id === teacherId;
          return (
            <li key={s.id} className={cn("flex flex-wrap items-center gap-2 rounded-2xl border px-3 py-2 text-sm",
              covering ? "border-sky-200 bg-sky-50/70" : "border-amber-100 bg-amber-50/60")}>
              <span className="font-semibold text-ink-900">{`${fmtDay(s.date)} · คาบ ${s.period}`}</span>
              <span className="text-xs text-ink-500">{s.start_time}–{s.end_time}</span>
              <span className="font-semibold text-ink-800" data-no-i18n>{s.subject_name}</span>
              <span className="text-xs text-ink-500" data-no-i18n>{s.class_name} · {s.room_name}</span>
              {covering && <span className="chip bg-sky-100 text-sky-800">คุณสอนแทน</span>}
              {away && <span className="chip bg-amber-100 text-amber-800">คุณลา</span>}
              <span className="ml-auto text-xs text-ink-600">
                <span data-no-i18n>{s.original_teacher_name}</span> → {s.substitute_teacher_id ? <span className="font-semibold" data-no-i18n>{s.substitute_teacher_name}</span> : <span className="text-amber-700">ยังไม่มีครูสอนแทน</span>}
              </span>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}

// ----------------------------------------------------------------------------- admin
function PickSubstitute({ sub, onClose, onDone }: { sub: Substitution | null; onClose: () => void; onDone: (msg: string) => void }) {
  const [cands, setCands] = useState<SubCandidate[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  useEffect(() => {
    if (!sub) return;
    setCands(null); setErr(null);
    api.subSuggestions(sub.id).then((r) => setCands(r.candidates)).catch((e) => setErr(errText(e)));
  }, [sub]);
  async function pick(c: SubCandidate) {
    if (!sub) return;
    setBusy(c.teacher_id);
    try { await api.subAssign(sub.id, c.teacher_id); onDone(`กำหนดให้ ${c.teacher_name} สอนแทนแล้ว`); onClose(); }
    catch (e) { setErr(errText(e)); } finally { setBusy(null); }
  }
  return (
    <Modal open={!!sub} onClose={onClose} title="เลือกครูสอนแทน" wide>
      {sub && <p className="mb-3 text-sm text-ink-700"><span className="font-semibold">{`${fmtDay(sub.date)} · คาบ ${sub.period}`}</span> · <span data-no-i18n>{sub.subject_name} · {sub.class_name} · {sub.room_name}</span></p>}
      <p className="mb-2 text-xs text-ink-500">แสดงเฉพาะครูที่ว่างจริงในคาบนี้ (ไม่มีคาบสอน ไม่ติดเงื่อนไขไม่ว่าง ไม่ได้ลา ไม่ได้สอนแทนคาบอื่น) เรียงจากเหมาะสมที่สุด</p>
      {err && <div className="mb-2 rounded-xl bg-rose-50 px-3 py-2 text-xs text-rose-700">{err}</div>}
      {!cands ? <Loader2 size={18} className="animate-spin text-ink-400" /> : !cands.length ? (
        <EmptyState icon={UserRoundX} tone="amber" title="ไม่มีครูที่ว่างในคาบนี้" body="ลองให้ครูที่ลาฝากงาน หรือย้ายคาบด้วยการแก้ไขตาราง" />
      ) : (
        <ul className="space-y-2">
          {cands.map((c, i) => (
            <li key={c.teacher_id} className="flex flex-wrap items-center gap-2 rounded-2xl border border-sage-100 bg-white/70 px-3 py-2">
              {i === 0 && <span className="chip bg-sage-100 text-sage-800">แนะนำ</span>}
              <span className="font-semibold text-ink-900" data-no-i18n>{c.teacher_name}</span>
              <span className="text-xs text-ink-400" data-no-i18n>{c.department}</span>
              <span className="w-full text-xs text-ink-500 sm:w-auto">{c.reasons.join(" · ")}</span>
              {c.over_weekly_max && <span className="chip bg-amber-50 text-amber-700"><AlertTriangle size={12} /> เกินภาระสอนสูงสุดต่อสัปดาห์</span>}
              <button className="btn-primary ml-auto px-3 py-1.5 text-xs" onClick={() => pick(c)} disabled={busy !== null}>
                {busy === c.teacher_id ? <Loader2 size={14} className="animate-spin" /> : <UserCheck size={14} />} ให้สอนแทน
              </button>
            </li>
          ))}
        </ul>
      )}
    </Modal>
  );
}

function LeaveForm({ teachers, periods, onCreated }: { teachers: { id: string; name: string }[]; periods: number[]; onCreated: (l: Leave) => void }) {
  const [teacher, setTeacher] = useState("");
  const [date, setDate] = useState(isoToday());
  const [whole, setWhole] = useState(true);
  const [sel, setSel] = useState<number[]>([]);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!teacher || !date || (!whole && !sel.length)) return;
    setBusy(true); setErr(null);
    try {
      const l = await api.leaveCreate({ teacher_id: teacher, date, periods: whole ? null : sel, reason: reason.trim() || null });
      setReason(""); setSel([]); onCreated(l);
    } catch (e2) { setErr(errText(e2)); } finally { setBusy(false); }
  }
  return (
    <form onSubmit={submit} className="grid gap-3 rounded-2xl border border-sage-100 bg-white/60 p-3 md:grid-cols-2">
      <label className="text-xs font-semibold text-ink-600">ครูที่ลา
        <select required className="mt-1 w-full rounded-xl border border-sage-100 bg-white/80 px-3 py-2 text-sm text-ink-800" value={teacher} onChange={(e) => setTeacher(e.target.value)} data-no-i18n>
          <option value="">—</option>
          {teachers.map((t) => <option key={t.id} value={t.id}>{`${t.name} (${t.id})`}</option>)}
        </select>
      </label>
      <label className="text-xs font-semibold text-ink-600">วันที่ลา
        <input type="date" required className="mt-1 w-full rounded-xl border border-sage-100 bg-white/80 px-3 py-2 text-sm text-ink-800" value={date} onChange={(e) => setDate(e.target.value)} />
      </label>
      <div className="text-xs font-semibold text-ink-600">
        <div className="mb-1">ช่วงเวลา</div>
        <div className="flex flex-wrap items-center gap-1.5">
          <button type="button" onClick={() => setWhole(true)} className={cn("chip border px-3 py-1", whole ? "border-sage-300 bg-sage-100 text-sage-800" : "border-sage-100 bg-white text-ink-500")}>ทั้งวัน</button>
          <button type="button" onClick={() => setWhole(false)} className={cn("chip border px-3 py-1", !whole ? "border-sage-300 bg-sage-100 text-sage-800" : "border-sage-100 bg-white text-ink-500")}>บางคาบ</button>
          {!whole && periods.map((p) => (
            <button key={p} type="button" onClick={() => setSel((s) => (s.includes(p) ? s.filter((x) => x !== p) : [...s, p].sort((a, b) => a - b)))}
              className={cn("h-7 w-7 rounded-lg border text-xs font-bold", sel.includes(p) ? "border-sage-600 bg-sage-600 text-white" : "border-sage-100 bg-white text-ink-600")}
              aria-pressed={sel.includes(p)} aria-label={`คาบ ${p}`}>{p}</button>
          ))}
        </div>
      </div>
      <label className="text-xs font-semibold text-ink-600">เหตุผล (ไม่บังคับ)
        <input className="mt-1 w-full rounded-xl border border-sage-100 bg-white/80 px-3 py-2 text-sm" maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="เช่น ลาป่วย / ไปราชการ" />
      </label>
      {err && <div className="rounded-xl bg-rose-50 px-3 py-2 text-xs text-rose-700 md:col-span-2">{err}</div>}
      <div className="md:col-span-2">
        <button className="btn-primary" disabled={busy || !teacher || (!whole && !sel.length)}>{busy ? <Loader2 size={16} className="animate-spin" /> : <Plus size={16} />} บันทึกครูลา และหาครูสอนแทน</button>
      </div>
    </form>
  );
}

/** Admin: record teacher leave, then confirm a substitute for each lesson. */
export function AdminSubstitutions() {
  const { data, error, loading, reload } = useAsync(() => api.leaves(), []);
  const [pick, setPick] = useState<Substitution | null>(null);
  const [cancelling, setCancelling] = useState<Leave | null>(null);
  const [toast, setToast] = useState<{ kind: "success" | "error"; message: string } | null>(null);
  const ok = (message: string) => { setToast({ kind: "success", message }); reload(); };
  const fail = (e: unknown) => setToast({ kind: "error", message: errText(e) });
  return (
    <div className="space-y-4">
      {data && <LeaveForm teachers={data.teachers} periods={data.periods} onCreated={(l) => ok((l.substitutions.length
        ? `บันทึกครูลาแล้ว มี ${l.substitutions.length} คาบที่ต้องหาครูสอนแทน`
        : "บันทึกครูลาแล้ว (วันนั้นครูไม่มีคาบสอน)")
        + (l.reopened?.length ? ` · ครูคนนี้เคยรับสอนแทน ${l.reopened.length} คาบในเวลานั้น ระบบเปิดให้หาครูใหม่แล้ว` : ""))} />}
      {!!data?.conflicts && (
        <div className="flex items-start gap-2 rounded-2xl border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700" role="alert">
          <AlertTriangle size={16} className="mt-0.5 shrink-0" />
          <span>{`มีการสอนแทน ${data.conflicts} คาบที่ชนกับตารางปัจจุบัน (ตารางถูกแก้หลังจัดครูสอนแทน) กรุณาตรวจรายการที่มีป้ายสีแดงแล้วเปลี่ยนครูสอนแทน`}</span>
        </div>
      )}
      {error ? <div className="text-sm text-rose-600">{error}</div> : loading && !data ? <Loader2 size={18} className="animate-spin text-ink-400" /> :
        !data?.leaves.length ? <EmptyState icon={CalendarX2} title="ยังไม่มีรายการครูลา" body="บันทึกครูลาด้านบน ระบบจะแนะนำครูที่ว่างให้สอนแทน" /> : (
          <ul className="space-y-3">
            {data.leaves.map((l) => (
              <li key={l.id} className={cn("rounded-2xl border p-3", l.status === "cancelled" ? "border-sage-100 bg-white/40 opacity-60" : "border-sage-100 bg-white/70")}>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-bold text-ink-900" data-no-i18n>{l.teacher_name}</span>
                  <span className="text-sm text-ink-700">{fmtDay(l.date)}</span>
                  <span className="chip bg-sage-50 text-sage-700">{l.periods ? `คาบ ${l.periods.join(", ")}` : "ทั้งวัน"}</span>
                  {l.reason && <span className="text-xs text-ink-500" data-no-i18n>{l.reason}</span>}
                  {l.status === "cancelled" ? <span className="chip bg-white text-ink-400">ยกเลิกแล้ว</span>
                    : l.open ? <span className="chip bg-amber-50 text-amber-700">{`รอครูสอนแทน ${l.open} คาบ`}</span>
                    : l.substitutions.length ? <span className="chip bg-sage-100 text-sage-800">จัดครูสอนแทนครบแล้ว</span> : null}
                  {l.status === "active" && <button className="btn-ghost ml-auto px-3 py-1 text-xs" onClick={() => setCancelling(l)}><X size={14} /> ยกเลิกการลา</button>}
                </div>
                {!!l.substitutions.length && (
                  <ul className="mt-2 space-y-1.5">
                    {l.substitutions.map((s) => (
                      <li key={s.id} className="flex flex-wrap items-center gap-2 rounded-xl bg-white/60 px-2.5 py-1.5 text-sm">
                        <span className="w-16 font-semibold text-ink-700">{`คาบ ${s.period}`}</span>
                        <span className="font-semibold text-ink-900" data-no-i18n>{s.subject_name}</span>
                        <span className="text-xs text-ink-500" data-no-i18n>{s.class_name} · {s.room_name}</span>
                        {s.conflict && <span className="chip bg-rose-50 text-rose-700" title={s.conflict}><AlertTriangle size={12} /> {s.conflict}</span>}
                        <span className="ml-auto flex items-center gap-2">
                          {s.status === "confirmed" ? <>
                            <span className="chip bg-sky-50 text-sky-800"><Users size={12} /> <span data-no-i18n>{s.substitute_teacher_name}</span></span>
                            {l.status === "active" && <button className="text-xs text-ink-400 underline hover:text-ink-700"
                              onClick={() => api.subUnassign(s.id).then(() => ok("ยกเลิกครูสอนแทนแล้ว"), fail)}>เปลี่ยน</button>}
                          </> : s.status === "open" ? (
                            <button className="btn-primary px-3 py-1 text-xs" onClick={() => setPick(s)}><UserCheck size={14} /> เลือกครูสอนแทน</button>
                          ) : <span className="text-xs text-ink-400">ยกเลิกแล้ว</span>}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </li>
            ))}
          </ul>
        )}
      <PickSubstitute sub={pick} onClose={() => setPick(null)} onDone={ok} />
      <Modal open={!!cancelling} onClose={() => setCancelling(null)} title="ยกเลิกรายการครูลา"
        footer={<>
          <button className="btn-ghost" onClick={() => setCancelling(null)}>ไม่ยกเลิก</button>
          <button className="btn bg-rose-600 text-white hover:bg-rose-700" onClick={() => { const l = cancelling!; setCancelling(null); api.leaveCancel(l.id).then(() => ok("ยกเลิกรายการลาแล้ว"), fail); }}>ยกเลิกการลา</button>
        </>}>
        <p className="text-sm text-ink-700">คาบสอนแทนทั้งหมดของการลานี้จะถูกยกเลิก และไม่แสดงในตารางของครู/นักเรียนอีก</p>
      </Modal>
      <AnimatePresence>{toast && <Toast {...toast} onClose={() => setToast(null)} />}</AnimatePresence>
    </div>
  );
}
