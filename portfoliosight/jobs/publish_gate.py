"""The publish gate of the daily build (single price source spec 2026-11-16, section 3.1).

The build publishes a generation for ``D_G`` only when the lake run the laptop sync recorded in
``meta/lake.json`` proves its prices: the run *started* after ``D_G``'s session closed (a run
that starts before the close can hold intraday bars, whenever it ends; ``generated_at`` is
written at the end of every save of the lake, so it proves nothing), and the latest date that
same run vouches among the symbols the sync took from it (``vouched_through``) is ``D_G`` or
later. Both values are the record's own, written together for one run; the entries are never
read here, since they may hold claims or entries kept from earlier runs. Anything else, a
missing record included, publishes nothing and the site stays on the last generation.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

from portfoliosight.data.calendar import session_close
from portfoliosight.data.lake import LakeOverlay


def started_instant(raw: str) -> datetime | None:
    """The run's start as an aware UTC instant, ``None`` when ``raw`` is not one."""
    try:
        moment = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return moment.astimezone(UTC) if moment.tzinfo is not None else None


def vouched_day(raw: str | None) -> date | None:
    """An ISO date, ``None`` when ``raw`` is not one."""
    if raw is None:
        return None
    try:
        return date.fromisoformat(raw) if len(raw) == 10 else None
    except ValueError:
        return None


def publish_allowed(overlay: LakeOverlay, d_g: date) -> tuple[bool, str]:
    """``(allowed, reason)``: may the generation of ``d_g`` be published from this lake record?"""
    if overlay.generated_at is None and not overlay.symbols:
        return False, "no lake record in meta/lake.json: nothing is published"
    if overlay.started_at is None:
        return False, (
            "the lake record has no started_at (the start of its last price run): "
            "nothing is published"
        )
    started = started_instant(overlay.started_at)
    if started is None:
        return False, (
            f"the lake record's started_at {overlay.started_at!r} is not a time with a UTC "
            "offset: nothing is published"
        )
    close = session_close(d_g)
    if started <= close:
        return False, (
            f"the lake run started at {started.isoformat()}, not after the close of "
            f"{d_g.isoformat()} at {close.isoformat()}: nothing is published"
        )
    latest = vouched_day(overlay.vouched_through)
    if latest is None:
        return False, (
            f"the lake record's vouched_through {overlay.vouched_through!r} is not a date: "
            "nothing is published"
        )
    if latest < d_g:
        return False, (
            f"the lake vouches prices through {latest.isoformat()}, before {d_g.isoformat()}: "
            "nothing is published"
        )
    return True, (
        f"the lake run started at {started.isoformat()}, after the close of {d_g.isoformat()}, "
        f"and vouches prices through {latest.isoformat()}"
    )
