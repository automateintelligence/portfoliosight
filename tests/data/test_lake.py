"""The lake as a source: its status rule, its overlay, and the stores it is written through."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, time
from types import SimpleNamespace

import pytest
from botocore.exceptions import ClientError

from portfoliosight.data import lake as lake_mod
from portfoliosight.data import manifest as manifest_mod
from portfoliosight.data import store as store_mod
from portfoliosight.data import withheld as withheld_mod
from portfoliosight.data.calendar import session_back
from portfoliosight.data.store import LocalStore, R2Store
from tests.data.test_download import RECORD_START

D = date(2026, 3, 9)  # a Monday: D-10 sessions is Monday 2026-02-23


def _lake_entry(symbol: str = "AAPL", last: date = D, **over) -> lake_mod.LakeEntry:
    fields = {
        "name": symbol,
        "kind": "stock",
        "tier": 3,
        "source": "lake",
        "first_date": RECORD_START,
        "last_date": last,
        "adjusted_through": last,
        "status": "ok",
        "fetched_at": "2026-03-09T15:00:00+00:00",
        "relies_on_yfinance": True,
        "digest": "d" * 64,
    }
    fields.update(over)
    return lake_mod.LakeEntry(**fields)


@pytest.mark.parametrize(
    ("back", "expected"), [(0, "ok"), (10, "ok"), (11, "stale")], ids=["current", "edge", "behind"]
)
def test_a_lake_entry_follows_the_provider_date_rule(back, expected):
    day = session_back(D, back) if back else D
    entry = _lake_entry(last=day)
    assert manifest_mod.status_for(entry, D) == expected


def test_a_lake_entry_without_dates_is_unavailable():
    entry = _lake_entry(last_date=None, adjusted_through=None)
    assert manifest_mod.status_for(entry, D) == "unavailable"


def test_apply_lake_replaces_restatuses_and_keeps_what_it_does_not_hold():
    manifest = manifest_mod.Manifest(
        symbols={
            "AAPL": manifest_mod.ManifestEntry(
                name="AAPL", kind="stock", tier=3, source="seed", status="pending"
            ),
            "MSFT": manifest_mod.ManifestEntry(
                name="MSFT",
                kind="stock",
                tier=3,
                source="lake",
                last_date=D,
                adjusted_through=D,
                status="ok",
                relies_on_yfinance=True,
            ),
        }
    )
    behind = session_back(D, 11)
    overlay = lake_mod.LakeOverlay(
        generated_at="2026-03-09T13:50:00+00:00",
        symbols={"AAPL": _lake_entry(), "XOM": _lake_entry("XOM", behind, status="ok")},
    )
    released = lake_mod.apply_lake(manifest, overlay, D)
    assert released == ["MSFT"]
    assert manifest.symbols["AAPL"].source == "lake" and manifest.symbols["AAPL"].status == "ok"
    assert manifest.symbols["AAPL"].relies_on_yfinance is True
    assert "digest" not in manifest.to_json()["symbols"]["AAPL"]
    # The overlay's own status is recomputed against D_G.
    assert manifest.symbols["XOM"].status == "stale"
    # Not released (plan P2.2): MSFT stays the lake's, as it was.
    msft = manifest.symbols["MSFT"]
    assert (msft.source, msft.status) == ("lake", "ok")
    assert msft.reason is None
    assert msft.relies_on_yfinance is True  # its record still holds the lake's history


def test_update_json_rereads_when_another_writer_got_in_first(tmp_path):
    store = LocalStore(tmp_path)
    key = "meta/manifest.json"
    store_mod.put_json(store, key, {"symbols": {"A": 1}})
    seen: list[dict] = []

    def change(document):
        seen.append(dict(document["symbols"]))
        if len(seen) == 1:  # a blind write lands between this read and its write
            store_mod.put_json(store, key, {"symbols": {"A": 1, "NIGHTLY": 2}})
        return {"symbols": {**document["symbols"], "LAKE": 3}}

    store_mod.update_json(store, key, change)
    assert seen == [{"A": 1}, {"A": 1, "NIGHTLY": 2}]
    assert store_mod.get_json(store, key) == {"symbols": {"A": 1, "NIGHTLY": 2, "LAKE": 3}}


def test_update_json_gives_up_after_repeated_conflicts(tmp_path):
    store = LocalStore(tmp_path)
    key = "meta/x.json"
    counter = iter(range(100))

    def change(document):
        store_mod.put_json(store, key, {"n": next(counter)})
        return {"mine": True}

    with pytest.raises(store_mod.ConcurrentUpdate):
        store_mod.update_json(store, key, change, attempts=3)


def test_update_json_creates_an_absent_key_only_if_still_absent(tmp_path):
    store = LocalStore(tmp_path)
    assert store_mod.update_json(store, "meta/new.json", lambda doc: {"was": doc}) == {"was": None}
    assert not store.put_if("meta/new.json", b"{}", None)


class _Client:
    def __init__(self, refuse: int | None = None):
        self.refuse = refuse
        self.calls: list[dict] = []

    def put_object(self, **kwargs):
        self.calls.append(kwargs)
        if self.refuse:
            code = "PreconditionFailed" if self.refuse == 412 else "ConditionalRequestConflict"
            raise ClientError(
                {
                    "Error": {"Code": code},
                    "ResponseMetadata": {"HTTPStatusCode": self.refuse},
                },
                "PutObject",
            )

    def get_object(self, **kwargs):
        return {"Body": SimpleNamespace(read=lambda: b"{}"), "ETag": '"abc"'}


@pytest.mark.parametrize("status", [412, 409])
def test_r2_conditional_put_reports_a_refusal(status):
    client = _Client(refuse=status)
    assert R2Store("b", client).put_if("meta/manifest.json", b"{}", '"abc"') is False
    assert client.calls[0]["IfMatch"] == '"abc"'


def test_r2_conditional_put_of_an_absent_key_uses_if_none_match():
    client = _Client()
    store = R2Store("b", client)
    assert store.put_if("meta/lake.json", b"{}", None) is True
    assert client.calls[0]["IfNoneMatch"] == "*" and "IfMatch" not in client.calls[0]
    assert store.get_tagged("meta/lake.json") == (b"{}", '"abc"')


def test_overlay_round_trips_through_the_store(tmp_path):
    store = LocalStore(tmp_path)
    assert lake_mod.load_lake(store) == lake_mod.LakeOverlay()
    overlay = lake_mod.LakeOverlay(
        generated_at="2026-10-14T13:50:00+00:00",
        synced_at=datetime.combine(D, time(15), tzinfo=UTC).isoformat(),
        symbols={"AAPL": _lake_entry()},
    )
    store_mod.put_json(store, lake_mod.LAKE_KEY, overlay.to_json())
    assert lake_mod.load_lake(store) == overlay
    assert json.loads(store.get(lake_mod.LAKE_KEY))["symbols"]["AAPL"]["digest"] == "d" * 64


def test_started_at_round_trips_and_a_record_without_it_reads_as_none(tmp_path):
    store = LocalStore(tmp_path)
    overlay = lake_mod.LakeOverlay(
        generated_at="2026-10-15T01:35:00+00:00",
        started_at="2026-10-15T01:00:00.250000+00:00",
        vouched_through="2026-10-14",
        synced_at="2026-10-15T01:40:00+00:00",
        symbols={"AAPL": _lake_entry()},
    )
    store_mod.put_json(store, lake_mod.LAKE_KEY, overlay.to_json())
    loaded = lake_mod.load_lake(store)
    assert (loaded.started_at, loaded.vouched_through) == (
        "2026-10-15T01:00:00.250000+00:00",
        "2026-10-14",
    )
    older = {"generated_at": "2026-10-14T13:50:00+00:00", "symbols": {}}
    store_mod.put_json(store, lake_mod.LAKE_KEY, older)
    loaded = lake_mod.load_lake(store)
    assert loaded.started_at is None and loaded.vouched_through is None
    # A value that is not text is kept as its JSON text, for the gate to refuse.
    store_mod.put_json(store, lake_mod.LAKE_KEY, older | {"started_at": 5, "vouched_through": []})
    loaded = lake_mod.load_lake(store)
    assert (loaded.started_at, loaded.vouched_through) == ("5", "[]")


def _write_fundamentals(lake, files: dict[str, str]) -> None:
    folder = lake / lake_mod.FUNDAMENTALS_DIR
    folder.mkdir(parents=True, exist_ok=True)
    for symbol, text in files.items():
        (folder / f"{symbol}.json").write_text(text)


def test_lake_names_read_general_name_then_the_symbol_list(tmp_path):
    lake = tmp_path / "lake"
    _write_fundamentals(
        lake,
        {
            "AAPL": json.dumps({"General": {"Code": "AAPL", "Name": "  Apple Inc. "}}),
            "EMPTY": "",
            "BROKEN": '{"General": {"Name": "Cut',
            "STATIC": json.dumps({"static": {"sector": "Utilities"}}),
            "NONAME": json.dumps({"General": {"Code": "NONAME", "Name": "   "}}),
            "LISTED": json.dumps({"General": {"Code": "LISTED"}}),
            "TICK": json.dumps({"General": {"Name": "TICK"}}),
            "LIST": json.dumps([1, 2]),
        },
    )
    (lake / "symbols").mkdir()
    (lake / lake_mod.LISTING_FILE).write_text(
        "Code,Name,Country,Exchange,Currency,Type,Isin\n"
        "LISTED,Listed Holdings Corp,USA,NYSE,USD,Common Stock,US0000000001\n"
        "STATIC,IDACORP Inc,USA,NYSE,USD,Common Stock,US4511071064\n"
        "AAPL,Apple Inc,USA,NASDAQ,USD,Common Stock,US0378331005\n"
        "TWICE,Twice Fund A,USA,PINK,USD,FUND,\n"
        "TWICE,Twice Fund B,USA,NYSE,USD,ETF,\n"
        "ONLY,Only Listed ETF,USA,NYSE ARCA,USD,ETF,\n"
    )
    names = lake_mod.LakeNames(lake)
    assert names.name("AAPL") == "Apple Inc."  # the fundamentals file wins, issuer's case kept
    assert names.name("STATIC") == "IDACORP Inc"  # no General: the symbol list
    assert names.name("LISTED") == "Listed Holdings Corp"  # General without Name
    assert names.name("ONLY") == "Only Listed ETF"  # no fundamentals file
    for symbol in ("EMPTY", "BROKEN", "NONAME", "TICK", "LIST", "TWICE", "MISSING"):
        assert names.name(symbol) is None, symbol  # nothing usable, or a code listed twice


def test_lake_names_without_a_symbol_list_use_the_fundamentals_only(tmp_path):
    lake = tmp_path / "lake"
    _write_fundamentals(lake, {"C": json.dumps({"General": {"Name": "Citigroup Inc."}})})
    names = lake_mod.LakeNames(lake)
    assert names.listing == {}
    assert names.name("C") == "Citigroup Inc." and names.name("AAPL") is None


HELD_THROUGH = date(2026, 2, 20)
HELD_REASON = "price error under repair; no data since 2026-02-20"


def _held_entry(symbol: str = "CTVA", good_through: date = HELD_THROUGH) -> lake_mod.LakeEntry:
    """An overlay entry the sync wrote for a symbol on the owner's withheld list."""
    held = withheld_mod.Withheld(
        note="price error under repair", good_through=good_through, since=D
    )
    return _lake_entry(
        symbol,
        good_through,
        adjusted_through=None,
        status="unavailable",
        reason=held.reason(),
        digest="",
        withheld=held,
    )


