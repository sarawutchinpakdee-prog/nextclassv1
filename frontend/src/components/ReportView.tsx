import { AnimatePresence, motion } from "framer-motion";
import { CheckCircle2, Filter, Lightbulb, XCircle } from "lucide-react";
import { useMemo, useState } from "react";
import { DATASET_META, cn } from "../lib/meta";
import type { Severity, ValidationReport } from "../lib/types";
import { Card, CardHeader, SEVERITY_STYLE, ScoreRing, SeverityChip } from "./ui";

const FILTERS: (Severity | "all")[] = ["all", "error", "warning", "info"];

export default function ReportView({ report, title = "ผลการตรวจสอบข้อมูล" }: { report: ValidationReport; title?: string }) {
  const [sev, setSev] = useState<Severity | "all">(report.summary.errors ? "error" : "all");
  const [ds, setDs] = useState<string>("all");
  const issues = useMemo(
    () => report.issues.filter((i) => (sev === "all" || i.severity === sev) && (ds === "all" || i.dataset === ds)),
    [report, sev, ds],
  );

  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <Card className="lg:col-span-1">
        <CardHeader title={title} subtitle={`${report.summary.rows.toLocaleString()} แถว · ${report.summary.datasets} ชุดข้อมูล`} />
        <div className="flex items-center gap-5">
          <ScoreRing value={report.quality_score} label="คุณภาพข้อมูล" />
          <div className="space-y-2 text-sm">
            <div className={cn("flex items-center gap-2 font-bold", report.ok ? "text-sage-700" : "text-rose-600")}>
              {report.ok ? <CheckCircle2 size={18} /> : <XCircle size={18} />}
              {report.ok ? "พร้อมนำเข้า" : "ต้องแก้ไขก่อนนำเข้า"}
            </div>
            <div className="flex flex-wrap gap-1.5">
              <SeverityChip severity="error" count={report.summary.errors} />
              <SeverityChip severity="warning" count={report.summary.warnings} />
              <SeverityChip severity="info" count={report.summary.infos} />
            </div>
          </div>
        </div>
        <div className="mt-5 space-y-1.5">
          {report.datasets.map((d) => {
            const meta = DATASET_META[d.key];
            const Icon = meta?.icon;
            return (
              <button key={d.key} onClick={() => setDs(ds === d.key ? "all" : d.key)}
                className={cn("flex w-full items-center gap-3 rounded-2xl px-3 py-2 text-left text-sm transition",
                  ds === d.key ? "bg-sage-100" : "hover:bg-white/80")}>
                {Icon && <Icon size={16} className="text-sage-600" />}
                <span className="flex-1 truncate font-semibold text-ink-700">{d.title_th}</span>
                <span className="text-[10px] font-semibold uppercase text-ink-300">{d.source === "upload" ? "ไฟล์ใหม่" : "เดิม"}</span>
                <span className="tabular-nums text-xs text-ink-500">{d.valid_rows}/{d.total_rows}</span>
                {d.errors > 0 ? <span className="h-2 w-2 rounded-full bg-rose-500" /> : d.warnings > 0 ? <span className="h-2 w-2 rounded-full bg-amber-500" /> : <span className="h-2 w-2 rounded-full bg-sage-500" />}
              </button>
            );
          })}
        </div>
      </Card>

      <Card className="lg:col-span-2" delay={0.05}>
        <CardHeader icon={Filter} title="รายการที่พบ" subtitle={`${issues.length} รายการ${report.truncated ? " (แสดงบางส่วน)" : ""}`}
          action={
            <div className="flex flex-wrap gap-1 rounded-2xl bg-sage-50 p-1">
              {FILTERS.map((f) => (
                <button key={f} onClick={() => setSev(f)}
                  className={cn("rounded-xl px-2.5 py-1 text-xs font-semibold transition", sev === f ? "bg-white text-ink-900 shadow-sm" : "text-ink-500")}>
                  {f === "all" ? "ทั้งหมด" : SEVERITY_STYLE[f].label}
                </button>
              ))}
            </div>
          } />
        <div className="scrollbar-thin max-h-[560px] space-y-2 overflow-y-auto pr-1">
          <AnimatePresence initial={false}>
            {issues.length === 0 && (
              <div className="grid place-items-center gap-2 py-16 text-sm text-ink-400">
                <CheckCircle2 size={32} className="text-sage-400" /> ไม่มีรายการในตัวกรองนี้
              </div>
            )}
            {issues.map((i, idx) => {
              const s = SEVERITY_STYLE[i.severity];
              const Icon = s.icon;
              return (
                <motion.div key={`${i.code}-${i.dataset}-${i.row}-${idx}`} layout initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }}
                  className={cn("rounded-2xl border bg-white/80 p-3.5", s.ring)}>
                  <div className="flex items-start gap-3">
                    <Icon size={18} className={cn("mt-0.5 shrink-0", s.text)} />
                    <div className="min-w-0 flex-1">
                      <div className="text-sm font-semibold text-ink-900">{i.message}</div>
                      <div className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-xs text-ink-500">
                        <span className="font-semibold text-ink-700">{DATASET_META[i.dataset]?.label ?? i.dataset}</span>
                        {i.row != null && <span>บรรทัด {i.row}</span>}
                        {i.column && <span>คอลัมน์ <code className="rounded bg-sage-50 px-1">{i.column}</code></span>}
                        {i.value != null && i.value !== "" && <span>ค่า “{i.value}”</span>}
                        <span className="text-ink-300">{i.code}</span>
                      </div>
                      {i.suggestion && (
                        <div className="mt-2 flex items-start gap-1.5 rounded-xl bg-sage-50 px-2.5 py-1.5 text-xs text-sage-800">
                          <Lightbulb size={13} className="mt-0.5 shrink-0" /> {i.suggestion}
                        </div>
                      )}
                    </div>
                  </div>
                </motion.div>
              );
            })}
          </AnimatePresence>
        </div>
      </Card>
    </div>
  );
}
