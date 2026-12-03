import { Loader2, Trash2, TriangleAlert } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { Modal } from "./states";

/** “ล้างตารางและเวอร์ชันทั้งหมด”: shows exactly what will be deleted and what is kept, and only enables the button
 *  once the confirmation phrase is typed. Cannot be undone. */
export default function ClearAllDialog({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: (message: string) => void }) {
  const [info, setInfo] = useState<Awaited<ReturnType<typeof api.clearPreview>> | null>(null);
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setInfo(null); setTyped(""); setErr(null);
    api.clearPreview().then(setInfo).catch((e) => setErr(e instanceof Error ? e.message : String(e)));
  }, [open]);

  async function go() {
    if (!info) return;
    setBusy(true); setErr(null);
    try {
      const r = await api.clearAll(typed);
      onDone(`ล้างแล้ว: ตาราง ${r.cleared.runs} ชุด · เวอร์ชัน ${r.cleared.versions} · ข้อเสนอ ${r.cleared.proposals} — เริ่มสร้างตารางใหม่ได้เลย`);
      onClose();
    } catch (e) { setErr(e instanceof Error ? e.message : String(e)); } finally { setBusy(false); }
  }

  const ready = !!info && info.running === 0 && typed.trim() === info.phrase;
  return (
    <Modal open={open} onClose={() => !busy && onClose()} title={<span className="inline-flex items-center gap-2 text-rose-700"><TriangleAlert size={18} /> ล้างตารางและเวอร์ชันทั้งหมด</span>}
      footer={<>
        <button className="btn-ghost" onClick={onClose} disabled={busy}>ยกเลิก</button>
        <button className="btn bg-rose-600 text-white hover:bg-rose-700 disabled:opacity-50" onClick={go} disabled={!ready || busy}>
          {busy ? <Loader2 size={16} className="animate-spin" /> : <Trash2 size={16} />} ล้างถาวร
        </button>
      </>}>
      {!info && !err && <p className="flex items-center gap-2 text-sm text-ink-500"><Loader2 size={16} className="animate-spin" /> กำลังตรวจสิ่งที่จะถูกลบ…</p>}
      {err && <p className="mb-3 rounded-xl bg-rose-50 px-3 py-2 text-sm text-rose-700">{err}</p>}
      {info && (
        <div className="space-y-3 text-sm text-ink-700">
          <div className="rounded-xl border border-rose-200 bg-rose-50/70 p-3">
            <div className="font-bold text-rose-800">จะถูกลบถาวร — กู้คืนไม่ได้</div>
            <ul className="mt-1 list-disc space-y-0.5 pl-5 text-xs">
              <li>ตารางที่สร้างไว้ทั้งหมด <b>{info.runs}</b> ชุด (รวม {info.entries} คาบเรียน)</li>
              <li>เวอร์ชันทั้งหมด <b>{info.versions}</b> เวอร์ชัน รวมเวอร์ชันปัจจุบัน — หลังล้างจะไม่มีตารางปัจจุบัน</li>
              <li>ข้อเสนอแก้ตารางของน้องไทม์/ผู้ดูแล <b>{info.proposals}</b> รายการ</li>
              {info.pinned_links > 0 && <li>ลิงก์ QR ที่ตรึงเวอร์ชันไว้ <b>{info.pinned_links}</b> ลิงก์ จะถูกยกเลิก</li>}
            </ul>
          </div>
          <div className="rounded-xl bg-sage-50 p-3 text-xs">
            <div className="font-bold text-sage-800">ที่ไม่ถูกลบ</div>
            ข้อมูลครู วิชา ห้อง กลุ่มเรียน คาบเวลา การมอบหมายการสอนและเงื่อนไข · ผู้ใช้งาน · บันทึกการใช้งาน (การล้างจะถูกบันทึกไว้) · คำขอและบันทึกการลา
          </div>
          {info.running > 0 && (
            <p className="rounded-xl bg-amber-50 px-3 py-2 text-xs text-amber-800">{`มี ${info.running} ตารางที่กำลังคำนวณอยู่ — รอให้เสร็จหรือกดยกเลิกการคำนวณก่อน จึงจะล้างได้`}</p>
          )}
          <label className="block text-xs font-semibold text-ink-600">
            พิมพ์ <b className="text-rose-700" data-no-i18n>{info.phrase}</b> เพื่อยืนยัน
            <input value={typed} onChange={(e) => setTyped(e.target.value)} disabled={busy} autoFocus data-no-i18n
              className="mt-1 w-full rounded-xl border border-rose-200 bg-white px-3 py-2 text-sm outline-none focus:border-rose-400" />
          </label>
        </div>
      )}
    </Modal>
  );
}
