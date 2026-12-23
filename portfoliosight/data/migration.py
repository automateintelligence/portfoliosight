"""Moving a record to the lake without losing the old one (spec 2026-11-16 section 6).

Before the lake sync replaces a stored record that the lake did not write, it copies the old
bytes to ``archive/prices/{SYMBOL}.{old source}.parquet`` and reads them back (``archive_record``),
and writes a row of ``meta/migration.json`` that compares the two records (``compare_records``).
Nothing under ``archive/`` is ever overwritten or deleted, and nothing reads it for the site.

``meta/migration.json`` is ``{"rows": {SYMBOL: row}}``. It is checked whole by ``check_report``
before the sync writes anything: a key or value that is not one this module writes refuses the
whole document with its reason.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Mapping
from datetime import date, datetime
from typing import Any

import numpy as np
import pandas as pd

from portfoliosight.data import store as store_mod

MIGRATION_KEY = "meta/migration.json"
ARCHIVE_PREFIX = "archive/prices/"
OLD_SOURCES = frozenset({"tiingo", "seed+tiingo", "seed"})
# Every source a stored record can be archived under: the catalog's sources, and
# ``uncatalogued`` for a stored record without a catalog entry.
ARCHIVE_SOURCES = frozenset({*OLD_SOURCES, "tsp", "lake", "uncatalogued"})
STATES = frozenset({"archived", "moved"})
DIGEST_CHARS = 12

_SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,19}$")
_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DIGEST_RE = re.compile(f"^[0-9a-f]{{{DIGEST_CHARS}}}$")
COMPARISON_KEYS = (
    "old_first_date",
    "new_first_date",
    "overlap_start",
    "overlap_end",
    "growth_old",
    "growth_new",
    "largest_year_difference",
)
ROW_KEYS = frozenset(
    {"old_source", "state", "archive_key", "moved_at", "comparison_error", *COMPARISON_KEYS}
)
YEAR_KEYS = frozenset({"year", "old", "new"})


class ArchiveFailed(Exception):
    """The old record could not be archived and checked; the fund is not moved."""


class MigrationReportInvalid(ValueError):
    """``meta/migration.json`` holds something this module does not write; the message says what."""


def archive_key(symbol: str, old_source: str, digest: str | None = None) -> str:
    """``archive/prices/{SYMBOL}.{old_source}[.{digest}].parquet``; refuses a symbol or source
    that is not a plain ticker or source name, so no key can leave the archive prefix."""
    if not _SYMBOL_RE.match(symbol):
        raise ArchiveFailed(f"{symbol!r} is not a ticker the archive takes")
    if old_source not in ARCHIVE_SOURCES:
        raise ArchiveFailed(f"{symbol}: old source {old_source!r} is not one the archive takes")
    tail = f".{digest}" if digest is not None else ""
    return f"{ARCHIVE_PREFIX}{symbol}.{old_source}{tail}.parquet"


def _held(store: store_mod.Store, key: str) -> bytes | None:
    try:
        return store.get(key)
    except KeyError:
        return None


def archive_record(store: store_mod.Store, symbol: str, old_source: str, data: bytes) -> str:
    """Copy ``data`` into the archive and check the copy; returns the key that holds it.

    The plain key is used when it is absent or already holds these bytes; when it holds other
    bytes, the key carrying the first 12 hex digits of the bytes' sha256 is used instead. A key
    is written only while absent (a conditional write where the store has one), then read back
    and compared. Any store error, or a key that holds or reads back other bytes, raises
    ``ArchiveFailed``. Nothing is overwritten and nothing is deleted.
    """
    plain = archive_key(symbol, old_source)
    digest = hashlib.sha256(data).hexdigest()[:DIGEST_CHARS]
    try:
        key = plain
        held = _held(store, key)
        if held is not None and held != data:
            key = archive_key(symbol, old_source, digest)
            held = _held(store, key)
            if held is not None and held != data:
                raise ArchiveFailed(f"{key} already holds other bytes")
        if held is None:
            store_mod.put_if_absent(store, key, data)
        back = store.get(key)
    except ArchiveFailed:
        raise
    except (*store_mod.STORE_ERRORS, KeyError) as exc:
        raise ArchiveFailed(f"{symbol}: archive {plain}: {type(exc).__name__}: {exc}") from exc
    if back != data:
        raise ArchiveFailed(f"{key} reads back different from the record archived")
    return key


def _tr_series(record: pd.DataFrame, which: str) -> tuple[pd.DatetimeIndex, np.ndarray]:
    """The record's dates (sorted, normalized) and its ``tr_index`` values on them."""
    missing = [column for column in ("date", "tr_index") if column not in record.columns]
    if missing:
        raise ValueError(f"the {which} record lacks column(s) {missing}")
    days = pd.DatetimeIndex(pd.to_datetime(record["date"])).tz_localize(None).normalize()
    if days.has_duplicates:
        raise ValueError(f"the {which} record repeats a date")
    order = np.argsort(days.to_numpy())
    return days[order], record["tr_index"].to_numpy(dtype=float)[order]


