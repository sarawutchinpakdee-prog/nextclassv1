import { AnimatePresence } from "framer-motion";
import {
  AlertTriangle, ArrowLeftRight, CheckCircle2, DoorOpen, GraduationCap, Hand, Loader2, MoveRight, RotateCcw, Save, Undo2, Users, Wand2, X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError } from "../../lib/api";
import { DAY_TH, cn } from "../../lib/meta";
import { subjectColor } from "../../lib/subjectColors";
import { BREAK_TH, DAY_FULL_TH, PERSPECTIVE, sheetLines, type Perspective } from "../../lib/timetable";
import type { EditCheck, EditSuggest, EditTargets, Entry, Placement, TimetableData } from "../../lib/types4";

const HOW_TH: Record<EditSuggest["changes"][number]["how"], string> = {
  room: "ใช้ห้องที่ว่าง (คาบเดิม)", move: "ย้ายไปคาบที่ว่างใกล้ที่สุด", revert: "ย้อนกลับที่เดิม",
};
import { Modal, Segmented } from "../states";
import { Toast } from "../ui";

type Persp = Exclude<Perspective, "subject">;
type Over = Record<string, { slot_id: string; room_id: string; room_name?: string }>;
const PERSP_ICON = { group: GraduationCap, teacher: Users, room: DoorOpen };

/** Admin: move lessons by drag & drop (or tap a lesson, then tap a period), swap two lessons, see conflicts at once,
 *  then save the result as a new version. Every check runs on the backend with the same independent validator the
 *  solver output goes through; nothing changes in the live timetable until "บันทึก". */
