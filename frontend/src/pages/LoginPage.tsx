import { motion } from "framer-motion";
import { BookOpen, Eye, EyeOff, GraduationCap, KeyRound, LogIn, ShieldCheck, UserCog, UserPlus } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, ApiError, clearToken, setToken, type LoginAs } from "../lib/api";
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

function Shell({ children, onLogoClick }: { children: React.ReactNode; onLogoClick?: () => void }) {
  const logo = <img src="/logo.png" alt="Next Class — Education · Innovation · Future" width={634} height={422}
    className="mx-auto mb-2 w-56 rounded-3xl bg-white sm:w-64" draggable={false} />;
  return (
    <div className="grid min-h-screen place-items-center px-4 py-10">
      <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} className="glass-strong w-full max-w-md p-6 sm:p-8">
        {onLogoClick
          ? <div onClick={onLogoClick} className="mx-auto block w-fit cursor-default select-none">{logo}</div>
          : logo}
        {children}
      </motion.div>
    </div>
  );
}

/** Login screen. While the system has no account yet it shows the "create the first Admin" form instead. */
export default function LoginPage() {
  const [setup, setSetup] = useState<{ needs_setup: boolean; allowed: boolean } | null>(null);
  const [oldBackend, setOldBackend] = useState(false);
  useEffect(() => {
    let alive = true;
    api.setupStatus().then((r) => { if (alive) setSetup(r); }).catch((e) => {
      if (!alive) return;
      if (e instanceof ApiError && e.status === 404) setOldBackend(true);  // API server still runs code from before this page existed
      setSetup({ needs_setup: false, allowed: false });
    });
    return () => { alive = false; };
  }, []);
  if (oldBackend) return (
    <Shell>
      <h1 className="mt-6 text-2xl font-extrabold text-ink-900">ต้องรีสตาร์ตเซิร์ฟเวอร์</h1>
      <p className="mt-3 rounded-2xl border border-amber-100 bg-amber-50 px-4 py-3 text-sm text-amber-800">
        เซิร์ฟเวอร์ API (หน้าต่างสีดำ "Next Class API (port 8000)") ยังรันโค้ดเวอร์ชันเก่าอยู่
        ปิดหน้าต่าง server ทั้งสองหน้าต่าง แล้วดับเบิลคลิก <b>start.bat</b> ใหม่ จากนั้นรีเฟรชหน้านี้</p>
      <button className="btn-primary mt-4 w-full py-3" onClick={() => window.location.reload()}>รีเฟรช</button>
    </Shell>
  );
  if (!setup) return <Shell><p className="mt-6 text-sm text-ink-500">กำลังโหลด...</p></Shell>;
  if (setup.allowed) return <FirstAdminSetup />;
  return <LoginOrRegister noAccounts={setup.needs_setup} />;
}

type ClassOption = { id: string; name: string };

function LoginOrRegister({ noAccounts }: { noAccounts: boolean }) {
  const [view, setView] = useState<"login" | "register">("login");
  const [classes, setClasses] = useState<ClassOption[] | null>(null);  // null = registration is off
  const [notice, setNotice] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    api.registerOptions().then((r) => { if (alive) setClasses(r.enabled ? r.classes : null); }).catch(() => { /* older API: no registration */ });
    return () => { alive = false; };
  }, []);
  if (view === "register" && classes)
    return <RegisterForm classes={classes} onBack={(msg) => { setNotice(msg ?? null); setView("login"); }} />;
  return <LoginForm noAccounts={noAccounts} notice={notice}
    onRegister={classes ? () => { setNotice(null); setView("register"); } : undefined} />;
}

