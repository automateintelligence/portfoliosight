r"""How has a holdings file done since a day, next to the same dollars in TSP L 2050?

    set -a; . ~/.secrets/portfoliosight.env; set +a    # for the served store
    UV_PROJECT_ENVIRONMENT=~/.cache/portfoliosight-research uv run --locked --python 3.12 \
        --extra research python scripts/compare_with_tsp.py HOLDINGS.csv \
        [--start YYYY-MM-DD] [--out DIR] [--lake DIR]

The holdings file has the columns ticker, shares, dollars; ``--start`` defaults to the date in
its name. Share counts are held fixed and dividends reinvested. Prices come from the served store
(when its settings are in the environment), then the QSE lake (read only, where one is on this
machine), then a public source; TSP prices from tsp.gov. Writes a plot and a table into the
holdings file's folder. The holdings are private: keep both out of the repository. Needs the
``research`` extra.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import cast

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from portfoliosight.data import lake as lake_mod  # noqa: E402
from portfoliosight.data import manifest as manifest_mod  # noqa: E402
from portfoliosight.data import store as store_mod  # noqa: E402
from portfoliosight.data.providers.tsp import TspProvider  # noqa: E402
from portfoliosight.research.public_prices import fetch_public  # noqa: E402

BENCHMARK_ID = "TSP-L2050"
# A file's dollars are shares times one day's close, to rounding.
CLOSE_TOLERANCE = 0.0005
# Window returns of the two price sources further apart than this are named.
SOURCE_TOLERANCE = 0.0025
# Two listings of a dividend this close together are one payment.
SAME_DIVIDEND_DAYS = 5
# The live lake on the owner's laptop, else the frozen copy on the devbox.
LAKES = (
    lake_mod.DEFAULT_LAKE,
    "~/programming/quant-scenario-engine/data/tft/snapshots/lake_full_20261209/lake",
)


@dataclass
class Comparison:
    portfolio: pd.Series  # dollars by day
    tsp: pd.Series  # the same dollars in the benchmark, on the same days
    changes: pd.Series  # dollar change by ticker over the window
    unpriced: dict[str, float]  # ticker to dollars, for holdings left out of both lines


def compare(
    dollars: Mapping[str, float],
    prices: Mapping[str, pd.Series],
    benchmark: pd.Series,
    start: date,
) -> Comparison:
    """Value the holdings, and the same dollars in the benchmark, from ``start`` on.

    ``prices`` and ``benchmark`` are total-return series by day. A day priced on only one side
    takes the other side's last price. The last day is the last one both sides have. A holding
    with no price on or before ``start`` is left out of both lines and returned in ``unpriced``.
    """
    first = pd.Timestamp(start)
    priced = [t for t in dollars if t in prices and not prices[t].loc[:first].dropna().empty]
    unpriced = {t: amount for t, amount in dollars.items() if t not in priced}
    if not priced:
        raise ValueError(f"no holding has a price on or before {start}")
    table = pd.DataFrame({t: prices[t] for t in priced}).sort_index()
    bench = benchmark.dropna().sort_index()
    last = min(table.index[-1], bench.index[-1])
    days = table.index.union(bench.index)
    days = days[days <= last]
    table = table.reindex(days).ffill().loc[first:]
    bench = bench.reindex(days).ffill().loc[first:]
    if table.empty or table.index[0] != first:
        raise ValueError(f"{start} is not a day with prices")

    amounts = pd.Series({t: dollars[t] for t in priced})
    values = table / table.iloc[0] * amounts
    return Comparison(
        values.sum(axis=1),
        bench / bench.iloc[0] * amounts.sum(),
        values.iloc[-1] - amounts,
        unpriced,
    )


def summarize(path: pd.Series) -> dict[str, float]:
    """Start and end value, change, and the worst fall from an earlier high."""
    start, end = float(path.iloc[0]), float(path.iloc[-1])
    peak = path.cummax()
    worst = (path / peak - 1.0).idxmin()
    low, high = cast(float, path[worst]), cast(float, peak[worst])
    return {
        "start": start,
        "end": end,
        "change": end - start,
        "change_pct": (end / start - 1.0) * 100.0,
        "drop": low - high,
        "drop_pct": (low / high - 1.0) * 100.0,
    }


def read_holdings(path: Path) -> pd.DataFrame:
    """``shares`` and ``dollars`` by ticker; a repeated ticker (two lots) is added up."""
    frame = pd.read_csv(path, encoding="utf-8-sig", dtype=str)
    for column in ("shares", "dollars"):
        frame[column] = frame[column].str.replace(r"[$,\s]", "", regex=True).astype(float)
    frame["ticker"] = frame["ticker"].str.strip()
    return cast(pd.DataFrame, frame.groupby("ticker", sort=False)[["shares", "dollars"]].sum())


def match_close_day(
    holdings: pd.DataFrame, closes: Mapping[str, pd.Series], start: date
) -> tuple[date, list[str]]:
    """The day whose closes the file's dollars come from, and the tickers that agree with it.

    Looks at the week up to ``start``; the day most tickers agree with wins, the latest on a tie.
    """
    first, last = pd.Timestamp(start - timedelta(days=7)), pd.Timestamp(start)
    table = pd.DataFrame(dict(closes)).sort_index().loc[first:last]
    if table.empty:
        raise ValueError(f"no closing prices in the week up to {start}")
    value = table * holdings["shares"].reindex(table.columns)
    wanted = holdings["dollars"].reindex(table.columns)
    agrees = (value - wanted).abs() <= wanted.abs() * CLOSE_TOLERANCE
    counts = agrees.sum(axis=1)
    day = counts[counts == counts.max()].index[-1]
    return day.date(), [t for t in table.columns if agrees.at[day, t]]


def load_served(tickers: list[str]) -> tuple[dict[str, pd.DataFrame], str | None]:
    """The served store's records (read only), and why it could not be used, if it could not."""
    try:
        return _read_served(store_mod.store_from_env(), tickers), None
    except store_mod.StoreConfigError as exc:
        return {}, str(exc)
    except (*store_mod.STORE_ERRORS, KeyError) as exc:
        # The class only: a client error's text can carry the account's address.
        return {}, f"reading it failed with {type(exc).__name__}"