export default function ManualEditor({ data, onSaved, onClose }: { data: TimetableData; onSaved: (message: string) => void; onClose: () => void }) {
  const [persp, setPersp] = useState<Persp>("group");
  const P = PERSPECTIVE[persp];
  const [over, setOver] = useState<Over>({});
  const [stack, setStack] = useState<Over[]>([]);
  const [check, setCheck] = useState<EditCheck | null>(null);
  const [checking, setChecking] = useState(false);
  const [targets, setTargets] = useState<EditTargets | null>(null);
  const [loadingTargets, setLoadingTargets] = useState(false);
  const [picked, setPicked] = useState<string | null>(null);
  const [hoverSlot, setHoverSlot] = useState<string | null>(null);
  const [confirm, setConfirm] = useState(false);
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [toast, setToast] = useState<{ kind: "success" | "error"; message: string } | null>(null);
  const reqId = useRef(0);

  const slotById = useMemo(() => new Map(data.slots.map((s) => [s.slot_id, s])), [data.slots]);
  const slotAt = useMemo(() => new Map(data.slots.map((s) => [`${s.day}-${s.period}`, s])), [data.slots]);
  const base = useMemo(() => new Map(data.entries.map((e) => [e.id, e])), [data.entries]);
  // the edited timetable as the UI shows it (ids stay the ids of the current version)
  const entries = useMemo(() => data.entries.map((e) => {
    const o = over[e.id];
    if (!o) return e;
    const s = slotById.get(o.slot_id);
    return { ...e, slot_id: o.slot_id, day: s?.day ?? e.day, period: s?.period ?? e.period, start_time: s?.start_time ?? e.start_time,
      end_time: s?.end_time ?? e.end_time, room_id: o.room_id, room_name: o.room_name ?? (o.room_id === e.room_id ? e.room_name : o.room_id) };
  }), [data.entries, over, slotById]);
  const ents = useMemo(() => {
    const m = new Map<string, string>();
    for (const e of entries) m.set(e[P.idKey] as string, e[P.nameKey] as string);
    return [...m.entries()].map(([id, name]) => ({ id, name })).sort((a, b) => a.name.localeCompare(b.name, "th"));
  }, [entries, P]);
  const [entity, setEntity] = useState("");
  useEffect(() => { if (!ents.some((x) => x.id === entity)) setEntity(ents[0]?.id ?? ""); }, [ents, entity]);
  const mine = useMemo(() => entries.filter((e) => e[P.idKey] === entity), [entries, P, entity]);
  const byCell = useMemo(() => {
    const m = new Map<string, Entry[]>();
    for (const e of mine) m.set(e.slot_id, [...(m.get(e.slot_id) ?? []), e]);
    return m;
  }, [mine]);
  const placements = useCallback((o: Over): Placement[] => Object.entries(o).map(([entry_id, v]) => ({ entry_id, slot_id: v.slot_id, room_id: v.room_id })), []);
  const badIds = useMemo(() => new Set((check?.violations ?? []).flatMap((v) => v.entry_ids)), [check]);
  const changed = Object.keys(over).length;

  // re-check the whole edited timetable after every change
  useEffect(() => {
    if (!changed) { setCheck(null); return; }
    const id = ++reqId.current;
    setChecking(true);
    api.editCheck(placements(over), data.version_id)
      .then((r) => { if (id === reqId.current) setCheck(r); })
      .catch((e) => { if (id === reqId.current) setToast({ kind: "error", message: e instanceof ApiError ? e.message : String(e) }); })
      .finally(() => { if (id === reqId.current) setChecking(false); });
  }, [over, changed, data.version_id, placements]);

  const startPick = useCallback((id: string) => {
    setPicked(id);
    setTargets(null);
    setLoadingTargets(true);
    api.editTargets(id, placements(over), data.version_id)
      .then((t) => setTargets(t))
      .catch((e) => setToast({ kind: "error", message: e instanceof ApiError ? e.message : String(e) }))
      .finally(() => setLoadingTargets(false));
  }, [over, data.version_id, placements]);
  const cancelPick = () => { setPicked(null); setTargets(null); setHoverSlot(null); };

  function drop(slotId: string) {
    const id = picked;
    if (!id) return;
    const t = targets?.entry_id === id ? targets.slots[slotId] : undefined;
    const me = entries.find((e) => e.id === id);
    if (!me || !slotById.get(slotId) || slotById.get(slotId)!.slot_type !== "class" || me.slot_id === slotId) { cancelPick(); return; }
    const next: Over = { ...over };
    const put = (eid: string, slot: string, room: string, roomName?: string) => {
      const b = base.get(eid)!;
      if (b.slot_id === slot && b.room_id === room) delete next[eid];
      else next[eid] = { slot_id: slot, room_id: room, room_name: roomName };
    };
    // swap with the lesson of the same group / teacher already in that period
    const partner = t?.partner ? entries.find((e) => e.id === t.partner)
      : entries.find((e) => e.id !== id && e.slot_id === slotId && (e.class_id === me.class_id || e.teacher_id === me.teacher_id));
    put(id, slotId, t?.room_id ?? me.room_id, t?.room_name ?? me.room_name);
    if (partner) put(partner.id, me.slot_id, partner.room_id, partner.room_name);
    setStack((s) => [...s, over]);
    setOver(next);
    cancelPick();
  }

  // "แก้ไขที่แนะนำ": the backend finds a free room / nearest free period / the old place for each conflicting move
  const [suggestion, setSuggestion] = useState<EditSuggest | null>(null);
  const [suggesting, setSuggesting] = useState(false);
  async function askSuggestion() {
    setSuggesting(true);
    try { setSuggestion(await api.editSuggest(placements(over), data.version_id)); }
    catch (e) { setToast({ kind: "error", message: e instanceof ApiError ? e.message : String(e) }); }
    finally { setSuggesting(false); }
  }
  function applySuggestion() {
    if (!suggestion) return;
    setStack((s) => [...s, over]);
    setOver(Object.fromEntries(suggestion.placements.map((p) => [p.entry_id, { slot_id: p.slot_id, room_id: p.room_id, room_name: p.room_name }])));
    setSuggestion(null);
    cancelPick();
  }

  const undo = () => { setStack((s) => { if (!s.length) return s; setOver(s[s.length - 1]); return s.slice(0, -1); }); };
  const reset = () => { setStack((s) => (changed ? [...s, over] : s)); setOver({}); };

  async function save() {
    setSaving(true);
    try {
      const r = await api.editApply(placements(over), data.version_id, note.trim());
      setConfirm(false);
      setOver({}); setStack([]); setNote("");
      onSaved(`บันทึกเป็นเวอร์ชัน ${r.version_no} แล้ว (${r.changes} คาบ) ดู/ย้อนกลับได้ที่หน้าประวัติ`);
    } catch (e) {
      setConfirm(false);
      setToast({ kind: "error", message: e instanceof ApiError ? e.message : String(e) });
    } finally { setSaving(false); }
  }

  // sheet layout helpers (same as TimetableSheet)
  const bd = "border border-ink-300";
  const assembly = (data.sheet?.settings.assembly_time ?? "").trim();
  const periodTime = (p: number) => {
    const s = data.slots.find((x) => x.period === p && x.slot_type === "class") ?? data.slots.find((x) => x.period === p);
    return s ? `${s.start_time} - ${s.end_time}` : "";
  };
  // a period that is the same kind of break on every day, with nothing of this group/teacher/room in it: one tall cell
  const colBreak = new Map<number, string>();
  for (const p of data.periods) {
    const types = data.days.map((d) => slotAt.get(`${d}-${p}`)?.slot_type);
    const t0 = types[0];
    if (t0 && t0 !== "class" && types.every((x) => x === t0) && !mine.some((e) => e.period === p)) colBreak.set(p, t0);
  }

  const tInfo = (slotId: string) => (picked && targets?.entry_id === picked ? targets.slots[slotId] : undefined);
  const hoverInfo = hoverSlot ? tInfo(hoverSlot) : undefined;

  return (
    <div className="space-y-4">
      <div className="glass space-y-3 p-3 sm:p-4">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
          <div className="flex flex-wrap items-center gap-2">
            <Segmented value={persp} onChange={(v) => { setPersp(v); cancelPick(); }}
              options={(["group", "teacher", "room"] as Persp[]).map((k) => ({ value: k, label: PERSPECTIVE[k].label, icon: PERSP_ICON[k] }))} />
            <select className="rounded-xl border border-sage-100 bg-white/80 px-3 py-2 text-sm text-ink-800" value={entity}
              onChange={(e) => { setEntity(e.target.value); cancelPick(); }} aria-label={`เลือก${P.label}`} data-no-i18n>
              {ents.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
            </select>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button className="btn-ghost px-3 py-2" onClick={undo} disabled={!stack.length || saving}><Undo2 size={16} /> ย้อนขั้นล่าสุด</button>
            <button className="btn-ghost px-3 py-2" onClick={reset} disabled={!changed || saving}><RotateCcw size={16} /> ยกเลิกการแก้ทั้งหมด</button>
            <button className="btn-primary px-3 py-2" onClick={() => setConfirm(true)} disabled={!changed || !check?.ok || checking || saving}>
              <Save size={16} /> บันทึกเป็นเวอร์ชันใหม่
            </button>
            <button className="btn-ghost px-3 py-2" onClick={onClose} disabled={saving}><X size={16} /> ปิดโหมดแก้ไข</button>
          </div>
        </div>
        <p className="flex items-start gap-2 text-xs text-ink-500">
          <Hand size={14} className="mt-0.5 shrink-0" />
          <span>ลากคาบไปวางในช่องอื่นเพื่อย้าย หรือวางทับคาบเดิมของกลุ่ม/ครูเพื่อสลับกัน (บนมือถือ: แตะคาบ แล้วแตะช่องที่ต้องการ) ช่องสีเขียว = ย้ายได้ไม่ชน · สีแดง = ชน · ตารางจริงยังไม่เปลี่ยนจนกว่าจะกดบันทึก</span>
        </p>
      </div>

      <div className="grid gap-4 2xl:grid-cols-[1fr_340px]">
        <div className="glass overflow-x-auto p-2 text-ink-900 scrollbar-thin sm:p-3">
          {/* same layout as the timetable sheet: rows = days, columns = periods; each period stays its own cell so
              a lesson can be dragged one period at a time */}
          <table className="w-full min-w-[960px] table-fixed border-collapse text-[11px]" aria-label="แก้ไขตารางแบบลากวาง">
            <colgroup>
              <col className="w-[84px]" />
              {assembly && <col className="w-[60px]" />}
              {data.periods.map((p) => <col key={p} />)}
            </colgroup>
            <thead>
              <tr>
                <th className={cn(bd, "py-2 font-bold")}>เวลา</th>
                {assembly && <th className={cn(bd, "px-0.5 py-2 font-semibold tabular-nums")} data-no-i18n>{assembly.replace(/\s*-\s*/, " - ")}</th>}
                {data.periods.map((p) => <th key={p} className={cn(bd, "px-0.5 py-2 font-semibold tabular-nums")}>{periodTime(p)}</th>)}
              </tr>
            </thead>
            <tbody>
              <tr>
                <th className={cn(bd, "py-2 font-bold")}>วัน/คาบ</th>
                {assembly && (
                  <td rowSpan={data.days.length + 1} className={cn(bd, "align-middle")}>
                    <div className="mx-auto rotate-180 text-center text-xs font-semibold [writing-mode:vertical-rl]">{data.sheet?.settings.assembly_label || "กิจกรรมหน้าเสาธง"}</div>
                  </td>
                )}
                {data.periods.map((p) => <th key={p} className={cn(bd, "py-2 text-xs font-bold")}>{p}</th>)}
              </tr>
              {data.days.map((d, di) => (
                <tr key={d}>
                  <th className={cn(bd, "h-[68px] px-1 text-xs font-bold")}>{`วัน${DAY_FULL_TH[d] ?? d}`}</th>
                  {data.periods.map((p) => {
                    const cb = colBreak.get(p);
                    if (cb) {
                      if (di > 0) return null;
                      return (
                        <td key={p} rowSpan={data.days.length} className={cn(bd, "bg-ink-50/60 align-middle")}>
                          <div className="mx-auto rotate-180 text-center text-xs font-semibold text-ink-500 [writing-mode:vertical-rl]">{BREAK_TH[cb] ?? cb}</div>
                        </td>
                      );
                    }
                    const st = slotAt.get(`${d}-${p}`);
                    const es = st ? byCell.get(st.slot_id) ?? [] : [];
                    const teach = st?.slot_type === "class";
                    const t = st ? tInfo(st.slot_id) : undefined;
                    return (
                      <td key={p}
                        onDragOver={(ev) => { if (picked && teach) { ev.preventDefault(); setHoverSlot(st!.slot_id); } }}
                        onDragLeave={() => setHoverSlot((h) => (h === st?.slot_id ? null : h))}
                        onDrop={(ev) => { ev.preventDefault(); if (st) drop(st.slot_id); }}
                        onClick={() => { if (picked && teach && st && !es.some((e) => e.id === picked)) drop(st.slot_id); }}
                        className={cn(bd, "p-0.5 align-middle transition",
                          !st ? "bg-ink-50/50" : !teach && "bg-ink-50/60",
                          picked && teach && t?.status === "ok" && "cursor-pointer bg-sage-100/80 outline outline-2 -outline-offset-2 outline-sage-400",
                          picked && teach && t?.status === "conflict" && "cursor-not-allowed bg-rose-50 outline outline-2 -outline-offset-2 outline-rose-300",
                          hoverSlot === st?.slot_id && "outline-4")}>
                        <div className={cn("flex h-full min-h-[62px] flex-col gap-0.5", !es.length && "justify-center")}>
                          {es.map((e) => {
                            const moved = !!over[e.id];
                            const [a, b, c] = sheetLines(e, persp);
                            return (
                              <button key={e.id} type="button" draggable
                                onDragStart={(ev) => { ev.dataTransfer.setData("text/plain", e.id); ev.dataTransfer.effectAllowed = "move"; startPick(e.id); }}
                                onDragEnd={() => setHoverSlot(null)}
                                onClick={(ev) => { ev.stopPropagation(); if (picked === e.id) cancelPick(); else if (picked) drop(e.slot_id); else startPick(e.id); }}
                                title={`${e.subject_id} ${e.subject_name} · ${e.class_name} · ${e.teacher_name} · ${e.room_name}`}
                                className={cn("flex w-full flex-1 cursor-grab flex-col items-center justify-center rounded-md border px-1 py-1 text-center leading-tight active:cursor-grabbing",
                                  `sc-card sc-${subjectColor(e.subject_id, data.subject_colors)}`,
                                  picked === e.id && "ring-2 ring-inset ring-sage-600", badIds.has(e.id) && "ring-2 ring-inset ring-rose-500",
                                  moved && "border-dashed")} data-no-i18n>
                                <span className="flex max-w-full items-center gap-0.5 truncate font-bold tabular-nums text-ink-900">
                                  {moved && <MoveRight size={11} className="shrink-0 text-sage-700" aria-label="ย้ายแล้ว" />}{a}
                                </span>
                                <span className="max-w-full truncate text-ink-700">{b}</span>
                                <span className="max-w-full truncate text-ink-700">{c}</span>
                              </button>
                            );
                          })}
                          {!teach && st && !es.length && <div className="text-center text-[10px] font-semibold text-ink-400">{BREAK_TH[st.slot_type] ?? st.slot_type}</div>}
                          {picked && teach && t?.status === "ok" && (t.mode === "swap" || t.room_changed) && (
                            <div className="flex items-center justify-center gap-1 text-[10px] font-semibold text-sage-700">
                              {t.mode === "swap" ? <><ArrowLeftRight size={11} /> สลับ</> : <><DoorOpen size={11} /> <span data-no-i18n>{t.room_name}</span></>}
                            </div>
                          )}
                        </div>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <aside className="space-y-3">
          {picked && (
            <div className="glass p-4 text-sm">
              <div className="mb-1 flex items-center justify-between gap-2">
                <span className="font-semibold text-ink-800">กำลังย้ายคาบ</span>
                <button className="rounded-lg p-1 text-ink-400 hover:bg-sage-50" onClick={cancelPick} aria-label="ยกเลิก"><X size={14} /></button>
              </div>
              {(() => { const e = entries.find((x) => x.id === picked); return e && <div className="text-ink-600" data-no-i18n>{e.subject_name} · {e.class_name} · {DAY_TH[e.day]} {e.period}</div>; })()}
              {loadingTargets ? <div className="mt-2 flex items-center gap-2 text-xs text-ink-500"><Loader2 size={14} className="animate-spin" /> กำลังตรวจช่องที่ย้ายได้...</div>
                : targets && <div className="mt-2 text-xs text-ink-500">{`ย้ายได้ไม่ชน ${Object.values(targets.slots).filter((s) => s.status === "ok").length} ช่อง`}</div>}
              {hoverInfo?.status === "conflict" && (
                <ul className="mt-2 space-y-1 text-xs text-rose-700">
                  {hoverInfo.reasons?.map((r, i) => <li key={i} className="flex gap-1"><AlertTriangle size={12} className="mt-0.5 shrink-0" /><span>{r.description}</span></li>)}
                </ul>
              )}
            </div>
          )}

          <div className="glass p-4 text-sm">
            <div className="mb-2 flex items-center justify-between">
              <span className="font-semibold text-ink-800">ผลตรวจการชน</span>
              {checking && <Loader2 size={14} className="animate-spin text-ink-400" />}
            </div>
            {!changed ? <p className="text-xs text-ink-500">ยังไม่มีการแก้ไข</p> : check && (
              <>
                {check.ok ? (
                  <div className="flex items-center gap-2 rounded-xl bg-sage-50 px-3 py-2 text-sage-800"><CheckCircle2 size={16} /> ไม่ชน บันทึกได้</div>
                ) : (
                  <>
                    <div className="flex items-center gap-2 rounded-xl bg-rose-50 px-3 py-2 text-rose-700"><AlertTriangle size={16} /> {`ชน ${check.violations.length} จุด ต้องแก้ก่อนบันทึก`}</div>
                    <button className="btn-primary mt-2 w-full px-3 py-2" onClick={askSuggestion} disabled={suggesting || checking || saving}>
                      {suggesting ? <Loader2 size={16} className="animate-spin" /> : <Wand2 size={16} />} แก้ไขที่แนะนำ (ไม่ให้เวลา/ห้องชน)
                    </button>
                  </>
                )}
                <div className="mt-2 text-xs text-ink-500">{`คะแนนคุณภาพ ${check.score_before} → ${check.score_after} (${(check.score_delta >= 0 ? "+" : "") + check.score_delta})`}</div>
                {!!check.violations.length && (
                  <ul className="mt-2 max-h-56 space-y-1.5 overflow-y-auto text-xs scrollbar-thin">
                    {check.violations.map((v, i) => (
                      <li key={i} className="rounded-lg border border-rose-100 bg-rose-50/60 px-2 py-1.5 text-rose-800">
                        <span className="font-bold">{v.constraint_id}</span> {v.description}
                      </li>
                    ))}
                  </ul>
                )}
              </>
            )}
          </div>

          {!!changed && check && (
            <div className="glass p-4 text-sm">
              <div className="mb-2 font-semibold text-ink-800">{`รายการที่เปลี่ยน (${check.diff.summary.changed})`}</div>
              <ul className="space-y-1 text-xs text-ink-600">
                {check.diff.changes.map((c, i) => (
                  <li key={i} className="flex flex-wrap items-center gap-1">
                    <span className="font-semibold text-ink-800" data-no-i18n>{c.subject_id} / {c.class_id}</span>
                    {c.from && c.to && <><span>{DAY_TH[c.from.day]} {c.from.period}</span><MoveRight size={12} /><span>{DAY_TH[c.to.day]} {c.to.period}</span>
                      {c.from.room_id !== c.to.room_id && <span className="text-ink-400" data-no-i18n>({c.from.room_id} → {c.to.room_id})</span>}</>}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </aside>
      </div>

      <Modal open={confirm} onClose={() => !saving && setConfirm(false)} title="บันทึกการแก้ไขเป็นเวอร์ชันใหม่"
        footer={<>
          <button className="btn-ghost" onClick={() => setConfirm(false)} disabled={saving}>ยกเลิก</button>
          <button className="btn-primary" onClick={save} disabled={saving}>{saving ? "กำลังบันทึก..." : "ยืนยันบันทึก"}</button>
        </>}>
        <p className="text-sm text-ink-700">ระบบจะตรวจการชนอีกครั้งก่อนบันทึก แล้วสร้างเวอร์ชันใหม่ในหน้าประวัติ (ย้อนกลับ/Restore ได้)</p>
        <label className="mt-3 block text-xs font-semibold text-ink-600">หมายเหตุ (ไม่บังคับ)
          <input className="mt-1 w-full rounded-xl border border-sage-100 bg-white/80 px-3 py-2 text-sm" maxLength={300} value={note}
            onChange={(e) => setNote(e.target.value)} placeholder="เช่น สลับคาบตามที่ครูขอ" />
        </label>
      </Modal>
      <Modal open={!!suggestion} onClose={() => setSuggestion(null)} title={<span className="inline-flex items-center gap-2"><Wand2 size={17} /> การแก้ไขที่แนะนำ</span>}
        footer={<>
          <button className="btn-ghost" onClick={() => setSuggestion(null)}>ยกเลิก</button>
          <button className="btn-primary" onClick={applySuggestion} disabled={!suggestion?.changes.length}><CheckCircle2 size={16} /> ใช้คำแนะนำนี้</button>
        </>}>
        {suggestion && (
          <div className="space-y-2 text-sm">
            <p className={cn("rounded-xl px-3 py-2 text-xs", suggestion.ok ? "bg-sage-50 text-sage-800" : "bg-amber-50 text-amber-800")}>
              {suggestion.ok ? "หลังแก้ตามนี้จะไม่มีคาบหรือห้องชนกัน — คาบอื่นที่ไม่ได้ย้ายไม่ถูกแตะต้อง"
                : "แก้ได้บางส่วน ยังมีจุดที่ชน — ลองย้ายคาบเองเพิ่มเติม"}
            </p>
            {!suggestion.changes.length && <p className="text-xs text-ink-500">ไม่พบการแก้ไขสำหรับคาบที่ย้าย</p>}
            <ul className="space-y-1.5">
              {suggestion.changes.map((c) => {
                const e = entries.find((x) => x.id === c.entry_id);
                return (
                  <li key={c.entry_id} className="rounded-xl border border-sage-100 bg-white/70 px-3 py-2 text-xs">
                    <div className="font-semibold text-ink-800" data-no-i18n>{c.subject_id} {e?.subject_name} · {e?.class_name ?? c.class_id}</div>
                    <div className="mt-0.5 flex flex-wrap items-center gap-1 text-ink-600">
                      <span data-no-i18n>{DAY_TH[c.from.day]} {c.from.period} · {c.from.room_name}</span>
                      <MoveRight size={12} />
                      <span className="font-semibold text-sage-800" data-no-i18n>{DAY_TH[c.to.day]} {c.to.period} · {c.to.room_name}</span>
                      <span className="ml-1 rounded bg-sage-50 px-1.5 text-sage-700">{HOW_TH[c.how]}</span>
                    </div>
                  </li>
                );
              })}
            </ul>
          </div>
        )}
      </Modal>
      <AnimatePresence>{toast && <Toast {...toast} onClose={() => setToast(null)} />}</AnimatePresence>
    </div>
  );
}
