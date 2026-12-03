"""ORM models for the 7 core datasets plus import history."""
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Teacher(Base):
    __tablename__ = "teachers"
    teacher_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    department: Mapped[str] = mapped_column(String(100))
    max_periods_per_week: Mapped[int] = mapped_column(Integer)
    email: Mapped[str | None] = mapped_column(String(200), nullable=True)


class Subject(Base):
    __tablename__ = "subjects"
    subject_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    department: Mapped[str] = mapped_column(String(100))
    periods_per_week: Mapped[int] = mapped_column(Integer)
    room_type: Mapped[str] = mapped_column(String(50))
    credits: Mapped[str | None] = mapped_column(String(10), nullable=True)


class Room(Base):
    __tablename__ = "rooms"
    room_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    room_type: Mapped[str] = mapped_column(String(50))
    capacity: Mapped[int] = mapped_column(Integer)
    building: Mapped[str | None] = mapped_column(String(100), nullable=True)


class ClassGroup(Base):
    __tablename__ = "classes"
    class_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    grade_level: Mapped[str] = mapped_column(String(50))
    student_count: Mapped[int] = mapped_column(Integer)
    homeroom_teacher_id: Mapped[str | None] = mapped_column(
        ForeignKey("teachers.teacher_id"), nullable=True
    )


class TimeSlot(Base):
    __tablename__ = "timeslots"
    __table_args__ = (UniqueConstraint("day", "period", name="uq_timeslot_day_period"),)
    slot_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    day: Mapped[str] = mapped_column(String(10))
    period: Mapped[int] = mapped_column(Integer)
    start_time: Mapped[str] = mapped_column(String(5))
    end_time: Mapped[str] = mapped_column(String(5))
    slot_type: Mapped[str] = mapped_column(String(20), default="class")


class TeachingAssignment(Base):
    __tablename__ = "teaching_assignments"
    assignment_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    teacher_id: Mapped[str] = mapped_column(ForeignKey("teachers.teacher_id"))
    subject_id: Mapped[str] = mapped_column(ForeignKey("subjects.subject_id"))
    class_id: Mapped[str] = mapped_column(ForeignKey("classes.class_id"))
    periods_per_week: Mapped[int] = mapped_column(Integer)
    alt_teacher_ids: Mapped[str | None] = mapped_column(String(300), nullable=True)  # "T02|T03": solver may choose
    practice_periods: Mapped[int | None] = mapped_column(Integer, nullable=True)     # practice part (rest = theory)
    joint_key: Mapped[str | None] = mapped_column(String(32), nullable=True)         # same key = taught together (เรียนรวม)

    teacher = relationship(Teacher)
    subject = relationship(Subject)
    class_group = relationship(ClassGroup)


class Constraint(Base):
    __tablename__ = "constraints"
    constraint_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    constraint_type: Mapped[str] = mapped_column(String(50))
    target_type: Mapped[str] = mapped_column(String(20))
    target_id: Mapped[str] = mapped_column(String(32))
    day: Mapped[str | None] = mapped_column(String(10), nullable=True)
    period: Mapped[int | None] = mapped_column(Integer, nullable=True)
    value: Mapped[str | None] = mapped_column(String(100), nullable=True)
    priority: Mapped[str] = mapped_column(String(10), default="hard")
    note: Mapped[str | None] = mapped_column(Text, nullable=True)


class ImportLog(Base):
    __tablename__ = "import_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    source: Mapped[str] = mapped_column(String(20))  # upload | sample
    datasets: Mapped[str] = mapped_column(String(300))
    rows_imported: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[int] = mapped_column(Integer, default=0)
    warnings: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20))  # success | rejected


# ---------------------------------------------------------------- Phase 2
from sqlalchemy import JSON, Boolean, Float  # noqa: E402


class ScheduleRun(Base):
    """One solver run. Stored separately from the source datasets."""
    __tablename__ = "schedule_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    state: Mapped[str] = mapped_column(String(20), default="queued")          # queued | running | completed | failed
    dataset_id: Mapped[str] = mapped_column(String(32))                       # fingerprint of the input data
    solver_status: Mapped[str | None] = mapped_column(String(20), nullable=True)  # OPTIMAL | FEASIBLE | INFEASIBLE | UNKNOWN | MODEL_INVALID
    schedule_status: Mapped[str | None] = mapped_column(String(20), nullable=True)  # ready | rejected | no_solution
    hard_passed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    runtime_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    objective_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    best_bound: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    scores: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    validation: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    diagnostics: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    stats: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    entries = relationship("ScheduleEntry", cascade="all, delete-orphan", back_populates="run")


class ScheduleEntry(Base):
    __tablename__ = "schedule_entries"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("schedule_runs.id", ondelete="CASCADE"), index=True)
    assignment_id: Mapped[str] = mapped_column(String(32))
    teacher_id: Mapped[str] = mapped_column(String(32))
    subject_id: Mapped[str] = mapped_column(String(32))
    class_id: Mapped[str] = mapped_column(String(32))
    room_id: Mapped[str] = mapped_column(String(32))
    slot_id: Mapped[str] = mapped_column(String(32))
    day: Mapped[str] = mapped_column(String(10))
    period: Mapped[int] = mapped_column(Integer)

    run = relationship(ScheduleRun, back_populates="entries")


