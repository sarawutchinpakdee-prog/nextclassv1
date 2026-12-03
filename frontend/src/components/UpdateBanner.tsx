import { Megaphone, X } from "lucide-react";
import { Link, useLocation } from "react-router-dom";
import { CURRENT_VERSION, markChangelogSeen, useUnseenUpdate } from "../lib/changelog";

/** One-line notice after an update, until the user opens the update log or closes it. */
export default function UpdateBanner() {
  const unseen = useUnseenUpdate();
  const loc = useLocation();
  if (!unseen || loc.pathname === "/changelog") return null;
  return (
    <div className="mb-4 flex items-center gap-3 rounded-2xl border border-sage-200 bg-sage-50 px-4 py-2.5 text-sm text-sage-800 print:hidden" role="status" data-update-banner>
      <Megaphone size={16} className="shrink-0" />
      <span className="min-w-0 flex-1">{`อัปเดตเป็นเวอร์ชัน ${CURRENT_VERSION} แล้ว`}</span>
      <Link to="/changelog" className="shrink-0 font-semibold underline-offset-2 hover:underline">ดูว่ามีอะไรใหม่</Link>
      <button type="button" onClick={markChangelogSeen} className="shrink-0 rounded-lg p-1 text-sage-700 hover:bg-sage-100" aria-label="ปิดการแจ้งเตือนอัปเดต"><X size={15} /></button>
    </div>
  );
}
