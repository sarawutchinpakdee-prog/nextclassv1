import { AnimatePresence, motion } from "framer-motion";
import { CalendarX2, CloudOff, DatabaseZap, Lock, SearchX, TriangleAlert, X, type LucideIcon } from "lucide-react";
import { useEffect, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Link } from "react-router-dom";
import { ApiError } from "../lib/api";
import { cn } from "../lib/meta";

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-2xl bg-sage-100/70", className)} />;
}

export function PageSkeleton({ cards = 4 }: { cards?: number }) {
  return (
    <div aria-busy="true" aria-label="กำลังโหลด">
      <Skeleton className="mb-6 h-9 w-64" />
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        {Array.from({ length: cards }).map((_, i) => <Skeleton key={i} className="h-28" />)}
      </div>
      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Skeleton className="h-72 lg:col-span-2" />
        <Skeleton className="h-72" />
      </div>
    </div>
  );
}

export function EmptyState({ icon: Icon = SearchX, title, body, action, tone = "sage", className }: {
  icon?: LucideIcon; title: string; body?: ReactNode; action?: ReactNode; tone?: "sage" | "amber" | "rose"; className?: string;
}) {
  const t = tone === "rose" ? "bg-rose-50 text-rose-600" : tone === "amber" ? "bg-amber-50 text-amber-600" : "bg-sage-100 text-sage-700";
  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
      className={cn("glass flex flex-col items-center px-6 py-12 text-center", className)}>
      <span className={cn("grid h-14 w-14 place-items-center rounded-2xl", t)}><Icon size={26} /></span>
      <h3 className="mt-4 text-lg font-bold text-ink-900">{title}</h3>
      {body && <div className="mt-1 max-w-md text-sm text-ink-500">{body}</div>}
      {action && <div className="mt-5 flex flex-wrap justify-center gap-2">{action}</div>}
    </motion.div>
  );
}

/** Turns an API error into the right page state: offline, permission denied, no schedule, generic error. */
export function ApiErrorState({ error, onRetry, admin }: { error: unknown; onRetry?: () => void; admin?: boolean }) {
  const e = error instanceof ApiError ? error : null;
  const msg = error instanceof Error ? error.message : String(error);
  const retry = onRetry && <button className="btn-ghost" onClick={onRetry}>ลองใหม่</button>;
  if (e?.status === 0 || (typeof navigator !== "undefined" && !navigator.onLine))
    return <EmptyState icon={CloudOff} tone="amber" title="เชื่อมต่อเซิร์ฟเวอร์ไม่ได้" body="ตรวจสอบอินเทอร์เน็ต หรือว่าเปิด Backend (FastAPI พอร์ต 8000) แล้ว" action={retry} />;
  if (e?.status === 401 || e?.status === 403)
    return <EmptyState icon={Lock} tone="rose" title="ไม่มีสิทธิ์เข้าถึง" body={msg} action={retry} />;
  if (e?.code === "no_schedule")
    return <NoSchedule admin={admin} message={msg} />;
  return <EmptyState icon={TriangleAlert} tone="rose" title="เกิดข้อผิดพลาด" body={msg} action={retry} />;
}

export function NoSchedule({ admin, message }: { admin?: boolean; message?: string }) {
  return (
    <EmptyState icon={CalendarX2} title="ยังไม่มีตารางเรียน"
      body={message ?? "ยังไม่มีตารางที่ผ่านการตรวจสอบ"}
      action={admin ? <Link to="/history" className="btn-primary">ไปสร้างตารางเรียน</Link> : <span className="text-xs text-ink-400">รอผู้ดูแลระบบสร้างตาราง</span>} />
  );
}

export function NoDataset({ admin }: { admin?: boolean }) {
  return (
    <EmptyState icon={DatabaseZap} title="ยังไม่มีข้อมูล (Dataset)" body="นำเข้าไฟล์ CSV ทั้ง 7 ชุด หรือโหลดข้อมูลตัวอย่างก่อนจัดตาราง"
      action={admin ? <Link to="/import" className="btn-primary">นำเข้าข้อมูล</Link> : <span className="text-xs text-ink-400">รอผู้ดูแลระบบนำเข้าข้อมูล</span>} />
  );
}

export function OfflineBanner() {
  return (
    <div className="flex items-center gap-2 rounded-2xl border border-amber-100 bg-amber-50 px-4 py-2 text-xs font-semibold text-amber-700" role="status">
      <CloudOff size={14} /> ออฟไลน์อยู่ — ข้อมูลที่เห็นอาจไม่เป็นปัจจุบัน
    </div>
  );
}

