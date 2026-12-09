"""A-PS-04 — the lake record: converted faithfully, labelled `lake`, and never written to.

Claim: the lake sync (`scripts/sync_lake.py`) converts each vouched lake price file to the canonical
record `prices/{SYMBOL}.parquet` with `tr_index = adj_close / adj_close[0]` (every lake row kept,
`close` unchanged, rows after the vouched date price-only), writes manifest entries
`source: lake` (never `seed`, never `pending`) whose `adjusted_through` is the vouched date and
whose status follows the date rule, refuses a lake it cannot read (missing path, no vouch file)
with a message naming the path and writes nothing, and leaves every lake file byte-identical.

Changed 2026-12-09 (owner decision PS-Div-Q2; note
docs/reviews/2026-12-09_gate-change_a-ps-04-lake-record.md): the one-time seed script
(`scripts/seed_r2_from_lake.py`) is retired (single price source, spec 2026-11-16 section 9, P5);
the lake is the source, so the check follows the sync. Retired with the seed: the
`--adjusted-through` cut, the drift refusal, the 1,000-file floor, `source: seed` and
`status: pending`.

Pinned interface (the product must provide exactly this):
- `scripts/sync_lake.py`, loaded by path (it is a script, not a package): `run_sync(*, lake: Path,
  store, now: datetime, force: bool = False, dry_run: bool = False, ...) -> SyncResult` with an
  integer `code` (0 on a clean sync), and `LakeUnreadable`, which `run_sync` raises for a lake it
  cannot read (the message names the file). `force=True` syncs the lake run there is, whatever
  the time. The universe is the repository's (`data/universes/tiers.json`: VTI tier 1, SGOV
  tier 2, AAPL tier 3). The sync reads the lake only and fetches nothing.
- The lake, as QSE writes it: `eod_history/<SYMBOL>.parquet` (columns `date, open, high, low,
  close, adj_close, volume`), the folders `dividends/` and `splits/`, `_adjusted_through.json`
  `{"generated_at": iso with offset, "symbols": {SYMBOL: iso date}}` and
  `_corporate_actions_state.json` `{"generated_at": the same, "symbols": {}}`.
- The fixture lake `tests/fixtures/lake/*.parquet` (three symbols) holds an adjustment before its
  last rows.
- `portfoliosight.data.store.LocalStore(root)` reads the result back (shared pin):
  `prices/<SYMBOL>.parquet` with columns `date, close, tr_index, div_cash, split_factor`;
  `meta/manifest.json` = `{"symbols": {ID: entry}}` with `source, status, adjusted_through,
  first_date, last_date`.
"""

from __future__ import annotations

import hashlib
import importlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))


def _project_python() -> Path | None:
    """The project's virtualenv interpreter: this checkout's, else the main checkout's (worktree)."""
    roots = [ROOT]
    dot_git = ROOT / ".git"
    if dot_git.is_file():  # linked worktree: "gitdir: <main>/.git/worktrees/<name>"
        roots.append(Path(dot_git.read_text().split(":", 1)[1].strip()).parents[2])
    for root in roots:
        candidate = root / ".venv" / "bin" / "python"
        if candidate.exists():
            return candidate
    return None


_VENV_PY = _project_python()
_OUTER = (
    os.environ.get("PS_GATE_INNER") != "1"
    and _VENV_PY is not None
    and Path(sys.prefix).resolve() != _VENV_PY.parents[1].resolve()
)


def _need(module: str):
    """Import a product (or dev-dependency) module, failing the test cleanly when it is absent."""
    try:
        return importlib.import_module(module)
    except Exception as exc:  # ImportError, or an import-time crash in the product
        pytest.fail(f"A-PS-04 red: cannot import {module}: {type(exc).__name__}: {exc}")


SCRIPT = ROOT / "scripts" / "sync_lake.py"
FIXTURE_LAKE = ROOT / "tests" / "fixtures" / "lake"
# QSE's run is stamped Sunday 2026-03-15 01:00 UTC; the sync reads it on Monday 2026-03-16 at
# 07:30 PDT, so D_G (the latest closed session) is Friday 2026-03-13.
GENERATED_AT = "2026-03-14T01:00:00+00:00"
NOW = datetime(2026, 3, 16, 14, 30, tzinfo=UTC)
# The vouched date of each symbol: VTI through its last row, SGOV one session short, AAPL five
# sessions short, so the last two have price-only rows after their date.
VOUCHED = {"VTI": "2026-03-13", "SGOV": "2026-03-12", "AAPL": "2026-03-06"}
_SYNC: list = []