def _served_ctva() -> manifest_mod.ManifestEntry:
    return manifest_mod.ManifestEntry(
        name="Corteva",
        kind="stock",
        tier=3,
        source="lake",
        last_date=D,
        adjusted_through=D,
        status="ok",
    )


def test_apply_lake_keeps_a_withheld_entry_unavailable_and_does_not_release_it():
    # The catalog still serves CTVA (the overlay was older, or a hand edit was undone).
    manifest = manifest_mod.Manifest(symbols={"CTVA": _served_ctva()})
    overlay = lake_mod.LakeOverlay(symbols={"CTVA": _held_entry()})
    assert lake_mod.apply_lake(manifest, overlay, D) == []
    ctva = manifest.symbols["CTVA"]
    assert (ctva.source, ctva.status, ctva.reason) == ("lake", "unavailable", HELD_REASON)
    assert "withheld" not in manifest.to_json()["symbols"]["CTVA"]
    # Applied again on a later day, as every catalog write does: still not served.
    lake_mod.apply_lake(manifest, overlay, date(2026, 3, 16))
    assert manifest.symbols["CTVA"].status == "unavailable"
    view = manifest_mod.symbols_view(manifest, datetime.combine(D, time(15), tzinfo=UTC))
    assert view["symbols"] == []


def test_restatus_keeps_a_withheld_entry_unavailable_with_its_reason():
    manifest = manifest_mod.Manifest(symbols={"CTVA": _served_ctva()})
    lake_mod.apply_lake(manifest, lake_mod.LakeOverlay(symbols={"CTVA": _held_entry()}), D)
    manifest_mod.restatus(manifest, D)
    ctva = manifest.symbols["CTVA"]
    assert (ctva.status, ctva.reason) == ("unavailable", HELD_REASON)


