import { AnimatePresence } from "framer-motion";
import { Ban, Check, Copy, Download, ExternalLink, Link2, Lock, QrCode, RefreshCw } from "lucide-react";
import QRCode from "qrcode";
import { useEffect, useState } from "react";
import { ApiErrorState, ConfirmDialog, EmptyState, Modal, PageSkeleton } from "../components/states";
import { Card, CardHeader, PageHeader, Toast } from "../components/ui";
import { api } from "../lib/api";
import { cn } from "../lib/meta";
import { usePerms } from "../lib/me";
import { fmtDate } from "../lib/timetable";
import type { ShareCreate, ShareLink } from "../lib/types4";
import { useAsync } from "../lib/useAsync";

export const publicUrl = (l: { path: string }) => `${window.location.origin}${l.path}`;
const SCOPE_TH = { group: "กลุ่มเรียน", teacher: "ครู", room: "ห้อง", all: "ทั้งโรงเรียน" };

export function QrImage({ text, size = 220, className }: { text: string; size?: number; className?: string }) {
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    QRCode.toDataURL(text, { width: size * 2, margin: 1, errorCorrectionLevel: "M", color: { dark: "#2f4f4f", light: "#ffffff" } })
      .then((u) => alive && setSrc(u)).catch(() => alive && setSrc(null));
    return () => { alive = false; };
  }, [text, size]);
  return src ? <img src={src} width={size} height={size} alt={`QR Code: ${text}`} className={cn("rounded-2xl bg-white p-2 shadow-glass", className)} data-qr={text} />
    : <div style={{ width: size, height: size }} className="animate-pulse rounded-2xl bg-sage-100" />;
}

