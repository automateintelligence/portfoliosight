"""The nightly run: a generation is published whole or not at all, and reruns resume."""

from __future__ import annotations

import json
import socket
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from portfoliosight.api import presets as presets_mod
from portfoliosight.api.hashing import universe_hash
from portfoliosight.api.presets import LOOKBACKS, preset_definitions, preset_funds, tensor_key
from portfoliosight.data import download
from portfoliosight.data import lake as lake_mod
from portfoliosight.data import manifest as manifest_mod
from portfoliosight.data import store as store_mod
from portfoliosight.data.calendar import session_back
from portfoliosight.data.providers.base import empty_frame
from portfoliosight.engine import ENGINE_VERSION
from portfoliosight.engine.tensor import validate_tensor
from portfoliosight.jobs import nightly
from portfoliosight.jobs.build import BuildRefused

NOW = datetime(2026, 10, 13, 2, 0, tzinfo=ZoneInfo("America/Los_Angeles"))
TSP_CORE = ["TSP-G", "TSP-F", "TSP-C", "TSP-S", "TSP-I"]


class _Interrupt(BaseException):
    """The process dying mid-run."""


class _NoData:
    """A provider with nothing: every symbol the store does not already hold stays empty."""

    def __init__(self, name: str, error: Exception | None = None):
        self.name, self.error = name, error
        self.calls: list[str] = []

    def fetch_daily(self, symbol, start, end=None):
        self.calls.append(symbol)
        if self.error is not None:
            raise self.error
        return empty_frame()

    def fetch_meta(self, symbol):
        self.calls.append(symbol)
        if self.error is not None:
            raise self.error
        return None


class _Recording:
    def __init__(self, inner):
        self._inner = inner
        self.puts: list[str] = []
        self.deletes: list[str] = []

    def put(self, key, data):
        self.puts.append(key)
        return self._inner.put(key, data)

    def delete(self, key):
        self.deletes.append(key)
        return self._inner.delete(key)

    def put_if(self, key, data, tag):
        written = self._inner.put_if(key, data, tag)
        if written:
            self.puts.append(key)
        return written

    def __getattr__(self, name):
        return getattr(self._inner, name)


class _FastBuild:
    """Writes a placeholder at the key; can die after n calls or fail chosen lookbacks."""

    def __init__(self, die_after: int | None = None, fail: dict[str, Exception] | None = None):
        self.die_after, self.fail = die_after, fail or {}
        self.calls: list[tuple[str, str, dict]] = []

    def __call__(self, store, generation, uhash, lookback, funds, **names):
        if self.die_after is not None and len(self.calls) >= self.die_after:
            raise _Interrupt()
        self.calls.append((uhash, lookback, names))
        if lookback in self.fail:
            raise self.fail[lookback]
        store.put(tensor_key(generation, uhash, lookback), b'{"placeholder":true}')


def _expected_keys(generation: str) -> set[str]:
    return {
        tensor_key(generation, universe_hash(preset_funds(preset)), lookback)
        for preset in preset_definitions()
        for lookback in LOOKBACKS
    }


def _old_generation(store, generation: str, *, complete: bool = True) -> None:
    store_mod.put_json(store, f"meta/{generation}/generation.json", {"generation": generation})
    if complete:
        store_mod.put_json(store, f"meta/{generation}/presets.json", {"generation": generation})
    store.put(f"tensors/{generation}/{'ab' * 8}/5y.json", b"{}")
    store.put(f"models/{generation}/{'cd' * 8}/garch.json", b"{}")
    store.put(f"models/{generation}/{'cd' * 8}/pool.npy", b"")


# D_G of NOW is Monday 2026-10-12, whose XNYS session closed at 20:00 UTC.
STARTED_AFTER_CLOSE = "2026-10-13T01:05:00+00:00"  # 18:05 PDT, the evening lake run
STARTED_BEFORE_CLOSE = "2026-10-12T19:30:00+00:00"  # 12:30 PDT, before the close


def _lake_record(
    store, *, started_at: str | None = STARTED_AFTER_CLOSE, vouched=None, symbols=("VTI",)
) -> None:
    """``meta/lake.json`` as the laptop sync writes it: ``symbols`` taken from the lake, vouched
    through their last date (or ``vouched``), from a lake run that started at ``started_at``."""
    catalog = manifest_mod.load_manifest(store)
    entries = {}
    for symbol in symbols:
        entry = catalog.symbols[symbol].model_dump(mode="json")
        through = entry["last_date"] if vouched is None else vouched.isoformat()
        entries[symbol] = entry | {"source": "lake", "adjusted_through": through, "digest": ""}
    record = {
        "generated_at": "2026-10-13T01:40:00+00:00",
        "started_at": started_at,
        "vouched_through": max(entry["adjusted_through"] for entry in entries.values()),
        "synced_at": "2026-10-13T01:45:00+00:00",
        "symbols": entries,
    }
    store_mod.put_json(store, lake_mod.LAKE_KEY, record)


