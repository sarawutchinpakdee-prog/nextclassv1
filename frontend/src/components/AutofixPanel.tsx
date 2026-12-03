import { ArrowRight, CheckCircle2, Download, Hand, Wand2 } from "lucide-react";
import { DATASET_META } from "../lib/meta";
import type { AutofixResult } from "../lib/types";
import { Card, CardHeader } from "./ui";

/** Result of "แก้ไขข้อผิดพลาดอัตโนมัติ" on the import page: every change made to the files, the errors that are
 *  left for a person (with why they were not fixed), and the repaired files to download. */

function download(name: string, content: string) {
  // BOM so Excel opens Thai text correctly
  const url = URL.createObjectURL(new Blob(["﻿" + content], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url; a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const dsName = (k: string) => DATASET_META[k]?.label ?? k;

export default function AutofixPanel({ result }: { result: AutofixResult }) {
  const after = result.report.summary.errors;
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
                      <span className="rounded bg-sage-100 px-1 font-semibold text-sage-800">{f.after}</span>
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
              <li key={i} className="rounded-xl border border-rose-100 bg-rose-50/60 px-3 py-2">
                <div className="text-rose-800"><b>{dsName(m.dataset)}</b>{m.row != null && ` · บรรทัด ${m.row}`} — <span data-no-i18n>{m.message}</span></div>
                <div className="mt-0.5 text-ink-600">{m.reason}{m.suggestion && <span className="text-ink-500"> · {m.suggestion}</span>}</div>
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="mt-4 flex flex-wrap items-center gap-2">
        <span className="text-xs text-ink-500">ดาวน์โหลดไฟล์ที่แก้แล้ว (UTF-8):</span>
        {result.files.map((f) => (
          <button key={f.filename} type="button" className="btn-ghost px-2.5 py-1 text-xs" onClick={() => download(f.filename, f.content)}>
            <Download size={13} /> <span data-no-i18n>{f.filename}</span>
          </button>
        ))}
      </div>
    </Card>
  );
}
