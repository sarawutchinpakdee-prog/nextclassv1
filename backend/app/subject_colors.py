"""Timetable colour per subject.

Colours are palette keys (not hex values): the web app owns the actual light / dark shades for each key, so a
colour stays readable in both themes. Subjects an Admin has not coloured get an automatic colour from their
position in the sorted subject list, which gives neighbouring subjects different colours and is the same on
every page (admin timetable, personal timetable, QR viewer).
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models

PALETTE = ("rose", "orange", "amber", "lime", "emerald", "teal", "cyan", "sky", "indigo", "violet", "fuchsia", "stone")


def color_map(db: Session) -> dict[str, Any]:
    """{"colors": {subject_id: key, ...}, "custom": [subject ids coloured by an Admin], "palette": [...]}"""
    custom = {r.subject_id: r.color for r in db.scalars(select(models.SubjectColor)) if r.color in PALETTE}
    ids = sorted(set(db.scalars(select(models.Subject.subject_id))) | set(custom))
    auto = [i for i in ids if i not in custom]
    colors = {sid: PALETTE[n % len(PALETTE)] for n, sid in enumerate(auto)}
    colors.update(custom)
    return {"colors": colors, "custom": sorted(custom), "palette": list(PALETTE)}


def set_color(db: Session, subject_id: str, color: str | None, user_name: str) -> None:
    """Save (or with color=None, remove) an Admin's colour for one subject. The caller commits."""
    row = db.get(models.SubjectColor, subject_id)
    if color is None:
        if row is not None:
            db.delete(row)
        return
    if row is None:
        db.add(models.SubjectColor(subject_id=subject_id, color=color, updated_by=user_name))
    else:
        row.color, row.updated_by = color, user_name
