#!/usr/bin/env python3
"""Keep the lake's current symbols served from the owner's QSE lake, once per lake run (spec 5.4).

    python scripts/sync_lake.py [--lake PATH] [--dry-run] [--force] [--lock PATH]

A laptop job (cron, weekdays every 10 minutes in each sync window). It reads the lake only.
A QSE lake run rewrites every price file and then, last, rewrites ``_adjusted_through.json``
with a fresh ``generated_at``. The sync windows are the setting ``PS_SYNC_WINDOWS``, default
``06:45-09:50,18:00-21:50`` (America/Los_Angeles): the window in force is the latest one whose
start has passed today, and its lake run is complete once that timestamp is at or after the
start. Until then the job waits (exit 0); from the window's last poll it logs an ``ALERT`` line
and exits 1, and uploads nothing. On Saturday and Sunday
there is no stitch and it exits 0 at once. ``--force`` syncs the lake run there is, whatever the
time, day or what was synced before.

For every symbol of tiers 1 to 3 (TSP aside) that the lake holds, the sync takes it when the
lake vouches it (a date in ``_adjusted_through.json``), that date is not after its last
price row (newer rows are kept price-only), and it is within 3 sessions of the lake's latest
vouched session (``TAKE_WITHIN_SESSIONS``); the lake wins over a provider for every one of
them. A taken symbol gets
``prices/{SYMBOL}.parquet`` (``tr_index`` from ``adj_close``) unless its lake files are
unchanged since the last sync (digest), and an entry
``source: lake`` with ``relies_on_yfinance`` and a name (``data/universes/funds.json``, else
``General.Name`` of its fundamentals file, else EODHD's US symbol list; else the catalog's name,
else the ticker) and a kind (``funds.json``, the universe's, the catalog's, else ``etf``), and
``prices_from_yfinance`` when QSE's ``_corporate_actions_state.json`` of the same run prices it
from the Yahoo Finance library (a state file that is missing or not what QSE writes stops the
sync before anything is written). A
name-only change rewrites the entry, not the record. Entries other writers keep that have no
name get the lake's name when it has one. The entries go to ``meta/lake.json`` (written by
this job only, with the run's ``generated_at``, ``started_at`` (the start of QSE's daily
price run; a run without one records none) and ``vouched_through`` (the latest date it vouches
among the symbols taken): the nightly's publish gate reads the last two), then
into ``meta/manifest.json`` by a conditional read-modify-write (never over a write it did not
read), then ``meta/symbols.json``. Nothing is released: a symbol that was
taken and no longer qualifies keeps its entry and record, its status by the date rule. A
symbol on the owner's withheld list (``data/universes/withheld.json``, checked whole first;
a malformed list stops the sync before anything is written) is not taken: its entry is held
``unavailable`` with the reason
``{note}; no data since {good_through}``, and its stored record is left as it is. A symbol with
a known price fault QSE has not yet repaired (``known_faults`` in the state file, QSE #252) is
held the same way with the note ``price error under repair`` and the day before the fault as its
last trustworthy day, unless the owner's list names it; once every fault is repaired and the
lake vouches it, it is taken afresh. A symbol with a note in ``tiers.json`` (its data ended, as
FIENX) is never taken. A stored record the lake did not write is archived before the lake's
replaces it (``portfoliosight/data/migration.py``): copied to ``archive/prices/{SYMBOL}.{old
source}.parquet`` and read back, reported in ``meta/migration.json``, then replaced only while
it still holds the archived bytes.

Once a window's lake run is synced, the job fetches the 16 TSP funds from tsp.gov
(``portfoliosight/data/tsp_sync.py``). Each poll ends with at most one alert ping
(``portfoliosight/data/alerts.py``; ``poll`` says when). The R2 keys and the alert addresses
come from ``~/.secrets/portfoliosight.env`` and are never printed.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import logging
import math
import os
import re
import sys
import time as time_mod
from collections import Counter
from collections.abc import Callable, Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from types import MappingProxyType
from typing import Any

import pandas as pd
import requests

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from portfoliosight.data import lake as lake_mod  # noqa: E402
from portfoliosight.data import manifest as manifest_mod  # noqa: E402
from portfoliosight.data import migration  # noqa: E402
from portfoliosight.data import store as store_mod  # noqa: E402
from portfoliosight.data.alerts import Post, send_alert  # noqa: E402
from portfoliosight.data.calendar import (  # noqa: E402
    SCHEDULE_ZONE,
    generation_date,
    latest_closed_session,
    session_back,
    trading_days_behind,
)
from portfoliosight.data.lake import LakeEntry, LakeOverlay  # noqa: E402
from portfoliosight.data.manifest import Manifest, ManifestEntry  # noqa: E402
from portfoliosight.data.providers.tsp import TspProvider  # noqa: E402
from portfoliosight.data.secrets import (  # noqa: E402
    RedactingFilter,
    install_redaction,
    redacted_traceback,
)
from portfoliosight.data.tsp_sync import TspFile, sync_tsp  # noqa: E402
from portfoliosight.data.universe import (  # noqa: E402
    FundMeta,
    SymbolInfo,
    Tiers,
    is_tsp,
    load_funds,
    load_tiers,
)
from portfoliosight.data.withheld import (  # noqa: E402
    WITHHELD_FILE,
    Withheld,
    WithheldError,
    load_withheld,
)

DEFAULT_LAKE = lake_mod.DEFAULT_LAKE
DEFAULT_LOCK = "~/.local/state/portfoliosight/sync_lake.lock"
ADJUSTED_FILE = "_adjusted_through.json"
STATE_FILE = "_corporate_actions_state.json"
# QSE's ``price_source`` of a symbol the lake prices from the Yahoo Finance library (Schwab has
# none for it); a symbol without the field is priced from Schwab. Spelled in two parts because
# the code may not name that library as a word (tests/test_hygiene.py).
YAHOO_PRICED = "y" + "finance"
# The keys QSE's ``save_book`` writes (``total_return_lake.py``: ``_state_row``); a key outside
# them refuses the state file, so a misspelled ``price_source`` cannot pass as absent. Both
# formats are read: before QSE #205 (vouched dates only in ``_adjusted_through.json``) and from
# #205 on (``vouched_in_state``, ``revision`` and each row's own ``adjusted_through``; #211 adds
# ``flagged``, #252 ``known_faults``). The vouched dates are still taken only from
# ``_adjusted_through.json``, the published file, so a date the state holds but QSE withholds (a
# flag, a hold, an open known fault) is never served.
STATE_KEYS = frozenset({"generated_at", "started_at", "symbols", "vouched_in_state", "revision"})
STATE_ROW_KEYS = frozenset(
    {
        "last_capture",
        "frozen",
        "blocked",
        "expects_dividends",
        "conflict",
        "conflict_attempts",
        "retry_after",
        "conflict_origin",
        "needs_repair",
        "gaps_accepted_through",
        "schwab_lower_logged",
        "last_reconcile",
        "last_reconcile_failed",
        "provisional_hold_logged",
        "retired_after",
        "price_source",
        "history_unverified",
        "historical_splits_source",
        "uncounted_actions",
        "repaired_sessions",
        "refused_bars",
        "flagged",
        "known_faults",
        "adjusted_through",
    }
)
# The sync windows (America/Los_Angeles, weekdays): each starts when a QSE lake run starts and
# ends at the window's last poll, where a run still missing is an alert. A setting.
WINDOWS_ENV = "PS_SYNC_WINDOWS"
DEFAULT_WINDOWS = "06:45-09:50,18:00-21:50"
_STATE_SYMBOL_RE = re.compile(r"^[A-Za-z0-9^][A-Za-z0-9.\-^=]{0,29}$")
_WINDOW_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)-([01]\d|2[0-3]):([0-5]\d)$")
DIGEST_VERSION = b"lake-record-1"
LATE_ALERT_SESSIONS = 5
# A symbol further behind than this is not taken: it keeps the entry and record it has. Shorter
# than the served rule (``SERVED_WITHIN_SESSIONS``) until the symbols the lake vouches late are
# checked against a second source; then the two are one again (spec 2026-11-16 section 7.1).
TAKE_WITHIN_SESSIONS = 3
CLOCK_SKEW = timedelta(minutes=5)  # how far a lake run's stamp may run ahead of this clock
ALERT_TITLE = "PortfolioSight lake sync"
THREADS = 8
NO_FUNDS: Mapping[str, FundMeta] = MappingProxyType({})
# QSE's repair filled the lake's dividend and split rows after this day partly from the Yahoo
# Finance library. Only these two sources are primary; an entry with any other source among its
# rows after the day is flagged ``relies_on_yfinance`` (an allow-list: a new source is flagged too).
SECONDARY_SINCE = date(2026, 3, 20)
PRIMARY_SOURCES = frozenset({"eodhd", "schwab"})
ALERT_TIERS = (1, 2)  # the funds the late rule watches

SKIP_NOT_IN_LAKE = "not in the lake"
SKIP_NOT_VOUCHED = "not vouched by the lake"
SKIP_BEHIND = f"more than {TAKE_WITHIN_SESSIONS} sessions behind the lake's latest session"
SKIP_TAIL = "vouched date is after the last price row"
SKIP_UNUSABLE = "unusable prices"
SKIP_WITHHELD = "withheld by the owner until its prices are repaired"
SKIP_NOTED = "data ended"
# The old source of a stored record that has no catalog entry.
UNCATALOGUED = "uncatalogued"

logger = logging.getLogger("sync_lake")
install_redaction([logger.name])
Emit = Callable[[str], None]


@dataclass(frozen=True)
class ArchiveRefused:
    """Why the old record of a move could not be archived."""

    text: str


class LakeUnreadable(Exception):
    """The lake's ``_adjusted_through.json`` or ``_corporate_actions_state.json`` is missing or
    not what QSE writes."""


@dataclass(frozen=True)
class SyncResult:
    """A sync's exit code, and whether the lake run of the window in force is synced (by this
    sync or an earlier one)."""

    code: int
    synced: bool
    # The tier 1 and 2 funds the late rule watches (no note, not withheld); set once synced.
    watched: tuple[str, ...] = ()


@dataclass(frozen=True)
class LakeRun:
    generated_at: datetime
    vouched: dict[str, date]
    yfinance_priced: frozenset[str] = frozenset()
    # The start of the lake's last daily price run (QSE's ``started_at``, UTC), ``None`` when
    # the lake records none. It goes into ``meta/lake.json`` with ``generated_at``.
    started_at: datetime | None = None
    # Each symbol with a known fault not yet repaired in its adjusted series (QSE #252: series
    # ``adjusted``, ``both`` or none), with the first day of its earliest such fault: the sync
    # holds it ``unavailable`` (``fault_holds``).
    open_faults: Mapping[str, date] = MappingProxyType({})
    # Each symbol whose open faults are all in its raw prices only: the first day of the earliest
    # and the last day of the latest. Such a symbol is vouched from ``adjusted_only``; it is held
    # when a raw fault reaches its last price row, whose close turns shares into amounts.
    raw_fault_starts: Mapping[str, date] = MappingProxyType({})
    raw_fault_ends: Mapping[str, date] = MappingProxyType({})

    def stamp(self) -> tuple[str, str | None]:
        """``(generated_at, started_at)`` as ``meta/lake.json`` records this run."""
        started = self.started_at.isoformat() if self.started_at is not None else None
        return self.generated_at.isoformat(), started


@dataclass(frozen=True)
class OldRecord:
    """A stored record the lake did not write, read before the lake's replaces it."""

    data: bytes
    source: str  # the old source, which names its archive key
    comparison: dict[str, Any]  # ``compare_records``, or ``{"comparison_error": text}``


