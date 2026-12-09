"""Small helpers of the manifest and the lake overlay (spec 5.2, 5.4)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

LAKE_SOURCE = "lake"  # kept current by the lake sync (spec 5.4)


def as_date(value: Any) -> date | None:
    """An ISO string, ``date`` or ``datetime`` as a ``date``; ``None`` stays ``None``."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])
