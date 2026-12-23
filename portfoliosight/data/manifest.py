"""The mutable symbol catalog: ``meta/manifest.json`` and its view ``meta/symbols.json``."""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, SerializerFunctionWrapHandler, model_serializer

from portfoliosight.data import store as store_mod
from portfoliosight.data.calendar import session_back
from portfoliosight.data.refresh import as_date

logger = logging.getLogger(__name__)

MANIFEST_KEY = "meta/manifest.json"
SYMBOLS_KEY = "meta/symbols.json"
SERVED_WITHIN_SESSIONS = 10  # spec 2026-11-16 section 7.1

# Fixed reason templates of spec 5.6.
REASON_NO_DATA = "no data"
REASON_NO_DATA_SINCE = "no data since {date}"
REASON_UNVERIFIED = "corporate actions not yet verified after {date}"
_NOTED_RE = re.compile(r"^(.+); no data since \d{4}-\d{2}-\d{2}$")


class ManifestEntry(BaseModel):
    """One symbol of the catalog; dates serialize as ISO strings."""

    model_config = ConfigDict(extra="ignore")

    name: str
    kind: str  # etf | mutual_fund | stock | tsp
    tier: int
    income: bool = False
    source: str  # lake | tsp; an older entry keeps its retired label (spec 2026-11-16, 6)
    first_date: date | None = None
    last_date: date | None = None
    adjusted_through: date | None = None
    status: str  # ok | stale | unavailable (``pending``, from the old rule, is no longer given)
    reason: str | None = None
    fetched_at: str | None = None
    # True when a dividend or split row of the lake record dated after 2026-03-20 came from the
    # Yahoo Finance library (lake symbols only, spec 5.4); reviewed before public launch.
    relies_on_yfinance: bool = False
    # True when the lake prices this symbol from the Yahoo Finance library because Schwab has
    # none for it (owner-named, spec 2026-11-16 section 6). Written only when true.
    prices_from_yfinance: bool = False

    @model_serializer(mode="wrap")
    def _label_only_when_set(self, handler: SerializerFunctionWrapHandler) -> Any:
        data = handler(self)
        if isinstance(data, dict) and not self.prices_from_yfinance:
            data.pop("prices_from_yfinance", None)
        return data


