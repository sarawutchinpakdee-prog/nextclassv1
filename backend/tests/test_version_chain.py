"""Version history: Undo keeps walking back (it never toggles between two versions), and two versions saved at the
same moment can never both be current (database unique indexes -> 409 concurrent_change)."""
import pytest
from sqlalchemy.exc import IntegrityError

from app import models, proposals
from app.auth import User
from app.database import SessionLocal

from . import scheduling_datasets as ds
from .test_phase4_api import ADMIN, gen
from .test_schedule_api import load

pytestmark = [pytest.mark.integration, pytest.mark.solver]


@pytest.fixture()
def three_versions(client):
    load(ds.valid())
    sid = gen(client)
    ids = []
    for _ in range(3):
        r = client.post("/api/versions/adopt", json={"run_id": sid}, headers=ADMIN)
        assert r.status_code == 201, r.text
        ids.append(r.json()["id"] if "id" in r.json() else client.get("/api/history", headers=ADMIN).json()["current_version_id"])
    return client, ids


def _current(c):
    h = c.get("/api/history", headers=ADMIN).json()
    return next(v for v in h["versions"] if v["id"] == h["current_version_id"]), h


def test_undo_walks_back_instead_of_toggling(three_versions):
    c, (v1, v2, v3) = three_versions
    by_id = {v["id"]: v for v in c.get("/api/history", headers=ADMIN).json()["versions"]}
    no = {i: by_id[i]["version_no"] for i in (v1, v2, v3)}

    assert c.post("/api/versions/undo", headers=ADMIN).status_code == 200
    cur, h = _current(c)
    assert f"เวอร์ชัน {no[v2]}" in cur["note"] and cur["parent_version_id"] == v1 and h["can_undo"]

    assert c.post("/api/versions/undo", headers=ADMIN).status_code == 200      # one more step back, not forward to v3
    cur, h = _current(c)
    assert f"เวอร์ชัน {no[v1]}" in cur["note"] and cur["parent_version_id"] is None and not h["can_undo"]

    r = c.post("/api/versions/undo", headers=ADMIN)                          # the start of the history
    assert r.status_code == 409


def test_only_one_current_version_and_unique_numbers(three_versions):
    c, (v1, v2, v3) = three_versions
    with SessionLocal() as db:
        db.add(models.ScheduleVersion(version_no=999, run_id=db.get(models.ScheduleVersion, v3).run_id, created_by="t",
                                      source="adopt", is_current=True))
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()
        db.add(models.ScheduleVersion(version_no=db.get(models.ScheduleVersion, v1).version_no, run_id=1, created_by="t",
                                      source="adopt", is_current=False))
        with pytest.raises(IntegrityError):
            db.flush()


def test_concurrent_save_is_refused_with_409(three_versions, monkeypatch):
    """Another request makes a version current between our read of the current version and our write."""
    c, (v1, v2, v3) = three_versions
    real = proposals.current_version
    raced = []

    def racing(db):
        prev = real(db)
        if not raced:
            raced.append(True)
            with SessionLocal() as other:          # the other request finishes first
                run = other.get(models.ScheduleRun, other.get(models.ScheduleVersion, v3).run_id)
                proposals._make_current(other, run, User("other", "admin", "dev"), "adopt", None, [])
                other.commit()
        return prev

    monkeypatch.setattr(proposals, "current_version", racing)
    with SessionLocal() as db:
        run = db.get(models.ScheduleRun, db.get(models.ScheduleVersion, v3).run_id)
        with pytest.raises(proposals.ProposalError) as exc:
            proposals._make_current(db, run, User("me", "admin", "dev"), "adopt", None, [])
    assert exc.value.status == 409 and exc.value.code == "concurrent_change"
    with SessionLocal() as db:
        assert db.query(models.ScheduleVersion).filter(models.ScheduleVersion.is_current.is_(True)).count() == 1
