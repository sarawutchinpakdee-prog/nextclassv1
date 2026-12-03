import { AnimatePresence } from "framer-motion";
import { Check, Copy, Eye, EyeOff, KeyRound, Lock, LockOpen, Pencil, Power, RefreshCw, UserCheck, UserPlus, Users, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { ApiErrorState, ConfirmDialog, EmptyState, Modal, PageSkeleton } from "../components/states";
import { Card, CardHeader, PageHeader, Toast } from "../components/ui";
import { api } from "../lib/api";
import { cn } from "../lib/meta";
import { useMe, usePerms } from "../lib/me";
import { fmtDate } from "../lib/timetable";
import type { Account, Role, UsersData } from "../lib/types";
import { useAsync } from "../lib/useAsync";

const ROLE_TONE: Record<Role, string> = {
  admin: "bg-rose-50 text-rose-700", teacher: "bg-sage-100 text-sage-800", student: "bg-sky-50 text-sky-700", viewer: "bg-ink-50 text-ink-600",
};
const inputCls = "mt-1 w-full rounded-xl border border-sage-100 bg-white px-3 py-2 text-sm focus:border-sage-400 focus:outline-none";

interface FormState { username: string; display_name: string; role: Role; teacher_id: string; class_id: string; password: string }
const EMPTY: FormState = { username: "", display_name: "", role: "teacher", teacher_id: "", class_id: "", password: "" };
const USERNAME_RE = /^[a-z0-9][a-z0-9._@-]{2,63}$/;

function LinkSelect({ data, role, teacherId, classId, onChange }: {
  data: UsersData; role: Role; teacherId: string; classId: string; onChange: (k: "teacher_id" | "class_id", v: string) => void;
}) {
  if (role === "teacher" && data.teachers.length === 0) return <NoLinkData what="ครู" />;
  if (role === "student" && data.classes.length === 0) return <NoLinkData what="กลุ่มเรียน" />;
  if (role === "teacher") return (
    <label className="block text-sm"><span className="font-semibold text-ink-700">ผูกกับครู</span>
      <select className={inputCls} value={teacherId} onChange={(e) => onChange("teacher_id", e.target.value)} required>
        <option value="">— เลือกครู —</option>
        {data.teachers.map((t) => <option key={t.id} value={t.id}>{t.id} · {t.name}</option>)}
      </select></label>
  );
  if (role === "student") return (
    <label className="block text-sm"><span className="font-semibold text-ink-700">ผูกกับกลุ่มเรียน</span>
      <select className={inputCls} value={classId} onChange={(e) => onChange("class_id", e.target.value)} required>
        <option value="">— เลือกกลุ่มเรียน —</option>
        {data.classes.map((c) => <option key={c.id} value={c.id}>{c.id} · {c.name}</option>)}
      </select></label>
  );
  return <p className="text-xs text-ink-400">{role === "admin" ? "Admin จัดการได้ทุกอย่าง รวมถึงบัญชีผู้ใช้" : "Viewer ดูข้อมูลทั้งหมดได้อย่างเดียว"}</p>;
}

function NoLinkData({ what }: { what: string }) {
  return (
    <div className="rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800" data-no-link-data>
      ยังไม่มีข้อมูล{what}ในระบบ บัญชีบทบาทนี้ต้องผูกกับ{what}ที่มีอยู่ กรุณา <Link to="/import" className="font-semibold underline">นำเข้าข้อมูล CSV</Link> ก่อน
      หรือเลือกบทบาท ผู้ดูแลระบบ / Viewer แทน
    </div>
  );
}

/** Teachers who registered on the login page and wait for an Admin: pick which teacher in the data they are, then approve. */
function PendingTeachers({ data, onDone, onError }: { data: UsersData; onDone: (msg: string) => Promise<void>; onError: (e: unknown) => void }) {
  const pending = data.users.filter((u) => u.approval === "pending");
  const [pick, setPick] = useState<Record<number, string>>({});
  const [busyId, setBusyId] = useState<number | null>(null);
  if (pending.length === 0) return null;
  const guess = (u: Account) => data.teachers.find((t) => t.name.replace(/\s+/g, "") && u.display_name.replace(/\s+/g, "").includes(t.name.replace(/\s+/g, "")))?.id ?? "";
  async function run(u: Account, approve: boolean) {
    setBusyId(u.id);
    try {
      if (approve) await api.approveUser(u.id, pick[u.id] ?? guess(u));
      else await api.rejectUser(u.id);
      await onDone(approve ? `อนุมัติ ${u.display_name} แล้ว เข้าสู่ระบบได้ทันที` : `ไม่อนุมัติ ${u.display_name}`);
    } catch (e) { onError(e); } finally { setBusyId(null); }
  }
  return (
    <Card className="mb-6 border-amber-200" data-pending-teachers>
      <CardHeader icon={UserCheck} title={`ครูรออนุมัติ (${pending.length})`} subtitle="ครูที่ลงทะเบียนเองจากหน้าเข้าสู่ระบบ เลือกว่าเป็นครูคนไหนในข้อมูล แล้วกดอนุมัติ" />
      <div className="space-y-3">
        {pending.map((u) => {
          const tid = pick[u.id] ?? guess(u);
          return (
            <div key={u.id} className="flex flex-col gap-3 rounded-2xl border border-sage-100 bg-white p-3 lg:flex-row lg:items-center" data-pending={u.username}>
              <div className="min-w-0 flex-1">
                <div className="font-semibold text-ink-900">{u.display_name}</div>
                <div className="text-xs text-ink-500">{u.email ?? u.username}{u.phone ? ` · โทร ${u.phone}` : ""} · ลงทะเบียน {fmtDate(u.created_at)}</div>
              </div>
              {data.teachers.length === 0 ? <NoLinkData what="ครู" /> : (
                <select className={cn(inputCls, "mt-0 lg:w-64")} value={tid} onChange={(e) => setPick({ ...pick, [u.id]: e.target.value })} aria-label={`ผูก ${u.display_name} กับครู`}>
                  <option value="">— เลือกครู —</option>
                  {data.teachers.map((t) => <option key={t.id} value={t.id}>{t.id} · {t.name}</option>)}
                </select>
              )}
              <div className="flex gap-2">
                <button className="btn-primary" disabled={!tid || busyId === u.id} onClick={() => run(u, true)}><Check size={15} /> อนุมัติ</button>
                <button className="btn-ghost text-rose-600" disabled={busyId === u.id} onClick={() => run(u, false)}><X size={15} /> ไม่อนุมัติ</button>
              </div>
            </div>
          );
        })}
      </div>
    </Card>
  );
}

export default function UsersPage() {
  const perms = usePerms();
  const { me } = useMe();
  const users = useAsync(() => api.users(), [perms.isAdmin]);
  const [form, setForm] = useState<FormState>(EMPTY);
  const [busy, setBusy] = useState(false);
  const [secret, setSecret] = useState<{ username: string; password: string } | null>(null);
  const [edit, setEdit] = useState<Account | null>(null);
  const [editForm, setEditForm] = useState<FormState>(EMPTY);
  const [confirm, setConfirm] = useState<{ kind: "toggle"; acc: Account } | null>(null);
  const [reset, setReset] = useState<Account | null>(null);
  const [resetForm, setResetForm] = useState({ mode: "generate" as "generate" | "manual", password: "", confirm: "", mustChange: true });
  const [showResetPw, setShowResetPw] = useState(false);
  const [toast, setToast] = useState<{ kind: "success" | "error"; message: string } | null>(null);
  const [q, setQ] = useState("");
  const [showPw, setShowPw] = useState(false);

  if (!perms.loaded) return <PageSkeleton cards={2} />;
  if (!perms.isAdmin) return (
    <>
      <PageHeader title="ผู้ใช้งาน" />
      <EmptyState icon={Lock} tone="rose" title="เฉพาะ Admin เท่านั้น" body="การจัดการบัญชีผู้ใช้ต้องใช้สิทธิ์ Admin (ระบบหลังบ้านตรวจสอบสิทธิ์ทุกคำขอ)" />
    </>
  );
  const data = users.data;
  const fail = (e: unknown) => setToast({ kind: "error", message: e instanceof Error ? e.message : String(e) });

  async function create() {
    setBusy(true);
    try {
      const r = await api.createUser({ username: form.username.trim(), display_name: form.display_name.trim() || form.username.trim(), role: form.role,
        teacher_id: form.role === "teacher" ? form.teacher_id : null, class_id: form.role === "student" ? form.class_id : null,
        password: form.password || null });
      if (r.temporary_password) setSecret({ username: r.user.username, password: r.temporary_password });
      else setToast({ kind: "success", message: `สร้างบัญชี ${r.user.username} แล้ว (ต้องเปลี่ยนรหัสผ่านเมื่อเข้าสู่ระบบครั้งแรก)` });
      setForm({ ...EMPTY, role: form.role });
      setShowPw(false);
      await users.reload();
    } catch (e) { fail(e); } finally { setBusy(false); }
  }
  async function saveEdit() {
    if (!edit) return;
    setBusy(true);
    try {
      await api.updateUser(edit.id, { display_name: editForm.display_name, role: editForm.role,
        teacher_id: editForm.role === "teacher" ? editForm.teacher_id : null, class_id: editForm.role === "student" ? editForm.class_id : null });
      setEdit(null);
      setToast({ kind: "success", message: `บันทึกบัญชี ${edit.username} แล้ว` });
      await users.reload();
    } catch (e) { fail(e); } finally { setBusy(false); }
  }
  function openReset(a: Account) {
    setReset(a);
    setResetForm({ mode: "generate", password: "", confirm: "", mustChange: true });
    setShowResetPw(false);
  }
  const resetProblem = resetForm.mode === "manual"
    ? (resetForm.password.length < 8 ? "รหัสผ่านต้องยาวอย่างน้อย 8 ตัวอักษร"
      : resetForm.password !== resetForm.confirm ? "รหัสผ่านทั้งสองช่องไม่ตรงกัน" : null)
    : null;
  async function doReset() {
    if (!reset || resetProblem) return;
    setBusy(true);
    try {
      const r = resetForm.mode === "generate"
        ? await api.resetPassword(reset.id)
        : await api.resetPassword(reset.id, { password: resetForm.password, must_change: resetForm.mustChange });
      if (r.temporary_password) setSecret({ username: r.user.username, password: r.temporary_password });
      else setToast({ kind: "success", message: r.user.must_change_password
        ? `ตั้งรหัสผ่านใหม่ให้ ${r.user.username} แล้ว (ต้องเปลี่ยนเมื่อเข้าสู่ระบบครั้งถัดไป)`
        : `ตั้งรหัสผ่านใหม่ให้ ${r.user.username} แล้ว` });
      setReset(null);
      setResetForm({ mode: "generate", password: "", confirm: "", mustChange: true });
      await users.reload();
    } catch (e) { fail(e); } finally { setBusy(false); }
  }
  async function doConfirm() {
    if (!confirm) return;
    setBusy(true);
    try {
      await api.updateUser(confirm.acc.id, { active: !confirm.acc.active });
      setToast({ kind: "success", message: confirm.acc.active ? `ปิดใช้งานบัญชี ${confirm.acc.username} แล้ว` : `เปิดใช้งานบัญชี ${confirm.acc.username} แล้ว` });
      setConfirm(null);
      await users.reload();
    } catch (e) { fail(e); setConfirm(null); } finally { setBusy(false); }
  }
  async function unlock(a: Account) {
    try { await api.unlockUser(a.id); setToast({ kind: "success", message: `ปลดล็อก ${a.username} แล้ว` }); await users.reload(); } catch (e) { fail(e); }
  }

  const list = (data?.users ?? []).filter((u) => !q || `${u.username} ${u.display_name} ${u.teacher_id ?? ""} ${u.class_id ?? ""} ${u.phone ?? ""}`.toLowerCase().includes(q.toLowerCase()));
  const uname = form.username.trim().toLowerCase();
  const missing: string[] = [];
  if (form.role === "teacher" && !form.teacher_id) missing.push(data && data.teachers.length === 0 ? "ข้อมูลครู (ยังไม่ได้นำเข้า)" : "เลือกครูที่จะผูก");
  if (form.role === "student" && !form.class_id) missing.push(data && data.classes.length === 0 ? "ข้อมูลกลุ่มเรียน (ยังไม่ได้นำเข้า)" : "เลือกกลุ่มเรียนที่จะผูก");
  if (!uname) missing.push("ชื่อผู้ใช้");
  else if (!USERNAME_RE.test(uname)) missing.push("ชื่อผู้ใช้ต้องยาว 3–64 ตัว ใช้ a-z 0-9 . _ - @ (ภาษาอังกฤษเท่านั้น)");
  if (form.password && form.password.length < 8) missing.push("รหัสผ่านอย่างน้อย 8 ตัวอักษร (หรือเว้นว่างให้ระบบสร้าง)");
  const canCreate = missing.length === 0;

  return (
    <>
      <PageHeader title="ผู้ใช้งาน" subtitle="สร้างบัญชีครู นักเรียน และผู้ดูแล · ผูกบัญชีกับครูหรือกลุ่มเรียน · บัญชีไม่ถูกลบ ใช้การปิดใช้งานแทน"
        actions={<button className="btn-ghost" onClick={users.reload} disabled={users.loading}><RefreshCw size={16} className={users.loading ? "animate-spin" : ""} /> รีเฟรช</button>} />
      {users.error && !data ? <ApiErrorState error={users.errorObj ?? users.error} onRetry={users.reload} admin /> : !data ? <PageSkeleton cards={2} /> : (
        <>
        <PendingTeachers data={data} onError={fail}
          onDone={async (message) => { setToast({ kind: "success", message }); await users.reload(); }} />
        <div className="grid gap-6 xl:grid-cols-[22rem_1fr]">
          <Card>
            <CardHeader icon={UserPlus} title="สร้างบัญชีใหม่" subtitle="ระบบสร้างรหัสผ่านชั่วคราวให้ ผู้ใช้ต้องเปลี่ยนเมื่อเข้าสู่ระบบครั้งแรก" />
            <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); if (canCreate) void create(); }}>
              <label className="block text-sm"><span className="font-semibold text-ink-700">บทบาท</span>
                <select className={inputCls} value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value as Role })}>
                  {data.roles.map((r) => <option key={r.id} value={r.id}>{r.name} ({r.id})</option>)}
                </select></label>
              <LinkSelect data={data} role={form.role} teacherId={form.teacher_id} classId={form.class_id}
                onChange={(k, v) => {
                  const name = k === "teacher_id" ? data.teachers.find((t) => t.id === v)?.name : data.classes.find((c) => c.id === v)?.name;
                  setForm({ ...form, [k]: v, display_name: form.display_name || name || "", username: form.username || v.toLowerCase() });
                }} />
              <label className="block text-sm"><span className="font-semibold text-ink-700">ชื่อผู้ใช้ (สำหรับเข้าสู่ระบบ)</span>
                <input className={inputCls} value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} placeholder="เช่น t001 หรือ m1-1" autoCapitalize="none" spellCheck={false} /></label>
              <label className="block text-sm"><span className="font-semibold text-ink-700">ชื่อที่แสดง</span>
                <input className={inputCls} value={form.display_name} onChange={(e) => setForm({ ...form, display_name: e.target.value })} placeholder="เว้นว่าง = ใช้ชื่อผู้ใช้" /></label>
              <label className="block text-sm"><span className="font-semibold text-ink-700">รหัสผ่านชั่วคราว <span className="font-normal text-ink-400">(ไม่บังคับ)</span></span>
                <div className="relative">
                  <input className={cn(inputCls, "pr-10")} type={showPw ? "text" : "password"} value={form.password} autoComplete="new-password"
                    onChange={(e) => setForm({ ...form, password: e.target.value })} placeholder="เว้นว่าง = ระบบสุ่มให้" name="new-user-password" />
                  <button type="button" className="absolute right-2 top-1/2 mt-0.5 -translate-y-1/2 rounded-lg p-1 text-ink-400 hover:text-ink-700"
                    onClick={() => setShowPw(!showPw)} aria-label={showPw ? "ซ่อนรหัสผ่าน" : "แสดงรหัสผ่าน"}>{showPw ? <EyeOff size={15} /> : <Eye size={15} />}</button>
                </div></label>
              {form.role === "student" && <p className="text-xs text-ink-400">บัญชีนักเรียนหนึ่งบัญชีใช้ได้กับทั้งกลุ่มเรียน หรือสร้างหลายบัญชีผูกกลุ่มเดียวกันก็ได้</p>}
              {missing.length > 0 && (form.username || form.teacher_id || form.class_id || form.password || (form.role === "teacher" && data.teachers.length === 0) || (form.role === "student" && data.classes.length === 0)) && (
                <ul className="list-disc space-y-0.5 pl-5 text-xs text-amber-700" data-create-missing>{missing.map((m) => <li key={m}>{m}</li>)}</ul>
              )}
              <button type="submit" className="btn-primary w-full" disabled={busy || !canCreate}><UserPlus size={16} /> {busy ? "กำลังสร้าง..." : "สร้างบัญชี"}</button>
            </form>
          </Card>

          <Card>
            <CardHeader icon={Users} title={`บัญชีทั้งหมด (${data.users.length})`}
              action={<input value={q} onChange={(e) => setQ(e.target.value)} placeholder="ค้นหา..." className="w-40 rounded-xl border border-sage-100 bg-white px-3 py-1.5 text-sm" />} />
            {list.length === 0 ? <p className="py-6 text-center text-sm text-ink-400">ยังไม่มีบัญชี</p> : (
              <div className="overflow-x-auto scrollbar-thin">
                <table className="w-full min-w-[44rem] text-sm">
                  <thead><tr className="text-left text-xs text-ink-400"><th className="py-2 pr-3">ผู้ใช้</th><th className="pr-3">บทบาท</th><th className="pr-3">ผูกกับ</th><th className="pr-3">สถานะ</th><th className="pr-3">เข้าล่าสุด</th><th className="text-right">จัดการ</th></tr></thead>
                  <tbody>
                    {list.map((u) => (
                      <tr key={u.id} className={cn("border-t border-sage-50", !u.active && "opacity-60")} data-username={u.username}>
                        <td className="py-2.5 pr-3"><div className="font-semibold text-ink-900">{u.display_name}</div>
                          <div className="text-xs text-ink-400">{u.username}{u.phone ? ` · ${u.phone}` : ""}</div></td>
                        <td className="pr-3"><span className={cn("chip", ROLE_TONE[u.role])}>{u.role_th}</span></td>
                        <td className="pr-3 text-xs">{u.scope ? <>{u.scope.id} {u.scope.found ? <span className="text-ink-400">· {u.scope.name}</span> : <span className="text-amber-600">· ไม่พบในข้อมูล</span>}</> : "—"}</td>
                        <td className="pr-3 text-xs">
                          {u.approval === "pending" ? <span className="chip bg-amber-50 text-amber-700">รออนุมัติ</span>
                            : u.approval === "rejected" ? <span className="chip bg-rose-50 text-rose-600">ไม่อนุมัติ</span>
                            : !u.active ? <span className="chip bg-ink-50 text-ink-500">ปิดใช้งาน</span>
                            : u.locked ? <span className="chip bg-amber-50 text-amber-700">ล็อกชั่วคราว</span>
                            : u.must_change_password ? <span className="chip bg-sky-50 text-sky-700">รอเปลี่ยนรหัส</span>
                            : <span className="chip bg-sage-50 text-sage-700">ใช้งาน</span>}
                        </td>
                        <td className="pr-3 text-xs text-ink-500">{u.last_login_at ? fmtDate(u.last_login_at) : "—"}</td>
                        <td className="whitespace-nowrap text-right">
                          <button className="rounded-lg p-1.5 text-ink-500 hover:bg-sage-50" title="แก้ไข" aria-label={`แก้ไข ${u.username}`}
                            onClick={() => { setEdit(u); setEditForm({ username: u.username, display_name: u.display_name, role: u.role, teacher_id: u.teacher_id ?? "", class_id: u.class_id ?? "", password: "" }); }}><Pencil size={15} /></button>
                          {u.id === me?.account_id
                            ? <Link to="/account" className="inline-block rounded-lg p-1.5 text-ink-500 hover:bg-sage-50" title="เปลี่ยนรหัสผ่านของฉัน" aria-label="เปลี่ยนรหัสผ่านของฉัน"><KeyRound size={15} /></Link>
                            : <button className="rounded-lg p-1.5 text-ink-500 hover:bg-sage-50" title="ตั้ง/รีเซ็ตรหัสผ่าน" aria-label={`รีเซ็ตรหัสผ่าน ${u.username}`} onClick={() => openReset(u)}><KeyRound size={15} /></button>}
                          {u.locked && <button className="rounded-lg p-1.5 text-amber-600 hover:bg-amber-50" title="ปลดล็อก" aria-label={`ปลดล็อก ${u.username}`} onClick={() => unlock(u)}><LockOpen size={15} /></button>}
                          {u.id !== me?.account_id && <button className={cn("rounded-lg p-1.5 hover:bg-rose-50", u.active ? "text-rose-500" : "text-sage-600")} title={u.active ? "ปิดใช้งาน" : "เปิดใช้งาน"}
                            aria-label={`${u.active ? "ปิดใช้งาน" : "เปิดใช้งาน"} ${u.username}`} onClick={() => setConfirm({ kind: "toggle", acc: u })}><Power size={15} /></button>}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </div>
        </>
      )}

      <Modal open={!!secret} onClose={() => setSecret(null)} title="รหัสผ่านชั่วคราว"
        footer={<button className="btn-primary" onClick={() => setSecret(null)}>เสร็จแล้ว</button>}>
        {secret && (
          <div className="space-y-3 text-sm">
            <p>ส่งข้อมูลนี้ให้เจ้าของบัญชี <b>{secret.username}</b> แบบส่วนตัว รหัสนี้จะแสดงเพียงครั้งเดียว และต้องเปลี่ยนเมื่อเข้าสู่ระบบครั้งแรก</p>
            <div className="flex items-center justify-between gap-2 rounded-2xl border border-sage-100 bg-sage-50 px-4 py-3 font-mono text-lg" data-temp-password>
              <span>{secret.password}</span>
              <button className="btn-ghost px-2 py-1" onClick={() => navigator.clipboard?.writeText(secret.password).then(() => setToast({ kind: "success", message: "คัดลอกแล้ว" }), () => undefined)}><Copy size={14} /> คัดลอก</button>
            </div>
          </div>
        )}
      </Modal>

      <Modal open={!!edit} onClose={() => setEdit(null)} title={`แก้ไขบัญชี ${edit?.username ?? ""}`}
        footer={<><button className="btn-ghost" onClick={() => setEdit(null)}>ยกเลิก</button><button className="btn-primary" onClick={saveEdit} disabled={busy}>บันทึก</button></>}>
        {edit && data && (
          <div className="space-y-3">
            <label className="block text-sm"><span className="font-semibold text-ink-700">ชื่อที่แสดง</span>
              <input className={inputCls} value={editForm.display_name} onChange={(e) => setEditForm({ ...editForm, display_name: e.target.value })} /></label>
            <label className="block text-sm"><span className="font-semibold text-ink-700">บทบาท</span>
              <select className={inputCls} value={editForm.role} onChange={(e) => setEditForm({ ...editForm, role: e.target.value as Role })} disabled={edit.id === me?.account_id}>
                {data.roles.map((r) => <option key={r.id} value={r.id}>{r.name} ({r.id})</option>)}
              </select></label>
            <LinkSelect data={data} role={editForm.role} teacherId={editForm.teacher_id} classId={editForm.class_id} onChange={(k, v) => setEditForm({ ...editForm, [k]: v })} />
            <p className="text-xs text-ink-400">เปลี่ยนบทบาทแล้วผู้ใช้จะถูกออกจากระบบและต้องเข้าสู่ระบบใหม่</p>
          </div>
        )}
      </Modal>

      <Modal open={!!reset} onClose={() => setReset(null)} title={`ตั้งรหัสผ่านใหม่ให้ ${reset?.username ?? ""}`}
        footer={<><button className="btn-ghost" onClick={() => setReset(null)}>ยกเลิก</button>
          <button className="btn-primary" onClick={doReset} disabled={busy || !!resetProblem} data-reset-submit>
            {resetForm.mode === "generate" ? "สร้างรหัสผ่านชั่วคราวใหม่" : "บันทึกรหัสผ่านใหม่"}</button></>}>
        {reset && (
          <div className="space-y-3 text-sm">
            <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="วิธีตั้งรหัสผ่าน">
              {(["generate", "manual"] as const).map((m) => (
                <button key={m} type="button" role="radio" aria-checked={resetForm.mode === m}
                  onClick={() => setResetForm({ ...resetForm, mode: m, mustChange: m === "generate" ? true : resetForm.mustChange })}
                  className={cn("chip border px-3 py-1", resetForm.mode === m ? "border-sage-300 bg-sage-100 text-sage-800" : "border-sage-100 bg-white text-ink-500")}>
                  {m === "generate" ? "ให้ระบบสุ่มรหัสชั่วคราว" : "พิมพ์รหัสผ่านเอง"}</button>
              ))}
            </div>
            {resetForm.mode === "generate" ? (
              <p className="text-ink-500">ระบบจะสุ่มรหัสผ่านชั่วคราวและแสดงให้ดูครั้งเดียว ผู้ใช้ต้องเปลี่ยนรหัสเมื่อเข้าสู่ระบบครั้งถัดไป</p>
            ) : (
              <>
                <label className="block"><span className="font-semibold text-ink-700">รหัสผ่านใหม่</span>
                  <div className="relative">
                    <input className={cn(inputCls, "pr-10")} type={showResetPw ? "text" : "password"} value={resetForm.password} autoComplete="new-password"
                      name="reset-password" onChange={(e) => setResetForm({ ...resetForm, password: e.target.value })} placeholder="อย่างน้อย 8 ตัวอักษร" />
                    <button type="button" className="absolute right-2 top-1/2 mt-0.5 -translate-y-1/2 rounded-lg p-1 text-ink-400 hover:text-ink-700"
                      onClick={() => setShowResetPw(!showResetPw)} aria-label={showResetPw ? "ซ่อนรหัสผ่าน" : "แสดงรหัสผ่าน"}>{showResetPw ? <EyeOff size={15} /> : <Eye size={15} />}</button>
                  </div></label>
                <label className="block"><span className="font-semibold text-ink-700">ยืนยันรหัสผ่านใหม่</span>
                  <input className={inputCls} type={showResetPw ? "text" : "password"} value={resetForm.confirm} autoComplete="new-password"
                    name="reset-password-confirm" onChange={(e) => setResetForm({ ...resetForm, confirm: e.target.value })} /></label>
                <label className="flex items-start gap-2">
                  <input type="checkbox" className="mt-0.5" checked={resetForm.mustChange} onChange={(e) => setResetForm({ ...resetForm, mustChange: e.target.checked })} />
                  <span>ให้ผู้ใช้เปลี่ยนรหัสผ่านเองเมื่อเข้าสู่ระบบครั้งถัดไป <span className="text-ink-400">(แนะนำ)</span></span></label>
                {resetProblem && (resetForm.password || resetForm.confirm) && <p className="text-xs text-rose-600">{resetProblem}</p>}
              </>
            )}
            <p className="text-xs text-ink-400">รหัสเดิมใช้ไม่ได้ทันที ผู้ใช้ถูกออกจากระบบทุกอุปกรณ์ และถ้าบัญชีถูกล็อกอยู่จะปลดล็อกให้ด้วย</p>
          </div>
        )}
      </Modal>

      <ConfirmDialog open={!!confirm} busy={busy} onClose={() => setConfirm(null)} onConfirm={doConfirm}
        danger={!!confirm?.acc.active}
        title={confirm?.acc.active ? "ปิดใช้งานบัญชี" : "เปิดใช้งานบัญชี"}
        confirmLabel={confirm?.acc.active ? "ปิดใช้งาน" : "เปิดใช้งาน"}
        body={confirm?.acc.active ? `${confirm.acc.username} จะเข้าสู่ระบบไม่ได้ (ข้อมูลบัญชียังอยู่ เปิดใช้งานใหม่ได้ภายหลัง)` : `${confirm?.acc.username ?? ""} จะเข้าสู่ระบบได้อีกครั้ง`} />

      <AnimatePresence>{toast && <Toast {...toast} onClose={() => setToast(null)} />}</AnimatePresence>
    </>
  );
}
