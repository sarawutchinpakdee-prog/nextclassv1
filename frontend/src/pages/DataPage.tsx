import { motion } from "framer-motion";
import { Download, FileDown, Info, Search } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import ActivityTemplates from "../components/ActivityTemplates";
import JointLessons from "../components/JointLessons";
import PracticalLimit from "../components/PracticalLimit";
import TeacherAvailability from "../components/TeacherAvailability";
import { Card, CardHeader, ErrorBox, PageHeader, Spinner } from "../components/ui";
import { api } from "../lib/api";
import { usePerms } from "../lib/me";
import { DATASET_META, DATASET_ORDER, DAY_TH, ROOM_TYPE_TH, cn } from "../lib/meta";
import { useAsync } from "../lib/useAsync";

export default function DataPage() {
  const [params, setParams] = useSearchParams();
  const active = DATASET_ORDER.includes(params.get("ds") ?? "") ? params.get("ds")! : "teachers";
  const [q, setQ] = useState("");
  const [dlErr, setDlErr] = useState<string | null>(null);
  const [debounced, setDebounced] = useState("");
  useEffect(() => { const t = setTimeout(() => setDebounced(q), 250); return () => clearTimeout(t); }, [q]);
  useEffect(() => { setQ(""); setDebounced(""); }, [active]);

  const specs = useAsync(() => api.datasets(), []);
  const rows = useAsync(() => api.rows(active, debounced), [active, debounced]);
  const spec = specs.data?.find((s) => s.key === active);
  const perms = usePerms();
  const [teacherSel, setTeacherSel] = useState<string | null>(null);
  const isTeachers = active === "teachers";
  const isRooms = active === "rooms";
  const [roomSel, setRoomSel] = useState<string | null>(null);
  const isClasses = active === "classes";
  const [classSel, setClassSel] = useState<string | null>(null);
  const pickable = isTeachers || isRooms || isClasses;
  const pkOf = (r: Record<string, unknown>) => String(isRooms ? r.room_id : isClasses ? r.class_id : r.teacher_id);
  const sel = isRooms ? roomSel : isClasses ? classSel : teacherSel;

  return (
    <>
      <PageHeader title="จัดการข้อมูล" subtitle="ดูข้อมูลทั้ง 7 ชุดที่บันทึกอยู่ในฐานข้อมูล ค้นหา และส่งออกเป็น CSV"
        actions={<Link to="/import" className="btn-primary"><FileDown size={16} /> นำเข้าข้อมูล</Link>} />

      <div className="scrollbar-thin -mx-4 mb-4 overflow-x-auto px-4 sm:mx-0 sm:px-0">
        <div className="glass inline-flex gap-1 p-1.5">
          {DATASET_ORDER.map((k) => {
            const m = DATASET_META[k];
            const Icon = m.icon;
            const count = specs.data?.find((s) => s.key === k)?.count;
            return (
              <button key={k} onClick={() => setParams({ ds: k })}
                className={cn("relative flex items-center gap-2 whitespace-nowrap rounded-2xl px-3.5 py-2 text-sm font-semibold transition",
                  active === k ? "text-sage-800" : "text-ink-500 hover:text-ink-900")}>
                {active === k && <motion.span layoutId="ds-tab" className="absolute inset-0 rounded-2xl bg-sage-100" transition={{ type: "spring", bounce: 0.2, duration: 0.45 }} />}
                <Icon size={16} className="relative" />
                <span className="relative">{m.label}</span>
                {count !== undefined && <span className="relative rounded-full bg-white/80 px-1.5 text-[11px] tabular-nums text-ink-500">{count}</span>}
              </button>
            );
          })}
        </div>
      </div>

      <div className="grid gap-4 xl:grid-cols-4">
        <Card className="xl:col-span-3" key={active}>
          <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="relative w-full sm:max-w-xs">
              <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-ink-400" />
              <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="ค้นหาในทุกคอลัมน์..."
                className="w-full rounded-2xl border border-sage-100 bg-white/80 py-2.5 pl-9 pr-3 text-sm outline-none transition focus:border-sage-300 focus:ring-2 focus:ring-sage-100" />
            </div>
            <div className="flex items-center gap-3">
              <span className="text-xs text-ink-500">{rows.data ? `${rows.data.total} แถว` : ""}</span>
              <button onClick={() => { setDlErr(null); void api.datasetExport(active).catch((e) => setDlErr(e.message)); }} className="btn-ghost" title={dlErr ?? undefined}><Download size={16} /> {dlErr ? "ส่งออกไม่สำเร็จ" : "ส่งออก CSV"}</button>
            </div>
          </div>
          {rows.error ? <ErrorBox message={rows.error} onRetry={rows.reload} /> : rows.loading && !rows.data ? <Spinner /> : spec && rows.data && (
            rows.data.rows.length === 0 ? (
              <div className="grid place-items-center gap-2 rounded-2xl border border-dashed border-sage-200 py-16 text-sm text-ink-400">
                {debounced ? "ไม่พบข้อมูลที่ค้นหา" : <>ยังไม่มีข้อมูล <Link to="/import" className="font-semibold text-sage-700 hover:underline">นำเข้า {spec.filename}</Link></>}
              </div>
            ) : (
              <div className="scrollbar-thin overflow-x-auto rounded-2xl border border-sage-100">
                <table className="w-full min-w-[640px] text-left text-sm">
                  <thead className="bg-sage-50/80 text-xs text-ink-500">
                    <tr>{spec.columns.map((c) => <th key={c.name} className="whitespace-nowrap px-3 py-2.5 font-semibold">{c.name}</th>)}</tr>
                  </thead>
                  <tbody className="divide-y divide-sage-50 bg-white/60">
                    {rows.data.rows.map((r, i) => (
                      <tr key={String(r[spec.primary_key] ?? i)}
                        onClick={pickable ? () => (isRooms ? setRoomSel(pkOf(r)) : isClasses ? setClassSel(pkOf(r)) : setTeacherSel(pkOf(r))) : undefined}
                        title={isClasses ? "คลิกเพื่อตั้งเงื่อนไขกลุ่มเรียน" : isRooms ? "คลิกเพื่อกำหนดเวลาเปิด/ปิดห้อง" : isTeachers ? "คลิกเพื่อกำหนดเวลาที่ไม่ว่าง" : undefined}
                        className={cn("transition hover:bg-sage-50/60", pickable && "cursor-pointer",
                          pickable && sel === pkOf(r) && "bg-sage-100/70")}>
                        {spec.columns.map((c) => <td key={c.name} className={cn("whitespace-nowrap px-3 py-2", c.name === spec.primary_key && "font-semibold text-ink-900")}>{fmt(c.name, r[c.name])}</td>)}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )
          )}
          {isTeachers && rows.data && rows.data.rows.length > 0 && !teacherSel && (
            <p className="mt-3 text-xs text-ink-500">คลิกแถวครูเพื่อกำหนดคาบที่ครูไม่ว่างด้วยตาราง (ไม่ต้องเขียน constraints.csv เอง)</p>
          )}
          {isRooms && rows.data && rows.data.rows.length > 0 && !roomSel && (
            <p className="mt-3 text-xs text-ink-500">คลิกแถวห้องเพื่อกำหนดคาบที่ปิดห้อง (ซ่อมแซม/ไม่ใช้งาน) หรือปิดทั้งสัปดาห์ — ตัวจัดตารางจะไม่ใช้ห้องในคาบที่ปิด</p>
          )}
          {active === "teaching_assignments" && <JointLessons isAdmin={perms.isAdmin} onChanged={() => { void rows.reload(); }} />}
          {isClasses && <PracticalLimit groupId={classSel} isAdmin={perms.isAdmin}
            groupName={rows.data?.rows.find((r) => String(r.class_id) === classSel)?.name as string | undefined} />}
          {isRooms && roomSel && <TeacherAvailability kind="room" teacherId={roomSel} isAdmin={perms.isAdmin} />}
          {isTeachers && teacherSel && <TeacherAvailability teacherId={teacherSel} isAdmin={perms.isAdmin} />}
          {active === "constraints" && <ActivityTemplates isAdmin={perms.isAdmin} onChanged={() => { void rows.reload(); void specs.reload(); }} />}
        </Card>

        <Card delay={0.05}>
          <CardHeader icon={Info} title={spec?.filename ?? ""} subtitle={spec?.description} />
          <ul className="space-y-2.5">
            {spec?.columns.map((c) => (
              <li key={c.name} className="text-xs">
                <div className="flex flex-wrap items-center gap-1.5">
                  <code className="rounded-lg bg-sage-50 px-1.5 py-0.5 font-semibold text-ink-900">{c.name}</code>
                  <span className="text-ink-400">{c.type}</span>
                  {c.required && <span className="chip bg-rose-50 px-1.5 text-[10px] text-rose-600">จำเป็น</span>}
                  {c.references && <span className="chip bg-sky-50 px-1.5 text-[10px] text-sky-700">→ {c.references}</span>}
                </div>
                <div className="mt-0.5 text-ink-500">{c.description}{c.min != null && ` (${c.min}–${c.max})`}</div>
                {c.enum.length > 0 && <div className="mt-0.5 text-ink-400">{c.enum.join(" · ")}</div>}
              </li>
            ))}
          </ul>
          {spec && <a href={api.templateUrl(spec.key)} className="btn-ghost mt-4 w-full"><Download size={16} /> Template</a>}
        </Card>
      </div>
    </>
  );
}

function fmt(col: string, v: unknown): string {
  if (v === null || v === undefined || v === "") return "—";
  if (col === "day") return `${DAY_TH[String(v)] ?? ""} ${v}`;
  if (col === "room_type") return ROOM_TYPE_TH[String(v)] ?? String(v);
  return String(v);
}
