import csv
import io

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import String, cast, or_, select
from sqlalchemy.orm import Session

from ..csv_specs import IMPORT_ORDER, SPECS
from ..exports import safe_cell
from ..auth import current_user
from ..database import get_db
from ..schemas import ColumnOut, DatasetInfo, RowsOut
from ..services import MODEL_MAP, counts, row_to_dict

router = APIRouter(prefix="/datasets", tags=["datasets"])
_read = [Depends(current_user)]  # Phase 4: any signed-in role may read


def _spec_or_404(key: str):
    spec = SPECS.get(key)
    if spec is None:
        raise HTTPException(404, f"Unknown dataset '{key}'")
    return spec


def _csv_response(filename: str, header: list[str], rows: list[list]) -> StreamingResponse:
    buf = io.StringIO()
    buf.write("﻿")  # BOM so Excel opens Thai text correctly
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows([[safe_cell(v) for v in r] for r in rows])
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("", response_model=list[DatasetInfo], dependencies=_read)
def list_datasets(db: Session = Depends(get_db)) -> list[DatasetInfo]:
    c = counts(db)
    out = []
    for key in IMPORT_ORDER:
        s = SPECS[key]
        cols = [ColumnOut(name=col.name, type=col.type, required=col.required, description=col.description,
                          enum=list(col.enum), min=col.min, max=col.max,
                          references=f"{col.fk[0]}.{col.fk[1]}" if col.fk else None, example=col.example)
                for col in s.columns]
        out.append(DatasetInfo(key=key, filename=s.filename, title=s.title, title_th=s.title_th,
                               description=s.description, primary_key=s.primary_key, columns=cols, count=c[key]))
    return out


@router.get("/{key}", response_model=RowsOut, dependencies=_read)
def list_rows(key: str, q: str | None = None, limit: int = Query(200, ge=1, le=5000), offset: int = Query(0, ge=0),
              db: Session = Depends(get_db)) -> RowsOut:
    spec = _spec_or_404(key)
    model = MODEL_MAP[key]
    stmt = select(model)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(*[cast(getattr(model, c), String).ilike(like) for c in spec.column_names]))
    all_rows = db.scalars(stmt.order_by(getattr(model, spec.primary_key))).all()
    rows = [row_to_dict(key, r) for r in all_rows[offset: offset + limit]]
    return RowsOut(key=key, total=len(all_rows), rows=rows)


@router.get("/{key}/template")
def template(key: str) -> StreamingResponse:
    spec = _spec_or_404(key)
    return _csv_response(spec.filename, spec.column_names, [[c.example for c in spec.columns]])


@router.get("/{key}/export", dependencies=_read)
def export(key: str, db: Session = Depends(get_db)) -> StreamingResponse:
    spec = _spec_or_404(key)
    model = MODEL_MAP[key]
    objs = db.scalars(select(model).order_by(getattr(model, spec.primary_key))).all()
    rows = [["" if v is None else v for v in row_to_dict(key, o).values()] for o in objs]
    return _csv_response(spec.filename, spec.column_names, rows)
