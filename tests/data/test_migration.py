"""The archive copy and the comparison of an old record with the lake's (spec 2026-11-16 s. 6)."""

from __future__ import annotations

import hashlib
import json

import numpy as np
import pandas as pd
import pytest

from portfoliosight.data import store as store_mod
from portfoliosight.data.migration import (
    MIGRATION_KEY,
    ArchiveFailed,
    MigrationReportInvalid,
    archive_record,
    check_report,
    compare_records,
    read_report,
    write_rows,
)
from portfoliosight.data.store import LocalStore


def _record(days: list[str], tr: list[float]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "date": pd.to_datetime(days),
            "close": np.full(len(days), 10.0),
            "tr_index": tr,
            "div_cash": np.nan,
            "split_factor": np.nan,
        }
    )


def test_compare_records_gives_first_dates_growth_and_the_largest_year_difference():
    old = _record(
        ["2026-01-02", "2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08"],
        tr=[1.0, 2.0, 2.02, 2.04, 2.06],
    )
    new = _record(
        ["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08"], tr=[1.0, 1.01, 1.02, 1.0403]
    )
    row = compare_records(old, new)
    assert row["old_first_date"] == "2026-01-02" and row["new_first_date"] == "2026-01-05"
    assert (row["overlap_start"], row["overlap_end"]) == ("2026-01-05", "2026-01-08")
    assert row["growth_old"] == pytest.approx(1.03) and row["growth_new"] == pytest.approx(1.0403)
    assert row["largest_year_difference"]["year"] == 2026
    assert row["largest_year_difference"]["old"] == pytest.approx(0.03)
    assert row["largest_year_difference"]["new"] == pytest.approx(0.0403)


def test_the_year_that_differs_most_is_chained_from_the_year_before():
    """2025 agrees; 2026 is measured from each record's last 2025 value, and differs."""
    days = ["2025-12-30", "2025-12-31", "2026-01-02", "2026-01-05"]
    old = _record(days, tr=[1.0, 1.1, 1.21, 1.331])
    new = _record(days, tr=[2.0, 2.2, 2.2, 2.2])
    row = compare_records(old, new)
    assert row["largest_year_difference"] == {
        "year": 2026,
        "old": pytest.approx(0.21),
        "new": pytest.approx(0.0),
    }


def test_records_with_no_shared_priced_day_have_no_overlap():
    old = _record(["2026-01-02", "2026-01-05"], tr=[1.0, 1.1])
    new = _record(["2026-01-05", "2026-01-06"], tr=[np.nan, 1.0])
    row = compare_records(old, new)
    assert row["overlap_start"] is None and row["growth_old"] is None
    assert row["largest_year_difference"] is None
    assert (row["old_first_date"], row["new_first_date"]) == ("2026-01-02", "2026-01-05")


def test_compare_records_refuses_a_record_without_an_index():
    with pytest.raises(ValueError, match="tr_index"):
        compare_records(pd.DataFrame({"date": pd.to_datetime(["2026-01-02"])}), _record([], []))


def test_archive_writes_the_plain_key_reads_it_back_and_reuses_it(tmp_path):
    store = LocalStore(tmp_path)
    key = archive_record(store, "BND", "seed+tiingo", b"old bytes")
    assert key == "archive/prices/BND.seed+tiingo.parquet"
    assert store.get(key) == b"old bytes"
    assert archive_record(store, "BND", "seed+tiingo", b"old bytes") == key
    assert store.list("archive/") == [key]


def test_an_archive_key_holding_other_bytes_is_kept_and_a_digest_key_used(tmp_path):
    store = LocalStore(tmp_path)
    store.put("archive/prices/BND.tiingo.parquet", b"first")
    key = archive_record(store, "BND", "tiingo", b"second")
    digest = hashlib.sha256(b"second").hexdigest()[:12]
    assert key == f"archive/prices/BND.tiingo.{digest}.parquet"
    assert store.get("archive/prices/BND.tiingo.parquet") == b"first"
    assert store.get(key) == b"second"
    assert archive_record(store, "BND", "tiingo", b"second") == key


def test_an_archive_that_cannot_be_written_or_reads_back_different_raises(tmp_path):
    class Unwritable(LocalStore):
        def put(self, key, data):
            raise OSError("R2 kept answering 500")

    with pytest.raises(ArchiveFailed, match="OSError"):
        archive_record(Unwritable(tmp_path / "a"), "BND", "tiingo", b"old")

    class Garbled(LocalStore):
        def get(self, key):
            data = super().get(key)
            return data + b"!" if key.startswith("archive/") else data

    garbled = Garbled(tmp_path / "b")
    with pytest.raises(ArchiveFailed, match="reads back different"):
        archive_record(garbled, "BND", "tiingo", b"old")


