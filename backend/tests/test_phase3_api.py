"""Phase 3 — API integration: permissions, AI Copilot pipeline, preview / confirmation / apply / undo, audit.
FastAPI + SQLite + the REAL CP-SAT solver and independent validator. The AI is the deterministic rule-based
interpreter (no key configured); no external service is called."""
import time

import pytest

from app import models
from app.config import get_settings
from app.database import SessionLocal

from . import scheduling_datasets as ds
from .test_schedule_api import load, wait

pytestmark = [pytest.mark.integration, pytest.mark.solver]
ADMIN = {"X-Role": "admin", "X-User": "alice"}
VIEWER = {"X-Role": "viewer", "X-User": "bob"}
FAST = {"time_limit_seconds": 5, "num_workers": 2}


def chat(c, msg, who=ADMIN, conv=None):
    r = c.post("/api/copilot/chat", json={"message": msg, "conversation_id": conv}, headers=who)
    assert r.status_code == 200, r.text
    return r.json()


def wait_proposal(c, pid, timeout=60):
    t0 = time.time()
    while time.time() - t0 < timeout:
        d = c.get(f"/api/proposals/{pid}", headers=VIEWER).json()
        if d["status"] != "solving":
            return d
        time.sleep(0.2)
    raise AssertionError("preview did not finish")


@pytest.fixture()
def scheduled(client):
    """Dataset loaded, a validated schedule generated and adopted as the current version (v1)."""
    load(ds.valid())
    sid = client.post("/api/schedules/generate", json=FAST).json()["schedule_id"]
    assert wait(client, sid)["solver_status"] in ("OPTIMAL", "FEASIBLE")
    v = client.post("/api/versions/adopt", json={"run_id": sid}, headers=ADMIN)
    assert v.status_code == 201, v.text
    return client, sid


def preview_ready(c, pid):
    r = c.post(f"/api/proposals/{pid}/preview", json=FAST, headers=ADMIN)
    assert r.status_code == 202, r.text
    return wait_proposal(c, pid)


# ------------------------------------------------------------------ permissions (backend enforced)
def test_viewer_is_blocked_on_every_mutating_endpoint(scheduled):
    c, sid = scheduled
    calls = [("post", "/api/constraints/propose", {"add": []}), ("post", "/api/proposals/1/preview", {}),
             ("post", "/api/proposals/1/apply", None), ("post", "/api/proposals/1/reject", {}),
             ("post", "/api/versions/adopt", {"run_id": sid}), ("post", "/api/versions/undo", None),
             ("get", "/api/audit", None), ("post", "/api/simulation/run", {"scenario_ids": ["LC01"]}),
             ("post", "/api/simulation/propose", {"scenario_ids": ["LC01"]})]
    for method, url, body in calls:
        r = getattr(c, method)(url, headers=VIEWER, **({"json": body} if body is not None else {}))
        assert r.status_code == 403, (url, r.status_code)
    for url in ("/api/constraints/registry", "/api/constraints/dynamic", "/api/proposals", "/api/versions", "/api/copilot/history",
                "/api/copilot/suggestions", "/api/copilot/status", "/api/simulation/scenarios", "/api/auth/me"):
        assert c.get(url, headers=VIEWER).status_code == 200, url


def test_default_role_without_headers_is_viewer(client, anon_client):
    assert anon_client.get("/api/auth/me").json()["role"] == "viewer"
    assert anon_client.post("/api/versions/undo").status_code == 403
    assert client.get("/api/auth/me", headers={"X-Role": "root"}).status_code == 400


def test_token_mode_requires_valid_token(client, monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "adm-secret")
    monkeypatch.setenv("VIEWER_TOKEN", "view-secret")
    get_settings.cache_clear()
    try:
        assert client.get("/api/auth/me").status_code == 401
        assert client.get("/api/auth/me", headers={"Authorization": "Bearer nope"}).status_code == 401
        assert client.get("/api/auth/me", headers={"X-Role": "admin"}).status_code == 401     # header alone is not enough
        assert client.get("/api/auth/me", headers={"Authorization": "Bearer view-secret"}).json()["role"] == "viewer"
        a = client.get("/api/auth/me", headers={"Authorization": "Bearer adm-secret"}).json()
        assert a["role"] == "admin" and a["mode"] == "token"
        assert client.post("/api/versions/undo", headers={"Authorization": "Bearer view-secret"}).status_code == 403
    finally:
        monkeypatch.delenv("ADMIN_TOKEN"), monkeypatch.delenv("VIEWER_TOKEN")
        get_settings.cache_clear()