/** Self-registration: a student signs in right away, a teacher waits for an Admin to approve the account. */
function RegisterForm({ classes, onBack }: { classes: ClassOption[]; onBack: (notice?: string) => void }) {
  const [role, setRole] = useState<"student" | "teacher">("student");
  const [first, setFirst] = useState("");
  const [last, setLast] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [classId, setClassId] = useState("");
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const mismatch = again.length > 0 && password !== again;
  const student = role === "student";
  const ready = first.trim() && last.trim() && phone.trim() && email.trim() && password && again && !mismatch && (!student || classId);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (password !== again) return;
    setBusy(true);
    setErr(null);
    try {
      const r = await api.register({ role, first_name: first.trim(), last_name: last.trim(), phone: phone.trim(), email: email.trim(),
        password, class_id: student ? classId : null });
      if (r.status === "active" && r.access_token) { setToken(r.access_token); return; }
      onBack(`ลงทะเบียนครูด้วย ${r.username} แล้ว — รอผู้ดูแลระบบอนุมัติก่อน จึงจะเข้าสู่ระบบได้`);
    } catch (x) {
      setErr(x instanceof ApiError ? x.message : String(x));
    } finally {
      setBusy(false);
    }
  };
  const field = "mt-1 w-full rounded-2xl border border-sage-100 bg-white px-4 py-3 text-sm focus:border-sage-400 focus:outline-none focus:ring-2 focus:ring-sage-200";
  const label = "text-sm font-semibold text-ink-700";
  return (
    <Shell>
      <h1 className="mt-6 text-2xl font-extrabold text-ink-900">ลงทะเบียน</h1>
      <p className="mt-1 text-sm text-ink-500">{student ? "นักเรียนเข้าสู่ระบบได้ทันทีหลังลงทะเบียน" : "บัญชีครูต้องรอผู้ดูแลระบบอนุมัติก่อนเข้าสู่ระบบ"}</p>
      <div role="tablist" aria-label="ลงทะเบียนในฐานะ" className="mt-5 grid grid-cols-2 gap-2">
        {([["student", "นักเรียน", GraduationCap], ["teacher", "ครู", BookOpen]] as const).map(([key, text, Icon]) => (
          <button key={key} type="button" role="tab" aria-selected={role === key} onClick={() => { setRole(key); setErr(null); }}
            className={`flex flex-col items-center gap-1 rounded-2xl border px-2 py-3 text-sm font-semibold transition ${role === key
              ? "border-sage-500 bg-sage-600 text-white shadow-sm" : "border-sage-100 bg-white text-ink-700 hover:border-sage-300"}`}>
            <Icon size={20} /> {text}
          </button>
        ))}
      </div>
      <form onSubmit={submit} className="mt-5 space-y-4">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <label className="block" htmlFor="reg-first"><span className={label}>ชื่อ</span>
            <input id="reg-first" value={first} onChange={(e) => setFirst(e.target.value)} autoComplete="given-name" required maxLength={100} className={field} />
          </label>
          <label className="block" htmlFor="reg-last"><span className={label}>นามสกุล</span>
            <input id="reg-last" value={last} onChange={(e) => setLast(e.target.value)} autoComplete="family-name" required maxLength={100} className={field} />
          </label>
        </div>
        <label className="block" htmlFor="reg-phone"><span className={label}>เบอร์โทรศัพท์</span>
          <input id="reg-phone" type="tel" inputMode="tel" value={phone} onChange={(e) => setPhone(e.target.value)} autoComplete="tel" required
            maxLength={32} placeholder="เช่น 0812345678" className={field} />
        </label>
        <label className="block" htmlFor="reg-email"><span className={label}>อีเมล (ใช้เป็นชื่อผู้ใช้ตอนเข้าสู่ระบบ)</span>
          <input id="reg-email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" required
            maxLength={64} autoCapitalize="none" spellCheck={false} className={field} />
        </label>
        {student && (
          <label className="block" htmlFor="reg-class"><span className={label}>กลุ่มเรียน / ห้อง</span>
            <select id="reg-class" value={classId} onChange={(e) => setClassId(e.target.value)} required className={field}>
              <option value="">— เลือกกลุ่มเรียน —</option>
              {classes.map((c) => <option key={c.id} value={c.id}>{c.name}{c.name !== c.id ? ` (${c.id})` : ""}</option>)}
            </select>
            {classes.length === 0 && <span className="mt-1 block text-xs text-amber-700">ยังไม่มีข้อมูลกลุ่มเรียนในระบบ กรุณาติดต่อผู้ดูแลระบบ</span>}
          </label>
        )}
        <PasswordInput id="reg-password" label="รหัสผ่าน" value={password} onChange={setPassword} autoComplete="new-password" />
        <PasswordInput id="reg-again" label="ยืนยันรหัสผ่าน" value={again} onChange={setAgain} autoComplete="new-password" />
        <p className="text-xs text-ink-400">อย่างน้อย 8 ตัวอักษร ไม่ซ้ำกับอีเมล และไม่ใช่รหัสที่เดาง่าย เช่น 12345678</p>
        {mismatch && <p className="text-sm text-rose-600">รหัสผ่านสองช่องไม่ตรงกัน</p>}
        {err && <p role="alert" className="rounded-2xl border border-rose-100 bg-rose-50 px-4 py-2 text-sm text-rose-700">{err}</p>}
        <button className="btn-primary w-full py-3" disabled={busy || !ready}><UserPlus size={16} /> {busy ? "กำลังลงทะเบียน..." : "ลงทะเบียน"}</button>
      </form>
      <button type="button" className="btn-ghost mt-3 w-full" onClick={() => onBack()}>มีบัญชีอยู่แล้ว? เข้าสู่ระบบ</button>
    </Shell>
  );
}

