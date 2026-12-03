"""Database engine and session.

The schema uses only portable SQLAlchemy types, so switching DATABASE_URL to
PostgreSQL (postgresql+psycopg://...) works without code changes.
"""
import logging
from collections.abc import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings


class Base(DeclarativeBase):
    pass


def normalize_url(url: str) -> str:
    """Hosting providers hand out postgres:// or postgresql:// URLs; use the psycopg 3 driver for both."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def uses_transaction_pooler(url: str) -> bool:
    """Supabase's transaction pooler listens on port 6543 (session pooler and direct connections use 5432)."""
    from sqlalchemy.engine import make_url

    try:
        u = make_url(url)
    except Exception:
        return False
    return u.port == 6543


def make_engine(url: str) -> Engine:
    url = normalize_url(url)
    kwargs: dict = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    elif url.startswith("postgresql"):
        # Hosted Postgres (Supabase, Render, Neon): small pool, recycle idle connections before the server drops them.
        kwargs.update(pool_size=5, max_overflow=5, pool_recycle=300)
        if uses_transaction_pooler(url):
            # PgBouncer / Supavisor in transaction mode cannot keep server-side prepared statements.
            kwargs["connect_args"] = {"prepare_threshold": None}
    engine = create_engine(url, **kwargs)
    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_conn, _):  # enforce foreign keys in SQLite
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()

    return engine


engine = make_engine(get_settings().database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def init_db() -> None:
    from . import models  # noqa: F401  (register models)

    Base.metadata.create_all(bind=engine)
    migrate()


# Phase 3: columns added to existing Phase 2 tables. create_all() does not alter existing
# tables, so add them here (portable ALTER TABLE ... ADD COLUMN, SQLite and PostgreSQL).
_ADDED_COLUMNS = {"schedule_runs": {"purpose": "VARCHAR(20)", "constraint_set": "JSON"},
                  "teaching_assignments": {"alt_teacher_ids": "VARCHAR(300)", "practice_periods": "INTEGER",
                                          "joint_key": "VARCHAR(32)"},
                  "user_accounts": {"phone": "VARCHAR(32)", "email": "VARCHAR(254)", "approval": "VARCHAR(20)"}}
_ADDED_INDEXES = {"ux_schedule_versions_version_no": ("schedule_versions", "(version_no)"),
                  "ux_schedule_versions_current": ("schedule_versions", "(is_current) WHERE is_current")}


def migrate(eng: Engine | None = None) -> None:
    from sqlalchemy import inspect, text

    eng = eng or engine
    insp = inspect(eng)
    with eng.begin() as conn:
        for table, cols in _ADDED_COLUMNS.items():
            if not insp.has_table(table):
                continue
            have = {c["name"] for c in insp.get_columns(table)}
            for name, ddl in cols.items():
                if name not in have:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
    # Indexes added after a table already existed (create_all() only makes them for new tables). Each runs in its own
    # transaction: an old database that already holds duplicates keeps working, it only logs a warning.
    for name, ddl in _ADDED_INDEXES.items():
        if not insp.has_table(ddl[0]):
            continue
        try:
            with eng.begin() as conn:
                conn.execute(text(f"CREATE UNIQUE INDEX IF NOT EXISTS {name} ON {ddl[0]} {ddl[1]}"))
        except Exception as exc:  # noqa: BLE001
            logging.getLogger("next_class.database").warning("could not create index %s: %s", name, exc)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
