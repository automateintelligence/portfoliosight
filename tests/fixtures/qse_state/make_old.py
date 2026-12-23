# pyright: reportMissingImports=false
# Offline fixture generator, run against a QSE checkout (not the app, not a test).
"""Writes ``old/``: the state and published files QSE ed5789af (the laptop's daily job on
2026-12-23) leaves, with every row key that version writes. Commands: README.md
beside this file."""

import os
import shutil
import sys
from datetime import date
from pathlib import Path

import pandas as pd
from qse.data.corporate_actions import ActionHistory
from qse.data.total_return_lake import LakeStore, repair_symbol


class Source:
    def fetch(self, symbol, start):
        return ActionHistory(
            dividends=pd.DataFrame({"ex_date": pd.to_datetime(["2026-03-24"]), "amount": [1.0]}),
            splits=pd.DataFrame({"ex_date": pd.to_datetime([]), "ratio": []}),
        )


def eodhd() -> pd.DataFrame:
    d = ["2026-03-19", "2026-03-20", "2026-03-23", "2026-03-24", "2026-10-08", "2026-10-09"]
    c = [100.0, 100.0, 100.0, 99.0, 110.0, 111.0]
    a = [99.0, 99.0, 100.0, 99.0, 110.0, 111.0]
    return pd.DataFrame(
        {
            "date": pd.to_datetime(d),
            "open": c,
            "high": c,
            "low": c,
            "close": c,
            "adj_close": a,
            "volume": [1000] * 6,
        }
    )


def write(root: Path, symbol: str, eod: pd.DataFrame) -> LakeStore:
    store = LakeStore(root)
    for folder in (store.eod_dir, store.dividends_dir, store.splits_dir):
        folder.mkdir(parents=True, exist_ok=True)
    eod.to_parquet(store.eod_dir / f"{symbol}.parquet", index=False)
    pd.DataFrame().to_parquet(store.dividends_dir / f"{symbol}.parquet", index=False)
    pd.DataFrame().to_parquet(store.splits_dir / f"{symbol}.parquet", index=False)
    return store


out = Path(sys.argv[1])
work = out / "work"
lake = write(work / "lake", "VTI", eodhd())
backup = write(work / "backup", "VTI", eodhd())
assert repair_symbol(lake, backup, "VTI", Source(), run_date=date(2026, 10, 9)).vouched
write(work / "lake", "STB", eodhd().drop(columns="adj_close").iloc[4:])  # a stub
book = lake.load_book()
fund = book.get("FUNDX")  # a fund the loader priced from yfinance, with every optional key
fund.price_source = "yfinance"
fund.history_unverified = "yfinance prices with no independent history, owner-accepted"
fund.historical_splits_source = "yfinance"
fund.uncounted_actions = [{"date": "2019-04-09", "ratio": 1.0431, "source": "yfinance"}]
fund.repaired_sessions = [
    {
        "date": "2024-05-01",
        "source": "yfinance",
        "why": "schwab_gap",
        "schwab": None,
        "yfinance": 10.5,
    }
]
book.through["FUNDX"] = date(2026, 10, 9)
book.get("BLK").blocked = "adj_base_gap"
lake.save_book(book)
for name in ("_adjusted_through.json", "_corporate_actions_state.json"):
    shutil.copy(work / "lake" / name, out / name)
if not os.environ.get("KEEP"):
    shutil.rmtree(work)
