import { AnimatePresence, motion } from "framer-motion";
import { BarChart3, Bot, CalendarRange, ClipboardList, Database, FileUp, GraduationCap, History, LayoutDashboard, Megaphone, Menu, PanelLeftClose, PanelLeftOpen, QrCode, Settings, ShieldCheck, UserCog } from "lucide-react";
import { useUnseenUpdate } from "../lib/changelog";
import UpdateBanner from "./UpdateBanner";
import { Fragment, useEffect, useState, type ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { api } from "../lib/api";
import { cn } from "../lib/meta";
import UserMenu from "./UserMenu";
import PrefToggles from "./PrefToggles";
import { useAsync } from "../lib/useAsync";
import { usePerms } from "../lib/me";
import type { Me } from "../lib/types";
import { useMediaQuery, useOnline } from "../lib/useMediaQuery";
import { OfflineBanner } from "./states";
import { NongTimeProvider, NongTimeWidget } from "./NongTime";

// The admin flow reads top to bottom as numbered steps (step = badge number); the rest is grouped by purpose.
type NavItem = { to: string; label: string; short: string; en: string; icon: typeof LayoutDashboard; mobile?: boolean; admin?: boolean; group: string; step?: number };
const FLOW = "ทำตามลำดับ 1 → 5";
const NAV: NavItem[] = [
  { to: "/", label: "แดชบอร์ด", short: "หน้าแรก", en: "Dashboard", icon: LayoutDashboard, mobile: true, group: "" },
  { to: "/import", label: "นำเข้าข้อมูล", short: "นำเข้า", en: "Import", icon: FileUp, admin: true, group: FLOW, step: 1 },
  { to: "/validator", label: "ตรวจสอบ → สร้างตาราง", short: "ตรวจสอบ", en: "Validate", icon: ShieldCheck, group: FLOW, step: 2 },
  { to: "/history", label: "ยืนยันตาราง/เวอร์ชัน", short: "ประวัติ", en: "Versions", icon: History, mobile: true, group: FLOW, step: 3 },
  { to: "/timetable", label: "ดูตารางเรียน", short: "ตาราง", en: "Timetable", icon: CalendarRange, mobile: true, group: FLOW, step: 4 },
  { to: "/analytics", label: "วิเคราะห์คุณภาพ", short: "วิเคราะห์", en: "Analytics", icon: BarChart3, mobile: true, group: FLOW, step: 5 },
  { to: "/requests", label: "คำขอ/สอนแทน", short: "คำขอ", en: "Requests", icon: ClipboardList, admin: true, group: "งานประจำวัน" },
  { to: "/share", label: "QR Code", short: "QR", en: "Share", icon: QrCode, admin: true, group: "งานประจำวัน" },
  { to: "/copilot", label: "น้องไทม์ AI", short: "น้องไทม์", en: "AI", icon: Bot, group: "งานประจำวัน" },
  { to: "/settings", label: "ตั้งค่าการจัดตาราง", short: "ตั้งค่า", en: "Schedule settings", icon: Settings, group: "ข้อมูลเพิ่มเติม" },
  { to: "/data", label: "จัดการข้อมูล", short: "ข้อมูล", en: "Data", icon: Database, group: "ข้อมูลเพิ่มเติม" },
  { to: "/students", label: "นักเรียนรายบุคคล", short: "นักเรียน", en: "Students", icon: GraduationCap, group: "ข้อมูลเพิ่มเติม" },
  { to: "/users", label: "ผู้ใช้งาน", short: "ผู้ใช้", en: "Users", icon: UserCog, admin: true, group: "ระบบ" },
  { to: "/changelog", label: "Log อัปเดต", short: "อัปเดต", en: "Updates", icon: Megaphone, group: "ระบบ" },
];
const SIDEBAR_KEY = "nextclass.sidebar";
function readSidebar(): boolean | null {
  try { const v = localStorage.getItem(SIDEBAR_KEY); return v === null ? null : v === "collapsed"; } catch { return null; }
}

/** Small dot: a new version whose update log this browser has not opened yet. */
function UnseenDot({ className }: { className?: string }) {
  return <span className={cn("absolute right-1.5 top-1.5 h-2 w-2 rounded-full bg-rose-500 ring-2 ring-white", className)} aria-label="มีอัปเดตใหม่" />;
}

function ApiStatus() {
  const { data, error, loading } = useAsync(() => api.health(), []);
  const ok = !!data && !error;
  return (
    <div className="flex items-center gap-2 rounded-full border border-sage-100 bg-white/70 px-3 py-1.5 text-xs font-semibold text-ink-500">
      <span className={cn("h-2 w-2 rounded-full", loading ? "bg-amber-400" : ok ? "bg-sage-500" : "bg-rose-500")}>
        {ok && <span className="block h-2 w-2 animate-ping rounded-full bg-sage-400 opacity-60" />}
      </span>
      {loading ? "กำลังเชื่อมต่อ" : ok ? `API · ${data!.database}` : "API offline"}
    </div>
  );
}

export function Logo({ compact = false }: { compact?: boolean }) {
  return (
    <div className="flex shrink-0 items-center gap-3">
      <img src="/logo-mark.png" alt="" className="h-10 w-10 rounded-2xl bg-white shadow-glass" />
      <div className={cn("leading-tight", compact && "hidden sm:block")}>
        <div className="text-[17px] font-extrabold tracking-tight text-ink-900">Next Class</div>
        <div className="text-[11px] font-medium text-ink-400">Smart Academic Timetable</div>
      </div>
    </div>
  );
}

export default function Layout({ children }: { children: ReactNode }) {
  const loc = useLocation();
  const perms = usePerms();
  const online = useOnline();
  // labels show by default; only narrow tablets start as an icon rail, and a choice made with the button is remembered
  const tablet = useMediaQuery("(min-width: 768px) and (max-width: 1023px)");
  const [collapsed, setCollapsedState] = useState<boolean | null>(readSidebar);
  const setCollapsed = (v: boolean) => { setCollapsedState(v); try { localStorage.setItem(SIDEBAR_KEY, v ? "collapsed" : "open"); } catch { /* private mode */ } };
  const [more, setMore] = useState(false);
  const isCollapsed = collapsed ?? tablet;
  const unseen = useUnseenUpdate();
  const nav = NAV.filter((n) => !n.admin || perms.isAdmin || !perms.loaded);
  useEffect(() => setMore(false), [loc.pathname]);
  const primary = nav.filter((n) => n.mobile);
  const rest = nav.filter((n) => !n.mobile);
  return (
    <NongTimeProvider>
    <div className={cn("min-h-screen transition-[padding] duration-300 print:pl-0", isCollapsed ? "md:pl-24" : "md:pl-72")}>
      {/* Sidebar: full on desktop, collapsible rail on tablet */}
      <aside className={cn("fixed inset-y-0 left-0 z-30 hidden p-4 transition-[width] duration-300 md:block print:hidden", isCollapsed ? "w-24" : "w-72")}>
        <div className="glass flex h-full flex-col p-3">
          <div className={cn("flex items-center", isCollapsed ? "justify-center" : "justify-between px-2 pt-2")}>
            {isCollapsed ? <img src="/logo-mark.png" alt="Next Class" className="h-10 w-10 rounded-2xl bg-white shadow-glass" /> : <Logo />}
          </div>
          <nav className="mt-6 flex flex-1 flex-col gap-1 overflow-y-auto scrollbar-thin" aria-label="เมนูหลัก">
            {nav.map(({ to, label, en, icon: Icon, group, step }, i) => (
              <Fragment key={to}>
              {group && group !== nav[i - 1]?.group && (isCollapsed
                ? <hr className="mx-4 my-1 border-sage-100" />
                : <div className="px-3 pb-0.5 pt-3 text-[11px] font-bold tracking-wide text-ink-400">{group}</div>)}
              <NavLink to={to} end={to === "/"} title={isCollapsed ? (step ? `ขั้นที่ ${step} · ${label}` : label) : undefined}
                className={({ isActive }) => cn("group relative flex items-center gap-3 rounded-2xl py-2.5 text-sm font-semibold transition",
                  isCollapsed ? "justify-center px-0" : "px-3", isActive ? "text-sage-800" : "text-ink-500 hover:bg-white/70 hover:text-ink-900",
                  // the thin line that joins one step to the next
                  !isCollapsed && !!step && !!nav[i + 1]?.step && "after:absolute after:left-[23px] after:top-[32px] after:h-5 after:w-px after:bg-sage-200")}>
                {({ isActive }) => (
                  <>
                    {isActive && <motion.span layoutId="nav-pill" className="absolute inset-0 rounded-2xl bg-sage-100/80" transition={{ type: "spring", bounce: 0.2, duration: 0.5 }} />}
                    {step && !isCollapsed
                      ? <span className={cn("relative grid h-6 w-6 shrink-0 place-items-center rounded-full border text-[11px] font-bold", isActive ? "border-sage-600 bg-sage-600 text-white" : "border-sage-300 bg-white text-sage-700")}>{step}</span>
                      : <Icon size={18} className="relative shrink-0" />}
                    {step && isCollapsed && <span className="absolute left-3 top-1 grid h-4 w-4 place-items-center rounded-full bg-sage-600 text-[9px] font-bold text-white">{step}</span>}
                    {!isCollapsed && <><span className="relative flex-1">{label}</span><span className="nav-en-hint relative text-[10px] font-medium text-ink-300">{en}</span></>}
                    {to === "/changelog" && unseen && <UnseenDot className={isCollapsed ? "right-5 top-2" : "right-2 top-1/2 -translate-y-1/2"} />}
                  </>
                )}
              </NavLink>
              </Fragment>
            ))}
          </nav>
          <button onClick={() => setCollapsed(!isCollapsed)} className="mt-2 flex items-center justify-center gap-2 rounded-2xl py-2 text-xs font-semibold text-ink-400 hover:bg-white/70 hover:text-ink-700"
            aria-label={isCollapsed ? "ขยายแถบเมนู" : "ย่อแถบเมนู"}>
            {isCollapsed ? <PanelLeftOpen size={18} /> : <><PanelLeftClose size={16} /> ย่อเมนู</>}
          </button>
        </div>
      </aside>

      {/* Top bar */}
      {/* z-[35]: above the timetable toolbar (z-30) so the user menu / logout panel is never covered; below drawers and modals (z-40+) */}
      <header className="sticky top-0 z-[35] px-4 pt-4 sm:px-6 md:px-8 print:hidden">
        <div className="glass flex items-center justify-between gap-2 px-4 py-3">
          <div className="md:hidden"><Logo compact /></div>
          <div className="hidden min-w-0 truncate text-sm text-ink-500 md:block">
            Next Class · <span className="font-semibold text-ink-700">Smart Academic Timetable</span>
          </div>
          <div className="flex items-center gap-2"><PrefToggles /><UserMenu /><span className="hidden sm:block"><ApiStatus /></span></div>
        </div>
        {!online && <div className="mt-2"><OfflineBanner /></div>}
      </header>

      <main className="px-4 pb-40 pt-6 sm:px-6 md:px-8 md:pb-24 print:p-0">
        <AnimatePresence mode="wait">
          <motion.div key={loc.pathname} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.18 }}>
            <UpdateBanner />
            {children}
          </motion.div>
        </AnimatePresence>
      </main>

      {/* Bottom nav (mobile) */}
      <nav className="fixed inset-x-3 bottom-3 z-30 md:hidden print:hidden" aria-label="เมนูหลัก (มือถือ)">
        <div className="glass-strong grid grid-cols-5 p-1.5">
          {primary.map(({ to, short, icon: Icon }) => (
            <NavLink key={to} to={to} end={to === "/"}
              className={({ isActive }) => cn("flex flex-col items-center gap-1 rounded-2xl py-2 text-[11px] font-semibold",
                isActive ? "bg-sage-100 text-sage-800" : "text-ink-500")}>
              <Icon size={19} />
              {short}
            </NavLink>
          ))}
          <button onClick={() => setMore(true)} className={cn("relative flex flex-col items-center gap-1 rounded-2xl py-2 text-[11px] font-semibold",
            rest.some((n) => loc.pathname.startsWith(n.to)) ? "bg-sage-100 text-sage-800" : "text-ink-500")} aria-label="เมนูเพิ่มเติม">
            <Menu size={19} /> เพิ่มเติม
            {unseen && <UnseenDot className="right-[30%] top-1.5" />}
          </button>
        </div>
      </nav>
      <AnimatePresence>
        {more && (
          <motion.div className="fixed inset-0 z-40 bg-ink-900/25 backdrop-blur-sm md:hidden" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={() => setMore(false)}>
            <motion.div onClick={(e) => e.stopPropagation()} initial={{ y: "100%" }} animate={{ y: 0 }} exit={{ y: "100%" }} transition={{ type: "spring", bounce: 0, duration: 0.3 }}
              className="glass-strong absolute inset-x-0 bottom-0 rounded-b-none p-4 pb-8">
              <div className="mx-auto mb-3 h-1 w-10 rounded-full bg-sage-200" />
              <div className="grid grid-cols-3 gap-2">
                {rest.map(({ to, label, icon: Icon }) => (
                  <NavLink key={to} to={to} className={({ isActive }) => cn("flex flex-col items-center gap-1.5 rounded-2xl px-2 py-3 text-center text-xs font-semibold",
                    isActive ? "bg-sage-100 text-sage-800" : "bg-white/70 text-ink-600")}>
                    <Icon size={20} /> {label}
                  </NavLink>
                ))}
              </div>
              <div className="mt-3 flex justify-center"><ApiStatus /></div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
      {/* น้องไทม์ AI: floating chat (staff get the full Copilot) */}
      <NongTimeWidget />
    </div>
    </NongTimeProvider>
  );
}

/** Teacher / student accounts: a single-page layout (their own timetable + account), no staff menus. */
export function PersonalLayout({ me, children }: { me: Me; children: ReactNode }) {
  const online = useOnline();
  const loc = useLocation();
  const unseen = useUnseenUpdate();
  return (
    <NongTimeProvider>
    <div className="min-h-screen">
      {/* z-[35]: above the timetable toolbar (z-30) so the user menu / logout panel is never covered; below drawers and modals (z-40+) */}
      <header className="sticky top-0 z-[35] px-4 pt-4 sm:px-6 md:px-8 print:hidden">
        <div className="glass flex items-center justify-between gap-2 px-4 py-3">
          <Logo compact />
          <nav className="flex items-center gap-1 text-sm font-semibold" aria-label="เมนูหลัก">
            <NavLink to="/" end className={({ isActive }) => cn("hidden rounded-2xl px-3 py-1.5 sm:block", isActive || !["/account", "/changelog"].includes(loc.pathname) ? "bg-sage-100 text-sage-800" : "text-ink-500 hover:bg-white/70")}>
              {me.role === "teacher" ? "ตารางสอนของฉัน" : "ตารางเรียนของฉัน"}
            </NavLink>
            <NavLink to="/changelog" title="Log อัปเดต" className={({ isActive }) => cn("relative flex items-center gap-1.5 rounded-2xl px-2.5 py-1.5 sm:px-3", isActive ? "bg-sage-100 text-sage-800" : "text-ink-500 hover:bg-white/70")}>
              <Megaphone size={15} /><span className="hidden lg:inline">Log อัปเดต</span>
              {unseen && <UnseenDot />}
            </NavLink>
            <PrefToggles />
            <UserMenu />
          </nav>
        </div>
        {!online && <div className="mt-2"><OfflineBanner /></div>}
      </header>
      <main className="px-4 pb-24 pt-6 sm:px-6 md:px-8 print:p-0"><UpdateBanner />{children}</main>
      {/* น้องไทม์ AI: answers only from this account's own timetable (enforced by the backend) */}
      <NongTimeWidget personal />
    </div>
    </NongTimeProvider>
  );
}
