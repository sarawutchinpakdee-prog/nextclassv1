import { AnimatePresence, motion } from "framer-motion";
import {
  ArrowRight, CheckCircle2, CircleX, Eye, GitCompareArrows, History, Loader2, Play, RefreshCw, RotateCcw, Trash2, Undo2, Wand2,
} from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import ClearAllDialog from "../components/ClearAllDialog";
import { ApiErrorState, ConfirmDialog, EmptyState, Modal, PageSkeleton } from "../components/states";
import { Card, CardHeader, PageHeader, Toast } from "../components/ui";
import { api } from "../lib/api";
import { DAY_TH, cn, statusTh } from "../lib/meta";
import { usePerms } from "../lib/me";
import { fmtDate } from "../lib/timetable";
import type { CompareData, HistVersion, VersionDetail } from "../lib/types4";
import { useAsync } from "../lib/useAsync";

const SOURCE_TH: Record<string, string> = { adopt: "ยืนยันตาราง", proposal: "AI / ข้อเสนอ", undo: "Undo", restore: "Restore", manual: "แก้ไขด้วยมือ" };

export default function HistoryPage() {
  const perms = usePerms();
  const { data, error, errorObj, loading, reload } = useAsync(() => api.historyList(), []);
  const [toast, setToast] = useState<{ kind: "success" | "error"; message: string } | null>(null);
  const [pick, setPick] = useState<number[]>([]);
  const [detail, setDetail] = useState<VersionDetail | null>(null);
  const [confirm, setConfirm] = useState<{ kind: "restore" | "undo" | "adopt" | "delete_version" | "delete_run"; v?: HistVersion; runId?: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const [clearing, setClearing] = useState(false);

  const fail = (e: unknown) => setToast({ kind: "error", message: e instanceof Error ? e.message : String(e) });

  async function doConfirm() {
    if (!confirm) return;
    setBusy(true);
    try {
      if (confirm.kind === "restore" && confirm.v) {
        const v = await api.restore(confirm.v.id);
        setToast({ kind: "success", message: `Restore สำเร็จ: สร้างเวอร์ชัน ${v.version_no} จาก Snapshot ของเวอร์ชัน ${confirm.v.version_no}` });
      } else if (confirm.kind === "undo") {
        const v = await api.undo();
        setToast({ kind: "success", message: `Undo สำเร็จ: เวอร์ชัน ${v.version_no} คือเนื้อหาก่อนการเปลี่ยนแปลงล่าสุด` });
      } else if (confirm.kind === "delete_version" && confirm.v) {
        const r = await api.deleteVersion(confirm.v.id);
        setToast({ kind: "success", message: `ลบเวอร์ชัน ${r.version_no} แล้ว${r.run_deleted ? " (พร้อมตารางของเวอร์ชันนั้น)" : ""}` });
      } else if (confirm.kind === "delete_run" && confirm.runId) {
        await api.deleteRun(confirm.runId);
        setToast({ kind: "success", message: `ลบตาราง #${confirm.runId} แล้ว` });
      } else if (confirm.kind === "adopt" && confirm.runId) {
        const v = await api.adopt(confirm.runId);
        setToast({ kind: "success", message: `ตาราง #${confirm.runId} เป็นเวอร์ชัน ${v.version_no} แล้ว` });
      }
      setConfirm(null);
      setPick([]);
      await reload();
    } catch (e) { fail(e); } finally { setBusy(false); }
  }

  async function openDetail(id: number) {
    try { setDetail(await api.historyDetail(id)); } catch (e) { fail(e); }
  }

  if (loading && !data) return <PageSkeleton cards={3} />;
  if (error || !data) return <ApiErrorState error={errorObj ?? error} onRetry={reload} admin={perms.isAdmin} />;
  const adoptable = data.runs.filter((r) => r.schedule_status === "ready" && !r.in_version);

  return (
    <>
      <PageHeader title="ขั้นที่ 3 · ยืนยันตารางและเวอร์ชัน" subtitle="ตรวจตารางที่สร้างเสร็จแล้วกด “ใช้เป็นตารางปัจจุบัน” · ทุกการเปลี่ยนแปลงถูกเก็บเป็นเวอร์ชัน ย้อนกลับได้เสมอ"
        actions={<>
          <button className="btn-ghost" onClick={reload} disabled={loading}><RefreshCw size={16} className={loading ? "animate-spin" : ""} /> รีเฟรช</button>
          {perms.restore_version && <button className="btn-ghost text-rose-700" onClick={() => setClearing(true)} title="ลบตารางและเวอร์ชันทั้งหมด (กู้คืนไม่ได้)"><Trash2 size={16} /> ล้างตารางและเวอร์ชันทั้งหมด</button>}
          {perms.restore_version && <button className="btn-ghost" disabled={!data.can_undo} onClick={() => setConfirm({ kind: "undo" })} title={data.can_undo ? "ย้อนการเปลี่ยนแปลงล่าสุด" : "ไม่มีเวอร์ชันก่อนหน้า"}><Undo2 size={16} /> Undo ล่าสุด</button>}
        </>} />

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          {pick.length === 2 && <ComparePanel a={Math.min(...pick)} b={Math.max(...pick)} versions={data.versions} onClose={() => setPick([])} />}
          <Card>
            <CardHeader icon={History} title="รายการเวอร์ชัน" subtitle={pick.length === 1 ? "เลือกอีก 1 เวอร์ชันเพื่อเปรียบเทียบ" : "เลือก 2 เวอร์ชันเพื่อเปรียบเทียบ"} />
            {!data.versions.length ? (
              <EmptyState icon={History} title="ยังไม่มีเวอร์ชัน" body={perms.generate_schedule ? "สร้างตารางแล้วกด “ใช้เป็นตารางปัจจุบัน” เพื่อเริ่มประวัติเวอร์ชัน" : "รอผู้ดูแลระบบยืนยันตารางเรียน"} className="border-0 bg-transparent shadow-none" />
            ) : (
              <ol className="relative space-y-3 before:absolute before:bottom-2 before:left-[15px] before:top-2 before:w-px before:bg-sage-100">
                {data.versions.map((v, i) => {
                  const checked = pick.includes(v.id);
                  return (
                    <motion.li key={v.id} initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: Math.min(i * 0.03, 0.3) }} className="relative pl-10">
                      <span className={cn("absolute left-1.5 top-4 grid h-6 w-6 place-items-center rounded-full text-[10px] font-bold", v.is_current ? "bg-sage-600 text-white" : "border border-sage-200 bg-white text-ink-500")}>{v.version_no}</span>
                      <div className={cn("rounded-2xl border bg-white/70 p-3 transition sm:p-4", v.is_current ? "border-sage-300" : "border-sage-100", checked && "ring-2 ring-sky-300")}>
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-bold text-ink-900">เวอร์ชัน {v.version_no}</span>
                          {v.is_current && <span className="chip bg-sage-600 text-white">ปัจจุบัน</span>}
                          <span className="chip bg-sage-50 text-sage-800">{SOURCE_TH[v.source] ?? v.source}</span>
                          <span className="chip border border-sage-100 bg-white text-ink-500" title={v.solver_status ?? ""}>{statusTh(v.solver_status)}</span>
                          <span className="ml-auto text-sm font-extrabold tabular-nums text-sage-700">{v.total_score ?? "-"}</span>
                        </div>
                        <div className="mt-1 text-xs text-ink-500">{fmtDate(v.created_at)} · โดย {v.created_by} · {v.entries} คาบ · ตาราง #{v.run_id}</div>
                        <div className="mt-1 flex flex-wrap gap-x-3 text-xs text-ink-500">
                          <span className="inline-flex items-center gap-1">{v.hard_passed ? <CheckCircle2 size={12} className="text-sage-600" /> : <CircleX size={12} className="text-rose-600" />}กฎบังคับ {v.constraint_summary.hard_passed}/{v.constraint_summary.hard_checks}</span>
                          <span>เงื่อนไขเพิ่มเติม {v.constraint_summary.dynamic} (บังคับ {v.constraint_summary.dynamic_hard} · ควรทำ {v.constraint_summary.dynamic_soft})</span>
                        </div>
                        {v.note && <div className="mt-1 text-xs italic text-ink-400">{v.note}</div>}
                        <div className="mt-3 flex flex-wrap gap-2">
                          <button className="btn-ghost px-2.5 py-1.5 text-xs" onClick={() => openDetail(v.id)}><Eye size={14} /> รายละเอียด</button>
                          <Link className="btn-ghost px-2.5 py-1.5 text-xs" to={`/timetable?version=${v.id}`}><ArrowRight size={14} /> ดูตารางเวอร์ชันนี้</Link>
                          <button className={cn("btn px-2.5 py-1.5 text-xs border", checked ? "border-sky-300 bg-sky-50 text-sky-700" : "border-sage-100 bg-white/70 text-ink-700")}
                            onClick={() => setPick((p) => (checked ? p.filter((x) => x !== v.id) : [...p.slice(-1), v.id]))}><GitCompareArrows size={14} /> {checked ? "เลือกแล้ว" : "เปรียบเทียบ"}</button>
                          {perms.restore_version && !v.is_current && (
                            <button className="btn-ghost px-2.5 py-1.5 text-xs text-sage-800" disabled={!v.snapshot_available} onClick={() => setConfirm({ kind: "restore", v })}><RotateCcw size={14} /> Restore</button>
                          )}
                          {perms.restore_version && !v.is_current && (
                            <button className="btn-ghost px-2.5 py-1.5 text-xs text-rose-700" onClick={() => setConfirm({ kind: "delete_version", v })} title="ลบเวอร์ชันนี้"><Trash2 size={14} /> ลบ</button>
                          )}
                        </div>
                      </div>
                    </motion.li>
                  );
                })}
              </ol>
            )}
          </Card>
        </div>

        <div className="space-y-4">
          {perms.generate_schedule && (
            <Card delay={0.05}>
              <CardHeader icon={Wand2} title="ต้องการตารางใหม่?" subtitle="สร้างได้ที่ขั้นที่ 2 หลังตรวจสอบข้อมูลผ่านแล้ว" />
              <Link className="btn-primary w-full" to="/validator"><Play size={16} /> ไปตรวจสอบข้อมูลและสร้างตาราง</Link>
              <p className="mt-2 text-[11px] text-ink-400">ตารางที่สร้างเสร็จจะขึ้นในรายการด้านล่าง กด “ใช้เป็นตารางปัจจุบัน” เพื่อยืนยัน</p>
            </Card>
          )}
          <Card delay={0.08}>
            <CardHeader icon={Play} title="ผลการจัดตารางล่าสุด" />
            {!data.runs.length ? <p className="text-sm text-ink-400">ยังไม่มีการสร้างตาราง</p> : (
              <ul className="space-y-2 text-sm">
                {data.runs.slice(0, 8).map((r) => (
                  <li key={r.id} className="rounded-2xl border border-sage-100 bg-white/60 px-3 py-2">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold">#{r.id} <span className="font-normal text-ink-400">{statusTh(r.solver_status ?? r.state)}</span></span>
                      <span className={cn("chip", r.schedule_status === "ready" ? "bg-sage-100 text-sage-800" : r.state === "running" || r.state === "queued" ? "bg-sky-50 text-sky-700" : "bg-rose-50 text-rose-700")}>
                        {statusTh(r.schedule_status ?? r.state)}</span>
                    </div>
                    <div className="text-[11px] text-ink-400">{fmtDate(r.created_at)}{r.total_score != null ? ` · score ${r.total_score}` : ""}{r.in_version ? " · อยู่ในประวัติแล้ว" : ""}</div>
                    {perms.generate_schedule && r.schedule_status === "ready" && !r.in_version && (
                      <button className="btn-ghost mt-2 w-full px-2 py-1.5 text-xs" onClick={() => setConfirm({ kind: "adopt", runId: r.id })}>ใช้เป็นตารางปัจจุบัน</button>
                    )}
                    {perms.generate_schedule && !r.in_version && r.state !== "running" && r.state !== "queued" && (
                      <button className="btn-ghost mt-2 w-full px-2 py-1.5 text-xs text-rose-700" onClick={() => setConfirm({ kind: "delete_run", runId: r.id })}><Trash2 size={13} /> ลบตารางนี้</button>
                    )}
                  </li>
                ))}
              </ul>
            )}
            {!perms.generate_schedule && adoptable.length > 0 && <p className="mt-2 text-[11px] text-ink-400">มี {adoptable.length} ตารางรอ Admin ยืนยัน</p>}
          </Card>
        </div>
      </div>

      <Modal open={!!detail} onClose={() => setDetail(null)} title={detail ? `เวอร์ชัน ${detail.version_no}` : ""} wide>
        {detail && <DetailBody d={detail} />}
      </Modal>
      <ConfirmDialog open={!!confirm} busy={busy} onClose={() => setConfirm(null)} onConfirm={doConfirm}
        danger={confirm?.kind === "delete_version" || confirm?.kind === "delete_run"}
        title={confirm?.kind === "restore" ? `Restore เวอร์ชัน ${confirm.v?.version_no}?` : confirm?.kind === "undo" ? "Undo การเปลี่ยนแปลงล่าสุด?"
          : confirm?.kind === "delete_version" ? `ลบเวอร์ชัน ${confirm.v?.version_no}?` : confirm?.kind === "delete_run" ? `ลบตาราง #${confirm.runId}?` : `ใช้ตาราง #${confirm?.runId} เป็นตารางปัจจุบัน?`}
        confirmLabel={confirm?.kind === "restore" ? "ยืนยัน Restore" : confirm?.kind === "undo" ? "ยืนยัน Undo" : confirm?.kind === "delete_version" || confirm?.kind === "delete_run" ? "ลบถาวร" : "ยืนยัน"}
        body={confirm?.kind === "delete_version" ? (
          <ul className="list-disc space-y-1 pl-5">
            <li>ลบเวอร์ชัน {confirm.v?.version_no} และ <b>ตารางที่อยู่ในเวอร์ชันนี้</b> ออกจากระบบ <b>กู้คืนไม่ได้</b></li>
            <li>เวอร์ชันอื่นและเวอร์ชันปัจจุบันไม่ถูกแตะ สาย Undo ยังต่อเนื่อง</li>
            <li>ถ้ามีลิงก์ QR ที่ใช้งานอยู่ตรึงเวอร์ชันนี้ไว้ ระบบจะไม่ให้ลบ</li>
            <li>การลบถูกบันทึกในบันทึกการใช้งาน</li>
          </ul>
        ) : confirm?.kind === "delete_run" ? "ลบตารางที่สร้างไว้นี้ (ยังไม่ได้ถูกยืนยันเป็นเวอร์ชัน) ออกจากระบบ กู้คืนไม่ได้ — ตารางปัจจุบันและเวอร์ชันในประวัติไม่ถูกแตะ"
        : confirm?.kind === "restore" ? (
          <ul className="list-disc space-y-1 pl-5">
            <li>ระบบจะสร้าง <b>เวอร์ชันใหม่</b> จาก Snapshot ของเวอร์ชัน {confirm.v?.version_no} (คะแนน {confirm.v?.total_score ?? "-"})</li>
            <li>เวอร์ชันเดิมทั้งหมดยังอยู่ครบ ไม่มีการลบประวัติ</li>
            <li>ตารางเวอร์ชันนั้นจะถูกตรวจซ้ำกับข้อมูลปัจจุบันก่อนใช้งาน</li>
            <li>เงื่อนไขเพิ่มเติมจะถูกคืนเป็นของเวอร์ชันนั้น</li>
          </ul>
        ) : confirm?.kind === "undo" ? "ระบบจะสร้างเวอร์ชันใหม่ที่มีเนื้อหาเหมือนเวอร์ชันก่อนการเปลี่ยนแปลงล่าสุด (ไม่ลบเวอร์ชันใด)"
          : "ตารางนี้ผ่านการตรวจซ้ำแล้ว จะถูกบันทึกเป็นเวอร์ชันใหม่ในประวัติ"} />
      <ClearAllDialog open={clearing} onClose={() => setClearing(false)}
        onDone={(message) => { setToast({ kind: "success", message }); setPick([]); void reload(); }} />
      <AnimatePresence>{toast && <Toast {...toast} onClose={() => setToast(null)} />}</AnimatePresence>
    </>
  );
}