def _sync():
    """The sync script, loaded by path (once)."""
    if not _SYNC:
        if not SCRIPT.is_file():
            pytest.fail(f"A-PS-04 red: {SCRIPT.relative_to(ROOT)} does not exist")
        spec = importlib.util.spec_from_file_location("sync_lake", SCRIPT)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules["sync_lake"] = module  # dataclasses resolve annotations through sys.modules
        try:
            spec.loader.exec_module(module)
        except Exception as exc:
            pytest.fail(f"A-PS-04 red: cannot load {SCRIPT.name}: {type(exc).__name__}: {exc}")
        _SYNC.append(module)
    return _SYNC[0]


def _build_lake(base: Path) -> Path:
    """The fixture lake in QSE's layout with its two run files."""
    lake = base / "lake"
    for folder in ("eod_history", "dividends", "splits"):
        (lake / folder).mkdir(parents=True)
    sources = sorted(FIXTURE_LAKE.glob("*.parquet")) if FIXTURE_LAKE.is_dir() else []
    assert [p.stem for p in sources] == sorted(VOUCHED), "fixture lake must hold VTI, SGOV, AAPL"
    for path in sources:
        shutil.copyfile(path, lake / "eod_history" / path.name)
    stamp = {"generated_at": GENERATED_AT}
    (lake / "_adjusted_through.json").write_text(
        json.dumps(stamp | {"method": "schwab+yfinance", "symbols": VOUCHED})
    )
    (lake / "_corporate_actions_state.json").write_text(json.dumps(stamp | {"symbols": {}}))
    return lake


def _snapshot(lake: Path) -> dict[str, str]:
    """Every file by digest and every directory (an empty one counts): the sync adds neither."""
    return {
        str(p.relative_to(lake)) + ("/" if p.is_dir() else ""): (
            "dir" if p.is_dir() else hashlib.sha256(p.read_bytes()).hexdigest()
        )
        for p in sorted(lake.rglob("*"))
    }


def _store(store_dir: Path):
    return _need("portfoliosight.data.store").LocalStore(store_dir)


def _run(lake: Path, store_dir: Path, *, dry_run: bool = False) -> int:
    sync = _sync()
    try:
        result = sync.run_sync(
            lake=lake, store=_store(store_dir), now=NOW, force=True, dry_run=dry_run
        )
    except sync.LakeUnreadable:
        raise
    except Exception as exc:
        pytest.fail(f"A-PS-04 red: run_sync raised {type(exc).__name__}: {exc}")
    return int(result.code)


def _days(frame) -> list[str]:
    pd = _need("pandas")
    return [d.strftime("%Y-%m-%d") for d in pd.to_datetime(frame["date"])]


def _entries(store) -> dict:
    doc = json.loads(store.get("meta/manifest.json"))
    return doc["symbols"] if isinstance(doc.get("symbols"), dict) else doc


