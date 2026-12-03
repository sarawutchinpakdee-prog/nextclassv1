import { ClipboardList } from "lucide-react";
import { AdminRequests } from "../components/ChangeRequests";
import { Card, CardHeader, PageHeader } from "../components/ui";

/** Admin: teacher change requests (approve / reject). */
export default function RequestsPage() {
  return (
    <>
      <PageHeader title="คำขอเปลี่ยนคาบ" subtitle="ครูส่งคำขอย้ายคาบ ระบบตรวจการชนแล้ว ผู้ดูแลอนุมัติหรือปฏิเสธ" />
      <Card>
        <CardHeader icon={ClipboardList} title="คำขอจากครู" subtitle="อนุมัติแล้วตารางจะเปลี่ยนทันทีเป็นเวอร์ชันใหม่ (ย้อนกลับได้ที่หน้าประวัติ)" />
        <AdminRequests />
      </Card>
    </>
  );
}