def _read_served(store: store_mod.Store, tickers: list[str]) -> dict[str, pd.DataFrame]:
    entries = manifest_mod.load_manifest(store).symbols
    found: dict[str, pd.DataFrame] = {}
    for ticker in tickers:
        variants = (ticker, ticker.replace("/", "-"), ticker.replace("/", "."))
        symbol = next((s for s in variants if s in entries), None)
        if symbol is None or entries[symbol].status != "ok":
            continue
        record = store_mod.record_from_bytes(store.get(store_mod.record_key(symbol)))
        record = record.set_index("date")
        found[ticker] = pd.DataFrame({"close": record["close"], "total_return": record["tr_index"]})
    return found


def load_lake(
    lake: Path, tickers: list[str]
) -> tuple[dict[str, pd.DataFrame], dict[str, pd.Series]]:
    """The lake's records (read only), and the dividends it lists by ex-date.

    A record is kept only up to the day the lake vouches its dividend-adjusted price; a symbol
    it does not vouch has dividends here but no record.
    """
    vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
    records: dict[str, pd.DataFrame] = {}
    dividends: dict[str, pd.Series] = {}
    for ticker in tickers:
        variants = (ticker, ticker.replace("/", "-"), ticker.replace("/", "."))
        symbol = next(
            (s for s in variants if (lake / "eod_history" / f"{s}.parquet").exists()), None
        )
        if symbol is None:
            continue
        if symbol in vouched:
            rows = lake_mod.read_eod(lake / "eod_history" / f"{symbol}.parquet").set_index("date")
            rows = rows.loc[: pd.Timestamp(vouched[symbol])]
            records[ticker] = rows.rename(columns={"adj_close": "total_return"})
        listed = lake / "dividends" / f"{symbol}.parquet"
        if listed.exists():
            paid = pd.read_parquet(listed)
            if {"date", "value"} <= set(paid.columns):
                days = pd.to_datetime(paid["date"]).dt.tz_localize(None)
                dividends[ticker] = pd.Series(paid["value"].to_numpy(dtype=float), index=days)
    return records, dividends


