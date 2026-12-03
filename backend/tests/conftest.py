import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
# TEST_DATABASE_URL runs the suite against another database (e.g. a throwaway PostgreSQL); default: a local SQLite file.
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or "sqlite:///./test_next_class.db"
# Tests never call a real AI service, even if backend/.env holds real keys (env vars override .env).
os.environ["AI_PROVIDER"] = "rule_based"
os.environ["GEMINI_API_KEY"] = ""
os.environ["AI_API_KEY"] = ""
os.environ["AI_BASE_URL"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture()
def client():
    from app.database import Base, engine
    from app.main import app

    Base.metadata.drop_all(bind=engine)
    # Phase 4: data/schedule changes are Admin-only, so the default test client acts as Admin.
    # Tests that check Viewer/default-role behaviour pass their own headers (or use `anon_client`).
    with TestClient(app, headers={"X-Role": "admin", "X-User": "test-admin"}) as c:
        yield c
    Base.metadata.drop_all(bind=engine)


def files_from(folder: Path, only: list[str] | None = None):
    out = []
    for p in sorted(folder.glob("*.csv")):
        if only and p.stem not in only:
            continue
        out.append(("files", (p.name, p.read_bytes(), "text/csv")))
    return out


def sample_records():
    """Typed rows of the bundled sample data, cleaned by the Phase 1 validator."""
    import csv

    from app.csv_specs import SPECS
    from app.validator import DatasetInput, validate

    folder = ROOT / "sample_data"
    inputs = {}
    for k, spec in SPECS.items():
        rows = list(csv.DictReader((folder / spec.filename).open(encoding="utf-8-sig")))
        inputs[k] = DatasetInput(k, rows, list(rows[0].keys()), "upload", spec.filename, list(range(2, len(rows) + 2)))
    rep = validate(inputs)
    return {k: [{c: r.get(c) for c in SPECS[k].column_names} for r in d.clean_rows] for k, d in rep.datasets.items()}


@pytest.fixture()
def anon_client(client):
    """Same app/database as `client`, but sends no role headers."""
    from app.main import app
    return TestClient(app)
