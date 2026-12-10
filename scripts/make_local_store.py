"""Write the fixture store the local container run reads (plan task 4.8).

Usage, from the repo root:
    python scripts/make_local_store.py deploy/.local-store

Records and an `ok` catalog at the fixture's last day, and no `meta/current.json`: the local
nightly has to build and publish the generation itself. The nightly fetches no prices and
publishes only behind the lake gate (`portfoliosight/jobs/publish_gate.py`), so the store also
gets a synthetic lake record, `meta/lake.json`: a lake run that started an hour after the
fixture day's close and vouches that day, with no entries (the catalog stays as written).
The directory is made writable for any uid, because the container runs as uid 10001 and the
bind mount belongs to whoever ran this.
"""

from __future__ import annotations

import argparse
import shutil
import stat
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # this checkout's package

from portfoliosight.data import lake as lake_mod  # noqa: E402
from portfoliosight.data import store as store_mod  # noqa: E402
from portfoliosight.data.calendar import session_close  # noqa: E402
from portfoliosight.jobs.fixture_store import fixture_asof, write_fixture_store  # noqa: E402

READ_WRITE_ALL = (
    stat.S_IRUSR | stat.S_IWUSR | stat.S_IRGRP | stat.S_IWGRP | stat.S_IROTH | stat.S_IWOTH
)
SEARCH_ALL = stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
MARKER = ".fixture-store"  # written here and nowhere else: a real store never has it


def open_to_any_uid(directory: Path) -> None:
    """`chmod -R a+rwX`: read and write for all, search on directories."""
    for path in (directory, *directory.rglob("*")):
        mode = path.stat().st_mode | READ_WRITE_ALL
        path.chmod(mode | SEARCH_ALL if path.is_dir() else mode)


def write_lake_record(store: store_mod.Store) -> None:
    """A synthetic lake record the publish gate accepts for the fixture's last day."""
    day = fixture_asof()
    started = session_close(day) + timedelta(hours=1)
    record = lake_mod.LakeOverlay(
        generated_at=(started + timedelta(minutes=35)).isoformat(),
        started_at=started.isoformat(),
        vouched_through=day.isoformat(),
        synced_at=(started + timedelta(minutes=40)).isoformat(),
    )
    store_mod.put_json(store, lake_mod.LAKE_KEY, record.to_json())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the local fixture store.")
    parser.add_argument("directory", type=Path, help="where to write it, e.g. deploy/.local-store")
    args = parser.parse_args(argv)
    target: Path = args.directory
    if target.exists():
        # Only an earlier store of this script is replaced; any other directory, a real local
        # store included, is left alone.
        if not target.is_dir() or (any(target.iterdir()) and not (target / MARKER).is_file()):
            print(f"{target} exists and is not a fixture store; nothing written", file=sys.stderr)
            return 2
        shutil.rmtree(target)
    store = write_fixture_store(target)
    write_lake_record(store)
    (target / MARKER).write_text("written by scripts/make_local_store.py\n", encoding="utf-8")
    # LocalStore writes through this folder; it must exist and be writable for the container.
    (target / ".tmp").mkdir(exist_ok=True)
    open_to_any_uid(target)
    print(f"fixture store written to {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