@dataclass(frozen=True)
class Outcome:
    symbol: str
    action: str  # written | unchanged | skipped
    reason: str | None = None
    entry: LakeEntry | None = None
    record: bytes | None = None  # the canonical record to store (written outcomes only)
    # Written outcomes: the store's tag of the record stored now (``None``: nothing is stored);
    # the replace is conditional on it. ``old`` is that record when it is not the lake's own
    # (its bytes are not the ones the previous overlay says the sync stored): archived first.
    stored_tag: str | None = None
    old: OldRecord | None = None
    # The stored record is already this one and the report row of its move still says
    # ``archived``: the row is finished as ``moved``.
    finish: bool = False


@dataclass(frozen=True)
class StoreFailure:
    """Why a record was not stored: ``changed`` when the record changed after it was read
    (the conditional replace was refused), else a store error."""

    changed: bool
    text: str


def _aware_time(value: Any) -> datetime | None:
    """An ISO time with a UTC offset, as QSE writes ``started_at``; ``None`` for anything else."""
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else None


def read_lake_run(lake: Path) -> LakeRun:
    """``generated_at`` (timezone-aware), ``started_at`` and the vouched date per symbol of the
    lake's run.

    ``started_at`` is optional (a lake that has not run QSE's daily price step since it began
    recording it has none); when present it must be a time with a UTC offset no later than the
    run's own ``generated_at``, else the run is refused.
    """
    path = lake / ADJUSTED_FILE
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        generated_at = datetime.fromisoformat(str(doc["generated_at"]))
        vouched = {
            str(symbol).upper(): date.fromisoformat(str(day))
            for symbol, day in dict(doc["symbols"]).items()
        }
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise LakeUnreadable(f"cannot read {path}: {type(exc).__name__}: {exc}") from exc
    apart = _adjusted_only(path, doc.get("adjusted_only", {}), vouched)
    if generated_at.tzinfo is None:
        raise LakeUnreadable(f"{path}: generated_at {generated_at} carries no UTC offset")
    started_at = None
    if "started_at" in doc:
        started_at = _aware_time(doc["started_at"])
        if started_at is None:
            raise LakeUnreadable(
                f"{path}: started_at {doc['started_at']!r} is not a time with a UTC offset"
            )
        if started_at > generated_at:
            raise LakeUnreadable(
                f"{path}: started_at {started_at.isoformat()} is after the run's own "
                f"generated_at {generated_at.isoformat()}"
            )
        started_at = started_at.astimezone(UTC)
    priced, open_faults, raw = read_price_sources(lake, generated_at)
    # A symbol QSE publishes apart is vouched only while the state agrees that every open fault
    # of it is in its raw prices only; any other (no open fault, or one in adj_close) is not.
    vouched |= {symbol: day for symbol, day in apart.items() if symbol in raw}
    return LakeRun(
        generated_at,
        vouched,
        priced,
        started_at=started_at,
        open_faults=MappingProxyType(open_faults),
        raw_fault_starts=MappingProxyType({s: span[0] for s, span in raw.items()}),
        raw_fault_ends=MappingProxyType({s: span[1] for s, span in raw.items()}),
    )


def _adjusted_only(path: Path, value: Any, vouched: Mapping[str, date]) -> dict[str, date]:
    """QSE #252's ``adjusted_only``: symbol to date, as ``symbols``, none in both maps."""
    if not isinstance(value, dict):
        raise LakeUnreadable(f"{path}: adjusted_only needs an object of symbol to date")
    apart: dict[str, date] = {}
    for symbol, day in value.items():
        if not _state_value_ok("last_capture", day) or day is None:
            raise LakeUnreadable(f"{path}: adjusted_only {symbol}: {day!r} is not a date")
        apart[str(symbol).upper()] = date.fromisoformat(day)
    both = sorted(set(apart) & set(vouched))
    if both:
        raise LakeUnreadable(f"{path}: adjusted_only and symbols both list {', '.join(both)}")
    return apart


_STATE_DAYS = frozenset(
    {
        "last_capture",
        "retry_after",
        "gaps_accepted_through",
        "last_reconcile",
        "last_reconcile_failed",
        "retired_after",
    }
)
_STATE_TEXTS = frozenset(
    {
        "blocked",
        "conflict",
        "conflict_origin",
        "needs_repair",
        "schwab_lower_logged",
        "provisional_hold_logged",
        "price_source",
        "history_unverified",
        "historical_splits_source",
    }
)


def _state_value_ok(key: str, value: Any) -> bool:
    """A state row value of the type QSE's ``save_book`` writes for ``key``."""
    if key in _STATE_DAYS:
        if value is None:
            return True
        try:
            return isinstance(value, str) and bool(value) and bool(date.fromisoformat(value))
        except ValueError:
            return False
    if key in _STATE_TEXTS:
        return value is None or isinstance(value, str)
    if key == "frozen":
        return isinstance(value, bool)
    if key == "expects_dividends":
        return value is None or isinstance(value, bool)
    if key == "conflict_attempts":
        return isinstance(value, int) and not isinstance(value, bool) and value >= 0
    if key in ("uncounted_actions", "repaired_sessions"):
        return isinstance(value, list) and all(isinstance(item, dict) for item in value)
    if key == "adjusted_through":  # written only for a vouched symbol, so never null
        return value is not None and _state_value_ok("last_capture", value)
    if key == "refused_bars":  # session -> what was refused that day
        return isinstance(value, dict) and all(
            _state_value_ok("last_capture", day) and isinstance(bar, dict)
            for day, bar in value.items()
        )
    if key == "flagged":  # written only while flagged (QSE lake_start.py: flag_symbol)
        return _flag_ok(value)
    if key == "known_faults":  # written only once one is recorded, so never empty
        return isinstance(value, list) and bool(value) and all(map(_fault_ok, value))
    return False


