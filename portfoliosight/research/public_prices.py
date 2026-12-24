"""Daily prices from Yahoo, for hand-run analyses only (the ``research`` extra).

The app, the jobs and the engine never import this: the host rule keeps that source out of
runtime code. Only tickers are sent.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

import pandas as pd


def fetch_public(tickers: Sequence[str], since: date) -> dict[str, pd.DataFrame]:
    """``close``, ``total_return`` (dividends reinvested) and ``dividend`` by day, per ticker.

    A ticker the source has no prices for is left out. A class share is written with a slash by
    brokers (``XYZ/B``) and with a hyphen by the source.
    """
    import yfinance  # pyright: ignore[reportMissingImports]

    names = {ticker: ticker.replace("/", "-") for ticker in tickers}
    data = yfinance.download(
        list(names.values()),
        start=since.isoformat(),
        auto_adjust=False,
        actions=True,
        group_by="ticker",
        progress=False,
    )
    found: dict[str, pd.DataFrame] = {}
    if data is None or data.empty:
        return found
    for ticker, name in names.items():
        if name not in data.columns.get_level_values(0):
            continue
        rows = data[name].dropna(subset=["Close", "Adj Close"])
        if rows.empty:
            continue
        found[ticker] = pd.DataFrame(
            {
                "close": rows["Close"],
                "total_return": rows["Adj Close"],
                "dividend": rows.get("Dividends", 0.0),
            }
        )
    return found
