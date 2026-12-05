"""The TSP fetch on the laptop (spec 2026-11-16 sections 3.1, 7.2): one download, whole records."""

from __future__ import annotations

import logging
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from portfoliosight.data import manifest as manifest_mod
from portfoliosight.data import store as store_mod
from portfoliosight.data.calendar import latest_closed_session
from portfoliosight.data.providers.base import ProviderError
from portfoliosight.data.providers.tsp import HEADER, parse_tsp_csv
from portfoliosight.data.returns import provider_rows_to_record
from portfoliosight.data.store import LocalStore
from portfoliosight.data.tsp_sync import sync_tsp
from portfoliosight.data.universe import TSP_FUNDS

LA = ZoneInfo("America/Los_Angeles")
EVENING = datetime(2026, 11, 17, 18, 10, tzinfo=LA)  # Tuesday, after the 13:00 PT close
DAYS = ["2026-11-10", "2026-11-11", "2026-11-12", "2026-11-13", "2026-11-16", "2026-11-17"]


def _csv(days: list[str]) -> str:
    """The tsp.gov file over ``days``: every fund priced every day (column k at 10 + k)."""
    lines = [",".join(HEADER)]
    for n, day in enumerate(days):
        lines.append(",".join([day, *(f"{10 + k + n / 100:.4f}" for k in range(16))]))
    return "\n".join(lines) + "\n"


class FakeTsp:
    """``fetch_all`` over a tiny CSV, as ``TspProvider`` applies its date range; may fail."""

    def __init__(self, days: list[str] = DAYS, failures: int = 0):
        self.frames = parse_tsp_csv(_csv(days))
        self.failures = failures
        self.calls: list[tuple[date, date | None]] = []

    def fetch_all(self, start: date, end: date | None = None) -> dict[str, pd.DataFrame]:
        self.calls.append((start, end))
        if self.failures:
            self.failures -= 1
            raise ProviderError("tsp.gov answered 503")
        last = pd.Timestamp(end) if end is not None else pd.Timestamp.max
        return {
            s: f.loc[(f.index >= pd.Timestamp(start)) & (f.index <= last)]
            for s, f in self.frames.items()
        }


def _store(tmp_path, through: str = "2026-11-16", first: str = "2026-11-10") -> LocalStore:
    """TSP records and ``ok`` entries over ``first..through``, as the nightly keeps them."""
    store = LocalStore(tmp_path / "store")
    days = [d for d in DAYS if first <= d <= through]
    frames = parse_tsp_csv(_csv(days))
    entries = {}
    for symbol, name in TSP_FUNDS.items():
        store_mod.put_record(store, symbol, provider_rows_to_record(frames[symbol]))
        entries[symbol] = {
            "name": name,
            "kind": "tsp",
            "tier": 1,
            "source": "tsp",
            "first_date": first,
            "last_date": through,
            "adjusted_through": through,
            "status": "ok",
            "fetched_at": "2026-11-17T10:05:00+00:00",
        }
    store_mod.put_json(store, manifest_mod.MANIFEST_KEY, {"symbols": entries})
    return store


def _snapshot(store: LocalStore) -> dict[str, bytes]:
    return {key: store.get(key) for key in store.list()}


def test_latest_closed_session_is_today_in_the_evening_and_yesterday_in_the_morning():
    assert latest_closed_session(EVENING) == date(2026, 11, 17)
    assert latest_closed_session(datetime(2026, 11, 17, 7, 0, tzinfo=LA)) == date(2026, 11, 16)
    with pytest.raises(ValueError):
        latest_closed_session(datetime(2026, 11, 17, 7, 0))


def test_tsp_is_fetched_and_stored_whole(tmp_path):
    store, provider, sleeps = _store(tmp_path), FakeTsp(), []
    result = sync_tsp(store, EVENING, provider, sleeps.append)
    assert (result.requested, result.stored, result.current, result.error) == (
        True,
        True,
        True,
        None,
    )
    assert len(provider.calls) == 1 and sleeps == []
    entries = manifest_mod.load_manifest(store).symbols
    for symbol in TSP_FUNDS:
        record = store_mod.get_record(store, symbol)
        assert record["date"].iloc[-1] == pd.Timestamp("2026-11-17")
        assert record["date"].iloc[0] == pd.Timestamp("2026-11-10")
        assert store.get(f"prices/{symbol}.parquet") == store_mod.record_to_bytes(
            provider_rows_to_record(provider.frames[symbol])
        )
        entry = entries[symbol]
        assert (entry.source, entry.status, entry.kind) == ("tsp", "ok", "tsp")
        assert entry.last_date == entry.adjusted_through == date(2026, 11, 17)
        assert entry.fetched_at == EVENING.astimezone(ZoneInfo("UTC")).isoformat()
    served = {row["id"] for row in store_mod.get_json(store, manifest_mod.SYMBOLS_KEY)["symbols"]}
    assert set(TSP_FUNDS) <= served