function DetailBody({ d }: { d: VersionDetail }) {
  return (
    <div className="space-y-4 text-sm">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {[["คะแนน", d.total_score ?? "-"], ["ผลการจัด", statusTh(d.solver_status)], ["คาบ", d.snapshot.entries], ["สร้างโดย", d.created_by]].map(([k, v]) => (
          <div key={k as string} className="rounded-2xl bg-sage-50 px-3 py-2"><div className="text-[11px] text-ink-400">{k}</div><div className="font-bold">{v}</div></div>
        ))}
      </div>
      <div className="text-xs text-ink-500">{fmtDate(d.created_at)} · {SOURCE_TH[d.source] ?? d.source}{d.note ? ` · ${d.note}` : ""} · Snapshot: {d.snapshot.groups} กลุ่ม · {d.snapshot.teachers} ครู · {d.snapshot.rooms} ห้อง · {Object.entries(d.snapshot.per_day).map(([k, v]) => `${DAY_TH[k]} ${v}`).join(" · ")}</div>
      <section>
        <h4 className="label mb-1">กฎบังคับ (ห้ามผิด)</h4>
        <ul className="grid gap-1 sm:grid-cols-2">
          {d.hard_checks.map((h) => <li key={h.id} className="flex items-center gap-2 text-xs">{h.passed ? <CheckCircle2 size={13} className="text-sage-600" /> : <CircleX size={13} className="text-rose-600" />}<span className="truncate">{h.label}</span></li>)}
        </ul>
      </section>
      <section>
        <h4 className="label mb-1">คะแนนคุณภาพ (ควรทำ)</h4>
        <ul className="grid gap-1 sm:grid-cols-2">
          {d.soft_scores.map((s) => <li key={s.id} className="flex justify-between gap-2 text-xs"><span className="truncate">{s.label}</span><b className="tabular-nums">{s.score}</b></li>)}
        </ul>
      </section>
      <section>
        <h4 className="label mb-1">Dynamic Constraints ใน Snapshot ({d.constraints.length})</h4>
        {d.constraints.length ? <ul className="space-y-1 text-xs">{d.constraints.map((c) => <li key={c.id}><code className="text-ink-400">{c.id}</code> {c.label ?? c.type} {c.hard === false && <span className="chip bg-amber-50 text-amber-700">soft</span>}</li>)}</ul>
          : <p className="text-xs text-ink-400">ไม่มี</p>}
      </section>
      <Link to={`/timetable?version=${d.id}`} className="btn-primary w-full">ดูตารางเวอร์ชันนี้</Link>
    </div>
  );
}

