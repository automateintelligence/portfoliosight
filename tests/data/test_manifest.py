"""Manifest shape, the served rule and the symbols view (spec 5.2, 5.3; A-PS-07 rule legs)."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime

import pytest

from portfoliosight.data import manifest as manifest_mod
from portfoliosight.data.calendar import session_back
from portfoliosight.data.store import LocalStore

D = date(2026, 3, 9)  # a Monday: D-10 sessions is Monday 2026-02-23
ENTRY_KEYS = {
    "name",
    "kind",
    "tier",
    "income",
    "source",
    "first_date",
    "last_date",
    "adjusted_through",
    "status",
    "reason",
    "fetched_at",
    "relies_on_yfinance",
}


def _entry(**over) -> manifest_mod.ManifestEntry:
    base = {
        "name": "Fund",
        "kind": "etf",
        "tier": 2,
        "source": "tiingo",
        "first_date": date(2001, 5, 31),
        "last_date": D,
        "adjusted_through": D,
        "status": "ok",
        "fetched_at": "2026-03-10T10:00:00+00:00",
    }
    base.update(over)
    return manifest_mod.ManifestEntry(**base)


def test_manifest_serializes_to_the_pinned_shape():
    manifest = manifest_mod.Manifest(
        symbols={
            "VTI": _entry(),
            "GONE": _entry(
                first_date=None,
                last_date=None,
                adjusted_through=None,
                status="unavailable",
                reason="no data",
                fetched_at=None,
            ),
        }
    )
    doc = json.loads(json.dumps(manifest.to_json()))
    assert set(doc) == {"symbols"} and set(doc["symbols"]) == {"VTI", "GONE"}
    assert set(doc["symbols"]["VTI"]) == ENTRY_KEYS
    assert doc["symbols"]["VTI"]["first_date"] == "2001-05-31"
    assert doc["symbols"]["VTI"]["last_date"] == "2026-03-09"
    assert doc["symbols"]["VTI"]["income"] is False and doc["symbols"]["VTI"]["reason"] is None
    assert doc["symbols"]["GONE"]["last_date"] is None
    again = manifest_mod.Manifest.model_validate(doc)
    assert again == manifest
    tolerant = manifest_mod.Manifest.model_validate(
        {"symbols": {"X": {**doc["symbols"]["VTI"], "unknown_field": 1}}}
    )
    assert tolerant.symbols["X"].last_date == D


@pytest.mark.parametrize(
    ("last_back", "adjusted_back", "expected"),
    [
        (0, 0, "ok"),
        (10, 0, "ok"),
        (0, 10, "ok"),
        (10, 10, "ok"),
        (11, 0, "stale"),
        (0, 11, "stale"),
    ],
)
def test_served_rule_boundary(last_back, adjusted_back, expected):
    entry = _entry(
        last_date=session_back(D, last_back), adjusted_through=session_back(D, adjusted_back)
    )
    assert manifest_mod.status_for(entry, D) == expected
    as_dict = json.loads(json.dumps(entry.model_dump(mode="json")))
    assert manifest_mod.status_for(as_dict, D) == expected
    assert session_back(D, 10) == date(2026, 2, 23)


def test_seed_follows_the_date_rule_and_missing_dates_are_unavailable():
    seed = _entry(source="seed", status="pending", fetched_at=None)
    assert manifest_mod.status_for(seed, D) == "ok"
    assert manifest_mod.status_for(_entry(source="seed+tiingo"), D) == "ok"
    gone = _entry(last_date=None, adjusted_through=None, status="unavailable")
    assert manifest_mod.status_for(gone, D) == "unavailable"


def test_a_fund_is_served_for_ten_sessions_across_a_holiday_week():
    d_g = date(2026, 12, 2)
    assert session_back(d_g, 10) == date(2026, 11, 17)  # 2026-11-26 (Thanksgiving) is closed
    for source in ("tiingo", "lake", "seed"):
        for k in range(11):
            day = session_back(d_g, k)
            entry = _entry(source=source, last_date=day, adjusted_through=day)
            assert manifest_mod.status_for(entry, d_g) == "ok", (source, k)
        late = session_back(d_g, 11)
        assert late == date(2026, 11, 16)
        entry = _entry(source=source, last_date=late, adjusted_through=late)
        status = manifest_mod.status_for(entry, d_g)
        assert status == "stale", source
        assert manifest_mod.reason_for(entry, status, d_g) == "no data since 2026-11-16"
    # A seed record follows the same date rule and is never pending.
    seed = _entry(source="seed", status="pending", last_date=d_g, adjusted_through=d_g)
    assert manifest_mod.status_for(seed, d_g) == "ok"
    old_seed = seed.model_copy(update={"adjusted_through": date(2026, 11, 16)})
    assert manifest_mod.status_for(old_seed, d_g) == "stale"
    expected = "corporate actions not yet verified after 2026-11-16"
    assert manifest_mod.reason_for(old_seed, "stale", d_g) == expected


def test_reasons_use_the_fixed_templates():
    ok = _entry()
    assert manifest_mod.reason_for(ok, "ok", D) is None
    behind = _entry(last_date=date(2024, 10, 30), adjusted_through=date(2024, 10, 30))
    assert manifest_mod.reason_for(behind, "stale", D) == "no data since 2024-10-30"
    unverified = _entry(adjusted_through=date(2026, 2, 27))
    expected = "corporate actions not yet verified after 2026-02-27"
    assert manifest_mod.reason_for(unverified, "stale", D) == expected
    assert (
        manifest_mod.reason_for(
            _entry(source="seed", adjusted_through=date(2026, 2, 27)), "pending", D
        )
        == expected
    )
    assert manifest_mod.reason_for(behind, "unavailable", D) == "no data since 2024-10-30"
    noted = "converted to an ETF; no data since 2024-10-30"
    assert manifest_mod.reason_for(behind, "stale", D, "converted to an ETF") == noted
    # A note already in the entry survives a recompute that has no universe at hand.
    assert manifest_mod.reason_for(behind.model_copy(update={"reason": noted}), "stale", D) == noted
    assert manifest_mod.reason_for(_entry(reason=noted), "ok", D) is None
    empty = _entry(last_date=None, adjusted_through=None)
    assert manifest_mod.reason_for(empty, "unavailable", D) == "no data"


def test_restatus_moves_ok_to_stale_and_keeps_unavailable():
    manifest = manifest_mod.Manifest(
        symbols={
            "OK": _entry(),
            "LAG": _entry(last_date=session_back(D, 11), adjusted_through=session_back(D, 11)),
            "SEED": _entry(source="seed", status="pending", adjusted_through=date(2026, 2, 27)),
            "GONE": _entry(status="unavailable", reason="no data since 2026-03-09"),
            "FIENX": _entry(
                last_date=date(2024, 10, 30),
                adjusted_through=date(2024, 10, 30),
                status="stale",
                reason="converted to an ETF; no data since 2024-10-30",
            ),
        }
    )
    manifest_mod.restatus(manifest, D)
    got = {symbol: entry.status for symbol, entry in manifest.symbols.items()}
    assert got == {
        "OK": "ok",
        "LAG": "stale",
        "SEED": "ok",
        "GONE": "unavailable",
        "FIENX": "stale",
    }
    assert manifest.symbols["FIENX"].reason == "converted to an ETF; no data since 2024-10-30"
    assert manifest.symbols["LAG"].reason == "no data since 2026-02-20"
    assert manifest.symbols["SEED"].reason is None
    assert manifest.symbols["GONE"].reason == "no data since 2026-03-09"
    assert manifest.symbols["OK"].reason is None


def test_symbols_view_lists_exactly_the_ok_symbols(tmp_path):
    manifest = manifest_mod.Manifest(
        symbols={
            "VTI": _entry(name="Vanguard Total Stock Market ETF", tier=1),
            "TSP-G": _entry(name="G Fund", kind="tsp", tier=1, source="tsp"),
            "ZZZ": _entry(tier=3, kind="stock"),
            "LAG": _entry(status="stale", tier=2),
            "SEED": _entry(status="pending", source="seed", tier=2),
            "GONE": _entry(status="unavailable", tier=2),
        }
    )
    at = datetime(2026, 3, 10, 9, 0, tzinfo=UTC)
    view = manifest_mod.symbols_view(manifest, at)
    assert set(view) == {"catalog_at", "tiers_served", "symbols"}
    assert view["catalog_at"] == "2026-03-10T09:00:00+00:00"
    assert [row["id"] for row in view["symbols"]] == ["TSP-G", "VTI", "ZZZ"]
    assert view["tiers_served"] == [1, 3]
    assert view["symbols"][1] == {
        "id": "VTI",
        "name": "Vanguard Total Stock Market ETF",
        "kind": "etf",
        "tier": 1,
        "first_date": "2001-05-31",
    }

    store = LocalStore(tmp_path)
    assert manifest_mod.load_manifest(store).symbols == {}
    manifest_mod.write_catalog(store, manifest, at)
    assert store.list() == ["meta/manifest.json", "meta/symbols.json"]
    assert json.loads(store.get("meta/symbols.json")) == view
    assert json.loads(store.get("meta/manifest.json")) == manifest.to_json()
    assert manifest_mod.load_manifest(store) == manifest


def test_a_view_left_behind_by_a_manifest_that_keeps_changing_is_reported(tmp_path, caplog):
    """Another writer changes the manifest after every view write: the view is rewritten up to
    the limit, then once more, and a view that may still be behind is logged, not hidden."""
    at = datetime(2026, 3, 10, 9, 0, tzinfo=UTC)
    first = manifest_mod.Manifest(symbols={"VTI": _entry(tier=1)})

    class KeepsChanging(LocalStore):
        writes = 0

        def put(self, key, data):
            super().put(key, data)
            if key == manifest_mod.SYMBOLS_KEY:
                self.writes += 1
                changed = first.to_json()
                changed["symbols"][f"F{self.writes}"] = _entry(tier=2).model_dump(mode="json")
                super().put(manifest_mod.MANIFEST_KEY, json.dumps(changed).encode())

    store = KeepsChanging(tmp_path)
    with caplog.at_level("WARNING"):
        manifest_mod.write_symbols_view(store, first.to_json(), at)
    assert store.writes == manifest_mod.VIEW_ATTEMPTS + 1
    assert "meta/symbols.json may be behind meta/manifest.json" in caplog.text
    # The last view is the manifest read before the last write.
    listed = [row["id"] for row in json.loads(store.get(manifest_mod.SYMBOLS_KEY))["symbols"]]
    assert listed == [f"F{manifest_mod.VIEW_ATTEMPTS}", "VTI"]


def _named(name: str) -> manifest_mod.ManifestEntry:
    return manifest_mod.ManifestEntry(name=name, kind="stock", tier=3, source="tiingo", status="ok")


def test_unnamed_is_empty_or_the_ticker():
    assert manifest_mod.unnamed("C", None) and manifest_mod.unnamed("C", "")
    assert manifest_mod.unnamed("C", " C ") and manifest_mod.unnamed("C", "   ")
    assert not manifest_mod.unnamed("C", "Citigroup Inc.")


def test_fill_names_names_only_entries_without_one():
    manifest = manifest_mod.Manifest(
        symbols={
            "C": _named("C"),
            "VTI": _named("Vanguard Total Stock Market ETF"),
            "X": _named(""),
        }
    )
    named = manifest_mod.fill_names(
        manifest, {"C": " Citigroup Inc. ", "VTI": "Other", "X": "X", "ABSENT": "Absent Co"}
    )
    assert named == ["C"]
    assert manifest.symbols["C"].name == "Citigroup Inc."
    assert manifest.symbols["VTI"].name == "Vanguard Total Stock Market ETF"
    assert manifest.symbols["X"].name == "" and "ABSENT" not in manifest.symbols


def test_keep_stored_names_takes_names_only():
    manifest = manifest_mod.Manifest(symbols={"C": _named("C"), "N": _named("New Name")})
    stored = {
        "symbols": {
            "C": {"name": "Citigroup Inc.", "status": "stale"},
            "N": {"name": "Old Name"},
            "Z": {"name": "Not In Memory"},
            "BAD": "not an entry",
        }
    }
    manifest_mod.keep_stored_names(manifest, stored)
    assert manifest.symbols["C"].name == "Citigroup Inc." and manifest.symbols["C"].status == "ok"
    assert manifest.symbols["N"].name == "New Name" and set(manifest.symbols) == {"C", "N"}
    manifest_mod.keep_stored_names(manifest, None)  # nothing stored yet: nothing changes
