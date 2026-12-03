"""Files attached to a question for น้องไทม์ AI: CSV / Excel / PDF / text become plain text, images stay images.

Everything is size-limited and nothing is stored: the file is read in memory, sent with the question, and dropped.
"""
from __future__ import annotations

import base64
import csv
import io
from dataclasses import dataclass

MAX_BYTES = 5 * 1024 * 1024          # one file
MAX_TEXT_CHARS = 12000               # what is sent to the AI service
IMAGE_TYPES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp"}
TEXT_EXT = {"csv", "txt", "tsv"}
EXCEL_EXT = {"xlsx", "xlsm"}
ACCEPTED = sorted(IMAGE_TYPES) + sorted(TEXT_EXT) + sorted(EXCEL_EXT) + ["pdf"]


class FileError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


@dataclass
class AttachedFile:
    name: str
    kind: str                 # "text" | "image"
    text: str = ""            # kind == "text": the extracted content (truncated)
    data_url: str = ""        # kind == "image"
    truncated: bool = False


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp874"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _excel_text(data: bytes) -> str:
    try:
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:
        raise FileError("bad_file", "เปิดไฟล์ Excel ไม่ได้ (ไฟล์อาจเสียหรือมีรหัสผ่าน)") from None
    out = io.StringIO()
    w = csv.writer(out)
    for ws in wb.worksheets:
        out.write(f"# sheet: {ws.title}\n")
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i >= 500 or out.tell() > MAX_TEXT_CHARS * 2:
                break
            w.writerow(["" if c is None else c for c in row])
    return out.getvalue()


def _pdf_text(data: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError:
        raise FileError("pdf_unsupported", "เซิร์ฟเวอร์นี้ยังอ่าน PDF ไม่ได้ (ยังไม่ได้ติดตั้ง pypdf) ลองแนบเป็นรูปภาพหรือ CSV แทน") from None
    try:
        reader = PdfReader(io.BytesIO(data))
        text = "\n".join((pg.extract_text() or "") for pg in reader.pages[:20])
    except Exception:
        raise FileError("bad_file", "เปิดไฟล์ PDF ไม่ได้ (ไฟล์อาจเสียหรือมีรหัสผ่าน)") from None
    if not text.strip():
        raise FileError("no_text", "PDF นี้ไม่มีข้อความให้อ่าน (อาจเป็นภาพสแกน) ลองแนบเป็นรูปภาพแทน")
    return text


def read_attachment(filename: str, data: bytes) -> AttachedFile:
    name = (filename or "file").rsplit("/", 1)[-1].rsplit("\\", 1)[-1][:120]
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if not data:
        raise FileError("empty", "ไฟล์ว่างเปล่า")
    if len(data) > MAX_BYTES:
        raise FileError("too_large", f"ไฟล์ใหญ่เกิน {MAX_BYTES // 1024 // 1024} MB")
    if ext in IMAGE_TYPES:
        return AttachedFile(name, "image", data_url=f"data:{IMAGE_TYPES[ext]};base64,{base64.b64encode(data).decode()}")
    if ext in TEXT_EXT:
        text = _decode(data)
    elif ext in EXCEL_EXT:
        text = _excel_text(data)
    elif ext == "pdf":
        text = _pdf_text(data)
    else:
        raise FileError("bad_type", f"ไม่รองรับไฟล์ .{ext or '?'} (รองรับ: {', '.join(ACCEPTED)})")
    if not text.strip():
        raise FileError("empty", "ไฟล์ไม่มีข้อความ")
    return AttachedFile(name, "text", text=text[:MAX_TEXT_CHARS], truncated=len(text) > MAX_TEXT_CHARS)