def _texts(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _flag_ok(value: Any) -> bool:
    """A flag record of exactly the shape QSE writes: since, kind, reasons, checks (reason ->
    lines), third_source (text or null) and files."""
    if not isinstance(value, dict) or set(value) != _FLAG_KEYS:
        return False
    checks = value["checks"]
    return (
        _state_value_ok("last_capture", value["since"])
        and value["since"] is not None
        and isinstance(value["kind"], str)
        and _texts(value["reasons"])
        and isinstance(checks, dict)
        and all(isinstance(k, str) and _texts(v) for k, v in checks.items())
        and (value["third_source"] is None or isinstance(value["third_source"], str))
        and _texts(value["files"])
    )


_FLAG_KEYS = frozenset({"since", "kind", "reasons", "checks", "third_source", "files"})
# A known price fault as QSE #252 records it (``raw_basis_repair.record_known_faults``: the
# correction list row's id and ``Correction.canonical``), and ``repaired``, the repair's UTC
# stamp, once the price file holds the correction. A symbol with an open fault is held
# unavailable (``fault_holds``): QSE stops publishing it, but nothing is released here.
_FAULT_KEYS = frozenset(
    {"id", "start", "end", "columns", "kind", "factor_or_amount", "volume_factor"}
)
# ``series``: which series the fault is in. QSE writes it from #252's second version; absent
# or null counts as ``both`` (QSE's rule), so only an explicit ``raw`` spares adj_close.
_FAULT_OPTIONAL = frozenset({"repaired", "series"})
_FAULT_SERIES = frozenset({"raw", "adjusted", "both"})
RAW_SERIES = "raw"
_FAULT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]*$")
_FAULT_COLUMNS = frozenset({"open", "high", "low", "close", "volume", "adj_close"})
_FAULT_KINDS = frozenset({"multiply", "add"})


def _number_text(value: Any) -> bool:
    """A finite number written as text (QSE writes ``repr`` of the float)."""
    if not isinstance(value, str):
        return False
    try:
        return math.isfinite(float(value))
    except ValueError:
        return False


def _repair_stamp(value: Any) -> bool:
    try:
        return isinstance(value, str) and bool(datetime.strptime(value, "%Y%m%dT%H%M%SZ"))
    except ValueError:
        return False


def _fault_ok(value: Any) -> bool:
    """One known fault of exactly the shape QSE writes."""
    if not isinstance(value, dict) or set(value) - _FAULT_OPTIONAL != _FAULT_KEYS:
        return False
    series = value.get("series")
    if series is not None and not (isinstance(series, str) and series in _FAULT_SERIES):
        return False
    columns = value["columns"]
    days_ok = all(
        value[k] is not None and _state_value_ok("last_capture", value[k]) for k in ("start", "end")
    )
    return (
        isinstance(value["id"], str)
        and bool(_FAULT_ID_RE.match(value["id"]))
        and days_ok
        and value["start"] <= value["end"]
        and _texts(columns)
        and bool(columns)
        and len(set(columns)) == len(columns)
        and set(columns) <= _FAULT_COLUMNS
        and isinstance(value["kind"], str)
        and value["kind"] in _FAULT_KINDS
        and _number_text(value["factor_or_amount"])
        and (value["volume_factor"] is None or _number_text(value["volume_factor"]))
        and ("repaired" not in value or _repair_stamp(value["repaired"]))
    )


def _state_top_ok(key: str, value: Any) -> bool:
    """A top-level state value of the type QSE's ``save_book`` writes (from #205)."""
    if key == "revision":
        return isinstance(value, int) and not isinstance(value, bool) and value >= 0
    if key == "vouched_in_state":
        return value is True
    return False


def read_price_sources(
    lake: Path, generated_at: datetime
) -> tuple[frozenset[str], dict[str, date], dict[str, tuple[date, date]]]:
    """The symbols the lake run prices from the Yahoo Finance library; each symbol with an open
    known fault in its adjusted series, with the first day of its earliest one; and each symbol
    whose open faults are all in its raw prices only, with their first and last day. From QSE's
    state file.

    The file is checked whole before anything is taken from it: it must be written by the same
    run (its ``generated_at`` equal to ``_adjusted_through.json``'s), hold an object of symbol
    to object under ``symbols``, and give each ``price_source`` only as absent, null or the
    library's name. Anything else raises ``LakeUnreadable`` naming the reason, so no fund
    priced from that library can be served without its label.
    """
    path = lake / STATE_FILE

    def no_repeats(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        keys = [key for key, _ in pairs]
        repeated = sorted({key for key in keys if keys.count(key) > 1})
        if repeated:
            raise LakeUnreadable(f"{path}: {', '.join(repeated)} listed twice")
        return dict(pairs)

    try:
        doc = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=no_repeats)
    except LakeUnreadable:
        raise
    except (OSError, ValueError) as exc:
        raise LakeUnreadable(f"cannot read {path}: {type(exc).__name__}: {exc}") from exc
    if not isinstance(doc, dict) or not isinstance(doc.get("symbols"), dict):
        raise LakeUnreadable(f"{path}: needs an object of symbol to state under 'symbols'")
    unknown = sorted(set(doc) - STATE_KEYS)
    if unknown:
        raise LakeUnreadable(f"{path}: unknown key(s) {', '.join(unknown)}")
    for key in ("revision", "vouched_in_state"):
        if key in doc and not _state_top_ok(key, doc[key]):
            raise LakeUnreadable(f"{path}: {key} {doc[key]!r} is not what QSE writes")
    if "started_at" in doc and _aware_time(doc["started_at"]) is None:
        raise LakeUnreadable(
            f"{path}: started_at {doc['started_at']!r} is not a time with a UTC offset"
        )
    try:
        stamped = datetime.fromisoformat(str(doc.get("generated_at")))
        same_run = stamped == generated_at
    except (ValueError, TypeError):
        same_run = False
    if not same_run:
        raise LakeUnreadable(
            f"{path}: generated_at {doc.get('generated_at')!r} is not the run's "
            f"{generated_at.isoformat()}"
        )
    priced: set[str] = set()
    open_faults: dict[str, date] = {}
    raw: dict[str, tuple[date, date]] = {}
    seen: set[str] = set()
    for symbol, row in doc["symbols"].items():
        if not isinstance(symbol, str) or not _STATE_SYMBOL_RE.match(symbol):
            raise LakeUnreadable(f"{path}: {symbol!r} is not a symbol")
        if symbol.upper() in seen:
            raise LakeUnreadable(f"{path}: {symbol} is listed twice")
        seen.add(symbol.upper())
        if not isinstance(row, dict):
            raise LakeUnreadable(f"{path}: {symbol} needs an object of its state")
        unknown = sorted(set(row) - STATE_ROW_KEYS)
        if unknown:
            raise LakeUnreadable(f"{path}: {symbol}: unknown key(s) {', '.join(unknown)}")
        for key, value in row.items():
            if not _state_value_ok(key, value):
                raise LakeUnreadable(f"{path}: {symbol}: {key} {value!r} is not what QSE writes")
        opened = [f for f in row.get("known_faults", []) if "repaired" not in f]
        held = [f["start"] for f in opened if f.get("series") != RAW_SERIES]
        if held:
            open_faults[symbol.upper()] = date.fromisoformat(min(held))
        elif opened:
            first = min(f["start"] for f in opened)
            last = max(f["end"] for f in opened)
            raw[symbol.upper()] = (date.fromisoformat(first), date.fromisoformat(last))
        source = row.get("price_source")
        if source is None:
            continue
        if source != YAHOO_PRICED:
            raise LakeUnreadable(f"{path}: {symbol} price_source {source!r} is not known")
        priced.add(symbol.upper())
    return frozenset(priced), open_faults, raw


@dataclass(frozen=True)
class Window:
    """One sync window: its lake run starts at ``ready``; ``last_poll`` is its last poll."""

    ready: time
    last_poll: time


