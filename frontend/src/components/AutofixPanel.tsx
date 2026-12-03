import { ArrowRight, CheckCircle2, ChevronDown, Download, Hand, Lightbulb, Loader2, Pencil, Save, Table2, Trash2, Wand2 } from "lucide-react";
import { useState } from "react";
import { DATASET_META, cn } from "../lib/meta";
import type { AutofixResult, DatasetInfo, FixEdit, FixRow, ManualIssue } from "../lib/types";
import DataEditor from "./DataEditor";
import { Modal } from "./states";
import { Card, CardHeader } from "./ui";

/** Result of "แก้ไขข้อผิดพลาดอัตโนมัติ" on the import page: every change made to the files, the errors that are
 *  left for a person (with why they were not fixed and a "แก้เอง" button to edit those rows here), and the
 *  repaired files to download. */

function download(name: string, content: string) {
  // BOM so Excel opens Thai text correctly
  const url = URL.createObjectURL(new Blob(["﻿" + content], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url; a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const dsName = (k: string) => DATASET_META[k]?.label ?? k;

export default function AutofixPanel({ result, specs, onEdit, editorOpen }: {
  result: AutofixResult; specs: DatasetInfo[]; onEdit: (edits: FixEdit[]) => Promise<void>; editorOpen?: boolean;
}) {
  const after = result.report.summary.errors;
  const [editing, setEditing] = useState<ManualIssue | null>(null);
  return (
    <Card>
      <CardHeader icon={Wand2} title="แก้ไขข้อผิดพลาดอัตโนมัติ"
        subtitle={`แก้ ${result.fixes.length} จุด · ข้อผิดพลาด ${result.before.errors} → ${after} · ไฟล์ที่เลือกถูกแทนด้วยไฟล์ที่แก้แล้ว (ยังไม่บันทึกจนกว่าจะกด “นำเข้า”)`} />

      {result.fixes.length > 0 ? (
        <div className="overflow-x-auto scrollbar-thin">
          <table className="w-full min-w-[640px] text-left text-xs">
            <thead className="text-ink-500">
              <tr><th className="py-1.5 pr-2">ชุดข้อมูล</th><th className="pr-2">บรรทัด</th><th className="pr-2">คอลัมน์</th><th className="pr-2">เดิม → ใหม่</th><th>เหตุผล</th></tr>
            </thead>
            <tbody>
              {result.fixes.map((f, i) => (
                <tr key={i} className="border-t border-sage-100 align-top">
                  <td className="py-1.5 pr-2 font-semibold text-ink-800">{dsName(f.dataset)}</td>
                  <td className="pr-2 tabular-nums text-ink-600">{f.row ?? "-"}</td>
                  <td className="pr-2 text-ink-600" data-no-i18n>{f.column ?? "-"}</td>
                  <td className="pr-2" data-no-i18n>
                    <span className="inline-flex flex-wrap items-center gap-1">
                      <span className="rounded bg-rose-50 px-1 text-rose-700 line-through">{f.before || "(ว่าง)"}</span>
                      <ArrowRight size={12} className="text-ink-400" />
                      <span className="rounded bg-sage-100 px-1 font-semibold text-sage-800">{f.after || "(ว่าง)"}</span>
                    </span>
                  </td>
                  <td className="text-ink-600">{f.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <p className="text-sm text-ink-500">ไม่พบข้อผิดพลาดที่แก้อัตโนมัติได้อย่างแน่ชัด</p>}

      {after === 0 ? (
        <div className="mt-4 flex items-center gap-2 rounded-xl bg-sage-50 px-3 py-2 text-sm font-semibold text-sage-800">
          <CheckCircle2 size={16} /> ไม่มีข้อผิดพลาดเหลือแล้ว — ตรวจรายการด้านบน แล้วกด “นำเข้า” ได้เลย
        </div>
      ) : (
        <div className="mt-4">
          <div className="mb-2 flex items-center gap-1.5 text-sm font-bold text-ink-800"><Hand size={15} /> {`ต้องแก้เอง ${after} รายการ`}</div>
          <ul className="space-y-1.5 text-xs">
            {result.manual.map((m, i) => (
              <li key={i} className="flex flex-col gap-2 rounded-xl border border-rose-100 bg-rose-50/60 px-3 py-2 sm:flex-row sm:items-center">
                <div className="min-w-0 flex-1">
                  <div className="text-rose-800"><b>{dsName(m.dataset)}</b>{m.row != null && ` · บรรทัด ${m.row}`} — <span data-no-i18n>{m.message}</span></div>
                  <div className="mt-0.5 text-ink-600">{m.reason}{m.suggestion && <span className="text-ink-500"> · {m.suggestion}</span>}</div>
                  <Guidance lines={m.guidance} />
                </div>
                {m.rows.length > 0 ? (
                  <button type="button" className="btn-primary shrink-0 px-3 py-1.5 text-xs" onClick={() => setEditing(m)}><Pencil size={13} /> แก้เอง</button>
                ) : <span className="shrink-0 text-[11px] text-ink-400">ข้อมูลอยู่ในระบบ — แก้ในหน้าข้อมูล</span>}
              </li>
            ))}
          </ul>
        </div>
      )}

      <details className="mt-4 rounded-2xl border border-sage-100 bg-white/60 p-3" open={editorOpen} key={editorOpen ? "open" : "closed"}>
        <summary className="flex cursor-pointer list-none items-center gap-2 text-sm font-bold text-ink-800">
          <Table2 size={16} /> แก้ไขข้อมูลทุกไฟล์ <span className="text-xs font-normal text-ink-500">— แก้ช่องไหนก็ได้ หรือลบแถว แล้วระบบตรวจใหม่ให้ทันที</span>
          <ChevronDown size={15} className="ml-auto text-ink-400" />
        </summary>
        <div className="mt-3"><DataEditor tables={result.tables ?? []} specs={specs} onEdit={onEdit} /></div>
      </details>

      <div className="mt-4 flex flex-wrap items-center gap-2">
        <span className="text-xs text-ink-500">ดาวน์โหลดไฟล์ที่แก้แล้ว (UTF-8):</span>
        {result.files.map((f) => (
          <button key={f.filename} type="button" className="btn-ghost px-2.5 py-1 text-xs" onClick={() => download(f.filename, f.content)}>
            <Download size={13} /> <span data-no-i18n>{f.filename}</span>
          </button>
        ))}
      </div>

      {editing && <FixDialog issue={editing} specs={specs} onClose={() => setEditing(null)}
        onSave={async (edits) => { await onEdit(edits); setEditing(null); }} />}
    </Card>
  );
}

/** "แนวทางการแก้": concrete steps for one error, worked out from the data (who is over, who has room, what to move). */
function Guidance({ lines }: { lines?: string[] }) {
  if (!lines?.length) return null;
  return (
    <div className="rounded-xl border border-sage-200 bg-sage-50/70 px-3 py-2 text-xs text-ink-700">
      <div className="mb-1 flex items-center gap-1.5 font-bold text-sage-800"><Lightbulb size={13} /> แนวทางการแก้</div>
      <ul className="list-disc space-y-0.5 pl-4" data-no-i18n>{lines.map((l, i) => <li key={i}>{l}</li>)}</ul>
    </div>
  );
}

/** Edit the rows behind one error: change cells, or delete a row. */
function FixDialog({ issue, specs, onClose, onSave }: {
  issue: ManualIssue; specs: DatasetInfo[]; onClose: () => void; onSave: (edits: FixEdit[]) => Promise<void>;
}) {
  const key = (r: FixRow) => `${r.filename}:${r.line}`;
  const [vals, setVals] = useState<Record<string, Record<string, string>>>(() => Object.fromEntries(issue.rows.map((r) => [key(r), { ...r.values }])));
  const [del, setDel] = useState<Record<string, boolean>>({});
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const set = (r: FixRow, c: string, v: string) => setVals((x) => ({ ...x, [key(r)]: { ...x[key(r)], [c]: v } }));
  // suggested values from the server that clash with nothing (new unused id / room number, free period, times
  // that do not overlap, the allowed limit, "หมายถึง 'T013'") -> filled in with one click, still editable
  const [picked, setPicked] = useState<Set<number>>(new Set());
  function fillSuggestion(i: number) {
    const s = issue.suggestions[i];
    const k = `${s.filename}:${s.line}`;
    setVals((x) => ({ ...x, [k]: { ...x[k], ...s.set } }));
    setDel((x) => ({ ...x, [k]: false }));
    setPicked((p) => new Set(p).add(i));
  }

  async function save() {
    const edits: FixEdit[] = [];
    for (const r of issue.rows) {
      if (del[key(r)]) { edits.push({ filename: r.filename, line: r.line, delete: true }); continue; }
      for (const [c, v] of Object.entries(vals[key(r)])) if (v !== r.values[c]) edits.push({ filename: r.filename, line: r.line, column: c, value: v });
    }
    if (!edits.length) { onClose(); return; }
    setBusy(true); setErr(null);
    try { await onSave(edits); } catch (e) { setErr(e instanceof Error ? e.message : String(e)); } finally { setBusy(false); }
  }

  return (
    <Modal open onClose={() => !busy && onClose()} wide title={<span className="inline-flex items-center gap-2"><Pencil size={17} /> แก้เอง</span>}
      footer={<>
        <button className="btn-ghost" onClick={onClose} disabled={busy}>ยกเลิก</button>
        <button className="btn-primary" onClick={save} disabled={busy}>{busy ? <Loader2 size={16} className="animate-spin" /> : <Save size={16} />} บันทึกการแก้และตรวจใหม่</button>
      </>}>
      <div className="rounded-xl bg-rose-50 px-3 py-2 text-xs text-rose-800">
        <div className="font-semibold" data-no-i18n>{issue.message}</div>
        <div className="mt-0.5 text-ink-600">{issue.reason}</div>
      </div>
      <div className="mt-2"><Guidance lines={issue.guidance} /></div>
      {issue.suggestions.length > 0 && (
        <div className="mt-2 rounded-xl border border-sage-200 bg-sage-50/70 p-2">
          <div className="mb-1.5 flex items-center gap-1.5 text-xs font-bold text-sage-800"><Lightbulb size={14} /> การแก้ไขที่แนะนำ (ไม่ซ้ำ/ไม่ชนกับข้อมูลอื่น)</div>
          <div className="flex flex-wrap gap-1.5">
            {issue.suggestions.map((s, i) => (
              <button key={i} type="button" onClick={() => fillSuggestion(i)}
                className={cn("rounded-lg border px-2.5 py-1 text-xs font-semibold transition",
                  picked.has(i) ? "border-sage-600 bg-sage-600 text-white" : "border-sage-200 bg-white text-sage-800 hover:border-sage-400")}>
                {s.label}
              </button>
            ))}
          </div>
        </div>
      )}
      {err && <p className="mt-2 rounded-xl bg-rose-50 px-3 py-2 text-xs text-rose-700">{err}</p>}

      <div className="mt-3 space-y-3">
        {issue.rows.map((r) => {
          const spec = specs.find((s) => s.key === r.dataset);
          const gone = !!del[key(r)];
          return (
            <section key={key(r)} className={cn("rounded-2xl border p-3", gone ? "border-rose-200 bg-rose-50/40" : "border-sage-100 bg-white/60")}>
              <div className="mb-2 flex flex-wrap items-center gap-2 text-xs">
                <span className="font-bold text-ink-800">{dsName(r.dataset)}</span>
                <span className="text-ink-500" data-no-i18n>{r.filename} · {`บรรทัด ${r.line}`}</span>
                <label className="ml-auto inline-flex cursor-pointer items-center gap-1.5 text-rose-700">
                  <input type="checkbox" checked={gone} onChange={(e) => setDel((x) => ({ ...x, [key(r)]: e.target.checked }))} />
                  <Trash2 size={13} /> ลบแถวนี้
                </label>
              </div>
              <div className={cn("grid gap-2 sm:grid-cols-2 lg:grid-cols-3", gone && "pointer-events-none opacity-40")}>
                {(spec?.columns ?? Object.keys(r.values).map((name) => ({ name, enum: [] as string[], required: false, description: "" }))).map((c) => {
                  const v = vals[key(r)][c.name] ?? "";
                  const focus = r.focus === c.name;
                  const field = cn("mt-0.5 w-full rounded-lg border bg-white px-2 py-1.5 text-sm text-ink-900 outline-none",
                    focus ? "border-amber-400 ring-2 ring-amber-200" : "border-sage-100 focus:border-sage-300");
                  return (
                    <label key={c.name} className="text-[11px] font-semibold text-ink-500" title={c.description}>
                      <span data-no-i18n>{c.name}</span>{c.required && <span className="text-rose-500"> *</span>}
                      {c.enum.length ? (
                        <select className={field} value={v} onChange={(e) => set(r, c.name, e.target.value)}>
                          <option value="">—</option>
                          {!c.enum.includes(v) && v && <option value={v}>{v}</option>}
                          {c.enum.map((o) => <option key={o} value={o}>{o}</option>)}
                        </select>
                      ) : <input className={field} value={v} onChange={(e) => set(r, c.name, e.target.value)} data-no-i18n />}
                    </label>
                  );
                })}
              </div>
            </section>
          );
        })}
      </div>
    </Modal>
  );
}
