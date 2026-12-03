import { AnimatePresence, motion } from "framer-motion";
import { Check, ChevronDown, Search, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { cn } from "../../lib/meta";
import { COURSE_TH, DAY_FULL_TH, EMPTY_FILTERS, activeFilterCount } from "../../lib/timetable";
import type { FilterState, Opt, Options } from "../../lib/types4";

type ListKey = "groups" | "teachers" | "rooms" | "subjects" | "days" | "periods" | "course_types";
export interface FilterDef { key: ListKey; label: string; options: Opt[] }

export function filterDefs(options: Options, days: string[], periods: number[], hide: ListKey[] = []): FilterDef[] {
  const defs: FilterDef[] = [
    { key: "groups", label: "กลุ่มเรียน", options: options.groups },
    { key: "teachers", label: "ครู", options: options.teachers },
    { key: "rooms", label: "ห้อง", options: options.rooms },
    { key: "subjects", label: "วิชา", options: options.subjects },
    { key: "days", label: "วัน", options: days.map((d) => ({ id: d, name: DAY_FULL_TH[d] ?? d })) },
    { key: "periods", label: "คาบ", options: periods.map((p) => ({ id: String(p), name: `คาบ ${p}` })) },
    { key: "course_types", label: "ประเภทวิชา", options: options.course_types.map((c) => ({ id: c.id, name: COURSE_TH[c.id] ?? c.name })) },
  ];
  return defs.filter((d) => !hide.includes(d.key) && d.options.length > 0);
}

function getVals(f: FilterState, k: ListKey): string[] {
  return k === "periods" ? f.periods.map(String) : (f[k] as string[]);
}
function setVals(f: FilterState, k: ListKey, v: string[]): FilterState {
  return k === "periods" ? { ...f, periods: v.map(Number) } : { ...f, [k]: v };
}

function CheckList({ def, value, onChange, searchable }: { def: FilterDef; value: string[]; onChange: (v: string[]) => void; searchable?: boolean }) {
  const [q, setQ] = useState("");
  const sel = useMemo(() => new Set(value), [value]);
  const opts = q ? def.options.filter((o) => `${o.name} ${o.id}`.toLowerCase().includes(q.toLowerCase())) : def.options;
  return (
    <div>
      {searchable && def.options.length > 8 && (
        <div className="relative mb-2">
          <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-300" />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={`ค้นหา${def.label}`} aria-label={`ค้นหา${def.label}`}
            className="w-full rounded-xl border border-sage-100 bg-white py-1.5 pl-8 pr-2 text-sm outline-none focus:border-sage-300" />
        </div>
      )}
      <div className="max-h-60 space-y-0.5 overflow-y-auto scrollbar-thin">
        {opts.map((o) => {
          const on = sel.has(o.id);
          return (
            <button key={o.id} type="button" onClick={() => onChange(on ? value.filter((x) => x !== o.id) : [...value, o.id])}
              className={cn("flex w-full items-center gap-2 rounded-xl px-2 py-2 text-left text-sm transition", on ? "bg-sage-50 text-sage-800" : "text-ink-700 hover:bg-sage-50/60")}
              role="checkbox" aria-checked={on}>
              <span className={cn("grid h-4 w-4 shrink-0 place-items-center rounded-md border", on ? "border-sage-600 bg-sage-600 text-white" : "border-sage-200 bg-white")}>
                {on && <Check size={11} strokeWidth={3} />}
              </span>
              <span className="min-w-0 flex-1 truncate">{o.name}</span>
              {o.name !== o.id && <span className="text-[10px] text-ink-300">{o.id}</span>}
            </button>
          );
        })}
        {!opts.length && <p className="px-2 py-3 text-xs text-ink-400">ไม่พบตัวเลือก</p>}
      </div>
    </div>
  );
}

function MultiSelect({ def, value, onChange }: { def: FilterDef; value: string[]; onChange: (v: string[]) => void }) {
  const [open, setOpen] = useState(false);
  const [alignRight, setAlignRight] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  function toggle() {
    // Phase 5: open the panel to the left when it would run off the right edge of the screen
    const r = ref.current?.getBoundingClientRect();
    setAlignRight(!!r && r.left + 288 > window.innerWidth - 8);
    setOpen((o) => !o);
  }
  useEffect(() => {
    if (!open) return;
    const h = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, [open]);
  return (
    <div className="relative" ref={ref}>
      <button type="button" onClick={toggle} aria-expanded={open}
        className={cn("flex items-center gap-1.5 rounded-xl border px-3 py-2 text-sm font-semibold transition",
          value.length ? "border-sage-300 bg-sage-50 text-sage-800" : "border-sage-100 bg-white/70 text-ink-700 hover:border-sage-200")}>
        {def.label}
        {value.length > 0 && <span className="grid h-5 min-w-5 place-items-center rounded-full bg-sage-600 px-1 text-[11px] text-white">{value.length}</span>}
        <ChevronDown size={14} className={cn("transition", open && "rotate-180")} />
      </button>
      <AnimatePresence>
        {open && (
          <motion.div initial={{ opacity: 0, y: -4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -4 }} transition={{ duration: 0.15 }}
            className={cn("glass-strong absolute z-40 mt-2 w-72 max-w-[calc(100vw-1rem)] !bg-white p-3 shadow-xl", alignRight ? "right-0" : "left-0")}>
            <CheckList def={def} value={value} onChange={onChange} searchable />
            {value.length > 0 && <button className="mt-2 w-full rounded-xl py-1.5 text-xs font-semibold text-ink-500 hover:bg-sage-50" onClick={() => onChange([])}>ล้าง{def.label}</button>}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

export function SearchBox({ value, onChange, className }: { value: string; onChange: (v: string) => void; className?: string }) {
  return (
    <div className={cn("relative", className)}>
      <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-ink-300" />
      <input value={value} onChange={(e) => onChange(e.target.value)} placeholder="ค้นหาวิชา ครู กลุ่ม ห้อง..." aria-label="ค้นหาในตาราง"
        className="w-full rounded-xl border border-sage-100 bg-white/80 py-2 pl-9 pr-8 text-sm outline-none transition focus:border-sage-300 focus:ring-2 focus:ring-sage-100" />
      {value && <button onClick={() => onChange("")} className="absolute right-2 top-1/2 -translate-y-1/2 rounded-lg p-1 text-ink-300 hover:text-ink-700" aria-label="ล้างคำค้น"><X size={14} /></button>}
    </div>
  );
}

/** Inline filter row (tablet / desktop). */
export function FilterBar({ defs, value, onChange }: { defs: FilterDef[]; value: FilterState; onChange: (f: FilterState) => void }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      {defs.map((d) => <MultiSelect key={d.key} def={d} value={getVals(value, d.key)} onChange={(v) => onChange(setVals(value, d.key, v))} />)}
    </div>
  );
}

/** Stacked filter lists for the mobile drawer. */
export function FilterPanel({ defs, value, onChange }: { defs: FilterDef[]; value: FilterState; onChange: (f: FilterState) => void }) {
  return (
    <div className="space-y-5">
      {defs.map((d) => (
        <section key={d.key}>
          <div className="mb-1.5 flex items-center justify-between">
            <h4 className="label">{d.label}</h4>
            {getVals(value, d.key).length > 0 && <button className="text-xs font-semibold text-sage-700" onClick={() => onChange(setVals(value, d.key, []))}>ล้าง</button>}
          </div>
          <CheckList def={d} value={getVals(value, d.key)} onChange={(v) => onChange(setVals(value, d.key, v))} searchable />
        </section>
      ))}
    </div>
  );
}

/** Chips for every active filter value, each removable, plus "clear all". */
export function ActiveFilters({ defs, value, onChange }: { defs: FilterDef[]; value: FilterState; onChange: (f: FilterState) => void }) {
  const n = activeFilterCount(value);
  if (!n) return null;
  const chips: { key: string; label: string; remove: () => void }[] = [];
  for (const d of defs) {
    const vals = getVals(value, d.key);
    for (const v of vals) {
      const o = d.options.find((x) => x.id === v);
      chips.push({ key: `${d.key}:${v}`, label: `${d.label}: ${o?.name ?? v}`, remove: () => onChange(setVals(value, d.key, vals.filter((x) => x !== v))) });
    }
  }
  if (value.q.trim()) chips.push({ key: "q", label: `ค้นหา: “${value.q.trim()}”`, remove: () => onChange({ ...value, q: "" }) });
  return (
    <div className="flex flex-wrap items-center gap-1.5" aria-label="ตัวกรองที่ใช้อยู่">
      <AnimatePresence initial={false}>
        {chips.map((c) => (
          <motion.span key={c.key} layout initial={{ opacity: 0, scale: 0.9 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0, scale: 0.9 }}
            className="chip border border-sage-200 bg-white text-sage-800">
            {c.label}
            <button onClick={c.remove} className="-mr-1 rounded-full p-0.5 hover:bg-sage-100" aria-label={`เอาตัวกรอง ${c.label} ออก`}><X size={12} /></button>
          </motion.span>
        ))}
      </AnimatePresence>
      <button onClick={() => onChange({ ...EMPTY_FILTERS })} className="chip text-rose-600 hover:bg-rose-50">ล้างตัวกรองทั้งหมด ({n})</button>
    </div>
  );
}