function ComparePanel({ a, b, versions, onClose }: { a: number; b: number; versions: HistVersion[]; onClose: () => void }) {
  const { data, error, loading } = useAsync<CompareData>(() => api.compare(a, b), [a, b]);
  const va = versions.find((v) => v.id === a), vb = versions.find((v) => v.id === b);
  const loc = (l: CompareData["diff"]["changes"][number]["from"]) => (l ? `${DAY_TH[l.day]} คาบ ${l.period} · ${l.room_name} · ${l.teacher_name}` : "—");
  return (
    <Card className="border-sky-100">
      <CardHeader icon={GitCompareArrows} title={`เปรียบเทียบ v${va?.version_no} → v${vb?.version_no}`} action={<button className="btn-ghost px-2.5 py-1 text-xs" onClick={onClose}>ปิด</button>} />
      {loading ? <div className="flex items-center gap-2 py-6 text-sm text-ink-500"><Loader2 size={16} className="animate-spin" /> กำลังเปรียบเทียบ...</div> : error || !data ? <p className="text-sm text-rose-600">{error}</p> : (
        <div className="space-y-3 text-sm">
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            <Stat k="คาบที่เปลี่ยน" v={data.diff.summary.changed} />
            <Stat k="ย้ายเวลา" v={data.diff.summary.moved_slot} />
            <Stat k="เปลี่ยนห้อง" v={data.diff.summary.room_changed} />
            <Stat k="คะแนน" v={data.score_delta == null ? "-" : `${data.score_delta > 0 ? "+" : ""}${data.score_delta}`} />
          </div>
          {data.same_snapshot && <p className="text-xs text-ink-500">ทั้งสองเวอร์ชันใช้ Snapshot เดียวกัน (เช่น เกิดจาก Restore/Undo) — ตารางเหมือนกันทุกคาบ</p>}
          {(data.constraints.added.length > 0 || data.constraints.removed.length > 0) && (
            <p className="text-xs text-ink-500">Constraints: +{data.constraints.added.map((c) => c.label ?? c.id).join(", ") || "0"} / −{data.constraints.removed.map((c) => c.label ?? c.id).join(", ") || "0"}</p>
          )}
          {data.diff.changes.length > 0 && (
            <div className="max-h-72 overflow-y-auto rounded-2xl border border-sage-100 scrollbar-thin">
              <table className="w-full text-xs">
                <thead className="sticky top-0 bg-white"><tr className="text-left text-ink-400"><th className="p-2">วิชา / กลุ่ม</th><th className="p-2">v{va?.version_no}</th><th className="p-2">v{vb?.version_no}</th></tr></thead>
                <tbody>
                  {data.diff.changes.map((c, i) => (
                    <tr key={i} className="border-t border-sage-50 align-top">
                      <td className="p-2"><b>{c.subject_name}</b><div className="text-ink-400">{c.class_name}</div></td>
                      <td className="p-2 text-ink-500">{loc(c.from)}</td>
                      <td className="p-2 text-sage-800">{loc(c.to)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </Card>
  );
}

function Stat({ k, v }: { k: string; v: number | string }) {
  return <div className="rounded-2xl bg-sky-50/60 px-3 py-2"><div className="text-[11px] text-ink-400">{k}</div><div className="text-lg font-extrabold tabular-nums">{v}</div></div>;
}
