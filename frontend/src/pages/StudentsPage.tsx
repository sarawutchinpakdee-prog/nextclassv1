import { AlertTriangle, CheckCircle2, Download, FileUp, GraduationCap, Loader2, Search, ShieldCheck, Users } from "lucide-react";
import { useRef, useState } from "react";
import { EmptyState } from "../components/states";
import { Card, CardHeader, PageHeader, Spinner, Toast } from "../components/ui";
import { api, type StudentCheck, type StudentTimetable } from "../lib/api";
import { cn } from "../lib/meta";
import { useAsync } from "../lib/useAsync";

const DAY_TH: Record<string, string> = { MON: "จันทร์", TUE: "อังคาร", WED: "พุธ", THU: "พฤหัสบดี", FRI: "ศุกร์", SAT: "เสาร์", SUN: "อาทิตย์" };

/** Individual students (optional): who studies what, extra subjects taken with another group,
 *  and a check that no student has to be in two lessons at once. */
export default function StudentsPage() {
  const [q, setQ] = useState("");
  const list = useAsync(() => api.students(q), [q]);
  const [files, setFiles] = useState<File[]>([]);
  const [check, setCheck] = useState<StudentCheck | null>(null);
  const [busy, setBusy] = useState<"check" | "import" | "sample" | null>(null);
  const [sel, setSel] = useState<StudentTimetable | null>(null);
  const [toast, setToast] = useState<{ kind: "success" | "error"; message: string } | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const err = (e: unknown) => setToast({ kind: "error", message: e instanceof Error ? e.message : String(e) });

  async function pick(fs: File[]) {
    setFiles(fs);
    setCheck(null);
    if (!fs.length) return;
    setBusy("check");
    try { setCheck(await api.studentsCheck(fs)); } catch (e) { err(e); } finally { setBusy(null); }
  }
  async function loadSample(size: "small" | "medium" | "large") {
    setBusy("sample");
    try { await pick(await Promise.all([api.studentSample(size, "students"), api.studentSample(size, "enrollments")])); }
    catch (e) { err(e); setBusy(null); }
  }
  async function save() {
    setBusy("import");
    try {
      const r = await api.studentsImport(files);
      setToast({ kind: r.committed ? "success" : "error", message: r.message });
      setCheck(r);
      if (r.committed) { setFiles([]); void list.reload(); }
    } catch (e) { err(e); } finally { setBusy(null); }
  }
  async function open(id: string) {
    try { setSel(await api.studentTimetable(id)); } catch (e) { err(e); }
  }

  const d = list.data;
  return (
    <>
      <PageHeader title="นักเรียนรายบุคคล" subtitle="รายชื่อนักเรียน การลงทะเบียนเรียนร่วมกับกลุ่มอื่น (เรียนเพิ่ม/เรียนซ้ำ) และตรวจว่านักเรียนคนใดมีคาบเรียนซ้อนกัน" />

      <div className="grid gap-4 lg:grid-cols-3">
        <Card>
          <CardHeader icon={FileUp} title="นำเข้ารายชื่อนักเรียน" subtitle="students.csv (student_id, name, class_id) · enrollments.csv (student_id, subject_id, section_class_id)" />
          <div className="rounded-2xl border-2 border-dashed border-sage-200 p-5 text-center text-sm text-ink-500">
            <button className="btn-ghost" onClick={() => input.current?.click()} disabled={!!busy}><FileUp size={16} /> เลือกไฟล์ CSV / Excel / JSON</button>
            <input ref={input} type="file" multiple hidden accept=".csv,.xlsx,.xlsm,.json"
              onChange={(e) => { if (e.target.files) void pick(Array.from(e.target.files)); e.target.value = ""; }} />
            {files.length > 0 && <div className="mt-2 text-xs">{files.map((f) => f.name).join(", ")}</div>}
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-ink-500">
            ตัวอย่าง:
            {(["small", "medium", "large"] as const).map((s) => (
              <button key={s} className="btn-ghost px-2 py-1 text-xs" onClick={() => loadSample(s)} disabled={!!busy}>{{ small: "เล็ก", medium: "กลาง", large: "ใหญ่" }[s]}</button>
            ))}
          </div>
          {busy === "check" || busy === "sample" ? <div className="mt-3"><Spinner label="กำลังตรวจสอบ..." /></div> : check && (
            <div className="mt-3 space-y-2 text-sm">
              <div className={cn("rounded-xl px-3 py-2", check.ok ? "bg-sage-50 text-sage-800" : "bg-rose-50 text-rose-700")}>
                {check.ok ? <CheckCircle2 size={14} className="mr-1 inline" /> : <AlertTriangle size={14} className="mr-1 inline" />}
                พรีวิว: นักเรียน {check.students} คน · ลงทะเบียนเพิ่ม {check.enrollments} รายการ · ผิดพลาด {check.errors} · คำเตือน {check.warnings}
              </div>
              {check.issues.slice(0, 8).map((i, k) => (
                <div key={k} className={cn("text-xs", i.severity === "error" ? "text-rose-700" : "text-amber-700")}>{i.file} แถว {i.row}: {i.message}</div>
              ))}
              <button className="btn-primary w-full" onClick={save} disabled={!check.ok || !!busy}>
                {busy === "import" ? <Loader2 size={16} className="animate-spin" /> : <ShieldCheck size={16} />} บันทึก
              </button>
            </div>
          )}
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader icon={Users} title="รายชื่อนักเรียน"
            subtitle={d ? `ทั้งหมด ${d.total} คน · ลงทะเบียนเรียนร่วมกลุ่มอื่น ${d.with_enrollments} คน · มีคาบซ้อน ${d.students_with_clashes} คน` : undefined} />
          <label className="relative mb-3 block">
            <Search size={15} className="absolute left-3 top-2.5 text-ink-400" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="ค้นหารหัส ชื่อ หรือกลุ่มเรียน" className="w-full rounded-xl border border-sage-100 bg-white py-2 pl-9 pr-3 text-sm" />
          </label>
          {list.loading && !d ? <Spinner /> : !d?.total ? (
            <EmptyState icon={GraduationCap} title="ยังไม่มีข้อมูลนักเรียนรายบุคคล" body="ข้อมูลนี้ไม่บังคับ — ระบบจัดตารางตามกลุ่มเรียนได้อยู่แล้ว นำเข้าเมื่อต้องการดูตารางรายคนหรือมีนักเรียนเรียนร่วมกลุ่มอื่น" className="border-0 bg-transparent shadow-none" />
          ) : (
            <div className="max-h-[420px] overflow-auto">
              <table className="w-full text-sm">
                <thead className="text-left text-xs text-ink-500"><tr><th className="py-1">รหัส</th><th>ชื่อ</th><th>กลุ่ม</th><th>คาบ/สัปดาห์</th><th>เรียนเพิ่ม</th><th>คาบซ้อน</th></tr></thead>
                <tbody>
                  {d.students.map((s) => (
                    <tr key={s.student_id} className="cursor-pointer border-t border-sage-50 hover:bg-sage-50/60" onClick={() => open(s.student_id)}>
                      <td className="py-1.5 font-mono text-xs">{s.student_id}</td><td>{s.name}</td><td>{s.class_name}</td>
                      <td className="tabular-nums">{s.periods}</td><td className="tabular-nums">{s.extra_subjects || "-"}</td>
                      <td>{s.clashes ? <span className="chip bg-rose-50 text-rose-700">{s.clashes} จุด</span> : <span className="chip bg-sage-50 text-sage-800">ไม่ซ้อน</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      </div>

      {sel && (
        <Card className="mt-4">
          <CardHeader icon={GraduationCap} title={`${sel.student.student_id} ${sel.student.name}`} subtitle={`กลุ่ม ${sel.student.class_name}${sel.enrollments.length ? ` · เรียนร่วมกลุ่มอื่น ${sel.enrollments.length} วิชา` : ""}`}
            action={<button className="btn-ghost px-2.5 py-1.5 text-xs" onClick={() => api.studentTimetableCsv(sel.student.student_id).catch(err)}><Download size={14} /> CSV</button>} />
          {sel.run_id == null ? <p className="text-sm text-ink-500">ยังไม่มีตารางปัจจุบัน — สร้างตารางและกด “ใช้เป็นตารางปัจจุบัน” ก่อน</p> : (
            <>
              {sel.clashes.length > 0 ? (
                <div className="mb-3 rounded-xl bg-rose-50 px-3 py-2 text-sm text-rose-700">
                  <AlertTriangle size={14} className="mr-1 inline" /> คาบซ้อน {sel.clashes.length} จุด: {sel.clashes.map((c) => `${DAY_TH[c.day] ?? c.day} คาบ ${c.period} (${c.lessons.join(" / ")})`).join(" · ")}
                  <div className="mt-1 text-xs">แนะนำ: ให้นักเรียนเลือกกลุ่มอื่นที่เปิดสอนวิชานี้ หรือย้ายคาบด้วย “แก้ไขด้วยมือ” ในหน้าตารางเรียน</div>
                </div>
              ) : <div className="mb-3 rounded-xl bg-sage-50 px-3 py-2 text-sm text-sage-800"><CheckCircle2 size={14} className="mr-1 inline" /> ไม่มีคาบเรียนซ้อนกัน</div>}
              <div className="max-h-[420px] overflow-auto">
                <table className="w-full text-sm">
                  <thead className="text-left text-xs text-ink-500"><tr><th className="py-1">วัน</th><th>คาบ</th><th>เวลา</th><th>วิชา</th><th>เรียนกับกลุ่ม</th><th>ครู</th><th>ห้อง</th></tr></thead>
                  <tbody>
                    {sel.entries.map((e, k) => (
                      <tr key={k} className={cn("border-t border-sage-50", e.source === "enrolled" && "bg-sky-50/60")}>
                        <td className="py-1.5">{DAY_TH[e.day] ?? e.day}</td><td className="tabular-nums">{e.period}</td><td className="tabular-nums text-xs">{e.start_time}–{e.end_time}</td>
                        <td>{e.subject_id} {e.subject_name}</td><td>{e.class_name}{e.source === "enrolled" && <span className="chip ml-1 bg-sky-100 text-sky-700">ลงทะเบียนเพิ่ม</span>}</td>
                        <td>{e.teacher_name}</td><td>{e.room_name}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </Card>
      )}
      {toast && <Toast kind={toast.kind} message={toast.message} onClose={() => setToast(null)} />}
    </>
  );
}