def _iso(day: Any) -> str:
    return pd.Timestamp(day).date().isoformat()


def _year_returns(days: pd.DatetimeIndex, values: np.ndarray) -> dict[int, float]:
    """Each calendar year's return: from the last value before the year (its first value in the
    first year) to the year's last value."""
    out: dict[int, float] = {}
    years = np.asarray(days.year)
    previous: float | None = None
    for year in sorted(set(years.tolist())):
        inside = values[years == year]
        start = previous if previous is not None else float(inside[0])
        end = float(inside[-1])
        out[int(year)] = end / start - 1.0
        previous = end
    return out


def compare_records(old: pd.DataFrame, new: pd.DataFrame) -> dict[str, Any]:
    """The report's comparison of an old record with the lake's.

    First dates of each, the dates both cover with an index value (``overlap_start`` and
    ``overlap_end``, ``None`` when they share none), the growth of one dollar over those dates
    from each record's ``tr_index``, and the calendar year whose returns over those dates differ
    most (``{"year", "old", "new"}``, the earliest such year on a tie; ``None`` without shared
    dates). Raises ``ValueError`` for a record without ``date`` and ``tr_index``.
    """
    old_days, old_tr = _tr_series(old, "old")
    new_days, new_tr = _tr_series(new, "new")
    row: dict[str, Any] = {
        "old_first_date": _iso(old_days[0]) if len(old_days) else None,
        "new_first_date": _iso(new_days[0]) if len(new_days) else None,
        "overlap_start": None,
        "overlap_end": None,
        "growth_old": None,
        "growth_new": None,
        "largest_year_difference": None,
    }
    old_ok = np.isfinite(old_tr) & (old_tr > 0)
    new_ok = np.isfinite(new_tr) & (new_tr > 0)
    shared = pd.DatetimeIndex(old_days[old_ok].intersection(new_days[new_ok])).sort_values()
    if len(shared) == 0:
        return row
    old_s = old_tr[old_days.get_indexer(shared)]
    new_s = new_tr[new_days.get_indexer(shared)]
    row["overlap_start"] = _iso(shared[0])
    row["overlap_end"] = _iso(shared[-1])
    row["growth_old"] = float(old_s[-1] / old_s[0])
    row["growth_new"] = float(new_s[-1] / new_s[0])
    old_years, new_years = _year_returns(shared, old_s), _year_returns(shared, new_s)
    year = max(sorted(old_years), key=lambda y: abs(old_years[y] - new_years[y]))
    row["largest_year_difference"] = {
        "year": year,
        "old": old_years[year],
        "new": new_years[year],
    }
    return row


def _check_day(where: str, value: Any) -> None:
    if value is None:
        return
    try:
        if not (isinstance(value, str) and _DAY_RE.match(value)):
            raise ValueError
        date.fromisoformat(value)
    except ValueError:
        raise MigrationReportInvalid(
            f"{where} must be a YYYY-MM-DD date or null, not {value!r}"
        ) from None


def _check_moment(where: str, value: Any) -> None:
    try:
        if not isinstance(value, str):
            raise ValueError
        moment = datetime.fromisoformat(value)
    except ValueError:
        raise MigrationReportInvalid(f"{where} must be an ISO timestamp, not {value!r}") from None
    if moment.tzinfo is None:
        raise MigrationReportInvalid(f"{where} {value!r} carries no UTC offset")


def _is_archive_key(key: Any, symbol: str, source: str) -> bool:
    """``key`` is ``symbol``'s archive key for ``source``: plain, or with a 12-hex digest."""
    if not isinstance(key, str):
        return False
    if key == archive_key(symbol, source):
        return True
    head, tail = f"{ARCHIVE_PREFIX}{symbol}.{source}.", ".parquet"
    if not (key.startswith(head) and key.endswith(tail)):
        return False
    return bool(_DIGEST_RE.match(key[len(head) : -len(tail)]))


def _check_number(where: str, value: Any) -> None:
    if value is None:
        return
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise MigrationReportInvalid(f"{where} must be a finite number or null, not {value!r}")