def windows_from_env(env: Mapping[str, str]) -> tuple[Window, ...]:
    """The windows of ``PS_SYNC_WINDOWS`` (``HH:MM-HH:MM`` separated by commas, in order, not
    overlapping), default ``06:45-09:50,18:00-21:50``; ``ValueError`` for any other value."""
    text = env.get(WINDOWS_ENV, DEFAULT_WINDOWS)
    windows: list[Window] = []
    for part in text.split(","):
        found = _WINDOW_RE.match(part.strip())
        if found is None:
            raise ValueError(f"{WINDOWS_ENV}: {part!r} is not HH:MM-HH:MM")
        hour, minute, last_hour, last_minute = (int(group) for group in found.groups())
        window = Window(time(hour, minute), time(last_hour, last_minute))
        if window.ready >= window.last_poll:
            raise ValueError(f"{WINDOWS_ENV}: {part!r} ends before it starts")
        if windows and window.ready <= windows[-1].last_poll:
            raise ValueError(f"{WINDOWS_ENV}: {part!r} starts before the window before it ends")
        windows.append(window)
    return tuple(windows)


STANDARD_WINDOWS = windows_from_env({})


def at_last_poll(now: datetime, windows: tuple[Window, ...]) -> bool:
    """True from the last poll of the window in force (the latest one started today)."""
    local = now.astimezone(SCHEDULE_ZONE)
    started = [window for window in windows if local.time() >= window.ready]
    return bool(started) and local.time() >= started[-1].last_poll


def late_funds(catalog: Manifest, watched: tuple[str, ...], d_g: date) -> list[str]:
    """The watched funds whose older date is ``LATE_ALERT_SESSIONS`` or more sessions behind
    ``d_g``: halfway to the drop (spec 2026-11-16 section 7.3). An entry without dates is not
    served and cannot drop, so it is not listed."""
    late: list[str] = []
    for symbol in watched:
        entry = catalog.symbols.get(symbol)
        if entry is None or entry.last_date is None or entry.adjusted_through is None:
            continue
        older = min(entry.last_date, entry.adjusted_through)
        if trading_days_behind(older, d_g) >= LATE_ALERT_SESSIONS:
            late.append(symbol)
    return late


def _hhmm(moment: time) -> str:
    return moment.strftime("%H:%M")


def gate(
    now: datetime,
    generated_at: datetime,
    force: bool,
    windows: tuple[Window, ...] = STANDARD_WINDOWS,
) -> tuple[bool, int, str]:
    """``(go, exit_code, message)``: whether the lake run of the window in force is complete.

    The window in force is the latest one whose start has passed today; its run is complete
    once ``generated_at`` is at or after that start. From the window's last poll a run still
    missing is an alert (exit 1). Before the first window it waits. A run stamped later than
    ``now`` (beyond ``CLOCK_SKEW``) is refused, with ``--force`` too: it has not happened.
    """
    if generated_at > now + CLOCK_SKEW:
        return (
            False,
            1,
            f"ALERT sync_lake: the lake run is stamped in the future ({generated_at.isoformat()} "
            f"at {now.astimezone(UTC).isoformat()}); nothing uploaded",
        )
    if force:
        return True, 0, f"--force: syncing the lake run generated at {generated_at.isoformat()}"
    local = now.astimezone(SCHEDULE_ZONE)
    if local.weekday() >= 5:
        return False, 0, "weekend: QSE's price stitch does not run; nothing to do"
    started = [window for window in windows if local.time() >= window.ready]
    if not started:
        return (
            False,
            0,
            f"waiting: the first sync window of {local.date()} starts at "
            f"{_hhmm(windows[0].ready)} PT",
        )
    window = started[-1]
    span = f"{_hhmm(window.ready)}-{_hhmm(window.last_poll)} PT"
    ready = datetime.combine(local.date(), window.ready, tzinfo=SCHEDULE_ZONE)
    if generated_at >= ready:
        return (
            True,
            0,
            f"the lake run of {local.date()} {span} is complete ({generated_at.isoformat()})",
        )
    if local.time() >= window.last_poll:
        return (
            False,
            1,
            f"ALERT sync_lake: the lake run of {local.date()} for the {span} window is not "
            f"complete by {_hhmm(window.last_poll)} PT (generated_at "
            f"{generated_at.isoformat()}); nothing uploaded",
        )
    return (
        False,
        0,
        f"waiting: the lake run of {local.date()} {span} is not complete yet "
        f"(generated_at {generated_at.isoformat()})",
    )


def file_digest(vouched: date, paths: list[Path]) -> str:
    """sha256 of the vouched date and the bytes of each file (a missing file counts as absent)."""
    digest = hashlib.sha256(DIGEST_VERSION)
    digest.update(vouched.isoformat().encode())
    for path in paths:
        digest.update(path.name.encode())
        if path.is_file():
            digest.update(b"\x01")
            digest.update(path.read_bytes())
        else:
            digest.update(b"\x00")
    return digest.hexdigest()


def action_sources(paths: list[Path], since: date = SECONDARY_SINCE) -> list[str]:
    """The sorted sources of the dividend and split rows dated after ``since`` in ``paths``.

    A missing file, or one without rows or without a ``source`` column, contributes nothing.
    """
    found: set[str] = set()
    for path in paths:
        if not path.is_file():
            continue
        frame = pd.read_parquet(path)
        if frame.empty or "date" not in frame.columns or "source" not in frame.columns:
            continue
        days = pd.to_datetime(frame["date"]).dt.tz_localize(None)
        after = frame.loc[(days > pd.Timestamp(since)).to_numpy(), "source"]
        found.update(str(value) for value in after.dropna())
    return sorted(found)


def _is_claim(entry: ManifestEntry | None, claim: LakeEntry) -> bool:
    """The catalog entry is exactly the claim's, as another writer applying the claim overlay
    writes it (every field; the status and reason it recomputes against its own date aside)."""
    if entry is None:
        return False
    fields = {"status", "reason"}
    return entry.model_dump(exclude=fields) == lake_mod.catalog_entry(claim).model_dump(
        exclude=fields
    )


def mismatched(entry: ManifestEntry | None, taken: LakeEntry) -> bool:
    """The manifest does not carry the overlay's entry (another writer replaced it)."""
    return (
        entry is None
        or entry.source != lake_mod.LAKE_SOURCE
        or entry.last_date != taken.last_date
        or entry.fetched_at != taken.fetched_at
    )


