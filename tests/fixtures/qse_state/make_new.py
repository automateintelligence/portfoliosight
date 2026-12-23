# pyright: reportMissingImports=false
# Offline fixture generator, run against a QSE checkout (not the app, not a test).
"""Writes ``new/``: the files QSE #211 (024aeaa6) leaves after its load over ``old/``'s lake:
the state file in the vouched_in_state format, STB (a stub) and NEWF (no files) flagged by the
loader's own flag_symbol, VTI held by a dividend conflict, FUNDX vouched through 2026-10-09 but
published only up to the day before its 2019 uncounted action, and a refused bar.
Commands: README.md beside this file."""

import shutil
import sys
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd
from qse.data.lake_start import StartReport, flag_symbol
from qse.data.total_return_lake import LakeStore, RefusedBar, _record_refused

lake = LakeStore(Path(sys.argv[1]))
out = Path(sys.argv[2])
bars = pd.DataFrame(
    {
        "date": pd.to_datetime(["2026-10-08"]),
        "open": [1.0],
        "high": [1.0],
        "low": [1.0],
        "close": [1.0],
        "volume": [1000],
    }
)
with lake.book_session() as book:
    for symbol in ("STB", "NEWF"):
        report = StartReport(
            symbol,
            action="refused",
            reasons=["coverage_gap"],
            flaggable=True,
            kind="stock",
            checks={"coverage_gap": ["sessions missing"]},
            answers={"schwab": bars},
        )
        assert flag_symbol(
            lake, book, report, date(2026, 10, 12), datetime(2026, 10, 12, 23, tzinfo=UTC)
        )
    book.conflict(
        "VTI", ["dividend 2026-10-12: schwab 1.12, yfinance 1.10"], date(2026, 10, 12), "stitch"
    )
    _record_refused(
        book.get("VTI"),
        [
            RefusedBar(pd.Timestamp("2026-10-09"), 111.0, 111.5, 111.0, 111.2),
            RefusedBar(pd.Timestamp("2026-10-12"), float("nan"), 112.0, float("nan"), 112.0),
        ],
        "schwab",
        date(2026, 10, 12),
    )
    lake.save_book(book)
published = lake.adjusted_through(lake.load_book())
vouched = lake.load_book().through
assert "VTI" not in published, published  # withheld by the conflict
assert published["FUNDX"] < vouched["FUNDX"], published  # capped before its uncounted action
for name in ("_adjusted_through.json", "_corporate_actions_state.json"):
    shutil.copy(lake.root / name, out / name)
