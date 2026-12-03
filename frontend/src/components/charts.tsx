import { motion } from "framer-motion";
import type { ReactNode } from "react";
import { cn } from "../lib/meta";

// Lightweight SVG/CSS charts (no chart library). Colours follow the theme: royal blue accent, logo teal, then contrasts.
export const PALETTE = ["#4169e1", "#1f9e9e", "#b98a2e", "#ff5722", "#a77fb5", "#c2414b", "#c4d3f6"];

export function HBars({ rows, max, unit = "", tone, limit, empty = "ไม่มีข้อมูล" }: {
  rows: { label: ReactNode; value: number; hint?: ReactNode; marker?: number }[]; max?: number; unit?: string;
  tone?: (v: number, row: { marker?: number }) => "sage" | "amber" | "rose"; limit?: number; empty?: string;
}) {
  const shown = limit ? rows.slice(0, limit) : rows;
  const m = max ?? Math.max(1, ...shown.map((r) => Math.max(r.value, r.marker ?? 0)));
  if (!shown.length) return <p className="py-6 text-center text-sm text-ink-400">{empty}</p>;
  return (
    <div className="space-y-2.5">
      {shown.map((r, i) => {
        const t = tone ? tone(r.value, r) : "sage";
        const bg = t === "rose" ? "bg-rose-500" : t === "amber" ? "bg-amber-500" : "bg-sage-500";
        return (
          <div key={i} className="text-sm">
            <div className="mb-1 flex items-baseline justify-between gap-3">
              <span className="min-w-0 truncate text-ink-700">{r.label}</span>
              <span className="shrink-0 tabular-nums text-xs font-semibold text-ink-500">{r.value}{unit}{r.hint && <span className="ml-1 font-normal text-ink-400">{r.hint}</span>}</span>
            </div>
            <div className="relative h-2 overflow-hidden rounded-full bg-sage-100">
              <motion.div className={cn("h-full rounded-full", bg)} initial={{ width: 0 }} animate={{ width: `${Math.min(100, (r.value / m) * 100)}%` }}
                transition={{ duration: 0.7, delay: Math.min(i * 0.03, 0.4), ease: [0.22, 1, 0.36, 1] }} />
              {r.marker != null && <span className="absolute top-0 h-full w-0.5 bg-ink-700/50" style={{ left: `${Math.min(100, (r.marker / m) * 100)}%` }} title={`สูงสุด ${r.marker}`} />}
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function Donut({ segments, size = 150, stroke = 18, center }: {
  segments: { label: string; value: number; color?: string }[]; size?: number; stroke?: number; center?: ReactNode;
}) {
  const total = segments.reduce((a, s) => a + s.value, 0);
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  let acc = 0;
  return (
    <div className="flex flex-col items-center gap-4">
      <div className="relative shrink-0" style={{ width: size, height: size }}>
        <svg width={size} height={size} className="-rotate-90" role="img" aria-label={segments.map((s) => `${s.label} ${s.value}`).join(", ")}>
          <circle cx={size / 2} cy={size / 2} r={r} className="stroke-sage-100" strokeWidth={stroke} fill="none" />
          {total > 0 && segments.map((s, i) => {
            const len = (s.value / total) * c;
            const off = acc;
            acc += len;
            return (
              <motion.circle key={i} cx={size / 2} cy={size / 2} r={r} fill="none" stroke={s.color ?? PALETTE[i % PALETTE.length]} strokeWidth={stroke}
                strokeDasharray={`${Math.max(0, len - 2)} ${c}`} initial={{ strokeDashoffset: c }} animate={{ strokeDashoffset: -off }}
                transition={{ duration: 0.9, delay: i * 0.08, ease: [0.22, 1, 0.36, 1] }} />
            );
          })}
        </svg>
        <div className="absolute inset-0 grid place-items-center text-center">{center}</div>
      </div>
      <ul className="w-full space-y-1.5 text-sm">
        {segments.map((s, i) => (
          <li key={i} className="flex items-center gap-2">
            <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: s.color ?? PALETTE[i % PALETTE.length] }} />
            <span className="flex-1 truncate text-ink-700">{s.label}</span>
            <span className="tabular-nums font-semibold text-ink-900">{s.value}</span>
            <span className="w-12 text-right text-xs tabular-nums text-ink-400">{total ? Math.round((s.value / total) * 100) : 0}%</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function Columns({ data, height = 140, unit = "" }: { data: { label: string; value: number; sub?: string }[]; height?: number; unit?: string }) {
  const m = Math.max(1, ...data.map((d) => d.value));
  return (
    <div className="flex items-end gap-2" style={{ height: height + 36 }}>
      {data.map((d, i) => (
        <div key={i} className="flex min-w-0 flex-1 flex-col items-center justify-end gap-1">
          <span className="text-[11px] font-semibold tabular-nums text-ink-500">{d.value}{unit}</span>
          <motion.div className="w-full max-w-[44px] rounded-t-xl bg-gradient-to-t from-sage-600 to-sage-400" initial={{ height: 0 }}
            animate={{ height: (d.value / m) * height }} transition={{ duration: 0.7, delay: i * 0.05, ease: [0.22, 1, 0.36, 1] }} />
          <span className="w-full truncate text-center text-[11px] font-semibold text-ink-500">{d.label}</span>
        </div>
      ))}
    </div>
  );
}

export function Heatmap({ rows, cols, value, max, rowLabel, colLabel, title }: {
  rows: string[]; cols: string[]; value: (r: string, c: string) => number | null; max: number;
  rowLabel: (r: string) => string; colLabel: (c: string) => string; title?: (r: string, c: string, v: number | null) => string;
}) {
  return (
    <div className="overflow-x-auto scrollbar-thin">
      <table className="w-full min-w-[420px] border-separate border-spacing-1 text-xs">
        <thead>
          <tr><th />{cols.map((c) => <th key={c} className="px-1 font-semibold text-ink-400">{colLabel(c)}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r}>
              <th className="pr-2 text-left font-semibold text-ink-500">{rowLabel(r)}</th>
              {cols.map((c) => {
                const v = value(r, c);
                const a = v == null ? 0 : max ? v / max : 0;
                return (
                  <td key={c} title={title?.(r, c, v)} className="h-9 rounded-lg text-center font-semibold tabular-nums"
                    style={{ background: v == null ? "rgb(var(--c-ink-50))" : `rgba(65,105,225,${0.08 + a * 0.82})`, color: a > 0.55 ? "#fff" : "rgb(var(--c-ink-700))" }}>
                    {v == null ? "–" : v}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Meter({ value, label, suffix = "%", good = 80, ok = 60 }: { value: number | null | undefined; label: string; suffix?: string; good?: number; ok?: number }) {
  const v = value ?? 0;
  const tone = v >= good ? "text-sage-700" : v >= ok ? "text-amber-600" : "text-rose-600";
  const bar = v >= good ? "bg-sage-500" : v >= ok ? "bg-amber-500" : "bg-rose-500";
  return (
    <div className="rounded-2xl border border-sage-100 bg-white/60 p-3">
      <div className="truncate text-xs font-semibold text-ink-500" title={label}>{label}</div>
      <div className={cn("mt-1 text-xl font-extrabold tabular-nums", tone)}>{value == null ? "–" : `${v}${suffix}`}</div>
      <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-sage-100">
        <motion.div className={cn("h-full rounded-full", bar)} initial={{ width: 0 }} animate={{ width: `${Math.min(100, v)}%` }} transition={{ duration: 0.8 }} />
      </div>
    </div>
  );
}
