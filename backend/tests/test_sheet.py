"""Timetable sheet header: Admin settings (school, term, logo, assembly column) and the sheet info in payloads."""
from datetime import date

import pytest

from app import models
from app.database import SessionLocal
from app.sheet import DEFAULT_SCHOOL, default_term

from . import scheduling_datasets as ds
from .test_phase4_api import ADMIN, VIEWER, v1  # noqa: F401  (fixture)
from .test_schedule_api import load


def test_default_term_follows_thai_academic_year():
    assert default_term(date(2026, 11, 30)) == "2/2569"
    assert default_term(date(2027, 2, 1)) == "2/2569"
    assert default_term(date(2027, 6, 1)) == "1/2570"


def test_admin_edits_sheet_settings(client):
    load(ds.valid())
    s = client.get("/api/sheet-settings", headers=VIEWER).json()
    assert s["school_name"] == DEFAULT_SCHOOL and s["term"] and s["assembly_time"] == "07:40-08:00"
    assert client.put("/api/sheet-settings", json={"school_name": "X"}, headers=VIEWER).status_code == 403
    assert client.put("/api/sheet-settings", json={"logo": "http://evil"}, headers=ADMIN).status_code == 422
    assert client.put("/api/sheet-settings", json={"nope": 1}, headers=ADMIN).status_code == 422
    r = client.put("/api/sheet-settings", json={"school_name": " โรงเรียนทดสอบ ", "term": "1/2570", "assembly_time": "",
                                                "logo": "data:image/png;base64,AAAA"}, headers=ADMIN)
    assert r.status_code == 200, r.text
    assert r.json()["school_name"] == "โรงเรียนทดสอบ" and r.json()["term"] == "1/2570" and r.json()["assembly_time"] == ""
    assert r.json()["logo"].startswith("data:image/png")
    with SessionLocal() as db:
        assert db.query(models.AuditLog).filter_by(action="sheet.settings").count() == 1
    r = client.put("/api/sheet-settings", json={"school_name": None, "logo": "", "assembly_time": None}, headers=ADMIN)
    assert r.json()["school_name"] == DEFAULT_SCHOOL and r.json()["logo"] == "" and r.json()["assembly_time"] == "07:40-08:00"


@pytest.mark.integration
@pytest.mark.solver
def test_timetable_and_public_view_carry_sheet(v1):  # noqa: F811
    c, *_ = v1
    t = c.get("/api/timetable", headers=VIEWER).json()
    sh = t["sheet"]
    e = t["entries"][0]
    assert sh["settings"]["school_name"] == DEFAULT_SCHOOL
    assert "credits" in sh["subjects"][e["subject_id"]] and "homeroom_teacher_name" in sh["groups"][e["class_id"]]
    link = c.post("/api/share", json={"scope_type": "all"}, headers=ADMIN).json()
    assert c.get(f"/api/public/{link['token']}").json()["sheet"]["subjects"]
