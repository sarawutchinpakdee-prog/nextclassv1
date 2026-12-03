import { CheckCircle2, CircleX, DoorOpen, Gauge, GraduationCap, Lock, RefreshCw, Users } from "lucide-react";
import { useState } from "react";
import { Columns, Donut, HBars, Heatmap, Meter, PALETTE } from "../components/charts";
import { ApiErrorState, EmptyState, PageSkeleton, Segmented, StatCard } from "../components/states";
import { Card, CardHeader, PageHeader, ScoreRing } from "../components/ui";
import { api } from "../lib/api";
import { DAY_TH, ROOM_TYPE_TH, cn, statusTh } from "../lib/meta";
import { usePerms } from "../lib/me";
import type { AnalyticsData } from "../lib/types4";
import { useAsync } from "../lib/useAsync";

type Tab = "group" | "teacher" | "room" | "quality";
const TABS: { value: Tab; label: string; icon: typeof Users }[] = [
  { value: "quality", label: "คุณภาพตาราง", icon: Gauge }, { value: "group", label: "กลุ่มเรียน", icon: GraduationCap },
  { value: "teacher", label: "ครู", icon: Users }, { value: "room", label: "ห้อง", icon: DoorOpen },
];

export default function AnalyticsPage() {
  const perms = usePerms();
  const { data, error, errorObj, loading, reload } = useAsync(() => api.analytics(), []);
  const [tab, setTab] = useState<Tab>("quality");
  return (
    <>
      <PageHeader title="Analytics" subtitle={data ? `วิเคราะห์จากตารางจริง ${data.version_no ? `เวอร์ชัน ${data.version_no}` : `#${data.run_id}`}` : "วิเคราะห์คุณภาพตารางเรียน"}
        actions={<button className="btn-ghost" onClick={reload} disabled={loading}><RefreshCw size={16} className={loading ? "animate-spin" : ""} /> รีเฟรช</button>} />
      {loading && !data ? <PageSkeleton /> : error || !data ? <ApiErrorState error={errorObj ?? error} onRetry={reload} admin={perms.isAdmin} /> : (
        <div className="space-y-4">
          <Segmented value={tab} onChange={setTab} options={TABS.map((t) => ({ ...t, label: <span className="inline-flex items-center gap-1">{t.label}{!data.allowed_sections.includes(t.value) && <Lock size={11} />}</span> }))} />
          {!data.allowed_sections.includes(tab) ? (
            <EmptyState icon={Lock} tone="rose" title="ไม่มีสิทธิ์ดู Analytics ส่วนนี้" body="ข้อมูลภาระงานรายบุคคลของครูเปิดให้เฉพาะ Admin (ตั้งค่าได้ที่ VIEWER_ANALYTICS_SECTIONS)" />
          ) : tab === "quality" ? <Quality d={data} /> : tab === "group" ? <Groups d={data} /> : tab === "teacher" ? <Teachers d={data} /> : <Rooms d={data} />}
        </div>
      )}
    </>
  );
}

function Quality({ d }: { d: AnalyticsData }) {
  const q = d.quality!;
  const m = q.metrics;
  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <Card className="flex flex-col items-center justify-center gap-3 text-center">
        <ScoreRing value={Math.round(q.total_score ?? 0)} label="คะแนนรวม" size={150} />
        <div className={cn("chip", q.hard_passed ? "bg-sage-100 text-sage-800" : "bg-rose-50 text-rose-700")}>
          {q.hard_passed ? <CheckCircle2 size={12} /> : <CircleX size={12} />} กฎบังคับ{q.hard_passed ? "ผ่านทั้งหมด" : "ไม่ผ่าน"}
        </div>
        <p className="text-xs text-ink-400" title={q.solver_status ?? ""}>ผลการจัด: {statusTh(q.solver_status)} · {q.runtime_seconds != null ? `${q.runtime_seconds.toFixed(1)} วินาที` : ""}</p>
      </Card>
      <Card className="lg:col-span-2" delay={0.05}>
        <CardHeader icon={Gauge} title="ตัวชี้วัดคุณภาพ" />
        <div className="grid grid-cols-2 gap-3 md:grid-cols-3">
          <Meter label="ผ่านเงื่อนไข" value={m.constraint_satisfaction?.pct} />
          <Meter label="คาบเรียนต่อเนื่อง" value={q.compactness} />
          <Meter label="ภาระครูสมดุล (สัปดาห์)" value={q.workload_balance} />
          <Meter label="ภาระครูสมดุล (รายวัน)" value={q.daily_balance} />
          <Meter label="นักเรียนไม่มีคาบว่างคั่น" value={m.student_gap_score} />
          <Meter label="วิชาปฏิบัติเรียนต่อเนื่อง" value={m.practical_block_quality} />
        </div>
        <div className="mt-4 grid grid-cols-3 gap-3 text-center text-sm">
          <div className="rounded-2xl bg-sage-50 p-3"><div className="text-xl font-extrabold">{q.gap_analysis.group_gaps}</div><div className="text-[11px] text-ink-500">คาบว่างคั่นของกลุ่ม</div></div>
          <div className="rounded-2xl bg-sage-50 p-3"><div className="text-xl font-extrabold">{q.gap_analysis.groups_with_gaps}</div><div className="text-[11px] text-ink-500">กลุ่มที่มีคาบว่างคั่น</div></div>
          <div className="rounded-2xl bg-sage-50 p-3"><div className="text-xl font-extrabold">{q.gap_analysis.teacher_gaps}</div><div className="text-[11px] text-ink-500">คาบว่างคั่นของครู</div></div>
        </div>
      </Card>
      <Card delay={0.08}>
        <CardHeader icon={CheckCircle2} title="กฎบังคับ (ห้ามผิด)" subtitle={`${q.hard_checks.filter((h) => h.passed).length}/${q.hard_checks.length} ผ่าน`} />
        <ul className="space-y-1.5 text-sm">
          {q.hard_checks.map((h) => (
            <li key={h.id} className="flex items-center gap-2">
              {h.passed ? <CheckCircle2 size={15} className="shrink-0 text-sage-600" /> : <CircleX size={15} className="shrink-0 text-rose-600" />}
              <span className="min-w-0 flex-1 truncate text-ink-700" title={h.label}>{h.label}</span>
              {!h.passed && <span className="text-xs font-semibold text-rose-600">{h.violations}</span>}
            </li>
          ))}
        </ul>
      </Card>
      <Card className="lg:col-span-2" delay={0.1}>
        <CardHeader icon={Gauge} title="คะแนนคุณภาพ (ควรทำ)" subtitle={`Soft score ${q.soft_score ?? "-"} (ถ่วงน้ำหนัก)`} />
        <HBars max={100} rows={q.soft_scores.map((s) => ({ label: <span>{s.label} <span className="text-[10px] text-ink-300">{s.id} · w{s.weight}</span></span>, value: s.score }))}
          tone={(v) => (v >= 80 ? "sage" : v >= 60 ? "amber" : "rose")} />
      </Card>
    </div>
  );
}

