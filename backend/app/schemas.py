"""Pydantic response models (also drive the OpenAPI docs at /docs)."""
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, field_serializer


class HealthOut(BaseModel):
    status: Literal["ok"]
    app: str
    version: str
    database: str


class ColumnOut(BaseModel):
    name: str
    type: str
    required: bool
    description: str
    enum: list[str] = []
    min: int | None = None
    max: int | None = None
    references: str | None = None
    example: str = ""


class DatasetInfo(BaseModel):
    key: str
    filename: str
    title: str
    title_th: str
    description: str
    primary_key: str
    columns: list[ColumnOut]
    count: int


class RowsOut(BaseModel):
    key: str
    total: int
    rows: list[dict[str, Any]]


class IssueOut(BaseModel):
    severity: Literal["error", "warning", "info"]
    code: str
    dataset: str
    message: str
    row: int | None = None
    column: str | None = None
    value: str | None = None
    suggestion: str | None = None


class DatasetReport(BaseModel):
    key: str
    title_th: str
    source: str
    filename: str | None
    total_rows: int
    valid_rows: int
    errors: int
    warnings: int
    infos: int


class ReportSummary(BaseModel):
    errors: int
    warnings: int
    infos: int
    datasets: int
    rows: int


class ValidationReport(BaseModel):
    ok: bool
    quality_score: int
    summary: ReportSummary
    datasets: list[DatasetReport]
    issues: list[IssueOut]
    truncated: bool


class ImportResult(BaseModel):
    committed: bool
    rows_imported: int
    datasets: list[str]
    message: str
    report: ValidationReport


class ImportLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime
    source: str
    datasets: str
    rows_imported: int
    errors: int
    warnings: int
    status: str

    @field_serializer("created_at")
    def _utc(self, v: datetime) -> str:  # SQLite drops tzinfo; values are stored in UTC
        return (v if v.tzinfo else v.replace(tzinfo=timezone.utc)).isoformat()


class DashboardOut(BaseModel):
    counts: dict[str, int]
    totals: dict[str, int]
    quality_score: int
    issues: ReportSummary
    readiness: list[dict[str, Any]]
    teacher_load: list[dict[str, Any]]
    room_types: list[dict[str, Any]]
    departments: list[dict[str, Any]]
    class_load: list[dict[str, Any]]
    week_grid: dict[str, Any]
    recent_imports: list[ImportLogOut]