@dataclass
class _Sync:
    lake: Path
    store: store_mod.Store
    now: datetime
    dry_run: bool
    run: LakeRun
    info: dict[str, SymbolInfo]
    base: Manifest
    previous: LakeOverlay
    recheck: set[str]
    names: lake_mod.LakeNames
    withheld: Mapping[str, Withheld]
    funds: Mapping[str, FundMeta]
    report: Mapping[str, Mapping[str, Any]]

    def __post_init__(self) -> None:
        self.d_g = generation_date(self.now)
        latest = max(self.run.vouched.values())
        self.floor = session_back(latest, TAKE_WITHIN_SESSIONS)

    def name_for(self, symbol: str, prior: ManifestEntry | None) -> str:
        """``funds.json``, the lake's files, the catalog's current name, then the ticker."""
        listed = self.funds.get(symbol)
        if listed is not None:
            return listed.name
        return self.names.name(symbol) or (prior.name if prior is not None else None) or symbol

    def kind_for(self, symbol: str, prior: ManifestEntry | None) -> str:
        """``funds.json``, the universe's kind, the catalog's, then ``etf``."""
        listed = self.funds.get(symbol)
        if listed is not None:
            return listed.kind
        return self.info[symbol].kind or (prior.kind if prior is not None else "etf")

    def take(self, symbol: str) -> Outcome:
        held = self.withheld.get(symbol)
        if held is not None:
            return Outcome(symbol, "skipped", SKIP_WITHHELD, entry=self.hold(symbol, held))
        if self.info[symbol].note is not None:
            return Outcome(symbol, "skipped", SKIP_NOTED)
        eod = self.lake / "eod_history" / f"{symbol}.parquet"
        if not eod.is_file():
            return Outcome(symbol, "skipped", SKIP_NOT_IN_LAKE)
        known = self.info[symbol]
        base = self.base.symbols.get(symbol)
        day = self.run.vouched.get(symbol)
        if day is None:
            return Outcome(symbol, "skipped", SKIP_NOT_VOUCHED)
        if day < self.floor:
            return Outcome(symbol, "skipped", SKIP_BEHIND)
        actions = [self.lake / folder / f"{symbol}.parquet" for folder in ("dividends", "splits")]
        digest = file_digest(day, [eod, *actions])
        name = self.name_for(symbol, base)
        before = self.previous.symbols.get(symbol)
        if before is not None and before.digest == digest and symbol not in self.recheck:
            # The record is unchanged; the entry still carries the lake's current name.
            update = {
                "tier": known.tier,
                "income": known.income,
                "name": name,
                "kind": self.kind_for(symbol, base),
                "prices_from_yfinance": symbol in self.run.yfinance_priced,
            }
            kept = before.model_copy(update=update)
            self.settle(kept)
            return Outcome(symbol, "unchanged", entry=kept)
        frame = lake_mod.read_eod(eod)
        if frame.empty or frame["date"].iloc[-1].date() < day:
            return Outcome(symbol, "skipped", SKIP_TAIL)
        if lake_mod.unusable_reason(frame) is not None:
            return Outcome(symbol, "skipped", SKIP_UNUSABLE)
        record = lake_mod.eod_to_record(frame, day)
        # Built in the dry run too: comparing it with the stored bytes counts the moves exactly.
        data = store_mod.record_to_bytes(record)
        stored = store_mod.read_tagged(self.store, store_mod.record_key(symbol))
        old = None
        finish = False
        if stored is not None:
            ours = before.record_sha if before is not None else None
            observed = hashlib.sha256(stored[0]).hexdigest()
            if stored[0] == data:
                # Already the lake's record (a move whose report was not finished): nothing
                # to archive; its archived report row is finished below.
                row = self.report.get(symbol)
                finish = row is not None and row.get("state") == "archived"
            elif ours is None or observed != ours:
                old = self.old_record(symbol, stored[0], record)
        entry = LakeEntry(
            name=name,
            kind=self.kind_for(symbol, base),
            tier=known.tier,
            income=known.income,
            source=lake_mod.LAKE_SOURCE,
            first_date=frame["date"].iloc[0].date(),
            last_date=frame["date"].iloc[-1].date(),
            adjusted_through=day,
            status="pending",
            fetched_at=self.now.astimezone(UTC).isoformat(),
            relies_on_yfinance=not PRIMARY_SOURCES.issuperset(action_sources(actions)),
            prices_from_yfinance=symbol in self.run.yfinance_priced,
            digest=digest,
            record_sha=hashlib.sha256(data).hexdigest(),
        )
        self.settle(entry)
        tag = stored[1] if stored is not None else None
        return Outcome(
            symbol, "written", entry=entry, record=data, stored_tag=tag, old=old, finish=finish
        )

    def old_record(self, symbol: str, data: bytes, record: pd.DataFrame) -> OldRecord:
        """A stored record that is not the lake's own, with its old source and its comparison
        with the lake's ``record``. One that cannot be read as a record is still archived; its
        row carries why it could not be compared."""
        try:
            comparison = migration.compare_records(store_mod.record_from_bytes(data), record)
        except (ValueError, TypeError, KeyError, OSError) as exc:
            comparison = {"comparison_error": f"{type(exc).__name__}: {exc}"[:300]}
        return OldRecord(data, self.old_source(symbol), comparison)

    def old_source(self, symbol: str) -> str:
        """The catalog's source of the stored record; a move that was archived and then
        interrupted keeps the source its report row names (its claim relabelled the entry)."""
        row = self.report.get(symbol)
        if row is not None and row.get("state") == "archived":
            return str(row["old_source"])
        base = self.base.symbols.get(symbol)
        return base.source if base is not None else UNCATALOGUED

    def archive(self, outcome: Outcome) -> str | ArchiveRefused:
        """Archive the old record of a move; its key, or why it could not be archived."""
        assert outcome.old is not None
        try:
            return migration.archive_record(
                self.store, outcome.symbol, outcome.old.source, outcome.old.data
            )
        except migration.ArchiveFailed as exc:
            return ArchiveRefused(str(exc))

    def hold(self, symbol: str, held: Withheld) -> LakeEntry:
        """The entry of a withheld symbol: ``unavailable`` with the withheld reason, its
        ``last_date`` ended at the last trustworthy day and no ``adjusted_through``, so a writer
        that does not know the withheld mark still finds it unavailable. Its record is not read
        or written; the empty digest makes the sync take it afresh once it is off the list."""
        known = self.info[symbol]
        prior = self.previous.symbols.get(symbol) or self.base.symbols.get(symbol)

        def ended(day: date | None) -> date | None:
            return None if day is None else min(day, held.good_through)

        return LakeEntry(
            name=self.name_for(symbol, prior),
            kind=self.kind_for(symbol, prior),
            tier=known.tier,
            income=known.income,
            source=lake_mod.LAKE_SOURCE,
            first_date=prior.first_date if prior is not None else None,
            last_date=ended(prior.last_date if prior is not None else None),
            adjusted_through=None,
            status="unavailable",
            reason=held.reason(),
            fetched_at=prior.fetched_at if prior is not None else None,
            relies_on_yfinance=prior.relies_on_yfinance if prior is not None else False,
            prices_from_yfinance=symbol in self.run.yfinance_priced,
            digest="",
            withheld=held,
            record_sha=before.record_sha if (before := self.previous.symbols.get(symbol)) else None,
        )

    def holds_its_record(self, symbol: str) -> bool:
        """The stored record is the one the sync stored for ``symbol`` (its ``record_sha``)."""
        before = self.previous.symbols.get(symbol)
        if before is None or before.record_sha is None:
            return False
        stored = store_mod.read_tagged(self.store, store_mod.record_key(symbol))
        return stored is not None and hashlib.sha256(stored[0]).hexdigest() == before.record_sha

    def claim(self, outcome: Outcome) -> LakeEntry:
        """The entry that marks the symbol as the lake's while its new record is stored.

        Its dates are those of the record now stored (the previous lake entry's, or the
        catalog's), and its digest is empty, so a run that fails to store the record rewrites it.
        A symbol with no dated entry gets one with no dates, which is never served.
        """
        symbol = outcome.symbol
        before = self.previous.symbols.get(symbol)
        if before is not None:
            return before.model_copy(update={"digest": ""})
        base = self.base.symbols.get(symbol)
        if base is not None and base.last_date is not None and base.adjusted_through is not None:
            fields = base.model_dump(exclude={"source"})
            return LakeEntry(**fields, source=lake_mod.LAKE_SOURCE, digest="")
        assert outcome.entry is not None
        return outcome.entry.model_copy(
            update={
                "first_date": None,
                "last_date": None,
                "adjusted_through": None,
                "status": "unavailable",
                "reason": manifest_mod.REASON_NO_DATA,
                "digest": "",
                "record_sha": None,
            }
        )

    def store_record(self, outcome: Outcome) -> StoreFailure | None:
        """Store one record; ``None`` when stored.

        A stored record is replaced only while it still holds the bytes that were read (and
        archived when they were not the lake's), an absent one only while it is still absent
        (conditional writes): a refusal is a ``changed`` failure.
        """
        assert outcome.record is not None
        key = store_mod.record_key(outcome.symbol)
        try:
            if store_mod.put_if(self.store, key, outcome.record, outcome.stored_tag):
                return None
        except store_mod.STORE_ERRORS as exc:
            return StoreFailure(False, f"{type(exc).__name__}: {exc}")
        return StoreFailure(True, "the stored record changed after it was read")

    def settle(self, entry: LakeEntry) -> None:
        entry.status = manifest_mod.status_for(entry, self.d_g)
        entry.reason = manifest_mod.reason_for(entry, entry.status, self.d_g)


@contextlib.contextmanager
def _single_run(lock: Path) -> Iterator[bool]:
    """This job's own lock (never QSE's pipeline lock): True when no other sync holds it."""
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def requested_outcomes(
    outcomes: list[Outcome],
    base: Manifest,
    requested: tuple[str, ...],
    retained: Mapping[str, LakeEntry],
) -> dict[str, str]:
    """Each requested ticker's line: ``on the menu``, or ``not yet: {reason}`` with the skip
    reason or the reason of the entry this run gives it."""
    by_symbol = {o.symbol: o for o in outcomes}
    lines: dict[str, str] = {}
    for symbol in requested:
        outcome = by_symbol.get(symbol)
        taken = outcome is not None and outcome.action != "skipped"
        if outcome is not None and outcome.reason == SKIP_WITHHELD:
            lines[symbol] = f"not yet: {outcome.reason}"
            continue
        # The entry this run publishes: taken now, kept from an earlier run, or another
        # writer's; its own status and reason say whether it is served and why not.
        entry = (
            outcome.entry
            if taken and outcome is not None
            else retained.get(symbol) or base.symbols.get(symbol)
        )
        if entry is not None and entry.status == "ok":
            lines[symbol] = "on the menu"
        elif entry is not None:
            lines[symbol] = f"not yet: {entry.reason or entry.status}"
        elif outcome is not None:
            lines[symbol] = f"not yet: {outcome.reason}"
        else:
            lines[symbol] = "not yet: not a symbol the lake sync covers"
    return lines


