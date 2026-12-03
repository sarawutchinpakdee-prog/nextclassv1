import { RefreshCw, ShieldCheck, Trash2 } from "lucide-react";
import { useState } from "react";
import GenerateCard from "../components/GenerateCard";
import ReportView from "../components/ReportView";
import { Card, ErrorBox, PageHeader, Spinner } from "../components/ui";
import { api } from "../lib/api";
import { usePerms } from "../lib/me";
import { useAsync } from "../lib/useAsync";

const LAYERS = [
  { title: "ระดับไฟล์", body: "Encoding (UTF-8 / Windows-874), ตัวคั่น , ; tab, ไฟล์ว่าง" },
  { title: "ระดับโครงสร้าง", body: "คอลัมน์ขาด/เกิน/สะกดผิด จับคู่ให้อัตโนมัติเมื่อใกล้เคียง" },
  { title: "ระดับแถว", body: "ค่าว่าง ชนิดข้อมูล ช่วงค่า แปลงเลขไทย ชื่อวันภาษาไทย รูปแบบเวลา" },
  { title: "ระดับความสัมพันธ์", body: "รหัสซ้ำ รหัสอ้างอิงไม่พบ (แนะนำค่าที่ใกล้เคียง) ภาระสอนเกิน ห้องไม่พอ คาบเวลาซ้อน" },
];

export default function ValidatorPage() {
  const { data, error, loading, reload } = useAsync(() => api.validation(), []);
  const [confirm, setConfirm] = useState(false);
  const perms = usePerms();

  async function clear() {
    if (!confirm) { setConfirm(true); setTimeout(() => setConfirm(false), 4000); return; }
    await api.clear();
    setConfirm(false);
    await reload();
  }

  return (
    <>
      <PageHeader title="ขั้นที่ 2 · ตรวจสอบข้อมูล แล้วสร้างตาราง" subtitle="ระบบตรวจข้อมูลที่บันทึกไว้ 4 ระดับ ถ้าผ่านแล้วจะมีปุ่ม “สร้างตาราง” ปรากฏด้านล่าง"
        actions={<>
          <button className="btn-ghost" onClick={reload} disabled={loading}><RefreshCw size={16} className={loading ? "animate-spin" : ""} /> ตรวจสอบอีกครั้ง</button>
          <button className="btn-danger" onClick={clear}><Trash2 size={16} /> {confirm ? "กดอีกครั้งเพื่อยืนยัน" : "ล้างข้อมูลทั้งหมด"}</button>
        </>} />
      {error ? <ErrorBox message={error} onRetry={reload} /> : loading && !data ? <Spinner /> : data && (
        data.summary.rows === 0 ? (
          <Card className="grid place-items-center gap-2 py-16 text-sm text-ink-400"><ShieldCheck size={32} className="text-sage-400" />ยังไม่มีข้อมูลในระบบ</Card>
        ) : <ReportView report={data} title="ข้อมูลในระบบ" key={JSON.stringify(data.summary)} />
      )}
      {perms.generate_schedule && (
        <GenerateCard ready={!!data && data.summary.rows > 0 && data.ok && !loading}
          blockedReason={!data || loading ? "กำลังตรวจสอบข้อมูล…" : data.summary.rows === 0 ? "ยังไม่มีข้อมูล — ไปขั้นที่ 1 นำเข้าข้อมูลก่อน" : !data.ok ? `พบข้อผิดพลาด ${data.summary.errors} รายการ — แก้ไขในหน้านำเข้า/จัดการข้อมูลแล้วกด “ตรวจสอบอีกครั้ง”` : undefined} />
      )}
      <h2 className="mb-3 mt-8 text-sm font-bold text-ink-500">ระบบตรวจอะไรบ้าง</h2>
      <div className="mb-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {LAYERS.map((l, i) => (
          <Card key={l.title} delay={i * 0.04} className="p-4 sm:p-5">
            <div className="flex items-center gap-2 text-sm font-bold"><span className="grid h-6 w-6 place-items-center rounded-lg bg-sage-600 text-[11px] text-white">{i + 1}</span>{l.title}</div>
            <p className="mt-1.5 text-xs leading-relaxed text-ink-500">{l.body}</p>
          </Card>
        ))}
      </div>
    </>
  );
}