# ------------------------------------------------------------------ the full pipeline
def test_ai_command_to_applied_version_and_undo(scheduled):
    c, sid = scheduled

    # 1. chat -> understood command + impact, NO solver yet, NO apply button
    r = chat(c, "ปิดห้อง G1")
    assert r["status"] == "proposal_draft" and r["intent"] == "add_constraint"
    assert [s["stage"] for s in r["stages"]][:5] == ["interpretation", "schema", "entity", "permission", "constraint"]
    assert all(s["status"] in ("ok", "skipped") for s in r["stages"])
    assert r["interpretation"]["title"] == "เพิ่มเงื่อนไข" and r["interpretation"]["actions"]
    prop = r["proposal"]
    assert prop["status"] == "draft" and prop["can_apply"] is False and prop["run_id"] is None
    assert prop["impact"]["has_current_schedule"] and "lessons_affected" in prop["impact"]
    pid = prop["id"]
    with SessionLocal() as db:   # nothing changed yet
        assert db.query(models.DynamicConstraint).count() == 0 and db.query(models.ScheduleVersion).count() == 1

    # 2. apply before preview is refused; viewer cannot preview
    assert c.post(f"/api/proposals/{pid}/apply", headers=ADMIN).status_code == 409
    assert c.post(f"/api/proposals/{pid}/preview", json=FAST, headers=VIEWER).status_code == 403

    # 3. preview = real solver + independent validator in a separate run
    d = preview_ready(c, pid)
    assert d["status"] == "ready" and d["can_apply"] is True
    pv = d["preview"]
    assert pv["after"]["solver_status"] in ("OPTIMAL", "FEASIBLE") and pv["after"]["hard_passed"] is True
    assert pv["after"]["runtime_seconds"] is not None and pv["after"]["total_score"] is not None
    assert pv["before"]["run_id"] == sid and pv["before"]["hard_passed_under_new_constraints"] in (True, False)
    assert any(ch["dynamic"] for ch in pv["hard_constraint_status"] if "dynamic" in ch) and all(h["passed"] for h in pv["hard_constraint_status"])
    assert {"constraint_id", "before", "after", "delta"} <= set(pv["soft_scores"][0])
    assert pv["diff"]["summary"]["lessons_after"] == 10
    assert all(ch["to"]["room_id"] != "G1" for ch in pv["diff"]["changes"] if ch["to"])
    g = c.get(f"/api/proposals/{pid}/entries", params={"view": "class", "key": "A"}, headers=VIEWER).json()
    assert g["before"]["A"] and g["after"]["A"] and not any(e["room_id"] == "G1" for e in g["after"]["A"].values())
    with SessionLocal() as db:   # still nothing applied; preview run hidden from the normal run list
        assert db.query(models.DynamicConstraint).count() == 0
        assert db.get(models.ScheduleVersion, 1).is_current
    assert all(r["schedule_id"] != d["run_id"] for r in c.get("/api/schedules").json())

    # 4. admin confirmation
    ap = c.post(f"/api/proposals/{pid}/apply", headers=ADMIN)
    assert ap.status_code == 200 and ap.json()["version_no"] == 2
    vs = c.get("/api/versions", headers=VIEWER).json()
    assert vs["current"]["version_no"] == 2 and [v["is_current"] for v in vs["versions"]] == [True, False]
    dyn = c.get("/api/constraints/dynamic", headers=VIEWER).json()
    assert [x["type"] for x in dyn] == ["room_unavailable"] and dyn[0]["valid"]
    assert c.post(f"/api/proposals/{pid}/apply", headers=ADMIN).status_code == 409   # cannot apply twice

    # 5. the new current schedule honours the rule; a fresh Phase-2 run also includes the active constraint
    cur = c.get("/api/versions", headers=VIEWER).json()["current"]["run_id"]
    assert not any(e["room_id"] == "G1" for e in c.get(f"/api/schedules/{cur}").json()["entries"])
    sid3 = c.post("/api/schedules/generate", json=FAST).json()["schedule_id"]
    wait(c, sid3)
    res3 = c.get(f"/api/schedules/{sid3}").json()
    assert res3["schedule_status"] == "ready" and not any(e["room_id"] == "G1" for e in res3["entries"])
    assert any(x["constraint_id"].startswith("DC:") for x in res3["hard_constraint_validation"]["checks"])

    # 6. undo restores both the timetable and the constraint set
    u = c.post("/api/versions/undo", headers=ADMIN)
    assert u.status_code == 200 and u.json()["run_id"] == sid and u.json()["source"] == "undo"
    assert c.get("/api/constraints/dynamic", headers=VIEWER).json() == []

    # 7. audit trail
    audit = c.get("/api/audit", headers=ADMIN).json()
    actions = [a["action"] for a in audit]
    for need in ("ai.command", "proposal.create", "proposal.preview", "proposal.apply", "schedule.adopt", "schedule.undo"):
        assert need in actions, need
    ap_row = next(a for a in audit if a["action"] == "proposal.apply")
    assert ap_row["user"] == "alice" and ap_row["role"] == "admin" and ap_row["proposal_id"] == pid and ap_row["schedule_version_id"]
    assert ap_row["details"]["constraint_changes"]["added"] and ap_row["details"]["validation_passed"] is True
    ai_row = next(a for a in audit if a["action"] == "ai.command")
    assert ai_row["details"]["prompt"] == "ปิดห้อง G1" and ai_row["details"]["command"]["intent"] == "add_constraint"
    # AI history is separate from schedule history but linked through the proposal
    hist = c.get("/api/copilot/history", headers=ADMIN).json()
    assert hist[0]["proposal_id"] == pid and hist[0]["status"] == "proposal_draft"
    assert c.get(f"/api/proposals/{pid}", headers=ADMIN).json()["ai_interaction_id"] == hist[0]["id"]


