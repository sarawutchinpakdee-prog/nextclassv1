import { AnimatePresence, motion } from "framer-motion";
import {
  ArrowDownUp, BookOpen, CalendarDays, CalendarRange, Clock3, DoorOpen, Download, FileSpreadsheet, FileText, GraduationCap,
  Highlighter, List, Loader2, Lock, Palette, Printer, RotateCcw, SlidersHorizontal, Sparkles, Users, X,
} from "lucide-react";
import { memo, useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { cn } from "../../lib/meta";
import {
  COURSE_TH, DAY_FULL_TH, PERSPECTIVE, RELATION_STYLE, activeFilterCount, applyFilters, relationCounts, relations, secondary,
  type HighlightMode, type Perspective, type Relation,
} from "../../lib/timetable";
import type { Entry, ExportFormat, ExportView, FilterState, Options, SheetInfo, SheetSettings, Slot } from "../../lib/types4";
import { useMediaQuery } from "../../lib/useMediaQuery";
import { SUBJECT_PALETTE, subjectColor } from "../../lib/subjectColors";
import { DAY_TH } from "../../lib/meta";
import { Drawer, EmptyState, Modal, Segmented } from "../states";
import { ActiveFilters, FilterBar, FilterPanel, SearchBox, filterDefs } from "./Filters";
import TimetableSheet from "./TimetableSheet";

type Layout = "week" | "day" | "list";
type SortKey = "day" | "subject_name" | "class_name" | "teacher_name" | "room_name";

export interface ExplorerData { entries: Entry[]; days: string[]; periods: number[]; slots: Slot[]; options: Options; subject_colors?: Record<string, string>; sheet?: SheetInfo }

interface Props {
  data: ExplorerData;
  filters: FilterState;
  onFilters: (f: FilterState) => void;
  /** Public viewer: the scope is fixed (e.g. one group) so that filter/perspective is hidden. */
  lockedPerspective?: Perspective;
  exportFormats?: ExportFormat[];
  onExport?: (fmt: ExportFormat, view: ExportView) => Promise<void>;
  /** Staff only: also offer the plain id CSV (group_id, timeslot_id, subject_id, teacher_id, room_id). */
  rawExport?: boolean;
  toolbarExtra?: ReactNode;
  /** Admin only: save a subject's colour (null = automatic colour). Returns the new subject -> colour map. */
  onSubjectColor?: (subjectId: string, color: string | null) => Promise<Record<string, string>>;
  /** Small label on a lesson (entry id -> text), e.g. substitute teaching this week. */
  marks?: Record<string, string>;
  /** Perspective / entity shown first (e.g. a teacher's own timetable). */
  defaultPerspective?: Perspective;
  defaultEntity?: string;
  /** Signed-in student, printed on the timetable sheet. */
  viewer?: { id: string; name: string } | null;
  /** Admin only: save the timetable sheet header (school name, term, logo...). */
  onSheetSettings?: (v: Partial<SheetSettings>) => Promise<SheetSettings>;
  /** Perspectives offered (default: all). A teacher account gets only "teacher" (own) and "group" (classes taught). */
  perspectives?: Perspective[];
  /** A perspective pinned to one entity, e.g. { teacher: "T3" }: other teachers cannot be picked. */
  fixedEntities?: Partial<Record<Perspective, string>>;
  /** Choices in the Export dialog (default: all views, or "this timetable" when the perspective is locked). */
  exportViews?: [ExportView, string][];
}

const PERSP_ICON = { group: GraduationCap, teacher: Users, room: DoorOpen, subject: BookOpen };
const MODES: { value: HighlightMode; label: string }[] = [
  { value: "all", label: "ทั้งหมด" }, { value: "teacher", label: "ครู" }, { value: "group", label: "กลุ่ม" },
  { value: "room", label: "ห้อง" }, { value: "subject", label: "วิชา" }, { value: "none", label: "ปิด" },
];

// ----------------------------------------------------------------------------- lesson chip (memoised: cheap re-render on highlight)
const LessonChip = memo(function LessonChip({ e, persp, rel, dim, compact, color, mark, onPick, onOpen }: {
  e: Entry; persp: Perspective; rel?: Relation; dim: boolean; compact?: boolean; color: string; mark?: string; onPick: (e: Entry) => void; onOpen: (e: Entry) => void;
}) {
  const primary = persp === "subject" ? e.subject_name : e.subject_name;
  return (
    <button type="button" onClick={() => onPick(e)} onDoubleClick={() => onOpen(e)}
      onKeyDown={(ev) => { if (ev.key === "Enter" && ev.shiftKey) onOpen(e); }}
      aria-pressed={rel === "self"} title={`${e.subject_name} · ${e.class_name} · ${e.teacher_name} · ${e.room_name}`}
      className={cn("w-full rounded-xl border px-2 py-1.5 text-left transition duration-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-sage-400",
        rel ? RELATION_STYLE[rel].ring + " border-transparent" : `sc-card sc-${color} hover:shadow-glass`,
        dim && "opacity-25 saturate-0",
        e.course_type === "practical" && !rel && "border-l-4 sc-bar")}>
      <div className={cn("truncate font-semibold text-ink-900", compact ? "text-[11px]" : "text-xs")}>{primary}</div>
      <div className={cn("truncate text-ink-500", compact ? "text-[10px]" : "text-[11px]")}>
        {persp === "subject" ? secondary(e, "subject") : secondary(e, persp)}
      </div>
      {mark && <div className="mt-0.5 truncate rounded-md bg-amber-100/80 px-1 text-[10px] font-semibold text-amber-800">{mark}</div>}
    </button>
  );
});

function useHighlight(entries: Entry[]) {
  const [sel, setSel] = useState<Entry | null>(null);
  const [mode, setMode] = useState<HighlightMode>("all");
  // keep selection only while it is still in the visible set
  useEffect(() => { if (sel && !entries.some((e) => e.id === sel.id)) setSel(null); }, [entries, sel]);
  const rel = useMemo(() => relations(entries, sel, mode), [entries, sel, mode]);
  const counts = useMemo(() => relationCounts(entries, sel), [entries, sel]);
  return { sel, setSel, mode, setMode, rel, counts };
}

export default function TimetableExplorer({ data, filters, onFilters, lockedPerspective, exportFormats = [], onExport, rawExport, toolbarExtra, onSubjectColor, marks,
  defaultPerspective, defaultEntity, viewer, onSheetSettings, perspectives, fixedEntities, exportViews }: Props) {
  const mobile = useMediaQuery("(max-width: 767px)");
  const [layout, setLayout] = useState<Layout>(() => (typeof window !== "undefined" && window.innerWidth < 768 ? "day" : "week"));
  const [persp, setPersp] = useState<Perspective>(lockedPerspective ?? defaultPerspective ?? "group");
  const [pickedEntity, setEntity] = useState<string>(defaultEntity ?? "");
  const fixedEntity = fixedEntities?.[persp];
  const entity = fixedEntity ?? pickedEntity;
  // the week view opens on one group/teacher/room (shown as a timetable sheet); "ทั้งหมด" is still selectable
  const [autoEntity, setAutoEntity] = useState(!defaultEntity);
  const [day, setDay] = useState<string>(() => data.days[Math.max(0, Math.min(new Date().getDay() - 1, data.days.length - 1))] ?? data.days[0] ?? "MON");
  const [drawer, setDrawer] = useState(false);
  const [detail, setDetail] = useState<Entry | null>(null);
  const [sort, setSort] = useState<{ key: SortKey; asc: boolean }>({ key: "day", asc: true });
  const [exporting, setExporting] = useState<string | null>(null);
  const [exportErr, setExportErr] = useState<string | null>(null);
  const [exportOpen, setExportOpen] = useState(false);
  const [colors, setColors] = useState<Record<string, string>>(data.subject_colors ?? {});
  useEffect(() => { setColors(data.subject_colors ?? {}); }, [data.subject_colors]);
  const colorOf = useCallback((id: string) => subjectColor(id, colors), [colors]);
  const saveColor = useMemo(() => onSubjectColor && (async (id: string, c: string | null) => { setColors(await onSubjectColor(id, c)); }), [onSubjectColor]);

  const filtered = useMemo(() => applyFilters(data.entries, filters), [data.entries, filters]);
  const P = PERSPECTIVE[persp];
  const entities = useMemo(() => {
    const m = new Map<string, string>();
    for (const e of filtered) if (!fixedEntity || e[P.idKey] === fixedEntity) m.set(e[P.idKey] as string, e[P.nameKey] as string);
    return [...m.entries()].map(([id, name]) => ({ id, name })).sort((a, b) => a.name.localeCompare(b.name, "th"));
  }, [filtered, P, fixedEntity]);
  useEffect(() => { if (entity && entities.length && !entities.some((x) => x.id === entity)) setEntity(""); }, [entities, entity]);
  useEffect(() => {
    if (autoEntity && !entity && layout === "week" && !lockedPerspective && entities.length > 1) { setEntity(entities[0].id); setAutoEntity(false); }
  }, [autoEntity, entity, layout, lockedPerspective, entities]);
  const sheetOwner = useMemo(() => {
    const id = entity || (entities.length === 1 ? entities[0].id : "");
    const x = entities.find((y) => y.id === id);
    return x ? { id: x.id, name: x.name, persp } : null;
  }, [entity, entities, persp]);
  // week layout of a single entity by default (all-entities overview is available as "ทั้งหมด")
  const shown = useMemo(() => (entity ? filtered.filter((e) => e[P.idKey] === entity) : filtered), [filtered, entity, P]);
  const hl = useHighlight(shown);
  const defs = useMemo(() => filterDefs(data.options, data.days, data.periods, lockedPerspective ? [PERSPECTIVE[lockedPerspective].filterKey as never] : []),
    [data.options, data.days, data.periods, lockedPerspective]);
  const nActive = activeFilterCount(filters);

  const { setSel } = hl;
  const pick = useCallback((e: Entry) => setSel((s) => (s?.id === e.id ? null : e)), [setSel]);
  const open = useCallback((e: Entry) => { setSel(e); setDetail(e); }, [setSel]);

  const slotMeta = useMemo(() => {
    const m = new Map<string, Slot>();
    for (const s of data.slots) m.set(`${s.day}-${s.period}`, s);
    return m;
  }, [data.slots]);
  const periodTime = useCallback((p: number) => {
    const s = data.slots.find((x) => x.period === p && x.slot_type === "class") ?? data.slots.find((x) => x.period === p);
    return s ? `${s.start_time}–${s.end_time}` : "";
  }, [data.slots]);
  const byCell = useMemo(() => {
    const m = new Map<string, Entry[]>();
    for (const e of shown) {
      const k = `${e.day}-${e.period}`;
      const arr = m.get(k);
      if (arr) arr.push(e); else m.set(k, [e]);
    }
    for (const arr of m.values()) arr.sort((a, b) => (a[P.nameKey] as string).localeCompare(b[P.nameKey] as string, "th"));
    return m;
  }, [shown, P]);

  async function doExport(fmt: ExportFormat, view: ExportView) {
    if (!onExport) return;
    setExporting(`${fmt}-${view}`);
    setExportErr(null);
    try { await onExport(fmt, view); setExportOpen(false); } catch (e) { setExportErr(e instanceof Error ? e.message : String(e)); } finally { setExporting(null); }
  }

  const chipProps = (e: Entry) => ({
    e, persp, rel: hl.rel?.get(e.id), dim: !!hl.rel && !hl.rel.has(e.id), color: colorOf(e.subject_id), mark: marks?.[e.id], onPick: pick, onOpen: open,
  });

  // ----------------------------------------------------------------- render helpers
  const breakLabel = (t: string) => ({ lunch: "พักกลางวัน", break: "พัก", activity: "กิจกรรม" }[t] ?? t);

  const weekGrid = (
    <div className="overflow-x-auto rounded-2xl scrollbar-thin print:overflow-visible">
      <table className="w-full min-w-[720px] table-fixed border-separate border-spacing-1.5 text-sm" aria-label="ตารางเรียนรายสัปดาห์">
        <thead>
          <tr>
            <th className="sticky left-0 z-10 w-24 bg-paper/90 px-2 py-2 text-left text-xs font-semibold text-ink-400 backdrop-blur">คาบ / วัน</th>
            {data.days.map((d) => <th key={d} className="px-2 py-2 text-center text-xs font-bold text-ink-700">{DAY_FULL_TH[d] ?? d}</th>)}
          </tr>
        </thead>
        <tbody>
          {data.periods.map((p) => (
            <tr key={p}>
              <th className="sticky left-0 z-10 bg-paper/90 px-2 py-2 text-left align-top backdrop-blur">
                <div className="text-xs font-bold text-ink-700">คาบ {p}</div>
                <div className="text-[10px] font-medium text-ink-400">{periodTime(p)}</div>
              </th>
              {data.days.map((d) => {
                const es = byCell.get(`${d}-${p}`) ?? [];
                const st = slotMeta.get(`${d}-${p}`);
                const nonClass = st && st.slot_type !== "class";
                return (
                  <td key={d} className={cn("rounded-2xl p-1 align-top", nonClass && !es.length ? "bg-sage-50/60" : es.length ? "bg-white/40" : "bg-white/25")}>
                    {es.length ? (
                      <div className="space-y-1">{es.map((e) => <LessonChip key={e.id} {...chipProps(e)} compact={es.length > 2} />)}</div>
                    ) : nonClass ? (
                      <div className="py-2 text-center text-[11px] font-semibold text-ink-300">{breakLabel(st!.slot_type)}</div>
                    ) : !st ? <div className="py-2 text-center text-[11px] text-ink-200">—</div> : null}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );

  const dayCols = entity ? entities.filter((x) => x.id === entity) : entities;
  const dayEntries = shown.filter((e) => e.day === day);
  const dayGrid = mobile ? (
    <div className="space-y-2">
      {data.periods.map((p) => {
        const es = dayEntries.filter((e) => e.period === p);
        const st = slotMeta.get(`${day}-${p}`);
        if (!es.length && (!st || st.slot_type === "class")) return null;
        return (
          <div key={p} className="flex gap-3">
            <div className="w-14 shrink-0 pt-1.5 text-right">
              <div className="text-xs font-bold text-ink-700">คาบ {p}</div>
              <div className="text-[10px] text-ink-400">{(st?.start_time ?? "")}</div>
            </div>
            <div className="min-w-0 flex-1 space-y-1.5 border-l border-sage-100 pl-3">
              {es.length ? es.map((e) => <LessonChip key={e.id} {...chipProps(e)} />)
                : <div className="rounded-xl bg-sage-50/70 px-3 py-2 text-xs font-semibold text-ink-300">{breakLabel(st!.slot_type)}</div>}
            </div>
          </div>
        );
      })}
      {!dayEntries.length && <p className="py-8 text-center text-sm text-ink-400">ไม่มีคาบเรียนในวัน{DAY_FULL_TH[day]}ตามตัวกรองนี้</p>}
    </div>
  ) : (
    <div className="overflow-x-auto rounded-2xl scrollbar-thin">
      <table className="border-separate border-spacing-1.5 text-sm" aria-label={`ตารางวัน${DAY_FULL_TH[day]}`}>
        <thead>
          <tr>
            <th className="sticky left-0 z-10 w-24 bg-paper/90 px-2 py-2 text-left text-xs font-semibold text-ink-400 backdrop-blur">คาบ</th>
            {dayCols.map((x) => <th key={x.id} className="min-w-[132px] px-2 py-2 text-center text-xs font-bold text-ink-700">{x.name}</th>)}
          </tr>
        </thead>
        <tbody>
          {data.periods.map((p) => {
            const st = slotMeta.get(`${day}-${p}`);
            return (
              <tr key={p}>
                <th className="sticky left-0 z-10 bg-paper/90 px-2 py-2 text-left align-top backdrop-blur">
                  <div className="text-xs font-bold text-ink-700">คาบ {p}</div>
                  <div className="text-[10px] text-ink-400">{st ? `${st.start_time}–${st.end_time}` : ""}</div>
                </th>
                {dayCols.map((x) => {
                  const es = dayEntries.filter((e) => e.period === p && e[P.idKey] === x.id);
                  return (
                    <td key={x.id} className={cn("rounded-2xl p-1 align-top", st && st.slot_type !== "class" ? "bg-sage-50/60" : "bg-white/30")}>
                      {es.length ? <div className="space-y-1">{es.map((e) => <LessonChip key={e.id} {...chipProps(e)} />)}</div>
                        : st && st.slot_type !== "class" ? <div className="py-2 text-center text-[11px] text-ink-300">{breakLabel(st.slot_type)}</div> : null}
                    </td>
                  );
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );

  const sorted = useMemo(() => {
    const di = (d: string) => data.days.indexOf(d);
    const arr = [...shown];
    arr.sort((a, b) => {
      const r = sort.key === "day" ? di(a.day) - di(b.day) || a.period - b.period
        : (a[sort.key] as string).localeCompare(b[sort.key] as string, "th") || di(a.day) - di(b.day) || a.period - b.period;
      return sort.asc ? r : -r;
    });
    return arr;
  }, [shown, sort, data.days]);
  const th = (key: SortKey, label: string) => (
    <th className="px-3 py-2 text-left">
      <button className="inline-flex items-center gap-1 text-xs font-bold text-ink-500 hover:text-ink-900" onClick={() => setSort((s) => ({ key, asc: s.key === key ? !s.asc : true }))}
        aria-label={`เรียงตาม${label}`}>
        {label}<ArrowDownUp size={12} className={cn(sort.key === key ? "text-sage-600" : "text-ink-300")} />
      </button>
    </th>
  );
  const list = mobile ? (
    <div className="space-y-1.5">
      <div className="flex flex-wrap gap-1.5 pb-1">
        {(["day", "subject_name", "class_name", "teacher_name", "room_name"] as SortKey[]).map((k) => (
          <button key={k} onClick={() => setSort((s) => ({ key: k, asc: s.key === k ? !s.asc : true }))}
            className={cn("chip border", sort.key === k ? "border-sage-300 bg-sage-50 text-sage-800" : "border-sage-100 bg-white text-ink-500")}>
            {{ day: "เวลา", subject_name: "วิชา", class_name: "กลุ่ม", teacher_name: "ครู", room_name: "ห้อง" }[k]}{sort.key === k ? (sort.asc ? " ↑" : " ↓") : ""}
          </button>
        ))}
      </div>
      {sorted.map((e) => (
        <div key={e.id} className="flex items-center gap-3">
          <div className="w-16 shrink-0 text-right text-[11px] font-semibold text-ink-500">{DAY_TH[e.day]} คาบ {e.period}<div className="font-normal text-ink-400">{e.start_time}</div></div>
          <div className="min-w-0 flex-1"><LessonChip {...chipProps(e)} /></div>
        </div>
      ))}
    </div>
  ) : (
    <div className="overflow-x-auto scrollbar-thin">
      <table className="w-full min-w-[760px] text-sm">
        <thead className="border-b border-sage-100">
          <tr>{th("day", "วัน/คาบ")}<th className="px-3 py-2 text-left text-xs font-bold text-ink-500">เวลา</th>{th("subject_name", "วิชา")}{th("class_name", "กลุ่ม")}{th("teacher_name", "ครู")}{th("room_name", "ห้อง")}<th className="px-3 py-2 text-left text-xs font-bold text-ink-500">ประเภท</th></tr>
        </thead>
        <tbody>
          {sorted.map((e) => {
            const rel = hl.rel?.get(e.id);
            const dim = !!hl.rel && !rel;
            return (
              <tr key={e.id} onClick={() => pick(e)} onDoubleClick={() => open(e)}
                className={cn("cursor-pointer border-b border-sage-50 transition", rel ? RELATION_STYLE[rel].ring.replace("ring-2", "") : "hover:bg-white/70", dim && "opacity-30")}>
                <td className="px-3 py-2 font-semibold">{DAY_FULL_TH[e.day]} · {e.period}</td>
                <td className="px-3 py-2 tabular-nums text-ink-500">{e.start_time}–{e.end_time}</td>
                <td className="px-3 py-2"><div className="flex items-center gap-1.5 font-semibold text-ink-900"><span className={cn("sc-dot h-2.5 w-2.5 shrink-0 rounded-full", `sc-${colorOf(e.subject_id)}`)} aria-hidden />{e.subject_name}</div><div className="text-[11px] text-ink-400">{e.subject_id}</div></td>
                <td className="px-3 py-2">{e.class_name}</td>
                <td className="px-3 py-2">{e.teacher_name}</td>
                <td className="px-3 py-2">{e.room_name}</td>
                <td className="px-3 py-2"><span className="chip bg-sage-50 text-sage-700">{COURSE_TH[e.course_type]}</span></td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );

  const PIcon = PERSP_ICON[persp];
  return (
    <div className="space-y-4">
      {/* toolbar */}
      <div className="glass relative z-30 space-y-3 p-3 sm:p-4 print:hidden">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
          <div className="flex flex-wrap items-center gap-2">
            <Segmented value={layout} onChange={setLayout} options={[
              { value: "week", label: "รายสัปดาห์", icon: CalendarRange }, { value: "day", label: "รายวัน", icon: CalendarDays },
              { value: "list", label: "รายการ", icon: List }]} />
            {!lockedPerspective && (
              <Segmented value={persp} onChange={(v) => { setPersp(v); setEntity(""); setAutoEntity(true); }} options={(perspectives ?? (Object.keys(PERSPECTIVE) as Perspective[])).map((k) => ({ value: k, label: PERSPECTIVE[k].label, icon: PERSP_ICON[k] }))} />
            )}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {toolbarExtra}
            <button className="btn-ghost px-3 py-2" onClick={() => window.print()} title="พิมพ์ (Print-friendly)"><Printer size={16} /><span className="hidden sm:inline">พิมพ์</span></button>
            {onExport && (
              <button className="btn-primary px-3 py-2" onClick={() => setExportOpen(true)}><Download size={16} /> Export</button>
            )}
          </div>
        </div>
        <div className="flex flex-col gap-2 md:flex-row md:items-center">
          <SearchBox value={filters.q} onChange={(q) => onFilters({ ...filters, q })} className="md:w-72" />
          {!mobile && <FilterBar defs={defs} value={filters} onChange={onFilters} />}
          {mobile && (
            <button className="btn-ghost w-full" onClick={() => setDrawer(true)}>
              <SlidersHorizontal size={16} /> ตัวกรอง {nActive > 0 && <span className="grid h-5 min-w-5 place-items-center rounded-full bg-sage-600 px-1 text-[11px] text-white">{nActive}</span>}
            </button>
          )}
        </div>
        <ActiveFilters defs={defs} value={filters} onChange={onFilters} />
      </div>

      {/* view controls */}
      <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between print:hidden">
        <div className="flex flex-wrap items-center gap-2">
          {!lockedPerspective && (
            <label className="flex items-center gap-2 rounded-xl border border-sage-100 bg-white/70 px-3 py-1.5 text-sm">
              <PIcon size={15} className="text-sage-600" />
              <select value={entity} onChange={(e) => { setEntity(e.target.value); setAutoEntity(false); }} disabled={!!fixedEntity} className="max-w-[220px] bg-transparent font-semibold text-ink-700 outline-none" aria-label={`เลือก${P.label}`}>
                {!fixedEntity && <option value="">{`${P.label}ทั้งหมด (${entities.length})`}</option>}
                {entities.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
              </select>
            </label>
          )}
          {layout === "day" && (
            <Segmented size="sm" value={day} onChange={setDay} options={data.days.map((d) => ({ value: d, label: mobile ? DAY_TH[d] : DAY_FULL_TH[d] }))} />
          )}
        </div>
        <div className="flex items-center gap-2 text-xs">
          <Highlighter size={14} className="text-ink-400" /><span className="font-semibold text-ink-500">Highlight</span>
          <Segmented size="sm" value={hl.mode} onChange={hl.setMode} options={MODES} />
        </div>
      </div>

      {/* selection bar */}
      <AnimatePresence>
        {hl.sel && hl.mode !== "none" && (
          <motion.div initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -6 }}
            className="glass flex flex-col gap-2 border-sage-200 px-4 py-3 text-sm sm:flex-row sm:items-center sm:justify-between print:hidden" role="status">
            <div className="min-w-0">
              <span className="font-bold text-ink-900">{hl.sel.subject_name}</span>
              <span className="text-ink-500"> · {hl.sel.class_name} · {hl.sel.teacher_name} · {hl.sel.room_name}</span>
              <div className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-xs">
                {(["teacher", "group", "room", "subject"] as const).filter((k) => hl.mode === "all" || hl.mode === k).map((k) => (
                  <span key={k} className="inline-flex items-center gap-1.5 text-ink-500"><span className={cn("h-2 w-2 rounded-full", RELATION_STYLE[k].dot)} />{RELATION_STYLE[k].label} {hl.counts[k]} คาบ</span>
                ))}
              </div>
            </div>
            <div className="flex shrink-0 gap-2">
              <button className="btn-ghost px-3 py-1.5" onClick={() => setDetail(hl.sel)}>รายละเอียด</button>
              <button className="btn-ghost px-3 py-1.5" onClick={() => hl.setSel(null)} aria-label="ยกเลิกการเลือก"><X size={15} /></button>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* body */}
      <div className="glass p-2 sm:p-3 print:border-0 print:p-0 print:shadow-none">
        <div className={cn("hidden px-1 pb-2", !(layout === "week" && sheetOwner) && "print:block")}>
          <h2 className="text-lg font-bold">ตารางเรียน{entity ? ` ${P.label}: ${entities.find((x) => x.id === entity)?.name}` : ""}</h2>
        </div>
        {!filtered.length ? (
          <EmptyState icon={Sparkles} title="ไม่พบคาบเรียนที่ตรงกับตัวกรอง" body="ลองลดตัวกรองหรือเปลี่ยนคำค้นหา"
            action={nActive ? <button className="btn-ghost" onClick={() => onFilters({ groups: [], teachers: [], rooms: [], subjects: [], days: [], periods: [], course_types: [], q: "" })}>ล้างตัวกรองทั้งหมด</button> : undefined}
            className="border-0 bg-transparent shadow-none" />
        ) : layout === "week" ? (sheetOwner ? (
          <TimetableSheet owner={sheetOwner} entries={shown} days={data.days} periods={data.periods} slots={data.slots} sheet={data.sheet}
            viewer={persp === "group" ? viewer : null} colorOf={colorOf} rel={hl.rel} marks={marks} onPick={pick} onOpen={open} onSaveSettings={onSheetSettings} />
        ) : (
          <>
            <p className="px-2 pb-2 text-xs text-ink-400 print:hidden">{`เลือก${P.label}ด้านบนเพื่อดูแบบใบตารางเรียน`}</p>
            {weekGrid}
          </>
        )) : layout === "day" ? dayGrid : list}
        {!!shown.length && <div className={cn(layout === "week" && sheetOwner && "print:hidden")}><SubjectLegend entries={shown} colorOf={colorOf} onSave={saveColor} /></div>}
        <div className="flex flex-wrap items-center justify-between gap-2 px-2 pt-2 text-[11px] text-ink-400 print:hidden">
          <span>แสดง {shown.length} จาก {data.entries.length} คาบ{nActive ? " (กรองอยู่)" : ""}</span>
          <span className="hidden sm:inline">คลิกเพื่อ Highlight ความสัมพันธ์ · ดับเบิลคลิกเพื่อดูรายละเอียด</span>
        </div>
      </div>

      <Drawer open={drawer} onClose={() => setDrawer(false)} title="ตัวกรอง"
        footer={<div className="flex gap-2"><button className="btn-ghost flex-1" onClick={() => onFilters({ groups: [], teachers: [], rooms: [], subjects: [], days: [], periods: [], course_types: [], q: filters.q })}>ล้าง</button><button className="btn-primary flex-1" onClick={() => setDrawer(false)}>ดู {filtered.length} คาบ</button></div>}>
        <FilterPanel defs={defs} value={filters} onChange={onFilters} />
      </Drawer>

      <Modal open={!!detail} onClose={() => setDetail(null)} title={detail ? detail.subject_name : ""}>
        {detail && <EntryDetail e={detail} all={data.entries} onFilter={(k, id) => { onFilters({ ...filters, [k]: [id] }); setDetail(null); }} canFilter={!lockedPerspective} onlyTeacher={fixedEntities?.teacher}
          color={colorOf(detail.subject_id)} onSaveColor={saveColor} />}
      </Modal>

      <Modal open={exportOpen} onClose={() => setExportOpen(false)} title="Export ตารางเรียน">
        <p className="mb-3 text-sm text-ink-500">ไฟล์จะใช้ข้อมูลจริงและตรงกับตัวกรองที่เลือกอยู่ ({filtered.length} คาบ{nActive ? `, ตัวกรอง ${nActive} รายการ` : ""})</p>
        <div className="space-y-3">
          {(exportViews ?? (lockedPerspective ? [["full", "ตารางนี้"]] : [["full", "ตารางทั้งหมด"], ["group", "รายกลุ่มเรียน"], ["teacher", "รายครู"], ["room", "รายห้อง"]])).map(([v, label]) => (
            <div key={v} className="flex flex-col gap-2 rounded-2xl border border-sage-100 bg-white/60 p-3 sm:flex-row sm:items-center sm:justify-between">
              <span className="text-sm font-semibold text-ink-700">{label}</span>
              <div className="flex gap-2">
                {(["csv", "xlsx", "pdf"] as ExportFormat[]).map((f) => {
                  const ok = exportFormats.includes(f);
                  const Icon = f === "pdf" ? FileText : FileSpreadsheet;
                  const busy = exporting === `${f}-${v}`;
                  return (
                    <button key={f} disabled={!ok || !!exporting} onClick={() => doExport(f, v as ExportView)} title={ok ? `ดาวน์โหลด ${f.toUpperCase()}` : "บทบาทของคุณไม่ได้รับอนุญาตให้ Export รูปแบบนี้"}
                      className={cn("btn px-3 py-1.5 text-xs", ok ? "btn-ghost" : "border border-dashed border-sage-100 text-ink-300")}>
                      {busy ? <Loader2 size={14} className="animate-spin" /> : ok ? <Icon size={14} /> : <Lock size={13} />} {f.toUpperCase()}
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
        {rawExport && (
          <div className="mt-3 flex flex-col gap-2 rounded-2xl border border-sage-100 bg-white/60 p-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="min-w-0">
              <div className="text-sm font-semibold text-ink-700">ข้อมูลดิบ (รหัส)</div>
              <div className="text-xs text-ink-500">group_id, timeslot_id, subject_id, teacher_id, room_id — ไว้ตรวจหรือนำไปใช้ต่อ</div>
            </div>
            <button disabled={!exportFormats.includes("csv") || !!exporting} onClick={() => doExport("csv", "raw")}
              className="btn btn-ghost px-3 py-1.5 text-xs">
              {exporting === "csv-raw" ? <Loader2 size={14} className="animate-spin" /> : <FileSpreadsheet size={14} />} CSV
            </button>
          </div>
        )}
        {exportErr && <p className="mt-3 text-sm text-rose-600">{exportErr}</p>}
        {exportFormats.length < 3 && <p className="mt-3 text-xs text-ink-400">รูปแบบที่มีรูปกุญแจไม่ได้รับอนุญาตสำหรับบทบาทนี้</p>}
      </Modal>
    </div>
  );
}

function EntryDetail({ e, all, onFilter, canFilter, onlyTeacher, color, onSaveColor }: {
  e: Entry; all: Entry[]; onFilter: (k: keyof FilterState, id: string) => void; canFilter: boolean; onlyTeacher?: string; color: string;
  onSaveColor?: (id: string, c: string | null) => Promise<void>;
}) {
  const c = relationCounts(all, e);
  const rows: [string, ReactNode, keyof FilterState | null, string, number | null][] = [
    ["วิชา", <>{e.subject_name} <span className="text-ink-400">({e.subject_id})</span></>, "subjects", e.subject_id, c.subject],
    ["กลุ่มเรียน", e.class_name, "groups", e.class_id, c.group],
    ["ครู", e.teacher_name, "teachers", e.teacher_id, c.teacher],
    ["ห้อง", <>{e.room_name}{e.building && <span className="text-ink-400"> · {e.building}</span>}</>, "rooms", e.room_id, c.room],
  ];
  return (
    <div className="space-y-4 text-sm">
      <div className="flex flex-wrap gap-2">
        <span className="chip bg-sage-100 text-sage-800"><CalendarDays size={12} /> {DAY_FULL_TH[e.day]} คาบ {e.period}</span>
        <span className="chip bg-white text-ink-700 border border-sage-100"><Clock3 size={12} /> {e.start_time}–{e.end_time}</span>
        <span className="chip bg-white text-ink-700 border border-sage-100">{COURSE_TH[e.course_type]}</span>
        {e.department && <span className="chip bg-white text-ink-500 border border-sage-100">{e.department}</span>}
      </div>
      <dl className="divide-y divide-sage-50 rounded-2xl border border-sage-100 bg-white/70">
        {rows.map(([k, v, fk, id, n]) => (
          <div key={k} className="flex items-center gap-3 px-3 py-2.5">
            <dt className="w-20 shrink-0 text-xs font-semibold text-ink-400">{k}</dt>
            <dd className="min-w-0 flex-1 font-semibold text-ink-900">{v}<div className="text-[11px] font-normal text-ink-400">อีก {n} คาบในตารางนี้</div></dd>
            {canFilter && fk && !(fk === "teachers" && onlyTeacher && id !== onlyTeacher) && <button className="shrink-0 rounded-xl px-2 py-1 text-xs font-semibold text-sage-700 hover:bg-sage-50" onClick={() => onFilter(fk, id)}>ดูเฉพาะ</button>}
          </div>
        ))}
      </dl>
      {onSaveColor && (
        <div className="rounded-2xl border border-sage-100 bg-white/70 p-3">
          <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-ink-500"><Palette size={13} /> สีของวิชานี้ในตาราง</div>
          <ColorPicker value={color} onSave={(c) => onSaveColor(e.subject_id, c)} />
        </div>
      )}
      <p className="text-xs text-ink-400">ข้อมูลอ่านอย่างเดียว · มาจากตารางที่ผ่านการตรวจซ้ำแล้ว</p>
    </div>
  );
}

// ----------------------------------------------------------------------------- subject colours
function ColorPicker({ value, onSave }: { value: string; onSave: (c: string | null) => Promise<void> }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  async function save(c: string | null) {
    setBusy(c ?? "auto"); setErr(null);
    try { await onSave(c); } catch (e) { setErr(e instanceof Error ? e.message : String(e)); } finally { setBusy(null); }
  }
  return (
    <div>
      <div className="flex flex-wrap items-center gap-1.5" role="radiogroup" aria-label="เลือกสีวิชา">
        {SUBJECT_PALETTE.map((p) => (
          <button key={p.key} type="button" role="radio" aria-checked={value === p.key} title={p.label} aria-label={p.label} disabled={!!busy}
            onClick={() => save(p.key)}
            className={cn("sc-swatch grid h-8 w-8 place-items-center rounded-full border-2 transition hover:scale-110 focus:outline-none focus-visible:ring-2 focus-visible:ring-sage-400 disabled:opacity-60",
              `sc-${p.key}`, value === p.key && "ring-2 ring-ink-700 ring-offset-2 ring-offset-white")}>
            {busy === p.key ? <Loader2 size={13} className="animate-spin text-ink-700" /> : value === p.key ? <span className="sc-dot h-3 w-3 rounded-full" /> : null}
          </button>
        ))}
        <button type="button" disabled={!!busy} onClick={() => save(null)} className="btn-ghost ml-1 px-2.5 py-1 text-xs" title="กลับไปใช้สีที่ระบบตั้งให้">
          {busy === "auto" ? <Loader2 size={13} className="animate-spin" /> : <RotateCcw size={13} />} สีอัตโนมัติ
        </button>
      </div>
      {err && <p className="mt-2 text-xs text-rose-600">{err}</p>}
    </div>
  );
}

/** Colour key under the timetable: one swatch per subject on screen. Admins click a subject to change its colour. */
function SubjectLegend({ entries, colorOf, onSave }: {
  entries: Entry[]; colorOf: (id: string) => string; onSave?: (id: string, c: string | null) => Promise<void>;
}) {
  const [editing, setEditing] = useState<string | null>(null);
  const subjects = useMemo(() => {
    const m = new Map<string, string>();
    for (const e of entries) m.set(e.subject_id, e.subject_name);
    return [...m.entries()].map(([id, name]) => ({ id, name })).sort((a, b) => a.name.localeCompare(b.name, "th"));
  }, [entries]);
  useEffect(() => { if (editing && !subjects.some((s) => s.id === editing)) setEditing(null); }, [subjects, editing]);
  const cur = subjects.find((s) => s.id === editing);
  return (
    <div className="mt-2 border-t border-sage-100 px-2 pt-2 print:border-0">
      <div className="mb-1.5 flex flex-wrap items-center gap-x-2 text-[11px] font-semibold text-ink-500">
        <Palette size={13} className="text-ink-400" /> สีประจำวิชา
        {onSave && <span className="font-normal text-ink-400 print:hidden">· คลิกที่วิชาเพื่อเปลี่ยนสี</span>}
      </div>
      <div className="flex flex-wrap gap-1.5">
        {subjects.map((s) => {
          const Tag = onSave ? "button" : "span";
          return (
            <Tag key={s.id} {...(onSave ? { type: "button" as const, onClick: () => setEditing((x) => (x === s.id ? null : s.id)), "aria-expanded": editing === s.id } : {})}
              title={`${s.name} (${s.id})`}
              className={cn("sc-card inline-flex max-w-[220px] items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-semibold text-ink-800",
                `sc-${colorOf(s.id)}`, onSave && "cursor-pointer transition hover:shadow-glass", editing === s.id && "ring-2 ring-ink-700")}>
              <span className="sc-dot h-2.5 w-2.5 shrink-0 rounded-full" aria-hidden />
              <span className="truncate">{s.name}</span>
            </Tag>
          );
        })}
      </div>
      {onSave && cur && (
        <div className="mt-2 rounded-2xl border border-sage-100 bg-white/80 p-3 print:hidden">
          <div className="mb-2 flex items-center justify-between gap-2">
            <span className="text-xs font-semibold text-ink-700">สีของวิชา {cur.name} <span className="font-normal text-ink-400">({cur.id})</span></span>
            <button type="button" className="rounded-lg p-1 text-ink-400 hover:bg-sage-50 hover:text-ink-700" onClick={() => setEditing(null)} aria-label="ปิด"><X size={14} /></button>
          </div>
          <ColorPicker value={colorOf(cur.id)} onSave={(c) => onSave(cur.id, c)} />
        </div>
      )}
    </div>
  );
}
