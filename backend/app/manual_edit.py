"""Manual timetable edits: drag & drop a lesson to another period, or swap two lessons.

A manual edit never bypasses the rules. The edited timetable is checked by the same Independent Schedule
Validator the solver output goes through (teacher / room / group collisions, teacher availability, allowed
periods, room type and capacity, workload, dynamic constraints...) against the current database, and is saved as
a NEW run + a NEW schedule version (source "manual"), so History / Compare / Undo / Restore work as for any change.

The edit is described as "placements": for some lessons of the base (current) timetable, the slot and room they
should move to. A lesson is identified by its id in the base run, "<assignment_id>@<slot_id>", so the UI can keep
a list of pending moves/swaps and send it again each time without ids shifting under it.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from . import models
from .auth import User
from .engine import SolverConfig
from .engine.metrics import score_schedule
from .engine.problem import Problem
from .engine.schedule_validator import validate_schedule
from .proposals import ENTRY_FIELDS, ProposalError, _make_current, audit, current_run, current_version, diff_entries, run_entries
from .scheduling import build


def _now() -> datetime:
    return datetime.now(timezone.utc)


def entry_id(e: dict[str, Any]) -> str:
    return f"{e['assignment_id']}@{e['slot_id']}"


class EditContext:
    """The current timetable plus everything needed to check an edit of it."""

    def __init__(self, db: Session, base_version_id: int | None = None) -> None:
        self.db = db
        self.version = current_version(db)
        self.run = current_run(db)
        if self.run is None:
            raise ProposalError(404, "ยังไม่มีตารางปัจจุบันให้แก้ไข", "no_schedule")
        if base_version_id is not None and (self.version.id if self.version else None) != base_version_id:
            raise ProposalError(409, "ตารางปัจจุบันเปลี่ยนไปแล้ว (มีการบันทึกเวอร์ชันใหม่) กรุณาโหลดตารางใหม่แล้วแก้อีกครั้ง",
                                "stale")
        self.cfg = SolverConfig(**(self.run.config or {}))
        self.constraint_set = (self.version.constraint_snapshot if self.version else None) \
            or (self.run.constraint_set if self.run.constraint_set is not None else [])
        self.problem: Problem = build(db, self.cfg, self.constraint_set)
        self.base = run_entries(self.run)
        self.by_id = {entry_id(e): e for e in self.base}
        self.slots = {s.id: s for s in self.problem.slots}

    # ------------------------------------------------------------------ building the edited timetable
    def apply_placements(self, placements: dict[str, dict[str, str]]) -> list[dict[str, Any]]:
        """Base entries with the given lessons moved. placements: base entry id -> {slot_id, room_id?}."""
        out = []
        for e in self.base:
            p = placements.get(entry_id(e))
            if p is None:
                out.append(dict(e))
                continue
            s = self.slots.get(p["slot_id"])
            if s is None:
                raise ProposalError(422, f"คาบ {p['slot_id']} ไม่ใช่คาบเรียนที่จัดได้", "bad_slot")
            room = p.get("room_id") or e["room_id"]
            if room not in self.problem.rooms:
                raise ProposalError(422, f"ไม่พบห้อง {room}", "bad_room")
            teacher = p.get("teacher_id") or e["teacher_id"]
            out.append({**e, "slot_id": s.id, "day": s.day, "period": s.period, "room_id": room, "teacher_id": teacher})
        return out

    def clean(self, placements: list[dict[str, Any]] | dict[str, dict[str, str]]) -> dict[str, dict[str, str]]:
        items = placements.items() if isinstance(placements, dict) else ((p["entry_id"], p) for p in placements)
        out: dict[str, dict[str, str]] = {}
        for eid, p in items:
            if eid not in self.by_id:
                raise ProposalError(409, f"ไม่พบคาบ {eid} ในตารางปัจจุบัน (ตารางอาจเปลี่ยนไปแล้ว) กรุณาโหลดใหม่", "stale")
            base = self.by_id[eid]
            slot, room = p.get("slot_id") or base["slot_id"], p.get("room_id") or base["room_id"]
            teacher = p.get("teacher_id") or base["teacher_id"]
            if (slot, room, teacher) != (base["slot_id"], base["room_id"], base["teacher_id"]):   # drop no-op moves
                out[eid] = {"slot_id": slot, "room_id": room, "teacher_id": teacher}
        return out

    def validate(self, entries: list[dict[str, Any]]):
        return validate_schedule(self.problem, entries, allow_general_in_special_rooms=self.cfg.allow_general_in_special_rooms)

    def score(self, entries: list[dict[str, Any]], vr) -> dict[str, Any]:
        return score_schedule(self.problem, entries, self.cfg.weights(), self.cfg.max_consecutive_theory, vr.passed, vr.checks)

    # ------------------------------------------------------------------ checks
    def check(self, placements: dict[str, dict[str, str]]) -> dict[str, Any]:
        entries = self.apply_placements(placements)
        vr = self.validate(entries)
        base_vr = self.validate(self.base)
        base_keys = {_vkey(v) for v in base_vr.violations}
        new = [v for v in vr.violations if _vkey(v) not in base_keys]
        sc = self.score(entries, vr)
        base_sc = self.score(self.base, base_vr)
        # violations name lessons by their NEW slot; the UI knows them by their id in the current timetable
        to_base = {entry_id(e): entry_id(b) for e, b in zip(entries, self.base)}
        return {
            "ok": vr.passed, "base_version_id": self.version.id if self.version else None, "base_run_id": self.run.id,
            "placements": [{"entry_id": k, **v} for k, v in placements.items()],
            "diff": diff_entries(self.base, entries),
            "violations": [_vdict(v, to_base) for v in vr.violations], "new_violations": len(new),
            "hard_violation_count": sum(1 for v in vr.violations if v.severity == "critical"),
            "checks": vr.checks,
            "score_before": base_sc["total_score"], "score_after": sc["total_score"],
            "score_delta": round(sc["total_score"] - base_sc["total_score"], 1),
        }

    def targets(self, placements: dict[str, dict[str, str]], eid: str) -> dict[str, Any]:
        """Where lesson `eid` can go: for every teaching slot, would moving it there (or swapping it with the lesson of
        the same group / teacher already there) keep the timetable valid? If only the room is the problem, a free room
        of the right type is suggested."""
        if eid not in self.by_id:
            raise ProposalError(409, f"ไม่พบคาบ {eid} ในตารางปัจจุบัน กรุณาโหลดใหม่", "stale")
        cur = self.apply_placements(placements)
        me = next(e for e, b in zip(cur, self.base) if entry_id(b) == eid)
        base_ids = [entry_id(b) for b in self.base]
        out: dict[str, Any] = {}
        for s in self.problem.slots:
            if s.id == me["slot_id"]:
                out[s.id] = {"status": "current"}
                continue
            partner_idx = _partner(cur, me, s.id)
            trial = dict(placements)
            trial[eid] = {"slot_id": s.id, "room_id": me["room_id"], "teacher_id": me["teacher_id"]}
            mode, partner = "move", None
            if partner_idx is not None:
                pe = cur[partner_idx]
                partner = base_ids[partner_idx]
                mode = "swap"
                trial[partner] = {"slot_id": me["slot_id"], "room_id": pe["room_id"], "teacher_id": pe["teacher_id"]}
            res = self._try(trial)
            room = me["room_id"]
            if res and all(v.constraint_id in ("H02", "H10") for v in res):
                for r in self._room_candidates(me):
                    trial[eid] = {**trial[eid], "room_id": r}
                    alt = self._try(trial)
                    if not alt:
                        res, room = [], r
                        break
            out[s.id] = {"status": "ok" if not res else "conflict", "mode": mode, "partner": partner,
                         "room_id": room, "room_name": self.problem.rooms[room].name if room in self.problem.rooms else room,
                         "room_changed": room != me["room_id"],
                         "reasons": _reasons(res)}
        return {"entry_id": eid, "slots": out}

    # ------------------------------------------------------------------ suggested fix
    def suggest(self, placements: dict[str, dict[str, str]]) -> dict[str, Any]:
        """Resolve the conflicts the edits caused, one moved lesson at a time:
        1. keep its new period, use a free room;  2. the nearest period (same day first) with no conflict;
        3. put it back where it was. Lessons that were not moved are never touched."""
        base_bad = {_vkey(v) for v in self.validate(self.base).violations if v.severity == "critical"}

        def new_bad(pl: dict[str, dict[str, str]]):
            return [v for v in self._try(pl) if _vkey(v) not in base_bad]

        pl = dict(placements)
        changes: list[dict[str, Any]] = []
        tried: set[str] = set()
        for _ in range(len(placements) + 1):
            bad = new_bad(pl)
            if not bad:
                break
            cur = self.apply_placements(self.clean(pl))
            to_base = {entry_id(e): entry_id(b) for e, b in zip(cur, self.base)}
            involved = [to_base.get(entry_id(e)) for v in bad for e in v.entries if "assignment_id" in e and "slot_id" in e]
            eid = next((x for x in involved if x in pl and x not in tried), None)
            if eid is None:
                break
            tried.add(eid)
            me = next(e for e, b in zip(cur, self.base) if entry_id(b) == eid)
            pl, how = self._fix_one(pl, eid, me, new_bad)
            after = self.apply_placements(self.clean(pl))
            to = next(e for e, b in zip(after, self.base) if entry_id(b) == eid)
            changes.append({"entry_id": eid, "subject_id": me["subject_id"], "class_id": me["class_id"], "how": how,
                            "from": self._pos(me), "to": self._pos(to)})
        pl = self.clean(pl)
        return {"ok": not new_bad(pl), "changes": changes,
                "placements": [{"entry_id": k, **v, "room_name": self.problem.rooms[v["room_id"]].name
                                if v["room_id"] in self.problem.rooms else v["room_id"]} for k, v in pl.items()]}

    def _pos(self, e: dict[str, Any]) -> dict[str, Any]:
        r = self.problem.rooms.get(e["room_id"])
        return {"slot_id": e["slot_id"], "day": e["day"], "period": e["period"], "room_id": e["room_id"],
                "room_name": r.name if r else e["room_id"]}

    def _fix_one(self, pl: dict[str, dict[str, str]], eid: str, me: dict[str, Any], new_bad) -> tuple[dict, str]:
        rooms = self._room_candidates(me)
        # 1. same period, another room
        for r in rooms:
            trial = {**pl, eid: {**pl[eid], "room_id": r}}
            if not new_bad(trial):
                return trial, "room"
        # 2. the nearest free period: same day first, then the other days (no swaps: other lessons stay put)
        days = self.problem.days
        di = {d: i for i, d in enumerate(days)}
        here = (di.get(me["day"], 0), me["period"])
        base_slot = self.by_id[eid]["slot_id"]
        cur = self.apply_placements(self.clean(pl))
        cands = sorted((s for s in self.problem.slots if s.id not in (me["slot_id"], base_slot)),
                       key=lambda s: (di.get(s.day, 0) != here[0], abs(di.get(s.day, 0) - here[0]), abs(s.period - here[1]), s.period))
        for s in cands:
            if _partner(cur, me, s.id) is not None:
                continue   # the group or teacher already has a lesson there
            for r in [me["room_id"], *rooms[:5]]:
                trial = {**pl, eid: {"slot_id": s.id, "room_id": r, "teacher_id": me["teacher_id"]}}
                if not new_bad(trial):
                    return trial, "move"
        # 3. back to where it was
        trial = dict(pl)
        trial.pop(eid, None)
        return trial, "revert"

    def _try(self, placements: dict[str, dict[str, str]]):
        return [v for v in self.validate(self.apply_placements(self.clean(placements))).violations if v.severity == "critical"]

    def _room_candidates(self, e: dict[str, Any]) -> list[str]:
        a = next((x for x in self.problem.assignments if x.id == e["assignment_id"]), None)
        grp = self.problem.groups.get(e["class_id"])
        rooms = []
        for r in self.problem.rooms.values():
            if a is not None and not self.problem.room_type_ok(a, r, self.cfg.allow_general_in_special_rooms):
                continue
            if grp and r.capacity < grp.students:
                continue
            rooms.append(r)
        # same type as the current room first, then the smallest room that fits
        cur_type = self.problem.rooms[e["room_id"]].type if e["room_id"] in self.problem.rooms else None
        rooms.sort(key=lambda r: (r.type != cur_type, r.capacity, r.id))
        return [r.id for r in rooms if r.id != e["room_id"]]

    # ------------------------------------------------------------------ save
    def save(self, placements: dict[str, dict[str, str]], user: User, *, source: str = "manual", note: str | None = None,
             action: str = "schedule.manual_edit", details: dict[str, Any] | None = None,
             commit: bool = True) -> models.ScheduleVersion:
        if not placements:
            raise ProposalError(422, "ยังไม่มีการเปลี่ยนแปลงให้บันทึก", "no_changes")
        entries = self.apply_placements(placements)
        vr = self.validate(entries)
        if not vr.passed:
            audit(self.db, user, action, entity_type="schedule_run", entity_id=self.run.id, outcome="blocked",
                  details={"reason": "independent validation failed", "violations": len(vr.violations), **(details or {})})
            raise ProposalError(409, f"ตารางที่แก้ไขชนกัน {len(vr.violations)} จุด จึงบันทึกไม่ได้ กรุณาแก้ให้ไม่ชนก่อน",
                                "conflict")
        sc = self.score(entries, vr)
        diff = diff_entries(self.base, entries)
        now = _now()
        run = models.ScheduleRun(dataset_id=self.problem.fingerprint, state="completed", started_at=now, finished_at=now,
                                 solver_status="MANUAL", schedule_status="ready", hard_passed=True, runtime_seconds=0.0,
                                 total_score=sc["total_score"], config=dict(self.run.config or {}), scores=sc,
                                 validation=vr.to_dict(), stats={"base_run_id": self.run.id, "manual_changes": len(placements)},
                                 message=note or "แก้ไขตารางด้วยมือ", purpose="production",
                                 constraint_set=list(self.constraint_set))
        self.db.add(run)
        self.db.flush()
        for e in entries:
            self.db.add(models.ScheduleEntry(run_id=run.id, **{f: e[f] for f in ENTRY_FIELDS}))
        self.db.flush()
        v = _make_current(self.db, run, user, source, None, list(self.constraint_set),
                          note=note or _describe(diff, self.problem))
        audit(self.db, user, action, entity_type="schedule_version", entity_id=v.id, version_id=v.id,
              details={"version_no": v.version_no, "run_id": run.id, "base_run_id": self.run.id,
                       "changes": diff["summary"]["changed"], "score_before": self.run.total_score,
                       "score_after": sc["total_score"], **(details or {})}, commit=False)
        if commit:
            self.db.commit()
        return v


def _partner(cur: list[dict[str, Any]], me: dict[str, Any], slot_id: str) -> int | None:
    """The lesson a drop would swap with: same group in that slot, else same teacher."""
    for key in ("class_id", "teacher_id"):
        for i, e in enumerate(cur):
            if e is not me and e["slot_id"] == slot_id and e[key] == me[key]:
                return i
    return None


def _vkey(v) -> tuple:
    return (v.constraint_id, v.description)


def _vdict(v, to_base: dict[str, str]) -> dict[str, Any]:
    return {"constraint_id": v.constraint_id, "severity": v.severity, "description": v.description, "day": v.day,
            "period": v.period, "entities": v.entities,
            "entry_ids": [to_base.get(entry_id(e), entry_id(e)) for e in v.entries if "assignment_id" in e and "slot_id" in e]}


def _reasons(vs) -> list[dict[str, str]]:
    seen, out = set(), []
    for v in vs:
        if v.description in seen:
            continue
        seen.add(v.description)
        out.append({"constraint_id": v.constraint_id, "description": v.description})
    return out[:4]


def _describe(diff: dict[str, Any], p: Problem) -> str:
    n = diff["summary"]["changed"]
    parts = []
    for c in diff["changes"][:3]:
        f, t = c["from"], c["to"]
        if f and t:
            parts.append(f"{c['subject_id']}/{c['class_id']} {f['slot_id']}→{t['slot_id']}")
    more = f" และอีก {n - 3} รายการ" if n > 3 else ""
    return f"แก้ไขตารางด้วยมือ {n} คาบ: " + ", ".join(parts) + more if parts else f"แก้ไขตารางด้วยมือ {n} คาบ"
