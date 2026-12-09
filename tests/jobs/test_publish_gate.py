"""The publish gate (single price source spec 2026-11-16 section 3.1, plan task P4.1).

The generation date is Monday 2026-11-16; its XNYS session closed at 16:00 EST, 21:00 UTC.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from portfoliosight.data import lake as lake_mod
from portfoliosight.data.calendar import session_close
from portfoliosight.data.withheld import Withheld
from portfoliosight.jobs.publish_gate import publish_allowed

D_G = date(2026, 11, 16)


def _entry(through: date) -> lake_mod.LakeEntry:
    return lake_mod.LakeEntry(
        name="Vanguard Total Stock Market ETF",
        kind="etf",
        tier=1,
        source="lake",
        first_date=date(2001, 6, 15),
        last_date=through,
        adjusted_through=through,
        status="ok",
        digest="d" * 64,
    )


def _overlay(
    started_at: str | None, vouched: date, generated_at: str = "2026-11-17T02:40:00+00:00"
) -> lake_mod.LakeOverlay:
    return lake_mod.LakeOverlay(
        generated_at=generated_at,
        started_at=started_at,
        synced_at="2026-11-17T02:50:00+00:00",
        symbols={"VTI": _entry(vouched), "BND": _entry(date(2026, 11, 13))},
    )


def test_session_close_is_the_close_in_utc():
    assert session_close(D_G) == datetime(2026, 11, 16, 21, 0, tzinfo=UTC)
    # Summer time: the close is 20:00 UTC.
    assert session_close(date(2026, 10, 7)) == datetime(2026, 10, 7, 20, 0, tzinfo=UTC)
    # The day after Thanksgiving closes early, at 13:00 EST.
    assert session_close(date(2026, 11, 27)) == datetime(2026, 11, 27, 18, 0, tzinfo=UTC)


@pytest.mark.parametrize("day", [date(2026, 11, 15), date(2026, 11, 26)], ids=["sunday", "holiday"])
def test_session_close_refuses_a_day_without_a_session(day):
    with pytest.raises(ValueError, match="no XNYS session"):
        session_close(day)


def test_a_run_from_before_the_close_is_refused():
    allowed, reason = publish_allowed(_overlay("2026-11-14T02:10:00+00:00", D_G), D_G)
    assert allowed is False
    assert "2026-11-14T02:10:00+00:00" in reason and "2026-11-16T21:00:00+00:00" in reason


def test_a_run_that_started_before_the_close_and_ended_after_is_refused():
    overlay = _overlay("2026-11-16T20:50:00+00:00", D_G, generated_at="2026-11-16T21:20:00+00:00")
    allowed, reason = publish_allowed(overlay, D_G)
    assert allowed is False
    assert "2026-11-16T20:50:00+00:00" in reason and "2026-11-16T21:00:00+00:00" in reason


def test_a_run_that_started_exactly_at_the_close_is_refused():
    allowed, _ = publish_allowed(_overlay("2026-11-16T21:00:00+00:00", D_G), D_G)
    assert allowed is False


def test_a_record_without_started_at_is_refused():
    overlay = _overlay(None, D_G, generated_at="2026-11-17T02:40:00+00:00")
    allowed, reason = publish_allowed(overlay, D_G)
    assert allowed is False and "started_at" in reason


@pytest.mark.parametrize("started_at", ["2026-11-17T02:10:00", "yesterday", ""])
def test_a_started_at_that_is_not_an_aware_time_is_refused(started_at):
    allowed, reason = publish_allowed(_overlay(started_at, D_G), D_G)
    assert allowed is False and "started_at" in reason


def test_a_run_after_the_close_with_an_older_vouched_date_is_refused():
    allowed, reason = publish_allowed(
        _overlay("2026-11-17T02:10:00+00:00", date(2026, 11, 13)), D_G
    )
    assert allowed is False
    assert "2026-11-13" in reason and "2026-11-16" in reason


def test_a_run_that_meets_both_is_allowed():
    allowed, reason = publish_allowed(_overlay("2026-11-17T02:10:00+00:00", D_G), D_G)
    assert allowed is True
    assert "2026-11-17T02:10:00+00:00" in reason and "2026-11-16" in reason


def test_microseconds_and_another_offset_are_read_as_the_same_instant():
    # 18:10:00.5 PST is 02:10:00.5 UTC the next day.
    started = "2026-11-16T18:10:00.500000-08:00"
    assert publish_allowed(_overlay(started, D_G), D_G)[0] is True


def test_a_withheld_entry_does_not_vouch_the_generation_date():
    overlay = _overlay("2026-11-17T02:10:00+00:00", date(2026, 11, 13))
    withheld = Withheld(note="bad prints", good_through=D_G, since=date(2026, 11, 17))
    held = _entry(D_G).model_copy(update={"withheld": withheld})
    overlay.symbols["CTVA"] = held
    assert publish_allowed(overlay, D_G)[0] is False


def test_no_lake_record_is_refused():
    allowed, reason = publish_allowed(lake_mod.LakeOverlay(), D_G)
    assert allowed is False and "no lake record" in reason