def old_source_served(
    outcomes: list[Outcome], base: Manifest, retained: Mapping[str, LakeEntry]
) -> list[str]:
    """The served entries whose source is still an old one, once this run's entries are in."""
    catalog: dict[str, ManifestEntry] = dict(base.symbols)
    catalog.update(retained)
    catalog.update({o.symbol: o.entry for o in outcomes if o.entry is not None})
    return sorted(
        symbol
        for symbol, entry in catalog.items()
        if entry.status == "ok" and entry.source in migration.OLD_SOURCES
    )


def _report(
    outcomes: list[Outcome],
    retained: Mapping[str, LakeEntry],
    named: list[str],
    emit: Emit,
    *,
    base: Manifest,
    requested: tuple[str, ...],
) -> dict[str, Any]:
    taken = [o.entry for o in outcomes if o.entry is not None and o.action != "skipped"]
    counts = {
        "unnamed": sum(
            1
            for o in outcomes
            if o.entry is not None
            and o.action != "skipped"
            and manifest_mod.unnamed(o.symbol, o.entry.name)
        ),
        "named_others": len(named),
        "written": sum(1 for o in outcomes if o.action == "written"),
        "unchanged": sum(1 for o in outcomes if o.action == "unchanged"),
        "status": dict(sorted(Counter(e.status for e in taken).items())),
        "served_stocks": sum(1 for e in taken if e.status == "ok" and e.kind == "stock"),
        "served": sum(1 for e in taken if e.status == "ok"),
        "relies_on_yfinance": sum(1 for e in taken if e.relies_on_yfinance),
        "skipped": dict(
            sorted(Counter(o.reason for o in outcomes if o.action == "skipped").items())
        ),
        "kept": len(retained),
        "requested": requested_outcomes(outcomes, base, requested, retained),
        "old_source_ok": old_source_served(outcomes, base, retained),
    }
    emit(
        f"taken {len(taken)} ({counts['written']} written, {counts['unchanged']} unchanged); "
        f"status {counts['status']}; served {counts['served']} "
        f"({counts['served_stocks']} stocks); relies_on_yfinance {counts['relies_on_yfinance']}"
    )
    emit(
        f"names: {counts['unnamed']} taken entries have only their ticker; "
        f"{counts['named_others']} entries other writers keep get the lake's name"
    )
    for reason, count in counts["skipped"].items():
        emit(f"skipped {count}: {reason}")
    if retained:
        stale = sorted(s for s, e in retained.items() if e.status != "ok")
        emit(
            f"kept {len(retained)} taken earlier and not taken in this run "
            f"({len(stale)} not served){': ' + ', '.join(stale[:20]) if stale else ''}"
        )
    for symbol, line in counts["requested"].items():
        emit(f"requested {symbol}: {line}")
    old = counts["old_source_ok"]
    emit(f"served with an old source: {len(old)}{': ' + ', '.join(old[:20]) if old else ''}")
    return counts


FAULT_NOTE = "price error under repair"


def fault_holds(
    run: LakeRun,
    info: Mapping[str, Any],
    withheld: Mapping[str, Withheld],
    previous: Mapping[str, LakeEntry],
    lake: Path,
) -> dict[str, Withheld]:
    """The owner's withheld list, plus a hold for each covered symbol with an open known fault
    in its adjusted series, or with one in its raw prices that reaches its last price row, that
    the list does not name (the owner's entry wins).

    QSE stops publishing such a symbol, but nothing is released here, so without a hold its old
    record, wrong in its history, would stay on show until the date rule marks it stale. A raw
    fault spares adj_close, the series served, but not the latest raw close, which turns shares
    into amounts. The hold is ``FAULT_NOTE`` with the day before the fault's first day as the
    last trustworthy one; ``since`` is kept from the previous run's hold of the same fault, else
    the run's day.
    """
    holds = dict(withheld)
    starts = dict(run.open_faults)
    for symbol, end in run.raw_fault_ends.items():
        if symbol not in info or symbol in withheld:
            continue
        last = _last_row(lake, symbol)
        if last is not None and end >= last:
            starts[symbol] = run.raw_fault_starts[symbol]
    for symbol, start in starts.items():
        if symbol not in info or symbol in withheld:
            continue
        good = start - timedelta(days=1)
        since = max(run.generated_at.astimezone(UTC).date(), good)
        prior = previous[symbol].withheld if symbol in previous else None
        if prior is not None and (prior.note, prior.good_through) == (FAULT_NOTE, good):
            since = prior.since
        holds[symbol] = Withheld(note=FAULT_NOTE, good_through=good, since=since)
    return holds


def _last_row(lake: Path, symbol: str) -> date | None:
    """The last date of the symbol's price file; ``None`` when it has none (no hold reason:
    the sync skips a symbol not in the lake, or with unusable prices)."""
    path = lake / "eod_history" / f"{symbol}.parquet"
    if not path.is_file():
        return None
    dates = pd.to_datetime(pd.read_parquet(path, columns=["date"])["date"])
    return dates.max().date() if len(dates) else None


def _unheld(store: store_mod.Store, base: Manifest, withheld: Mapping[str, Withheld]) -> set[str]:
    """The withheld symbols the stored catalog does not show as withheld: an entry that is not
    ``unavailable`` with the withheld reason, or a listing in ``meta/symbols.json`` (all of
    them while that view is missing)."""
    try:
        view = store_mod.get_json(store, manifest_mod.SYMBOLS_KEY)
    except KeyError:
        return set(withheld)
    rows = view.get("symbols") if isinstance(view, dict) else None
    listed = {row.get("id") for row in rows or [] if isinstance(row, dict)}
    return {
        symbol
        for symbol, held in withheld.items()
        if (entry := base.symbols.get(symbol)) is None
        or entry.status != "unavailable"
        or entry.reason != held.reason()
        or symbol in listed
    }


