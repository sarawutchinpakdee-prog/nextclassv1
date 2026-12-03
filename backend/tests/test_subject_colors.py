"""Subject colours in the timetable: automatic defaults, Admin-only changes, kept across re-imports,
and included in the timetable / public viewer payloads."""
import pytest

from app import models
from app.database import SessionLocal
from app.subject_colors import PALETTE

from . import scheduling_datasets as ds
from .test_phase4_api import ADMIN, VIEWER, v1  # noqa: F401  (fixture)
from .test_schedule_api import load


def test_automatic_colours_are_distinct_and_stable(client):
    load(ds.valid())
    a = client.get("/api/subject-colors", headers=VIEWER).json()
    with SessionLocal() as db:
        ids = sorted(s.subject_id for s in db.query(models.Subject).all())
    assert sorted(a["colors"]) == ids and a["custom"] == [] and a["palette"] == list(PALETTE)
    assert len(set(a["colors"].values())) == min(len(ids), len(PALETTE))     # neighbours differ
    assert client.get("/api/subject-colors", headers=VIEWER).json() == a


def test_admin_sets_and_resets_colour(client):
    load(ds.valid())
    sid = sorted(client.get("/api/subject-colors").json()["colors"])[0]
    assert client.put(f"/api/subject-colors/{sid}", json={"color": "violet"}, headers=VIEWER).status_code == 403
    assert client.put(f"/api/subject-colors/{sid}", json={"color": "#ff0000"}, headers=ADMIN).status_code == 422
    assert client.put("/api/subject-colors/NOPE", json={"color": "teal"}, headers=ADMIN).status_code == 404
    r = client.put(f"/api/subject-colors/{sid}", json={"color": "violet"}, headers=ADMIN)
    assert r.status_code == 200, r.text
    assert r.json()["colors"][sid] == "violet" and r.json()["custom"] == [sid]
    r = client.put(f"/api/subject-colors/{sid}", json={"color": "teal"}, headers=ADMIN)
    assert r.json()["colors"][sid] == "teal"
    with SessionLocal() as db:
        assert db.query(models.AuditLog).filter_by(action="subject.color").count() == 2
    r = client.put(f"/api/subject-colors/{sid}", json={"color": None}, headers=ADMIN)
    assert r.status_code == 200 and r.json()["custom"] == [] and r.json()["colors"][sid] in PALETTE


def test_colour_survives_reimport(client):
    load(ds.valid())
    sid = sorted(client.get("/api/subject-colors").json()["colors"])[-1]
    client.put(f"/api/subject-colors/{sid}", json={"color": "fuchsia"}, headers=ADMIN)
    load(ds.valid())                                   # wipes and re-imports all master data
    assert client.get("/api/subject-colors", headers=VIEWER).json()["colors"][sid] == "fuchsia"


@pytest.mark.integration
@pytest.mark.solver
def test_timetable_and_public_view_carry_colours(v1):  # noqa: F811
    c, *_ = v1
    t = c.get("/api/timetable", headers=VIEWER).json()
    sid = t["entries"][0]["subject_id"]
    assert t["subject_colors"][sid] in PALETTE
    c.put(f"/api/subject-colors/{sid}", json={"color": "amber"}, headers=ADMIN)
    assert c.get("/api/timetable", headers=VIEWER).json()["subject_colors"][sid] == "amber"
    link = c.post("/api/share", json={"scope_type": "all"}, headers=ADMIN).json()
    p = c.get(f"/api/public/{link['token']}").json()
    assert p["subject_colors"][sid] == "amber"


def test_table_is_added_to_an_existing_database(tmp_path):
    """Older databases have no subject_colors table: init_db's create_all adds it without touching other tables."""
    from sqlalchemy import create_engine, inspect, text

    from app.database import Base

    eng = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with eng.begin() as conn:
        conn.execute(text("CREATE TABLE subjects (subject_id VARCHAR(32) PRIMARY KEY, name VARCHAR(200))"))
        conn.execute(text("INSERT INTO subjects VALUES ('S1', 'keep me')"))
    Base.metadata.create_all(bind=eng, tables=[models.SubjectColor.__table__])
    assert inspect(eng).has_table("subject_colors")
    with eng.connect() as conn:
        assert conn.execute(text("SELECT name FROM subjects")).scalar() == "keep me"
