import { KeyRound, LogOut, UserRound } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useMe } from "../lib/me";
import { api, clearToken, getAuth, setAuth } from "../lib/api";
import { cn } from "../lib/meta";

export { useMe } from "../lib/me";

const ROLE_LABEL = { admin: "Admin", viewer: "Viewer", teacher: "ครู", student: "นักเรียน" } as const;

/** Signed-in user + logout. In dev mode (no account exists yet) it is still the role switcher of Phase 3.
 *  Either way every permission is enforced by the backend, not by this menu. */
export default function UserMenu() {
  const { me, err } = useMe();
  const [open, setOpen] = useState(false);
  const [token, setToken] = useState(getAuth().token);
  const auth = getAuth();
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const h = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, [open]);
  async function logout() {
    try { await api.logout(); } catch { /* token may already be invalid */ }
    clearToken();
  }
  return (
    <div className="relative" ref={ref}>
      <button className="flex max-w-[14rem] items-center gap-2 rounded-full border border-sage-100 bg-white/70 px-3 py-1.5 text-xs font-semibold text-ink-700" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
        <UserRound size={14} className="shrink-0" />
        <span className="truncate">{me ? (me.mode === "account" ? `${me.user} · ${ROLE_LABEL[me.role]}` : ROLE_LABEL[me.role]) : err ? "ไม่ได้เข้าสู่ระบบ" : "…"}</span>
      </button>
      {open && (
        <div className="glass-strong absolute right-0 z-40 mt-2 w-72 space-y-3 p-4 text-xs">
          {me?.mode === "account" ? (
            <>
              <div>
                <div className="text-sm font-bold text-ink-900">{me.user}</div>
                <div className="text-ink-500">{me.username} · {me.role_th ?? me.role}{me.scope?.id ? ` · ${me.scope.id}` : ""}</div>
              </div>
              <Link to="/account" onClick={() => setOpen(false)} className="btn-ghost w-full"><KeyRound size={14} /> เปลี่ยนรหัสผ่าน</Link>
              <button className="btn-danger w-full" onClick={logout}><LogOut size={14} /> ออกจากระบบ</button>
              <p className="text-ink-400">ออกจากระบบแล้ว การเข้าสู่ระบบของบัญชีนี้บนทุกอุปกรณ์จะสิ้นสุด</p>
            </>
          ) : (
            <>
              <div className="font-bold text-ink-900">สิทธิ์การใช้งาน</div>
              {me?.mode === "dev" || !me ? (
                <>
                  <p className="text-ink-500">โหมดพัฒนา: ยังไม่มีบัญชีผู้ใช้ในระบบ เลือกบทบาทเพื่อทดสอบได้ เมื่อสร้างบัญชี Admin แรก (เมนู "ผู้ใช้งาน" หรือคำสั่ง create_admin) ระบบจะบังคับเข้าสู่ระบบ</p>
                  <div className="grid grid-cols-2 gap-2">
                    {(["admin", "viewer"] as const).map((r) => (
                      <button key={r} onClick={() => { setAuth({ ...auth, role: r, user: r }); setOpen(false); }}
                        className={cn("rounded-xl px-3 py-2 font-semibold", auth.role === r ? "bg-sage-600 text-white" : "bg-white text-ink-700 border border-sage-100")}>
                        {ROLE_LABEL[r]}
                      </button>
                    ))}
                  </div>
                </>
              ) : <p className="text-ink-500">โหมด API token: บทบาทมาจาก token ของคุณ ({me.role})</p>}
              <label className="block">
                <span className="label flex items-center gap-1"><KeyRound size={12} /> API token (ถ้ามี)</span>
                <input type="password" value={token} onChange={(e) => setToken(e.target.value)} className="mt-1 w-full rounded-xl border border-sage-100 bg-white px-3 py-2" placeholder="Bearer token" />
              </label>
              <button className="btn-primary w-full" onClick={() => { setAuth({ ...auth, token }); setOpen(false); }}>บันทึก</button>
            </>
          )}
          {err && <p className="text-rose-600">{err}</p>}
        </div>
      )}
    </div>
  );
}