class Manifest(BaseModel):
    symbols: dict[str, ManifestEntry] = {}

    def to_json(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


def unnamed(symbol: str, name: str | None) -> bool:
    """True when ``name`` is no name: empty, or only the ticker itself."""
    return name is None or not name.strip() or name.strip() == symbol


def keep_stored_names(manifest: Manifest, stored: Any) -> None:
    """Give an entry of ``manifest`` that has no name the name another writer stored for it.

    ``stored`` is the manifest document as read from the store; nothing else in it is taken.
    """
    rows = stored.get("symbols") if isinstance(stored, Mapping) else None
    if not isinstance(rows, Mapping):
        return
    names = {
        str(symbol): row["name"]
        for symbol, row in rows.items()
        if isinstance(row, Mapping) and isinstance(row.get("name"), str)
    }
    fill_names(manifest, names)


def fill_names(manifest: Manifest, names: Mapping[str, str]) -> list[str]:
    """Give each entry that has no name its name from ``names``; returns the symbols named.

    An entry that already has a name keeps it, and ``names`` that are no name are ignored.
    """
    named: list[str] = []
    for symbol, name in names.items():
        entry = manifest.symbols.get(symbol)
        if entry is not None and unnamed(symbol, entry.name) and not unnamed(symbol, name):
            entry.name = name.strip()
            named.append(symbol)
    return sorted(named)


def load_manifest(store: store_mod.Store) -> Manifest:
    """The stored manifest, or an empty one when the store has none yet."""
    try:
        return Manifest.model_validate(store_mod.get_json(store, MANIFEST_KEY))
    except KeyError:
        return Manifest()


def _field(entry: Any, name: str) -> Any:
    return entry.get(name) if isinstance(entry, Mapping) else getattr(entry, name, None)


def status_for(entry: Any, d_g: date) -> str:
    """The status the entry's dates give against ``d_g`` (spec 2026-11-16 sections 6 and 7.1).

    ``ok`` when prices and corporate actions both reach the session ``SERVED_WITHIN_SESSIONS``
    sessions before ``d_g``; ``stale`` when either is older; and ``unavailable`` when the entry
    has no data at all. The source plays no part: a seed record follows the same rule.
    """
    last = as_date(_field(entry, "last_date"))
    adjusted = as_date(_field(entry, "adjusted_through"))
    if last is None or adjusted is None:
        return "unavailable"
    floor = session_back(d_g, SERVED_WITHIN_SESSIONS)
    return "ok" if last >= floor and adjusted >= floor else "stale"


def no_data_since(day: date, note: str | None = None) -> str:
    """The "no data since {date}" reason of spec 5.6, after ``note`` when there is one."""
    since = REASON_NO_DATA_SINCE.format(date=day.isoformat())
    return f"{note}; {since}" if note else since


def reason_for(entry: ManifestEntry, status: str, d_g: date, note: str | None = None) -> str | None:
    """The fixed reason string that goes with a status, ``None`` for a served symbol.

    ``note`` is the universe's remark on a fund whose data has ended ("converted to an ETF"); it
    prefixes the "no data since" reason. Without one, a note already in the entry is kept.
    """
    if status == "ok":
        return None
    if entry.last_date is None or entry.adjusted_through is None:
        return REASON_NO_DATA
    floor = session_back(d_g, SERVED_WITHIN_SESSIONS)
    if status == "unavailable" or (status == "stale" and entry.last_date < floor):
        if note is None:
            kept = _NOTED_RE.match(entry.reason or "")
            note = kept.group(1) if kept else None
        return no_data_since(entry.last_date, note)
    return REASON_UNVERIFIED.format(date=entry.adjusted_through.isoformat())


def restatus(manifest: Manifest, d_g: date) -> None:
    """Recompute every entry's status against ``d_g``; ``unavailable`` entries are kept as is.

    A ``stale`` entry whose dates are inside the served rule was marked after a failed fetch
    (``mark_fetch_failed``); it stays ``stale`` until a fetch that succeeds settles it.
    """
    for entry in manifest.symbols.values():
        if entry.status == "unavailable":
            continue
        status = status_for(entry, d_g)
        if entry.status == "stale" and status == "ok":
            continue
        entry.status = status
        entry.reason = reason_for(entry, entry.status, d_g)


def mark_fetch_failed(entry: ManifestEntry, d_g: date, note: str | None = None) -> None:
    """A served entry whose due refresh failed is ``stale``, not served, until a fetch succeeds."""
    if entry.status == "ok":
        entry.status = "stale"
        entry.reason = reason_for(entry, "stale", d_g, note)


def symbols_view(manifest: Manifest, catalog_at: datetime) -> dict[str, Any]:
    """The body of ``GET /api/symbols`` (spec 6): the ``ok`` symbols only."""
    served = sorted(
        (symbol, entry) for symbol, entry in manifest.symbols.items() if entry.status == "ok"
    )
    return {
        "catalog_at": catalog_at.isoformat(),
        "tiers_served": sorted({entry.tier for _, entry in served}),
        "symbols": [
            {
                "id": symbol,
                "name": entry.name,
                "kind": entry.kind,
                "tier": entry.tier,
                "first_date": entry.first_date.isoformat() if entry.first_date else None,
            }
            for symbol, entry in served
        ],
    }


VIEW_ATTEMPTS = 5


def write_symbols_view(store: store_mod.Store, written: Any, catalog_at: datetime) -> None:
    """Write ``meta/symbols.json`` for ``written``, the manifest document just written, and
    again from the stored manifest while another writer changed it in between.

    Every writer of the catalog (the laptop sync, the nightly) writes its view this way, so the
    one that finishes last leaves the view of the manifest as stored then, whichever order their
    writes interleave in. After ``VIEW_ATTEMPTS`` rewrites the view is written once more from
    the last manifest read; if the manifest changed again by then, that view may be behind it
    until the next catalog write, and a warning says so.
    """
    for _ in range(VIEW_ATTEMPTS):
        view = symbols_view(Manifest.model_validate(written), catalog_at)
        store_mod.put_json(store, SYMBOLS_KEY, view)
        stored = store_mod.get_json(store, MANIFEST_KEY)
        if stored == written:
            return
        written = stored
    store_mod.put_json(
        store, SYMBOLS_KEY, symbols_view(Manifest.model_validate(written), catalog_at)
    )
    if store_mod.get_json(store, MANIFEST_KEY) != written:
        logger.warning(
            "meta/symbols.json may be behind meta/manifest.json: the manifest changed during "
            "each of %d view writes; the next catalog write rewrites it",
            VIEW_ATTEMPTS + 1,
        )


def write_catalog(store: store_mod.Store, manifest: Manifest, catalog_at: datetime) -> None:
    """Rewrite the manifest and the symbols view derived from it (each key replaced whole)."""
    store_mod.put_json(store, MANIFEST_KEY, manifest.to_json())
    store_mod.put_json(store, SYMBOLS_KEY, symbols_view(manifest, catalog_at))