if _OUTER:

    def test_a_ps_04_in_project_venv():
        env = dict(os.environ, PS_GATE_INNER="1", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
        proc = subprocess.run(
            [
                str(_VENV_PY),
                "-m",
                "pytest",
                "-q",
                "--noconftest",
                "-p",
                "no:cacheprovider",
                __file__,
            ],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
        )
        print(proc.stdout[-8000:], proc.stderr[-2000:])
        assert proc.returncode == 0, "A-PS-04 is red inside the project virtualenv (output above)"

else:

    def test_clean_lake_is_converted_faithfully(tmp_path):
        pd = _need("pandas")
        np = _need("numpy")
        lake = _build_lake(tmp_path)
        before = _snapshot(lake)
        store_dir = tmp_path / "store"
        code = _run(lake, store_dir)
        assert code == 0, f"the sync over the clean fixture lake exited {code}"
        assert _snapshot(lake) == before, "the sync changed, added or removed a lake file"

        store = _store(store_dir)
        keys = store.list("prices/")
        assert sorted(keys) == sorted(f"prices/{s}.parquet" for s in VOUCHED), (
            f"records written: {keys}"
        )
        entries = _entries(store)
        pairs = price_only = 0
        for symbol, through in VOUCHED.items():
            source = pd.read_parquet(lake / "eod_history" / f"{symbol}.parquet")
            source = source.sort_values("date").reset_index(drop=True)
            record = pd.read_parquet(io.BytesIO(store.get(f"prices/{symbol}.parquet")))
            record = record.sort_values("date").reset_index(drop=True)
            for column in ("date", "close", "tr_index", "div_cash", "split_factor"):
                assert column in record.columns, f"{symbol}: record lacks column {column}"
            assert pd.to_datetime(record["date"]).dt.tz is None, f"{symbol}: date must be tz-naive"
            days = _days(source)
            assert _days(record) == days, f"{symbol}: record dates differ from the lake file"
            close = source["close"].to_numpy(dtype=float)
            adj = source["adj_close"].to_numpy(dtype=float)
            assert np.array_equal(record["close"].to_numpy(dtype=float), close), f"{symbol}: close"
            tr = record["tr_index"].to_numpy(dtype=float)
            assert tr[0] == 1.0, f"{symbol}: tr_index[0] is {tr[0]}, not 1.0"
            inside = np.array([d <= through for d in days])
            assert np.isfinite(tr[inside]).all(), f"{symbol}: NaN tr_index on or before {through}"
            assert np.isnan(tr[~inside]).all(), (
                f"{symbol}: rows after {through} must be price-only (no tr_index)"
            )
            price_only += int((~inside).sum())
            gap = np.abs(tr[inside][1:] / tr[inside][:-1] - adj[inside][1:] / adj[inside][:-1])
            assert (gap <= 1e-12).all(), (
                f"{symbol}: tr_index ratio differs from adj_close ratio by {gap.max():.2e}"
            )
            pairs += len(gap)
            for column in ("div_cash", "split_factor"):
                assert record[column].isna().all(), f"{symbol}: lake rows must not carry {column}"
            # Control: the adjustment mattered on this file, so the equality above is not vacuous.
            assert (adj[inside] != close[inside]).any(), f"{symbol}: no adjusted row to check"
            assert not np.allclose(tr[inside], close[inside] / close[0], rtol=1e-9), (
                f"{symbol}: tr_index equals the raw close ratio (the adjustment was dropped)"
            )

            entry = entries[symbol]
            assert entry["source"] == "lake", f"{symbol}: source {entry['source']!r}"
            assert entry["status"] == "ok", f"{symbol}: status {entry['status']!r}"
            assert entry["status"] != "pending", f"{symbol}: a lake entry is never pending"
            assert entry["adjusted_through"] == through, f"{symbol}: {entry['adjusted_through']!r}"
            assert entry["first_date"] == days[0] and entry["last_date"] == days[-1], symbol
        assert pairs >= 800, f"only {pairs} day pairs checked"
        assert price_only >= 6, f"only {price_only} price-only rows checked"
        assert not any(e["source"] in ("seed", "seed+tiingo") for e in entries.values())

    def test_dry_run_writes_nothing(tmp_path):
        lake = _build_lake(tmp_path)
        before = _snapshot(lake)
        store_dir = tmp_path / "store"
        code = _run(lake, store_dir, dry_run=True)
        assert code == 0, f"dry run over the clean lake exited {code}"
        assert _store(store_dir).list("") == [], "a dry run wrote store keys"
        assert _snapshot(lake) == before, "a dry run changed the lake"

    def test_an_unreadable_lake_is_refused_and_nothing_is_written(tmp_path):
        sync = _sync()
        missing = tmp_path / "no_such_lake"
        no_vouch = tmp_path / "no_vouch"
        (no_vouch / "eod_history").mkdir(parents=True)
        shutil.copyfile(
            next(FIXTURE_LAKE.glob("*.parquet")), no_vouch / "eod_history" / "VTI.parquet"
        )
        garbled = _build_lake(tmp_path / "garbled")
        (garbled / "_adjusted_through.json").write_text("{not json")
        for label, lake in (
            ("missing", missing),
            ("no vouch file", no_vouch),
            ("garbled", garbled),
        ):
            store_dir = tmp_path / f"store_{label.replace(' ', '_')}"
            before = _snapshot(lake) if lake.exists() else None
            with pytest.raises(sync.LakeUnreadable) as refused:
                _run(lake, store_dir)
            assert str(lake) in str(refused.value), f"{label}: message does not name {lake}"
            assert _store(store_dir).list("") == [], f"{label}: the store must stay empty"
            if before is None:
                assert not lake.exists(), "the sync created the missing lake path"
            else:
                assert _snapshot(lake) == before, f"{label}: the refused sync changed the lake"