// ----------------------------------------------------------------------------- overlays
export function Modal({ open, onClose, title, children, wide, footer }: {
  open: boolean; onClose: () => void; title: ReactNode; children: ReactNode; wide?: boolean; footer?: ReactNode;
}) {
  useEffect(() => {
    if (!open) return;
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [open, onClose]);
  // Rendered on <body>: inside an animated card (CSS transform) "position: fixed" would be relative to the card,
  // squeezing the dialog into it and letting the next card cover its buttons.
  return createPortal(
    <AnimatePresence>
      {open && (
        <motion.div className="fixed inset-0 z-50 flex items-end justify-center bg-ink-900/25 p-0 backdrop-blur-sm sm:items-center sm:p-4 print:hidden"
          initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose}>
          <motion.div role="dialog" aria-modal="true" onClick={(e) => e.stopPropagation()}
            initial={{ y: 30, opacity: 0, scale: 0.98 }} animate={{ y: 0, opacity: 1, scale: 1 }} exit={{ y: 30, opacity: 0 }}
            transition={{ type: "spring", bounce: 0.15, duration: 0.35 }}
            className={cn("glass-strong flex max-h-[90vh] w-full flex-col rounded-b-none sm:rounded-3xl", wide ? "sm:max-w-3xl" : "sm:max-w-lg")}>
            <div className="flex items-start justify-between gap-3 border-b border-sage-100 px-5 py-4">
              <div className="min-w-0 text-base font-bold text-ink-900">{title}</div>
              <button onClick={onClose} className="rounded-xl p-1.5 text-ink-400 hover:bg-sage-50 hover:text-ink-700" aria-label="ปิด"><X size={18} /></button>
            </div>
            <div className="overflow-y-auto px-5 py-4">{children}</div>
            {footer && <div className="flex flex-wrap justify-end gap-2 border-t border-sage-100 px-5 py-3">{footer}</div>}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>,
    document.body,
  );
}

export function ConfirmDialog({ open, title, body, confirmLabel, danger, busy, onConfirm, onClose }: {
  open: boolean; title: string; body: ReactNode; confirmLabel: string; danger?: boolean; busy?: boolean; onConfirm: () => void; onClose: () => void;
}) {
  return (
    <Modal open={open} onClose={onClose} title={title}
      footer={<>
        <button className="btn-ghost" onClick={onClose} disabled={busy}>ยกเลิก</button>
        <button className={danger ? "btn bg-rose-600 text-white hover:bg-rose-700" : "btn-primary"} onClick={onConfirm} disabled={busy}>
          {busy ? "กำลังดำเนินการ..." : confirmLabel}
        </button>
      </>}>
      <div className="text-sm text-ink-700">{body}</div>
    </Modal>
  );
}

export function Drawer({ open, onClose, title, children, footer }: { open: boolean; onClose: () => void; title: string; children: ReactNode; footer?: ReactNode }) {
  return (
    <AnimatePresence>
      {open && (
        <motion.div className="fixed inset-0 z-50 bg-ink-900/25 backdrop-blur-sm print:hidden" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose}>
          <motion.aside onClick={(e) => e.stopPropagation()} role="dialog" aria-modal="true" aria-label={title}
            className="glass-strong absolute inset-y-0 right-0 flex w-[min(92vw,380px)] flex-col rounded-none rounded-l-3xl"
            initial={{ x: "100%" }} animate={{ x: 0 }} exit={{ x: "100%" }} transition={{ type: "spring", bounce: 0, duration: 0.35 }}>
            <div className="flex items-center justify-between border-b border-sage-100 px-5 py-4">
              <h3 className="font-bold text-ink-900">{title}</h3>
              <button onClick={onClose} className="rounded-xl p-1.5 text-ink-400 hover:bg-sage-50" aria-label="ปิด"><X size={18} /></button>
            </div>
            <div className="flex-1 overflow-y-auto px-5 py-4">{children}</div>
            {footer && <div className="border-t border-sage-100 px-5 py-3">{footer}</div>}
          </motion.aside>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

export function Segmented<T extends string>({ value, onChange, options, size = "md", className }: {
  value: T; onChange: (v: T) => void; options: { value: T; label: ReactNode; icon?: LucideIcon }[]; size?: "sm" | "md"; className?: string;
}) {
  return (
    <div className={cn("inline-flex max-w-full gap-1 overflow-x-auto rounded-2xl border border-sage-100 bg-white/70 p-1 scrollbar-thin", className)} role="tablist">
      {options.map(({ value: v, label, icon: Icon }) => (
        <button key={v} role="tab" aria-selected={value === v} onClick={() => onChange(v)}
          className={cn("relative flex shrink-0 items-center gap-1.5 rounded-xl font-semibold transition",
            size === "sm" ? "px-2.5 py-1 text-xs" : "px-3 py-1.5 text-sm",
            value === v ? "text-sage-800" : "text-ink-500 hover:text-ink-900")}>
          {value === v && <motion.span layoutId={`seg-${options.map((o) => o.value).join("")}`} className="absolute inset-0 rounded-xl bg-sage-100" transition={{ type: "spring", bounce: 0.2, duration: 0.4 }} />}
          {Icon && <Icon size={size === "sm" ? 13 : 15} className="relative" />}
          <span className="relative">{label}</span>
        </button>
      ))}
    </div>
  );
}

export function StatCard({ icon: Icon, label, value, sub, delay = 0, tone = "sage" }: {
  icon: LucideIcon; label: string; value: ReactNode; sub?: ReactNode; delay?: number; tone?: "sage" | "amber" | "rose" | "sky";
}) {
  const t = { sage: "bg-sage-100 text-sage-700", amber: "bg-amber-50 text-amber-600", rose: "bg-rose-50 text-rose-600", sky: "bg-sky-50 text-sky-600" }[tone];
  return (
    <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay, duration: 0.35 }} className="glass p-4 sm:p-5">
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold text-ink-500">{label}</span>
        <span className={cn("grid h-8 w-8 place-items-center rounded-xl", t)}><Icon size={16} /></span>
      </div>
      <div className="mt-2 text-2xl font-extrabold tabular-nums tracking-tight text-ink-900 sm:text-3xl">{value}</div>
      {sub && <div className="mt-0.5 text-xs text-ink-400">{sub}</div>}
    </motion.div>
  );
}
