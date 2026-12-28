"""The byte comparison of a backup folder with the store (spec 5.3)."""

from __future__ import annotations

import pytest

from portfoliosight.data.store import LocalStore
from scripts import compare_backup

FILES = {"meta/current.json": b'{"v":"2026-12-24"}', "prices/VTI.parquet": b"price=100.00"}


@pytest.fixture
def pair(tmp_path):
    bucket, folder = LocalStore(tmp_path / "bucket"), tmp_path / "copy"
    for key, data in FILES.items():
        bucket.put(key, data)
        (folder / key).parent.mkdir(parents=True, exist_ok=True)
        (folder / key).write_bytes(data)
    return bucket, folder


def run(bucket, folder, **options):
    lines: list[str] = []
    return compare_backup.compare(bucket, folder, emit=lines.append, **options), "\n".join(lines)


def test_equal_files_pass(pair):
    status, text = run(*pair)
    assert status == 0 and "equal: all 2 files" in text


def test_a_file_of_the_same_size_with_other_content_is_found(pair):
    bucket, folder = pair
    (folder / "prices/VTI.parquet").write_bytes(b"price=999.99")
    status, text = run(bucket, folder)
    assert status == 1 and "different content: prices/VTI.parquet" in text


def test_a_missing_file_fails(pair):
    bucket, folder = pair
    (folder / "meta/current.json").unlink()
    status, text = run(bucket, folder)
    assert status == 1 and "only in the store: meta/current.json" in text


def test_after_a_restore_only_extra_files_in_the_store_are_allowed(pair):
    bucket, folder = pair
    bucket.put("prices/NEW.parquet", b"new")
    assert run(bucket, folder)[0] == 1
    status, text = run(bucket, folder, after_restore=True)
    assert status == 0 and "only in the store: prices/NEW.parquet" in text
    (folder / "prices/LOST.parquet").write_bytes(b"not uploaded")
    status, text = run(bucket, folder, after_restore=True)
    assert status == 1 and "only in the folder: prices/LOST.parquet" in text


@pytest.mark.parametrize("empty", ["bucket", "folder"])
def test_an_empty_side_is_never_equal(tmp_path, pair, empty):
    bucket, folder = pair
    nothing = tmp_path / "nothing"
    sides = (LocalStore(nothing), folder) if empty == "bucket" else (bucket, nothing)
    for after_restore in (False, True):
        assert run(*sides, after_restore=after_restore)[0] == 1


def test_the_command_reads_the_store_the_environment_names(pair, monkeypatch, capsys):
    bucket, folder = pair
    monkeypatch.setenv("PS_STORE", "local")
    monkeypatch.setenv("PS_LOCAL_STORE_DIR", str(bucket.root))
    assert compare_backup.main([str(folder)]) == 0
    (folder / "meta/current.json").write_bytes(b'{"v":"2026-10-12"}')
    assert compare_backup.main([str(folder)]) == 1
    assert "different content: meta/current.json" in capsys.readouterr().out