def test_a_withheld_symbol_the_overlay_drops_is_kept_unserved():
    """Off the list while the lake no longer vouches it: kept the lake's, not served."""
    manifest = manifest_mod.Manifest(symbols={"CTVA": _served_ctva()})
    lake_mod.apply_lake(manifest, lake_mod.LakeOverlay(symbols={"CTVA": _held_entry()}), D)
    assert lake_mod.apply_lake(manifest, lake_mod.LakeOverlay(), D) == ["CTVA"]
    ctva = manifest.symbols["CTVA"]
    assert (ctva.source, ctva.status) == ("lake", "unavailable")
    view = manifest_mod.symbols_view(manifest, datetime.combine(D, time(15), tzinfo=UTC))
    assert view["symbols"] == []


@pytest.mark.parametrize("good_through", [HELD_THROUGH, D], ids=["long-ago", "last-session"])
def test_a_writer_that_ignores_the_withheld_mark_still_does_not_serve_it(good_through):
    """A writer deployed before the withheld list drops the field it does not know and
    recomputes the status from the entry's dates: not served, however recent the cutoff."""
    overlay = lake_mod.LakeOverlay(symbols={"CTVA": _held_entry(good_through=good_through)})
    overlay = overlay.to_json()
    for entry in overlay["symbols"].values():
        entry.pop("withheld")
    manifest = manifest_mod.Manifest(symbols={"CTVA": _served_ctva()})
    lake_mod.apply_lake(manifest, lake_mod.LakeOverlay.model_validate(overlay), D)
    assert manifest.symbols["CTVA"].status != "ok"


def test_apply_lake_keeps_a_lake_entry_the_overlay_no_longer_holds():
    """Nothing is released to ``seed``: the entry stays the lake's, its status by its dates."""
    msft = manifest_mod.ManifestEntry(
        name="MSFT",
        kind="stock",
        tier=3,
        source="lake",
        last_date=session_back(D, 4),
        adjusted_through=session_back(D, 4),
        status="ok",
        relies_on_yfinance=True,
    )
    manifest = manifest_mod.Manifest(symbols={"MSFT": msft})
    lake_mod.apply_lake(manifest, lake_mod.LakeOverlay(symbols={}), D)
    kept = manifest.symbols["MSFT"]
    assert (kept.source, kept.last_date) == ("lake", session_back(D, 4))
    assert kept.relies_on_yfinance is True
