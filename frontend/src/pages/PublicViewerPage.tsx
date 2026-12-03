import { CalendarClock, Eye, Link2Off } from "lucide-react";
import { useCallback, useState } from "react";
import { useParams } from "react-router-dom";
import { Logo } from "../components/Layout";
import { ApiErrorState, EmptyState, OfflineBanner, PageSkeleton } from "../components/states";
import TimetableExplorer from "../components/timetable/TimetableExplorer";
import { ApiError, api } from "../lib/api";
import { EMPTY_FILTERS, fmtDate, type Perspective } from "../lib/timetable";
import type { ExportFormat, FilterState } from "../lib/types4";
import { useAsync } from "../lib/useAsync";
import { useOnline } from "../lib/useMediaQuery";

/** Read-only timetable opened from a QR code. Uses only /api/public/{token}; sends no role header or API token. */
export default function PublicViewerPage() {
  const { token = "" } = useParams();
  const online = useOnline();
  const { data, error, errorObj, loading, reload } = useAsync(() => api.publicView(token), [token]);
  const [filters, setFilters] = useState<FilterState>(EMPTY_FILTERS);
  const onExport = useCallback(async (fmt: ExportFormat) => { await api.publicExport(token, fmt, filters); }, [token, filters]);
  const gone = errorObj instanceof ApiError && (errorObj.status === 404 || errorObj.status === 410);
  const persp: Perspective | undefined = data && data.link.scope_type !== "all" ? data.link.scope_type : undefined;

  return (
    <div className="mx-auto min-h-screen max-w-7xl px-4 pb-10 pt-4 sm:px-6">
      <header className="glass mb-4 flex items-center justify-between px-4 py-3 print:hidden">
        <Logo />
        <span className="chip bg-sage-50 text-sage-800"><Eye size={12} /> อ่านอย่างเดียว</span>
      </header>
      {!online && <div className="mb-3"><OfflineBanner /></div>}
      {loading && !data ? <PageSkeleton cards={0} /> : gone ? (
        <EmptyState icon={Link2Off} tone="rose" title="ลิงก์นี้ใช้ไม่ได้แล้ว" body={errorObj instanceof Error ? errorObj.message : undefined} />
      ) : error || !data ? <ApiErrorState error={errorObj ?? error} onRetry={reload} /> : (
        <>
          <div className="mb-4">
            <h1 className="text-2xl font-extrabold tracking-tight sm:text-3xl">{data.link.label || (data.link.scope_name ? `ตารางเรียน ${data.link.scope_name}` : "ตารางเรียนทั้งโรงเรียน")}</h1>
            <p className="mt-1 flex flex-wrap items-center gap-x-3 text-sm text-ink-500">
              <span className="inline-flex items-center gap-1"><CalendarClock size={14} /> อัปเดต {fmtDate(data.updated_at)}</span>
              {data.version_no && <span>เวอร์ชัน {data.version_no}</span>}
              <span>{data.total} คาบ/สัปดาห์</span>
            </p>
          </div>
          {data.total === 0 ? <EmptyState title="ยังไม่มีคาบเรียนในตารางนี้" /> : (
            <TimetableExplorer data={data} filters={filters} onFilters={setFilters} lockedPerspective={persp}
              exportFormats={data.link.allow_export ? ["csv", "xlsx", "pdf"] : []} onExport={data.link.allow_export ? onExport : undefined} />
          )}
        </>
      )}
    </div>
  );
}
