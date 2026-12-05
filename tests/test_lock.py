"""uv.lock is the install contract: current with pyproject.toml, pinned to the fixtures' libraries.

The server image and `uv sync --locked` install exactly what the lock says. The committed
byte-exact fixtures record the pandas and pyarrow that wrote them, so the lock must pin those
same versions.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tomllib
from pathlib import Path

import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "synthetic_23.parquet"


def _locked_versions() -> dict[str, str]:
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    return {package["name"]: package["version"] for package in lock["package"]}


def test_lock_is_current_with_pyproject() -> None:
    uv = shutil.which("uv")
    assert uv, "uv is the project's installer (README, Commands); install it to run this test"
    done = subprocess.run(
        [uv, "lock", "--check", "--offline"], cwd=ROOT, capture_output=True, text=True, timeout=120
    )
    assert done.returncode == 0, f"uv.lock is out of date; run `uv lock`.\n{done.stderr[-1500:]}"


def test_lock_pins_the_libraries_that_wrote_the_committed_fixture() -> None:
    metadata = pq.read_metadata(FIXTURE).metadata
    assert metadata is not None
    written_by = json.loads(metadata[b"pandas"])
    locked = _locked_versions()
    assert locked["pandas"] == written_by["pandas_version"], "regenerate the fixtures or re-pin"
    assert locked["pyarrow"] == written_by["creator"]["version"], "regenerate or re-pin"
