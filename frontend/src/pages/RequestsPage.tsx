import { ClipboardList, UserCheck } from "lucide-react";
import { useSearchParams } from "react-router-dom";
import { AdminRequests } from "../components/ChangeRequests";
import { Segmented } from "../components/states";
import { AdminSubstitutions } from "../components/Substitutions";
import { Card, CardHeader, PageHeader } from "../components/ui";

type Tab = "requests" | "leave";

/** Admin: teacher change requests (approve / reject) and teacher leave / substitute teaching. */
export default function RequestsPage() {
  const [params, setParams] = useSearchParams();
  const tab: Tab = params.get("tab") === "leave" ? "leave" : "requests";
  return (
    <>
      <PageHeader title="คำขอ/สอนแทน" subtitle="คำขอเปลี่ยนคาบจากครู และการจัดครูสอนแทนเมื่อครูลา"
        actions={<Segmented value={tab} onChange={(v) => setParams(v === "leave" ? { tab: "leave" } : {}, { replace: true })}
          options={[{ value: "requests", label: "คำขอเปลี่ยนคาบ", icon: ClipboardList }, { value: "leave", label: "ครูลา/สอนแทน", icon: UserCheck }]} />} />
      {tab === "requests" ? (
        <Card>
          <CardHeader icon={ClipboardList} title="คำขอจากครู" subtitle="อนุมัติแล้วตารางจะเปลี่ยนทันทีเป็นเวอร์ชันใหม่ (ย้อนกลับได้ที่หน้าประวัติ)" />
          <AdminRequests />
        </Card>
      ) : (
        <Card>
          <CardHeader icon={UserCheck} title="ครูลาและครูสอนแทน" subtitle="บันทึกครูลา ระบบหาคาบที่ได้รับผลกระทบและแนะนำครูที่ว่างและเหมาะสม แล้วผู้ดูแลยืนยัน" />
          <AdminSubstitutions />
        </Card>
      )}
    </>
  );
}
