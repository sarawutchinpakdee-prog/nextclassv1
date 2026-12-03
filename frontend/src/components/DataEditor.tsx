import { Loader2, RotateCcw, Save, Search, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";
import { DATASET_META, cn } from "../lib/meta";
import type { DatasetInfo, EditTable, FixEdit } from "../lib/types";

/** Edit any cell of any file on the import page (the files are only the selected ones, nothing is saved until
 *  “นำเข้า”). Changed cells are highlighted; a row can be marked for deletion; “บันทึกการแก้และตรวจใหม่” sends the
 *  edits (by file name and line) and the page re-checks everything. */

const PAGE = 100;
const dsName = (k: string) => DATASET_META[k]?.label ?? k;

export default function DataEditor({ tables, specs, onEdit }: {
  tables: EditTable[]; specs: DatasetInfo[]; onEdit: (edits: FixEdit[]) => Promise<void>;
}) {
  const [tab, setTab] = useState(tables[0]?.filename ?? "");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(0);
  // edited cells: `${filename}|${line}|${column}` -> new value; rows marked for deletion: `${filename}|${line}`
  const [cells, setCells] = useState<Record<string, string>>({});
  const [del, setDel] = useState<Record<string, boolean>>({});
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const t = tables.find((x) => x.filename === tab) ?? tables[0];
  const spec = specs.find((s) => s.key === t?.dataset);
  const rows = useMemo(() => {
    if (!t) return [];
    const needle = q.trim().toLowerCase();
    return needle ? t.rows.filter((r) => Object.values(r.values).some((v) => v.toLowerCase().includes(needle))) : t.rows;
  }, [t, q]);
  if (!t) return <p className="text-sm text-ink-500">ยังไม่มีข้อมูลให้แก้ — เลือกไฟล์ก่อน</p>;

  const pages = Math.max(1, Math.ceil(rows.length / PAGE));
  const shown = rows.slice(page * PAGE, page * PAGE + PAGE);
  const ck = (line: number, c: string) => `${t.filename}|${line}|${c}`;
  const rk = (line: number) => `${t.filename}|${line}`;
  const changedIn = (filename: string) => Object.keys(cells).filter((k) => k.startsWith(filename + "|")).length
    + Object.keys(del).filter((k) => del[k] && k.startsWith(filename + "|")).length;
  const total = Object.keys(cells).length + Object.values(del).filter(Boolean).length;

  async function save() {
    const edits: FixEdit[] = [];
    for (const [k, on] of Object.entries(del)) {
      if (!on) continue;
      const [filename, line] = k.split("|");
      edits.push({ filename, line: Number(line), delete: true });
    }
    for (const [k, value] of Object.entries(cells)) {
      const [filename, line, column] = k.split("|");
      if (del[`${filename}|${line}`]) continue;
      edits.push({ filename, line: Number(line), column, value });
    }
    if (!edits.length) return;
    setBusy(true); setErr(null);
    try { await onEdit(edits); setCells({}); setDel({}); } catch (e) { setErr(e instanceof Error ? e.message : String(e)); } finally { setBusy(false); }
  }

  return (
    <div>
      <div className="flex flex-wrap gap-1.5" role="tablist">
        {tables.map((x) => {
          const n = changedIn(x.filename);
          return (
            <button key={x.filename} role="tab" aria-selected={x.filename === t.filename} type="button"
              onClick={() => { setTab(x.filename); setPage(0); setQ(""); }}
              className={cn("rounded-xl border px-2.5 py-1.5 text-xs font-semibold transition",
                x.filename === t.filename ? "border-sage-600 bg-sage-600 text-white" : "border-sage-100 bg-white text-ink-700 hover:border-sage-300")}>
              {dsName(x.dataset)} <span className="font-normal opacity-80">({x.rows.length})</span>
              {n > 0 && <span className="ml-1 rounded-full bg-amber-400 px-1.5 text-[10px] font-bold text-ink-900">{n}</span>}
            </button>
          );
        })}
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <label className="relative">
          <Search size={14} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-400" />
          <input value={q} onChange={(e) => { setQ(e.target.value); setPage(0); }} placeholder="ค้นหาในไฟล์นี้"
            className="w-56 rounded-xl border border-sage-100 bg-white py-1.5 pl-8 pr-2 text-xs outline-none focus:border-sage-300" />
        </label>
        <span className="text-[11px] text-ink-500" data-no-i18n>{t.filename} · {rows.length} {`แถว`}</span>
        {t.truncated && <span className="text-[11px] text-amber-700">แสดงเฉพาะแถวแรก ๆ ของไฟล์ใหญ่</span>}
        <div className="ml-auto flex items-center gap-2">
          {total > 0 && (
            <button type="button" className="btn-ghost px-2.5 py-1.5 text-xs" onClick={() => { setCells({}); setDel({}); }} disabled={busy}>
              <RotateCcw size={13} /> ล้างที่แก้
            </button>
          )}
          <button type="button" className="btn-primary px-3 py-1.5 text-xs" onClick={save} disabled={busy || total === 0}>
            {busy ? <Loader2 size={14} className="animate-spin" /> : <Save size={14} />} {`บันทึกการแก้และตรวจใหม่${total ? ` (${total})` : ""}`}
          </button>
        </div>
      </div>
      {err && <p className="mt-2 rounded-xl bg-rose-50 px-3 py-2 text-xs text-rose-700">{err}</p>}

      <div className="mt-2 overflow-x-auto rounded-xl border border-sage-100 scrollbar-thin">
        <table className="w-full min-w-[720px] text-left text-xs">
          <thead className="bg-sage-50 text-ink-500">
            <tr>
              <th className="px-2 py-1.5">บรรทัด</th>
              {t.columns.map((c) => <th key={c} className="px-1 py-1.5" title={spec?.columns.find((x) => x.name === c)?.description} data-no-i18n>{c}</th>)}
              <th className="px-2 py-1.5">ลบ</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => {
              const gone = !!del[rk(r.line)];
              return (
                <tr key={r.line} className={cn("border-t border-sage-100", gone && "bg-rose-50/60")}>
                  <td className="px-2 py-1 tabular-nums text-ink-400">{r.line}</td>
                  {t.columns.map((c) => {
                    const edited = ck(r.line, c) in cells;
                    const v = edited ? cells[ck(r.line, c)] : r.values[c] ?? "";
                    const col = spec?.columns.find((x) => x.name === c);
                    const cls = cn("w-full min-w-[4.5rem] rounded border bg-white px-1.5 py-1 text-xs text-ink-900 outline-none",
                      edited ? "border-amber-400 bg-amber-50" : "border-transparent hover:border-sage-200 focus:border-sage-300", gone && "opacity-40");
                    const set = (nv: string) => setCells((x) => {
                      const n = { ...x };
                      if (nv === (r.values[c] ?? "")) delete n[ck(r.line, c)]; else n[ck(r.line, c)] = nv;
                      return n;
                    });
                    return (
                      <td key={c} className="px-0.5 py-0.5">
                        {col?.enum?.length ? (
                          <select className={cls} value={v} disabled={gone} onChange={(e) => set(e.target.value)} data-no-i18n>
                            <option value="">—</option>
                            {!col.enum.includes(v) && v && <option value={v}>{v}</option>}
                            {col.enum.map((o) => <option key={o} value={o}>{o}</option>)}
                          </select>
                        ) : <input className={cls} value={v} disabled={gone} onChange={(e) => set(e.target.value)} data-no-i18n />}
                      </td>
                    );
                  })}
                  <td className="px-2 py-1">
                    <label className="inline-flex cursor-pointer items-center gap-1 text-rose-700" title="ลบแถวนี้">
                      <input type="checkbox" checked={gone} onChange={(e) => setDel((x) => ({ ...x, [rk(r.line)]: e.target.checked }))} />
                      <Trash2 size={12} />
                    </label>
                  </td>
                </tr>
              );
            })}
            {!shown.length && <tr><td colSpan={t.columns.length + 2} className="px-3 py-4 text-center text-ink-400">ไม่มีแถว</td></tr>}
          </tbody>
        </table>
      </div>

      {pages > 1 && (
        <div className="mt-2 flex items-center justify-center gap-2 text-xs">
          <button type="button" className="btn-ghost px-2.5 py-1" disabled={page === 0} onClick={() => setPage(page - 1)}>ก่อนหน้า</button>
          <span className="text-ink-500">{`หน้า ${page + 1} / ${pages}`}</span>
          <button type="button" className="btn-ghost px-2.5 py-1" disabled={page >= pages - 1} onClick={() => setPage(page + 1)}>ถัดไป</button>
        </div>
      )}
    </div>
  );
}
