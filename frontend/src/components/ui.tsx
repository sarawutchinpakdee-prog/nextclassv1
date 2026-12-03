import { motion, type HTMLMotionProps } from "framer-motion";
import { AlertCircle, CheckCircle2, Info, Loader2, TriangleAlert, type LucideIcon } from "lucide-react";
import { useEffect, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { cn } from "../lib/meta";
import type { Severity } from "../lib/types";

export function Card({ className, children, delay = 0, ...rest }: HTMLMotionProps<"div"> & { delay?: number }) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.4, delay, ease: [0.22, 1, 0.36, 1] }}
      className={cn("glass p-5 sm:p-6", className)}
      {...rest}
    >
      {children}
    </motion.div>
  );
}

export function CardHeader({ icon: Icon, title, subtitle, action }: { icon?: LucideIcon; title: string; subtitle?: string; action?: ReactNode }) {
  return (
    <div className="mb-4 flex items-start justify-between gap-3">
      <div className="flex min-w-0 items-center gap-3">
        {Icon && (
          <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-sage-100 text-sage-700">
            <Icon size={18} />
          </span>
        )}
        <div className="min-w-0">
          <h3 className="text-[15px] font-bold leading-tight text-ink-900 [overflow-wrap:anywhere]">{title}</h3>
          {subtitle && <p className="mt-0.5 text-xs text-ink-500">{subtitle}</p>}
        </div>
      </div>
      {action}
    </div>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between" data-page-header>
      <motion.div initial={{ opacity: 0, x: -8 }} animate={{ opacity: 1, x: 0 }}>
        <h1 className="text-2xl font-extrabold tracking-tight text-ink-900 sm:text-3xl">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-ink-500">{subtitle}</p>}
      </motion.div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

export function ScoreRing({ value, size = 132, stroke = 12, label }: { value: number; size?: number; stroke?: number; label?: string }) {
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const color = value >= 90 ? "#4169e1" : value >= 70 ? "#b98a2e" : "#c2414b";
  return (
    <div className="relative" style={{ width: size, height: size }}>
      <svg width={size} height={size} className="-rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} className="stroke-sage-100" strokeWidth={stroke} fill="none" />
        <motion.circle
          cx={size / 2} cy={size / 2} r={r} stroke={color} strokeWidth={stroke} fill="none" strokeLinecap="round"
          strokeDasharray={c} initial={{ strokeDashoffset: c }} animate={{ strokeDashoffset: c * (1 - value / 100) }}
          transition={{ duration: 1.1, ease: [0.22, 1, 0.36, 1] }}
        />
      </svg>
      <div className="absolute inset-0 grid place-items-center text-center">
        <div>
          <div className="text-3xl font-extrabold tabular-nums" style={{ color }}>{value}</div>
          {label && <div className="text-[11px] font-semibold text-ink-400">{label}</div>}
        </div>
      </div>
    </div>
  );
}

export function Bar({ value, max, tone = "sage", className }: { value: number; max: number; tone?: "sage" | "amber" | "rose"; className?: string }) {
  const pct = max > 0 ? Math.min(100, (value / max) * 100) : 0;
  const bg = tone === "rose" ? "bg-rose-500" : tone === "amber" ? "bg-amber-500" : "bg-sage-500";
  return (
    <div className={cn("h-2 w-full overflow-hidden rounded-full bg-sage-100", className)}>
      <motion.div className={cn("h-full rounded-full", bg)} initial={{ width: 0 }} animate={{ width: `${pct}%` }}
        transition={{ duration: 0.8, ease: [0.22, 1, 0.36, 1] }} />
    </div>
  );
}

export const SEVERITY_STYLE: Record<Severity, { icon: LucideIcon; chip: string; text: string; label: string; ring: string }> = {
  error: { icon: AlertCircle, chip: "bg-rose-50 text-rose-700", text: "text-rose-600", label: "ข้อผิดพลาด", ring: "border-rose-100" },
  warning: { icon: TriangleAlert, chip: "bg-amber-50 text-amber-700", text: "text-amber-600", label: "คำเตือน", ring: "border-amber-100" },
  info: { icon: Info, chip: "bg-sky-50 text-sky-700", text: "text-sky-600", label: "ข้อมูล/แก้อัตโนมัติ", ring: "border-sky-100" },
};

export function SeverityChip({ severity, count }: { severity: Severity; count?: number }) {
  const s = SEVERITY_STYLE[severity];
  const Icon = s.icon;
  return (
    <span className={cn("chip", s.chip)}>
      <Icon size={12} /> {count !== undefined ? count : s.label}
    </span>
  );
}

export function Spinner({ label }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-2 py-10 text-sm text-ink-500">
      <Loader2 className="animate-spin" size={18} /> {label ?? "กำลังโหลด..."}
    </div>
  );
}

export function ErrorBox({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="glass flex flex-col items-start gap-3 border-rose-100 p-5 text-sm text-rose-700 sm:flex-row sm:items-center sm:justify-between">
      <div className="flex items-center gap-2"><AlertCircle size={18} /> {message}</div>
      {onRetry && <button className="btn-ghost" onClick={onRetry}>ลองใหม่</button>}
    </div>
  );
}

export function Toast({ kind, message, onClose }: { kind: "success" | "error"; message: string; onClose: () => void }) {
  const Icon = kind === "success" ? CheckCircle2 : AlertCircle;
  // Keep the latest onClose without restarting the auto-close timer on every parent render.
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const t = setTimeout(() => close.current(), kind === "success" ? 4000 : 7000);
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") close.current(); };
    window.addEventListener("keydown", esc);
    return () => { clearTimeout(t); window.removeEventListener("keydown", esc); };
  }, [kind, message]);
  // Portal to <body> so a transformed ancestor (animated Card) can't pull it off-centre.
  return createPortal(
    <motion.div
      className="fixed inset-0 z-[60] flex items-center justify-center bg-ink-900/20 p-4 backdrop-blur-[2px] print:hidden"
      initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose}
    >
      <motion.div
        initial={{ opacity: 0, y: 12, scale: 0.94 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, scale: 0.96 }}
        transition={{ duration: 0.2, ease: [0.22, 1, 0.36, 1] }}
        onClick={(e) => e.stopPropagation()}
        className={cn("glass-strong flex w-full max-w-sm flex-col items-center gap-3 px-6 py-6 text-center shadow-xl ring-1",
          kind === "success" ? "ring-sage-200" : "ring-rose-200")}
        role={kind === "success" ? "status" : "alert"} aria-live="assertive"
      >
        <span className={cn("grid h-12 w-12 place-items-center rounded-full",
          kind === "success" ? "bg-sage-100 text-sage-700" : "bg-rose-100 text-rose-600")}>
          <Icon size={26} />
        </span>
        <div className={cn("text-base font-semibold", kind === "success" ? "text-sage-800" : "text-rose-700")}>
          {kind === "success" ? "สำเร็จ" : "ไม่สำเร็จ"}
        </div>
        <p className="text-sm leading-relaxed text-ink-600">{message}</p>
        <button onClick={onClose} autoFocus
          className={cn("mt-1 rounded-xl px-6 py-2 text-sm font-semibold text-white transition",
            kind === "success" ? "bg-sage-600 hover:bg-sage-700" : "bg-rose-500 hover:bg-rose-600")}>ตกลง</button>
      </motion.div>
    </motion.div>,
    document.body,
  );
}