const LOGIN_TABS: { key: LoginAs; label: string; hint: string; icon: typeof UserCog }[] = [
  { key: "teacher", label: "ครู", hint: "ดูตารางสอนของตนเองและกลุ่มที่สอน", icon: BookOpen },
  { key: "student", label: "นักเรียน", hint: "ดูตารางเรียนของกลุ่มตนเอง", icon: GraduationCap },
  { key: "admin", label: "ผู้ดูแลระบบ", hint: "จัดการข้อมูล จัดตาราง และบัญชีผู้ใช้", icon: UserCog },
];
const TAB_KEY = "nextclass.loginAs";
/** The Admin tab is hidden: tapping the logo this many times in a row (each tap within TAP_GAP_MS) reveals it.
 *  It only shows the tab — signing in as Admin still needs an Admin username and password. */
const ADMIN_TAPS = 3;
const TAP_GAP_MS = 800;

function LoginForm({ noAccounts, notice, onRegister }: { noAccounts: boolean; notice?: string | null; onRegister?: () => void }) {
  const [loginAs, setLoginAs] = useState<LoginAs>(() => {
    try { const v = localStorage.getItem(TAB_KEY); if (v === "teacher" || v === "student") return v; } catch { /* ignore */ }
    return "teacher";
  });
  const [adminMode, setAdminMode] = useState(false);
  const taps = useRef<{ n: number; at: number }>({ n: 0, at: 0 });
  const onLogoClick = () => {
    const now = Date.now();
    const n = now - taps.current.at <= TAP_GAP_MS ? taps.current.n + 1 : 1;
    taps.current = { n, at: now };
    if (n >= ADMIN_TAPS) {
      taps.current = { n: 0, at: 0 };
      setAdminMode(true);
      setLoginAs("admin");
      setErr(null);
    }
  };
  const tabs = adminMode ? LOGIN_TABS : LOGIN_TABS.filter((t) => t.key !== "admin");
  const tab = tabs.find((t) => t.key === loginAs) ?? tabs[0];
  const pick = (k: LoginAs) => {
    setLoginAs(k); setErr(null);
    if (k !== "admin") { setAdminMode(false); try { localStorage.setItem(TAB_KEY, k); } catch { /* ignore */ } }
  };
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      const r = await api.login(username.trim(), password, tab.key);
      setToken(r.access_token);
    } catch (x) {
      setErr(x instanceof ApiError ? x.message : String(x));
      setPassword("");
    } finally {
      setBusy(false);
    }
  };
  return (
    <Shell onLogoClick={onLogoClick}>
      <h1 className="mt-6 text-2xl font-extrabold text-ink-900">เข้าสู่ระบบ</h1>
      <p className="mt-1 text-sm text-ink-500">เลือกก่อนว่าจะเข้าสู่ระบบในฐานะใคร</p>
      <div role="tablist" aria-label="เข้าสู่ระบบในฐานะ" className={`mt-5 grid gap-2 ${tabs.length === 3 ? "grid-cols-3" : "grid-cols-2"}`}>
        {tabs.map(({ key, label, icon: Icon }) => (
          <button key={key} type="button" role="tab" aria-selected={tab.key === key} onClick={() => pick(key)}
            className={`flex flex-col items-center gap-1 rounded-2xl border px-2 py-3 text-sm font-semibold transition ${tab.key === key
              ? "border-sage-500 bg-sage-600 text-white shadow-sm" : "border-sage-100 bg-white text-ink-700 hover:border-sage-300"}`}>
            <Icon size={20} /> {label}
          </button>
        ))}
      </div>
      <p className="mt-2 text-center text-xs text-ink-400">{tab.hint}</p>
      {notice && <p role="status" className="mt-4 rounded-2xl border border-sage-100 bg-sage-50 px-4 py-2 text-sm text-sage-800">{notice}</p>}
      {noAccounts && <p className="mt-4 rounded-2xl border border-amber-100 bg-amber-50 px-4 py-2 text-sm text-amber-800">
        ยังไม่มีบัญชีผู้ใช้ในระบบ ผู้ดูแลเซิร์ฟเวอร์ต้องสร้าง Admin คนแรกด้วยคำสั่ง <code>python -m app.create_admin</code></p>}
      <form onSubmit={submit} className="mt-4 space-y-4">
        <label className="block" htmlFor="login-username">
          <span className="text-sm font-semibold text-ink-700">ชื่อผู้ใช้ / อีเมล</span>
          <input id="login-username" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" required autoFocus
            autoCapitalize="none" spellCheck={false}
            className="mt-1 w-full rounded-2xl border border-sage-100 bg-white px-4 py-3 text-sm focus:border-sage-400 focus:outline-none focus:ring-2 focus:ring-sage-200" />
        </label>
        <PasswordInput id="login-password" label="รหัสผ่าน" value={password} onChange={setPassword} autoComplete="current-password" />
        {err && <p role="alert" className="rounded-2xl border border-rose-100 bg-rose-50 px-4 py-2 text-sm text-rose-700">{err}</p>}
        <button className="btn-primary w-full py-3" disabled={busy || !username || !password}><LogIn size={16} /> {busy ? "กำลังตรวจสอบ..." : `เข้าสู่ระบบในฐานะ${tab.label}`}</button>
      </form>
      {onRegister && tab.key !== "admin" && (
        <p className="mt-4 text-center text-sm text-ink-500">ยังไม่มีบัญชี?{" "}
          <button type="button" onClick={onRegister} className="font-semibold text-sage-700 underline-offset-2 hover:underline">ลงทะเบียน</button></p>
      )}
      <p className="mt-5 flex items-start gap-2 text-xs text-ink-400"><ShieldCheck size={14} className="mt-0.5 shrink-0" />
        ลืมรหัสผ่านหรือบัญชีถูกล็อก ให้ติดต่อผู้ดูแลระบบเพื่อรีเซ็ต · ผู้ที่สแกน QR Code ดูตารางได้โดยไม่ต้องเข้าสู่ระบบ</p>
    </Shell>
  );
}