def test_a_failed_tsp_fetch_keeps_the_funds_served(tmp_path):
    store, sleeps = _store(tmp_path), []
    before = _snapshot(store)
    result = sync_tsp(store, EVENING, FakeTsp(failures=3), sleeps.append)
    assert result.requested and not result.stored and not result.current
    assert result.error is not None and "503" in result.error
    assert len(sleeps) == 2 and all(2 <= wait <= 20 for wait in sleeps)
    assert sleeps == sorted(sleeps)
    assert _snapshot(store) == before
    assert {e.status for e in manifest_mod.load_manifest(store).symbols.values()} == {"ok"}


def test_a_fetch_that_succeeds_on_the_third_try_is_stored(tmp_path):
    store, sleeps = _store(tmp_path), []
    provider = FakeTsp(failures=2)
    result = sync_tsp(store, EVENING, provider, sleeps.append)
    assert result.stored and result.current and len(provider.calls) == 3 and len(sleeps) == 2


def test_a_tsp_file_that_lost_history_replaces_nothing(tmp_path):
    """The file starts on 2026-11-11; TSP-C's stored record starts on 2026-11-10."""
    store = _store(tmp_path, first="2026-11-11")
    old_c = parse_tsp_csv(_csv(DAYS[:5]))["TSP-C"]
    store_mod.put_record(store, "TSP-C", provider_rows_to_record(old_c))
    before = _snapshot(store)
    result = sync_tsp(store, EVENING, FakeTsp(days=DAYS[1:]), lambda _: None)
    assert result.requested and not result.stored and not result.current
    assert result.error is not None and "TSP-C" in result.error and "2026-11-10" in result.error
    assert _snapshot(store) == before


@pytest.mark.parametrize(
    "spoil",
    [
        lambda frames: frames.pop("TSP-G"),
        lambda frames: frames.__setitem__("TSP-G", frames["TSP-G"].assign(close=-1.0)),
        lambda frames: frames.__setitem__("TSP-X", frames["TSP-G"]),
        lambda frames: frames.__setitem__("TSP-G", frames["TSP-G"].iloc[::-1]),
        lambda frames: frames.__setitem__("TSP-G", frames["TSP-G"].iloc[0:0]),
    ],
)
def test_an_answer_that_is_not_allowed_is_refused_whole(tmp_path, spoil):
    store = _store(tmp_path)
    before = _snapshot(store)
    provider = FakeTsp()
    spoil(provider.frames)
    result = sync_tsp(store, EVENING, provider, lambda _: None)
    assert result.requested and not result.stored and result.error is not None
    assert _snapshot(store) == before


def test_a_record_the_nightly_rewrites_meanwhile_is_not_overwritten(tmp_path):
    class Racing(LocalStore):
        raced = False

        def get_tagged(self, key):
            found = super().get_tagged(key)
            if key == "prices/TSP-C.parquet" and not self.raced:
                self.raced = True
                self.put(key, b"the nightly's newer record")
            return found

    store = _store(tmp_path)
    racing = Racing(store.root)
    result = sync_tsp(racing, EVENING, FakeTsp(), lambda _: None)
    assert store.get("prices/TSP-C.parquet") == b"the nightly's newer record"
    assert result.store_error is not None and "TSP-C" in result.store_error
    entries = manifest_mod.load_manifest(store).symbols
    assert entries["TSP-C"].last_date == date(2026, 11, 16)  # its entry is not advanced
    assert entries["TSP-G"].last_date == date(2026, 11, 17)


def test_tsp_already_current_asks_nothing(tmp_path):
    store, provider = _store(tmp_path, through="2026-11-17"), FakeTsp()
    before = _snapshot(store)
    result = sync_tsp(store, EVENING, provider, lambda _: None)
    assert provider.calls == [] and _snapshot(store) == before
    assert (result.requested, result.stored, result.current, result.error) == (
        False,
        False,
        True,
        None,
    )


def test_a_morning_poll_asks_only_for_the_session_before(tmp_path):
    store, provider = _store(tmp_path), FakeTsp()
    morning = datetime(2026, 11, 17, 7, 30, tzinfo=LA)
    result = sync_tsp(store, morning, provider, lambda _: None)
    assert provider.calls == [] and result.current