@pytest.fixture
def unpublished(store, generation, monkeypatch, tmp_path):
    """The fixture store before any generation exists, with a lake record the gate allows."""
    for key in store.list(f"meta/{generation}/") + ["meta/current.json"]:
        store.delete(key)
    _lake_record(store)
    monkeypatch.setenv("PS_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("PS_CACHE_MAX_MB", "300")
    monkeypatch.setenv("PS_GRID_NX", "12")
    monkeypatch.setenv("PS_GRID_NY", "8")
    monkeypatch.setenv("PS_GRID_LEVELS", "3")
    return _Recording(store)


def test_interrupted_run_publishes_nothing_and_the_rerun_resumes(unpublished, generation, d_g):
    store = unpublished
    old, previous = "2026-10-08-0.1.0", "2026-10-09-0.1.0"
    _old_generation(store, old)
    _old_generation(store, previous)
    store_mod.put_json(store, "meta/current.json", {"generation": previous})
    pointer = store.get("meta/current.json")
    store.puts.clear()

    first = _FastBuild(die_after=5)
    with pytest.raises(_Interrupt):
        nightly.run(store=store, now=NOW, build_fn=first)
    assert len(first.calls) == 5 and len(store.list(f"tensors/{generation}/")) == 5
    meta = store_mod.get_json(store, f"meta/{generation}/generation.json")
    assert meta["generation"] == generation and meta["asof"] == d_g.isoformat()
    assert meta["engine_version"] == ENGINE_VERSION and meta["bounds_rule"] == "max(0.25, 3/N)"
    assert meta["engines"] == ["replay", "garch"]  # what the presets compute (PS_ENGINES)
    assert meta["lookbacks"]["ew"] == {"rows": 1260, "ew_halflife_days": 252}
    assert meta["lookbacks"]["1y"] == {"rows": 252, "ew_halflife_days": None}
    assert meta["created_at"].startswith("2026-10-13T09:00")
    assert not store.exists(f"meta/{generation}/presets.json")
    assert store.get("meta/current.json") == pointer and store.list(f"meta/{old}/")

    second = _FastBuild()
    status = nightly.run(store=store, now=NOW, build_fn=second)
    assert len(second.calls) == 13  # 18 keys, 5 built before the interruption
    assert not {call[:2] for call in second.calls} & {call[:2] for call in first.calls}
    assert set(store.list(f"tensors/{generation}/")) == _expected_keys(generation)
    assert store.puts.count(f"meta/{generation}/generation.json") == 1
    assert store.puts.count(f"meta/{generation}/presets.json") == 1
    for key in _expected_keys(generation):
        assert store.puts.count(key) == 1
    switch = max(i for i, key in enumerate(store.puts) if key == "meta/current.json")
    needed = _expected_keys(generation) | {f"meta/{generation}/presets.json"}
    assert switch > max(i for i, key in enumerate(store.puts) if key in needed)
    assert store_mod.get_json(store, "meta/current.json")["generation"] == generation
    presets = store_mod.get_json(store, f"meta/{generation}/presets.json")
    assert [preset["id"] for preset in presets["presets"]] == ["guide2017", "tsp", "research2003"]
    assert all(
        entry["status"] == "ready"
        for preset in presets["presets"]
        for entry in preset["lookbacks"].values()
    )
    # The generation before the previous one is gone, its models too; the previous one is whole.
    assert store.list(f"meta/{old}/") == [] and store.list(f"tensors/{old}/") == []
    assert store.list(f"models/{old}/") == [] and len(store.list(f"models/{previous}/")) == 2
    assert len(store.list(f"meta/{previous}/") + store.list(f"tensors/{previous}/")) == 3
    assert store_mod.get_json(store, "meta/previous.json") == {
        "current": generation,
        "previous": previous,
    }
    assert store.puts.index("meta/previous.json") < switch
    assert status["published"] is True and status["pruned"] == [old]
    assert status == store_mod.get_json(store, "meta/status.json")
    assert status["D_G"] == d_g.isoformat() and status["generation"] == generation
    assert status["started"] == "2026-10-13T09:00:00+00:00" and status["finished"] is not None
    assert status["preset_tensors_built"] == {"guide2017": 1, "tsp": 6, "research2003": 6}
    assert set(status["preset_build_seconds"]) == {"guide2017", "tsp", "research2003"}
    named = {call[2]["preset_id"]: call[2]["universe_name"] for call in second.calls}
    assert named == {
        "guide2017": "Example Portfolio",
        "tsp": "TSP (G, F, C, S, I)",
        "research2003": "Example Portfolio 2",
    }

    # A third run finds the generation published: no build, nothing under it touched.
    store.puts.clear()
    store.deletes.clear()
    third = _FastBuild()
    again = nightly.run(store=store, now=NOW, build_fn=third)
    assert third.calls == [] and again["published"] is True and again["pruned"] == []
    touched = store.puts + store.deletes
    assert not [key for key in touched if generation in key]
    assert "meta/status.json" in store.puts and "meta/manifest.json" in store.puts
    assert store.list(f"meta/{previous}/")


@pytest.mark.parametrize(
    ("original", "resumed"),
    [("replay,garch", "replay"), ("replay", "replay,garch")],
)
def test_an_interrupted_generation_refuses_a_changed_engine_policy(
    unpublished, generation, monkeypatch, original, resumed
):
    """An immutable generation cannot mix tensors from two preset engine policies."""
    store = unpublished
    monkeypatch.setenv("PS_ENGINES", original)

    def build_then_interrupt(*args, **kwargs):
        nightly.build_job(*args, **kwargs)
        raise _Interrupt()

    with pytest.raises(_Interrupt):
        nightly.run(store=store, now=NOW, build_fn=build_then_interrupt)
    meta_key = f"meta/{generation}/generation.json"
    original_meta = store.get(meta_key)
    tensor_keys = store.list(f"tensors/{generation}/")
    assert len(tensor_keys) == 1
    first_tensor = store.get(tensor_keys[0])
    tensor = json.loads(first_tensor)
    validate_tensor(tensor)
    assert tensor["engines"]["garch"]["status"] == (
        "ready" if "garch" in original else "unavailable"
    )
    models = {key: store.get(key) for key in store.list(f"models/{generation}/")}
    monkeypatch.setenv("PS_ENGINES", resumed)
    build = _FastBuild()
    with pytest.raises(BuildRefused) as caught:
        nightly.run(store=store, now=NOW, build_fn=build)
    assert caught.value.code == "engine_policy_mismatch"
    assert build.calls == []
    assert store.get(meta_key) == original_meta and store.get(tensor_keys[0]) == first_tensor
    assert store.list(f"tensors/{generation}/") == tensor_keys
    assert {key: store.get(key) for key in store.list(f"models/{generation}/")} == models
    assert not store.exists("meta/current.json")
    assert not store.exists(f"meta/{generation}/presets.json")


def test_a_build_that_fails_keeps_the_generation_unpublished_until_it_builds(
    unpublished, generation
):
    store = unpublished
    refusal = BuildRefused("window_unavailable", "the 10y window is unavailable")
    broken = _FastBuild(fail={"10y": refusal, "ew": RuntimeError("solver fault")})
    status = nightly.run(store=store, now=NOW, build_fn=broken)
    assert len(broken.calls) == 18  # one failure does not stop the other keys
    assert status["published"] is False and not store.exists("meta/current.json")
    assert not store.exists(f"meta/{generation}/presets.json")
    build_errors = [error for error in status["errors"] if error["step"] == "build"]
    assert [(e["preset"], e["lookback"]) for e in build_errors] == [
        ("guide2017", "10y"),
        ("guide2017", "ew"),
        ("tsp", "10y"),
        ("tsp", "ew"),
        ("research2003", "10y"),
        ("research2003", "ew"),
    ]
    assert build_errors[0]["error"].startswith("window_unavailable: ")
    assert build_errors[1]["error"] == "build_failed: RuntimeError: solver fault"
    assert {"step": "publish", "error": "not every preset tensor exists; not published"} in (
        status["errors"]
    )
    assert status["preset_tensors_built"] == {"guide2017": 4, "tsp": 4, "research2003": 4}
    assert status["error_count"] == len(status["errors"])
    fixed = _FastBuild()
    status = nightly.run(store=store, now=NOW, build_fn=fixed)
    assert len(fixed.calls) == 6 and status["published"] is True


def test_an_unexpected_failure_is_recorded_and_raised(unpublished, monkeypatch):
    def broken(*args, **kwargs):
        raise OSError("store unreachable")

    monkeypatch.setattr(nightly, "write_catalog", broken)
    with pytest.raises(OSError, match="store unreachable"):
        nightly.run(store=unpublished, now=NOW, build_fn=_FastBuild())
    status = store_mod.get_json(unpublished, "meta/status.json")
    assert status["finished"] is None and status["published"] is False
    assert status["errors"] == [{"step": "run", "error": "OSError: store unreachable"}]


def test_now_must_be_timezone_aware(unpublished):
    with pytest.raises(ValueError, match="timezone-aware"):
        nightly.run(store=unpublished, now=datetime(2026, 10, 13, 2, 0))


# -- no price fetch, and the publish gate (single price source plan, task P4.2) ------------------


def test_the_run_builds_and_publishes_from_the_store_with_no_provider_and_no_network(
    unpublished, generation, monkeypatch
):
    opened: list[tuple] = []

    def no_network(*args, **kwargs):
        opened.append(args)
        pytest.fail("the nightly opened a network socket")

    monkeypatch.setattr(socket, "socket", no_network)
    for name in ("TIINGO_API_KEY", "PS_NIGHTLY_PROVIDERS", "PS_FIXTURE_DIR"):
        monkeypatch.delenv(name, raising=False)
    build = _FastBuild()
    status = nightly.run(store=unpublished, now=NOW, build_fn=build)
    assert opened == []
    assert len(build.calls) == 18 and status["published"] is True
    assert store_mod.get_json(unpublished, "meta/current.json")["generation"] == generation
    assert status["errors"] == [] and status["gate"].startswith(
        "the lake run started at 2026-10-13T01:05:00+00:00, after the close of 2026-10-12"
    )


def _published_before(store) -> tuple[str, bytes]:
    """A previous generation published, as the site shows it before the run."""
    previous = "2026-10-09-0.1.0"
    _old_generation(store, previous)
    store_mod.put_json(store, "meta/current.json", {"generation": previous})
    return previous, store.get("meta/current.json")


def _refused(store, generation: str, pointer: bytes) -> dict:
    """One run that the gate refuses: nothing built, nothing published, the reason recorded."""
    build = _FastBuild()
    status = nightly.run(store=store, now=NOW, build_fn=build)
    assert build.calls == [] and status["published"] is False
    assert store.get("meta/current.json") == pointer
    assert store.list(f"tensors/{generation}/") == []
    assert store.list(f"meta/{generation}/") == []
    publish = [e for e in status["errors"] if e["step"] == "publish"]
    assert publish == [{"step": "publish", "error": status["gate"]}]
    assert store_mod.get_json(store, "meta/status.json") == status
    return status


def test_a_lake_run_from_before_the_close_publishes_nothing(unpublished, generation):
    store = unpublished
    _, pointer = _published_before(store)
    _lake_record(store, started_at=STARTED_BEFORE_CLOSE)
    status = _refused(store, generation, pointer)
    assert status["gate"] == (
        "the lake run started at 2026-10-12T19:30:00+00:00, not after the close of "
        "2026-10-12 at 2026-10-12T20:00:00+00:00: nothing is published"
    )


def test_an_older_vouched_date_publishes_nothing(unpublished, generation):
    store = unpublished
    _, pointer = _published_before(store)
    _lake_record(store, vouched=date(2026, 10, 9))
    status = _refused(store, generation, pointer)
    assert status["gate"] == (
        "the lake vouches prices through 2026-10-09, before 2026-10-12: nothing is published"
    )


def test_no_lake_record_publishes_nothing(unpublished, generation):
    store = unpublished
    store.delete(lake_mod.LAKE_KEY)
    _, pointer = _published_before(store)
    status = _refused(store, generation, pointer)
    assert status["gate"] == "no lake record in meta/lake.json: nothing is published"


def test_a_lake_record_without_started_at_publishes_nothing(unpublished, generation):
    store = unpublished
    _, pointer = _published_before(store)
    _lake_record(store, started_at=None)
    _refused(store, generation, pointer)


def test_a_started_at_stored_as_a_number_is_a_publish_refusal(unpublished, generation):
    store = unpublished
    _, pointer = _published_before(store)
    _lake_record(store)
    record = store_mod.get_json(store, lake_mod.LAKE_KEY)
    store_mod.put_json(store, lake_mod.LAKE_KEY, record | {"started_at": 1760317500})
    status = _refused(store, generation, pointer)
    assert "1760317500" in status["gate"]


def test_a_run_that_meets_both_publishes(unpublished, generation):
    store = unpublished
    previous, _ = _published_before(store)
    _lake_record(store, started_at=STARTED_BEFORE_CLOSE)
    _refused(store, generation, store.get("meta/current.json"))
    # The evening run of 2026-10-12 is synced: the next run publishes.
    _lake_record(store)
    status = nightly.run(store=store, now=NOW, build_fn=_FastBuild())
    assert status["published"] is True and status["errors"] == []
    assert store_mod.get_json(store, "meta/current.json")["generation"] == generation
    assert set(store.list(f"tensors/{generation}/")) == _expected_keys(generation)
    assert store_mod.get_json(store, "meta/previous.json") == {
        "current": generation,
        "previous": previous,
    }


def test_the_gate_is_not_asked_again_once_the_generation_is_published(unpublished, generation):
    """A rerun on a published generation builds nothing and refuses nothing, whatever the lake
    record says by then: what was published stays."""
    store = unpublished
    nightly.run(store=store, now=NOW, build_fn=_FastBuild())
    _lake_record(store, started_at=STARTED_BEFORE_CLOSE)
    status = nightly.run(store=store, now=NOW, build_fn=_FastBuild())
    assert status["published"] is True and status["errors"] == [] and status["gate"] is None


def test_the_entry_point_exits_1_when_the_gate_refuses(unpublished, generation, monkeypatch):
    monkeypatch.setenv("PS_STORE", "local")
    monkeypatch.setenv("PS_LOCAL_STORE_DIR", str(unpublished.root))
    monkeypatch.setenv("PS_FIXED_NOW", "2026-10-13T02:00:00-07:00")
    _lake_record(unpublished, started_at=STARTED_BEFORE_CLOSE)
    assert nightly.main() == 1
    assert not unpublished.exists("meta/current.json")
    assert store_mod.get_json(unpublished, "meta/status.json")["published"] is False


def _behind(store, symbol: str, sessions: int, d_g: date) -> date:
    """Cut ``symbol``'s record and entry back to the session ``sessions`` before ``d_g``."""
    day = session_back(d_g, sessions)
    record = store_mod.get_record(store, symbol)
    store_mod.put_record(store, symbol, record.loc[record["date"] <= pd.Timestamp(day)])
    catalog = manifest_mod.load_manifest(store)
    entry = catalog.symbols[symbol]
    entry.last_date = entry.adjusted_through = day
    manifest_mod.write_catalog(store, catalog, NOW)
    return day


def test_a_fund_four_sessions_late_stays_served_and_one_eleven_late_is_set_aside(unpublished, d_g):
    store = unpublished
    four = _behind(store, "BND", 4, d_g)
    eleven = _behind(store, "AGG", 11, d_g)
    assert (four, eleven) == (date(2026, 10, 6), date(2026, 9, 25))
    status = nightly.run(store=store, now=NOW, build_fn=_FastBuild())
    assert status["published"] is True
    catalog = manifest_mod.load_manifest(store).symbols
    assert (catalog["BND"].status, catalog["BND"].reason) == ("ok", None)
    assert (catalog["AGG"].status, catalog["AGG"].reason) == (
        "stale",
        "no data since 2026-09-25",
    )
    listed = {row["id"] for row in store_mod.get_json(store, "meta/symbols.json")["symbols"]}
    assert "BND" in listed and "AGG" not in listed


def test_pruning_never_touches_prices_or_archive(unpublished, generation):
    store = unpublished
    old, previous = "2026-10-08-0.1.0", "2026-10-09-0.1.0"
    _old_generation(store, old)
    _old_generation(store, previous)
    store_mod.put_json(store, "meta/current.json", {"generation": previous})
    # Keys that look like a generation's, but under the prices and the archive.
    store.put("archive/prices/VTI.seed+tiingo.parquet", b"old VTI")
    store.put(f"archive/{old}/VTI.parquet", b"an old generation's name, archived")
    store.put(f"prices/{old}/note.json", b"{}")
    kept = {key: store.get(key) for prefix in ("prices/", "archive/") for key in store.list(prefix)}
    assert len(kept) > 40
    status = nightly.run(store=store, now=NOW, build_fn=_FastBuild())
    assert status["published"] is True and status["pruned"] == [old]
    assert store.list(f"tensors/{old}/") == [] and store.list(f"models/{old}/") == []
    after = {
        key: store.get(key) for prefix in ("prices/", "archive/") for key in store.list(prefix)
    }
    assert after == kept


def test_a_sync_that_writes_the_catalog_during_the_nightlys_write_keeps_its_symbols_view(
    unpublished, d_g
):
    """The laptop sync writes the manifest and its view between the nightly's manifest write
    and the nightly's view write: the view left at the end is the sync's catalog, not the
    nightly's older one."""

    class SyncLandsInBetween(store_mod.LocalStore):
        landed = False

        def put(self, key, data):
            if key == manifest_mod.SYMBOLS_KEY and not self.landed:
                self.landed = True
                catalog = manifest_mod.load_manifest(self)
                vti = catalog.symbols["VTI"]
                catalog.symbols["NEWF"] = vti.model_copy(update={"name": "A new fund"})
                manifest_mod.write_catalog(self, catalog, NOW)
            super().put(key, data)

    store = SyncLandsInBetween(unpublished.root)
    nightly.write_catalog(store, d_g, NOW)
    assert store.landed
    listed = {row["id"] for row in store_mod.get_json(store, "meta/symbols.json")["symbols"]}
    assert "NEWF" in listed and "NEWF" in manifest_mod.load_manifest(store).symbols


def test_generations_are_ordered_by_date_then_version(tmp_path):
    store = store_mod.LocalStore(tmp_path)
    names = ["2026-10-09-0.1.0", "2026-10-12-0.2.0", "2026-10-12-0.10.0", "2026-10-08-0.1.0"]
    for name in names:
        _old_generation(store, name)
    store.put("meta/manifest.json", b"{}")
    store.put("tensors/not-a-generation/x/1y.json", b"{}")
    assert nightly.stored_generations(store) == [
        "2026-10-08-0.1.0",
        "2026-10-09-0.1.0",
        "2026-10-12-0.2.0",
        "2026-10-12-0.10.0",
    ]
    store_mod.put_json(
        store, "meta/previous.json", {"current": "2026-10-12-0.10.0", "previous": names[1]}
    )
    assert nightly.prune_generations(store, "2026-10-12-0.10.0") == [
        "2026-10-08-0.1.0",
        "2026-10-09-0.1.0",
    ]
    assert nightly.stored_generations(store) == ["2026-10-12-0.2.0", "2026-10-12-0.10.0"]
    assert store.exists("meta/manifest.json")
    assert store.exists("tensors/not-a-generation/x/1y.json")
    assert store.list("models/") == [
        f"models/{name}/{'cd' * 8}/{file}"
        for name in ("2026-10-12-0.10.0", "2026-10-12-0.2.0")
        for file in ("garch.json", "pool.npy")
    ]


def test_a_generation_left_only_as_models_is_found_and_pruned(tmp_path):
    """A run that stored a fit and died before any tensor still leaves its generation."""
    store = store_mod.LocalStore(tmp_path)
    current = "2026-10-12-0.3.0"
    _old_generation(store, current)
    store.put(f"models/2026-10-08-0.3.0/{'ef' * 8}/garch.json", b"{}")
    assert nightly.stored_generations(store) == ["2026-10-08-0.3.0", current]
    store_mod.put_json(store, "meta/previous.json", {"current": current, "previous": None})
    assert nightly.prune_generations(store, current) == ["2026-10-08-0.3.0"]
    assert store.list("models/2026-10-08-0.3.0/") == []
    assert len(store.list(f"models/{current}/")) == 2


def test_nothing_is_pruned_without_a_record_of_the_previous_generation(tmp_path):
    store = store_mod.LocalStore(tmp_path)
    for name in ("2026-10-08-0.1.0", "2026-10-09-0.1.0", "2026-10-12-0.1.0"):
        _old_generation(store, name)
    current = "2026-10-12-0.1.0"
    assert nightly.previous_generation(store, current) == (False, None)
    assert nightly.prune_generations(store, current) == []
    # A record written for a switch that never happened says nothing about this pointer.
    store_mod.put_json(
        store, "meta/previous.json", {"current": "2026-10-13-0.1.0", "previous": current}
    )
    assert nightly.prune_generations(store, current) == []
    store.put("meta/previous.json", b"[]")
    assert nightly.prune_generations(store, current) == []
    assert len(nightly.stored_generations(store)) == 3
    # The first generation ever has no previous one: everything older is left-over.
    store_mod.put_json(store, "meta/previous.json", {"current": current, "previous": None})
    assert nightly.previous_generation(store, current) == (True, None)
    assert nightly.prune_generations(store, current) == ["2026-10-08-0.1.0", "2026-10-09-0.1.0"]


def test_a_pinned_generation_is_never_pruned(tmp_path):
    store = store_mod.LocalStore(tmp_path)
    for name in ("2026-10-08-0.1.0", "2026-10-09-0.1.0", "2026-10-11-0.1.0", "2026-10-12-0.1.0"):
        _old_generation(store, name)
    current = "2026-10-12-0.1.0"
    store_mod.put_json(
        store, "meta/previous.json", {"current": current, "previous": "2026-10-11-0.1.0"}
    )
    store_mod.put_json(store, "meta/pinned.json", {"generations": ["2026-10-08-0.1.0"]})
    assert nightly.pinned_generations(store) == {"2026-10-08-0.1.0"}
    assert nightly.prune_generations(store, current) == ["2026-10-09-0.1.0"]
    assert len(store.list("models/2026-10-08-0.1.0/")) == 2  # a pin keeps its models
    assert store.list("models/2026-10-09-0.1.0/") == []
    assert nightly.stored_generations(store) == [
        "2026-10-08-0.1.0",
        "2026-10-11-0.1.0",
        "2026-10-12-0.1.0",
    ]


def test_an_unreadable_pin_file_prunes_nothing(tmp_path):
    store = store_mod.LocalStore(tmp_path)
    for name in ("2026-10-08-0.1.0", "2026-10-12-0.1.0"):
        _old_generation(store, name)
    current = "2026-10-12-0.1.0"
    store_mod.put_json(store, "meta/previous.json", {"current": current, "previous": None})
    bad = (b"not json", b"[]", b'{"generations": "2026-10-08-0.1.0"}', b'{"generations": [1]}')
    for body in bad:
        store.put("meta/pinned.json", body)
        assert nightly.pinned_generations(store) is None
        assert nightly.prune_generations(store, current) == []
    assert len(nightly.stored_generations(store)) == 2
    store.delete("meta/pinned.json")
    assert nightly.pinned_generations(store) == set()
    assert nightly.prune_generations(store, current) == ["2026-10-08-0.1.0"]


def test_an_abandoned_generation_is_not_mistaken_for_the_previous_one(unpublished, generation):
    """Published G1, a G2 that died half-built, then G3: visitors hold G1, so G1 is kept."""
    store = unpublished
    g1, g2 = "2026-10-08-0.1.0", "2026-10-09-0.1.0"
    _old_generation(store, g1)
    _old_generation(store, g2, complete=False)
    store_mod.put_json(store, "meta/current.json", {"generation": g1})
    status = nightly.run(store=store, now=NOW, build_fn=_FastBuild())
    assert status["published"] is True and status["pruned"] == [g2]
    assert nightly.stored_generations(store) == [g1, generation]
    assert store.exists(f"tensors/{g1}/{'ab' * 8}/5y.json")
    # Later runs of the same day leave the previous generation where it is.
    again = nightly.run(store=store, now=NOW, build_fn=_FastBuild())
    assert again["pruned"] == [] and nightly.stored_generations(store) == [g1, generation]


def test_first_publication_has_no_previous_generation(unpublished, generation):
    nightly.run(store=unpublished, now=NOW, build_fn=_FastBuild())
    assert store_mod.get_json(unpublished, "meta/previous.json") == {
        "current": generation,
        "previous": None,
    }


def test_entry_point_logs_a_failed_run_redacted_and_exits_1(
    unpublished, monkeypatch, caplog, capsys
):
    monkeypatch.setenv("PS_STORE", "local")
    monkeypatch.setenv("PS_LOCAL_STORE_DIR", str(unpublished.root))
    monkeypatch.setenv("CLOUDFLARE_R2_SECRET_ACCESS_KEY", "r2-secret-value-0123456789")

    def broken(*args, **kwargs):
        raise OSError("request signed with r2-secret-value-0123456789 was refused")

    monkeypatch.setattr(nightly, "write_catalog", broken)
    with caplog.at_level("ERROR"):
        assert nightly.main() == 1
    printed = capsys.readouterr()
    logged = caplog.text + printed.err + printed.out
    assert "nightly failed" in logged and "Traceback" in logged and "[redacted]" in logged
    assert "r2-secret-value-0123456789" not in logged
    stored = unpublished.get("meta/status.json").decode()
    assert "r2-secret-value-0123456789" not in stored and "[redacted]" in stored


def test_entry_point_publishes_real_tensors_offline(unpublished, generation, monkeypatch):
    """The local container run in process: no provider, no price key, a fixed clock, the real
    builder."""
    monkeypatch.setenv("PS_STORE", "local")
    monkeypatch.setenv("PS_LOCAL_STORE_DIR", str(unpublished.root))
    for name in ("PS_NIGHTLY_PROVIDERS", "PS_FIXTURE_DIR", "TIINGO_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PS_FIXED_NOW", "2026-10-13T02:00:00-07:00")
    monkeypatch.setenv("PS_CACHE_MAX_MB", "0.2")
    assert nightly.main() == 0
    store = unpublished
    assert store_mod.get_json(store, "meta/current.json")["generation"] == generation
    assert generation == f"2026-10-12-{ENGINE_VERSION}"
    for key in _expected_keys(generation):
        tensor = json.loads(store.get(key))
        validate_tensor(tensor)
        assert tensor["generation"] == generation and tensor["asof"] == "2026-10-12"
    guide = json.loads(store.get(sorted(k for k in _expected_keys(generation) if "/5y" in k)[0]))
    names = {guide["universe"]["name"], guide["universe"]["preset_id"]}
    assert names <= {
        "Example Portfolio",
        "guide2017",
        "TSP (G, F, C, S, I)",
        "tsp",
        "Example Portfolio 2",
        "research2003",
    }
    # a preset that comes with an allocation has it built in as the entered mix, in every view
    presets = {preset.id: preset for preset in preset_definitions()}
    for key in _expected_keys(generation):
        tensor = json.loads(store.get(key))
        held = presets[tensor["universe"]["preset_id"]].allocation
        if held is None:
            assert tensor["entered"] is None and tensor["universe"]["preset_id"] == "tsp"
            continue
        ids = [fund["id"] for fund in tensor["universe"]["funds"]]
        total = sum(held[fund] for fund in ids)
        expected = [held[fund] / total for fund in ids]
        assert tensor["entered"]["w"] == pytest.approx(expected, abs=1e-15)
        assert tensor["entered"]["set_aside"] == pytest.approx(1.0 - total / sum(held.values()))
        spread = tensor["entered"]["range"]
        assert spread["bad"] < spread["typical"] < spread["good"]
    status = store_mod.get_json(store, "meta/status.json")
    assert status["published"] is True and status["finished"]
    assert status["preset_tensors_built"] == {"guide2017": 6, "tsp": 6, "research2003": 6}
    # One volatility model per fund set: every view of a preset shares its fit (engines spec 7).
    shapes = {
        json.loads(store.get(key))["shape"]["sample_sha256"][:16]
        for key in _expected_keys(generation)
    }
    models = store.list(f"models/{generation}/")
    assert len(shapes) == 3 and {key.split("/")[2] for key in models} == shapes
    assert len(models) == 6  # a pool and its description each
    catalog = manifest_mod.load_manifest(store).symbols
    assert catalog["TSP-G"].status == "ok"
    cached = [p for p in Path(unpublished.root.parent / "cache").rglob("*") if p.is_file()]
    assert sum(p.stat().st_size for p in cached) <= 200_000
    assert nightly.main() == 0  # already published


def _only_the_research_preset(monkeypatch) -> None:
    """The presets the nightly sees: research2003 alone, to build one menu's tensors for real."""
    everything = presets_mod.load_presets()
    monkeypatch.setattr(
        presets_mod, "load_presets", lambda: [p for p in everything if p.id == "research2003"]
    )


def _set_wmt(store, *, served: bool) -> None:
    """WMT not served (a seed whose corporate actions are verified only through a day more
    than 10 sessions back: ``stale``), or served."""
    catalog = manifest_mod.load_manifest(store)
    entry = catalog.symbols["WMT"]
    assert entry.last_date is not None
    entry.source, entry.status = ("tiingo", "ok") if served else ("seed", "stale")
    entry.adjusted_through = entry.last_date if served else session_back(entry.last_date, 11)
    entry.reason = (
        None if served else f"corporate actions not yet verified after {entry.adjusted_through}"
    )
    manifest_mod.write_catalog(store, catalog, NOW)


def _add_session(store, symbols, day: Any) -> None:
    """What the laptop sync leaves after a lake run: each record gains the session ``day`` at
    its last close, and its catalog entry is current through it."""
    catalog = manifest_mod.load_manifest(store)
    for symbol in symbols:
        record = store_mod.get_record(store, symbol)
        last = record.iloc[-1]
        row = {
            "date": day,
            "close": float(last["close"]),
            "tr_index": float(last["tr_index"]),
            "div_cash": 0.0,
            "split_factor": 1.0,
        }
        record = pd.concat([record, pd.DataFrame([row])], ignore_index=True)
        store_mod.put_record(store, symbol, record)
        entry = catalog.symbols[symbol]
        entry.last_date = entry.adjusted_through = day.date()
    manifest_mod.write_catalog(store, catalog, NOW)


def test_a_preset_fund_the_catalog_does_not_serve_is_set_aside_and_the_run_still_publishes(
    unpublished, generation, monkeypatch
):
    """WMT is ``stale`` in the manifest: the nightly must not fail on it, and the next
    generation after it is served must use it (a published generation is never rewritten)."""
    store = unpublished
    _only_the_research_preset(monkeypatch)
    research = {p.id: p for p in preset_definitions()}["research2003"]
    uhash = universe_hash(preset_funds(research))
    _set_wmt(store, served=False)

    # Nothing fetches WMT, so it stays unserved with the catalog's reason.
    first = nightly.run(store=store, now=NOW)
    problems = [e for e in first["errors"] if e["step"] in ("build", "publish")]
    assert problems == [] and first["published"] is True
    assert first["preset_tensors_built"] == {"research2003": 6}
    assert store_mod.get_json(store, "meta/current.json")["generation"] == generation
    held = [fund for fund in research.funds if fund != "WMT"]
    for lookback in LOOKBACKS:
        tensor = json.loads(store.get(tensor_key(generation, uhash, lookback)))
        validate_tensor(tensor)
        universe = tensor["universe"]
        assert [fund["id"] for fund in universe["funds"]] == held, (lookback, universe["excluded"])
        assert [fund["id"] for fund in universe["excluded"]] == ["WMT"]
        assert universe["excluded"][0]["reason"].startswith("corporate actions not yet verified")
        assert universe["hash"] == uhash and universe["preset_id"] == "research2003"
        # its limit stays in the policy the hash covers; the view just has no use for it
        assert len(tensor["bounds"]["requested"]) == 18
        assert set(tensor["bounds"]["max"]) == {0.4, 0.1}
        # the share of the starting mix held in WMT is reported as set aside
        assert tensor["entered"]["set_aside"] == pytest.approx(0.0526)
    body = store_mod.get_json(store, f"meta/{generation}/presets.json")
    assert [preset["id"] for preset in body["presets"]] == ["research2003"]
    assert all(entry["status"] == "ready" for entry in body["presets"][0]["lookbacks"].values())
    wmt_put = next(fund for fund in body["presets"][0]["funds"] if fund["id"] == "WMT")
    assert wmt_put["name"] == "Walmart Inc"  # still named in the menu

    # The data is fixed: the next generation's tensors include WMT, under the same key hash.
    _set_wmt(store, served=True)
    later = NOW + timedelta(days=1)
    day = pd.Timestamp("2026-10-13")  # the new D_G: every fund of the menu has a session
    _add_session(store, research.funds, day)
    _lake_record(store, started_at="2026-10-14T01:05:00+00:00", symbols=("SPY",))
    second = nightly.run(store=store, now=later)
    assert second["published"] is True and second["generation"] != generation
    assert [e for e in second["errors"] if e["step"] in ("build", "publish")] == []
    for lookback in LOOKBACKS:
        tensor = json.loads(store.get(tensor_key(second["generation"], uhash, lookback)))
        assert [fund["id"] for fund in tensor["universe"]["funds"]] == list(research.funds)
        assert tensor["universe"]["excluded"] == []
        assert tensor["entered"]["set_aside"] == pytest.approx(0.0, abs=1e-12)
    # and the generation built while WMT was not served still serves it as it was built
    old = json.loads(store.get(tensor_key(generation, uhash, "5y")))
    assert [fund["id"] for fund in old["universe"]["excluded"]] == ["WMT"]


def test_every_preset_tensor_ends_on_the_generation_day_with_each_served_funds_close(
    unpublished, generation, d_g
):
    """The store holds the D_G session of every preset fund. The tensors are built from it,
    whatever tier the universe files put a fund in; WMT, not served (its stale seed record)
    and set aside, is not checked."""
    store = unpublished
    _set_wmt(store, served=False)
    funds = list(dict.fromkeys(fund for preset in preset_definitions() for fund in preset.funds))
    ends = {store_mod.get_record(store, fund)["date"].iloc[-1].date() for fund in funds}
    assert ends == {d_g}
    status = nightly.run(store=store, now=NOW)
    assert status["published"] is True and status["generation"] == generation
    excluded: set[str] = set()
    for key in _expected_keys(generation):
        tensor = json.loads(store.get(key))
        universe = tensor["universe"]
        assert tensor["lookback"]["end"] == d_g.isoformat(), (universe["preset_id"], key)
        unpriced = [fund["id"] for fund in universe["funds"] if fund["last_close"] is None]
        assert unpriced == [], (universe["preset_id"], key)
        excluded.update(fund["id"] for fund in universe["excluded"])
    assert excluded == {"WMT"}


@pytest.mark.parametrize(
    "env",
    [
        {"PS_STORE": "local", "PS_LOCAL_STORE_DIR": ""},
        {"PS_FIXED_NOW": "2026-10-13T02:00:00"},
        {"PS_FIXED_NOW": "tomorrow"},
        {"PS_ENGINES": "garch"},
        {"PS_ENGINES_CUSTOM": "replay,copula"},
    ],
)
def test_entry_point_refuses_a_bad_environment(unpublished, monkeypatch, capsys, env):
    monkeypatch.setenv("PS_STORE", "local")
    monkeypatch.setenv("PS_LOCAL_STORE_DIR", str(unpublished.root))
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    assert nightly.main() == 2
    assert "nightly not run" in capsys.readouterr().err
    assert not unpublished.exists("meta/status.json")


class _FailingPuts(_Recording):
    """R2 answering 500 InternalError, retries spent, on the chosen keys."""

    def __init__(self, inner, keys: set[str]):
        super().__init__(inner)
        self.failing = keys

    def put(self, key, data):
        if key in self.failing:
            from botocore.exceptions import ClientError

            raise ClientError(
                {
                    "Error": {"Code": "InternalError", "Message": "Please try again."},
                    "ResponseMetadata": {"HTTPStatusCode": 500},
                },
                "PutObject",
            )
        return super().put(key, data)


class _Tail(_NoData):
    """One new session of prices for the chosen symbols, nothing for the rest."""

    def __init__(self, name: str, rows: dict[str, tuple[Any, float]]):
        super().__init__(name)
        self.rows = rows

    def fetch_daily(self, symbol, start, end=None):
        self.calls.append(symbol)
        if symbol not in self.rows:
            return empty_frame()
        day, close = self.rows[symbol]
        return pd.DataFrame(
            {"close": [close], "adj_close": [close], "div_cash": [0.0], "split_factor": [1.0]},
            index=pd.DatetimeIndex([day], name="date"),
        )


def test_a_new_symbol_whose_record_write_fails_gets_no_entry(unpublished):
    store: Any = _FailingPuts(unpublished._inner, {"prices/NEWF.parquet"})
    rows = {"NEWF": (pd.Timestamp("2026-10-12"), 10.0)}
    report = download.RunReport()
    download.run(
        "catch-up",
        store=store,
        providers={"tiingo": _Tail("tiingo", rows)},
        clock=lambda: NOW,
        sleep=lambda seconds: None,
        symbols=["NEWF"],
        report=report,
    )
    assert report.exit_code == 1 and report.errors[0]["symbol"] == "NEWF"
    assert "NEWF" not in manifest_mod.load_manifest(store).symbols


def test_the_generation_records_the_engines_its_presets_compute(
    unpublished, generation, monkeypatch
):
    monkeypatch.setenv("PS_ENGINES", "replay")
    nightly.run(store=unpublished, now=NOW, build_fn=_FastBuild())
    meta = store_mod.get_json(unpublished, f"meta/{generation}/generation.json")
    assert meta["engines"] == ["replay"]
