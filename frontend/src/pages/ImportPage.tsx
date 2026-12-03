import { AnimatePresence, motion } from "framer-motion";
import { CheckCircle2, Download, FileSpreadsheet, FileWarning, FlaskConical, Loader2, ShieldCheck, Table2, Trash2, UploadCloud, Wand2, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import AutofixPanel from "../components/AutofixPanel";
import ReportView from "../components/ReportView";
import { Card, CardHeader, ErrorBox, PageHeader, Spinner, Toast } from "../components/ui";
import { api, type SampleVariant } from "../lib/api";
import { DATASET_META, cn } from "../lib/meta";
import type { AutofixResult, DatasetInfo, FixEdit, ValidationReport } from "../lib/types";
import { useAsync } from "../lib/useAsync";

// Phase 5: flexible recognition — same rules as the backend (app/csv_specs.py). Order matters.
const NAME_KEYWORDS: [string, string[]][] = [
  ["teaching_assignments", ["teaching_assignment", "assignment", "assign", "workload", "มอบหมาย", "การสอน", "ภาระสอน"]],
  ["constraints", ["constraint", "rule", "restriction", "เงื่อนไข", "ข้อจำกัด", "ข้อกำหนด"]],
  ["timeslots", ["timeslot", "time_slot", "slot", "period", "schedule_time", "คาบ", "ช่วงเวลา", "เวลาเรียน"]],
  ["subjects", ["subject", "course", "วิชา"]],
  ["rooms", ["classroom", "room", "ห้อง"]],
  ["classes", ["class", "group", "section", "กลุ่มเรียน", "กลุ่ม", "ชั้นเรียน", "ชั้น", "นักเรียน"]],
  ["teachers", ["teacher", "instructor", "staff", "lecturer", "ครู", "อาจารย์", "ผู้สอน"]],
];
const NOISE = /(?:^|_)(?:v\d+|ver\d*|version\d*|final|copy|new|old|data|dataset|export|import|list|ข้อมูล|ไฟล์|สำเนา|\d+)(?=_|$)/g;

function matchByName(name: string, specs: DatasetInfo[]): string | null {
  const stem = name.toLowerCase().replace(/\.(csv|txt)$/, "").replace(/[\s\-.()[\]]+/g, "_").replace(/^_+|_+$/g, "")
    .replace(NOISE, "").replace(/^_+|_+$/g, "");
  if (specs.some((s) => s.key === stem)) return stem;
  return NAME_KEYWORDS.find(([, words]) => words.some((w) => stem.includes(w)))?.[0] ?? null;
}

function matchByHeaders(firstLine: string, specs: DatasetInfo[]): string | null {
  const sep = [",", ";", "\t", "|"].find((c) => firstLine.includes(c));
  if (!sep) return null;
  const hs = new Set(firstLine.split(sep).map((h) => h.replace(/^\uFEFF/, "").trim().toLowerCase().replace(/[\s-]+/g, "_")).filter(Boolean));
  let best: string | null = null, score = 0, tie = false;
  for (const s of specs) {
    const cols = s.columns.map((c) => c.name);
    const sc = (cols.filter((c) => hs.has(c)).length + (hs.has(s.primary_key) ? 1 : 0)) / (cols.length + 1);
    if (sc > score) { best = s.key; score = sc; tie = false; } else if (sc === score && sc > 0) tie = true;
  }
  return best && !tie && score >= 0.5 ? best : null;
}

/** A finished timetable (group/day/period/subject/teacher/room per row) is an output, not one of the 7 inputs. */
const SCHEDULE = "__schedule__";
function looksLikeSchedule(firstLine: string): boolean {
  const sep = [",", ";", "\t", "|"].find((c) => firstLine.includes(c));
  if (!sep) return false;
  const hs = new Set(firstLine.split(sep).map((h) => h.replace(/^\uFEFF/, "").trim().toLowerCase().replace(/[\s-]+/g, "_")));
  const any = (xs: string[]) => xs.some((x) => hs.has(x));
  return any(["period", "คาบ", "timeslot_id", "slot_id", "time_slot"]) && any(["subject_id", "subject", "วิชา"])
    && any(["teacher_id", "teacher", "ครู"]) && any(["room_id", "room", "ห้อง"]) && any(["group_id", "class_id", "group", "class", "กลุ่ม"]);
}

const REGISTER = "__register__";
const TEACH = "__teach__";
function looksLikeTeach(firstLine: string): boolean {
  const sep = [",", ";", "\t", "|"].find((c) => firstLine.includes(c));
  if (!sep) return false;
  const hs = new Set(firstLine.split(sep).map((h) => h.replace(/^\uFEFF/, "").trim().toLowerCase().replace(/[\s-]+/g, "_")).filter(Boolean));
  return hs.has("teacher_id") && hs.has("subject_id") && !hs.has("teacher_name") && hs.size <= 3;
}
function looksLikeRegistration(firstLine: string): boolean {
  const sep = [",", ";", "\t", "|"].find((c) => firstLine.includes(c));
  if (!sep) return false;
  const hs = new Set(firstLine.split(sep).map((h) => h.replace(/^\uFEFF/, "").trim().toLowerCase().replace(/[\s-]+/g, "_")).filter(Boolean));
  // same rule as the backend adapter: group + subject, plus at most one unknown column; the per-group hours and credit
  // columns (theory_hours / practice_hours / credit ...) are allowed on top
  const known = new Set(["group_id", "class_id", "subject_id", "theory", "practice", "theory_hours", "practice_hours", "credit", "credits"]);
  const other = [...hs].filter((h) => !known.has(h));
  return (hs.has("group_id") || hs.has("class_id")) && hs.has("subject_id") && !hs.has("teacher_id")
    && !hs.has("subject_name") && !hs.has("group_name") && other.length <= 1;
}
const NOT_INPUT: Record<string, { title: string; text: string }> = {
  [TEACH]: { title: "รายการครู–วิชาที่สอน (teach)",
    text: "ใช้คู่กับไฟล์ลงทะเบียน register (กลุ่มเรียน–วิชา) — วางทั้งสองไฟล์พร้อมไฟล์ teacher/subject/room/student_group/timeslot แล้วระบบจะแปลงให้อัตโนมัติ" },
  [SCHEDULE]: { title: "ตารางสอนที่จัดเสร็จแล้ว",
    text: "1 แถว = 1 คาบ (กลุ่ม · คาบ/timeslot · วิชา · ครู · ห้อง) เป็นผลลัพธ์ ไม่ใช่ข้อมูลนำเข้า 7 ชุด — Next Class รับข้อมูลต้นทางแล้วจัดตารางให้เอง ไฟล์นี้จะไม่ถูกนำเข้า" },
  [REGISTER]: { title: "รายการลงทะเบียน (กลุ่มเรียน–วิชา)",
    text: "เป็นเพียงส่วนหนึ่งของ \"การมอบหมายการสอน\" (teaching_assignments) ยังขาด assignment_id, teacher_id (ครูผู้สอน) และ periods_per_week (คาบ/สัปดาห์) — วางคู่กับไฟล์ teach (teacher_id, subject_id) และไฟล์ข้อมูลอื่นของชุดเดียวกันเพื่อแปลงอัตโนมัติ หรือเพิ่ม 3 คอลัมน์นี้เอง" },
};

async function detectDataset(f: File, specs: DatasetInfo[]): Promise<string | null> {
  try {
    const head = await f.slice(0, 4096).text();
    const first = head.split(/\r?\n/)[0] ?? "";
    const byHead = matchByHeaders(first, specs);
    if (byHead) return byHead;
    if (looksLikeSchedule(first)) return SCHEDULE;
    if (looksLikeRegistration(first)) return REGISTER;
    if (looksLikeTeach(first)) return TEACH;
  } catch { /* fall back to the name */ }
  return matchByName(f.name, specs);
}

/** Phase 5: collect files from a drop — plain files, and CSVs inside dropped folders (Explorer/Finder). */
async function filesFromDrop(dt: DataTransfer): Promise<File[]> {
  const entries = Array.from(dt.items || [])
    .map((it) => (it.kind === "file" && "webkitGetAsEntry" in it ? it.webkitGetAsEntry() : null))
    .filter((e): e is FileSystemEntry => !!e);
  if (!entries.some((e) => e.isDirectory)) return Array.from(dt.files);
  const out: File[] = [];
  const walk = async (e: FileSystemEntry, depth: number): Promise<void> => {
    if (e.isFile) {
      out.push(await new Promise<File>((res, rej) => (e as FileSystemFileEntry).file(res, rej)));
    } else if (e.isDirectory && depth < 3) {
      const reader = (e as FileSystemDirectoryEntry).createReader();
      let batch: FileSystemEntry[];
      do {
        batch = await new Promise<FileSystemEntry[]>((res, rej) => reader.readEntries(res, rej));
        for (const c of batch) await walk(c, depth + 1);
      } while (batch.length);
    }
  };
  for (const e of entries) await walk(e, 0);
  return out;
}

export default function ImportPage() {
  const specs = useAsync(() => api.datasets(), []);
  const [files, setFiles] = useState<File[]>([]);
  const [drag, setDrag] = useState(false);
  const [busy, setBusy] = useState<"validate" | "import" | "demo" | "fix" | null>(null);
  const [report, setReport] = useState<ValidationReport | null>(null);
  const [fixed, setFixed] = useState<AutofixResult | null>(null);
  const [editorOpen, setEditorOpen] = useState(false);
  const [toast, setToast] = useState<{ kind: "success" | "error"; message: string } | null>(null);
  const input = useRef<HTMLInputElement>(null);

  // Phase 5: dataset type per file — detected from header row / file name, changeable by the user
  const [types, setTypes] = useState<Map<File, string | null>>(new Map());
  useEffect(() => {
    if (!specs.data) return;
    const todo = files.filter((f) => !types.has(f));
    if (!todo.length) return;
    let alive = true;
    void Promise.all(todo.map(async (f) => [f, await detectDataset(f, specs.data!)] as const)).then((pairs) => {
      if (alive) setTypes((prev) => { const m = new Map(prev); pairs.forEach(([f, k]) => { if (!m.has(f)) m.set(f, k); }); return m; });
    });
    return () => { alive = false; };
  }, [files, specs.data, types]);

  const byKey = useMemo(() => {
    const m: Record<string, File> = {};
    const unknown: File[] = [];
    const dup: string[] = [];
    const schedules: File[] = [];
    for (const f of files) {
      if (!types.has(f)) continue;
      const k = types.get(f);
      if (k && NOT_INPUT[k]) schedules.push(f);
      else if (!k) unknown.push(f);
      else { if (m[k]) dup.push(k); m[k] = f; }
    }
    // Phase 5: competition-style set (teacher/subject/room/student_group/timeslot + teach + register):
    // the backend converts it to the 7 datasets, so every file is sent as it is.
    const competition = files.some((f) => types.get(f) === TEACH) && files.some((f) => types.get(f) === REGISTER);
    return { m, unknown, dup, schedules, competition, pending: files.some((f) => !types.has(f)) };
  }, [files, types]);

  /** Files sent to the API carry the canonical name (teachers.csv ...), so the backend never has to guess. */
  function uploadSet(): File[] {
    if (byKey.competition) return files.filter((f) => types.get(f) !== SCHEDULE);
    return Object.entries(byKey.m).map(([k, f]) => {
      const name = specs.data?.find((s) => s.key === k)?.filename ?? `${k}.csv`;
      return f.name === name ? f : new File([f], name, { type: f.type || "text/csv" });
    });
  }

  async function addFiles(list: FileList | File[]) {
    const all = Array.from(list);
    if (!all.length) {
      setToast({ kind: "error", message: "ไม่ได้รับไฟล์ — ถ้าลากมาจากไฟล์ .zip ให้แตกไฟล์ (Extract) ก่อน หรือกดคลิกเพื่อเลือกไฟล์" });
      return;
    }
    const isCsv = (f: File) => /\.(csv|txt)$/i.test(f.name) || f.type.includes("csv");
    const isConvertible = (f: File) => /\.(xlsx|xlsm|json)$/i.test(f.name);
    let incoming = all.filter(isCsv);
    const toConvert = all.filter(isConvertible);
    const skipped = all.filter((f) => !isCsv(f) && !isConvertible(f)).map((f) => f.name);
    if (skipped.length) {
      setToast({ kind: "error", message: `รับไฟล์ .csv, .xlsx และ .json เท่านั้น — ข้าม: ${skipped.slice(0, 4).join(", ")}${skipped.length > 4 ? " …" : ""}`
        + (skipped.some((n) => /\.xls$/i.test(n)) ? " (ไฟล์ .xls รุ่นเก่า ให้ Save As เป็น .xlsx ก่อน)" : "") });
    }
    if (toConvert.length) {
      // Excel / JSON: the server turns each sheet (or list) into a CSV; from here on they are ordinary CSV files
      try {
        const r = await api.convertFiles(toConvert);
        incoming = [...incoming, ...r.files.map((x) => new File([x.content], x.filename, { type: "text/csv" }))];
        setToast({ kind: "success", message: `แปลง ${toConvert.map((f) => f.name).join(", ")} เป็น ${r.files.length} ชุดข้อมูลแล้ว — กด “ตรวจสอบ” ต่อได้เลย` });
      } catch (e) {
        setToast({ kind: "error", message: e instanceof Error ? e.message : String(e) });
      }
    }
    if (!incoming.length) return;
    setFiles((prev) => {
      const names = new Set(incoming.map((f) => f.name.toLowerCase()));
      return [...prev.filter((f) => !names.has(f.name.toLowerCase())), ...incoming];
    });
    setReport(null);
    setFixed(null);
  }

  async function onDrop(dt: DataTransfer) {
    setDrag(false);
    try { await addFiles(await filesFromDrop(dt)); } catch { await addFiles(Array.from(dt.files)); }
  }
  const dropRef = useRef(onDrop);
  dropRef.current = onDrop;
  // Phase 5: accept a drop anywhere on the page (and stop the browser from opening the file instead)
  useEffect(() => {
    const over = (e: DragEvent) => { if (e.dataTransfer?.types.includes("Files")) { e.preventDefault(); setDrag(true); } };
    const drop = (e: DragEvent) => { if (e.dataTransfer?.types.includes("Files")) { e.preventDefault(); void dropRef.current(e.dataTransfer); } };
    const leave = (e: DragEvent) => { if (!e.relatedTarget) setDrag(false); };
    window.addEventListener("dragover", over);
    window.addEventListener("drop", drop);
    window.addEventListener("dragleave", leave);
    return () => { window.removeEventListener("dragover", over); window.removeEventListener("drop", drop); window.removeEventListener("dragleave", leave); };
  }, []);

  async function run(kind: "validate" | "import") {
    if (!byKey.competition && !Object.keys(byKey.m).length) return;
    setBusy(kind);
    try {
      if (kind === "validate") {
        setReport(await api.validateFiles(uploadSet()));
      } else {
        const r = await api.importFiles(uploadSet());
        setReport(r.report);
        setToast({ kind: r.committed ? "success" : "error", message: r.message });
        if (r.committed) { setFiles([]); void specs.reload(); }
      }
    } catch (e) {
      setToast({ kind: "error", message: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(null);
    }
  }

  /** Repair what is clear, then put the repaired files in place of the selected ones (nothing is saved yet). */
  async function autofix() {
    setBusy("fix");
    try {
      const r = await api.autofixFiles(uploadSet());
      applyResult(r, fixed);
      setToast(r.fixes.length || r.report.ok
        ? { kind: "success", message: `แก้อัตโนมัติ ${r.fixes.length} จุด · ข้อผิดพลาด ${r.before.errors} → ${r.report.summary.errors}`
            + (r.report.ok ? " — พร้อมนำเข้า" : " — ที่เหลือกด “แก้เอง” ได้") }
        : { kind: "success", message: "ไม่มีจุดที่แก้อัตโนมัติได้เพิ่มแล้ว — ที่เหลือกดปุ่ม “แก้เอง” ในรายการได้เลย" });
    } catch (e) {
      setToast({ kind: "error", message: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(null);
    }
  }

  /** Put repaired files in place of the selected ones; changes made earlier stay listed. */
  function applyResult(r: AutofixResult, prev: AutofixResult | null) {
    setTypes(new Map());
    setFiles(r.files.map((x) => new File([x.content], x.filename, { type: "text/csv" })));
    setReport(r.report);
    setFixed(prev ? { ...r, fixes: [...prev.fixes, ...r.fixes], before: prev.before } : r);
  }

  /** Open the editor for every file: the files are converted/checked first (no edits), so every row can be changed. */
  async function openEditor() {
    setBusy("fix");
    try {
      const r = await api.editFiles(uploadSet(), []);
      applyResult(r, fixed);
      setEditorOpen(true);
    } catch (e) {
      setToast({ kind: "error", message: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(null);
    }
  }

  /** A person's own fixes from the "แก้เอง" dialog; errors are re-checked right away. */
  async function manualEdit(edits: FixEdit[]) {
    const r = await api.editFiles(uploadSet(), edits);
    applyResult(r, fixed);
    setToast({ kind: "success", message: `แก้แล้ว ${r.fixes.length} จุด · เหลือข้อผิดพลาด ${r.report.summary.errors} รายการ`
      + (r.report.ok ? " — พร้อมนำเข้า" : "") });
  }

  async function loadDemo(variant: SampleVariant) {
    if (!specs.data) return;
    setBusy("demo");
    try {
      const fs = await Promise.all(specs.data.map((s) => api.sampleFile(variant, s.key, s.filename)));
      setFiles(fs);
      setFixed(null);
      setReport(await api.validateFiles(fs));
    } catch (e) {
      setToast({ kind: "error", message: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(null);
    }
  }

  if (specs.loading && !specs.data) return <Spinner />;
  if (specs.error) return <ErrorBox message={specs.error} onRetry={specs.reload} />;

  return (
    <>
      <PageHeader title="นำเข้าข้อมูล" subtitle="อัปโหลดได้ทีละไฟล์หรือครบ 7 ไฟล์ ระบบตรวจสอบกับข้อมูลเดิมก่อนบันทึก และจะไม่บันทึกเลยหากพบข้อผิดพลาด"
        actions={<>
          <button className="btn-ghost" onClick={() => loadDemo("clean")} disabled={!!busy}><FileSpreadsheet size={16} /> ไฟล์ตัวอย่าง</button>
          <button className="btn-ghost" onClick={() => loadDemo("with_errors")} disabled={!!busy}><FlaskConical size={16} /> ทดสอบไฟล์ที่มีข้อผิดพลาด</button>
          <select className="btn-ghost" value="" disabled={!!busy} aria-label="ชุดข้อมูลตัวอย่างตามขนาด"
            onChange={(e) => { const v = e.target.value as SampleVariant; if (v) void loadDemo(v); }}>
            <option value="">ชุดข้อมูลตัวอย่างตามขนาด…</option>
            <option value="small">เล็ก — 3 กลุ่ม · 81 คาบ</option>
            <option value="medium">กลาง — 10 กลุ่ม · 270 คาบ</option>
            <option value="large">ใหญ่ — 30 กลุ่ม · 810 คาบ</option>
          </select>
          <a className="btn-ghost" href={api.sampleWorkbookUrl("template")} download><FileSpreadsheet size={16} /> แม่แบบ Excel</a>
        </>} />

      <div className="grid gap-4 lg:grid-cols-5">
        <Card className="lg:col-span-2">
          <div
            onClick={() => input.current?.click()}
            role="button" tabIndex={0} onKeyDown={(e) => e.key === "Enter" && input.current?.click()}
            className={cn("grid cursor-pointer place-items-center rounded-3xl border-2 border-dashed px-6 py-12 text-center transition",
              drag ? "border-sage-500 bg-sage-50" : "border-sage-200 bg-white/50 hover:border-sage-400 hover:bg-white/80")}
          >
            <motion.div animate={{ y: drag ? -6 : 0 }} className="grid h-14 w-14 place-items-center rounded-2xl bg-sage-100 text-sage-700">
              <UploadCloud size={26} />
            </motion.div>
            <div className="mt-4 text-sm font-bold text-ink-900">ลากไฟล์ CSV / Excel / JSON มาวาง หรือคลิกเพื่อเลือก</div>
            <div className="mt-1 text-xs text-ink-500">รองรับ UTF-8 และ Windows-874 (ภาษาไทยจาก Excel) · ไม่เกิน 5 MB ต่อไฟล์</div>
            <input ref={input} type="file" accept=".csv,text/csv,.xlsx,.xlsm,.json,application/json" multiple hidden onChange={(e) => { if (e.target.files) void addFiles(Array.from(e.target.files)); e.target.value = ""; }} />
          </div>

          <div className="mt-5 flex flex-wrap gap-2">
            <button className="btn-ghost flex-1" onClick={() => run("validate")} disabled={!(byKey.competition || Object.keys(byKey.m).length) || byKey.pending || !!busy}>
              {busy === "validate" ? <Loader2 size={16} className="animate-spin" /> : <ShieldCheck size={16} />} ตรวจสอบ
            </button>
            <button className="btn-primary flex-1" onClick={() => run("import")} disabled={!(byKey.competition || Object.keys(byKey.m).length) || byKey.pending || (!byKey.competition && byKey.dup.length > 0) || !!busy}>
              {busy === "import" ? <Loader2 size={16} className="animate-spin" /> : <CheckCircle2 size={16} />} นำเข้า
            </button>
            {files.length > 0 && (
              <button className="btn-ghost" onClick={openEditor} disabled={byKey.pending || !!busy} title="ดูและแก้ข้อมูลของทุกไฟล์ก่อนนำเข้า">
                {busy === "fix" ? <Loader2 size={16} className="animate-spin" /> : <Table2 size={16} />} แก้ไขข้อมูล
              </button>
            )}
            {files.length > 0 && (
              <button className="btn-danger" onClick={() => { setFiles([]); setReport(null); setFixed(null); setEditorOpen(false); }} disabled={!!busy} aria-label="ล้างไฟล์"><Trash2 size={16} /></button>
            )}
          </div>
          {files.length > 0 && (
            <div className="mt-4 space-y-2" aria-label="ประเภทข้อมูลของแต่ละไฟล์">
              {byKey.competition ? (
                <div className="rounded-xl border border-sage-300 bg-sage-50 p-3 text-xs text-ink-800">
                  <div className="font-bold text-sage-700">ตรวจพบชุดข้อมูลรูปแบบ teacher / subject / room / student_group / timeslot / teach / register</div>
                  ระบบจะแปลงเป็นข้อมูล 7 ชุดของ Next Class ให้อัตโนมัติ (teach + register → การมอบหมายการสอน, คาบ/สัปดาห์ = ทฤษฎี + ปฏิบัติ)
                  ค่าที่ไฟล์ต้นทางไม่มีจะใช้ค่าเริ่มต้นและแจ้งไว้ในผลการตรวจสอบ — กด "ตรวจสอบ" เพื่อดูก่อนนำเข้า
                </div>
              ) : <div className="text-xs font-bold text-ink-700">ไฟล์ที่เลือก — ระบบเดาประเภทจากหัวคอลัมน์/ชื่อไฟล์ เปลี่ยนได้</div>}
              {files.map((f) => {
                const k = types.get(f);
                if (byKey.competition && k !== SCHEDULE) return (
                  <div key={f.name + f.size} className="flex items-center gap-2 rounded-xl border border-sage-100 bg-white/70 px-3 py-2 text-xs">
                    <span className="min-w-0 flex-1 truncate font-semibold text-ink-800" title={f.name}>{f.name}</span>
                    <span className="text-sage-700">แปลงอัตโนมัติ</span>
                    <button onClick={() => setFiles((p) => p.filter((x) => x !== f))} className="text-ink-300 hover:text-rose-500" aria-label={`เอา ${f.name} ออก`}><X size={14} /></button>
                  </div>
                );
                if (k && NOT_INPUT[k]) return (
                  <div key={f.name + f.size} className="flex items-start gap-2 rounded-xl border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900">
                    <FileWarning size={14} className="mt-0.5 shrink-0" />
                    <div className="min-w-0 flex-1">
                      <div className="truncate font-semibold" title={f.name}>{f.name}</div>
                      <div>ไฟล์นี้เป็น <b>{NOT_INPUT[k].title}</b> — {NOT_INPUT[k].text}</div>
                    </div>
                    <button onClick={() => setFiles((p) => p.filter((x) => x !== f))} className="text-amber-500 hover:text-rose-500" aria-label={`เอา ${f.name} ออก`}><X size={14} /></button>
                  </div>
                );
                return (
                  <div key={f.name + f.size} className={cn("flex items-center gap-2 rounded-xl border px-3 py-2 text-xs",
                    types.has(f) && !k ? "border-amber-300 bg-amber-50" : "border-sage-100 bg-white/70")}>
                    <span className="min-w-0 flex-1 truncate font-semibold text-ink-800" title={f.name}>{f.name}</span>
                    <select aria-label={`ประเภทของ ${f.name}`} className="max-w-[55%] rounded-lg border border-sage-200 bg-white px-2 py-1"
                      value={k ?? ""} disabled={!types.has(f)}
                      onChange={(e) => { const v = e.target.value || null; setTypes((prev) => new Map(prev).set(f, v)); setReport(null); }}>
                      <option value="">{types.has(f) ? "— เลือกประเภท —" : "กำลังตรวจ..."}</option>
                      {specs.data!.map((s) => <option key={s.key} value={s.key}>{s.title_th} ({s.filename})</option>)}
                    </select>
                    <button onClick={() => { setFiles((p) => p.filter((x) => x !== f)); setReport(null); }} className="text-ink-300 hover:text-rose-500" aria-label={`เอา ${f.name} ออก`}><X size={14} /></button>
                  </div>
                );
              })}
              {!byKey.competition && byKey.unknown.length > 0 && (
                <div className="flex items-center gap-1.5 rounded-xl bg-amber-50 p-2 text-xs text-amber-800">
                  <FileWarning size={14} /> ระบุประเภทไม่ได้ {byKey.unknown.length} ไฟล์ — เลือกประเภทเอง ไม่เช่นนั้นไฟล์นี้จะไม่ถูกนำเข้า
                </div>
              )}
              {!byKey.competition && byKey.dup.length > 0 && (
                <div className="flex items-center gap-1.5 rounded-xl bg-rose-50 p-2 text-xs text-rose-700">
                  <FileWarning size={14} /> มีหลายไฟล์เป็นประเภทเดียวกัน: {byKey.dup.map((k) => specs.data!.find((s) => s.key === k)?.title_th ?? k).join(", ")} — เอาออกหรือเปลี่ยนประเภทให้เหลือประเภทละ 1 ไฟล์
                </div>
              )}
            </div>
          )}
        </Card>

        <Card className="lg:col-span-3" delay={0.05}>
          <CardHeader icon={FileSpreadsheet} title="ไฟล์ทั้ง 7 ชุด" subtitle={`เลือกแล้ว ${Object.keys(byKey.m).length}/7 · ดาวน์โหลด Template เพื่อดูรูปแบบคอลัมน์`} />
          <div className="grid gap-2 sm:grid-cols-2">
            {specs.data!.map((s) => {
              const f = byKey.m[s.key];
              const Icon = DATASET_META[s.key]?.icon ?? FileSpreadsheet;
              return (
                <motion.div layout key={s.key}
                  className={cn("flex items-center gap-3 rounded-2xl border p-3 transition",
                    f ? "border-sage-300 bg-sage-50/80" : "border-sage-100 bg-white/60")}>
                  <span className={cn("grid h-9 w-9 shrink-0 place-items-center rounded-xl", f ? "bg-sage-600 text-white" : "bg-sage-100 text-sage-700")}>
                    <Icon size={17} />
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-sm font-bold text-ink-900">{s.title_th}</div>
                    <div className="truncate text-[11px] text-ink-500">
                      {f ? `${f.name} · ${(f.size / 1024).toFixed(1)} KB` : `${s.filename} · ปัจจุบัน ${s.count} แถว`}
                    </div>
                  </div>
                  {f ? (
                    <button onClick={() => setFiles((p) => p.filter((x) => x !== f))} className="text-ink-300 hover:text-rose-500" aria-label="เอาออก"><X size={16} /></button>
                  ) : (
                    <a href={api.templateUrl(s.key)} className="text-ink-300 hover:text-sage-600" title="ดาวน์โหลด Template" aria-label={`Template ${s.filename}`}><Download size={16} /></a>
                  )}
                </motion.div>
              );
            })}
          </div>
        </Card>
      </div>

      <AnimatePresence>
        {busy === "demo" && <div className="mt-4"><Spinner label="กำลังโหลดไฟล์ตัวอย่างและตรวจสอบ..." /></div>}
      </AnimatePresence>
      {report && !report.ok && files.length > 0 && (
        <div className="mt-4 flex flex-col gap-3 rounded-2xl border border-amber-300 bg-amber-50/80 p-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="text-sm text-amber-900">
            <div className="font-bold">{`พบข้อผิดพลาด ${report.summary.errors} รายการ`}</div>
            <div className="text-xs">ให้ระบบแก้สิ่งที่แก้ได้แน่ชัดให้อัตโนมัติ (คำสะกดผิด รหัสตัวพิมพ์ไม่ตรง ตัวเลขเป็นคำ รูปแบบเวลา/วัน แถวซ้ำ ฯลฯ) — แสดงทุกจุดที่แก้ให้ตรวจก่อนนำเข้า</div>
          </div>
          <button className="btn-primary shrink-0" onClick={autofix} disabled={!!busy || byKey.pending}>
            {busy === "fix" ? <Loader2 size={16} className="animate-spin" /> : <Wand2 size={16} />} แก้ไขข้อผิดพลาดอัตโนมัติ
          </button>
        </div>
      )}
      {fixed && <div className="mt-4"><AutofixPanel result={fixed} specs={specs.data ?? []} onEdit={manualEdit} editorOpen={editorOpen} /></div>}
      {report && <div className="mt-4"><ReportView report={report} key={JSON.stringify(report.summary)} /></div>}
      <AnimatePresence>{toast && <Toast {...toast} onClose={() => setToast(null)} />}</AnimatePresence>
    </>
  );
}