def test_a_record_rewritten_after_it_was_stored_does_not_advance_its_entry(tmp_path):
    class Overwritten(LocalStore):
        def put(self, key, data):
            super().put(key, data)
            if key == "prices/TSP-C.parquet" and data != b"the nightly's newer record":
                super().put(key, b"the nightly's newer record")

    store = _store(tmp_path)
    result = sync_tsp(Overwritten(store.root), EVENING, FakeTsp(), lambda _: None)
    entries = manifest_mod.load_manifest(store).symbols
    assert entries["TSP-C"].last_date == date(2026, 11, 16)
    assert entries["TSP-G"].last_date == date(2026, 11, 17)
    assert result.store_error is not None and "TSP-C" in result.store_error


@pytest.mark.parametrize(
    "spoil",
    [
        lambda f: f.set_axis(pd.DatetimeIndex([pd.NaT, *f.index[1:]], name="date")),
        lambda f: f.set_axis(pd.DatetimeIndex([f.index[0] + pd.Timedelta("1h"), *f.index[1:]])),
        lambda f: f.astype({"close": object}).assign(close=["x"] * len(f)),
    ],
)
def test_bad_dates_and_values_are_refused_with_a_reason(tmp_path, spoil):
    store = _store(tmp_path)
    before = _snapshot(store)
    provider = FakeTsp()
    provider.frames["TSP-G"] = spoil(provider.frames["TSP-G"])
    result = sync_tsp(store, EVENING, provider, lambda _: None)
    assert result.error is not None and "TSP-G" in result.error
    assert _snapshot(store) == before


def test_a_download_error_text_is_not_logged(tmp_path, caplog):
    class Leaky(FakeTsp):
        def fetch_all(self, start, end=None):
            raise ProviderError("failed for https://hc.example/secret-path-123")

    with caplog.at_level(logging.DEBUG):
        sync_tsp(_store(tmp_path), EVENING, Leaky(), lambda _: None)
    assert "secret-path-123" not in caplog.text


def test_a_revised_tsp_price_is_archived_before_its_record_is_replaced(tmp_path):
    """tsp.gov revised TSP-C's 2026-11-12 price: the stored record goes to the archive first.
    A file that only adds days loses no stored price, so nothing is archived for the others."""
    store = _store(tmp_path)
    old_c = store.get("prices/TSP-C.parquet")
    provider = FakeTsp()
    frame = provider.frames["TSP-C"].copy()
    frame.loc[pd.Timestamp("2026-11-12"), ["close", "adj_close"]] = 99.0
    provider.frames["TSP-C"] = frame
    result = sync_tsp(store, EVENING, provider, lambda _: None)
    assert result.stored and result.store_error is None
    assert store.get("archive/prices/TSP-C.tsp.parquet") == old_c
    assert [k for k in store.list("archive/")] == ["archive/prices/TSP-C.tsp.parquet"]
    assert store_mod.get_record(store, "TSP-C")["close"].iloc[2] == 99.0


def test_a_revised_price_whose_archive_fails_is_not_replaced(tmp_path):
    class NoArchive(LocalStore):
        def put(self, key, data):
            if key.startswith("archive/"):
                raise OSError("R2 kept answering 500")
            super().put(key, data)

    store = _store(tmp_path)
    old_c = store.get("prices/TSP-C.parquet")
    provider = FakeTsp()
    frame = provider.frames["TSP-C"].copy()
    frame.loc[pd.Timestamp("2026-11-12"), ["close", "adj_close"]] = 99.0
    provider.frames["TSP-C"] = frame
    result = sync_tsp(NoArchive(store.root), EVENING, provider, lambda _: None)
    assert store.get("prices/TSP-C.parquet") == old_c
    assert result.store_error is not None and "TSP-C" in result.store_error
    assert manifest_mod.load_manifest(store).symbols["TSP-C"].last_date == date(2026, 11, 16)


def test_a_stored_record_whose_index_differs_is_archived_before_the_replace(tmp_path):
    store = _store(tmp_path)
    frame = store_mod.get_record(store, "TSP-F")
    frame["tr_index"] = frame["tr_index"] * 2.0  # same prices, another total-return index
    store_mod.put_record(store, "TSP-F", frame)
    old_f = store.get("prices/TSP-F.parquet")
    result = sync_tsp(store, EVENING, FakeTsp(), lambda _: None)
    assert result.stored and result.store_error is None
    assert store.list("archive/") == ["archive/prices/TSP-F.tsp.parquet"]
    assert store.get("archive/prices/TSP-F.tsp.parquet") == old_f