def fill_dividends(
    public: Mapping[str, pd.DataFrame], listed: Mapping[str, pd.Series], start: date
) -> tuple[dict[str, pd.DataFrame], dict[str, list[tuple[date, float]]]]:
    """Reinvest, in the public frames, the dividends after ``start`` that they lack.

    A dividend whose ex-date the public source has no price for is reinvested at its next close,
    the first to show it, unless the adjusted price already carries it. Payments reaching the same
    close are added up. Returns the frames and, by ticker, the day and amount a share reinvested.
    """
    filled = dict(public)
    added: dict[str, list[tuple[date, float]]] = {}
    for ticker, paid in listed.items():
        if ticker not in public:
            continue
        frame = public[ticker].copy()
        known = list(frame.index[frame["dividend"].to_numpy(dtype=float) > 0])
        # Adjusted price over close: it steps up where the source has adjusted for a payment.
        ratio = cast(pd.Series, frame["total_return"] / frame["close"])
        due: dict[pd.Timestamp, float] = {}
        for day, value in paid.sort_index().items():
            day = cast(pd.Timestamp, day)
            if day <= pd.Timestamp(start) or value <= 0:
                continue
            if any(abs((day - other).days) <= SAME_DIVIDEND_DAYS for other in known):
                continue
            later = frame.loc[day:]
            if later.empty:  # no close shows it yet
                continue
            paid_on = cast(pd.Timestamp, later.index[0])
            before = frame.loc[: day - pd.Timedelta(days=1)]
            if paid_on != day and not before.empty:
                # The source can adjust for a payment on a row it gave no price for.
                step = (
                    cast(float, ratio.at[paid_on]) / cast(float, ratio.at[before.index[-1]]) - 1.0
                )
                if step > value / cast(float, before["close"].iloc[-1]) / 2.0:
                    continue
            known.append(day)
            due[paid_on] = due.get(paid_on, 0.0) + float(value)
        for paid_on, value in due.items():
            frame.loc[paid_on:, "total_return"] *= 1.0 + value / cast(
                float, frame.at[paid_on, "close"]
            )
            frame.loc[paid_on, "dividend"] = value
            added.setdefault(ticker, []).append((paid_on.date(), value))
        filled[ticker] = frame
    return filled, added


def join_sources(
    served: Mapping[str, pd.DataFrame],
    public: Mapping[str, pd.DataFrame],
    start: date,
) -> tuple[dict[str, pd.DataFrame], list[str], list[str]]:
    """One ``close``/``total_return`` frame per ticker, the served store first.

    A stored record is used up to its last dividend-adjusted row and carried on with the public
    source's returns. It is dropped where its close on ``start`` is not the public one. Returns the
    frames, the tickers that use the store from ``start``, and the tickers whose record was dropped.
    """
    first = pd.Timestamp(start)
    frames = dict(public)
    from_store, rejected = [], []
    for ticker, frame in served.items():
        stored = frame.dropna(subset=["total_return"])
        if stored.loc[:first].empty or stored.index[-1] < first:
            continue
        other = public.get(ticker)
        if other is not None:
            theirs = other.loc[:first, "close"]
            ours = stored.loc[:first, "close"]
            if not theirs.empty and abs(ours.iloc[-1] / theirs.iloc[-1] - 1.0) > CLOSE_TOLERANCE:
                rejected.append(ticker)
                continue
            tail = other.loc[other.index > stored.index[-1]]
            # Both are read on the same day, the last they share, or growth is counted twice.
            shared = stored.index.intersection(other.index)
            if len(shared) and not tail.empty:
                anchor = shared[-1]
                scale = cast(float, stored.at[anchor, "total_return"]) / cast(
                    float, other.at[anchor, "total_return"]
                )
                tail = tail.assign(total_return=tail["total_return"] * scale)
                stored = pd.concat([stored, tail[["close", "total_return"]]])
        frames[ticker] = stored
        from_store.append(ticker)
    return frames, from_store, rejected


