"""The arithmetic of scripts/compare_with_tsp.py, on made-up holdings and prices."""

from __future__ import annotations

from datetime import date
from typing import cast

import pandas as pd

from scripts.compare_with_tsp import compare, fill_dividends, join_sources, summarize


def _series(by_day: dict[int, float]) -> pd.Series:
    return pd.Series({pd.Timestamp(2026, 1, day): value for day, value in by_day.items()})


def _frame(close: dict[int, float], total_return: dict[int, float]) -> pd.DataFrame:
    return pd.DataFrame({"close": _series(close), "total_return": _series(total_return)})


def _cents(value: float) -> int:
    return round(value * 100)


def test_fixed_shares_against_the_benchmark_over_uneven_days():
    # AAA's stored record has no dividend-adjusted price after the 6th: the public one carries on
    # from there, though it has no price on the 6th itself. BBB's stored close disagrees with the
    # public one on the start day, so the whole stored record is dropped. BBB has no price on the
    # 6th; LATE has none on the start day.
    # The public source lacks BBB's dividend of 2.00 on the 7th (listed twice by the other one).
    bbb_close = {5: 20.0, 7: 20.0, 8: 180.0 / 11.0}
    public_bbb = _frame(bbb_close, bbb_close).assign(dividend=0.0)
    filled, added = fill_dividends(
        {"BBB": public_bbb},
        {"BBB": _series({7: 2.0, 8: 2.0})},
        start=date(2026, 1, 5),
    )
    assert added == {"BBB": [(date(2026, 1, 7), 2.0)]}

    frames, from_store, rejected = join_sources(
        served={
            "AAA": _frame({5: 10.0, 6: 12.0, 7: 9.0}, {5: 100.0, 6: 120.0, 7: float("nan")}),
            "BBB": _frame({5: 17.0, 7: 22.0, 8: 18.0}, {5: 1.0, 7: 2.0, 8: 3.0}),
        },
        public={
            "AAA": _frame({5: 10.0, 7: 9.0, 8: 11.0}, {5: 10.0, 7: 9.0, 8: 11.0}),
            "BBB": filled["BBB"],
            "LATE": _frame({7: 5.0, 8: 6.0}, {7: 5.0, 8: 6.0}),
        },
        start=date(2026, 1, 5),
    )
    assert (from_store, rejected) == (["AAA"], ["BBB"])

    result = compare(
        dollars={"AAA": 1000.0, "BBB": 500.0, "NONE": 250.0, "LATE": 100.0},
        prices={ticker: cast(pd.Series, frame["total_return"]) for ticker, frame in frames.items()},
        # No price on the 7th, and one day past the holdings' last.
        benchmark=_series({5: 100.0, 6: 110.0, 8: 99.0, 9: 150.0}),
        start=date(2026, 1, 5),
    )

    assert result.unpriced == {"NONE": 250.0, "LATE": 100.0}
    assert [pd.Timestamp(day).day for day in result.portfolio.index] == [5, 6, 7, 8]
    assert [_cents(v) for v in result.portfolio] == [150000, 170000, 145000, 155000]
    assert [_cents(v) for v in result.tsp] == [150000, 165000, 165000, 148500]
    assert {t: _cents(v) for t, v in result.changes.items()} == {"AAA": 10000, "BBB": -5000}

    portfolio = summarize(result.portfolio)
    assert _cents(portfolio["start"]) == 150000
    assert _cents(portfolio["end"]) == 155000
    assert _cents(portfolio["change"]) == 5000
    assert round(portfolio["change_pct"], 4) == 3.3333
    assert round(portfolio["drop_pct"], 4) == -14.7059
    assert _cents(portfolio["drop"]) == -25000
    assert round(summarize(result.tsp)["drop_pct"], 4) == -10.0


def test_a_dividend_on_a_day_without_a_public_price_is_reinvested_at_the_next_close():
    closes = {5: 20.0, 7: 20.0, 8: 22.0}
    # 6th: no public price (the same payment is listed again on the 8th). 5th: the start day,
    # already in its close. 20th: after the last public price, so no close shows it yet.
    filled, added = fill_dividends(
        {"BBB": _frame(closes, closes).assign(dividend=0.0)},
        {"BBB": _series({5: 1.0, 6: 2.0, 8: 2.0, 20: 3.0})},
        start=date(2026, 1, 5),
    )

    assert added == {"BBB": [(date(2026, 1, 7), 2.0)]}
    assert [_cents(v) for v in filled["BBB"]["total_return"]] == [2000, 2200, 2420]


def test_payments_in_a_price_gap_are_not_counted_twice_or_compounded():
    # DDD: the adjusted prices already carry the 6th's payment (the source dropped only its row).
    # EEE: two payments in one gap both buy at the same close, so they add up.
    closes = {5: 20.0, 14: 20.0}
    filled, added = fill_dividends(
        {
            "DDD": _frame({5: 20.0, 7: 18.0}, {5: 18.0, 7: 18.0}).assign(dividend=0.0),
            "EEE": _frame(closes, closes).assign(dividend=0.0),
        },
        {"DDD": _series({6: 2.0}), "EEE": _series({6: 2.0, 13: 3.0})},
        start=date(2026, 1, 5),
    )

    assert added == {"EEE": [(date(2026, 1, 14), 5.0)]}
    assert [_cents(v) for v in filled["DDD"]["total_return"]] == [1800, 1800]
    assert [_cents(v) for v in filled["EEE"]["total_return"]] == [2000, 2500]
