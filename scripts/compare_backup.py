"""Compare a backup folder with the store, byte for byte (spec 5.3). Read only.

    python scripts/compare_backup.py [FOLDER] [--after-restore]

FOLDER defaults to the mirror ``scripts/r2_backup.sh`` keeps. Every file is read from both sides:
a count and a total size cannot see a file that changed and kept its size. Exit 0 when both hold
the same files with the same content, else 1 with every difference. ``--after-restore`` allows
files that only the store holds, because a restore deletes nothing. Run it while no sync or
nightly job writes to the store.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from portfoliosight.data import store as store_mod  # noqa: E402

DEFAULT_FOLDER = "/mnt/d/portfoliosight-data"
READERS = 8


def compare(
    store: store_mod.Store,
    folder: Path,
    *,
    after_restore: bool = False,
    emit: Callable[[str], None] = print,
) -> int:
    """0 when *folder* equals *store*, else 1; every difference is emitted by name."""
    copy = store_mod.LocalStore(folder)
    in_store, in_folder = set(store.list()), set(copy.list())
    both = sorted(in_store & in_folder)
    with ThreadPoolExecutor(READERS) as pool:
        same = list(pool.map(lambda key: store.get(key) == copy.get(key), both))
    changed = [key for key, equal in zip(both, same, strict=True) if not equal]
    only_store, only_folder = sorted(in_store - in_folder), sorted(in_folder - in_store)
    for label, keys in (
        ("different content", changed),
        ("only in the store", only_store),
        ("only in the folder", only_folder),
    ):
        for key in keys:
            emit(f"{label}: {key}")
    if not both:
        emit("NOT equal: the store and the folder have no file in common")
        return 1
    if changed or only_folder or (only_store and not after_restore):
        emit(
            f"NOT equal: {len(changed)} different, {len(only_store)} only in the store, "
            f"{len(only_folder)} only in the folder, {len(both)} compared"
        )
        return 1
    emit(f"equal: all {len(in_folder)} files of {folder}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare a backup folder with the store.")
    parser.add_argument("folder", nargs="?", default=DEFAULT_FOLDER, type=Path)
    parser.add_argument("--after-restore", action="store_true")
    args = parser.parse_args(argv)
    return compare(store_mod.store_from_env(), args.folder, after_restore=args.after_restore)


if __name__ == "__main__":
    from portfoliosight.data.secrets import load_env

    load_env()
    raise SystemExit(main())
