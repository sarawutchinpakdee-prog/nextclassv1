"""End-to-end check of a RUNNING Next Class server (Phase 5) — Workflows A–E over real HTTP.

    python scripts/e2e_check.py --base http://127.0.0.1:8000 --admin-token XXX --viewer-token YYY
    python scripts/e2e_check.py --base http://127.0.0.1:8000 --dev            # dev mode (X-Role headers)

WARNING: it REPLACES the data on that server (imports the demo dataset, creates schedules, versions,
proposals and QR links). Run it against a test/demo instance, or back the database up first
(scripts/db_backup.py). Prints PASS/FAIL per step with timings and writes --json if given.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
FILES = ["teachers", "subjects", "rooms", "classes", "timeslots", "teaching_assignments", "constraints"]


class Run:
    def __init__(self, a):
        self.base = a.base.rstrip("/")
        self.c = httpx.Client(base_url=self.base, timeout=120)
        if a.dev:
            self.admin, self.viewer = {"X-Role": "admin", "X-User": "e2e"}, {"X-Role": "viewer", "X-User": "e2e-viewer"}
        else:
            self.admin = {"Authorization": f"Bearer {a.admin_token}", "X-User": "e2e"}
            self.viewer = {"Authorization": f"Bearer {a.viewer_token}", "X-User": "e2e-viewer"}
        self.a = a
        self.results: list[dict] = []
        self.ctx: dict = {}

    def step(self, wf: str, name: str, fn):
        t0 = time.perf_counter()
        try:
            detail = fn()
            ok = True
        except AssertionError as exc:
            ok, detail = False, f"ASSERT: {exc}"
        except Exception as exc:  # noqa: BLE001
            ok, detail = False, f"{type(exc).__name__}: {exc}"
        ms = round((time.perf_counter() - t0) * 1000)
        self.results.append({"workflow": wf, "step": name, "ok": ok, "ms": ms, "detail": detail})
        print(f"[{'PASS' if ok else 'FAIL'}] {wf} {name:<58} {ms:>7} ms  {str(detail)[:110]}")
        return ok

    # ------------------------------------------------------------------ helpers
    def wait_run(self, sid: int, limit: float = 300) -> dict:
        t0 = time.time()
        while time.time() - t0 < limit:
            st = self.c.get(f"/api/schedules/{sid}/status", headers=self.admin).json()
            if st["state"] not in ("queued", "running"):
                return st
            time.sleep(0.5)
        raise AssertionError("solver did not finish")

    def generate(self) -> dict:
        r = self.c.post("/api/schedules/generate", headers=self.admin,
                        json={"time_limit_seconds": self.a.time, "num_workers": self.a.workers})
        assert r.status_code == 202, r.text
        st = self.wait_run(r.json()["schedule_id"])
        assert st["state"] == "completed" and st["solver_status"] in ("OPTIMAL", "FEASIBLE"), st
        assert st["schedule_status"] == "ready", st
        return st

    # ------------------------------------------------------------------ workflows
    def preflight(self):
        def health():
            r = self.c.get("/api/health")
            assert r.status_code == 200, r.text
            return r.json()
        self.step("0", "health (backend + database)", health)

        def anon():
            r = self.c.get("/api/datasets")
            assert r.status_code == 401 or self.a.dev, r.status_code
            return r.status_code
        self.step("0", "no token -> 401 (token mode)", anon)

        def me():
            a = self.c.get("/api/auth/me", headers=self.admin).json()
            v = self.c.get("/api/auth/me", headers=self.viewer).json()
            assert a["role"] == "admin" and v["role"] == "viewer", (a, v)
            return f"admin={a['mode']} viewer ok"
        self.step("0", "admin + viewer login", me)

        def spa():
            r = self.c.get("/timetable")
            if r.status_code == 200 and "<div id=\"root\">" in r.text:
                return "SPA served, refresh on /timetable OK"
            return f"web not served by this host ({r.status_code}) — separate frontend"
        self.step("0", "web app route refresh", spa)

    def workflow_a(self):
        folder = Path(self.a.data)

        def files():
            return [("files", (f"{k}.csv", (folder / f"{k}.csv").read_bytes(), "text/csv")) for k in FILES]

        def validate():
            r = self.c.post("/api/import/validate", headers=self.admin, files=files()).json()
            assert r["ok"], [i for i in r["issues"] if i["severity"] == "error"][:3]
            return f"quality={r['quality_score']} errors={r['summary']['errors']} warnings={r['summary']['warnings']}"
        self.step("A", "validate 7 CSV files (dry run)", validate)

        def broken():
            bad = files()
            bad[0] = ("files", ("teachers.csv", "teacher_id,name,department,max_periods_per_week\nT01,=1+1,x,abc\n".encode(), "text/csv"))
            r = self.c.post("/api/import/validate", headers=self.admin, files=bad).json()
            errs = [i for i in r["issues"] if i["severity"] == "error"]
            assert not r["ok"] and all(i.get("row") for i in errs if i["dataset"] == "teachers"), errs[:3]
            return f"{len(errs)} errors with row numbers"
        self.step("A", "broken file is reported with rows (not saved)", broken)

        def commit():
            r = self.c.post("/api/import/commit", headers=self.admin, files=files()).json()
            assert r["committed"], r["report"]["summary"]
            return f"rows={r['rows_imported']}"
        self.step("A", "import 7 CSV files", commit)

        def dashboard():
            r = self.c.get("/api/dashboard", headers=self.admin)
            assert r.status_code == 200
            o = self.c.get("/api/overview", headers=self.admin).json()
            return f"counts={o['counts']}"
        self.step("A", "dashboard + overview", dashboard)

        def gen():
            st = self.generate()
            self.ctx["run1"] = st["schedule_id"]
            return f"#{st['schedule_id']} {st['solver_status']} {st['runtime_seconds']}s"
        self.step("A", f"generate schedule (solver {self.a.time:g}s)", gen)

        def hard():
            v = self.c.get(f"/api/schedules/{self.ctx['run1']}/validation", headers=self.admin).json()
            ids = {c["constraint_id"] for c in v["checks"]}
            assert v["passed"] and {f"H{i:02d}" for i in range(1, 11)} <= ids and not v["violations"], v
            return f"H01–H10 passed, entries={v['entry_count']}"
        self.step("A", "independent validator H01–H10", hard)

        def score():
            s = self.c.get(f"/api/schedules/{self.ctx['run1']}/scores", headers=self.admin).json()
            terms = {t["constraint_id"]: t["score"] for t in s["terms"]}
            assert {f"S{i}" for i in range(11, 21)} <= set(terms)
            self.ctx["score1"] = s["total_score"]
            return f"total={s['total_score']} " + " ".join(f"{k}={v}" for k, v in terms.items())
        self.step("A", "optimization score S11–S20", score)

        def adopt():
            r = self.c.post("/api/versions/adopt", headers=self.admin, json={"run_id": self.ctx["run1"]})
            assert r.status_code == 201, r.text
            self.ctx["v1"] = r.json()["id"]
            return f"version id={self.ctx['v1']}"
        self.step("A", "save schedule as version", adopt)

        def timetable():
            t = self.c.get("/api/timetable", headers=self.viewer).json()
            assert t["total"] > 0
            self.ctx["total"] = t["total"]
            return f"{t['total']} lessons visible to viewer"
        self.step("A", "open timetable (viewer)", timetable)

    def workflow_b(self):
        def chat():
            r = self.c.post("/api/copilot/chat", headers=self.admin, json={"message": "ห้ามครู T03 สอนวันพุธ"}).json()
            assert r["status"] == "proposal_draft", r.get("message")
            self.ctx["pid"] = r["proposal"]["id"]
            return f"provider={r['provider']['name']} intent={r.get('intent')} -> proposal #{self.ctx['pid']} (draft)"
        self.step("B", "Thai command -> intent + draft proposal", chat)

        def untouched():
            cur = self.c.get("/api/versions", headers=self.admin).json()["current"]
            assert cur and cur["id"] == self.ctx["v1"], cur
            return f"current version still #{cur['id']} before confirmation"
        self.step("B", "nothing applied before confirmation", untouched)

        def viewer_blocked():
            r = self.c.post(f"/api/proposals/{self.ctx['pid']}/apply", headers=self.viewer, json={})
            assert r.status_code == 403, r.status_code
            return "viewer apply -> 403"
        self.step("B", "viewer cannot apply", viewer_blocked)

        def preview():
            r = self.c.post(f"/api/proposals/{self.ctx['pid']}/preview", headers=self.admin,
                            json={"time_limit_seconds": self.a.time, "num_workers": self.a.workers})
            assert r.status_code == 202, r.text
            t0 = time.time()
            while time.time() - t0 < 300:
                p = self.c.get(f"/api/proposals/{self.ctx['pid']}", headers=self.admin).json()
                if p["status"] not in ("draft", "solving"):
                    break
                time.sleep(0.5)
            assert p["status"] == "ready", (p["status"], p.get("error"))
            pv = p["preview"]
            assert pv["after"]["hard_passed"] is True, pv["after"]
            return (f"preview ready: {pv['after']['solver_status']} hard_passed={pv['after']['hard_passed']} "
                    f"score {pv.get('before', {}).get('soft_score')} -> {pv['after']['total_score']}")
        self.step("B", "preview (real solver + validator)", preview)

        def apply():
            r = self.c.post(f"/api/proposals/{self.ctx['pid']}/apply", headers=self.admin, json={})
            assert r.status_code in (200, 201), r.text
            tt = self.c.get("/api/timetable", headers=self.admin).json()
            bad = [e for e in tt["entries"] if e["teacher_id"] == "T03" and e["day"] == "WED"]
            assert not bad, f"{len(bad)} T03 lessons still on WED"
            return "applied; T03 has no lesson on WED"
        self.step("B", "admin confirm -> new version, rule holds", apply)

        def audit():
            items = self.c.get("/api/audit", headers=self.admin).json()
            acts = {x.get("action") for x in items}
            assert items, "empty audit log"
            return f"{len(items)} entries, actions include {sorted(a for a in acts if a)[:6]}"
        self.step("B", "audit log", audit)

        def readonly_ai():
            r = self.c.post("/api/copilot/chat", headers=self.viewer, json={"message": "หาห้องว่างวันพุธ"}).json()
            assert r["status"] == "answered" and r["analysis"]["type"] == "free_rooms", r.get("message")
            return r["message"][:90]
        self.step("B", "viewer read-only question (free rooms)", readonly_ai)

    def workflow_c(self):
        def before():
            self.ctx["counts"] = {d["key"]: d["count"] for d in self.c.get("/api/datasets", headers=self.admin).json()}
            self.ctx["ver"] = self.c.get("/api/history", headers=self.admin).json()
            return "snapshot taken"
        self.step("C", "snapshot dataset + versions", before)

        def scen():
            s = self.c.get("/api/simulation/scenarios", headers=self.admin).json()
            ids = {x["id"] for x in s["challenge"] + s["infeasible"]}
            assert {f"LC{i:02d}" for i in range(1, 17)} <= ids, ids
            return f"{len(ids)} scenarios"
        self.step("C", "list LC scenarios + conditions", scen)

        def run(ids, combine=False, expect_ok=True):
            def f():
                r = self.c.post("/api/simulation/run", headers=self.admin,
                                json={"scenario_ids": ids, "combine": combine, "dataset": "challenge",
                                      "time_limit_seconds": max(self.a.time, 20), "num_workers": self.a.workers})
                assert r.status_code == 202, r.text
                jid = r.json()["job_id"]
                t0 = time.time()
                while time.time() - t0 < 600:
                    j = self.c.get(f"/api/simulation/jobs/{jid}", headers=self.admin).json()
                    if j["state"] not in ("queued", "running"):
                        break
                    time.sleep(1)
                assert j["state"] == "done", j.get("error")
                out = []
                for res in j["results"]:
                    if expect_ok:
                        assert res["solver_status"] in ("OPTIMAL", "FEASIBLE") and res["hard_passed"], (res["label"], res["solver_status"])
                    else:
                        assert res["solver_status"] == "INFEASIBLE" or res.get("conflict_detection"), (res["label"], res["solver_status"])
                    out.append(f"{res['label']}:{res['solver_status']}")
                return " ".join(out)
            return f
        self.step("C", "run LC03 (single)", run(["LC03"]))
        self.step("C", "run LC01+LC05+LC11 combined", run(["LC01", "LC05", "LC11"], combine=True))
        self.step("C", "run INF-COUNT (no solution + diagnostics)", run(["INF-COUNT"], expect_ok=False))

        def after():
            counts = {d["key"]: d["count"] for d in self.c.get("/api/datasets", headers=self.admin).json()}
            assert counts == self.ctx["counts"], (counts, self.ctx["counts"])
            assert self.c.get("/api/history", headers=self.admin).json() == self.ctx["ver"]
            return "dataset and versions unchanged"
        self.step("C", "source data + real schedule untouched", after)

    def workflow_d(self):
        def hist():
            items = self.c.get("/api/history", headers=self.admin).json()["versions"]
            assert len(items) >= 2, items
            self.ctx["versions"] = items
            return f"{len(items)} versions"
        self.step("D", "version history", hist)

        def compare():
            v = self.ctx["versions"]
            a_, b_ = v[-1]["id"], v[0]["id"]
            r = self.c.get(f"/api/history/compare?a={a_}&b={b_}", headers=self.admin)
            assert r.status_code == 200, r.text
            return f"compare {a_} vs {b_}: keys={list(r.json())[:6]}"
        self.step("D", "compare two versions", compare)

        def restore():
            v = self.ctx["versions"]
            old = v[-1]["id"]
            r = self.c.post(f"/api/history/{old}/restore", headers=self.admin, json={"confirm": True})
            assert r.status_code == 201, r.text
            items = self.c.get("/api/history", headers=self.admin).json()["versions"]
            assert len(items) == len(v) + 1, (len(items), len(v))
            return f"restore of {old} created a new version; {len(items)} versions kept"
        self.step("D", "restore creates new version, history kept", restore)

    def workflow_e(self):
        def share():
            g = self.c.get("/api/timetable", headers=self.admin).json()["entries"][0]["class_id"]
            r = self.c.post("/api/share", headers=self.admin, json={"scope_type": "group", "scope_id": g, "allow_export": True})
            assert r.status_code == 201, r.text
            self.ctx["share"] = r.json()
            return f"group {g} token len={len(r.json()['token'])}"
        self.step("E", "create QR link for a group", share)

        def public():
            tok = self.ctx["share"]["token"]
            r = httpx.get(f"{self.base}/api/public/{tok}", timeout=60)   # fresh client, no headers = "another device"
            assert r.status_code == 200 and r.json()["read_only"] is True
            g = self.ctx["share"]["scope_id"]
            assert all(e["class_id"] == g for e in r.json()["entries"])
            return f"{r.json()['total']} lessons, scope-limited, read-only"
        self.step("E", "open QR without login (read-only, scoped)", public)

        def viewer_share():
            r = self.c.post("/api/share", headers=self.viewer, json={"scope_type": "all"})
            assert r.status_code == 403, r.status_code
            return "viewer create QR -> 403"
        self.step("E", "viewer cannot manage QR", viewer_share)

        def exports():
            out = []
            t = self.c.get("/api/timetable", headers=self.admin).json()
            r = self.c.get("/api/export/csv", headers=self.admin)
            rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
            assert r.status_code == 200 and len(rows) - 1 == t["total"], (len(rows), t["total"])
            out.append(f"csv rows={len(rows) - 1}")
            r = self.c.get("/api/export/xlsx", headers=self.admin)
            assert r.status_code == 200 and r.content[:2] == b"PK"
            try:
                from openpyxl import load_workbook
                wb = load_workbook(io.BytesIO(r.content))
                out.append(f"xlsx sheets={len(wb.sheetnames)}")
            except ImportError:
                out.append("xlsx ok")
            r = self.c.get("/api/export/pdf", headers=self.admin)
            assert r.status_code == 200 and r.content[:4] == b"%PDF"
            out.append(f"pdf {len(r.content) // 1024} KB")
            assert self.c.get("/api/export/xlsx", headers=self.viewer).status_code in (200, 403)
            return " ".join(out)
        self.step("E", "CSV / XLSX / PDF export match timetable", exports)

        def revoke():
            s = self.ctx["share"]
            assert self.c.post(f"/api/share/{s['id']}/revoke", headers=self.admin).status_code == 200
            assert httpx.get(f"{self.base}/api/public/{s['token']}", timeout=60).status_code == 410
            return "revoked -> 410"
        self.step("E", "revoke QR", revoke)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--admin-token", default="")
    ap.add_argument("--viewer-token", default="")
    ap.add_argument("--dev", action="store_true", help="server runs without tokens (X-Role headers)")
    ap.add_argument("--data", default=str(ROOT / "sample_data" / "demo"))
    ap.add_argument("--time", type=float, default=30)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--only", default="ABCDE")
    ap.add_argument("--json")
    a = ap.parse_args()
    if not a.dev and not (a.admin_token and a.viewer_token):
        ap.error("--admin-token and --viewer-token are required (or --dev)")
    r = Run(a)
    r.preflight()
    for w in a.only:
        getattr(r, f"workflow_{w.lower()}")()
    ok = sum(x["ok"] for x in r.results)
    print(f"\n{ok}/{len(r.results)} steps passed")
    if a.json:
        Path(a.json).write_text(json.dumps(r.results, ensure_ascii=False, indent=1), encoding="utf-8")
    sys.exit(0 if ok == len(r.results) else 1)


if __name__ == "__main__":
    main()