def test_the_archive_refuses_a_key_outside_its_prefix(tmp_path):
    store = LocalStore(tmp_path)
    for symbol, source in (("../BND", "tiingo"), ("BND", "tiingo/../x"), ("bnd", "tiingo")):
        with pytest.raises(ArchiveFailed):
            archive_record(store, symbol, source, b"old")
    assert store.list() == []


ROW = {
    "old_source": "tiingo",
    "state": "archived",
    "archive_key": "archive/prices/BND.tiingo.parquet",
    "old_first_date": "2007-04-10",
    "new_first_date": "2007-04-10",
    "overlap_start": "2007-04-10",
    "overlap_end": "2026-10-13",
    "growth_old": 1.5,
    "growth_new": 1.49,
    "largest_year_difference": {"year": 2022, "old": -0.13, "new": -0.131},
}


def test_the_report_merges_rows_and_keeps_the_others(tmp_path):
    store = LocalStore(tmp_path)
    write_rows(store, {"BND": ROW})
    moved = {**ROW, "state": "moved", "moved_at": "2026-10-14T14:30:00+00:00"}
    other = {**ROW, "archive_key": "archive/prices/VTI.tiingo.parquet"}
    write_rows(store, {"BND": moved, "VTI": other})
    assert read_report(store) == {"BND": moved, "VTI": other}


@pytest.mark.parametrize(
    ("document", "says"),
    [
        ({"rows": {}, "extra": 1}, "only 'rows'"),
        ({"rows": []}, "rows must be an object"),
        ({"rows": {"BND": {**ROW, "note": "x"}}}, "unknown key"),
        ({"rows": {"BND": {**ROW, "state": "pending"}}}, "state"),
        ({"rows": {"BND": {**ROW, "archive_key": "prices/BND.parquet"}}}, "archive_key"),
        ({"rows": {"BND": {**ROW, "growth_old": float("nan")}}}, "finite"),
        ({"rows": {"BND": {**ROW, "state": "moved"}}}, "moved_at"),
        ({"rows": {"../x": ROW}}, "ticker"),
    ],
)
def test_a_report_with_anything_not_allowed_is_refused_whole(document, says):
    with pytest.raises(MigrationReportInvalid, match=says):
        check_report(document)


def test_a_stored_report_that_is_not_allowed_stops_the_merge(tmp_path):
    store = LocalStore(tmp_path)
    store_mod.put_json(store, MIGRATION_KEY, {"rows": {"BND": {**ROW, "state": "half"}}})
    with pytest.raises(MigrationReportInvalid):
        write_rows(store, {"VTI": {**ROW, "archive_key": "archive/prices/VTI.tiingo.parquet"}})
    assert store_mod.get_json(store, MIGRATION_KEY)["rows"]["BND"]["state"] == "half"


@pytest.mark.parametrize(
    ("row", "says"),
    [
        ({**ROW, "old_source": "bogus"}, "old_source"),
        ({**ROW, "archive_key": "archive/prices/BND.anything"}, "archive_key"),
        ({**ROW, "archive_key": "archive/prices/BND.seed.parquet"}, "archive_key"),
        ({**ROW, "old_first_date": "2026-13-45"}, "date"),
        ({**ROW, "state": "moved", "moved_at": "yesterday"}, "moved_at"),
        ({**ROW, "state": "moved", "moved_at": "2026-10-14T14:30:00"}, "moved_at"),
    ],
)
def test_a_row_that_does_not_hold_together_is_refused(row, says):
    with pytest.raises(MigrationReportInvalid, match=says):
        check_report({"rows": {"BND": row}})


def test_a_row_with_a_digest_key_is_accepted():
    key = "archive/prices/BND.tiingo.0123456789ab.parquet"
    assert check_report({"rows": {"BND": {**ROW, "archive_key": key}}})["BND"]["archive_key"] == key


def test_a_stored_null_report_is_refused(tmp_path):
    store = LocalStore(tmp_path)
    store.put(MIGRATION_KEY, b"null")
    with pytest.raises(MigrationReportInvalid):
        read_report(store)


def test_the_archive_refuses_a_source_it_does_not_know(tmp_path):
    with pytest.raises(ArchiveFailed, match="bogus"):
        archive_record(LocalStore(tmp_path), "BND", "bogus", b"old")


@pytest.mark.parametrize("field", ["old_source", "state", "archive_key"])
def test_a_value_of_the_wrong_type_is_refused_by_name(field):
    with pytest.raises(MigrationReportInvalid, match=field):
        check_report({"rows": {"BND": {**ROW, field: []}}})


def test_a_stored_report_that_repeats_a_symbol_is_refused(tmp_path):
    store = LocalStore(tmp_path)
    row = json.dumps(ROW)
    store.put(MIGRATION_KEY, f'{{"rows": {{"BND": {row}, "BND": {row}}}}}'.encode())
    with pytest.raises(MigrationReportInvalid, match="twice"):
        read_report(store)