# ---------------------------------------------------------------- Phase 3
class DynamicConstraint(Base):
    """Active dynamic constraint instances (registry types). Changed only by applying a confirmed proposal."""
    __tablename__ = "dynamic_constraints"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    type: Mapped[str] = mapped_column(String(64))
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    hard: Mapped[bool] = mapped_column(Boolean, default=True)
    weight: Mapped[int] = mapped_column(Integer, default=20)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    label: Mapped[str | None] = mapped_column(String(300), nullable=True)
    source: Mapped[str] = mapped_column(String(20), default="manual")
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    proposal_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class ScheduleProposal(Base):
    """A proposed change (constraints and/or solver settings), solved as a separate preview run."""
    __tablename__ = "schedule_proposals"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    created_by: Mapped[str] = mapped_column(String(64))
    source: Mapped[str] = mapped_column(String(20))                  # ai | simulation | manual
    status: Mapped[str] = mapped_column(String(20), default="validating")  # solving | ready | failed | applied | rejected | stale
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    command: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    added: Mapped[list] = mapped_column(JSON, default=list)
    removed: Mapped[list] = mapped_column(JSON, default=list)
    constraint_set: Mapped[list] = mapped_column(JSON, default=list)   # full set the preview was solved with
    config_overrides: Mapped[dict] = mapped_column(JSON, default=dict)
    base_version_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    base_run_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    run_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    impact: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    preview: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ai_interaction_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    applied_version_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class ScheduleVersion(Base):
    """Schedule history: which validated run is the current timetable, with the constraint set it used."""
    __tablename__ = "schedule_versions"
    # Two changes saved at the same moment must not both become "current" (or share a version number): the database
    # refuses the second one and the API answers 409 concurrent_change. Existing databases get these in migrate().
    __table_args__ = (
        Index("ux_schedule_versions_version_no", "version_no", unique=True),
        Index("ux_schedule_versions_current", "is_current", unique=True,
              sqlite_where=text("is_current"), postgresql_where=text("is_current")),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    version_no: Mapped[int] = mapped_column(Integer)
    run_id: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    created_by: Mapped[str] = mapped_column(String(64))
    source: Mapped[str] = mapped_column(String(20))                  # adopt | proposal | undo
    proposal_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_current: Mapped[bool] = mapped_column(Boolean, default=False)
    parent_version_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    constraint_snapshot: Mapped[list] = mapped_column(JSON, default=list)
    total_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)


class AIInteraction(Base):
    """AI Copilot history (separate from schedule history; linked through proposal_id)."""
    __tablename__ = "ai_interactions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    conversation_id: Mapped[str] = mapped_column(String(64), index=True)
    user: Mapped[str] = mapped_column(String(64))
    role: Mapped[str] = mapped_column(String(20))
    prompt: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(String(20))               # gemini | rule_based | mock
    model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    raw_response: Mapped[str | None] = mapped_column(Text, nullable=True)
    intent: Mapped[str | None] = mapped_column(String(40), nullable=True)
    command: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(20))                 # answered | proposed | rejected | clarify | error
    stages: Mapped[list] = mapped_column(JSON, default=list)
    response: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    proposal_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    user: Mapped[str] = mapped_column(String(64))
    role: Mapped[str] = mapped_column(String(20))
    action: Mapped[str] = mapped_column(String(60))
    entity_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    outcome: Mapped[str] = mapped_column(String(20), default="ok")
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    ai_interaction_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    proposal_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    schedule_version_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


# Phase 3 columns on the Phase 2 run table (added by database.migrate() on existing databases)
ScheduleRun.purpose = mapped_column(String(20), default="production", nullable=True)      # production | preview
ScheduleRun.constraint_set = mapped_column(JSON, nullable=True)


# ---------------------------------------------------------------- Phase 4
class ShareLink(Base):
    """Read-only public timetable link (QR). The token is random (secrets.token_urlsafe), never a sequential id."""
    __tablename__ = "share_links"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    token: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    scope_type: Mapped[str] = mapped_column(String(20))            # group | teacher | room | all
    scope_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    label: Mapped[str | None] = mapped_column(String(200), nullable=True)
    allow_export: Mapped[bool] = mapped_column(Boolean, default=False)
    pinned_version_id: Mapped[int | None] = mapped_column(Integer, nullable=True)   # None = follows the current version
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    access_count: Mapped[int] = mapped_column(Integer, default=0)
    last_accessed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# ---------------------------------------------------------------- User accounts (login)
