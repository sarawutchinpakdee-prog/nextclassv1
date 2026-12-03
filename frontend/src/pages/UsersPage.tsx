import { AnimatePresence } from "framer-motion";
import { Copy, KeyRound, Lock, LockOpen, Pencil, Power, RefreshCw, UserPlus, Users } from "lucide-react";
import { useState } from "react";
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

interface FormState { username: string; display_name: string; role: Role; teacher_id: string; class_id: string }
const EMPTY: FormState = { username: "", display_name: "", role: "teacher", teacher_id: "", class_id: "" };

function LinkSelect({ data, role, teacherId, classId, onChange }: {
  data: UsersData; role: Role; teacherId: string; classId: string; onChange: (k: "teacher_id" | "class_id", v: string) => void;
}) {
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

export default function UsersPage() {
  const perms = usePerms();
  const { me } = useMe();
  const users = useAsync(() => api.users(), [perms.isAdmin]);
  const [form, setForm] = useState<FormState>(EMPTY);
  const [busy, setBusy] = useState(false);
  const [secret, setSecret] = useState<{ username: string; password: string } | null>(null);
  const [edit, setEdit] = useState<Account | null>(null);
  const [editForm, setEditForm] = useState<FormState>(EMPTY);
  const [confirm, setConfirm] = useState<{ kind: "reset" | "toggle"; acc: Account } | null>(null);
  const [toast, setToast] = useState<{ kind: "success" | "error"; message: string } | null>(null);
  const [q, setQ] = useState("");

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
        teacher_id: form.role === "teacher" ? form.teacher_id : null, class_id: form.role === "student" ? form.class_id : null });
      if (r.temporary_password) setSecret({ username: r.user.username, password: r.temporary_password });
      setForm({ ...EMPTY, role: form.role });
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
  async function doConfirm() {
    if (!confirm) return;
    setBusy(true);
    try {
      if (confirm.kind === "reset") {
        const r = await api.resetPassword(confirm.acc.id);
        if (r.temporary_password) setSecret({ username: r.user.username, password: r.temporary_password });
      } else {
        await api.updateUser(confirm.acc.id, { active: !confirm.acc.active });
        setToast({ kind: "success", message: `${confirm.acc.active ? "ปิด" : "เปิด"}ใช้งานบัญชี ${confirm.acc.username} แล้ว` });
      }
      setConfirm(null);
      await users.reload();
    } catch (e) { fail(e); setConfirm(null); } finally { setBusy(false); }
  }
  async function unlock(a: Account) {
    try { await api.unlockUser(a.id); setToast({ kind: "success", message: `ปลดล็อก ${a.username} แล้ว` }); await users.reload(); } catch (e) { fail(e); }
  }

  const list = (data?.users ?? []).filter((u) => !q || `${u.username} ${u.display_name} ${u.teacher_id ?? ""} ${u.class_id ?? ""}`.toLowerCase().includes(q.toLowerCase()));
  const canCreate = form.username.trim().length >= 3 && (form.role !== "teacher" || form.teacher_id) && (form.role !== "student" || form.class_id);

  return (
    <>
      <PageHeader title="ผู้ใช้งาน" subtitle="สร้างบัญชีครู นักเรียน และผู้ดูแล · ผูกบัญชีกับครูหรือกลุ่มเรียน · บัญชีไม่ถูกลบ ใช้การปิดใช้งานแทน"
        actions={<button className="btn-ghost" onClick={users.reload} disabled={users.loading}><RefreshCw size={16} className={users.loading ? "animate-spin" : ""} /> รีเฟรช</button>} />
      {users.error && !data ? <ApiErrorState error={users.errorObj ?? users.error} onRetry={users.reload} admin /> : !data ? <PageSkeleton cards={2} /> : (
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
                <input className={inputCls} value={form.display_name} onChange={(e) => setForm({ ...form, display_name: e.target.value })} /></label>
              {form.role === "student" && <p className="text-xs text-ink-400">บัญชีนักเรียนหนึ่งบัญชีใช้ได้กับทั้งกลุ่มเรียน หรือสร้างหลายบัญชีผูกกลุ่มเดียวกันก็ได้</p>}
              <button className="btn-primary w-full" disabled={busy || !canCreate}><UserPlus size={16} /> สร้างบัญชี</button>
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
                        <td className="py-2.5 pr-3"><div className="font-semibold text-ink-900">{u.display_name}</div><div className="text-xs text-ink-400">{u.username}</div></td>
                        <td className="pr-3"><span className={cn("chip", ROLE_TONE[u.role])}>{u.role_th}</span></td>
                        <td className="pr-3 text-xs">{u.scope ? <>{u.scope.id} {u.scope.found ? <span className="text-ink-400">· {u.scope.name}</span> : <span className="text-amber-600">· ไม่พบในข้อมูล</span>}</> : "—"}</td>
                        <td className="pr-3 text-xs">
                          {!u.active ? <span className="chip bg-ink-50 text-ink-500">ปิดใช้งาน</span>
                            : u.locked ? <span className="chip bg-amber-50 text-amber-700">ล็อกชั่วคราว</span>
                            : u.must_change_password ? <span className="chip bg-sky-50 text-sky-700">รอเปลี่ยนรหัส</span>
                            : <span className="chip bg-sage-50 text-sage-700">ใช้งาน</span>}
                        </td>
                        <td className="pr-3 text-xs text-ink-500">{u.last_login_at ? fmtDate(u.last_login_at) : "—"}</td>
                        <td className="whitespace-nowrap text-right">
                          <button className="rounded-lg p-1.5 text-ink-500 hover:bg-sage-50" title="แก้ไข" aria-label={`แก้ไข ${u.username}`}
                            onClick={() => { setEdit(u); setEditForm({ username: u.username, display_name: u.display_name, role: u.role, teacher_id: u.teacher_id ?? "", class_id: u.class_id ?? "" }); }}><Pencil size={15} /></button>
                          <button className="rounded-lg p-1.5 text-ink-500 hover:bg-sage-50" title="รีเซ็ตรหัสผ่าน" aria-label={`รีเซ็ตรหัสผ่าน ${u.username}`} onClick={() => setConfirm({ kind: "reset", acc: u })}><KeyRound size={15} /></button>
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

      <ConfirmDialog open={!!confirm} busy={busy} onClose={() => setConfirm(null)} onConfirm={doConfirm}
        danger={confirm?.kind === "toggle" && confirm.acc.active}
        title={confirm?.kind === "reset" ? "รีเซ็ตรหัสผ่าน" : confirm?.acc.active ? "ปิดใช้งานบัญชี" : "เปิดใช้งานบัญชี"}
        confirmLabel={confirm?.kind === "reset" ? "สร้างรหัสผ่านชั่วคราวใหม่" : confirm?.acc.active ? "ปิดใช้งาน" : "เปิดใช้งาน"}
        body={confirm?.kind === "reset" ? `สร้างรหัสผ่านชั่วคราวใหม่ให้ ${confirm.acc.username} — รหัสเดิมใช้ไม่ได้ทันที และผู้ใช้ถูกออกจากระบบทุกอุปกรณ์`
          : confirm?.acc.active ? `${confirm.acc.username} จะเข้าสู่ระบบไม่ได้ (ข้อมูลบัญชียังอยู่ เปิดใช้งานใหม่ได้ภายหลัง)` : `${confirm?.acc.username ?? ""} จะเข้าสู่ระบบได้อีกครั้ง`} />

      <AnimatePresence>{toast && <Toast {...toast} onClose={() => setToast(null)} />}</AnimatePresence>
    </>
  );
}
