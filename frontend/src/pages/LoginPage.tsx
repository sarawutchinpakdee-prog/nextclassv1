import { motion } from "framer-motion";
import { Eye, EyeOff, KeyRound, LogIn, ShieldCheck } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Logo } from "../components/Layout";
import { api, ApiError, clearToken, setToken } from "../lib/api";
import type { Me } from "../lib/types";

function PasswordInput({ value, onChange, autoComplete, id, label }: { value: string; onChange: (v: string) => void; autoComplete: string; id: string; label: string }) {
  const [show, setShow] = useState(false);
  return (
    <label className="block" htmlFor={id}>
      <span className="text-sm font-semibold text-ink-700">{label}</span>
      <div className="relative mt-1">
        <input id={id} type={show ? "text" : "password"} value={value} onChange={(e) => onChange(e.target.value)} autoComplete={autoComplete} required
          className="w-full rounded-2xl border border-sage-100 bg-white px-4 py-3 pr-11 text-sm focus:border-sage-400 focus:outline-none focus:ring-2 focus:ring-sage-200" />
        <button type="button" onClick={() => setShow((s) => !s)} className="absolute inset-y-0 right-0 px-3 text-ink-400 hover:text-ink-700"
          aria-label={show ? "ซ่อนรหัสผ่าน" : "แสดงรหัสผ่าน"}>{show ? <EyeOff size={16} /> : <Eye size={16} />}</button>
      </div>
    </label>
  );
}

function Shell({ children }: { children: React.ReactNode }) {
  return (
    <div className="grid min-h-screen place-items-center px-4 py-10">
      <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} className="glass-strong w-full max-w-md p-6 sm:p-8">
        <Logo />
        {children}
      </motion.div>
    </div>
  );
}

export default function LoginPage() {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      const r = await api.login(username.trim(), password);
      setToken(r.access_token);
    } catch (x) {
      setErr(x instanceof ApiError ? x.message : String(x));
      setPassword("");
    } finally {
      setBusy(false);
    }
  };
  return (
    <Shell>
      <h1 className="mt-6 text-2xl font-extrabold text-ink-900">เข้าสู่ระบบ</h1>
      <p className="mt-1 text-sm text-ink-500">สำหรับผู้ดูแลระบบ ครู และนักเรียน</p>
      <form onSubmit={submit} className="mt-6 space-y-4">
        <label className="block" htmlFor="login-username">
          <span className="text-sm font-semibold text-ink-700">ชื่อผู้ใช้</span>
          <input id="login-username" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" required autoFocus
            autoCapitalize="none" spellCheck={false}
            className="mt-1 w-full rounded-2xl border border-sage-100 bg-white px-4 py-3 text-sm focus:border-sage-400 focus:outline-none focus:ring-2 focus:ring-sage-200" />
        </label>
        <PasswordInput id="login-password" label="รหัสผ่าน" value={password} onChange={setPassword} autoComplete="current-password" />
        {err && <p role="alert" className="rounded-2xl border border-rose-100 bg-rose-50 px-4 py-2 text-sm text-rose-700">{err}</p>}
        <button className="btn-primary w-full py-3" disabled={busy || !username || !password}><LogIn size={16} /> {busy ? "กำลังตรวจสอบ..." : "เข้าสู่ระบบ"}</button>
      </form>
      <p className="mt-5 flex items-start gap-2 text-xs text-ink-400"><ShieldCheck size={14} className="mt-0.5 shrink-0" />
        ลืมรหัสผ่านหรือบัญชีถูกล็อก ให้ติดต่อผู้ดูแลระบบเพื่อรีเซ็ต · ผู้ที่สแกน QR Code ดูตารางได้โดยไม่ต้องเข้าสู่ระบบ</p>
    </Shell>
  );
}

/** Shown instead of the app while the account must change its (temporary) password. */
export function ChangePasswordPage({ me, forced, onDone }: { me: Me; forced?: boolean; onDone?: () => void }) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [ok, setOk] = useState(false);
  const mismatch = again.length > 0 && next !== again;
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (next !== again) return;
    setBusy(true);
    setErr(null);
    try {
      const r = await api.changePassword(current, next);
      setOk(true);
      setToken(r.access_token);
      onDone?.();
    } catch (x) {
      setErr(x instanceof ApiError ? x.message : String(x));
    } finally {
      setBusy(false);
    }
  };
  const form = (
    <form onSubmit={submit} className="mt-6 space-y-4">
      <PasswordInput id="pw-current" label={forced ? "รหัสผ่านชั่วคราว (ที่ได้รับจากผู้ดูแล)" : "รหัสผ่านปัจจุบัน"} value={current} onChange={setCurrent} autoComplete="current-password" />
      <PasswordInput id="pw-new" label="รหัสผ่านใหม่" value={next} onChange={setNext} autoComplete="new-password" />
      <PasswordInput id="pw-again" label="ยืนยันรหัสผ่านใหม่" value={again} onChange={setAgain} autoComplete="new-password" />
      <p className="text-xs text-ink-400">อย่างน้อย 8 ตัวอักษร ไม่ซ้ำกับชื่อผู้ใช้ และไม่ใช่รหัสที่เดาง่าย เช่น 12345678</p>
      {mismatch && <p className="text-sm text-rose-600">รหัสผ่านใหม่สองช่องไม่ตรงกัน</p>}
      {err && <p role="alert" className="rounded-2xl border border-rose-100 bg-rose-50 px-4 py-2 text-sm text-rose-700">{err}</p>}
      {ok && !forced && <p className="rounded-2xl border border-sage-100 bg-sage-50 px-4 py-2 text-sm text-sage-800">เปลี่ยนรหัสผ่านเรียบร้อย อุปกรณ์อื่นที่เคยเข้าสู่ระบบไว้จะต้องเข้าสู่ระบบใหม่</p>}
      <button className="btn-primary w-full py-3" disabled={busy || !current || !next || mismatch}><KeyRound size={16} /> {busy ? "กำลังบันทึก..." : "เปลี่ยนรหัสผ่าน"}</button>
    </form>
  );
  if (!forced) return form;
  return (
    <Shell>
      <h1 className="mt-6 text-2xl font-extrabold text-ink-900">ตั้งรหัสผ่านใหม่</h1>
      <p className="mt-1 text-sm text-ink-500">สวัสดี {me.user} — กรุณาเปลี่ยนรหัสผ่านชั่วคราวก่อนเริ่มใช้งาน</p>
      {form}
      <button className="btn-ghost mt-3 w-full" onClick={async () => { try { await api.logout(); } catch { /* ignore */ } clearToken(); }}>ออกจากระบบ</button>
    </Shell>
  );
}