def window_return(series: pd.Series, first: pd.Timestamp, last: pd.Timestamp) -> float:
    return float(series.loc[:last].iloc[-1] / series.loc[:first].iloc[-1] - 1.0)


def plot(result: Comparison, path: Path) -> None:
    import matplotlib  # pyright: ignore[reportMissingImports]

    matplotlib.use("Agg")
    import matplotlib.dates as mdates  # pyright: ignore[reportMissingImports]
    import matplotlib.pyplot as plt  # pyright: ignore[reportMissingImports]

    mine, tsp = result.portfolio, result.tsp
    lines = (("Your holdings", "#257de0", mine, tsp), ("TSP L 2050", "#f47230", tsp, mine))
    figure, axes = plt.subplots(figsize=(11, 6), dpi=150)
    for label, color, series, other in lines:
        above = series.iloc[-1] >= other.iloc[-1]
        axes.plot(series.index, series, color=color, linewidth=2, label=label)
        stats = summarize(series)
        axes.plot(series.index[-1], stats["end"], "o", color=color, markersize=7)
        axes.annotate(
            f"{label}\n${stats['end']:,.0f} ({stats['change_pct']:+.2f}%)",
            (series.index[-1], stats["end"]),
            xytext=(10, 8 if above else -8),
            textcoords="offset points",
            va="bottom" if above else "top",
            color="#191919",
            annotation_clip=False,
        )
    first, last = (cast(pd.Timestamp, mine.index[i]) for i in (0, -1))
    axes.axhline(mine.iloc[0], color="#999999", linewidth=0.8, linestyle=":")
    axes.set_title(
        f"${mine.iloc[0]:,.0f} at the close of {first:%b %-d, %Y}, "
        f"to the close of {last:%b %-d, %Y}",
        loc="left",
    )
    axes.yaxis.set_major_formatter(lambda value, _: f"${value:,.0f}")
    axes.xaxis.set_major_locator(mdates.AutoDateLocator(maxticks=8))
    axes.xaxis.set_major_formatter(mdates.DateFormatter("%b %-d"))
    axes.grid(axis="y", color="#e5e5e5", linewidth=0.8)
    axes.spines[["top", "right"]].set_visible(False)
    axes.legend(frameon=False, loc="best")
    figure.subplots_adjust(left=0.1, right=0.81, top=0.92, bottom=0.08)
    figure.savefig(path)
    plt.close(figure)