/** First run: no account exists yet, so the first Admin is created here and signed in right away. */
function FirstAdminSetup() {
  const [username, setUsername] = useState("admin");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const mismatch = again.length > 0 && password !== again;
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (password !== again) return;
    setBusy(true);
    setErr(null);
    try {
      const r = await api.setupFirstAdmin(username.trim(), displayName.trim(), password);
      setToken(r.access_token);
    } catch (x) {
      if (x instanceof ApiError && x.code === "already_setup") { window.location.reload(); return; }
      setErr(x instanceof ApiError ? x.message : String(x));
    } finally {
      setBusy(false);
    }
  };
  const field = "mt-1 w-full rounded-2xl border border-sage-100 bg-white px-4 py-3 text-sm focus:border-sage-400 focus:outline-none focus:ring-2 focus:ring-sage-200";
  return (
    <Shell>
      <h1 className="mt-6 text-2xl font-extrabold text-ink-900">สร้างบัญชี Admin คนแรก</h1>
      <p className="mt-1 text-sm text-ink-500">ระบบยังไม่มีบัญชีผู้ใช้ ตั้งชื่อผู้ใช้และรหัสผ่านของผู้ดูแลระบบก่อนเริ่มใช้งาน หลังจากนี้ทุกคนต้องเข้าสู่ระบบ</p>
      <form onSubmit={submit} className="mt-6 space-y-4">
        <label className="block" htmlFor="setup-username">
          <span className="text-sm font-semibold text-ink-700">ชื่อผู้ใช้</span>
          <input id="setup-username" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" required
            autoCapitalize="none" spellCheck={false} className={field} />
        </label>
        <label className="block" htmlFor="setup-name">
          <span className="text-sm font-semibold text-ink-700">ชื่อที่แสดง (ไม่บังคับ)</span>
          <input id="setup-name" value={displayName} onChange={(e) => setDisplayName(e.target.value)} placeholder="เช่น ฝ่ายวิชาการ" className={field} />
        </label>
        <PasswordInput id="setup-password" label="รหัสผ่าน" value={password} onChange={setPassword} autoComplete="new-password" />
        <PasswordInput id="setup-again" label="ยืนยันรหัสผ่าน" value={again} onChange={setAgain} autoComplete="new-password" />
        <p className="text-xs text-ink-400">อย่างน้อย 8 ตัวอักษร ไม่ซ้ำกับชื่อผู้ใช้ และไม่ใช่รหัสที่เดาง่าย เช่น 12345678</p>
        {mismatch && <p className="text-sm text-rose-600">รหัสผ่านสองช่องไม่ตรงกัน</p>}
        {err && <p role="alert" className="rounded-2xl border border-rose-100 bg-rose-50 px-4 py-2 text-sm text-rose-700">{err}</p>}
        <button className="btn-primary w-full py-3" disabled={busy || !username || !password || mismatch}><UserPlus size={16} /> {busy ? "กำลังสร้างบัญชี..." : "สร้างบัญชีและเข้าสู่ระบบ"}</button>
      </form>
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
      <PasswordInput id="pw-current" label={forced ? "รหัสผ่านที่ใช้เข้าสู่ระบบเมื่อสักครู่" : "รหัสผ่านปัจจุบัน"} value={current} onChange={setCurrent} autoComplete="current-password" />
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