function Groups({ d }: { d: AnalyticsData }) {
  const g = d.group!;
  const [sel, setSel] = useState(g.groups[0]?.id ?? "");
  const cur = g.groups.find((x) => x.id === sel);
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <StatCard icon={GraduationCap} label="กลุ่มเรียน" value={g.summary.groups} />
        <StatCard icon={Gauge} label="เฉลี่ยคาบ/สัปดาห์" value={g.summary.avg_periods_week} />
        <StatCard icon={Gauge} label="คาบเรียนต่อเนื่อง" value={`${g.summary.compactness}%`} />
        <StatCard icon={Gauge} label="คาบว่างคั่นรวม" value={g.summary.total_gaps} sub={`${g.summary.groups_with_gaps} กลุ่มมีช่องว่าง`} tone={g.summary.total_gaps ? "amber" : "sage"} />
      </div>
      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader icon={GraduationCap} title="ชั่วโมงเรียน/สัปดาห์ และความต่อเนื่องของคาบ" />
          <div className="overflow-x-auto scrollbar-thin">
            <table className="w-full min-w-[560px] text-sm">
              <thead className="text-left text-xs text-ink-400"><tr><th className="py-2">กลุ่ม</th><th>คาบ</th><th>ชั่วโมง</th><th>วันหนักสุด</th><th>คาบว่างคั่น</th><th>ว่างทั้งสัปดาห์</th><th>Compactness</th></tr></thead>
              <tbody>
                {g.groups.map((r) => (
                  <tr key={r.id} onClick={() => setSel(r.id)} className={cn("cursor-pointer border-t border-sage-50", sel === r.id ? "bg-sage-50" : "hover:bg-white/70")}>
                    <td className="py-2 font-semibold">{r.name}</td><td className="tabular-nums">{r.periods_week}</td><td className="tabular-nums">{r.hours_week}</td>
                    <td>{r.heaviest_day ? `${DAY_TH[r.heaviest_day]} (${r.heaviest_day_periods})` : "-"}</td>
                    <td className={cn("tabular-nums", r.gaps > 0 && "font-semibold text-amber-600")}>{r.gaps}</td><td className="tabular-nums">{r.free_slots}</td>
                    <td><div className="flex items-center gap-2"><div className="h-1.5 w-16 rounded-full bg-sage-100"><div className="h-full rounded-full bg-sage-500" style={{ width: `${r.compactness}%` }} /></div><span className="text-xs tabular-nums">{r.compactness}%</span></div></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
        <Card delay={0.05}>
          <CardHeader icon={GraduationCap} title={`คาบเรียนต่อวัน${cur ? ` · ${cur.name}` : ""}`} subtitle="คลิกแถวในตารางเพื่อเปลี่ยนกลุ่ม" />
          {cur && <>
            <Columns data={g.days.map((day) => ({ label: DAY_TH[day], value: cur.per_day[day] ?? 0 }))} />
            <div className="mt-3 space-y-1 text-xs text-ink-500">
              {cur.gap_detail.length ? cur.gap_detail.map((x) => <div key={x.day}>ช่วงว่าง {DAY_TH[x.day]}: คาบ {x.free_periods.join(", ")}</div>) : <div>ไม่มีคาบว่างคั่นระหว่างวัน</div>}
            </div>
          </>}
        </Card>
      </div>
    </div>
  );
}

function Teachers({ d }: { d: AnalyticsData }) {
  const t = d.teacher!;
  const rows = [...t.teachers].sort((a, b) => b.periods_week - a.periods_week);
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <StatCard icon={Users} label="ครูที่มีคาบสอน" value={`${t.summary.teaching}/${t.summary.teachers}`} />
        <StatCard icon={Gauge} label="เฉลี่ยคาบ/สัปดาห์" value={t.summary.mean} sub={`SD ${t.summary.stdev} · ${t.summary.min}–${t.summary.max}`} />
        <StatCard icon={Gauge} label="Workload Balance" value={t.summary.workload_balance} sub={`รายวัน ${t.summary.daily_balance}`} />
        <StatCard icon={Gauge} label="เกินภาระสูงสุด" value={t.summary.over_max} sub={`สอนติดกันสูงสุด ${t.summary.max_consecutive} คาบ`} tone={t.summary.over_max ? "rose" : "sage"} />
      </div>
      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader icon={Users} title="ชั่วโมงสอนต่อสัปดาห์ (เทียบภาระสูงสุด)" />
          <HBars unit=" คาบ" rows={rows.map((r) => ({ label: r.name, value: r.periods_week, marker: r.max_periods_week, hint: `${r.hours_week} ชม.` }))}
            tone={(v, r) => (r.marker && v > r.marker ? "rose" : r.marker && v / r.marker > 0.9 ? "amber" : "sage")} limit={20} />
        </Card>
        <Card delay={0.05}>
          <CardHeader icon={Gauge} title="Teaching Load Distribution" />
          <Columns data={t.distribution.map((x) => ({ label: x.range, value: x.teachers }))} />
          <p className="mt-1 text-center text-[11px] text-ink-400">จำนวนครู แยกตามช่วงคาบสอน/สัปดาห์</p>
        </Card>
      </div>
      <Card delay={0.08}>
        <CardHeader icon={Users} title="รายละเอียดรายครู" subtitle="คาบต่อวัน · สอนติดกันสูงสุด · คาบว่างคั่น · คาบว่าง" />
        <div className="overflow-x-auto scrollbar-thin">
          <table className="w-full min-w-[720px] text-sm">
            <thead className="text-left text-xs text-ink-400"><tr><th className="py-2">ครู</th>{t.days.map((x) => <th key={x} className="text-center">{DAY_TH[x]}</th>)}<th className="text-center">รวม</th><th className="text-center">ติดกันสูงสุด</th><th className="text-center">ว่างคั่น</th><th className="text-center">คาบว่าง</th><th className="text-center">Balance</th></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className="border-t border-sage-50">
                  <td className="py-2"><div className="font-semibold">{r.name}</div><div className="text-[11px] text-ink-400">{r.department}</div></td>
                  {t.days.map((x) => <td key={x} className="text-center tabular-nums"><span className={cn("inline-block min-w-6 rounded-lg px-1", (r.per_day[x] ?? 0) >= 5 ? "bg-amber-50 font-semibold text-amber-700" : "")}>{r.per_day[x] ?? 0}</span></td>)}
                  <td className="text-center font-semibold tabular-nums">{r.periods_week}</td>
                  <td className={cn("text-center tabular-nums", r.max_consecutive >= 4 && "font-semibold text-amber-600")}>{r.max_consecutive}</td>
                  <td className="text-center tabular-nums">{r.gaps}</td><td className="text-center tabular-nums">{r.free_periods}</td>
                  <td className="text-center tabular-nums">{r.balance ?? "-"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

function Rooms({ d }: { d: AnalyticsData }) {
  const r = d.room!;
  const maxHeat = Math.max(1, ...Object.values(r.heatmap).flatMap((x) => Object.values(x)));
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <StatCard icon={DoorOpen} label="ห้องทั้งหมด" value={r.summary.rooms} sub={`ไม่ถูกใช้ ${r.unused.length} ห้อง`} />
        <StatCard icon={Gauge} label="Room Utilization" value={`${r.summary.utilization}%`} />
        <StatCard icon={DoorOpen} label="ใช้มากที่สุด" value={r.most_used[0]?.name ?? "-"} sub={r.most_used[0] ? `${r.most_used[0].uses} ครั้ง (${r.most_used[0].utilization}%)` : undefined} />
        <StatCard icon={DoorOpen} label="ใช้น้อยที่สุด" value={r.least_used[0]?.name ?? "-"} sub={r.least_used[0] ? `${r.least_used[0].uses} ครั้ง` : undefined} tone="amber" />
      </div>
      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader icon={DoorOpen} title="การใช้ห้องแยกตามวันและคาบ" subtitle={r.summary.peak ? `ช่วงที่ใช้มากที่สุด: ${DAY_TH[r.summary.peak[0]]} คาบ ${r.summary.peak[1]} (${r.summary.peak[2]} ห้อง)` : undefined} />
          <Heatmap rows={r.days} cols={r.periods.map(String)} max={maxHeat} rowLabel={(x) => DAY_TH[x] ?? x} colLabel={(c) => `คาบ ${c}`}
            value={(row, col) => r.heatmap[row]?.[col] ?? null} title={(row, col, v) => `${DAY_TH[row]} คาบ ${col}: ใช้ ${v ?? 0} ห้องจาก ${r.room_count}`} />
        </Card>
        <Card delay={0.05}>
          <CardHeader icon={DoorOpen} title="ตามประเภทห้อง" />
          <Donut size={130} segments={r.by_type.map((t, i) => ({ label: `${ROOM_TYPE_TH[t.type] ?? t.type} (${t.utilization}%)`, value: t.uses, color: PALETTE[i % PALETTE.length] }))}
            center={<div className="text-lg font-extrabold">{r.summary.utilization}%</div>} />
        </Card>
      </div>
      <Card delay={0.08}>
        <CardHeader icon={DoorOpen} title="จำนวนครั้งที่ใช้แต่ละห้อง" />
        <div className="grid gap-x-8 md:grid-cols-2">
          <HBars rows={[...r.rooms].sort((a, b) => b.uses - a.uses).map((x) => ({ label: `${x.name} · ${ROOM_TYPE_TH[x.room_type] ?? x.room_type}`, value: x.uses, hint: `${x.utilization}%` }))}
            max={r.capacity_per_room} unit=" ครั้ง" />
        </div>
      </Card>
    </div>
  );
}