export default function SharePage() {
  const perms = usePerms();
  const links = useAsync(() => api.shareList(), [perms.manage_share]);
  const tt = useAsync(() => api.timetable(), []);
  const [form, setForm] = useState<ShareCreate>({ scope_type: "group", scope_id: null, label: "", expires_in_days: 120, never_expires: false, allow_export: false, pin_current_version: false });
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState<ShareLink | null>(null);
  const [revoke, setRevoke] = useState<ShareLink | null>(null);
  const [copied, setCopied] = useState<number | null>(null);
  const [toast, setToast] = useState<{ kind: "success" | "error"; message: string } | null>(null);

  if (!perms.loaded) return <PageSkeleton cards={2} />;
  if (!perms.manage_share) return (
    <>
      <PageHeader title="QR Code Viewer" />
      <EmptyState icon={Lock} tone="rose" title="เฉพาะ Admin เท่านั้น" body="การสร้างและยกเลิก QR Link ต้องใช้สิทธิ์ Admin (ระบบหลังบ้านตรวจสอบสิทธิ์ทุกคำขอ) — Viewer เปิดลิงก์ QR ที่ได้รับเพื่อดูตารางได้" />
    </>
  );

  const opts = tt.data?.options;
  const choices = form.scope_type === "group" ? opts?.groups : form.scope_type === "teacher" ? opts?.teachers : form.scope_type === "room" ? opts?.rooms : [];

  async function create() {
    setBusy(true);
    try {
      const l = await api.shareCreate({ ...form, label: form.label || null, scope_id: form.scope_type === "all" ? null : form.scope_id });
      setPreview(l);
      await links.reload();
    } catch (e) { setToast({ kind: "error", message: e instanceof Error ? e.message : String(e) }); } finally { setBusy(false); }
  }
  async function doRevoke() {
    if (!revoke) return;
    setBusy(true);
    try {
      await api.shareRevoke(revoke.id);
      setToast({ kind: "success", message: "ยกเลิกลิงก์แล้ว ผู้ที่สแกน QR นี้จะเปิดไม่ได้อีก" });
      setRevoke(null);
      await links.reload();
    } catch (e) { setToast({ kind: "error", message: e instanceof Error ? e.message : String(e) }); } finally { setBusy(false); }
  }
  async function copy(l: ShareLink) {
    try { await navigator.clipboard.writeText(publicUrl(l)); setCopied(l.id); setTimeout(() => setCopied(null), 1800); }
    catch { setToast({ kind: "error", message: "คัดลอกไม่ได้ (เบราว์เซอร์ไม่อนุญาต) — กรุณาคัดลอกจากช่อง URL" }); }
  }
  async function downloadPng(l: ShareLink) {
    const u = await QRCode.toDataURL(publicUrl(l), { width: 1024, margin: 2 });
    const a = document.createElement("a");
    a.href = u;
    a.download = `next-class-qr-${l.scope_type}-${l.scope_id ?? "all"}.png`;
    a.click();
  }

  return (
    <>
      <PageHeader title="QR Code Viewer" subtitle="สร้างลิงก์อ่านอย่างเดียวสำหรับนักเรียน/ครู — Token สุ่มแบบปลอดภัย ยกเลิกได้ทันที" />
      <div className="grid gap-4 lg:grid-cols-3">
        <Card>
          <CardHeader icon={QrCode} title="สร้าง QR Code" />
          {tt.error ? <ApiErrorState error={tt.errorObj ?? tt.error} admin /> : (
            <div className="space-y-3 text-sm">
              <div className="grid grid-cols-2 gap-1.5">
                {(Object.keys(SCOPE_TH) as ShareCreate["scope_type"][]).map((k) => (
                  <button key={k} onClick={() => setForm({ ...form, scope_type: k, scope_id: null })}
                    className={cn("rounded-xl border px-3 py-2 font-semibold", form.scope_type === k ? "border-sage-400 bg-sage-50 text-sage-800" : "border-sage-100 bg-white/70 text-ink-600")}>{SCOPE_TH[k]}</button>
                ))}
              </div>
              {form.scope_type !== "all" && (
                <label className="block text-xs font-semibold text-ink-500">เลือก{SCOPE_TH[form.scope_type]}
                  <select value={form.scope_id ?? ""} onChange={(e) => setForm({ ...form, scope_id: e.target.value || null })} className="mt-1 w-full rounded-xl border border-sage-100 bg-white px-3 py-2 text-sm">
                    <option value="">— เลือก —</option>
                    {choices?.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
                  </select>
                </label>
              )}
              <label className="block text-xs font-semibold text-ink-500">ชื่อเรียก (ไม่บังคับ)
                <input value={form.label ?? ""} onChange={(e) => setForm({ ...form, label: e.target.value })} maxLength={200} className="mt-1 w-full rounded-xl border border-sage-100 bg-white px-3 py-2 text-sm" placeholder="เช่น ติดหน้าห้อง ม.1/1" />
              </label>
              <label className="block text-xs font-semibold text-ink-500">อายุลิงก์
                <select value={form.never_expires ? "0" : String(form.expires_in_days)} onChange={(e) => setForm({ ...form, never_expires: e.target.value === "0", expires_in_days: e.target.value === "0" ? null : Number(e.target.value) })} className="mt-1 w-full rounded-xl border border-sage-100 bg-white px-3 py-2 text-sm">
                  {[7, 30, 120, 365].map((d) => <option key={d} value={d}>{d} วัน</option>)}
                  <option value="0">ไม่หมดอายุ (ยกเลิกเองได้)</option>
                </select>
              </label>
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.allow_export} onChange={(e) => setForm({ ...form, allow_export: e.target.checked })} className="accent-sage-600" /> อนุญาตให้ดาวน์โหลด (CSV/PDF/XLSX)</label>
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.pin_current_version} onChange={(e) => setForm({ ...form, pin_current_version: e.target.checked })} className="accent-sage-600" /> ล็อกไว้ที่เวอร์ชันปัจจุบัน (ไม่เปลี่ยนตามเวอร์ชันใหม่)</label>
              <button className="btn-primary w-full" disabled={busy || (form.scope_type !== "all" && !form.scope_id)} onClick={create}><QrCode size={16} /> สร้าง QR Code</button>
            </div>
          )}
        </Card>
        <Card className="lg:col-span-2" delay={0.05}>
          <CardHeader icon={Link2} title="ลิงก์ทั้งหมด" action={<button className="btn-ghost px-2.5 py-1.5 text-xs" onClick={links.reload}><RefreshCw size={14} /></button>} />
          {links.loading && !links.data ? <PageSkeleton cards={0} /> : links.error ? <ApiErrorState error={links.errorObj ?? links.error} onRetry={links.reload} /> : !links.data?.length ? (
            <EmptyState icon={QrCode} title="ยังไม่มี QR Link" body="สร้าง QR สำหรับกลุ่มเรียนหรือครูจากแบบฟอร์มด้านซ้าย" className="border-0 bg-transparent shadow-none" />
          ) : (
            <ul className="space-y-2">
              {links.data.map((l) => (
                <li key={l.id} className={cn("flex flex-col gap-3 rounded-2xl border bg-white/70 p-3 sm:flex-row sm:items-center", l.state === "active" ? "border-sage-100" : "border-dashed border-ink-300/40 opacity-70")}>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-bold text-ink-900">{l.label || `${SCOPE_TH[l.scope_type]}${l.scope_name ? `: ${l.scope_name}` : ""}`}</span>
                      <span className={cn("chip", l.state === "active" ? "bg-sage-100 text-sage-800" : l.state === "revoked" ? "bg-rose-50 text-rose-700" : "bg-amber-50 text-amber-700")}>
                        {{ active: "ใช้งานได้", revoked: "ยกเลิกแล้ว", expired: "หมดอายุ" }[l.state]}</span>
                      {l.allow_export && <span className="chip bg-sky-50 text-sky-700">Export</span>}
                      {l.pinned_version_no && <span className="chip bg-white text-ink-500 border border-sage-100">v{l.pinned_version_no}</span>}
                    </div>
                    <div className="mt-0.5 truncate font-mono text-[11px] text-ink-400">{publicUrl(l)}</div>
                    <div className="text-[11px] text-ink-400">สร้าง {fmtDate(l.created_at)} โดย {l.created_by} · หมดอายุ {l.expires_at ? fmtDate(l.expires_at) : "ไม่มี"} · เปิดแล้ว {l.access_count} ครั้ง</div>
                  </div>
                  <div className="flex shrink-0 flex-wrap gap-1.5">
                    <button className="btn-ghost px-2.5 py-1.5 text-xs" onClick={() => setPreview(l)} disabled={l.state !== "active"}><QrCode size={14} /> QR</button>
                    <button className="btn-ghost px-2.5 py-1.5 text-xs" onClick={() => copy(l)} disabled={l.state !== "active"}>{copied === l.id ? <Check size={14} /> : <Copy size={14} />} {copied === l.id ? "คัดลอกแล้ว" : "Copy URL"}</button>
                    {l.state === "active" && <button className="btn-danger px-2.5 py-1.5 text-xs" onClick={() => setRevoke(l)}><Ban size={14} /> Revoke</button>}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <Modal open={!!preview} onClose={() => setPreview(null)} title="QR Preview">
        {preview && (
          <div className="flex flex-col items-center gap-3 text-center">
            <QrImage text={publicUrl(preview)} size={240} />
            <div className="font-bold">{preview.label || `${SCOPE_TH[preview.scope_type]}${preview.scope_name ? `: ${preview.scope_name}` : ""}`}</div>
            <code className="w-full break-all rounded-xl bg-sage-50 px-3 py-2 text-[11px]">{publicUrl(preview)}</code>
            <div className="flex flex-wrap justify-center gap-2">
              <button className="btn-ghost" onClick={() => copy(preview)}>{copied === preview.id ? <Check size={16} /> : <Copy size={16} />} Copy URL</button>
              <button className="btn-ghost" onClick={() => downloadPng(preview)}><Download size={16} /> PNG</button>
              <a className="btn-primary" href={preview.path} target="_blank" rel="noreferrer"><ExternalLink size={16} /> เปิด Viewer</a>
            </div>
            <p className="text-[11px] text-ink-400">ถ้าจะสแกนจากมือถือ ให้เปิดเว็บด้วย IP ของเครื่อง (ไม่ใช่ localhost) ก่อนสร้าง/พิมพ์ QR</p>
          </div>
        )}
      </Modal>
      <ConfirmDialog open={!!revoke} busy={busy} danger onClose={() => setRevoke(null)} onConfirm={doRevoke} title="ยกเลิก QR Link นี้?" confirmLabel="Revoke"
        body={<>ลิงก์ <b>{revoke?.label || revoke?.scope_name || "ทั้งโรงเรียน"}</b> จะใช้งานไม่ได้ทันที และย้อนกลับไม่ได้ (สร้างลิงก์ใหม่ได้)</>} />
      <AnimatePresence>{toast && <Toast {...toast} onClose={() => setToast(null)} />}</AnimatePresence>
    </>
  );
}