def test_failed_solver_cancels_proposal_and_leaves_current_schedule_untouched(scheduled):
    c, sid = scheduled
    r = chat(c, "ปิดห้อง LAB วันอังคาร")      # LAB closed on TUE: only 3 lab slots remain for 4 science periods
    assert r["status"] == "proposal_draft", r["message"]
    pid = r["proposal"]["id"]
    d = preview_ready(c, pid)
    assert d["status"] == "failed" and d["can_apply"] is False
    assert d["error"]["solver_status"] == "INFEASIBLE" and d["error"]["diagnostics"]["proven_conflicts"]
    assert c.post(f"/api/proposals/{pid}/apply", headers=ADMIN).status_code == 409
    vs = c.get("/api/versions").json()
    assert vs["current"]["version_no"] == 1 and vs["current"]["run_id"] == sid
    assert c.get("/api/constraints/dynamic").json() == []
    with SessionLocal() as db:
        assert db.query(models.ScheduleVersion).count() == 1


def test_provably_conflicting_command_is_stopped_before_the_solver(scheduled):
    c, _ = scheduled
    r = chat(c, "ห้ามกลุ่ม A เรียนวันจันทร์คาบ 1-2")
    assert r["status"] == "rejected" and r["error"]["code"] == "constraint_conflict"
    assert any(s["stage"] == "constraint" and s["status"] == "failed" for s in r["stages"])
    with SessionLocal() as db:
        assert db.query(models.ScheduleProposal).count() == 0


def test_invalid_entity_and_day_messages_over_api(scheduled):
    c, _ = scheduled
    r = chat(c, "ห้ามครู T99 สอนวันจันทร์")
    assert r["status"] == "rejected" and r["error"]["code"] == "invalid_entity" and "T99" in r["message"]
    r = chat(c, "ห้ามครู T1 สอนวันพุธ")
    assert r["status"] == "rejected" and "ไม่มีวัน WED" in r["message"]
    r = chat(c, "สวัสดี")
    assert r["status"] == "clarify"
    r = chat(c, "")
    assert r["status"] == "rejected" and r["error"]["code"] == "empty_prompt"


def test_viewer_gets_answers_but_cannot_command(scheduled):
    c, _ = scheduled
    r = chat(c, "มีห้องไหนใช้งานน้อยที่สุด", VIEWER)
    assert r["status"] == "answered" and r["analysis"]["type"] == "room_utilization" and r["analysis"]["least_used"]["room_id"] == "TINY"
    assert r["explanation_by"] == "template"
    r = chat(c, "วิเคราะห์ภาระงานครู", VIEWER)
    assert r["analysis"]["type"] == "teacher_workload" and {x["teacher_id"] for x in r["analysis"]["rows"]} == {"T1", "T2", "T3"}
    r = chat(c, "ทำไม Solver จัดตารางแบบนี้", VIEWER)
    assert r["status"] == "answered" and r["analysis"]["type"] == "solver_result" and r["analysis"]["hard_passed"] is True
    r = chat(c, "Summarize the schedule", VIEWER)
    assert r["analysis"]["type"] == "summary" and r["analysis"]["lessons"] == 10
    r = chat(c, "ห้ามครู T1 สอนวันจันทร์", VIEWER)
    assert r["status"] == "rejected" and r["error"]["code"] == "permission_denied"
    r = chat(c, "จัดตารางใหม่", VIEWER)
    assert r["error"]["code"] == "permission_denied"
    assert c.get("/api/versions").json()["current"]["version_no"] == 1


