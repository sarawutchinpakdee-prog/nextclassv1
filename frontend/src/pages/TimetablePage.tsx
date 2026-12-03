import { History, RefreshCw } from "lucide-react";
import { useCallback, useMemo } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ApiErrorState, PageSkeleton } from "../components/states";
import TimetableExplorer from "../components/timetable/TimetableExplorer";
import { PageHeader } from "../components/ui";
import { api } from "../lib/api";
import { usePerms } from "../lib/me";
import { filtersFromParams, filtersToParams, fmtDate } from "../lib/timetable";
import type { ExportFormat, ExportView, FilterState } from "../lib/types4";
import { useAsync } from "../lib/useAsync";

export default function TimetablePage() {
  const [params, setParams] = useSearchParams();
  const versionId = params.get("version") ? Number(params.get("version")) : null;
  const perms = usePerms();
  const { data, error, errorObj, loading, reload } = useAsync(() => api.timetable({ version_id: versionId }), [versionId]);
  const filters = useMemo(() => filtersFromParams(params), [params]);
  // filters live in the URL: shareable, survive reloads, and are exactly what the export receives
  const setFilters = useCallback((f: FilterState) => {
    const p = filtersToParams(f);
    if (versionId) p.set("version", String(versionId));
    setParams(p, { replace: true });
  }, [setParams, versionId]);
  const onExport = useCallback(async (fmt: ExportFormat, view: ExportView) => {
    await api.exportFile(fmt, view, filters, { version_id: versionId });
  }, [filters, versionId]);
  const onSubjectColor = useCallback(async (subjectId: string, color: string | null) => (await api.setSubjectColor(subjectId, color)).colors, []);

  return (
    <>
      <PageHeader title="ตารางเรียน" subtitle={data ? `${data.version_no ? `เวอร์ชัน ${data.version_no}` : `ตาราง #${data.run_id}`}${data.is_current ? " · ปัจจุบัน" : " · Snapshot ย้อนหลัง"} · ${data.total} คาบ · อัปเดต ${fmtDate(data.created_at)}` : "Interactive Timetable"}
        actions={<>
          {versionId && <Link to="/timetable" className="btn-ghost"><History size={16} /> กลับไปตารางปัจจุบัน</Link>}
          <button className="btn-ghost" onClick={reload} disabled={loading}><RefreshCw size={16} className={loading ? "animate-spin" : ""} /> รีเฟรช</button>
        </>} />
      {versionId && data && !data.is_current && (
        <div className="mb-4 rounded-2xl border border-amber-100 bg-amber-50 px-4 py-2 text-sm text-amber-700">กำลังดู Snapshot ของเวอร์ชัน {data.version_no} (อ่านอย่างเดียว) — ไม่ใช่ตารางที่ใช้งานอยู่</div>
      )}
      {loading && !data ? <PageSkeleton cards={0} /> : error ? <ApiErrorState error={errorObj ?? error} onRetry={reload} admin={perms.isAdmin} /> : data && (
        <TimetableExplorer data={data} filters={filters} onFilters={setFilters} exportFormats={perms.export_formats as ExportFormat[]} onExport={onExport}
          onSubjectColor={perms.isAdmin ? onSubjectColor : undefined} />
      )}
    </>
  );
}
