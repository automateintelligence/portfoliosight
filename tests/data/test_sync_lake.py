"""The lake sync (spec 5.4): what it takes, skips and releases, and when it refuses to run."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import logging
import sys
from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import cast
from zoneinfo import ZoneInfo

import exchange_calendars as xcals
import numpy as np
import pandas as pd
import pytest

from portfoliosight.data import lake as lake_mod
from portfoliosight.data import manifest as manifest_mod
from portfoliosight.data import store as store_mod
from portfoliosight.data.store import LocalStore
from portfoliosight.data.universe import TSP_FUNDS, FundMeta, Tiers
from tests.data.test_tsp_sync import FakeTsp

ROOT = Path(__file__).resolve().parents[2]
LATEST = date(2026, 10, 13)
STOPPED = date(2026, 3, 26)
# Wednesday 2026-10-14: QSE's stitch wrote the run at 06:50 PDT; the poll is at 07:30 PDT.
GENERATED = "2026-10-14T13:50:00+00:00"
NOW = datetime(2026, 10, 14, 14, 30, tzinfo=UTC)
TIERS = Tiers(
    tier1=("VTI",),
    tier2=("VTI", "BND", "SGOV"),
    tier3=("AAPL", "MSFT", "OLD", "GONE", "PART", "AHEAD", "BND"),
    income=frozenset({"BND"}),
    starter_slice=2,
)
SESSIONS = [
    date.fromisoformat(str(s)[:10])
    for s in xcals.get_calendar("XNYS").sessions_in_range("2026-01-02", LATEST.isoformat())
]


def _load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses resolve annotations through sys.modules
    spec.loader.exec_module(module)
    return module


sync_lake = _load_script("sync_lake")


def _eod(symbol: str, through: date) -> pd.DataFrame:
    days = [d for d in SESSIONS if d <= through]
    rng = np.random.default_rng(sum(map(ord, symbol)))
    close = 100.0 * np.cumprod(1.0 + rng.normal(0.0004, 0.01, len(days)))
    adj = close * np.linspace(0.97, 1.0, len(days))  # back-adjusted: equal on the last row
    return pd.DataFrame(
        {
            "date": pd.to_datetime([d.isoformat() for d in days]),
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "adj_close": adj,
            "volume": np.full(len(days), 1000, dtype="int64"),
        }
    )


def _actions(rows: list[tuple[str, str]]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "date": pd.to_datetime([day for day, _ in rows]),
            "value": [0.25] * len(rows),
            "source": pd.Series([source for _, source in rows], dtype="string"),
        }
    )


def _write_lake(
    root: Path,
    vouched: dict[str, str],
    generated: str = GENERATED,
    state: dict | None = None,
    started: str | None = None,
) -> Path:
    """The run's two files as QSE's ``save_book`` writes them, with one ``generated_at``:
    ``_adjusted_through.json`` and ``_corporate_actions_state.json`` (rows from ``state``);
    both carry ``started_at`` when ``started`` is given (QSE #201), else neither does."""
    for folder in ("eod_history", "dividends", "splits"):
        (root / folder).mkdir(parents=True, exist_ok=True)
    stamp = {"generated_at": generated} | ({"started_at": started} if started else {})
    (root / "_adjusted_through.json").write_text(
        json.dumps(stamp | {"method": "schwab+yfinance", "symbols": vouched})
    )
    (root / "_corporate_actions_state.json").write_text(
        json.dumps(stamp | {"symbols": state or {}})
    )
    return root


@pytest.fixture
def lake(tmp_path) -> Path:
    """AAPL and MSFT vouched through the latest session (AAPL with a yfinance dividend), OLD
    vouched and stopped in March, GONE not vouched, PART vouched a session short of its last
    row (taken, newest row price-only), AHEAD vouched past its last row, VTI (tier 1, the
    provider's) and BND (tier 2, a pending seed) current; SGOV not in the lake."""
    root = tmp_path / "lake"
    _write_lake(
        root,
        {
            "AAPL": LATEST.isoformat(),
            "MSFT": LATEST.isoformat(),
            "OLD": STOPPED.isoformat(),
            "PART": "2026-10-12",
            "AHEAD": LATEST.isoformat(),
            "VTI": LATEST.isoformat(),
            "BND": LATEST.isoformat(),
        },
    )
    for symbol in ("AAPL", "MSFT", "PART", "GONE", "VTI", "BND"):
        _eod(symbol, LATEST).to_parquet(root / "eod_history" / f"{symbol}.parquet", index=False)
    _eod("OLD", STOPPED).to_parquet(root / "eod_history" / "OLD.parquet", index=False)
    ahead = _eod("AHEAD", date(2026, 10, 12))
    ahead.to_parquet(root / "eod_history" / "AHEAD.parquet", index=False)
    _actions([("2026-02-09", "eodhd"), ("2026-05-11", "yfinance")]).to_parquet(
        root / "dividends" / "AAPL.parquet", index=False
    )
    _actions([("2026-05-21", "eodhd"), ("2026-08-20", "schwab")]).to_parquet(
        root / "dividends" / "MSFT.parquet", index=False
    )
    pd.DataFrame().to_parquet(root / "splits" / "MSFT.parquet")  # QSE's empty file: no columns
    _actions([("2026-03-02", "yfinance")]).to_parquet(
        root / "dividends" / "BND.parquet", index=False
    )
    return root


def _seed_entry(symbol: str, tier: int, kind: str) -> dict:
    return {
        "name": symbol,
        "kind": kind,
        "tier": tier,
        "income": False,
        "source": "seed",
        "first_date": "2026-01-02",
        "last_date": "2026-03-27",
        "adjusted_through": "2026-03-27",
        "status": "pending",
        "reason": "corporate actions not yet verified after 2026-03-27",
        "fetched_at": None,
    }


@pytest.fixture
def store(tmp_path) -> LocalStore:
    store = LocalStore(tmp_path / "store")
    vti = {
        **_seed_entry("VTI", 1, "etf"),
        "name": "Vanguard Total Stock Market ETF",
        "source": "seed+tiingo",
        "last_date": "2026-10-13",
        "adjusted_through": "2026-10-13",
        "status": "ok",
        "reason": None,
        "fetched_at": "2026-10-14T09:00:00+00:00",
    }
    entries = {
        "VTI": vti,
        "BND": {**_seed_entry("BND", 2, "etf"), "name": "Vanguard Total Bond Market ETF"},
        "AAPL": {**_seed_entry("AAPL", 3, "stock"), "source": "seed+tiingo", "status": "stale"},
        "MSFT": _seed_entry("MSFT", 3, "stock"),
        "OLD": _seed_entry("OLD", 3, "stock"),
    }
    store_mod.put_json(store, manifest_mod.MANIFEST_KEY, {"symbols": entries})
    return store


class Recording:
    """A store proxy that records every put (the five pinned methods only)."""

    def __init__(self, inner: LocalStore):
        self.inner = inner
        self.puts: list[str] = []

    def get(self, key):
        return self.inner.get(key)

    def put(self, key, data):
        self.puts.append(key)
        self.inner.put(key, data)

    def exists(self, key):
        return self.inner.exists(key)

    def list(self, prefix=""):
        return self.inner.list(prefix)

    def delete(self, key):
        self.inner.delete(key)


def _sync(
    lake: Path, store, now: datetime = NOW, withheld: dict | None = None, **kwargs
) -> tuple[int, list[str]]:
    """One sync; ``withheld``, when given, is written as the owner's list first (else it stays
    as the last call left it, empty at the start)."""
    path = lake.parent / "withheld.json"
    if withheld is not None or not path.exists():
        path.write_text(json.dumps(withheld or {}))
    lines: list[str] = []
    code = sync_lake.sync(
        lake=lake,
        store=store,
        now=now,
        tiers=TIERS,
        withheld_file=path,
        emit=lines.append,
        **kwargs,
    )
    return code, lines


def _snapshot(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def _manifest(store) -> dict[str, dict]:
    return store_mod.get_json(store, manifest_mod.MANIFEST_KEY)["symbols"]


def test_sync_takes_current_vouched_symbols_and_serves_them(lake, store):
    before = _snapshot(lake)
    code, lines = _sync(lake, store)
    assert code == 0, lines
    assert _snapshot(lake) == before  # the lake is only read

    entries = _manifest(store)
    for symbol in ("AAPL", "MSFT", "BND"):
        assert entries[symbol]["source"] == "lake", symbol
        assert entries[symbol]["status"] == "ok", symbol
        assert entries[symbol]["last_date"] == entries[symbol]["adjusted_through"] == "2026-10-13"
    assert entries["AAPL"]["relies_on_yfinance"] is True
    assert entries["MSFT"]["relies_on_yfinance"] is False
    # BND's only yfinance row is dated before 2026-03-21: not relied on.
    assert entries["BND"]["relies_on_yfinance"] is False
    assert entries["BND"]["kind"] == "etf" and entries["BND"]["tier"] == 2
    assert entries["BND"]["income"] is True
    assert entries["BND"]["name"] == "Vanguard Total Bond Market ETF"
    assert entries["AAPL"]["kind"] == "stock" and entries["AAPL"]["tier"] == 3
    # The lake takes the tier 1 fund the provider kept; March-stale and unvouched are not taken.
    assert entries["VTI"]["source"] == "lake"
    assert entries["OLD"]["source"] == "seed" and entries["OLD"]["status"] == "pending"
    assert {"GONE", "AHEAD", "SGOV"}.isdisjoint(entries)
    # vouched a session behind its last row: taken, the newest row price-only
    assert entries["PART"]["source"] == "lake" and entries["PART"]["status"] == "ok"
    assert entries["PART"]["adjusted_through"] == "2026-10-12"
    assert entries["PART"]["last_date"] == "2026-10-13"

    record = store_mod.get_record(store, "AAPL")
    eod = pd.read_parquet(lake / "eod_history" / "AAPL.parquet")
    expected = eod["adj_close"].to_numpy() / eod["adj_close"].iloc[0]
    np.testing.assert_allclose(record["tr_index"].to_numpy(), expected, rtol=0, atol=1e-12)
    np.testing.assert_array_equal(record["close"].to_numpy(), eod["close"].to_numpy())

    overlay = lake_mod.load_lake(store)
    assert overlay.generated_at == GENERATED
    assert sorted(overlay.symbols) == ["AAPL", "BND", "MSFT", "PART", "VTI"]

    listed = store_mod.get_json(store, manifest_mod.SYMBOLS_KEY)["symbols"]
    by_id = {row["id"]: row for row in listed}
    assert by_id["AAPL"]["kind"] == "stock" and by_id["MSFT"]["kind"] == "stock"
    assert {"AAPL", "MSFT", "BND", "PART", "VTI"} == set(by_id)


def test_dry_run_counts_by_status_and_reason_and_writes_nothing(lake, store):
    recording = Recording(store)
    code, lines = _sync(lake, recording, dry_run=True)
    assert code == 0 and recording.puts == []
    text = "\n".join(lines)
    assert "taken 5 (5 written, 0 unchanged); status {'ok': 5}" in text
    assert "served 5 (3 stocks); relies_on_yfinance 1" in text
    assert not any("kept current by the provider" in line for line in lines)
    for line in (
        "skipped 1: more than 3 sessions behind the lake's latest session",
        "skipped 1: not vouched by the lake",
        "skipped 1: vouched date is after the last price row",
        "skipped 1: not in the lake",
    ):
        assert line in lines, (line, lines)
    assert "dry run: nothing written" in lines


def test_a_symbol_more_than_three_sessions_behind_is_not_taken(lake, store):
    """The latest session is Tuesday 2026-10-13. MSFT, vouched four sessions back, keeps the
    provider's entry and record; AAPL, vouched three sessions back, is taken."""
    entries = _manifest(store)
    entries["MSFT"] = {**entries["MSFT"], "source": "seed+tiingo", "status": "ok", "reason": None}
    entries["MSFT"] |= {"last_date": "2026-10-13", "adjusted_through": "2026-10-13"}
    store_mod.put_json(store, manifest_mod.MANIFEST_KEY, {"symbols": entries})
    store.put("prices/MSFT.parquet", _old_bytes())
    vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
    _write_lake(lake, vouched | {"MSFT": "2026-10-07", "AAPL": "2026-10-08"})
    code, lines = _sync(lake, store)
    assert code == 0, lines
    assert "skipped 2: more than 3 sessions behind the lake's latest session" in lines  # and OLD
    msft = _manifest(store)["MSFT"]
    assert {key: msft[key] for key in entries["MSFT"]} == entries["MSFT"]
    assert store.get("prices/MSFT.parquet") == _old_bytes()
    assert "MSFT" in _listed(store) and "MSFT" not in lake_mod.load_lake(store).symbols
    aapl = _manifest(store)["AAPL"]
    assert (aapl["source"], aapl["status"]) == ("lake", "ok")


def test_a_taken_symbol_four_sessions_behind_stays_served(lake, store):
    """The take limit does not shorten the served rule: what the lake gave stays for 10."""
    assert _sync(lake, store)[0] == 0
    stored = store.get("prices/MSFT.parquet")
    vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
    # Monday 2026-10-19: AAPL is vouched through that day, MSFT still through 2026-10-13.
    _eod("AAPL", date(2026, 10, 19)).to_parquet(lake / "eod_history" / "AAPL.parquet", index=False)
    _write_lake(lake, vouched | {"AAPL": "2026-10-19"}, generated="2026-10-20T13:50:00+00:00")
    code, lines = _sync(lake, store, now=datetime(2026, 10, 20, 14, 30, tzinfo=UTC))
    assert code == 0, lines
    msft = _manifest(store)["MSFT"]
    assert (msft["source"], msft["status"], msft["last_date"]) == ("lake", "ok", "2026-10-13")
    assert "MSFT" in _listed(store)
    assert store.get("prices/MSFT.parquet") == stored


def test_a_new_run_rewrites_only_changed_symbols_and_a_repeat_is_a_no_op(lake, store):
    assert _sync(lake, store)[0] == 0
    recording = Recording(store)
    code, lines = _sync(lake, recording)
    assert code == 0 and recording.puts == []
    assert any("already synced" in line for line in lines)

    # The next lake run: only AAPL's files changed.
    vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
    _write_lake(lake, vouched, generated="2026-10-15T13:52:00+00:00")
    frame = pd.read_parquet(lake / "eod_history" / "AAPL.parquet")
    frame.loc[frame.index[-1], "volume"] = 2000
    frame.to_parquet(lake / "eod_history" / "AAPL.parquet", index=False)
    code, lines = _sync(lake, recording, now=datetime(2026, 10, 15, 14, 30, tzinfo=UTC))
    assert code == 0, lines
    assert [key for key in recording.puts if key.startswith("prices/")] == ["prices/AAPL.parquet"]
    assert "taken 5 (1 written, 4 unchanged); status {'ok': 5}" in "\n".join(lines)
    assert lake_mod.load_lake(store).generated_at == "2026-10-15T13:52:00+00:00"


@pytest.mark.parametrize(
    ("now", "generated", "code", "says"),
    [
        # Thursday 07:20 PDT, the run still yesterday's: wait quietly.
        (datetime(2026, 10, 15, 14, 20, tzinfo=UTC), GENERATED, 0, "waiting"),
        # Thursday 09:50 PDT, the last poll: alert, upload nothing.
        (datetime(2026, 10, 15, 16, 50, tzinfo=UTC), GENERATED, 1, "ALERT sync_lake"),
        # A run written before 06:45 PDT today (a late-night repair run) is not today's stitch.
        (datetime(2026, 10, 15, 17, 0, tzinfo=UTC), "2026-10-15T04:05:43+00:00", 1, "ALERT"),
        # Saturday: no stitch, nothing to do.
        (datetime(2026, 10, 17, 16, 0, tzinfo=UTC), GENERATED, 0, "weekend"),
    ],
)
def test_an_incomplete_lake_run_is_refused(lake, store, now, generated, code, says):
    vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
    _write_lake(lake, vouched, generated=generated)
    recording = Recording(store)
    got, lines = _sync(lake, recording, now=now)
    assert got == code and recording.puts == []
    assert says in lines[0]


def test_force_syncs_the_lake_run_there_is(lake, store):
    sunday_night = datetime(2026, 10, 19, 6, 0, tzinfo=UTC)
    code, lines = _sync(lake, store, now=sunday_night, force=True)
    assert code == 0 and lines[0].startswith("--force")
    assert _manifest(store)["AAPL"]["source"] == "lake"


def test_completion_is_compared_as_a_timestamp_not_a_string():
    # 06:45 PDT is 13:45 UTC; written with a -07:00 offset, a string compare would fail it.
    go, _, _ = sync_lake.gate(
        datetime(2026, 10, 14, 15, 0, tzinfo=UTC),
        datetime.fromisoformat("2026-10-14T06:46:00-07:00"),
        force=False,
    )
    assert go
    go, _, _ = sync_lake.gate(
        datetime(2026, 10, 14, 15, 0, tzinfo=UTC),
        datetime.fromisoformat("2026-10-14T13:44:59+00:00"),
        force=False,
    )
    assert not go


def test_a_symbol_the_lake_stops_vouching_is_kept_not_released(lake, store):
    """Replaces ``test_a_symbol_the_lake_stops_vouching_is_released`` (plan P2.2): nothing is
    released to ``seed``; the symbol keeps its lake entry and record, served by its dates."""
    assert _sync(lake, store)[0] == 0
    vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
    del vouched["MSFT"]
    _write_lake(lake, vouched, generated="2026-10-15T13:52:00+00:00")
    code, lines = _sync(lake, store, now=datetime(2026, 10, 15, 14, 30, tzinfo=UTC))
    assert code == 0 and "kept 1 taken earlier and not taken in this run (0 not served)" in lines
    msft = _manifest(store)["MSFT"]
    assert msft["source"] == "lake" and msft["status"] == "ok"
    assert msft["adjusted_through"] == "2026-10-13"
    assert "MSFT" in lake_mod.load_lake(store).symbols
    listed = {row["id"] for row in store_mod.get_json(store, manifest_mod.SYMBOLS_KEY)["symbols"]}
    assert "MSFT" in listed and "AAPL" in listed


def test_an_entry_another_writer_replaced_is_rewritten_with_its_record(lake, store):
    assert _sync(lake, store)[0] == 0
    # An older nightly wrote the manifest without the overlay and spliced AAPL's record.
    entries = _manifest(store)
    entries["AAPL"] = _seed_entry("AAPL", 3, "stock")
    store_mod.put_json(store, manifest_mod.MANIFEST_KEY, {"symbols": entries})
    store.put("prices/AAPL.parquet", b"clobbered")
    recording = Recording(store)
    code, lines = _sync(lake, recording)
    assert code == 0, lines
    assert [key for key in recording.puts if key.startswith("prices/")] == ["prices/AAPL.parquet"]
    assert _manifest(store)["AAPL"]["source"] == "lake"
    assert len(store_mod.get_record(store, "AAPL")) > 100


class RacingStore(LocalStore):
    """A nightly catalog write lands right after the sync reads the manifest."""

    raced = False

    def get_tagged(self, key: str) -> tuple[bytes, str]:
        data, tag = super().get_tagged(key)
        if key == manifest_mod.MANIFEST_KEY and not self.raced:
            self.raced = True
            nightly = json.loads(data)
            nightly["symbols"]["NEW"] = {**_seed_entry("NEW", 2, "etf"), "source": "tiingo"}
            store_mod.put_json(self, key, nightly)
        return data, tag


def test_the_manifest_write_never_overwrites_a_write_it_did_not_read(lake, store):
    racing = RacingStore(store.root)
    code, lines = _sync(lake, racing)
    assert code == 0 and racing.raced, lines
    entries = _manifest(store)
    assert entries["NEW"]["source"] == "tiingo"  # the other writer's entry survived
    assert entries["AAPL"]["source"] == "lake"  # and the sync's entries are in


def test_main_takes_its_own_lock_and_reports_an_unreadable_lake(tmp_path, monkeypatch):
    monkeypatch.setenv("PS_STORE", "local")
    monkeypatch.setenv("PS_LOCAL_STORE_DIR", str(tmp_path / "store"))
    lock = tmp_path / "state" / "sync_lake.lock"
    args = ["--lake", str(tmp_path / "missing"), "--lock", str(lock)]
    assert sync_lake.main(args, now=NOW) == 1
    assert lock.exists()
    with sync_lake._single_run(lock) as alone:
        assert alone
        assert sync_lake.main(args, now=NOW) == 0  # another sync holds it: nothing to do


def test_action_sources_reads_rows_after_the_cutoff_only(tmp_path):
    dividends = tmp_path / "dividends.parquet"
    pd.DataFrame(
        {
            "date": pd.to_datetime(["2026-03-20", "2026-03-23", "2026-06-01"]),
            "source": pd.Series(["yfinance", "eodhd", "schwab"], dtype="string"),
        }
    ).to_parquet(dividends, index=False)
    empty = tmp_path / "splits.parquet"
    pd.DataFrame().to_parquet(empty)
    assert sync_lake.action_sources([dividends, empty, tmp_path / "absent.parquet"]) == [
        "eodhd",
        "schwab",
    ]


def test_a_symbol_the_lake_brings_back_to_current_is_taken(lake, store):
    """QSE backfills a symbol that stopped in March: its date jumps to the latest session."""
    assert _sync(lake, store)[0] == 0
    assert "OLD" not in lake_mod.load_lake(store).symbols
    vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
    vouched["OLD"] = LATEST.isoformat()
    _write_lake(lake, vouched, generated="2026-10-15T13:52:00+00:00")
    _eod("OLD", LATEST).to_parquet(lake / "eod_history" / "OLD.parquet", index=False)
    recording = Recording(store)
    code, lines = _sync(lake, recording, now=datetime(2026, 10, 15, 14, 30, tzinfo=UTC))
    assert code == 0, lines
    assert [key for key in recording.puts if key.startswith("prices/")] == ["prices/OLD.parquet"]
    old = _manifest(store)["OLD"]
    assert (old["source"], old["status"], old["last_date"]) == ("lake", "ok", "2026-10-13")


def test_the_claim_comes_first_and_a_record_that_cannot_be_stored_is_retried(lake, store):
    class Failing(Recording):
        def put(self, key, data):
            if key == "prices/AAPL.parquet":
                raise OSError("R2 kept answering 500")
            super().put(key, data)

    failing = Failing(store)
    code, lines = _sync(lake, failing)
    assert code == 1 and any(
        line.startswith("ALERT sync_lake: 1 record(s)") and "AAPL" in line for line in lines
    )
    # The overlay claimed the symbols before any record changed.
    first_record = min(i for i, key in enumerate(failing.puts) if key.startswith("prices/"))
    assert failing.puts.index(lake_mod.LAKE_KEY) < first_record
    entries = _manifest(store)
    assert entries["MSFT"]["source"] == "lake" and entries["MSFT"]["status"] == "ok"
    # AAPL keeps its old record under a claim: the lake's, not fetched, not served yet.
    assert entries["AAPL"]["source"] == "lake" and entries["AAPL"]["status"] == "stale"
    assert entries["AAPL"]["last_date"] == "2026-03-27"
    overlay = lake_mod.load_lake(store)
    assert overlay.generated_at is None and overlay.symbols["AAPL"].digest == ""

    # The next poll stores only what is missing.
    recording = Recording(store)
    code, lines = _sync(lake, recording)
    assert code == 0, lines
    assert [key for key in recording.puts if key.startswith("prices/")] == ["prices/AAPL.parquet"]
    assert _manifest(store)["AAPL"]["status"] == "ok"
    assert lake_mod.load_lake(store).generated_at == GENERATED


def _fundamentals(lake: Path, files: dict[str, str]) -> None:
    folder = lake / lake_mod.FUNDAMENTALS_DIR
    folder.mkdir(exist_ok=True)
    for symbol, text in files.items():
        (folder / f"{symbol}.json").write_text(text)


def _general(name: str) -> str:
    return json.dumps({"General": {"Name": name}, "Highlights": {"MarketCapitalization": 1}})


def test_taken_symbols_carry_the_lake_name_and_unnamed_entries_get_it(lake, store):
    """AAPL is named by its fundamentals file; MSFT's file is empty and PART has none, so they
    keep their ticker; BND's file has no ``General.Name``, so it keeps the catalog's name. OLD
    (not taken, no name) gets the lake's name; VTI, which the lake now takes from the provider,
    gets the lake's name (``funds.json`` names it in production)."""
    _fundamentals(
        lake,
        {
            "AAPL": _general(" Apple Inc. "),
            "MSFT": "",
            "BND": json.dumps({"static": {"sector": "Bonds"}}),
            "OLD": _general("Old Industries Inc"),
            "VTI": _general("Vanguard Total Stock Market Index Fund ETF Shares"),
        },
    )
    before = _snapshot(lake)
    code, lines = _sync(lake, store)
    assert code == 0, lines
    assert _snapshot(lake) == before
    entries = _manifest(store)
    assert entries["AAPL"]["name"] == "Apple Inc."
    assert entries["MSFT"]["name"] == "MSFT" and entries["PART"]["name"] == "PART"
    assert entries["BND"]["name"] == "Vanguard Total Bond Market ETF"
    assert entries["OLD"]["name"] == "Old Industries Inc" and entries["OLD"]["source"] == "seed"
    assert entries["VTI"]["name"] == "Vanguard Total Stock Market Index Fund ETF Shares"
    assert lake_mod.load_lake(store).symbols["AAPL"].name == "Apple Inc."
    listed = {
        r["id"]: r["name"] for r in store_mod.get_json(store, manifest_mod.SYMBOLS_KEY)["symbols"]
    }
    assert listed["AAPL"] == "Apple Inc."
    assert listed["VTI"] == "Vanguard Total Stock Market Index Fund ETF Shares"
    assert (
        "names: 2 taken entries have only their ticker; "
        "1 entries other writers keep get the lake's name"
    ) in lines


def test_a_name_only_change_rewrites_the_entry_not_the_record(lake, store):
    assert _sync(lake, store)[0] == 0
    assert _manifest(store)["MSFT"]["name"] == "MSFT"
    # The next lake run changes no price file, only MSFT's fundamentals.
    vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
    _write_lake(lake, vouched, generated="2026-10-15T13:52:00+00:00")
    _fundamentals(lake, {"MSFT": _general("Microsoft Corporation")})
    recording = Recording(store)
    code, lines = _sync(lake, recording, now=datetime(2026, 10, 15, 14, 30, tzinfo=UTC))
    assert code == 0, lines
    assert [key for key in recording.puts if key.startswith("prices/")] == []
    assert "taken 5 (0 written, 5 unchanged); status {'ok': 5}" in "\n".join(lines)
    assert _manifest(store)["MSFT"]["name"] == "Microsoft Corporation"
    assert lake_mod.load_lake(store).symbols["MSFT"].name == "Microsoft Corporation"
    listed = {
        r["id"]: r["name"] for r in store_mod.get_json(store, manifest_mod.SYMBOLS_KEY)["symbols"]
    }
    assert listed["MSFT"] == "Microsoft Corporation"


HELD = {"note": "price error under repair", "good_through": "2026-03-20", "since": "2026-10-14"}
HELD_REASON = "price error under repair; no data since 2026-03-20"


def _listed(store) -> set[str]:
    return {row["id"] for row in store_mod.get_json(store, manifest_mod.SYMBOLS_KEY)["symbols"]}


def test_a_withheld_symbol_is_not_taken_served_or_rewritten(lake, store):
    assert _sync(lake, store)[0] == 0
    stored = store.get("prices/AAPL.parquet")
    assert _manifest(store)["AAPL"]["status"] == "ok"

    # The owner lists AAPL; the lake run is the one already synced.
    recording = Recording(store)
    code, lines = _sync(lake, recording, withheld={"AAPL": HELD})
    assert code == 0, lines
    assert [key for key in recording.puts if key.startswith("prices/")] == []
    assert store.get("prices/AAPL.parquet") == stored  # the record is kept as it is
    aapl = _manifest(store)["AAPL"]
    assert (aapl["source"], aapl["status"], aapl["reason"]) == ("lake", "unavailable", HELD_REASON)
    assert "AAPL" not in _listed(store) and "MSFT" in _listed(store)
    text = "\n".join(lines)
    assert "taken 4 (0 written, 4 unchanged); status {'ok': 4}" in text
    assert f"skipped 1: {sync_lake.SKIP_WITHHELD}" in lines
    # A nightly deployed before the withheld list drops the mark it does not know and
    # recomputes the status from the entry's dates: still not served.
    overlay = store_mod.get_json(store, lake_mod.LAKE_KEY)
    overlay["symbols"]["AAPL"].pop("withheld")
    older = manifest_mod.load_manifest(store)
    lake_mod.apply_lake(older, lake_mod.LakeOverlay.model_validate(overlay), LATEST)
    assert older.symbols["AAPL"].status != "ok"

    # A later run of the lake that changed AAPL's files still does not take it.
    vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
    _write_lake(lake, vouched, generated="2026-10-15T13:52:00+00:00")
    frame = pd.read_parquet(lake / "eod_history" / "AAPL.parquet")
    frame.loc[frame.index[-1], "volume"] = 2000
    frame.to_parquet(lake / "eod_history" / "AAPL.parquet", index=False)
    code, lines = _sync(lake, recording, now=datetime(2026, 10, 15, 14, 30, tzinfo=UTC))
    assert code == 0, lines
    assert [key for key in recording.puts if key.startswith("prices/")] == []
    assert store.get("prices/AAPL.parquet") == stored
    assert _manifest(store)["AAPL"]["status"] == "unavailable"
    assert "AAPL" not in _listed(store)


def test_a_symbol_withheld_before_it_was_ever_taken_is_catalogued_unavailable(lake, store):
    recording = Recording(store)
    code, lines = _sync(lake, recording, withheld={"AAPL": HELD})
    assert code == 0, lines
    assert "prices/AAPL.parquet" not in recording.puts
    aapl = _manifest(store)["AAPL"]
    assert (aapl["source"], aapl["status"], aapl["reason"]) == ("lake", "unavailable", HELD_REASON)
    assert "AAPL" not in _listed(store)
    assert f"skipped 1: {sync_lake.SKIP_WITHHELD}" in lines


def test_the_dry_run_counts_a_withheld_symbol_as_skipped(lake, store):
    recording = Recording(store)
    code, lines = _sync(lake, recording, withheld={"AAPL": HELD}, dry_run=True)
    assert code == 0 and recording.puts == []
    assert "taken 4 (4 written, 0 unchanged); status {'ok': 4}" in "\n".join(lines)
    assert f"skipped 1: {sync_lake.SKIP_WITHHELD}" in lines


def test_a_symbol_taken_off_the_list_is_taken_again_by_the_next_sync(lake, store):
    assert _sync(lake, store, withheld={"AAPL": HELD})[0] == 0
    assert _manifest(store)["AAPL"]["status"] == "unavailable"
    recording = Recording(store)
    code, lines = _sync(lake, recording, withheld={})
    assert code == 0, lines
    assert [key for key in recording.puts if key.startswith("prices/")] == ["prices/AAPL.parquet"]
    aapl = _manifest(store)["AAPL"]
    assert (aapl["source"], aapl["status"], aapl["reason"]) == ("lake", "ok", None)
    assert aapl["last_date"] == aapl["adjusted_through"] == LATEST.isoformat()
    assert "AAPL" in _listed(store)


def test_a_malformed_list_stops_the_sync_before_anything_is_written(lake, store):
    recording = Recording(store)
    bad = {"AAPL": HELD, "MSFT": {**HELD, "note": ""}}
    code, lines = _sync(lake, recording, withheld=bad)
    assert code == 1 and recording.puts == []
    alert = [line for line in lines if line.startswith("ALERT sync_lake")]
    assert len(alert) == 1 and "withheld.json" in alert[0] and "MSFT" in alert[0]


def test_the_nightly_and_a_restatus_after_the_sync_keep_a_withheld_symbol_unserved(lake, store):
    assert _sync(lake, store)[0] == 0
    assert _sync(lake, store, withheld={"AAPL": HELD})[0] == 0
    stored = store.get("prices/AAPL.parquet")
    assert _sync(lake, store, withheld={"AAPL": HELD})[0] == 0  # a repeat changes nothing
    assert store.get("prices/AAPL.parquet") == stored
    aapl = _manifest(store)["AAPL"]
    assert (aapl["source"], aapl["status"], aapl["reason"]) == ("lake", "unavailable", HELD_REASON)
    assert "AAPL" not in _listed(store)

    manifest = manifest_mod.load_manifest(store)
    manifest_mod.restatus(manifest, date(2026, 11, 2))
    assert manifest.symbols["AAPL"].status == "unavailable"
    assert manifest.symbols["AAPL"].reason == HELD_REASON


def test_a_withheld_symbol_stays_held_while_the_sync_stores_other_records(lake, store):
    """A provider walk that reads the overlay while the sync stores records must not find the
    withheld symbol missing from it (it would release it to the provider)."""
    assert _sync(lake, store)[0] == 0
    seen: list[lake_mod.LakeEntry | None] = []

    class Watching(Recording):
        def put(self, key, data):
            if key.startswith("prices/"):
                seen.append(lake_mod.load_lake(self.inner).symbols.get("AAPL"))
            super().put(key, data)

    vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
    _write_lake(lake, vouched, generated="2026-10-15T13:52:00+00:00")
    frame = pd.read_parquet(lake / "eod_history" / "MSFT.parquet")
    frame.loc[frame.index[-1], "volume"] = 2000
    frame.to_parquet(lake / "eod_history" / "MSFT.parquet", index=False)
    watching = Watching(store)
    now = datetime(2026, 10, 15, 14, 30, tzinfo=UTC)
    code, lines = _sync(lake, watching, now=now, withheld={"AAPL": HELD})
    assert code == 0, lines
    assert len(seen) == 1 and seen[0] is not None and seen[0].withheld is not None


def test_a_cutoff_at_the_last_session_is_not_served_by_a_writer_that_ignores_the_mark(lake, store):
    assert _sync(lake, store)[0] == 0  # AAPL is served through the latest session
    recent = {**HELD, "good_through": LATEST.isoformat()}
    assert _sync(lake, store, withheld={"AAPL": recent})[0] == 0
    overlay = store_mod.get_json(store, lake_mod.LAKE_KEY)
    overlay["symbols"]["AAPL"].pop("withheld")
    older = manifest_mod.load_manifest(store)
    lake_mod.apply_lake(older, lake_mod.LakeOverlay.model_validate(overlay), LATEST)
    assert older.symbols["AAPL"].status != "ok"


def test_a_withheld_symbol_another_writer_served_again_is_held_again_by_the_next_poll(lake, store):
    assert _sync(lake, store, withheld={"AAPL": HELD})[0] == 0
    # An older nightly put AAPL back to ok in the catalog and its view.
    entries = _manifest(store)
    entries["AAPL"] = {**entries["AAPL"], "status": "ok", "reason": None}
    store_mod.put_json(store, manifest_mod.MANIFEST_KEY, {"symbols": entries})
    view = store_mod.get_json(store, manifest_mod.SYMBOLS_KEY)
    view["symbols"].append({"id": "AAPL", "name": "AAPL", "kind": "stock", "tier": 3})
    store_mod.put_json(store, manifest_mod.SYMBOLS_KEY, view)
    code, lines = _sync(lake, store)  # the same lake run, the same list
    assert code == 0, lines
    assert _manifest(store)["AAPL"]["status"] == "unavailable"
    assert "AAPL" not in _listed(store)


def test_a_view_write_that_failed_is_redone_by_the_next_poll(lake, store):
    assert _sync(lake, store)[0] == 0
    assert "AAPL" in _listed(store)

    class ViewFails(Recording):
        def put(self, key, data):
            if key == manifest_mod.SYMBOLS_KEY:
                raise OSError("R2 kept answering 500")
            super().put(key, data)

    with pytest.raises(OSError):
        _sync(lake, ViewFails(store), withheld={"AAPL": HELD})
    assert _manifest(store)["AAPL"]["status"] == "unavailable"
    assert "AAPL" in _listed(store)  # the view still lists it
    code, lines = _sync(lake, store)
    assert code == 0, lines
    assert "AAPL" not in _listed(store)


def test_a_first_view_write_that_failed_is_redone_by_the_next_poll(lake, store):
    class ViewFails(Recording):
        def put(self, key, data):
            if key == manifest_mod.SYMBOLS_KEY:
                raise OSError("R2 kept answering 500")
            super().put(key, data)

    with pytest.raises(OSError):
        _sync(lake, ViewFails(store), withheld={"AAPL": HELD})
    assert not store.exists(manifest_mod.SYMBOLS_KEY)
    code, lines = _sync(lake, store)
    assert code == 0, lines
    assert "MSFT" in _listed(store) and "AAPL" not in _listed(store)


def test_name_and_kind_come_from_funds_json(lake, store):
    """``funds.json`` names and kinds a taken fund before the lake's files; a symbol outside
    it keeps the lake's name."""
    _fundamentals(lake, {"BND": _general("Lake Name For BND"), "AAPL": _general("Apple Inc.")})
    funds = {"BND": FundMeta("Vanguard Total Bond Market ETF", "mutual_fund")}
    code, lines = _sync(lake, store, funds=funds)
    assert code == 0, lines
    bnd = _manifest(store)["BND"]
    assert (bnd["name"], bnd["kind"]) == ("Vanguard Total Bond Market ETF", "mutual_fund")
    assert lake_mod.load_lake(store).symbols["BND"].kind == "mutual_fund"
    aapl = _manifest(store)["AAPL"]
    assert (aapl["name"], aapl["kind"]) == ("Apple Inc.", "stock")


def test_a_symbol_with_a_note_is_never_taken(lake, store):
    """A fund whose data ended (a note in ``tiers.json``, as FIENX) is not taken even when the
    lake vouches it: its entry and record stay as they are."""
    noted = Tiers(**{**TIERS.__dict__, "notes": {"MSFT": "converted to an ETF"}})
    store.put("prices/MSFT.parquet", b"the old record")
    before = _manifest(store)["MSFT"]
    lines: list[str] = []
    path = lake.parent / "withheld.json"
    path.write_text("{}")
    code = sync_lake.sync(
        lake=lake, store=store, now=NOW, tiers=noted, withheld_file=path, emit=lines.append
    )
    assert code == 0, lines
    after = _manifest(store)["MSFT"]
    assert {k: after[k] for k in before} == before
    assert store.get("prices/MSFT.parquet") == b"the old record"
    assert "MSFT" not in lake_mod.load_lake(store).symbols
    assert "skipped 1: data ended" in lines


# -- archive before replace (P2.3) ---------------------------------------------------------------

OLD_DAYS = ["2025-06-02", "2026-01-02", "2026-01-05", "2026-01-06", "2026-10-12", "2026-10-13"]


def _old_bytes(days: list[str] = OLD_DAYS, scale: float = 1.0) -> bytes:
    """A small Tiingo-era record (six rows) in the canonical format."""
    tr = np.linspace(1.0, 1.5, len(days)) * scale
    return store_mod.record_to_bytes(
        pd.DataFrame(
            {
                "date": pd.to_datetime(days),
                "close": tr * 50.0,
                "tr_index": tr,
                "div_cash": 0.0,
                "split_factor": 1.0,
            }
        )
    )


def _lake_record_bytes(lake: Path, symbol: str, through: date) -> bytes:
    frame = lake_mod.read_eod(lake / "eod_history" / f"{symbol}.parquet")
    return store_mod.record_to_bytes(lake_mod.eod_to_record(frame, through))


def _rows(store) -> dict[str, dict]:
    return store_mod.get_json(store, "meta/migration.json")["rows"]


def test_a_stored_record_the_lake_vouches_is_archived_then_moved_whole(lake, store):
    """AAPL (``seed+tiingo``), BND (``seed``) and PART (price-only newest row) have stored
    records the lake did not write: each is archived byte for byte, then replaced whole."""
    old = {"AAPL": _old_bytes(), "BND": _old_bytes(scale=2.0), "PART": _old_bytes(scale=3.0)}
    for symbol, data in old.items():
        store.put(f"prices/{symbol}.parquet", data)
    store_mod.put_json(
        store,
        manifest_mod.MANIFEST_KEY,
        {"symbols": {**_manifest(store), "PART": {**_seed_entry("PART", 3, "stock")}}},
    )
    code, lines = _sync(lake, store)
    assert code == 0, lines
    entries, rows = _manifest(store), _rows(store)
    for symbol, source in (("AAPL", "seed+tiingo"), ("BND", "seed"), ("PART", "seed")):
        through = date(2026, 10, 12) if symbol == "PART" else LATEST
        assert store.get(f"prices/{symbol}.parquet") == _lake_record_bytes(lake, symbol, through)
        assert entries[symbol]["source"] == "lake" and entries[symbol]["status"] == "ok"
        key = f"archive/prices/{symbol}.{source}.parquet"
        assert store.get(key) == old[symbol]
        row = rows[symbol]
        assert (row["state"], row["old_source"], row["archive_key"]) == ("moved", source, key)
        assert row["moved_at"] == NOW.isoformat()
    part = store_mod.get_record(store, "PART")
    assert np.isnan(part["tr_index"].iloc[-1]) and part["date"].iloc[-1] == pd.Timestamp(LATEST)
    assert entries["BND"]["name"] == "Vanguard Total Bond Market ETF"
    assert "MSFT" not in rows  # no stored record: written, nothing to archive
    moves = [line for line in lines if line.startswith("moves ")]
    assert moves == [
        "moves 3: stored records the lake did not write, archived before the lake's replace "
        "them: AAPL, BND, PART",
        "moves by old source: {'seed': 2, 'seed+tiingo': 1}",
    ]


def test_the_report_shows_a_first_date_that_moved(lake, store):
    store.put("prices/BND.parquet", _old_bytes())
    assert _sync(lake, store)[0] == 0
    row = _rows(store)["BND"]
    assert (row["old_first_date"], row["new_first_date"]) == ("2025-06-02", "2026-01-02")
    assert (row["overlap_start"], row["overlap_end"]) == ("2026-01-02", "2026-10-13")
    assert row["growth_old"] == pytest.approx(1.5 / 1.1)
    lake_tr = store_mod.get_record(store, "BND").set_index("date")["tr_index"]
    assert row["growth_new"] == pytest.approx(lake_tr.iloc[-1] / lake_tr.iloc[0])
    assert row["largest_year_difference"]["year"] == 2026


class ArchiveUnwritable(LocalStore):
    def put(self, key, data):
        if key.startswith("archive/"):
            raise OSError("R2 kept answering 500")
        super().put(key, data)


class ArchiveGarbled(LocalStore):
    def get(self, key):
        data = super().get(key)
        return data + b"!" if key.startswith("archive/") else data


@pytest.mark.parametrize("kind", [ArchiveUnwritable, ArchiveGarbled])
def test_an_archive_that_fails_leaves_record_and_label(lake, store, kind):
    """``test_an_archive_that_cannot_be_written_leaves_record_and_label`` and
    ``test_an_archive_that_reads_back_different_leaves_record_and_label`` of the plan."""
    store.put("prices/BND.parquet", _old_bytes())
    before = _manifest(store)["BND"]
    broken = kind(store.root)
    code, lines = _sync(lake, broken)
    assert code == 1
    alerts = [line for line in lines if line.startswith("ALERT sync_lake: 1 old record(s)")]
    assert len(alerts) == 1 and "BND" in alerts[0]
    assert store.get("prices/BND.parquet") == _old_bytes()
    after = _manifest(store)["BND"]
    assert {k: after[k] for k in before} == before
    assert "BND" not in lake_mod.load_lake(store).symbols
    assert _manifest(store)["AAPL"]["source"] == "lake"  # the other funds still sync
    assert lake_mod.load_lake(store).generated_at is None  # not recorded as synced


class RewritesAfterArchive(LocalStore):
    """The Tiingo walk rewrites BND's record right after the sync archived it."""

    rewrites = 1

    def put(self, key, data):
        super().put(key, data)
        if key.startswith("archive/prices/BND.") and self.rewrites:
            self.rewrites -= 1
            super().put("prices/BND.parquet", _old_bytes(scale=4.0))


def test_a_record_that_changes_during_the_move_is_not_replaced(lake, store):
    store.put("prices/BND.parquet", _old_bytes())
    racing = RewritesAfterArchive(store.root)
    code, lines = _sync(lake, racing)
    assert code == 1
    assert any(line.startswith("ALERT sync_lake: 1 record(s) changed during") for line in lines)
    assert store.get("prices/BND.parquet") == _old_bytes(scale=4.0)
    assert _manifest(store)["BND"]["source"] == "seed"
    assert "BND" not in lake_mod.load_lake(store).symbols
    assert _rows(store)["BND"]["state"] == "archived"

    code, lines = _sync(lake, racing)
    assert code == 0, lines
    digest = hashlib.sha256(_old_bytes(scale=4.0)).hexdigest()[:12]
    assert store.get("archive/prices/BND.seed.parquet") == _old_bytes()
    assert store.get(f"archive/prices/BND.seed.{digest}.parquet") == _old_bytes(scale=4.0)
    assert store.get("prices/BND.parquet") == _lake_record_bytes(lake, "BND", LATEST)
    assert _manifest(store)["BND"]["source"] == "lake"
    row = _rows(store)["BND"]
    assert (row["state"], row["archive_key"]) == (
        "moved",
        f"archive/prices/BND.seed.{digest}.parquet",
    )


def test_an_archive_key_is_never_overwritten(lake, store):
    store.put("archive/prices/BND.seed.parquet", b"an earlier archive")
    store.put("prices/BND.parquet", _old_bytes())
    assert _sync(lake, store)[0] == 0
    assert store.get("archive/prices/BND.seed.parquet") == b"an earlier archive"
    assert store.get(_rows(store)["BND"]["archive_key"]) == _old_bytes()


def test_a_fund_the_lake_does_not_vouch_keeps_bytes_and_label(lake, store):
    """OLD (vouched in March, behind) and MSFT with a note (as FIENX) are not touched."""
    noted = Tiers(**{**TIERS.__dict__, "notes": {"MSFT": "converted to an ETF"}})
    for symbol in ("OLD", "MSFT"):
        store.put(f"prices/{symbol}.parquet", _old_bytes())
    before = _manifest(store)
    path = lake.parent / "withheld.json"
    path.write_text("{}")
    lines: list[str] = []
    code = sync_lake.sync(
        lake=lake, store=store, now=NOW, tiers=noted, withheld_file=path, emit=lines.append
    )
    assert code == 0, lines
    after = _manifest(store)
    for symbol in ("OLD", "MSFT"):
        assert store.get(f"prices/{symbol}.parquet") == _old_bytes()
        assert {k: after[symbol][k] for k in before[symbol]} == before[symbol]
        assert not any(key.startswith(f"archive/prices/{symbol}.") for key in store.list())
    assert not store.exists("meta/migration.json")  # no report row


def test_after_any_run_the_store_holds_every_key_it_held_before(lake, store):
    store.put("prices/BND.parquet", _old_bytes())
    store.put("prices/AAPL.parquet", _old_bytes(scale=2.0))
    racing = RewritesAfterArchive(store.root)
    runs = [
        (racing, NOW),
        (racing, NOW),
        (ArchiveUnwritable(store.root), datetime(2026, 10, 15, 14, 30, tzinfo=UTC)),
        (store, datetime(2026, 10, 15, 14, 30, tzinfo=UTC)),
    ]
    for target, now in runs:
        held = set(store.list())
        _sync(lake, target, now=now)
        assert held <= set(store.list())


def test_the_dry_run_counts_the_moves_and_writes_nothing(lake, store):
    store.put("prices/BND.parquet", _old_bytes())
    recording = Recording(store)
    code, lines = _sync(lake, recording, dry_run=True)
    assert code == 0 and recording.puts == []
    assert (
        "moves 1: stored records the lake did not write, archived before the lake's replace "
        "them: BND"
    ) in lines


def test_a_migration_report_that_is_not_allowed_stops_the_sync_before_any_write(lake, store):
    store_mod.put_json(store, "meta/migration.json", {"rows": {"BND": {"state": "half"}}})
    recording = Recording(store)
    code, lines = _sync(lake, recording)
    assert code == 1 and recording.puts == []
    assert any(line.startswith("ALERT sync_lake: meta/migration.json is refused") for line in lines)


# -- the report lists every requested ticker (P2.4) ----------------------------------------------


def test_the_report_lists_every_requested_ticker_with_its_outcome(lake, store):
    asked = Tiers(
        **{
            **TIERS.__dict__,
            "tier3": (*TIERS.tier3, "ZZZQ"),
            "requested": ("AAPL", "PART", "ZZZQ"),
        }
    )
    vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
    del vouched["PART"]
    _write_lake(lake, vouched)
    path = lake.parent / "withheld.json"
    path.write_text("{}")
    expected = [
        "requested AAPL: on the menu",
        "requested PART: not yet: not vouched by the lake",
        "requested ZZZQ: not yet: not in the lake",
        "served with an old source: 0",
    ]
    for dry_run in (True, False):
        recording = Recording(store)
        lines: list[str] = []
        code = sync_lake.sync(
            lake=lake,
            store=recording,
            now=NOW,
            tiers=asked,
            withheld_file=path,
            dry_run=dry_run,
            emit=lines.append,
        )
        assert code == 0, lines
        for line in expected:
            assert line in lines, (line, lines)
        assert (recording.puts == []) is dry_run


# -- the label prices_from_yfinance (P2.5) -------------------------------------------------------

YAHOO = "y" + "finance"  # QSE's price_source value


def _state_row(price_source: str | None = None) -> dict:
    row: dict = {"last_capture": "2026-10-13", "frozen": False, "blocked": None}
    if price_source is not None:
        row["price_source"] = price_source
    return row


def test_a_fund_priced_from_the_yahoo_library_carries_the_label(lake, store):
    vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
    _write_lake(lake, vouched, state={"PART": _state_row(YAHOO), "AAPL": _state_row()})
    code, lines = _sync(lake, store)
    assert code == 0, lines
    entries = _manifest(store)
    assert entries["PART"]["prices_from_yfinance"] is True
    assert lake_mod.load_lake(store).symbols["PART"].prices_from_yfinance is True
    for symbol in ("AAPL", "MSFT", "BND"):
        assert manifest_mod.load_manifest(store).symbols[symbol].prices_from_yfinance is False
    # The label follows the state file when the lake's price files are unchanged.
    _write_lake(lake, vouched, generated="2026-10-15T13:52:00+00:00", state={})
    code, lines = _sync(lake, store, now=datetime(2026, 10, 15, 14, 30, tzinfo=UTC))
    assert code == 0, lines
    assert manifest_mod.load_manifest(store).symbols["PART"].prices_from_yfinance is False


@pytest.mark.parametrize(
    "text",
    [
        "{not json",
        None,  # the file is missing
        json.dumps({"generated_at": GENERATED, "symbols": {"PART": _state_row("eodhd")}}),
        json.dumps({"generated_at": GENERATED, "symbols": {"PART": "x"}}),
        json.dumps({"generated_at": GENERATED}),
        json.dumps({"generated_at": "2026-10-13T13:50:00+00:00", "symbols": {}}),
    ],
)
def test_an_unreadable_state_file_uploads_nothing(lake, store, tmp_path, monkeypatch, text):
    state = lake / "_corporate_actions_state.json"
    if text is None:
        state.unlink()
    else:
        state.write_text(text)
    monkeypatch.setenv("PS_STORE", "local")
    monkeypatch.setenv("PS_LOCAL_STORE_DIR", str(store.root))
    before = _snapshot(store.root)
    args = ["--lake", str(lake), "--lock", str(tmp_path / "sync.lock"), "--force"]
    assert sync_lake.main(args, now=NOW) == 1
    assert _snapshot(store.root) == before


# -- two sync windows (P2.6) ---------------------------------------------------------------------


def _pdt(day: int, hour: int, minute: int) -> datetime:
    """2026-10-{day} at hour:minute on the laptop's clock (America/Los_Angeles, PDT)."""
    return datetime(2026, 10, day, hour, minute, tzinfo=ZoneInfo("America/Los_Angeles"))


def _poll(lake: Path, store, now: datetime, generated: datetime) -> tuple[int, list[str]]:
    vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
    _write_lake(lake, vouched, generated=generated.isoformat())
    return _sync(lake, store, now=now)


def test_each_window_takes_only_a_run_written_after_its_start(lake, store):
    recording = Recording(store)
    code, lines = _poll(lake, recording, _pdt(14, 18, 10), _pdt(14, 17, 59))
    assert code == 0 and recording.puts == [] and lines[0].startswith("waiting")
    code, lines = _poll(lake, recording, _pdt(14, 18, 10), _pdt(14, 18, 7))
    assert code == 0 and "prices/AAPL.parquet" in recording.puts, lines
    code, lines = _poll(lake, store, _pdt(15, 7, 30), _pdt(15, 6, 50))
    assert code == 0 and lake_mod.load_lake(store).generated_at == _pdt(15, 6, 50).isoformat()


def test_each_windows_last_poll_is_an_alert(lake, store):
    recording = Recording(store)
    code, lines = _poll(lake, recording, _pdt(14, 21, 50), _pdt(14, 6, 50))
    assert code == 1 and recording.puts == [] and lines[0].startswith("ALERT sync_lake")
    assert "18:00" in lines[0] and "21:50" in lines[0]
    code, lines = _poll(lake, recording, _pdt(15, 9, 50), _pdt(14, 18, 7))
    assert code == 1 and recording.puts == [] and lines[0].startswith("ALERT sync_lake")
    assert "06:45" in lines[0] and "09:50" in lines[0]


def test_windows_come_from_the_setting():
    window = sync_lake.Window
    assert sync_lake.windows_from_env({"PS_SYNC_WINDOWS": "05:00-06:00"}) == (
        window(time(5, 0), time(6, 0)),
    )
    assert sync_lake.windows_from_env({}) == (
        window(time(6, 45), time(9, 50)),
        window(time(18, 0), time(21, 50)),
    )
    for bad in ("", "5:00-6:00", "06:00-05:00", "06:00-09:00,08:00-10:00", "06:00-25:00", "x"):
        with pytest.raises(ValueError):
            sync_lake.windows_from_env({"PS_SYNC_WINDOWS": bad})


def test_main_refuses_a_malformed_window_setting(tmp_path, monkeypatch, lake):
    monkeypatch.setenv("PS_STORE", "local")
    monkeypatch.setenv("PS_LOCAL_STORE_DIR", str(tmp_path / "store"))
    monkeypatch.setenv("PS_SYNC_WINDOWS", "18:00-17:00")
    args = ["--lake", str(lake), "--lock", str(tmp_path / "sync.lock")]
    assert sync_lake.main(args, now=NOW) == 1
    assert not (tmp_path / "store").exists()


# -- TSP on the laptop (P2.7) --------------------------------------------------------------------


def _tsp_poll(lake: Path, store, now: datetime, generated: datetime, provider) -> tuple[int, list]:
    vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
    _write_lake(lake, vouched, generated=generated.isoformat())
    path = lake.parent / "withheld.json"
    if not path.exists():
        path.write_text("{}")
    lines: list[str] = []
    code = sync_lake.poll(
        lake=lake,
        store=store,
        now=now,
        tsp=provider,
        sleep=lambda _: None,
        tiers=TIERS,
        withheld_file=path,
        emit=lines.append,
    )
    return code, lines


def test_tsp_is_fetched_after_the_lake_sync_and_stored(lake, store):
    provider = FakeTsp(days=["2026-10-12", "2026-10-13", "2026-10-14"])
    code, lines = _tsp_poll(lake, store, _pdt(14, 18, 10), _pdt(14, 18, 7), provider)
    assert code == 0, lines
    assert len(provider.calls) == 1
    entries = _manifest(store)
    assert entries["AAPL"]["source"] == "lake"  # the lake run was synced first
    for symbol in TSP_FUNDS:
        record = store_mod.get_record(store, symbol)
        assert record["date"].iloc[-1] == pd.Timestamp("2026-10-14")
        assert (entries[symbol]["source"], entries[symbol]["status"]) == ("tsp", "ok")
    # The next poll: the run is already synced and TSP is current, so nothing is asked.
    code, lines = _tsp_poll(lake, store, _pdt(14, 18, 20), _pdt(14, 18, 7), provider)
    assert code == 0 and len(provider.calls) == 1, lines


def test_tsp_is_not_fetched_while_the_lake_run_is_missing(lake, store):
    provider = FakeTsp(days=["2026-10-13", "2026-10-14"])
    recording = Recording(store)
    code, lines = _tsp_poll(lake, recording, _pdt(14, 18, 10), _pdt(14, 17, 59), provider)
    assert code == 0 and lines[0].startswith("waiting")
    assert provider.calls == [] and recording.puts == []


def test_the_dry_run_asks_tsp_nothing(lake, store):
    provider = FakeTsp(days=["2026-10-13", "2026-10-14"])
    recording = Recording(store)
    path = lake.parent / "withheld.json"
    path.write_text("{}")
    code = sync_lake.poll(
        lake=lake,
        store=recording,
        now=NOW,
        tsp=provider,
        dry_run=True,
        tiers=TIERS,
        withheld_file=path,
        emit=lambda _: None,
    )
    assert code == 0 and provider.calls == [] and recording.puts == []


# -- alerts from the sync (P2.8) -----------------------------------------------------------------

HC_URL = "https://hc.example/ping/5b7c-sync-check"


class Pings:
    """A ``post`` that records each request and answers 200, or raises ``fail``."""

    def __init__(self, fail: Exception | None = None):
        self.calls: list[tuple[str, object]] = []
        self.fail = fail

    def __call__(self, url, data=None, timeout=None):
        self.calls.append((url, data))
        if self.fail is not None:
            raise self.fail
        return type("Answer", (), {"status_code": 200})()


def _alert_poll(lake, store, now, generated, pings, provider=None, emit=None, tiers=TIERS) -> int:
    vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
    _write_lake(lake, vouched, generated=generated.isoformat())
    path = lake.parent / "withheld.json"
    if not path.exists():
        path.write_text("{}")
    return sync_lake.poll(
        lake=lake,
        store=store,
        now=now,
        tsp=provider or FakeTsp(days=["2026-10-13", "2026-10-14", "2026-10-15"]),
        sleep=lambda _: None,
        tiers=tiers,
        withheld_file=path,
        env={"PS_SYNC_HC_URL": HC_URL},
        post=pings,
        emit=emit or (lambda _: None),
    )


def test_a_run_missing_at_the_last_poll_is_a_failure_and_a_synced_run_a_success(lake, store):
    pings = Pings()
    assert _alert_poll(lake, store, _pdt(14, 21, 50), _pdt(14, 6, 50), pings) == 1
    assert [url for url, _ in pings.calls] == [f"{HC_URL}/fail"]
    assert b"not complete by 21:50" in cast(bytes, pings.calls[0][1])
    pings = Pings()
    assert _alert_poll(lake, store, _pdt(15, 7, 30), _pdt(15, 6, 50), pings) == 0
    assert [url for url, _ in pings.calls] == [HC_URL]
    # A poll that waits sends nothing.
    pings = Pings()
    assert _alert_poll(lake, store, _pdt(15, 18, 10), _pdt(15, 6, 50), pings) == 0
    assert pings.calls == []


def test_a_fund_five_sessions_late_fails_and_is_named(lake, store):
    tsp = FakeTsp(days=["2026-10-16", "2026-10-19", "2026-10-20"])
    assert _sync(lake, store)[0] == 0  # BND is the lake's through 2026-10-13
    pings = Pings()
    # Tuesday 2026-10-20: the generation date is 2026-10-19, four sessions after 2026-10-13.
    assert _alert_poll(lake, store, _pdt(20, 7, 30), _pdt(20, 6, 50), pings, tsp) == 0
    assert [url for url, _ in pings.calls] == [HC_URL]
    pings = Pings()
    # Wednesday 2026-10-21: five sessions late.
    assert _alert_poll(lake, store, _pdt(21, 7, 30), _pdt(21, 6, 50), pings, tsp) == 0
    assert [url for url, _ in pings.calls] == [f"{HC_URL}/fail"]
    message = pings.calls[0][1]
    assert isinstance(message, bytes) and b"5 or more sessions late" in message
    assert b"BND" in message and b"AAPL" not in message  # tier 3 is not watched


def test_a_late_fund_with_a_note_is_not_named(lake, store):
    """A fund whose data ended (a note in ``tiers.json``, as VFSVX) is not watched; the
    other late fund still is."""
    tsp = FakeTsp(days=["2026-10-16", "2026-10-19", "2026-10-20"])
    assert _sync(lake, store)[0] == 0  # BND and VTI are the lake's through 2026-10-13
    noted = Tiers(**{**TIERS.__dict__, "notes": {"BND": "no longer priced"}})
    pings = Pings()
    # Five sessions late, as in the test above.
    now, generated = _pdt(21, 7, 30), _pdt(21, 6, 50)
    assert _alert_poll(lake, store, now, generated, pings, tsp, tiers=noted) == 0
    assert [url for url, _ in pings.calls] == [f"{HC_URL}/fail"]
    message = cast(bytes, pings.calls[0][1])
    assert b"5 or more sessions late" in message and b"VTI" in message
    assert b"BND" not in message


def test_a_tsp_file_missing_at_the_windows_last_poll_is_a_failure(lake, store):
    pings = Pings()
    failing = FakeTsp(failures=99)
    assert _alert_poll(lake, store, _pdt(14, 18, 10), _pdt(14, 18, 7), pings, failing) == 0
    assert [url for url, _ in pings.calls] == [HC_URL]  # not the last poll yet
    pings = Pings()
    assert _alert_poll(lake, store, _pdt(14, 21, 50), _pdt(14, 18, 7), pings, failing) == 1
    assert [url for url, _ in pings.calls] == [f"{HC_URL}/fail"]
    assert b"tsp.gov" in cast(bytes, pings.calls[0][1])


def test_the_alert_address_never_reaches_the_log(lake, store, caplog):
    lines: list[str] = []
    pings = Pings(fail=ConnectionError(f"Max retries exceeded with url: {HC_URL}"))
    with caplog.at_level(logging.DEBUG):
        _alert_poll(lake, store, _pdt(14, 21, 50), _pdt(14, 6, 50), pings, emit=lines.append)
        _alert_poll(lake, store, _pdt(15, 7, 30), _pdt(15, 6, 50), Pings(), emit=lines.append)
    assert len(pings.calls) == 1
    assert "5b7c-sync-check" not in caplog.text and "5b7c-sync-check" not in "\n".join(lines)


def test_a_crashed_sync_sends_a_failure(tmp_path, monkeypatch):
    monkeypatch.setenv("PS_STORE", "local")
    monkeypatch.setenv("PS_LOCAL_STORE_DIR", str(tmp_path / "store"))
    monkeypatch.setenv("PS_SYNC_HC_URL", HC_URL)
    pings = Pings()
    args = ["--lake", str(tmp_path / "missing"), "--lock", str(tmp_path / "sync.lock")]
    assert sync_lake.main(args, now=NOW, post=pings) == 1
    assert [url for url, _ in pings.calls] == [f"{HC_URL}/fail"]


# -- review round 1 -------------------------------------------------------------------------------


def _next_run_changing(lake: Path, symbol: str) -> datetime:
    """A next lake run (2026-10-15) in which only ``symbol``'s price file changed."""
    vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
    _write_lake(lake, vouched, generated="2026-10-15T13:52:00+00:00")
    frame = pd.read_parquet(lake / "eod_history" / f"{symbol}.parquet")
    frame.loc[frame.index[-1], "volume"] = 2000
    frame.to_parquet(lake / "eod_history" / f"{symbol}.parquet", index=False)
    return datetime(2026, 10, 15, 14, 30, tzinfo=UTC)


def test_a_lake_record_another_writer_replaced_is_archived_before_the_next_rewrite(lake, store):
    assert _sync(lake, store)[0] == 0
    store.put("prices/AAPL.parquet", b"another writer's record")
    now = _next_run_changing(lake, "AAPL")
    code, lines = _sync(lake, store, now=now)
    assert code == 0, lines
    assert store.get("archive/prices/AAPL.lake.parquet") == b"another writer's record"
    assert store.get("prices/AAPL.parquet") == _lake_record_bytes(lake, "AAPL", LATEST)
    assert _rows(store)["AAPL"]["old_source"] == "lake"


def test_the_lakes_own_record_is_replaced_without_an_archive(lake, store):
    assert _sync(lake, store)[0] == 0
    now = _next_run_changing(lake, "AAPL")
    assert _sync(lake, store, now=now)[0] == 0
    assert not any(key.startswith("archive/") for key in store.list())
    assert store.get("prices/AAPL.parquet") == _lake_record_bytes(lake, "AAPL", LATEST)


def test_the_lakes_own_record_changed_during_the_rewrite_is_not_replaced(lake, store):
    assert _sync(lake, store)[0] == 0

    class Racing(LocalStore):
        raced = False

        def get_tagged(self, key):
            found = super().get_tagged(key)
            if key == "prices/AAPL.parquet" and not self.raced:
                self.raced = True
                self.put(key, b"written meanwhile")
            return found

    now = _next_run_changing(lake, "AAPL")
    code, lines = _sync(lake, Racing(store.root), now=now)
    assert code == 1
    assert any(line.startswith("ALERT sync_lake: 1 record(s) changed during") for line in lines)
    assert store.get("prices/AAPL.parquet") == b"written meanwhile"


def test_a_refused_move_keeps_a_catalog_entry_another_writer_updated(lake, store):
    """The other writer stores BND's record and a newer entry for it after the archive; the
    sync's refused move leaves that entry, not the one it read at the start."""

    class WriterAfterArchive(LocalStore):
        rewrites = 1

        def put(self, key, data):
            super().put(key, data)
            if key.startswith("archive/prices/BND.") and self.rewrites:
                self.rewrites -= 1
                super().put("prices/BND.parquet", _old_bytes(scale=4.0))
                entries = _manifest(self)
                entries["BND"] = {**entries["BND"], "last_date": "2026-10-13"}
                store_mod.put_json(self, manifest_mod.MANIFEST_KEY, {"symbols": entries})

    store.put("prices/BND.parquet", _old_bytes())
    code, _ = _sync(lake, WriterAfterArchive(store.root))
    assert code == 1
    assert _manifest(store)["BND"]["last_date"] == "2026-10-13"


def test_a_symbol_with_no_catalog_entry_is_claimed_before_its_record_is_stored(lake, store):
    seen: list[lake_mod.LakeEntry | None] = []

    class Failing(Recording):
        def put(self, key, data):
            if key == "prices/PART.parquet":
                seen.append(lake_mod.load_lake(self.inner).symbols.get("PART"))
                raise OSError("R2 kept answering 500")
            super().put(key, data)

    assert "PART" not in _manifest(store)
    code, _ = _sync(lake, Failing(store))
    assert code == 1
    assert len(seen) == 1 and seen[0] is not None and seen[0].source == "lake"
    claim = lake_mod.load_lake(store).symbols["PART"]
    assert claim.last_date is None and claim.digest == ""
    assert _manifest(store)["PART"]["status"] == "unavailable"
    assert "PART" not in _listed(store)
    # The next poll stores it.
    code, lines = _sync(lake, store)
    assert code == 0, lines
    assert _manifest(store)["PART"]["status"] == "ok"


def test_a_lake_run_stamped_in_the_future_is_refused(lake, store):
    recording = Recording(store)
    code, lines = _poll(lake, recording, _pdt(14, 18, 10), _pdt(14, 19, 30))
    assert code == 1 and recording.puts == []
    assert lines[0].startswith("ALERT sync_lake") and "future" in lines[0]


def test_a_tsp_file_that_is_still_behind_at_the_last_poll_is_a_failure(lake, store):
    pings = Pings()
    stale = FakeTsp(days=["2026-10-12", "2026-10-13"])  # tsp.gov has not posted 2026-10-14
    assert _alert_poll(lake, store, _pdt(14, 21, 50), _pdt(14, 18, 7), pings, stale) == 1
    assert [url for url, _ in pings.calls] == [f"{HC_URL}/fail"]
    assert b"TSP" in cast(bytes, pings.calls[0][1])


ROW_KEYS_STATE = {
    "last_capture": "2026-10-13",
    "frozen": False,
    "blocked": None,
    "expects_dividends": True,
    "conflict": None,
    "conflict_attempts": 0,
    "retry_after": None,
    "conflict_origin": None,
    "needs_repair": None,
    "gaps_accepted_through": None,
    "schwab_lower_logged": None,
    "last_reconcile": None,
    "last_reconcile_failed": None,
    "provisional_hold_logged": None,
    "retired_after": None,
}


@pytest.mark.parametrize(
    "doc",
    [
        {"generated_at": GENERATED, "symbols": {"PART": {"price_souce": "x"}}},
        {"generated_at": GENERATED, "symbols": {}, "extra": 1},
        {"generated_at": GENERATED, "symbols": {"PART": {}, "part": {}}},
        {"generated_at": GENERATED, "symbols": {"PA RT": {}}},
    ],
)
def test_a_state_file_with_an_unknown_key_or_symbol_is_refused(lake, store, doc):
    (lake / "_corporate_actions_state.json").write_text(json.dumps(doc))
    with pytest.raises(sync_lake.LakeUnreadable):
        sync_lake.read_lake_run(lake)


def test_a_state_file_with_every_key_qse_writes_is_read(lake):
    row = {
        **ROW_KEYS_STATE,
        "price_source": YAHOO,
        "history_unverified": "why",
        "historical_splits_source": YAHOO,
        "uncounted_actions": [],
    }
    (lake / "_corporate_actions_state.json").write_text(
        json.dumps({"generated_at": GENERATED, "symbols": {"PART": row, "AAPL": ROW_KEYS_STATE}})
    )
    assert sync_lake.read_lake_run(lake).yfinance_priced == frozenset({"PART"})


def test_a_state_file_that_repeats_a_symbol_is_refused(lake):
    row = json.dumps(_state_row(YAHOO))
    text = f'{{"generated_at": "{GENERATED}", "symbols": {{"PART": {row}, "PART": {{}}}}}}'
    (lake / "_corporate_actions_state.json").write_text(text)
    with pytest.raises(sync_lake.LakeUnreadable, match="twice"):
        sync_lake.read_lake_run(lake)


def test_a_refused_move_keeps_an_entry_another_writer_renamed(lake, store):
    """The other writer applied the claim and then renamed the entry; the restore leaves it."""

    class RenamesAfterClaim(LocalStore):
        rewrites = 1

        def put(self, key, data):
            super().put(key, data)
            if key == lake_mod.LAKE_KEY and self.rewrites:
                overlay = json.loads(data)
                if "BND" in overlay["symbols"] and overlay["symbols"]["BND"]["digest"] == "":
                    self.rewrites -= 1
                    claim = lake_mod.catalog_entry(
                        lake_mod.LakeEntry.model_validate(overlay["symbols"]["BND"])
                    ).model_dump(mode="json")
                    entries = _manifest(self)
                    entries["BND"] = {**claim, "name": "Renamed By The Other Writer"}
                    store_mod.put_json(self, manifest_mod.MANIFEST_KEY, {"symbols": entries})
                    super().put("prices/BND.parquet", _old_bytes(scale=4.0))

    store.put("prices/BND.parquet", _old_bytes())
    code, _ = _sync(lake, RenamesAfterClaim(store.root))
    assert code == 1
    assert _manifest(store)["BND"]["name"] == "Renamed By The Other Writer"


@pytest.mark.parametrize(
    "row",
    [
        {"frozen": "perhaps"},
        {"uncounted_actions": 42},
        {"uncounted_actions": ["x"]},
        {"last_capture": "yesterday"},
        {"conflict_attempts": -1},
        {"conflict_attempts": True},
        {"expects_dividends": "yes"},
        {"blocked": 3},
    ],
)
def test_a_state_row_value_qse_does_not_write_is_refused(lake, row):
    doc = {"generated_at": GENERATED, "symbols": {"PART": {**ROW_KEYS_STATE, **row}}}
    (lake / "_corporate_actions_state.json").write_text(json.dumps(doc))
    with pytest.raises(sync_lake.LakeUnreadable, match="PART"):
        sync_lake.read_lake_run(lake)


def test_a_move_whose_report_could_not_be_finished_is_finished_by_the_next_poll(lake, store):
    class ReportFailsOnce(LocalStore):
        fails = 1
        archived = False

        def put_if(self, key, data, tag):
            if key == "meta/migration.json" and self.archived and self.fails:
                self.fails -= 1
                raise OSError("R2 kept answering 500")
            if key == "meta/migration.json":
                self.archived = True
            return super().put_if(key, data, tag)

    store.put("prices/BND.parquet", _old_bytes())
    with pytest.raises(OSError):
        _sync(lake, ReportFailsOnce(store.root))
    assert _rows(store)["BND"]["state"] == "archived"
    code, lines = _sync(lake, store)
    assert code == 0, lines
    row = _rows(store)["BND"]
    assert (row["state"], row["archive_key"]) == ("moved", "archive/prices/BND.seed.parquet")
    assert store.list("archive/") == ["archive/prices/BND.seed.parquet"]  # archived once
    assert _manifest(store)["BND"]["source"] == "lake"


# -- the lake wins; nothing is released to seed (P2.2) ---------------------------------------------


def test_the_lake_takes_a_tier_2_fund_a_provider_kept(lake, store):
    entries = _manifest(store)
    entries["BND"] = {
        **entries["BND"],
        "source": "tiingo",
        "last_date": "2026-10-13",
        "adjusted_through": "2026-10-13",
        "status": "ok",
        "reason": None,
    }
    store_mod.put_json(store, manifest_mod.MANIFEST_KEY, {"symbols": entries})
    code, lines = _sync(lake, store)
    assert code == 0, lines
    bnd = _manifest(store)["BND"]
    assert (bnd["source"], bnd["status"]) == ("lake", "ok")
    assert _manifest(store)["VTI"]["source"] == "lake"  # tier 1, kept by the provider before
    assert not any("kept current by the provider" in line for line in lines)


def test_a_tiingo_fund_the_lake_vouches_is_moved_whole(lake, store):
    entries = _manifest(store)
    entries["BND"] = {**entries["BND"], "source": "tiingo", "status": "ok", "reason": None}
    store_mod.put_json(store, manifest_mod.MANIFEST_KEY, {"symbols": entries})
    store.put("prices/BND.parquet", _old_bytes())
    code, lines = _sync(lake, store)
    assert code == 0, lines
    assert store.get("prices/BND.parquet") == _lake_record_bytes(lake, "BND", LATEST)
    assert store.get("archive/prices/BND.tiingo.parquet") == _old_bytes()
    bnd = _manifest(store)["BND"]
    assert (bnd["source"], bnd["name"]) == ("lake", "Vanguard Total Bond Market ETF")
    row = _rows(store)["BND"]
    assert (row["state"], row["old_source"]) == ("moved", "tiingo")


def _seeds(store) -> set[str]:
    return {s for s, e in _manifest(store).items() if e["source"] == "seed"}


def test_a_taken_symbol_that_falls_behind_stays_lake_and_stale_and_comes_back(lake, store):
    assert _sync(lake, store)[0] == 0
    seeds = [_seeds(store)]
    stored = store.get("prices/MSFT.parquet")
    vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
    # Thursday 2026-10-29 (D_G 10-28): the lake no longer vouches MSFT, whose 2026-10-13 is
    # now eleven sessions back, past the served rule.
    unvouched = {s: d for s, d in vouched.items() if s != "MSFT"}
    _write_lake(lake, unvouched, generated="2026-10-29T13:50:00+00:00")
    code, lines = _sync(lake, store, now=datetime(2026, 10, 29, 14, 30, tzinfo=UTC))
    assert code == 0, lines
    seeds.append(_seeds(store))
    msft = _manifest(store)["MSFT"]
    assert (msft["source"], msft["status"]) == ("lake", "stale")
    assert msft["reason"] == "no data since 2026-10-13"
    assert store.get("prices/MSFT.parquet") == stored
    assert "MSFT" in lake_mod.load_lake(store).symbols
    assert "MSFT" not in _listed(store)
    # A later run of the same morning vouches it again, through 2026-10-19.
    sessions = xcals.get_calendar("XNYS").sessions_in_range("2026-01-02", "2026-10-19")
    days = [str(d)[:10] for d in sessions]
    rng = np.random.default_rng(7)
    close = 100.0 * np.cumprod(1.0 + rng.normal(0.0004, 0.01, len(days)))
    pd.DataFrame(
        {
            "date": pd.to_datetime(days),
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "adj_close": close,
            "volume": np.full(len(days), 1000, dtype="int64"),
        }
    ).to_parquet(lake / "eod_history" / "MSFT.parquet", index=False)
    _write_lake(lake, {**unvouched, "MSFT": "2026-10-19"}, generated="2026-10-29T14:40:00+00:00")
    code, lines = _sync(lake, store, now=datetime(2026, 10, 29, 14, 50, tzinfo=UTC))
    assert code == 0, lines
    seeds.append(_seeds(store))
    msft = _manifest(store)["MSFT"]
    assert (msft["source"], msft["status"], msft["last_date"]) == ("lake", "ok", "2026-10-19")
    assert "MSFT" in _listed(store)
    # No run writes seed: the seeds after each run are among those before it.
    for before, after in zip(seeds, seeds[1:], strict=False):
        assert after <= before


def test_no_run_writes_seed(lake, store):
    """Across taking, falling behind, being withheld and released from the list, and coming
    back, no sync turns any entry into a seed."""
    runs = [
        (NOW, None, {}),
        (datetime(2026, 10, 21, 14, 30, tzinfo=UTC), {"MSFT", "AAPL"}, {}),
        (datetime(2026, 10, 21, 14, 40, tzinfo=UTC), {"MSFT", "AAPL"}, {"PART": HELD}),
        (NOW, None, {}),
    ]
    vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
    seeds = _seeds(store)
    for n, (now, dropped, held) in enumerate(runs):
        kept = {s: d for s, d in vouched.items() if not dropped or s not in dropped}
        stamp = now.replace(hour=13, minute=50 + n)
        _write_lake(lake, kept, generated=stamp.isoformat())
        _sync(lake, store, now=now, withheld=held, force=True)
        after = _seeds(store)
        assert after <= seeds, (n, after - seeds)
        seeds = after


def test_a_lake_entry_in_the_catalog_but_not_the_overlay_stays_lake(lake, store):
    """An entry another writer left marked ``lake`` with no overlay entry is kept, not released,
    and the overlay adopts it so the next poll has nothing to redo."""
    entries = _manifest(store)
    entries["OLD"] = {**entries["OLD"], "source": "lake", "status": "stale"}
    store_mod.put_json(store, manifest_mod.MANIFEST_KEY, {"symbols": entries})
    assert _sync(lake, store)[0] == 0
    assert _manifest(store)["OLD"]["source"] == "lake"
    assert "OLD" in lake_mod.load_lake(store).symbols
    recording = Recording(store)
    code, lines = _sync(lake, recording)
    assert code == 0 and recording.puts == [], lines


# -- the one-time archive of the lake's own records (owner's decision 2) ---------------------------


def _next_run_repricing(lake: Path, symbols: tuple[str, ...]) -> datetime:
    """A next lake run (2026-10-15) in which the newest close of each of ``symbols`` moved."""
    vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
    _write_lake(lake, vouched, generated="2026-10-15T13:52:00+00:00")
    for symbol in symbols:
        path = lake / "eod_history" / f"{symbol}.parquet"
        frame = pd.read_parquet(path)
        frame.loc[frame.index[-1], ["close", "adj_close"]] *= 1.001
        frame.to_parquet(path, index=False)
    return datetime(2026, 10, 15, 14, 30, tzinfo=UTC)


def _legacy_overlay(store) -> None:
    """The overlay as the sync wrote it before records carried a fingerprint."""
    overlay = store_mod.get_json(store, lake_mod.LAKE_KEY)
    for entry in overlay["symbols"].values():
        entry.pop("record_sha", None)
    store_mod.put_json(store, lake_mod.LAKE_KEY, overlay)


def test_the_dry_run_counts_the_one_time_archive_of_the_lakes_records(lake, store):
    assert _sync(lake, store)[0] == 0
    _legacy_overlay(store)
    now = _next_run_repricing(lake, ("AAPL", "MSFT", "BND"))
    recording = Recording(store)
    code, lines = _sync(lake, recording, now=now, dry_run=True)
    assert code == 0 and recording.puts == []
    assert "moves by old source: {'lake': 3}" in lines, lines
    code, lines = _sync(lake, store, now=now)
    assert code == 0, lines
    assert sorted(k for k in store.list("archive/")) == [
        f"archive/prices/{s}.lake.parquet" for s in ("AAPL", "BND", "MSFT")
    ]
    # The fingerprint is now known: the next rewrite archives nothing more.
    later = datetime(2026, 10, 16, 14, 30, tzinfo=UTC)
    vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
    _write_lake(lake, vouched, generated="2026-10-16T13:52:00+00:00")
    frame = pd.read_parquet(lake / "eod_history" / "AAPL.parquet")
    frame.loc[frame.index[-1], ["close", "adj_close"]] *= 1.001
    frame.to_parquet(lake / "eod_history" / "AAPL.parquet", index=False)
    assert _sync(lake, store, now=later)[0] == 0
    assert len(store.list("archive/")) == 3


@pytest.mark.parametrize("kind", ["unwritable", "garbled", "changed"])
def test_the_one_time_archive_fails_closed(lake, store, kind):
    assert _sync(lake, store)[0] == 0
    _legacy_overlay(store)
    stored = store.get("prices/AAPL.parquet")
    now = _next_run_repricing(lake, ("AAPL",))
    target = {
        "unwritable": ArchiveUnwritable,
        "garbled": ArchiveGarbled,
    }.get(kind)

    class Changed(LocalStore):
        def put(self, key, data):
            super().put(key, data)
            if key == "archive/prices/AAPL.lake.parquet":
                super().put("prices/AAPL.parquet", b"rewritten meanwhile")

    broken = (target or Changed)(store.root)
    code, lines = _sync(lake, broken, now=now)
    assert code == 1, lines
    expected = b"rewritten meanwhile" if kind == "changed" else stored
    assert store.get("prices/AAPL.parquet") == expected
    aapl = _manifest(store)["AAPL"]
    assert aapl["source"] == "lake" and aapl["last_date"] == "2026-10-13"
    assert "AAPL" in lake_mod.load_lake(store).symbols
    if kind != "unwritable":
        key = "archive/prices/AAPL.lake.parquet"
        assert LocalStore(store.root).get(key) == stored  # the key is never rewritten


def test_the_dry_run_does_not_count_a_record_whose_bytes_would_not_change(lake, store):
    """A lake run that changes no price (only the volume) rewrites nothing that needs keeping:
    the dry run's count is the real run's, not every legacy entry."""
    assert _sync(lake, store)[0] == 0
    _legacy_overlay(store)
    now = _next_run_changing(lake, "AAPL")  # the volume only
    code, lines = _sync(lake, Recording(store), now=now, dry_run=True)
    assert code == 0
    assert any(line.startswith("moves 0:") for line in lines), lines
    assert _sync(lake, store, now=now)[0] == 0
    assert store.list("archive/") == []


def test_a_symbol_taken_off_the_list_while_unvouched_is_kept_unserved_without_the_mark(lake, store):
    assert _sync(lake, store, withheld={"AAPL": HELD})[0] == 0
    vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
    _write_lake(
        lake,
        {s: d for s, d in vouched.items() if s != "AAPL"},
        generated="2026-10-15T13:52:00+00:00",
    )
    now = datetime(2026, 10, 15, 14, 30, tzinfo=UTC)
    code, lines = _sync(lake, store, now=now, withheld={})
    assert code == 0, lines
    aapl = _manifest(store)["AAPL"]
    assert (aapl["source"], aapl["status"]) == ("lake", "unavailable")
    assert aapl["reason"] != HELD_REASON
    assert lake_mod.load_lake(store).symbols["AAPL"].withheld is None
    assert "AAPL" not in _listed(store)
    recording = Recording(store)
    code, lines = _sync(lake, recording, now=now, withheld={})
    assert code == 0 and recording.puts == [] and any("already synced" in x for x in lines)


def test_a_requested_ticker_kept_from_an_earlier_run_reports_its_own_reason(lake, store):
    asked = Tiers(**{**TIERS.__dict__, "requested": ("MSFT",)})
    path = lake.parent / "withheld.json"
    path.write_text("{}")

    def run(now: datetime) -> list[str]:
        lines: list[str] = []
        code = sync_lake.sync(
            lake=lake, store=store, now=now, tiers=asked, withheld_file=path, emit=lines.append
        )
        assert code == 0, lines
        return lines

    run(NOW)
    vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
    # 2026-10-29 (D_G 10-28): MSFT's 2026-10-13 is eleven sessions back, past the served rule.
    _write_lake(
        lake,
        {s: d for s, d in vouched.items() if s != "MSFT"},
        generated="2026-10-29T13:50:00+00:00",
    )
    lines = run(datetime(2026, 10, 29, 14, 30, tzinfo=UTC))
    assert "requested MSFT: not yet: no data since 2026-10-13" in lines, lines


def test_a_kept_symbol_whose_record_another_writer_replaced_is_handed_back(lake, store):
    """Another writer replaced MSFT's entry and record while the lake no longer vouches it: the
    sync does not put its old lake entry over that record. It leaves the other writer's entry,
    stops holding MSFT, and says so once."""
    assert _sync(lake, store)[0] == 0
    entries = _manifest(store)
    entries["MSFT"] = {**_seed_entry("MSFT", 3, "stock"), "source": "tiingo", "status": "ok"}
    store_mod.put_json(store, manifest_mod.MANIFEST_KEY, {"symbols": entries})
    store.put("prices/MSFT.parquet", b"the other writer's record")
    vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
    _write_lake(
        lake,
        {s: d for s, d in vouched.items() if s != "MSFT"},
        generated="2026-10-15T13:52:00+00:00",
    )
    now = datetime(2026, 10, 15, 14, 30, tzinfo=UTC)
    code, lines = _sync(lake, store, now=now)
    assert code == 1
    assert any(line.startswith("ALERT sync_lake: 1 kept") and "MSFT" in line for line in lines)
    assert _manifest(store)["MSFT"]["source"] == "tiingo"
    assert store.get("prices/MSFT.parquet") == b"the other writer's record"
    assert "MSFT" not in lake_mod.load_lake(store).symbols
    assert _sync(lake, store, now=now)[0] == 0  # said once


def test_a_kept_symbol_whose_record_is_still_the_lakes_stays_kept_after_a_catalog_change(
    lake, store
):
    assert _sync(lake, store)[0] == 0
    entries = _manifest(store)
    entries["MSFT"] = {**entries["MSFT"], "fetched_at": "2026-10-14T20:00:00+00:00"}
    store_mod.put_json(store, manifest_mod.MANIFEST_KEY, {"symbols": entries})
    vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
    _write_lake(
        lake,
        {s: d for s, d in vouched.items() if s != "MSFT"},
        generated="2026-10-15T13:52:00+00:00",
    )
    code, lines = _sync(lake, store, now=datetime(2026, 10, 15, 14, 30, tzinfo=UTC))
    assert code == 0, lines
    assert _manifest(store)["MSFT"]["source"] == "lake"
    assert "MSFT" in lake_mod.load_lake(store).symbols


def test_a_requested_ticker_with_an_unserved_entry_reports_that_entrys_reason(lake, store):
    """GONE has a stale provider entry and is not in the lake's vouched list."""
    entries = _manifest(store)
    entries["GONE"] = {
        **_seed_entry("GONE", 3, "stock"),
        "source": "tiingo",
        "status": "stale",
        "reason": "no data since 2026-03-27",
    }
    store_mod.put_json(store, manifest_mod.MANIFEST_KEY, {"symbols": entries})
    asked = Tiers(**{**TIERS.__dict__, "requested": ("GONE",)})
    path = lake.parent / "withheld.json"
    path.write_text("{}")
    lines: list[str] = []
    sync_lake.sync(
        lake=lake, store=store, now=NOW, tiers=asked, withheld_file=path, emit=lines.append
    )
    assert "requested GONE: not yet: no data since 2026-03-27" in lines, lines


# The start of the run that wrote GENERATED: Wednesday 2026-10-14, 06:45 PDT.
STARTED = "2026-10-14T13:45:00+00:00"


def _vouched(lake: Path) -> dict[str, str]:
    return json.loads((lake / "_adjusted_through.json").read_text())["symbols"]


def test_the_sync_copies_started_at_into_the_lake_record(lake, store):
    _write_lake(lake, _vouched(lake), started=STARTED)
    code, lines = _sync(lake, store)
    assert code == 0, lines
    overlay = lake_mod.load_lake(store)
    assert (overlay.generated_at, overlay.started_at) == (GENERATED, STARTED)
    # The latest date the run vouches among the symbols it took (not OLD's, not AHEAD's).
    assert overlay.vouched_through == "2026-10-13"
    assert json.loads(store.get(lake_mod.LAKE_KEY))["started_at"] == STARTED


def test_a_lake_run_without_started_at_leaves_none(lake, store):
    code, lines = _sync(lake, store)
    assert code == 0, lines
    overlay = lake_mod.load_lake(store)
    assert overlay.generated_at == GENERATED and overlay.started_at is None


def test_the_next_run_replaces_started_at_and_a_save_that_is_not_a_price_run_keeps_it(lake, store):
    _write_lake(lake, _vouched(lake), started=STARTED)
    assert _sync(lake, store)[0] == 0
    # The evening price run of the same day: a new start and a new save.
    evening = "2026-10-15T01:00:00+00:00"
    _write_lake(lake, _vouched(lake), generated="2026-10-15T01:35:00+00:00", started=evening)
    code, lines = _sync(lake, store, now=datetime(2026, 10, 15, 1, 40, tzinfo=UTC))
    assert code == 0, lines
    assert lake_mod.load_lake(store).started_at == evening
    # A later save that is not a price run (a repair): generated_at moves, started_at does not.
    _write_lake(lake, _vouched(lake), generated="2026-10-15T03:00:00+00:00", started=evening)
    code, lines = _sync(lake, store, now=datetime(2026, 10, 15, 3, 5, tzinfo=UTC), force=True)
    assert code == 0, lines
    overlay = lake_mod.load_lake(store)
    assert (overlay.generated_at, overlay.started_at) == ("2026-10-15T03:00:00+00:00", evening)


def test_a_synced_run_whose_record_lacks_started_at_is_synced_again(lake, store):
    """A record written by a sync that did not know ``started_at`` gets it at the next poll."""
    _write_lake(lake, _vouched(lake), started=STARTED)
    assert _sync(lake, store)[0] == 0
    older = json.loads(store.get(lake_mod.LAKE_KEY))
    del older["started_at"]
    store_mod.put_json(store, lake_mod.LAKE_KEY, older)
    code, lines = _sync(lake, store)
    assert code == 0 and not any("already synced" in line for line in lines), lines
    assert lake_mod.load_lake(store).started_at == STARTED
    # Now it is synced, with the same record bytes.
    assert any("already synced" in line for line in _sync(lake, store)[1])


def test_a_sync_that_cannot_store_a_record_keeps_the_previous_run_whole(lake, store):
    """A run with failures is not recorded as synced: ``generated_at``, ``started_at`` and
    ``vouched_through`` stay the previous run's together, so the gate never pairs a start with
    another run's save or dates, even though entries of the new run are in the record."""
    latest = _vouched(lake)
    earlier = {s: ("2026-10-12" if d == LATEST.isoformat() else d) for s, d in latest.items()}
    _write_lake(lake, earlier, started=STARTED)
    assert _sync(lake, store)[0] == 0
    assert lake_mod.load_lake(store).vouched_through == "2026-10-12"
    _write_lake(
        lake,
        latest,
        generated="2026-10-15T13:52:00+00:00",
        started="2026-10-15T13:45:00+00:00",
    )
    frame = pd.read_parquet(lake / "eod_history" / "AAPL.parquet")
    frame.loc[frame.index[-1], "volume"] = 2000
    frame.to_parquet(lake / "eod_history" / "AAPL.parquet", index=False)

    class Failing(Recording):
        def put(self, key, data):
            if key == "prices/AAPL.parquet":
                raise OSError("R2 kept answering 500")
            super().put(key, data)

    code, lines = _sync(lake, Failing(store), now=datetime(2026, 10, 15, 14, 30, tzinfo=UTC))
    assert code == 1, lines
    overlay = lake_mod.load_lake(store)
    assert (overlay.generated_at, overlay.started_at) == (GENERATED, STARTED)
    assert overlay.vouched_through == "2026-10-12"
    assert overlay.symbols["MSFT"].adjusted_through == LATEST  # the new run's entry is in it


@pytest.mark.parametrize(
    "started",
    [
        "2026-10-14T13:45:00",  # no UTC offset
        "this morning",
        "2026-10-14T13:55:00+00:00",  # after the run's own save
    ],
    ids=["naive", "not-a-time", "after-the-save"],
)
def test_a_started_at_that_is_not_the_runs_start_is_refused(
    lake, store, tmp_path, monkeypatch, started
):
    _write_lake(lake, _vouched(lake), started=started)
    with pytest.raises(sync_lake.LakeUnreadable, match="started_at"):
        sync_lake.read_lake_run(lake)
    monkeypatch.setenv("PS_STORE", "local")
    monkeypatch.setenv("PS_LOCAL_STORE_DIR", str(store.root))
    before = _snapshot(store.root)
    args = ["--lake", str(lake), "--lock", str(tmp_path / "sync.lock"), "--force"]
    assert sync_lake.main(args, now=NOW) == 1
    assert _snapshot(store.root) == before


def test_a_started_at_that_is_not_a_string_is_refused(lake):
    doc = json.loads((lake / "_adjusted_through.json").read_text())
    (lake / "_adjusted_through.json").write_text(json.dumps(doc | {"started_at": 1765000000}))
    with pytest.raises(sync_lake.LakeUnreadable, match="started_at"):
        sync_lake.read_lake_run(lake)


@pytest.mark.parametrize("value", ["2026-10-14T13:45:00", 5, None])
def test_a_state_file_started_at_that_is_not_an_aware_time_is_refused(lake, value):
    _write_lake(lake, _vouched(lake), started=STARTED)
    doc = json.loads((lake / "_corporate_actions_state.json").read_text())
    (lake / "_corporate_actions_state.json").write_text(json.dumps(doc | {"started_at": value}))
    with pytest.raises(sync_lake.LakeUnreadable, match="started_at"):
        sync_lake.read_lake_run(lake)


def test_a_nightly_catalog_write_during_the_syncs_write_keeps_the_symbols_view_current(lake, store):
    """The nightly writes the manifest and its view between the sync's manifest write and the
    sync's view write: the view left at the end is the latest manifest's."""

    class NightlyLandsInBetween(LocalStore):
        landed = False

        def put(self, key, data):
            if key == manifest_mod.SYMBOLS_KEY and not self.landed:
                self.landed = True
                catalog = manifest_mod.load_manifest(self)
                catalog.symbols["NEWF"] = catalog.symbols["MSFT"].model_copy()
                manifest_mod.write_catalog(self, catalog, NOW)
            super().put(key, data)

    racing = NightlyLandsInBetween(store.root)
    code, lines = _sync(lake, racing)
    assert code == 0 and racing.landed, lines
    listed = {row["id"] for row in store_mod.get_json(store, manifest_mod.SYMBOLS_KEY)["symbols"]}
    assert "NEWF" in listed and "NEWF" in _manifest(store)


# The two files of a lake run as each QSE version writes them, made by that version's own code
# (tests/fixtures/qse_state/make_old.py at ed5789af, make_new.py at #211 / 024aeaa6).
QSE_STATE = Path(__file__).resolve().parents[1] / "fixtures" / "qse_state"


def _qse_lake(tmp_path: Path, version: str) -> Path:
    lake = tmp_path / version
    lake.mkdir()
    for name in ("_adjusted_through.json", "_corporate_actions_state.json"):
        (lake / name).write_bytes((QSE_STATE / version / name).read_bytes())
    return lake


def test_the_state_file_of_qse_before_the_vouched_in_state_format_is_read(tmp_path):
    run = sync_lake.read_lake_run(_qse_lake(tmp_path, "old"))
    assert run.vouched == {"FUNDX": date(2026, 10, 9), "VTI": date(2026, 10, 9)}
    assert run.yfinance_priced == frozenset({"FUNDX"})


def test_the_state_file_of_qse_211_is_read_and_only_the_published_dates_count(tmp_path):
    """FUNDX is vouched through 2026-10-09 in the state but published to 2019-04-08 (held before
    an uncounted action); VTI is held by a conflict; STB and NEWF are flagged. Only the published
    file's dates are taken, so no held or flagged symbol is vouched."""
    lake = _qse_lake(tmp_path, "new")
    state = json.loads((lake / "_corporate_actions_state.json").read_text())["symbols"]
    assert state["FUNDX"]["adjusted_through"] == "2026-10-09"
    assert {s for s, row in state.items() if "flagged" in row} == {"STB", "NEWF"}
    run = sync_lake.read_lake_run(lake)
    assert run.vouched == {"FUNDX": date(2019, 4, 8)}
    assert run.yfinance_priced == frozenset({"FUNDX"})


@pytest.mark.parametrize(
    "top",
    [
        {"revision": "3"},
        {"revision": -1},
        {"revision": True},
        {"vouched_in_state": "yes"},
        {"vouched_in_state": 1},
        {"vouched_in_state": False},
    ],
)
def test_a_new_format_top_level_value_qse_does_not_write_is_refused(tmp_path, top):
    lake = _qse_lake(tmp_path, "new")
    path = lake / "_corporate_actions_state.json"
    path.write_text(json.dumps(json.loads(path.read_text()) | top))
    with pytest.raises(sync_lake.LakeUnreadable, match=next(iter(top))):
        sync_lake.read_lake_run(lake)


# STB's flag as QSE #211 writes it (tests/fixtures/qse_state/new).
FLAG = {
    "since": "2026-10-12",
    "kind": "stock",
    "reasons": ["coverage_gap"],
    "checks": {"coverage_gap": ["sessions missing"]},
    "third_source": None,
    "files": ["flagged/schwab/STB.parquet"],
}


def test_flag_matches_the_fixture():
    doc = json.loads((QSE_STATE / "new" / "_corporate_actions_state.json").read_text())
    assert doc["symbols"]["STB"]["flagged"] == FLAG


@pytest.mark.parametrize(
    "row",
    [
        {"adjusted_through": None},
        {"adjusted_through": "soon"},
        {"flagged": None},
        {"flagged": "coverage_gap"},
        {"flagged": {"reasons": "coverage_gap"}},
        {"flagged": {"reasons": ["coverage_gap"]}},
        {"flagged": {**FLAG, "since": 42}},
        {"flagged": {**FLAG, "kind": None}},
        {"flagged": {**FLAG, "checks": {"coverage_gap": "x"}}},
        {"flagged": {**FLAG, "third_source": 3}},
        {"flagged": {**FLAG, "files": "flagged/schwab/STB.parquet"}},
        {"flagged": {**FLAG, "extra": 1}},
        {"refused_bars": []},
        {"refused_bars": {"2026-10-09": 111.5}},
        {"refused_bars": {"Oct 9": {"stored_close": 1.0}}},
        {"repaired_sessions": {"date": "2024-05-01"}},
        {"repaired_sessions": ["2024-05-01"]},
    ],
)
def test_a_new_format_row_value_qse_does_not_write_is_refused(tmp_path, row):
    lake = _qse_lake(tmp_path, "new")
    path = lake / "_corporate_actions_state.json"
    doc = json.loads(path.read_text())
    doc["symbols"]["STB"] |= row
    path.write_text(json.dumps(doc))
    with pytest.raises(sync_lake.LakeUnreadable, match="STB"):
        sync_lake.read_lake_run(lake)


# VTI's first fault as QSE #252 records it (tests/fixtures/qse_state/make_faults.py).
FAULT = {
    "id": "VTI-1",
    "start": "2026-03-19",
    "end": "2026-03-20",
    "columns": ["open", "high", "low", "close", "volume"],
    "kind": "multiply",
    "factor_or_amount": "2.0",
    "volume_factor": None,
    "series": "raw",
}


def _faults_lake(tmp_path: Path, faults: dict[str, list] | None = None, **published) -> Path:
    """The ``faults/`` fixture, with ``faults`` replacing symbols' known faults and
    ``published`` replacing top-level maps of the published file."""
    lake = _qse_lake(tmp_path, "faults")
    path = lake / "_corporate_actions_state.json"
    doc = json.loads(path.read_text())
    for symbol, rows in (faults or {}).items():
        doc["symbols"][symbol]["known_faults"] = rows
    path.write_text(json.dumps(doc))
    pub_path = lake / "_adjusted_through.json"
    pub = json.loads(pub_path.read_text())
    for key, value in published.items():
        if value is None:
            pub.pop(key, None)
        else:
            pub[key] = value
    pub_path.write_text(json.dumps(pub))
    return lake


def test_a_raw_only_known_fault_is_published_apart_and_vouched_from_adjusted_only(tmp_path):
    """QSE #252 keeps VTI (faults in its raw prices only) out of ``symbols`` and publishes it
    under ``adjusted_only``: its adj_close, the series PortfolioSight serves, is checked. STB,
    with a fault in both series, is in neither and is held."""
    lake = _qse_lake(tmp_path, "faults")
    state = json.loads((lake / "_corporate_actions_state.json").read_text())["symbols"]
    assert state["VTI"]["known_faults"][0] == FAULT
    assert [f["series"] for f in state["VTI"]["known_faults"]] == ["raw", "raw"]
    assert [f["series"] for f in state["STB"]["known_faults"]] == ["both"]
    published = json.loads((lake / "_adjusted_through.json").read_text())
    assert published["adjusted_only"] == {"VTI": "2026-10-09"} and "VTI" not in published["symbols"]
    run = sync_lake.read_lake_run(lake)
    assert run.vouched == {"FUNDX": date(2019, 4, 8), "VTI": date(2026, 10, 9)}
    assert dict(run.open_faults) == {"STB": date(2026, 10, 8)}
    assert dict(run.raw_fault_ends) == {"VTI": date(2026, 10, 8)}


def test_a_repaired_known_fault_leaves_the_published_date_to_count(tmp_path):
    """Once the repair marks every fault (a UTC stamp, QSE raw_basis_repair._stamp) QSE
    publishes the symbol again in ``symbols``; nothing holds it."""
    stamp = {"repaired": "20261224T101500Z"}
    doc = json.loads((QSE_STATE / "faults" / "_corporate_actions_state.json").read_text())
    faults = {s: [f | stamp for f in doc["symbols"][s]["known_faults"]] for s in ("VTI", "STB")}
    lake = _faults_lake(
        tmp_path, faults, adjusted_only=None, symbols={"FUNDX": "2019-04-08", "VTI": "2026-10-09"}
    )
    run = sync_lake.read_lake_run(lake)
    assert run.vouched == {"FUNDX": date(2019, 4, 8), "VTI": date(2026, 10, 9)}
    assert dict(run.open_faults) == {} and dict(run.raw_fault_ends) == {}


@pytest.mark.parametrize(
    ("faults", "why"),
    [
        ([FAULT | {"series": "both"}], "a fault in both series"),
        ([FAULT | {"series": "adjusted", "columns": ["adj_close"]}], "an adjusted fault"),
        ([FAULT | {"series": None}], "a fault without a series"),
        ([{k: v for k, v in FAULT.items() if k != "series"}], "a fault without the key"),
        ([FAULT | {"repaired": "20261224T101500Z"}], "no open fault"),
    ],
)
def test_an_adjusted_only_symbol_is_vouched_only_when_its_open_faults_are_all_raw(
    tmp_path, faults, why
):
    run = sync_lake.read_lake_run(_faults_lake(tmp_path, {"VTI": faults}))
    assert "VTI" not in run.vouched, why


@pytest.mark.parametrize(
    "published",
    [
        {"adjusted_only": {"FUNDX": "2019-04-08"}},  # in both maps
        {"adjusted_only": ["VTI"]},
        {"adjusted_only": {"VTI": "soon"}},
        {"adjusted_only": {"VTI": None}},
    ],
)
def test_an_adjusted_only_map_qse_does_not_write_is_refused(tmp_path, published):
    with pytest.raises(sync_lake.LakeUnreadable, match="adjusted_only"):
        sync_lake.read_lake_run(_faults_lake(tmp_path, **published))


@pytest.mark.parametrize(
    "faults",
    [
        None,
        [],
        FAULT,
        ["VTI-1"],
        [{k: v for k, v in FAULT.items() if k != "volume_factor"}],
        [FAULT | {"extra": 1}],
        [FAULT | {"id": ""}],
        [FAULT | {"id": "VTI 1"}],
        [FAULT | {"id": 1}],
        [FAULT | {"start": "2026-3-19"}],
        [FAULT | {"start": None}],
        [FAULT | {"end": "2026-03-18"}],
        [FAULT | {"columns": []}],
        [FAULT | {"columns": "close"}],
        [FAULT | {"columns": ["close", "close"]}],
        [FAULT | {"columns": ["price"]}],
        [FAULT | {"kind": "divide"}],
        [FAULT | {"kind": ["add"]}],
        [FAULT | {"factor_or_amount": 2.0}],
        [FAULT | {"factor_or_amount": "two"}],
        [FAULT | {"factor_or_amount": "nan"}],
        [FAULT | {"factor_or_amount": "inf"}],
        [FAULT | {"volume_factor": 2.0}],
        [FAULT | {"volume_factor": "x"}],
        [FAULT | {"repaired": None}],
        [FAULT | {"repaired": "2026-12-24"}],
        [FAULT | {"repaired": "20261224T101500"}],
        [FAULT | {"repaired": "20261332T101500Z"}],
        [FAULT | {"series": "RAW"}],
        [FAULT | {"series": "price"}],
        [FAULT | {"series": 1}],
    ],
)
def test_a_known_fault_qse_does_not_write_is_refused(tmp_path, faults):
    with pytest.raises(sync_lake.LakeUnreadable, match="VTI: known_faults"):
        sync_lake.read_lake_run(_faults_lake(tmp_path, {"VTI": faults}))


@pytest.mark.parametrize(
    "fault",
    [
        FAULT | {"volume_factor": "0.5"},
        FAULT | {"repaired": "20261224T101500Z"},
        FAULT | {"series": "both"},
        FAULT | {"series": None},
        {k: v for k, v in FAULT.items() if k != "series"},
        FAULT
        | {"columns": ["adj_close"], "kind": "add", "factor_or_amount": "-0.25"}
        | {"series": "adjusted"},
    ],
)
def test_every_known_fault_shape_qse_writes_is_read(tmp_path, fault):
    run = sync_lake.read_lake_run(_faults_lake(tmp_path, {"VTI": [fault]}))
    assert run.vouched["FUNDX"] == date(2019, 4, 8)


def _open_fault(start: str, series: str = "both", end: str | None = None) -> dict:
    fault = FAULT | {"start": start, "end": end or start, "series": series}
    return _state_row() | {"known_faults": [fault]}


def test_a_symbol_with_an_open_known_fault_is_held_at_once_and_served_again_when_repaired(
    lake, store
):
    """QSE stops publishing a symbol with an open known fault; the sync holds it unavailable at
    once, like the owner's withheld list, instead of leaving its old record on show until it
    goes stale. Its record is kept; once every fault is repaired and QSE vouches it again it is
    taken afresh."""
    assert _sync(lake, store)[0] == 0
    stored = store.get("prices/AAPL.parquet")
    assert _manifest(store)["AAPL"]["status"] == "ok"

    vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
    unpublished = {s: d for s, d in vouched.items() if s != "AAPL"}
    later = "2026-10-15T13:52:00+00:00"
    _write_lake(lake, unpublished, generated=later, state={"AAPL": _open_fault("2026-02-03")})
    recording = Recording(store)
    code, lines = _sync(lake, recording, now=datetime(2026, 10, 15, 14, 30, tzinfo=UTC))
    assert code == 0, lines
    assert [key for key in recording.puts if key.startswith("prices/")] == []
    assert store.get("prices/AAPL.parquet") == stored
    aapl = _manifest(store)["AAPL"]
    reason = "price error under repair; no data since 2026-02-02"
    assert (aapl["status"], aapl["reason"]) == ("unavailable", reason)
    assert "AAPL" not in _listed(store)
    assert f"skipped 1: {sync_lake.SKIP_WITHHELD}" in lines

    # The same run synced again changes nothing.
    assert "already synced" in "\n".join(
        _sync(lake, store, now=datetime(2026, 10, 15, 14, 45, tzinfo=UTC))[1]
    )

    repaired = _open_fault("2026-02-03")
    repaired["known_faults"][0]["repaired"] = "20261016T120000Z"
    _write_lake(lake, vouched, generated="2026-10-16T13:52:00+00:00", state={"AAPL": repaired})
    code, lines = _sync(lake, store, now=datetime(2026, 10, 16, 14, 30, tzinfo=UTC))
    assert code == 0, lines
    assert _manifest(store)["AAPL"]["status"] == "ok"
    assert "AAPL" in _listed(store)


def test_the_owners_withheld_entry_wins_over_a_known_fault(lake, store):
    vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
    _write_lake(lake, vouched, state={"AAPL": _open_fault("2026-02-03")})
    code, lines = _sync(lake, store, withheld={"AAPL": HELD})
    assert code == 0, lines
    assert _manifest(store)["AAPL"]["reason"] == HELD_REASON


def test_an_open_known_fault_holds_its_symbol_even_while_the_lake_still_vouches_it(lake, store):
    vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
    two = _open_fault("2026-05-12")
    two["known_faults"].append(FAULT | {"id": "AAPL-2", "repaired": "20261014T000000Z"})
    _write_lake(lake, vouched, state={"AAPL": two})
    code, lines = _sync(lake, store)
    assert code == 0, lines
    aapl = _manifest(store)["AAPL"]
    assert (aapl["status"], aapl["reason"]) == (
        "unavailable",
        "price error under repair; no data since 2026-05-11",
    )
    assert "MSFT" in _listed(store) and "AAPL" not in _listed(store)


def test_a_symbol_with_raw_only_faults_is_served_from_adjusted_only(lake, store):
    """A fault in the raw prices only does not hold a symbol QSE publishes under
    ``adjusted_only``: PortfolioSight serves adj_close, and the raw close it uses (the latest,
    to turn shares into amounts) is after the fault."""
    vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
    apart = {"AAPL": vouched.pop("AAPL")}
    _write_lake(lake, vouched, state={"AAPL": _open_fault("2026-02-03", "raw")})
    _publish_apart(lake, apart)
    code, lines = _sync(lake, store)
    assert code == 0, lines
    assert _manifest(store)["AAPL"]["status"] == "ok"
    assert "AAPL" in _listed(store)


def test_a_raw_fault_that_reaches_the_last_price_row_holds_its_symbol(lake, store):
    vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
    apart = {"AAPL": vouched.pop("AAPL")}
    last = LATEST.isoformat()
    _write_lake(lake, vouched, state={"AAPL": _open_fault("2026-02-03", "raw", end=last)})
    _publish_apart(lake, apart)
    code, lines = _sync(lake, store)
    assert code == 0, lines
    aapl = _manifest(store)["AAPL"]
    assert (aapl["status"], aapl["reason"]) == (
        "unavailable",
        "price error under repair; no data since 2026-02-02",
    )
    assert "AAPL" not in _listed(store)


def _publish_apart(lake: Path, apart: dict[str, str]) -> None:
    path = lake / "_adjusted_through.json"
    doc = json.loads(path.read_text())
    doc["adjusted_only"] = apart
    path.write_text(json.dumps(doc))


def test_a_raw_fault_on_a_symbol_without_a_price_file_holds_nothing(lake, store):
    vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
    _write_lake(lake, vouched, state={"SGOV": _open_fault("2026-02-03", "raw")})
    code, lines = _sync(lake, store)
    assert code == 0, lines
    assert _manifest(store).get("SGOV", {}).get("reason") != (
        "price error under repair; no data since 2026-02-02"
    )