def test_questions_without_a_schedule_say_so(client):
    load(ds.valid())
    r = chat(client, "สรุปผลการจัดตาราง", VIEWER)
    assert r["status"] == "no_schedule"


def test_optimize_objective_produces_comparable_before_after(scheduled):
    c, _ = scheduled
    r = chat(c, "ช่วยลดช่วงเวลาว่างของ A")
    assert r["status"] == "proposal_draft" and r["intent"] == "optimize_schedule"
    assert r["proposal"]["config_overrides"]["weights"]["S12"] > 10
    d = preview_ready(c, r["proposal"]["id"])
    assert d["status"] == "ready" and "score_delta" in d["preview"]
    s12 = next(t for t in d["preview"]["soft_scores"] if t["constraint_id"] == "S12")
    assert s12["after"] >= s12["before"]          # gaps did not get worse; before is re-scored with the same weights


def test_reject_and_stale_proposals(scheduled):
    c, sid = scheduled
    pid = chat(c, "ปิดห้อง G2")["proposal"]["id"]
    assert c.post(f"/api/proposals/{pid}/reject", json={"reason": "no"}, headers=VIEWER).status_code == 403
    assert c.post(f"/api/proposals/{pid}/reject", json={"reason": "ไม่ต้องการ"}, headers=ADMIN).json()["status"] == "rejected"
    assert c.post(f"/api/proposals/{pid}/preview", json=FAST, headers=ADMIN).status_code == 409
    # stale: current schedule changes between preview and apply
    pid2 = chat(c, "ปิดห้อง G1")["proposal"]["id"]
    assert preview_ready(c, pid2)["status"] == "ready"
    sid2 = c.post("/api/schedules/generate", json=FAST).json()["schedule_id"]
    wait(c, sid2)
    assert c.post("/api/versions/adopt", json={"run_id": sid2}, headers=ADMIN).status_code == 201
    r = c.post(f"/api/proposals/{pid2}/apply", headers=ADMIN)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "stale"
    assert c.get(f"/api/proposals/{pid2}").json()["status"] == "stale"
    audit = c.get("/api/audit", headers=ADMIN, params={"action": "proposal.reject"}).json()
    assert audit and audit[0]["details"]["reason"] == "ไม่ต้องการ"


def test_remove_constraint_through_ai_and_manual_proposal(scheduled):
    c, _ = scheduled
    body = {"summary": "ปิด G1", "add": [{"type": "room_unavailable", "params": {"room_id": "G1"}}]}
    assert c.post("/api/constraints/propose", json=body, headers=VIEWER).status_code == 403
    p1 = c.post("/api/constraints/propose", json=body, headers=ADMIN)
    assert p1.status_code == 201 and p1.json()["source"] == "manual"
    pid = p1.json()["id"]
    assert preview_ready(c, pid)["status"] == "ready"
    assert c.post(f"/api/proposals/{pid}/apply", headers=ADMIN).status_code == 200
    cid = c.get("/api/constraints/dynamic").json()[0]["id"]
    r = chat(c, f"ลบเงื่อนไข {cid}")
    assert r["status"] == "proposal_draft" and r["proposal"]["removed"][0]["id"] == cid
    r2 = chat(c, "ลบเงื่อนไข DC999")
    assert r2["status"] == "rejected" and r2["error"]["code"] == "unknown_constraint"
    bad = c.post("/api/constraints/propose", json={"add": [{"type": "nope", "params": {}}]}, headers=ADMIN)
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "unsupported_constraint"
    bad = c.post("/api/constraints/propose", json={"add": [{"type": "room_unavailable", "params": {"room_id": "X", "evil": 1}}]}, headers=ADMIN)
    assert bad.status_code == 422