def _check_row(symbol: str, row: Any) -> None:
    if not _SYMBOL_RE.match(symbol):
        raise MigrationReportInvalid(f"row key {symbol!r} is not a ticker")
    if not isinstance(row, dict):
        raise MigrationReportInvalid(f"{symbol}: the row must be an object")
    unknown = sorted(set(row) - ROW_KEYS)
    if unknown:
        raise MigrationReportInvalid(f"{symbol}: unknown key(s) {', '.join(unknown)}")
    source = row.get("old_source")
    if not isinstance(source, str) or source not in ARCHIVE_SOURCES:
        raise MigrationReportInvalid(f"{symbol}: old_source {source!r} is not an archive source")
    if not isinstance(row.get("state"), str) or row.get("state") not in STATES:
        state = row.get("state")
        raise MigrationReportInvalid(f"{symbol}: state {state!r} not in {sorted(STATES)}")
    key = row.get("archive_key")
    if not _is_archive_key(key, symbol, str(source)):
        raise MigrationReportInvalid(
            f"{symbol}: archive_key {key!r} is not this symbol's archive for {source}"
        )
    moved_at = row.get("moved_at")
    if row["state"] == "moved":
        _check_moment(f"{symbol}: moved_at", moved_at)
    if row["state"] == "archived" and moved_at is not None:
        raise MigrationReportInvalid(f"{symbol}: an archived row has no moved_at")
    error = row.get("comparison_error")
    present = [name for name in COMPARISON_KEYS if name in row]
    if error is not None:
        if not isinstance(error, str) or present:
            raise MigrationReportInvalid(f"{symbol}: comparison_error goes without a comparison")
        return
    if len(present) != len(COMPARISON_KEYS):
        missing = sorted(set(COMPARISON_KEYS) - set(present))
        raise MigrationReportInvalid(f"{symbol}: missing {', '.join(missing)}")
    for name in ("old_first_date", "new_first_date", "overlap_start", "overlap_end"):
        _check_day(f"{symbol}: {name}", row[name])
    for name in ("growth_old", "growth_new"):
        _check_number(f"{symbol}: {name}", row[name])
    year = row["largest_year_difference"]
    if year is None:
        return
    if not isinstance(year, dict) or set(year) != YEAR_KEYS:
        raise MigrationReportInvalid(f"{symbol}: largest_year_difference needs year, old, new")
    if isinstance(year["year"], bool) or not isinstance(year["year"], int):
        raise MigrationReportInvalid(f"{symbol}: largest_year_difference.year must be a year")
    _check_number(f"{symbol}: largest_year_difference.old", year["old"])
    _check_number(f"{symbol}: largest_year_difference.new", year["new"])


def _no_repeats(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise MigrationReportInvalid(f"{MIGRATION_KEY}: {key} is listed twice")
        out[key] = value
    return out


def check_report(document: Any) -> dict[str, dict[str, Any]]:
    """The rows of ``meta/migration.json`` (none when it does not exist yet), checked whole;
    ``MigrationReportInvalid`` names the first thing that is not allowed."""
    if document is None:
        return {}
    if not isinstance(document, dict) or set(document) != {"rows"}:
        raise MigrationReportInvalid(f"{MIGRATION_KEY} must be an object with only 'rows'")
    rows = document["rows"]
    if not isinstance(rows, dict):
        raise MigrationReportInvalid(f"{MIGRATION_KEY}: rows must be an object of symbol to row")
    for symbol, row in rows.items():
        _check_row(symbol, row)
    return rows


def read_report(store: store_mod.Store) -> dict[str, dict[str, Any]]:
    """The stored rows, checked whole (``MigrationReportInvalid``); none before the first move."""
    try:
        document = json.loads(store.get(MIGRATION_KEY), object_pairs_hook=_no_repeats)
    except KeyError:
        return {}
    except MigrationReportInvalid:
        raise
    except ValueError as exc:
        raise MigrationReportInvalid(f"{MIGRATION_KEY} is not JSON: {exc}") from None
    if document is None:
        raise MigrationReportInvalid(f"{MIGRATION_KEY} holds null, not a report")
    return check_report(document)


def write_rows(store: store_mod.Store, rows: Mapping[str, Mapping[str, Any]]) -> None:
    """Merge ``rows`` into ``meta/migration.json`` with a conditional read-modify-write; every row,
    the stored ones and the new ones, is checked before the document is written."""
    if not rows:
        return
    for symbol, row in rows.items():
        _check_row(symbol, dict(row))

    def change(document: Any) -> dict[str, Any]:
        merged = dict(check_report(document))
        merged.update({symbol: dict(row) for symbol, row in rows.items()})
        return {"rows": merged}

    store_mod.update_json(store, MIGRATION_KEY, change)