class UserAccount(Base):
    """A person who signs in with username + password.

    role: admin | viewer | teacher | student. A teacher account is linked to teachers.teacher_id and a student
    account to classes.class_id. The links are plain strings (no foreign key) on purpose: re-importing the CSV data
    replaces those tables, and that must never be blocked by, or delete, user accounts.
    """
    __tablename__ = "user_accounts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(20))
    teacher_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    class_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=True)
    token_version: Mapped[int] = mapped_column(Integer, default=0)     # +1 = every issued login token stops working
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Self-registration (login page): contact details, and the approval state of a registered teacher.
    # approval: None = normal account · "pending" = waiting for an Admin (inactive) · "rejected" = turned down (inactive)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    email: Mapped[str | None] = mapped_column(String(254), nullable=True)
    approval: Mapped[str | None] = mapped_column(String(20), nullable=True)


# ---------------------------------------------------------------- Subject colours (timetable)
class SubjectColor(Base):
    """Colour an Admin picked for a subject in the timetable. Kept in its own table, keyed by subject code and
    without a foreign key, so re-importing subjects.csv keeps the chosen colours. Subjects with no row get an
    automatic colour (see app/subject_colors.py)."""
    __tablename__ = "subject_colors"
    subject_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    color: Mapped[str] = mapped_column(String(20))
    updated_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


# ---------------------------------------------------------------- Teacher change requests (Admin approves)
class ChangeRequest(Base):
    """A teacher asks to move one of their lessons to another period (and/or room). The request is checked for
    conflicts before it can be sent; an Admin approves (the timetable then changes as a new version, source
    "request") or rejects it. Plain string ids, no foreign keys: re-importing CSV data never deletes requests."""
    __tablename__ = "change_requests"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    requested_by: Mapped[str] = mapped_column(String(64))                     # username (or display name)
    account_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    teacher_id: Mapped[str] = mapped_column(String(32), index=True)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)  # pending | approved | rejected | cancelled
    base_version_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    entry_id: Mapped[str] = mapped_column(String(80))                         # <assignment_id>@<slot_id> when sent
    assignment_id: Mapped[str] = mapped_column(String(32))
    subject_id: Mapped[str] = mapped_column(String(32))
    class_id: Mapped[str] = mapped_column(String(32))
    from_slot_id: Mapped[str] = mapped_column(String(32))
    from_room_id: Mapped[str] = mapped_column(String(32))
    to_slot_id: Mapped[str] = mapped_column(String(32))
    to_room_id: Mapped[str] = mapped_column(String(32))
    swap_entry_id: Mapped[str | None] = mapped_column(String(80), nullable=True)  # the lesson it swaps with, if any
    reason: Mapped[str] = mapped_column(Text)
    check_result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    applied_version_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


# ---------------------------------------------------------------- Teacher leave & substitute teaching
from sqlalchemy import Date  # noqa: E402


class TeacherLeave(Base):
    """A teacher is away on a date (whole day, or some periods). Lessons of that teacher on that day become
    substitution slots for an Admin to fill. The weekly timetable itself never changes."""
    __tablename__ = "teacher_leaves"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    created_by: Mapped[str] = mapped_column(String(64))
    teacher_id: Mapped[str] = mapped_column(String(32), index=True)
    leave_date: Mapped[Any] = mapped_column(Date, index=True)
    periods: Mapped[list | None] = mapped_column(JSON, nullable=True)          # None = whole day
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="active")         # active | cancelled


class Substitution(Base):
    """One lesson of a teacher on leave, and who teaches it instead (None until an Admin confirms someone)."""
    __tablename__ = "substitutions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    leave_id: Mapped[int] = mapped_column(Integer, index=True)
    lesson_date: Mapped[Any] = mapped_column(Date, index=True)
    slot_id: Mapped[str] = mapped_column(String(32))
    day: Mapped[str] = mapped_column(String(10))
    period: Mapped[int] = mapped_column(Integer)
    entry_id: Mapped[str] = mapped_column(String(80))
    assignment_id: Mapped[str] = mapped_column(String(32))
    subject_id: Mapped[str] = mapped_column(String(32))
    class_id: Mapped[str] = mapped_column(String(32), index=True)
    room_id: Mapped[str] = mapped_column(String(32))
    original_teacher_id: Mapped[str] = mapped_column(String(32), index=True)
    substitute_teacher_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(20), default="open")           # open | confirmed | cancelled
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    confirmed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# ---------------------------------------------------------------- Timetable sheet header (school name, term, logo)
class AppSetting(Base):
    """Small key -> value settings an Admin edits in the app (e.g. the school name printed on the timetable)."""
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
    updated_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class Student(Base):
    """Individual students (optional data). Each belongs to one student group (class_id) and studies its timetable."""
    __tablename__ = "students"
    student_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    class_id: Mapped[str] = mapped_column(String(32), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class StudentEnrollment(Base):
    """An extra subject a student takes with ANOTHER group (เรียนเพิ่ม/เรียนซ้ำ/วิชาเลือก): the lessons of
    `subject_id` taught to `section_class_id` join the student's own timetable."""
    __tablename__ = "student_enrollments"
    __table_args__ = (UniqueConstraint("student_id", "subject_id", "section_class_id", name="uq_student_enrollment"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    student_id: Mapped[str] = mapped_column(String(32), index=True)
    subject_id: Mapped[str] = mapped_column(String(32))
    section_class_id: Mapped[str] = mapped_column(String(32))
