"""Turn uploaded Excel (.xlsx) and JSON files into the CSV files the importer already understands.

* .xlsx — every non-empty sheet becomes one CSV. A workbook with one sheet keeps the file's name
  (teachers.xlsx -> teachers.csv); a workbook with several sheets names each CSV after its sheet
  (one file with sheets "teachers", "rooms", ... imports all of them at once).
* .json — a list of objects becomes one CSV named after the file; an object whose values are lists
  ({"teachers": [...], "rooms": [...]}) becomes one CSV per key.

Values are written as text exactly as shown in the cell, so the validator checks them the same way as CSV.
"""
from __future__ import annotations

import csv
import io
import json
import re
from datetime import date, datetime, time
from typing import Any

EXCEL_EXT = (".xlsx", ".xlsm")
JSON_EXT = (".json",)
MAX_SHEETS = 14


class ConvertError(ValueError):
    """A file that cannot be turned into CSV; the message is shown to the user."""


def _stem(name: str) -> str:
    return name.rsplit(".", 1)[0] or "data"


def _safe(name: str) -> str:
    name = re.sub(r"[^\w\-. ]+", "_", name).strip(" ._") or "sheet"
    return name[:60]


def _cell(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, datetime):
        return v.strftime("%H:%M") if v.date() == date(1899, 12, 30) or v.year < 1901 else v.isoformat(sep=" ")
    if isinstance(v, time):
        return v.strftime("%H:%M")
    if isinstance(v, date):
        return v.isoformat()
    return str(v).strip()


def _to_csv(rows: list[list[str]]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerows(rows)
    return buf.getvalue().encode("utf-8")


def _trim(rows: list[list[str]]) -> list[list[str]]:
    rows = [r for r in rows if any(c != "" for c in r)]
    if not rows:
        return rows
    width = max((i + 1 for i, c in enumerate(rows[0]) if c != ""), default=0)
    return [(r + [""] * width)[:width] for r in rows]


def excel_to_csvs(name: str, data: bytes) -> list[tuple[str, bytes]]:
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:  # zip/xml errors: not a real workbook
        raise ConvertError(f"'{name}' เปิดเป็นไฟล์ Excel ไม่ได้ ({type(exc).__name__}) — บันทึกเป็น .xlsx ใหม่แล้วลองอีกครั้ง") from None
    sheets = []
    for ws in wb.worksheets[:MAX_SHEETS]:
        rows = _trim([[_cell(v) for v in row] for row in ws.iter_rows(values_only=True)])
        if rows:
            sheets.append((ws.title, rows))
    wb.close()
    if not sheets:
        raise ConvertError(f"'{name}' ไม่มีข้อมูลในชีตใดเลย")
    if len(sheets) == 1:
        return [(_safe(_stem(name)) + ".csv", _to_csv(sheets[0][1]))]
    return [(_safe(title) + ".csv", _to_csv(rows)) for title, rows in sheets]


def _records_to_rows(records: list[Any], where: str) -> list[list[str]]:
    if not all(isinstance(r, dict) for r in records):
        raise ConvertError(f"{where}: ต้องเป็นรายการของออบเจกต์ เช่น [{{\"teacher_id\": \"T01\", ...}}]")
    header: list[str] = []
    for r in records:
        for k in r:
            if k not in header:
                header.append(str(k))
    return [header] + [[_cell(r.get(k)) for k in header] for r in records]


def json_to_csvs(name: str, data: bytes) -> list[tuple[str, bytes]]:
    try:
        obj = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ConvertError(f"'{name}' ไม่ใช่ JSON ที่ถูกต้อง: {exc}") from None
    if isinstance(obj, list):
        return [(_safe(_stem(name)) + ".csv", _to_csv(_records_to_rows(obj, name)))]
    if isinstance(obj, dict) and obj and all(isinstance(v, list) for v in obj.values()):
        return [(_safe(k) + ".csv", _to_csv(_records_to_rows(v, f"{name} → {k}"))) for k, v in list(obj.items())[:MAX_SHEETS]]
    raise ConvertError(f"'{name}': รองรับ JSON แบบรายการออบเจกต์ หรือ {{\"ชื่อชุดข้อมูล\": [ ... ]}} เท่านั้น")


def to_csv_files(name: str, data: bytes) -> list[tuple[str, bytes]]:
    low = name.lower()
    if low.endswith(EXCEL_EXT):
        return excel_to_csvs(name, data)
    if low.endswith(JSON_EXT):
        return json_to_csvs(name, data)
    return [(name, data)]