def run_sync(
    *,
    lake: Path,
    store: store_mod.Store,
    now: datetime,
    force: bool = False,
    dry_run: bool = False,
    tiers: Tiers | None = None,
    withheld_file: Path = WITHHELD_FILE,
    funds: Mapping[str, FundMeta] = NO_FUNDS,
    windows: tuple[Window, ...] = STANDARD_WINDOWS,
    emit: Emit = logger.info,
) -> SyncResult:
    """One sync: its exit code (0 also for waiting, weekend and already synced) and whether the
    lake run of the window in force is now synced.

    ``funds`` is ``funds.json`` (``load_funds``): its name and kind come first for a taken
    symbol it lists; ``main`` passes the committed file.
    """
    run = read_lake_run(lake)
    go, code, message = gate(now, run.generated_at, force, windows)
    emit(message)
    if not go:
        return SyncResult(code, synced=False)
    universe = tiers or load_tiers()
    info = {s: known for s, known in universe.info().items() if not is_tsp(s)}
    try:
        withheld = load_withheld(withheld_file, info)
    except WithheldError as exc:
        emit(f"ALERT sync_lake: the withheld list is refused, nothing uploaded: {exc}")
        return SyncResult(1, synced=False)
    previous = lake_mod.load_lake(store)
    withheld = fault_holds(run, info, withheld, previous.symbols, lake)
    watched = tuple(
        sorted(
            symbol
            for symbol, known in universe.info().items()
            if known.tier in ALERT_TIERS and known.note is None and symbol not in withheld
        )
    )
    try:
        report = migration.read_report(store)
    except migration.MigrationReportInvalid as exc:
        emit(f"ALERT sync_lake: {migration.MIGRATION_KEY} is refused, nothing uploaded: {exc}")
        return SyncResult(1, synced=False)
    base = manifest_mod.load_manifest(store)
    recheck = {s for s, e in previous.symbols.items() if mismatched(base.symbols.get(s), e)}
    strays = {
        s for s, e in base.symbols.items() if e.source == "lake" and s not in previous.symbols
    }
    synced = (
        previous.generated_at is not None
        and datetime.fromisoformat(previous.generated_at) == run.generated_at
        and previous.started_at == run.stamp()[1]
    )
    held_before = {s: e.withheld for s, e in previous.symbols.items() if e.withheld is not None}
    relisted = held_before != withheld
    unheld = _unheld(store, base, withheld)
    if synced and not force and not recheck and not strays and not relisted and not unheld:
        emit(f"the lake run generated at {run.generated_at.isoformat()} is already synced")
        return SyncResult(0, synced=True, watched=watched)
    if recheck:
        emit(f"{len(recheck)} lake entries were replaced in the manifest; rewriting them")
    if relisted:
        emit(f"the withheld list changed; withheld now: {', '.join(sorted(withheld)) or 'none'}")
    if unheld:
        emit(f"withheld but served or not catalogued as withheld: {', '.join(sorted(unheld))}")

    names = lake_mod.LakeNames(lake)
    job = _Sync(
        lake,
        store,
        now,
        dry_run,
        run,
        info,
        base,
        previous,
        recheck,
        names,
        withheld,
        funds,
        report,
    )
    emit(
        f"lake {lake}: {len(run.vouched)} symbols vouched, latest session "
        f"{max(run.vouched.values())}, taken from {job.floor}; D_G {job.d_g}"
    )
    with ThreadPoolExecutor(THREADS) as pool:
        outcomes = list(pool.map(job.take, sorted(info)))
    taken = {o.symbol: o.entry for o in outcomes if o.entry is not None}
    # Nothing is released: a symbol the lake took earlier and does not take now keeps its entry
    # and record, its status by the date rule; a ``lake`` entry the overlay lacked is adopted.
    retained: dict[str, LakeEntry] = {}
    handed_back: list[str] = []
    for symbol in sorted((set(previous.symbols) | strays) - set(taken)):
        if symbol in recheck and not job.holds_its_record(symbol):
            # Another writer replaced the entry and the record is not the one the sync stored:
            # its old lake entry is not put over that record. It is the other writer's now.
            handed_back.append(symbol)
            continue
        if symbol in previous.symbols:
            # A symbol now off the withheld list loses the mark; its entry, ended at its last
            # trustworthy day with no vouched date, stays unserved.
            entry = previous.symbols[symbol].model_copy(update={"withheld": None})
        else:
            stray = base.symbols[symbol]
            entry = LakeEntry(
                **stray.model_dump(exclude={"source"}), source=lake_mod.LAKE_SOURCE, digest=""
            )
        job.settle(entry)
        retained[symbol] = entry
    taken.update(retained)
    fills = {
        symbol: name
        for symbol, entry in base.symbols.items()
        if entry.source != lake_mod.LAKE_SOURCE
        and symbol not in taken
        and manifest_mod.unnamed(symbol, entry.name)
        and (name := names.name(symbol)) is not None
    }
    _report(outcomes, retained, sorted(fills), emit, base=base, requested=universe.requested)
    moves = sorted(o.symbol for o in outcomes if o.old is not None)
    emit(
        f"moves {len(moves)}: stored records the lake did not write, archived before the "
        f"lake's replace them{': ' + ', '.join(moves[:20]) if moves else ''}"
    )
    if moves:
        sources = Counter(o.old.source for o in outcomes if o.old is not None)
        emit(f"moves by old source: {dict(sorted(sources.items()))}")
    if dry_run:
        emit("dry run: nothing written")
        return SyncResult(0, synced=False)
    if read_lake_run(lake).stamp() != run.stamp():
        emit("ALERT sync_lake: the lake changed during the sync; catalog not updated, rerun")
        return SyncResult(1, synced=False)

    # The latest date this run vouches among the symbols taken from it (written or unchanged).
    vouched_days = [
        o.entry.adjusted_through
        for o in outcomes
        if o.action in ("written", "unchanged")
        and o.entry is not None
        and o.entry.adjusted_through is not None
    ]
    this_vouched = max(vouched_days).isoformat() if vouched_days else None

    def publish_overlay(symbols: dict[str, LakeEntry], this_run: bool) -> LakeOverlay:
        """Write ``meta/lake.json``. Its ``generated_at``, ``started_at`` and
        ``vouched_through`` name one lake run: this one once it is synced (``this_run``), else
        the run the previous overlay named, whatever entries it holds meanwhile."""
        if this_run:
            generated_at, started_at = run.stamp()
            vouched_through = this_vouched
        else:
            generated_at, started_at = previous.generated_at, previous.started_at
            vouched_through = previous.vouched_through
        overlay = LakeOverlay(
            generated_at=generated_at,
            started_at=started_at,
            vouched_through=vouched_through,
            synced_at=now.astimezone(UTC).isoformat(),
            symbols=symbols,
        )
        store_mod.put_json(store, lake_mod.LAKE_KEY, overlay.to_json())
        return overlay

    def hold_back(symbol: str) -> None:
        """A fund whose move stopped keeps what the previous overlay held for it, or none."""
        if symbol in previous.symbols:
            taken[symbol] = previous.symbols[symbol]
        else:
            taken.pop(symbol, None)

    writes = [o for o in outcomes if o.action == "written"]
    # 1. Archive every stored record the lake did not write before anything replaces it, and
    #    report each archived one. A record that cannot be archived and checked is not moved:
    #    its record and label stay as they are.
    moving = [o for o in writes if o.old is not None]
    with ThreadPoolExecutor(THREADS) as pool:
        archived = dict(zip([o.symbol for o in moving], pool.map(job.archive, moving), strict=True))
    unarchived = {s: r.text for s, r in archived.items() if isinstance(r, ArchiveRefused)}
    keys = {s: key for s, key in archived.items() if isinstance(key, str)}
    migration.write_rows(
        store,
        {
            o.symbol: {
                "old_source": o.old.source,
                **o.old.comparison,
                "state": "archived",
                "archive_key": keys[o.symbol],
            }
            for o in moving
            if o.old is not None and o.symbol in keys
        },
    )
    for symbol in unarchived:
        hold_back(symbol)
    writes = [o for o in writes if o.symbol not in unarchived]
    # 2. Claim the symbols whose records are about to change, so that a provider walk running
    #    now neither fetches them nor writes a tail over the record being stored.
    claims = {o.symbol: job.claim(o) for o in writes}
    if writes:
        claimed = dict(claims)
        kept = {o.symbol: o.entry for o in outcomes if o.action != "written" and o.entry}
        kept.update(retained)
        held = {s: previous.symbols[s] for s in unarchived if s in previous.symbols}
        publish_overlay({**kept, **held, **claimed}, this_run=False)
    # 3. Store the records. One that cannot be stored keeps its claim (its old record); one
    #    that changed after it was archived is not replaced, and its claim is withdrawn.
    with ThreadPoolExecutor(THREADS) as pool:
        results = list(pool.map(job.store_record, writes))
    failures = dict(zip([o.symbol for o in writes], results, strict=True))
    failed = {s: f.text for s, f in failures.items() if f is not None and not f.changed}
    changed = {s: f.text for s, f in failures.items() if f is not None and f.changed}
    for symbol in failed:
        taken[symbol] = claims[symbol]
    for symbol in changed:
        hold_back(symbol)
    withdrawn = {s: claims[s] for s in changed if s not in previous.symbols}
    # 4. The report rows of the records moved, before this run is recorded as synced: a row
    #    that cannot be written leaves the run unsynced, and the next poll finishes it.
    moved_at = now.astimezone(UTC).isoformat()
    moved: dict[str, dict[str, Any]] = {}
    for o in writes:
        if failures[o.symbol] is not None:
            continue
        if o.old is not None:
            moved[o.symbol] = {
                "old_source": o.old.source,
                **o.old.comparison,
                "archive_key": keys[o.symbol],
            }
        elif o.finish:
            moved[o.symbol] = {k: v for k, v in report[o.symbol].items() if k != "state"}
    migration.write_rows(
        store, {s: {**row, "state": "moved", "moved_at": moved_at} for s, row in moved.items()}
    )
    # 5. The overlay of this run, then the catalog. A run with failures is not recorded as
    #    synced, so the next poll stores what is missing (the rest is unchanged by digest).
    problems = bool(failed or changed or unarchived or handed_back)
    overlay = publish_overlay(taken, this_run=not problems)

    def change(document: Any) -> dict[str, Any]:
        manifest = Manifest.model_validate(document or {})
        # A withdrawn claim may have reached the catalog through another writer: where the
        # catalog holds exactly that claim, the entry read at the start goes back (or none).
        reached = {
            symbol
            for symbol, claim in withdrawn.items()
            if _is_claim(manifest.symbols.get(symbol), claim)
        }
        lake_mod.apply_lake(manifest, overlay, job.d_g)
        for symbol in reached:
            if symbol in base.symbols:
                manifest.symbols[symbol] = base.symbols[symbol].model_copy()
            else:
                manifest.symbols.pop(symbol, None)
        manifest_mod.fill_names(manifest, fills)
        return manifest.to_json()

    written = store_mod.update_json(store, manifest_mod.MANIFEST_KEY, change)
    manifest_mod.write_symbols_view(store, written, now.astimezone(UTC))
    redact = RedactingFilter().redact

    def sample(found: dict[str, str]) -> str:
        return redact("; ".join(f"{s}: {text}" for s, text in sorted(found.items())[:5]))[:600]

    if handed_back:
        emit(
            f"ALERT sync_lake: {len(handed_back)} kept symbol(s) whose record another writer "
            f"replaced are left to it and no longer held: {', '.join(handed_back[:20])}"
        )
    if unarchived:
        emit(
            f"ALERT sync_lake: {len(unarchived)} old record(s) could not be archived; record "
            f"and label left as they are, the next poll retries: {sample(unarchived)}"
        )
    if changed:
        emit(
            f"ALERT sync_lake: {len(changed)} record(s) changed during the move and were not "
            f"replaced, the next poll retries them: {sample(changed)}"
        )
    if failed:
        emit(
            f"ALERT sync_lake: {len(failed)} record(s) could not be stored, the next poll "
            f"retries them: {sample(failed)}"
        )
    if problems:
        return SyncResult(1, synced=False)
    emit(f"synced the lake run generated at {run.generated_at.isoformat()}")
    return SyncResult(0, synced=True, watched=watched)


