import { CalendarRange, KeyRound, RefreshCw } from "lucide-react";
import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";
import { ApiErrorState, EmptyState, PageSkeleton } from "../components/states";
import TimetableExplorer from "../components/timetable/TimetableExplorer";
import { TeacherRequests } from "../components/ChangeRequests";
import { SubstitutionList, substitutionMarks } from "../components/Substitutions";
import { Card, CardHeader, PageHeader } from "../components/ui";
import { api } from "../lib/api";
import { filtersFromParams, filtersToParams, fmtDate } from "../lib/timetable";
import type { Me } from "../lib/types";
import type { ExportFormat, ExportView, FilterState } from "../lib/types4";
import { useAsync } from "../lib/useAsync";
import { ChangePasswordPage } from "./LoginPage";

/** Teacher / student home: the backend only ever returns this account's own part of the timetable. */
export default function MyTimetablePage({ me }: { me: Me }) {
  const [params, setParams] = useSearchParams();
  const { data, error, errorObj, loading, reload } = useAsync(() => api.timetable(), []);
  const filters = useMemo(() => filtersFromParams(params), [params]);
  const setFilters = useCallback((f: FilterState) => setParams(filtersToParams(f), { replace: true }), [setParams]);
  const onExport = useCallback(async (fmt: ExportFormat, view: ExportView) => { await api.exportFile(fmt, view, filters); }, [filters]);
  const scope = data?.scope ?? me.scope;
  const teacher = me.role === "teacher";
  const title = teacher ? "ตารางสอนของฉัน" : "ตารางเรียนของฉัน";
  const who = scope?.name ? `${teacher ? "ครู" : "กลุ่มเรียน"} ${scope.name} (${scope.id})` : scope?.id ?? "";
  const related = teacher && scope?.related_groups?.length ? ` · รวมตารางของกลุ่มที่สอน/ประจำชั้น: ${scope.related_groups.join(", ")}` : "";
  return (
    <>
      <PageHeader title={title}
        subtitle={data ? `${who}${related} · ${data.total} คาบ · อัปเดต ${fmtDate(data.created_at)}` : who}
        actions={<button className="btn-ghost" onClick={reload} disabled={loading}><RefreshCw size={16} className={loading ? "animate-spin" : ""} /> รีเฟรช</button>} />
      {scope && !scope.found ? (
        <EmptyState icon={CalendarRange} title="บัญชีนี้ยังไม่ได้ผูกกับข้อมูลในตาราง"
          body={`ไม่พบ${teacher ? "รหัสครู" : "กลุ่มเรียน"} "${scope.id ?? "-"}" ในข้อมูลปัจจุบัน กรุณาติดต่อผู้ดูแลระบบ`} />
      ) : loading && !data ? <PageSkeleton cards={0} /> : error ? <ApiErrorState error={errorObj ?? error} onRetry={reload} /> : data && (
        data.total === 0 ? <EmptyState icon={CalendarRange} title="ยังไม่มีคาบในตารางปัจจุบัน" body="เมื่อผู้ดูแลระบบยืนยันตารางที่มีคาบของคุณ ตารางจะแสดงที่นี่" /> :
        <TimetableExplorer data={data} filters={filters} onFilters={setFilters} lockedPerspective={teacher ? undefined : "group"}
          defaultPerspective={teacher ? "teacher" : undefined} defaultEntity={teacher ? scope?.id ?? undefined : undefined}
          viewer={me.role === "student" ? { id: me.username ?? "-", name: me.user } : null}
          perspectives={teacher ? ["teacher", "group"] : undefined}
          fixedEntities={teacher && scope?.id ? { teacher: scope.id } : undefined}
          exportViews={teacher ? [["teacher", "ตารางสอนของฉัน"], ["group", "ตารางของห้องที่สอน"]] : [["group", "ตารางเรียนของฉัน"]]}
          exportFormats={me.permissions.export_formats as ExportFormat[]} onExport={onExport} marks={substitutionMarks(data.substitutions)} />
      )}
      {data && <SubstitutionList subs={data.substitutions} teacherId={teacher ? scope?.id : null} />}
      {teacher && scope?.found && scope.id && data && data.total > 0 && (
        <TeacherRequests teacherId={scope.id} entries={data.entries} days={data.days} periods={data.periods} slots={data.slots} />
      )}
    </>
  );
}

export function AccountPage({ me }: { me: Me }) {
  return (
    <>
      <PageHeader title="บัญชีของฉัน" subtitle={`${me.user} · ${me.username ?? ""} · ${me.role_th ?? me.role}`} />
      <Card className="max-w-lg">
        <CardHeader icon={KeyRound} title="เปลี่ยนรหัสผ่าน" subtitle="หลังเปลี่ยน อุปกรณ์อื่นที่เข้าสู่ระบบไว้จะถูกออกจากระบบ" />
        <ChangePasswordPage me={me} />
      </Card>
    </>
  );
}