def test_validate_endpoint_is_a_dry_run(scheduled):
    c, _ = scheduled
    ok = c.post("/api/constraints/validate", json={"constraints": [{"type": "room_unavailable", "params": {"room_id": "G1"}}]}, headers=VIEWER).json()
    assert ok["valid"] and ok["accepted"][0]["description"]
    bad = c.post("/api/constraints/validate", json={"constraints": [{"type": "room_unavailable", "params": {"room_id": "R404"}}]}, headers=VIEWER).json()
    assert not bad["valid"] and "R404" in bad["errors"][0]["details"][0]
    assert c.get("/api/constraints/dynamic").json() == []


def test_registry_endpoint(client):
    r = client.get("/api/constraints/registry", headers=VIEWER).json()
    assert len(r["hard"]) == 10 and len(r["soft"]) == 11 and any(t["type"] == "teacher_unavailable" for t in r["dynamic_types"])


def test_simulation_api_runs_real_solver_and_changes_nothing(scheduled):
    c, sid = scheduled
    sc = c.get("/api/simulation/scenarios", headers=VIEWER).json()
    assert len(sc["challenge"]) == 16
    r = c.post("/api/simulation/run", json={"scenario_ids": ["LC05"], "time_limit_seconds": 20, "num_workers": 4}, headers=ADMIN)  # Phase 5: 6 s / 2 workers is too short for the challenge dataset (needs ~12-15 s at 4 workers)
    assert r.status_code == 202
    jid = r.json()["job_id"]
    for _ in range(400):
        j = c.get(f"/api/simulation/jobs/{jid}", headers=VIEWER).json()
        if j["state"] != "running":
            break
        time.sleep(0.5)
    assert j["state"] == "done" and j["dataset"] == "challenge"
    res = j["results"][0]
    assert res["solver_status"] in ("OPTIMAL", "FEASIBLE") and res["hard_passed"] is True and res["passed_expectation"] is True
    assert c.post("/api/simulation/run", json={"scenario_ids": ["LC99"]}, headers=ADMIN).status_code == 404
    # nothing in the real database changed
    assert c.get("/api/constraints/dynamic").json() == [] and c.get("/api/versions").json()["current"]["run_id"] == sid
    # applying a simulation to the real dataset goes through the normal proposal path (LC05 references R09, absent here)
    p = c.post("/api/simulation/propose", json={"scenario_ids": ["LC05"]}, headers=ADMIN)
    assert p.status_code == 422 and "R09" in str(p.json())


def test_existing_phase2_endpoints_still_work_without_headers(scheduled):
    c, sid = scheduled
    assert c.get(f"/api/schedules/{sid}/validation").json()["passed"] is True
    assert c.post("/api/schedules/precheck").status_code == 200


def test_migration_adds_phase3_columns_to_existing_phase2_table(tmp_path):
    from sqlalchemy import create_engine, inspect, text

    from app.database import migrate
    eng = create_engine(f"sqlite:///{tmp_path}/old.db")
    with eng.begin() as conn:
        conn.execute(text("CREATE TABLE schedule_runs (id INTEGER PRIMARY KEY, state VARCHAR(20))"))
        conn.execute(text("INSERT INTO schedule_runs (id, state) VALUES (1, 'completed')"))
    migrate(eng)
    migrate(eng)   # idempotent
    cols = {c["name"] for c in inspect(eng).get_columns("schedule_runs")}
    assert {"purpose", "constraint_set"} <= cols
    with eng.connect() as conn:
        assert conn.execute(text("SELECT state, purpose FROM schedule_runs")).one() == ("completed", None)


def test_copilot_proposals_follow_the_saved_settings(scheduled):
    c, _ = scheduled
    prefs = c.get("/api/schedules/settings", headers=ADMIN).json()["prefs"]
    body = {**prefs, "reduce_teacher_gaps": False, "strict_special_rooms": True, "max_consecutive_periods": 3}
    assert c.put("/api/schedules/settings", json=body, headers=ADMIN).status_code == 200

    r = chat(c, "ปิดห้อง G1")
    ov = r["proposal"]["config_overrides"]
    assert ov["weights"]["S13"] == 0 and ov["allow_general_in_special_rooms"] is False and ov["max_consecutive_periods"] == 3
    assert ov["weight_stability"] == 15            # the re-schedule still stays close to the current timetable

    # what the command asks for explicitly wins over a switched-off rule
    r2 = chat(c, "ช่วยลดช่วงเวลาว่างของ A")
    assert r2["proposal"]["config_overrides"]["weights"]["S12"] > 10
    assert r2["proposal"]["config_overrides"]["weights"]["S13"] == 0
