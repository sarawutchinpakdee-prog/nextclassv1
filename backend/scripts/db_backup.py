"""Backup / restore / migrate the Next Class database (Phase 5).

Portable JSON format: works for SQLite and PostgreSQL, so it is also the way to move
data from local SQLite to a production PostgreSQL database.

    python scripts/db_backup.py backup  [--out backups/next-class-YYYYmmdd-HHMM.json]
    python scripts/db_backup.py restore backups/<file>.json  [--yes]
    python scripts/db_backup.py verify  backups/<file>.json        # compare row counts with the database

The database is the one in DATABASE_URL (environment variable or backend/.env).
Restore REPLACES every table's content in one transaction (all-or-nothing) and asks for
confirmation unless --yes is given. Run it while the API is stopped.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sqlalchemy import DateTime, delete, func, insert, select, text  # noqa: E402

from app import models  # noqa: E402,F401  (register tables)
from app.database import Base, engine, init_db  # noqa: E402

FORMAT = "next-class-backup/1"


def _enc(v):
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    return v


def _tables():
    return list(Base.metadata.sorted_tables)  # parents before children


def backup(out: Path) -> Path:
    init_db()
    data = {"format": FORMAT, "created_at": datetime.now().isoformat(timespec="seconds"),
            "dialect": engine.dialect.name, "tables": {}}
    with engine.connect() as conn:
        for t in _tables():
            rows = conn.execute(select(t)).mappings().all()
            data["tables"][t.name] = [{k: _enc(v) for k, v in r.items()} for r in rows]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    total = sum(len(v) for v in data["tables"].values())
    print(f"backup OK: {out}  ({total} rows, {len(data['tables'])} tables)")
    return out


def _load(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("format") != FORMAT:
        raise SystemExit(f"ไม่ใช่ไฟล์ backup ของ Next Class ({path})")
    return data


def restore(path: Path, yes: bool) -> None:
    data = _load(path)
    if not yes:
        ans = input(f"Restore จะลบข้อมูลทั้งหมดใน {engine.url.render_as_string(hide_password=True)} แล้วแทนด้วย {path.name} — พิมพ์ YES เพื่อยืนยัน: ")
        if ans.strip() != "YES":
            raise SystemExit("ยกเลิก")
    init_db()
    tables = _tables()
    with engine.begin() as conn:  # one transaction: all or nothing
        for t in reversed(tables):
            conn.execute(delete(t))
        for t in tables:
            rows = data["tables"].get(t.name, [])
            if not rows:
                continue
            cols = {c.name: c for c in t.columns}
            fixed = []
            for r in rows:
                row = {}
                for k, v in r.items():
                    if k not in cols:
                        continue
                    if v is not None and isinstance(cols[k].type, DateTime) and isinstance(v, str):
                        v = datetime.fromisoformat(v)
                    row[k] = v
                fixed.append(row)
            conn.execute(insert(t), fixed)
        if engine.dialect.name == "postgresql":  # keep autoincrement sequences ahead of restored ids
            for t in tables:
                pk = [c for c in t.primary_key.columns if c.autoincrement is True or (c.type.python_type is int and len(t.primary_key.columns) == 1)]
                if len(pk) == 1 and pk[0].type.python_type is int:
                    conn.execute(text(f"SELECT setval(pg_get_serial_sequence('{t.name}', '{pk[0].name}'), "
                                      f"COALESCE((SELECT MAX({pk[0].name}) FROM {t.name}), 0) + 1, false)"))
    print(f"restore OK from {path.name}")
    verify(path)


def verify(path: Path) -> bool:
    data = _load(path)
    ok = True
    with engine.connect() as conn:
        for t in _tables():
            want = len(data["tables"].get(t.name, []))
            have = conn.execute(select(func.count()).select_from(t)).scalar_one()
            flag = "OK " if want == have else "DIFF"
            ok &= want == have
            print(f"  {flag} {t.name:24s} backup={want:6d} database={have:6d}")
    print("verify:", "ตรงกันทุกตาราง" if ok else "พบความต่าง")
    return ok


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backup")
    b.add_argument("--out", type=Path)
    r = sub.add_parser("restore")
    r.add_argument("file", type=Path)
    r.add_argument("--yes", action="store_true")
    v = sub.add_parser("verify")
    v.add_argument("file", type=Path)
    a = ap.parse_args()
    if a.cmd == "backup":
        backup(a.out or ROOT / "backups" / f"next-class-{datetime.now():%Y%m%d-%H%M%S}.json")
    elif a.cmd == "restore":
        restore(a.file, a.yes)
    else:
        raise SystemExit(0 if verify(a.file) else 1)


if __name__ == "__main__":
    main()
