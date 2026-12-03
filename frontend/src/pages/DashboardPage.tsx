import {
  Activity, ArrowRight, BarChart3, BookOpen, CalendarCheck2, CalendarRange, CheckCircle2, CircleAlert, Database, DoorOpen,
  GraduationCap, History, QrCode, RefreshCw, ShieldCheck, Users,
} from "lucide-react";
import { Link } from "react-router-dom";
import { Columns, Donut, HBars, PALETTE } from "../components/charts";
import { ApiErrorState, EmptyState, NoDataset, NoSchedule, PageSkeleton, StatCard } from "../components/states";
import { Card, CardHeader, ScoreRing } from "../components/ui";
import { api } from "../lib/api";
import { DAY_TH, ROOM_TYPE_TH, cn } from "../lib/meta";
import { fmtDate } from "../lib/timetable";
import type { Activity as Act } from "../lib/types4";
import { useAsync } from "../lib/useAsync";

const ACT_ICON = { audit: ShieldCheck, import: Database, run: CalendarCheck2 };

export default function DashboardPage() {
  const { data, error, errorObj, loading, reload } = useAsync(() => api.overview(), []);
  if (loading && !data) return <PageSkeleton cards={6} />;
  if (error || !data) return <ApiErrorState error={errorObj ?? error} onRetry={reload} />;

  const admin = data.role === "admin";
  const s = data.schedule;
  const c = data.counts;
  const kpis = [
    { icon: GraduationCap, label: "กลุ่มเรียน", value: c.classes ?? 0 },
    { icon: Users, label: "ครูผู้สอน", value: c.teachers ?? 0 },
    { icon: DoorOpen, label: "ห้องเรียน", value: c.rooms ?? 0 },
    { icon: BookOpen, label: "รายวิชา", value: c.subjects ?? 0 },
    { icon: CalendarRange, label: "คาบที่จัดแล้ว", value: s ? s.scheduled_periods : "–", sub: s ? `จากที่ต้องจัด ${s.required_periods} คาบ` : "ยังไม่มีตาราง" },
    { icon: CheckCircle2, label: "ความครบถ้วน", value: s ? `${s.completion_pct}%` : "–", sub: s ? (s.hard_passed ? "ผ่าน Hard Constraints ทั้งหมด" : "มีข้อผิดพลาด") : "—", tone: s && s.completion_pct < 100 ? "amber" as const : "sage" as const },
  ];

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <span className="label">Dashboard</span>
          <h1 className="mt-1 text-2xl font-extrabold tracking-tight sm:text-3xl">ภาพรวม Next Class</h1>
          <p className="mt-1 text-sm text-ink-500">ทุกตัวเลขคำนวณจากฐานข้อมูลและตารางที่ใช้งานอยู่จริง</p>
        </div>
        <button className="btn-ghost self-start sm:self-auto" onClick={reload} disabled={loading}><RefreshCw size={16} className={loading ? "animate-spin" : ""} /> รีเฟรช</button>
      </div>

      {!data.has_dataset ? <NoDataset admin={admin} /> : (
        <>
          {/* KPI row */}
          <div className="grid grid-cols-2 gap-3 sm:gap-4 md:grid-cols-3 xl:grid-cols-6">
            {kpis.map((k, i) => <StatCard key={k.label} {...k} delay={i * 0.04} />)}
          </div>

          {/* Bento: schedule status + dataset */}
          <div className="grid gap-4 lg:grid-cols-3">
            <Card className="relative overflow-hidden lg:col-span-2">
              <div className="pointer-events-none absolute -right-20 -top-20 h-64 w-64 rounded-full bg-sage-200/40 blur-3xl" />
              <CardHeader icon={CalendarCheck2} title="สถานะตารางเรียนปัจจุบัน"
                subtitle={s ? `${s.version_no ? `เวอร์ชัน ${s.version_no}` : `ตาราง #${s.run_id} (ยังไม่ได้ยืนยันเป็นเวอร์ชัน)`} · ${fmtDate(s.created_at)}` : "ยังไม่มีตาราง"} />
              {s ? (
                <div className="relative flex flex-col gap-6 sm:flex-row sm:items-center">
                  <ScoreRing value={Math.round(s.total_score ?? 0)} label="Total Score" size={136} />
                  <div className="grid flex-1 grid-cols-2 gap-3 text-sm">
                    <Info label="Solver" value={s.solver_status ?? "-"} />
                    <Info label="Hard Constraints" value={s.hard_passed ? "ผ่านทั้งหมด" : "ไม่ผ่าน"} good={!!s.hard_passed} />
                    <Info label="Compactness" value={`${s.compactness}%`} />
                    <Info label="ช่องว่างของกลุ่ม" value={`${s.group_gaps} คาบ`} />
                    <div className="col-span-2 flex flex-wrap gap-2 pt-1">
                      <Link to="/timetable" className="btn-primary px-3 py-2">ดูตารางเรียน <ArrowRight size={15} /></Link>
                      <Link to="/analytics" className="btn-ghost px-3 py-2"><BarChart3 size={15} /> Analytics</Link>
                      <Link to="/history" className="btn-ghost px-3 py-2"><History size={15} /> ประวัติ ({data.versions})</Link>
                    </div>
                  </div>
                </div>
              ) : <NoSchedule admin={admin} message={data.latest_run ? `ล่าสุด: ตาราง #${data.latest_run.id} สถานะ ${data.latest_run.schedule_status ?? data.latest_run.state}` : undefined} />}
              {s?.dataset_changed && (
                <p className="relative mt-4 flex items-center gap-2 rounded-2xl bg-amber-50 px-3 py-2 text-xs font-semibold text-amber-700"><CircleAlert size={14} /> ข้อมูล Dataset เปลี่ยนไปหลังจากสร้างตารางนี้ ควรสร้างตารางใหม่</p>
              )}
            </Card>
            <Card delay={0.05}>
              <CardHeader icon={Database} title="Dataset ปัจจุบัน" subtitle={data.dataset?.last_import ? `นำเข้าล่าสุด ${fmtDate(data.dataset.last_import.at)}` : undefined} />
              {data.dataset && (
                <div className="space-y-3 text-sm">
                  <div className="flex items-center justify-between"><span className="text-ink-500">Data Quality</span><span className="text-lg font-extrabold text-sage-700">{data.dataset.quality_score}</span></div>
                  <div className="flex items-center justify-between"><span className="text-ink-500">สถานะ</span>
                    <span className={cn("chip", data.dataset.ok ? "bg-sage-100 text-sage-800" : "bg-rose-50 text-rose-700")}>{data.dataset.ok ? "พร้อมจัดตาราง" : `${data.dataset.issues.errors} ข้อผิดพลาด`}</span></div>
                  <div className="flex items-center justify-between"><span className="text-ink-500">คาบที่ต้องจัด/สัปดาห์</span><span className="font-semibold tabular-nums">{data.dataset.required_periods}</span></div>
                  <div className="flex items-center justify-between"><span className="text-ink-500">ช่องคาบเรียน/สัปดาห์</span><span className="font-semibold tabular-nums">{data.dataset.class_slots}</span></div>
                  <div className="flex items-center justify-between"><span className="text-ink-500">Fingerprint</span><code className="rounded-lg bg-sage-50 px-2 py-0.5 text-xs">{data.dataset.fingerprint.slice(0, 12)}</code></div>
                  {admin && data.share_links_active != null && (
                    <Link to="/share" className="flex items-center justify-between rounded-2xl border border-sage-100 bg-white/60 px-3 py-2 hover:border-sage-300">
                      <span className="flex items-center gap-2 text-ink-700"><QrCode size={15} /> QR Link ที่ใช้งานอยู่</span><span className="font-bold">{data.share_links_active}</span>
                    </Link>
                  )}
                </div>
              )}
            </Card>
          </div>

          {s && (
            <div className="grid gap-4 lg:grid-cols-3">
              <Card delay={0.08}>
                <CardHeader icon={Users} title="ภาระงานสอน (Teacher Workload)" subtitle={`เฉลี่ย ${s.workload_summary.mean} คาบ/สัปดาห์ · Balance ${s.workload_summary.workload_balance}`} />
                {s.workload ? (
                  <HBars limit={8} unit=" คาบ" rows={s.workload.map((w) => ({ label: w.name, value: w.periods, marker: w.max, hint: `/ ${w.max}` }))}
                    tone={(v, r) => (r.marker && v > r.marker ? "rose" : r.marker && v / r.marker > 0.9 ? "amber" : "sage")} />
                ) : (
                  <>
                    <Columns data={s.workload_distribution.map((d) => ({ label: d.range, value: d.teachers }))} height={110} />
                    <p className="mt-2 text-center text-[11px] text-ink-400">จำนวนครูแยกตามช่วงคาบสอน/สัปดาห์ (รายบุคคลดูได้เฉพาะ Admin)</p>
                  </>
                )}
              </Card>
              <Card delay={0.1}>
                <CardHeader icon={DoorOpen} title="การใช้ห้อง (Room Utilization)" subtitle={`ใช้งานรวม ${s.room_utilization.overall}% · ห้องที่ไม่ถูกใช้ ${s.room_utilization.unused} ห้อง`} />
                <Donut size={132} segments={s.room_utilization.by_type.map((t, i) => ({ label: `${ROOM_TYPE_TH[t.type] ?? t.type} (${t.utilization}%)`, value: t.uses, color: PALETTE[i % PALETTE.length] }))}
                  center={<div><div className="text-xl font-extrabold text-ink-900">{s.room_utilization.overall}%</div><div className="text-[10px] text-ink-400">ใช้งาน</div></div>} />
              </Card>
              <Card delay={0.12}>
                <CardHeader icon={CalendarRange} title="คาบเรียนรายวัน" subtitle={`ทฤษฎี ${s.course_types.theory} · ปฏิบัติ ${s.course_types.practical} คาบ`} />
                <Columns data={Object.entries(s.per_day).map(([d, v]) => ({ label: DAY_TH[d] ?? d, value: v }))} />
              </Card>
            </div>
          )}

          <Card delay={0.14}>
            <CardHeader icon={Activity} title="กิจกรรมล่าสุด (Recent Activity)" />
            {data.recent_activity.length ? (
              <ul className="grid gap-x-6 gap-y-1 md:grid-cols-2">
                {data.recent_activity.map((a, i) => <ActivityRow key={i} a={a} />)}
              </ul>
            ) : <EmptyState title="ยังไม่มีกิจกรรม" className="border-0 bg-transparent py-6 shadow-none" />}
          </Card>
        </>
      )}
    </div>
  );
}

function Info({ label, value, good }: { label: string; value: string; good?: boolean }) {
  return (
    <div className="rounded-2xl border border-sage-100 bg-white/60 px-3 py-2">
      <div className="text-[11px] font-semibold text-ink-400">{label}</div>
      <div className={cn("font-bold", good === false ? "text-rose-600" : good ? "text-sage-700" : "text-ink-900")}>{value}</div>
    </div>
  );
}

function ActivityRow({ a }: { a: Act }) {
  const Icon = ACT_ICON[a.kind] ?? Activity;
  const bad = a.outcome && a.outcome !== "ok";
  return (
    <li className="flex items-center gap-3 border-b border-sage-50 py-2 text-sm last:border-0">
      <span className={cn("grid h-8 w-8 shrink-0 place-items-center rounded-xl", bad ? "bg-amber-50 text-amber-600" : "bg-sage-50 text-sage-700")}><Icon size={15} /></span>
      <div className="min-w-0 flex-1">
        <div className="truncate font-semibold text-ink-800">{a.title}</div>
        <div className="text-[11px] text-ink-400">{fmtDate(a.at)}{a.user ? ` · ${a.user}` : ""}{bad ? ` · ${a.outcome}` : ""}</div>
      </div>
    </li>
  );
}