def table_text(result: Comparison, holdings: pd.DataFrame, notes: list[str]) -> str:
    first, last = (cast(pd.Timestamp, result.portfolio.index[i]) for i in (0, -1))
    mine, tsp = summarize(result.portfolio), summarize(result.tsp)
    rows = [
        f"# Holdings and TSP L 2050, close of {first:%Y-%m-%d} to close of {last:%Y-%m-%d}",
        "",
        "| | Your holdings | TSP L 2050 |",
        "|---|---:|---:|",
        f"| Start value | ${mine['start']:,.2f} | ${tsp['start']:,.2f} |",
        f"| End value | ${mine['end']:,.2f} | ${tsp['end']:,.2f} |",
        f"| Change, dollars | {_money(mine['change'])} | {_money(tsp['change'])} |",
        f"| Change, percent | {mine['change_pct']:+.2f}% | {tsp['change_pct']:+.2f}% |",
        f"| Worst drop from a high | {_money(mine['drop'])} ({mine['drop_pct']:.2f}%) "
        f"| {_money(tsp['drop'])} ({tsp['drop_pct']:.2f}%) |",
    ]
    ordered = cast(pd.Series, result.changes.sort_values(ascending=False))
    helped = cast(pd.Series, ordered[ordered > 0]).head(5)
    hurt = cast(pd.Series, ordered[ordered < 0]).tail(5).iloc[::-1]
    for title, chosen in (("Helped most", helped), ("Hurt most", hurt)):
        rows += ["", f"## {title}", "", "| Ticker | Dollars | Percent |", "|---|---:|---:|"]
        rows += [
            f"| {t} | {_money(v)} | {v / holdings.at[t, 'dollars'] * 100:+.2f}% |"
            for t, v in chosen.items()
        ]
    rows += ["", "## Notes", ""] + [f"- {note}" for note in notes]
    return "\n".join(rows) + "\n"


def _money(value: float) -> str:
    return f"{'+' if value >= 0 else '-'}${abs(value):,.2f}"


