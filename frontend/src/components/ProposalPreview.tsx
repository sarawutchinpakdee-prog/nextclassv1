import { ArrowRight, CheckCircle2, ShieldAlert, XCircle } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { cn, DAY_TH } from "../lib/meta";
import type { Grid, Preview, ProposalEntries } from "../lib/types";
import { Bar, Spinner } from "./ui";

function Delta({ v }: { v: number | null | undefined }) {
  if (v === null || v === undefined) return <span className="text-ink-300">–</span>;
  return <span className={cn("tabular-nums font-semibold", v > 0 ? "text-sage-700" : v < 0 ? "text-rose-600" : "text-ink-400")}>{v > 0 ? "+" : ""}{v}</span>;
}

const DAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"];

function MiniGrid({ grid, other, title }: { grid: Grid; other: Grid; title: string }) {
  const keys = Object.keys({ ...grid, ...other });
  const days = DAYS.filter((d) => keys.some((k) => k.startsWith(d + "-")));
  const periods = [...new Set(keys.map((k) => Number(k.split("-")[1])))].sort((a, b) => a - b);
  return (
    <div className="min-w-0">
      <div className="label mb-1">{title}</div>
      <div className="overflow-x-auto scrollbar-thin rounded-2xl border border-sage-100 bg-white/70">
        <table className="w-full border-collapse text-[10px]">
          <thead>
            <tr><th className="p-1 text-ink-400">คาบ</th>{days.map((d) => <th key={d} className="p-1 text-ink-500">{DAY_TH[d]}</th>)}</tr>
          </thead>
          <tbody>
            {periods.map((p) => (
              <tr key={p}>
                <td className="p-1 text-center font-semibold text-ink-400">{p}</td>
                {days.map((d) => {
                  const c = grid[`${d}-${p}`];
                  const o = other[`${d}-${p}`];
                  const changed = (c?.subject_id ?? "") !== (o?.subject_id ?? "") || (c?.room_id ?? "") !== (o?.room_id ?? "") || (c?.teacher_id ?? "") !== (o?.teacher_id ?? "");
                  return (
                    <td key={d} className={cn("border border-sage-50 p-1 text-center leading-tight", changed && "bg-amber-50")}>
                      {c ? (<><div className="font-bold text-ink-700 [overflow-wrap:anywhere]">{c.subject_id}</div><div className="text-ink-400">{c.room_id}</div></>) : <span className="text-ink-200">·</span>}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export default function ProposalPreview({ proposalId, preview }: { proposalId: number; preview: Preview }) {
  const groups = preview.diff.summary.groups_affected.length ? preview.diff.summary.groups_affected : [...new Set(preview.diff.changes.map((c) => c.class_id))];
  const [group, setGroup] = useState<string>(groups[0] ?? "");
  const [entries, setEntries] = useState<ProposalEntries | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (!group) return;
    let live = true;
    setEntries(null);
    api.proposalEntries(proposalId, group).then((e) => live && setEntries(e)).catch((e) => live && setErr(String(e.message ?? e)));
    return () => { live = false; };
  }, [proposalId, group]);

  const a = preview.after;
  const failing = preview.hard_constraint_status.filter((h) => !h.passed);
  const s = preview.diff.summary;
  const softSorted = [...preview.soft_scores].filter((r) => r.weight > 0).sort((x, y) => Math.abs(y.delta ?? 0) - Math.abs(x.delta ?? 0)).slice(0, 6);

  return (
    <div className="mt-3 space-y-3 text-xs">
      <div className="grid gap-2 sm:grid-cols-3">
        <div className="rounded-2xl bg-white/70 p-3">
          <div className="label">Solver</div>
          <div className="mt-1 text-sm font-bold text-ink-900">{a.solver_status}</div>
          <div className="text-ink-500">ใช้เวลา {a.runtime_seconds}s</div>
        </div>
        <div className={cn("rounded-2xl p-3", failing.length ? "bg-rose-50" : "bg-sage-50")}>
          <div className="label">Hard Constraints (Independent Validator)</div>
          <div className={cn("mt-1 flex items-center gap-1 text-sm font-bold", failing.length ? "text-rose-700" : "text-sage-800")}>
            {failing.length ? <XCircle size={15} /> : <CheckCircle2 size={15} />}
            ผ่าน {preview.hard_constraint_status.length - failing.length}/{preview.hard_constraint_status.length}
          </div>
          <div className="text-ink-500">รวมเงื่อนไข Dynamic {preview.hard_constraint_status.filter((h) => h.dynamic).length} ข้อ</div>
        </div>
        <div className="rounded-2xl bg-white/70 p-3">
          <div className="label">คะแนน Soft (ก่อน → หลัง)</div>
          <div className="mt-1 flex items-center gap-2 text-sm font-bold text-ink-900">
            {preview.before ? preview.before.soft_score : "–"} <ArrowRight size={13} className="text-ink-300" /> {a.total_score}
            <Delta v={preview.score_delta} />
          </div>
          {preview.before && !preview.before.hard_passed_under_new_constraints && (
            <div className="mt-0.5 flex items-center gap-1 text-amber-700"><ShieldAlert size={12} /> ตารางเดิมไม่ผ่านเงื่อนไขใหม่ ({preview.before.hard_violations} จุด)</div>
          )}
        </div>
      </div>

      <div className="rounded-2xl bg-white/70 p-3">
        <div className="label mb-2">สิ่งที่เปลี่ยน</div>
        <div className="flex flex-wrap gap-2 text-[11px]">
          <span className="chip bg-amber-50 text-amber-700">เปลี่ยน {s.changed} คาบ</span>
          <span className="chip bg-sky-50 text-sky-700">ย้ายวัน/คาบ {s.moved_slot}</span>
          <span className="chip bg-sky-50 text-sky-700">เปลี่ยนห้อง {s.room_changed}</span>
          <span className="chip bg-sky-50 text-sky-700">เปลี่ยนครู {s.teacher_changed}</span>
          <span className="chip bg-sage-100 text-sage-800">คงเดิม {s.unchanged}</span>
        </div>
        {s.teachers_affected.length > 0 && <p className="mt-2 text-ink-500">ครูที่เกี่ยวข้อง: {s.teachers_affected.join(", ")}</p>}
        <div className="mt-2 max-h-44 space-y-1 overflow-y-auto scrollbar-thin pr-1">
          {preview.diff.changes.slice(0, 40).map((c, i) => (
            <div key={i} className="flex flex-wrap items-center gap-1 rounded-xl bg-white px-2 py-1">
              <b>{c.class_id}/{c.subject_id}</b>
              <span>{c.from ? `${DAY_TH[c.from.day]} คาบ ${c.from.period} · ${c.from.room_id} · ${c.from.teacher_id}` : "–"}</span>
              <ArrowRight size={11} className="text-ink-300" />
              <span>{c.to ? `${DAY_TH[c.to.day]} คาบ ${c.to.period} · ${c.to.room_id} · ${c.to.teacher_id}` : "–"}</span>
            </div>
          ))}
          {preview.diff.changes.length === 0 && <div className="text-ink-400">ไม่มีคาบที่เปลี่ยน</div>}
          {preview.diff.changes.length > 40 && <div className="text-ink-400">… และอีก {preview.diff.changes.length - 40} รายการ</div>}
        </div>
      </div>

      {softSorted.length > 0 && (
        <div className="rounded-2xl bg-white/70 p-3">
          <div className="label mb-2">คะแนน Soft Constraint (ก่อน / หลัง)</div>
          <div className="space-y-1.5">
            {softSorted.map((r) => (
              <div key={r.constraint_id} className="grid grid-cols-[3.2rem_1fr_auto] items-center gap-2">
                <b className="text-ink-700">{r.constraint_id.replace("DC:", "")}</b>
                <Bar value={r.after} max={100} tone={r.after >= 80 ? "sage" : r.after >= 60 ? "amber" : "rose"} />
                <span className="tabular-nums text-ink-500">{r.before ?? "–"} → {r.after} <Delta v={r.delta} /></span>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="rounded-2xl bg-white/70 p-3">
        <div className="mb-2 flex items-center justify-between gap-2">
          <div className="label">ตารางก่อน / หลัง</div>
          <select value={group} onChange={(e) => setGroup(e.target.value)} className="rounded-xl border border-sage-100 bg-white px-2 py-1 text-xs" aria-label="เลือกกลุ่มเรียน">
            {groups.map((g) => <option key={g}>{g}</option>)}
          </select>
        </div>
        {err ? <div className="text-rose-600">{err}</div> : !entries ? <Spinner /> : (
          <div className="grid gap-3 md:grid-cols-2">
            <MiniGrid title="ก่อน (ตารางปัจจุบัน)" grid={entries.before[group] ?? {}} other={entries.after[group] ?? {}} />
            <MiniGrid title="หลัง (ข้อเสนอ)" grid={entries.after[group] ?? {}} other={entries.before[group] ?? {}} />
          </div>
        )}
        <p className="mt-2 text-[11px] text-ink-400">ช่องสีเหลือง = มีการเปลี่ยนแปลง</p>
      </div>
    </div>
  );
}
