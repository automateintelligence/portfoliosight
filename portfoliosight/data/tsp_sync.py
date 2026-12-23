"""The 16 TSP funds fetched on the laptop by the lake sync (spec 2026-11-16 sections 3.1, 7.2).

After a window's lake run is synced, ``sync_tsp`` downloads the tsp.gov file once (three
tries, waits doubling from 2 s up to 20 s) unless every TSP fund already reaches the latest
closed session. The whole answer is checked first (``check_answer``): exactly the 16 funds,
each with dates in order, none after that session, and positive finite prices only. Then each
fund's whole record is built from the file and compared with the stored one: a stored date the
file no longer holds refuses the whole file. Only then are records written, each only while it
still holds the bytes read (the nightly on KS-001 still refreshes TSP too), and the catalog
entries of the records stored are updated by a conditional write. A failed download or a
refused file writes nothing, so the funds stay served on their dates. A record whose stored
prices the file revises is archived first (``migration.archive_record``, source ``tsp``).

It does not go through the downloader: the downloader skips a fund that reaches the generation
date, which in the evening is still the session before, and marks TSP stale on one failed fetch.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, Protocol

import numpy as np
import pandas as pd

from portfoliosight.data import manifest as manifest_mod
from portfoliosight.data import migration
from portfoliosight.data import store as store_mod
from portfoliosight.data.calendar import generation_date, latest_closed_session
from portfoliosight.data.manifest import Manifest, ManifestEntry
from portfoliosight.data.providers.base import PROVIDER_COLUMNS
from portfoliosight.data.providers.tsp import INCEPTION
from portfoliosight.data.returns import provider_rows_to_record
from portfoliosight.data.secrets import RedactingFilter
from portfoliosight.data.universe import TSP_FUNDS

logger = logging.getLogger(__name__)

TSP_SOURCE = "tsp"
TRIES = 3
FIRST_WAIT = 2.0
LONGEST_WAIT = 20.0
MAX_ERROR_CHARS = 600


class TspFile(Protocol):
    def fetch_all(self, start: date, end: date | None = None) -> dict[str, pd.DataFrame]: ...


@dataclass(frozen=True)
class TspResult:
    """One TSP step: whether the file was asked for, whether a record was stored, whether every
    fund now reaches the latest closed session, why the file was not used (``error``) and which
    records could not be stored (``store_error``)."""

    requested: bool
    stored: bool
    current: bool
    error: str | None
    store_error: str | None = None


class TspAnswerRefused(ValueError):
    """The tsp.gov answer is not what the TSP step takes; the message names the fund and why."""


def check_answer(frames: Mapping[str, pd.DataFrame], latest: date) -> dict[str, pd.DataFrame]:
    """The answer when every part of it is allowed: exactly the 16 TSP funds, each a non-empty
    frame of ``PROVIDER_COLUMNS`` on a strictly rising, tz-naive date index ending no later than
    ``latest``, with positive finite prices, ``adj_close`` equal to ``close``, no cash and no
    split. Anything else raises ``TspAnswerRefused`` for the whole answer."""
    names = set(frames)
    if names != set(TSP_FUNDS):
        missing, extra = sorted(set(TSP_FUNDS) - names), sorted(names - set(TSP_FUNDS))
        raise TspAnswerRefused(f"the file's funds differ: missing {missing}, unknown {extra}")
    end = pd.Timestamp(latest)
    for symbol in TSP_FUNDS:
        try:
            _check_fund(symbol, frames[symbol], end, latest)
        except (ValueError, TypeError) as exc:
            if isinstance(exc, TspAnswerRefused):
                raise
            raise TspAnswerRefused(f"{symbol}: {type(exc).__name__}: {exc}") from None
    return dict(frames)


def _check_fund(symbol: str, frame: pd.DataFrame, end: Any, latest: date) -> None:
    index = frame.index
    if (
        not isinstance(index, pd.DatetimeIndex)
        or index.tz is not None
        or bool(index.isna().any())
        or not bool((index == index.normalize()).all())
    ):
        raise TspAnswerRefused(f"{symbol}: the dates are not plain days")
    if tuple(frame.columns) != PROVIDER_COLUMNS:
        raise TspAnswerRefused(f"{symbol}: columns {list(frame.columns)}")
    if frame.empty:
        raise TspAnswerRefused(f"{symbol}: no price at all")
    if not (index.is_unique and index.is_monotonic_increasing):
        raise TspAnswerRefused(f"{symbol}: the dates are not strictly rising")
    if bool((index > end).any()):
        raise TspAnswerRefused(f"{symbol}: a price is dated after {latest}")
    close = frame["close"].to_numpy(dtype=float)
    if not (np.isfinite(close).all() and (close > 0).all()):
        raise TspAnswerRefused(f"{symbol}: a price is missing or not positive")
    if not (
        np.array_equal(frame["adj_close"].to_numpy(dtype=float), close)
        and (frame["div_cash"].to_numpy(dtype=float) == 0).all()
        and (frame["split_factor"].to_numpy(dtype=float) == 1).all()
    ):
        raise TspAnswerRefused(f"{symbol}: a TSP price carries an adjustment")


def _current(entry: ManifestEntry | None, latest: date) -> bool:
    return (
        entry is not None
        and entry.source == TSP_SOURCE
        and entry.last_date is not None
        and entry.adjusted_through is not None
        and min(entry.last_date, entry.adjusted_through) >= latest
    )


def _download(
    provider: TspFile, latest: date, sleep: Callable[[float], None]
) -> tuple[dict[str, pd.DataFrame] | None, str | None]:
    """The file over ``INCEPTION..latest``, or why three tries failed."""
    failure = ""
    for attempt in range(TRIES):
        try:
            return provider.fetch_all(INCEPTION, latest), None
        except Exception as exc:  # any failure of the download is retried, then reported
            failure = f"{type(exc).__name__}: {exc}"
            # Only the type: an HTTP library's error text can carry an address.
            logger.warning(
                "tsp.gov download %d of %d failed: %s", attempt + 1, TRIES, type(exc).__name__
            )
        if attempt + 1 < TRIES:
            sleep(min(FIRST_WAIT * 2**attempt, LONGEST_WAIT))
    text = RedactingFilter().redact(failure)[:MAX_ERROR_CHARS]
    return None, f"the tsp.gov file could not be downloaded in {TRIES} tries: {text}"


@dataclass(frozen=True)
class _Planned:
    symbol: str
    record: pd.DataFrame
    data: bytes
    tag: str | None  # the stored record's tag; ``None`` when nothing is stored
    unchanged: bool
    # The stored record's bytes when the file changes a price it holds: archived first. ``None``
    # when the new record keeps every stored price (it only adds days) or nothing is stored.
    revised: bytes | None = None


KEPT_COLUMNS = ("close", "tr_index", "div_cash", "split_factor")
# The index of a whole record rebuilt from the file and of one the nightly extended agree to
# rounding; a larger difference is a revision.
INDEX_RTOL = 1e-9


def _keeps(old: Mapping[str, np.ndarray], new: Mapping[str, np.ndarray]) -> bool:
    """The new record holds every stored value on the stored dates: prices, cash and splits
    exactly, the total-return index to rounding."""
    exact = all(
        np.array_equal(old[c], new[c], equal_nan=True) for c in KEPT_COLUMNS if c != "tr_index"
    )
    index = np.allclose(old["tr_index"], new["tr_index"], rtol=INDEX_RTOL, atol=0.0, equal_nan=True)
    return exact and bool(index)


def _plan(store: store_mod.Store, frames: Mapping[str, pd.DataFrame]) -> list[_Planned]:
    """Each fund's whole record from the file, checked against the stored one before anything
    is written: a stored date the file no longer holds refuses the whole file."""
    planned: list[_Planned] = []
    lost: list[str] = []
    for symbol in TSP_FUNDS:
        record = provider_rows_to_record(frames[symbol])
        data = store_mod.record_to_bytes(record)
        found = store_mod.read_tagged(store, store_mod.record_key(symbol))
        if found is None:
            planned.append(_Planned(symbol, record, data, None, False))
            continue
        old, tag = found
        try:
            stored = store_mod.record_from_bytes(old)
            old_days = pd.DatetimeIndex(stored["date"])
            old_values = {c: stored[c].to_numpy(dtype=float) for c in KEPT_COLUMNS}
        except (ValueError, KeyError, TypeError, OSError) as exc:
            raise TspAnswerRefused(f"{symbol}: the stored record cannot be read: {exc}") from exc
        new_days = pd.DatetimeIndex(record["date"])
        gone = old_days.difference(new_days)
        if len(gone):
            lost.append(f"{symbol} lacks {len(gone)} stored date(s) from {gone[0].date()}")
            continue
        rows = new_days.get_indexer(old_days)
        new_values = {c: record[c].to_numpy(dtype=float)[rows] for c in KEPT_COLUMNS}
        revised = None if _keeps(old_values, new_values) else old
        planned.append(_Planned(symbol, record, data, tag, data == old, revised))
    if lost:
        raise TspAnswerRefused("the file lost history, nothing replaced: " + "; ".join(lost))
    return planned


def _entry(
    prior: ManifestEntry | None, symbol: str, record: pd.DataFrame, now: datetime
) -> ManifestEntry:
    first = date.fromisoformat(str(record["date"].iloc[0])[:10])
    last = date.fromisoformat(str(record["date"].iloc[-1])[:10])
    entry = ManifestEntry(
        name=prior.name if prior is not None else TSP_FUNDS[symbol],
        kind="tsp",
        tier=prior.tier if prior is not None else 1,
        income=prior.income if prior is not None else False,
        source=TSP_SOURCE,
        first_date=first,
        last_date=last,
        adjusted_through=last,
        status="unavailable",
        fetched_at=now.astimezone(UTC).isoformat(),
    )
    d_g = generation_date(now)
    entry.status = manifest_mod.status_for(entry, d_g)
    entry.reason = manifest_mod.reason_for(entry, entry.status, d_g)
    return entry


def sync_tsp(
    store: store_mod.Store,
    now: datetime,
    provider: TspFile,
    sleep: Callable[[float], None],
) -> TspResult:
    """Fetch and store the TSP funds' whole records when one is behind the latest closed session.

    A failed download or a refused answer writes nothing (``error``). A record that changed in
    the store after it was read, or that the store refused, is not written and its entry is not
    advanced (``store_error``).
    """
    latest = latest_closed_session(now)
    catalog = manifest_mod.load_manifest(store)
    if all(_current(catalog.symbols.get(symbol), latest) for symbol in TSP_FUNDS):
        return TspResult(requested=False, stored=False, current=True, error=None)
    frames, failure = _download(provider, latest, sleep)
    if frames is None:
        return TspResult(requested=True, stored=False, current=False, error=failure)
    try:
        planned = _plan(store, check_answer(frames, latest))
    except TspAnswerRefused as exc:
        text = RedactingFilter().redact(str(exc))[:MAX_ERROR_CHARS]
        return TspResult(requested=True, stored=False, current=False, error=text)
    unstored: dict[str, str] = {}
    for item in planned:
        if item.unchanged:
            continue
        key = store_mod.record_key(item.symbol)
        if item.revised is not None:
            try:
                migration.archive_record(store, item.symbol, TSP_SOURCE, item.revised)
            except migration.ArchiveFailed as exc:
                unstored[item.symbol] = f"a revised price could not be archived: {exc}"
                continue
        try:
            if not store_mod.put_if(store, key, item.data, item.tag):
                unstored[item.symbol] = "the stored record changed after it was read"
        except store_mod.STORE_ERRORS as exc:
            unstored[item.symbol] = f"{type(exc).__name__}: {exc}"
    settled = [item for item in planned if item.symbol not in unstored]
    replaced: dict[str, str] = {}

    def change(document: Any) -> dict[str, Any]:
        manifest = Manifest.model_validate(document or {})
        replaced.clear()
        for item in settled:
            # An entry describes the record stored: one rewritten meanwhile keeps its entry.
            found = store_mod.read_tagged(store, store_mod.record_key(item.symbol))
            if found is None or found[0] != item.data:
                replaced[item.symbol] = "the stored record changed after it was stored"
                continue
            prior = manifest.symbols.get(item.symbol)
            manifest.symbols[item.symbol] = _entry(prior, item.symbol, item.record, now)
        return manifest.to_json()

    written = Manifest.model_validate(
        store_mod.update_json(store, manifest_mod.MANIFEST_KEY, change)
    )
    store_mod.put_json(
        store, manifest_mod.SYMBOLS_KEY, manifest_mod.symbols_view(written, now.astimezone(UTC))
    )
    unstored.update(replaced)
    store_error = None
    if unstored:
        joined = "; ".join(f"{s}: {text}" for s, text in sorted(unstored.items()))
        store_error = RedactingFilter().redact(joined)[:MAX_ERROR_CHARS]
    return TspResult(
        requested=True,
        stored=any(not item.unchanged and item.symbol not in unstored for item in settled),
        current=not unstored
        and all(_current(written.symbols.get(symbol), latest) for symbol in TSP_FUNDS),
        error=None,
        store_error=store_error,
    )