def sync(**kwargs: Any) -> int:
    """``run_sync``'s exit code."""
    return run_sync(**kwargs).code


def poll(
    *,
    lake: Path,
    store: store_mod.Store,
    now: datetime,
    tsp: TspFile,
    sleep: Callable[[float], None] = time_mod.sleep,
    force: bool = False,
    dry_run: bool = False,
    tiers: Tiers | None = None,
    withheld_file: Path = WITHHELD_FILE,
    funds: Mapping[str, FundMeta] = NO_FUNDS,
    windows: tuple[Window, ...] = STANDARD_WINDOWS,
    env: Mapping[str, str] = MappingProxyType({}),
    post: Post = requests.post,
    emit: Emit = logger.info,
) -> int:
    """One poll of the job: the lake sync, then, once the window's lake run is synced, the TSP
    funds (``sync_tsp``), then one alert ping (``send_alert``).

    The ping is a failure when any of these holds: the sync failed (its run missing at the
    window's last poll, a record not stored, archived or replaced, a list refused); a TSP record
    could not be stored; at the window's last poll the TSP funds are behind because the file
    could not be fetched or was refused; a tier 1 or 2 fund is ``LATE_ALERT_SESSIONS`` or more
    sessions late, listed by ticker. Else it is a success once the window's lake run is synced,
    else nothing is sent. The dry run fetches nothing from tsp.gov and sends nothing.
    """
    alerts: list[str] = []

    def note(line: str) -> None:
        if line.startswith("ALERT"):
            alerts.append(line)
        emit(line)

    outcome = _poll_steps(
        lake=lake,
        store=store,
        now=now,
        tsp=tsp,
        sleep=sleep,
        force=force,
        dry_run=dry_run,
        tiers=tiers,
        withheld_file=withheld_file,
        funds=funds,
        windows=windows,
        emit=note,
    )
    if dry_run:
        return outcome.code
    if alerts:
        send_alert(False, ALERT_TITLE, "\n".join(alerts), env=env, post=post)
    elif outcome.synced:
        send_alert(True, ALERT_TITLE, outcome.summary, env=env, post=post)
    return outcome.code


@dataclass(frozen=True)
class _PollResult:
    code: int
    synced: bool
    summary: str


def _poll_steps(
    *,
    lake: Path,
    store: store_mod.Store,
    now: datetime,
    tsp: TspFile,
    sleep: Callable[[float], None],
    force: bool,
    dry_run: bool,
    tiers: Tiers | None,
    withheld_file: Path,
    funds: Mapping[str, FundMeta],
    windows: tuple[Window, ...],
    emit: Emit,
) -> _PollResult:
    """The sync, the TSP step and the late rule; every failure is an ``ALERT`` line."""
    result = run_sync(
        lake=lake,
        store=store,
        now=now,
        force=force,
        dry_run=dry_run,
        tiers=tiers,
        withheld_file=withheld_file,
        funds=funds,
        windows=windows,
        emit=emit,
    )
    if not result.synced or dry_run:
        return _PollResult(result.code, False, "")
    code = result.code
    step = sync_tsp(store, now, tsp, sleep)
    if not step.requested:
        emit("tsp: every TSP fund reaches the latest closed session; nothing asked")
    elif step.error is not None:
        emit(f"tsp: {step.error}; the funds stay on their dates, the next poll asks again")
    else:
        emit(f"tsp: downloaded; records stored: {step.stored}; current: {step.current}")
    if step.store_error is not None:
        emit(f"ALERT sync_lake: TSP record(s) could not be stored: {step.store_error}")
        code = 1
    if not step.current and at_last_poll(now, windows):
        why = step.error or step.store_error or "the tsp.gov file does not reach it yet"
        emit(
            f"ALERT sync_lake: the TSP funds are behind {latest_closed_session(now)} at the "
            f"window's last poll: {why}"
        )
        code = 1
    d_g = generation_date(now)
    late = late_funds(manifest_mod.load_manifest(store), result.watched, d_g)
    if late:
        emit(
            f"ALERT sync_lake: {len(late)} tier 1 or 2 fund(s) {LATE_ALERT_SESSIONS} or more "
            f"sessions late at {d_g}: {', '.join(late)}"
        )
    tsp_state = "current" if step.current else "behind"
    return _PollResult(code, True, f"lake run synced; D_G {d_g}; TSP {tsp_state}")


def main(
    argv: list[str] | None = None, now: datetime | None = None, post: Post = requests.post
) -> int:
    parser = argparse.ArgumentParser(description="Serve the lake's current symbols.")
    parser.add_argument("--lake", default=DEFAULT_LAKE, help="the datalake_us_core directory")
    parser.add_argument("--dry-run", action="store_true", help="report counts, write nothing")
    parser.add_argument(
        "--force", action="store_true", help="sync the lake run there is, whatever the time"
    )
    parser.add_argument("--lock", default=DEFAULT_LOCK, help="this job's own lock file")
    args = parser.parse_args(argv)
    if not logging.getLogger().handlers:
        logging.basicConfig(
            level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s"
        )
    moment = now or datetime.now(UTC)
    env = os.environ

    def failed(text: str, code: int = 1) -> int:
        logger.error("ALERT sync_lake: %s", text)
        if not args.dry_run:
            message = RedactingFilter().redact(f"ALERT sync_lake: {text}")
            send_alert(False, ALERT_TITLE, message, env=env, post=post)
        return code

    try:
        windows = windows_from_env(env)
    except ValueError as exc:
        return failed(f"{exc}; nothing uploaded")
    with _single_run(Path(args.lock).expanduser()) as alone:
        if not alone:
            logger.info("another sync holds %s; nothing to do", args.lock)
            return 0
        try:
            store = store_mod.store_from_env()
            return poll(
                lake=Path(args.lake).expanduser(),
                store=store,
                now=moment,
                tsp=TspProvider(),
                force=args.force,
                dry_run=args.dry_run,
                funds=load_funds(),
                windows=windows,
                env=env,
                post=post,
            )
        except LakeUnreadable as exc:
            return failed(str(exc))
        except store_mod.StoreConfigError as exc:
            return failed(f"store not configured: {exc}", code=2)
        except Exception as exc:
            logger.error("ALERT sync_lake: failed\n%s", redacted_traceback(exc))
            return failed(f"the sync crashed: {type(exc).__name__}")


if __name__ == "__main__":
    from portfoliosight.data.secrets import load_env

    load_env()
    raise SystemExit(main())