def _date_in_name(path: Path) -> date:
    found = re.search(r"\d{4}-\d{2}-\d{2}", path.name)
    if not found:
        raise SystemExit(f"no date in the name of {path.name}; give --start YYYY-MM-DD")
    return date.fromisoformat(found.group())


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Holdings against the same dollars in TSP L 2050.")
    parser.add_argument("holdings", type=Path)
    parser.add_argument("--start", type=date.fromisoformat, help="day the file was saved")
    parser.add_argument("--out", type=Path, help="folder for the plot and table")
    parser.add_argument("--lake", type=Path, help="QSE lake folder (read only)")
    args = parser.parse_args(argv)
    saved = args.start or _date_in_name(args.holdings)
    out = args.out or args.holdings.resolve().parent

    holdings = read_holdings(args.holdings)
    tickers = list(holdings.index)
    since = saved - timedelta(days=10)
    served, no_store = load_served(tickers)
    # A year back, to see who paid a dividend in the same weeks last year.
    public = fetch_public(tickers, saved - timedelta(days=380))
    lake = args.lake or next((p for d in LAKES if (p := Path(d).expanduser()).is_dir()), None)
    records, listed = load_lake(lake, tickers) if lake else ({}, {})

    # The public close wins here: a stored record that disagrees with it is dropped below.
    every = {**records, **served, **public}
    closes = {t: cast(pd.Series, f["close"]) for t, f in every.items()}
    start, agreeing = match_close_day(holdings, closes, saved)
    public, added = fill_dividends(public, listed, start)
    # The served store first; the lake where the store has nothing from the start day on.
    current = {
        t: f
        for t, f in served.items()
        if not f.loc[pd.Timestamp(start) :, "total_return"].dropna().empty
    }
    stored = {**records, **current}
    frames, from_store, rejected = join_sources(stored, public, start)
    benchmark = TspProvider().fetch_daily(BENCHMARK_ID, since, None)["adj_close"]

    end = min(benchmark.index[-1], max(f.index[-1] for f in frames.values()))
    prices = {t: cast(pd.Series, f["total_return"]).loc[:end] for t, f in frames.items()}
    result = compare(holdings["dollars"].to_dict(), prices, benchmark.loc[:end], start)
    first, last = (cast(pd.Timestamp, result.portfolio.index[i]) for i in (0, -1))
    # The last day each ticker's prices and dividends are the stored record's.
    stored_to = {
        t: min(cast(pd.Timestamp, stored[t]["total_return"].last_valid_index()), last)
        for t in from_store
    }

    notes = [
        f"The file's dollars match the close of {start} for {len(agreeing)} of "
        f"{len(holdings)} holdings; both lines start there. File total "
        f"${holdings['dollars'].sum():,.2f}.",
        f"This is about {(last - first).days / 7:.0f} weeks of data, "
        "too short to judge either one.",
        f"Prices: {len(set(stored_to) & set(current))} holdings from the served store and "
        f"{len(set(stored_to) - set(current))} from the QSE lake, each up to its last "
        "dividend-checked day and Yahoo after it, the rest from Yahoo; TSP L 2050 from tsp.gov. "
        "Dividends are reinvested in all of them.",
    ]
    if not lake:
        notes.append("No QSE lake was found on this machine.")
    supplied = [
        f"{t} (${value:,.3f} a share on {day}, ${value * holdings.at[t, 'shares']:,.0f} "
        "on these shares)"
        for t, paid in added.items()
        for day, value in paid
        if pd.Timestamp(day) > stored_to.get(t, first) and pd.Timestamp(day) <= last
    ]
    if supplied:
        notes.append(
            f"Dividends Yahoo lacks, taken from the QSE lake and reinvested: {', '.join(supplied)}."
        )
    if no_store:
        notes.append(f"The served store was not used: {no_store}.")
    differing = [t for t in tickers if t not in agreeing and t not in result.unpriced]
    if differing:
        notes.append(f"Dollars differ from shares times that close: {', '.join(differing)}.")
    if result.unpriced:
        named = ", ".join(f"{t} (${v:,.2f})" for t, v in result.unpriced.items())
        notes.append(f"NO PRICES, left out of both lines: {named}.")
    stale = [
        f"{t} ({prices[t].index[-1]:%Y-%m-%d})"
        for t in prices
        if t not in result.unpriced and prices[t].index[-1] < last
    ]
    if stale:
        notes.append(f"Last known price carried forward (day of it): {', '.join(stale)}.")
    if rejected:
        notes.append(
            f"Stored record not used, its close on {start} is not the public one: "
            + ", ".join(
                f"{t} (stored ${stored[t]['close'].loc[: str(start)].iloc[-1]:,.2f}, "
                f"public ${public[t]['close'].loc[: str(start)].iloc[-1]:,.2f})"
                for t in rejected
            )
            + "."
        )
    apart = [
        t
        for t, stop in stored_to.items()
        if t in public
        and stop > first
        and abs(
            window_return(prices[t], first, stop)
            - window_return(cast(pd.Series, public[t]["total_return"]), first, stop)
        )
        > SOURCE_TOLERANCE
    ]
    if apart:
        notes.append(
            "Stored record and Yahoo differ by more than 0.25 points (a dividend may be missing "
            f"from one; the stored figure is used): {', '.join(apart)}."
        )
    year = pd.Timedelta(days=365)
    quiet = []
    for t in prices:
        if t in result.unpriced or t not in public:
            continue
        since_day = stored_to.get(t, first)
        paid = public[t]["dividend"]
        before = paid.loc[since_day - year + pd.Timedelta(days=1) : last - year]
        now = paid.loc[since_day + pd.Timedelta(days=1) : last]
        if (before > 0).any() and not (now > 0).any():
            then = float(before.sum()) * holdings.at[t, "shares"]
            quiet.append(f"{t} (last year's payout on these shares: ${then:,.0f})")
    if quiet:
        notes.append(
            "Paid a dividend in these weeks last year and Yahoo lists none this year (not yet "
            f"due, or missing): {', '.join(quiet)}."
        )

    out.mkdir(parents=True, exist_ok=True)
    stem = f"portfolio_vs_l2050_{first:%Y-%m-%d}_to_{last:%Y-%m-%d}"
    plot(result, out / f"{stem}.png")
    text = table_text(result, holdings, notes)
    (out / f"{stem}.md").write_text(text, encoding="utf-8")
    print(text)
    print(f"Plot:  {out / f'{stem}.png'}\nTable: {out / f'{stem}.md'}")


if __name__ == "__main__":
    main()
