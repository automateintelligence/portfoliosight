"""A-PS-03 — the lake's record replaces the old one whole, without a seam.

Claim: when the lake vouches a fund that has a record from an older source, the sync
(`scripts/sync_lake.py`) replaces it with the lake's whole history, `tr_index = adj_close /
adj_close[0]` on every row, so the index has no seam where the old record ended or was price-only:
from the old cut on, every day is within 1e-5 of the lake's own adjusted ratio and of the
section 4.1 formula (both rebased to the cut), and the seam day's return is the true return; the
entry is `source: lake` with `adjusted_through` the vouched date. When a later lake run re-bases
the history (a new dividend lowers every earlier adjusted close), the sync rewrites the whole
record, so there is no seam at the dividend either.

Changed 2026-12-09 (owner decision PS-Div-Q2; note
docs/reviews/2026-12-09_gate-change_a-ps-03-whole-record.md): the tail splice, the Tiingo
downloader that called it and its refresh planner are retired (single price source, spec
2026-11-16 section 9, P5). "Without a seam" now means a whole-record replacement. Retired: the
tail fetched from `adjusted_through - 7 days`, `plan_refresh`.

Pinned interface (the product must provide exactly this):
- The recorded VTI fixture `tests/fixtures/provider/vti*.json` (raw rows, full history, ending
  2026-10-12), used as the lake's file for VTI: `adj_close` is the fixture's `adjClose`.
- `scripts/sync_lake.py`, loaded by path: `run_sync(*, lake, store, now, force=False,
  dry_run=False, ...) -> SyncResult` with an integer `code` (0 on a clean sync); `force=True`
  syncs the lake run there is, whatever the time. The universe is the repository's
  (`data/universes/tiers.json`: VTI is tier 1). The lake is laid out as QSE writes it (see
  A-PS-04).
- `portfoliosight.data.store.LocalStore(root)`, canonical record `prices/{SYMBOL}.parquet` and
  `meta/manifest.json` = `{"symbols": {ID: entry}}` (shared pins).
"""

from __future__ import annotations

import importlib
import importlib.util
import io
import json
import os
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
        pytest.fail(f"A-PS-03 red: cannot import {module}: {type(exc).__name__}: {exc}")


TOL = 1e-5
CUT = "2025-12-31"  # where the old record's adjusted prices ended
SEAM = "2026-01-02"  # the first day after it
LAST_DAY = "2026-10-12"  # the fixture's last session, the lake's vouched date
SCRIPT = ROOT / "scripts" / "sync_lake.py"
FIXTURE_DIR = ROOT / "tests" / "fixtures" / "provider"
RECORD_COLUMNS = ("date", "close", "tr_index", "div_cash", "split_factor")
_SYNC: list = []


def _sync():
    """The sync script, loaded by path (once)."""
    if not _SYNC:
        if not SCRIPT.is_file():
            pytest.fail(f"A-PS-03 red: {SCRIPT.relative_to(ROOT)} does not exist")
        spec = importlib.util.spec_from_file_location("sync_lake", SCRIPT)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules["sync_lake"] = module  # dataclasses resolve annotations through sys.modules
        try:
            spec.loader.exec_module(module)
        except Exception as exc:
            pytest.fail(f"A-PS-03 red: cannot load {SCRIPT.name}: {type(exc).__name__}: {exc}")
        _SYNC.append(module)
    return _SYNC[0]


def _vti_rows() -> list[dict]:
    if not FIXTURE_DIR.is_dir():
        pytest.fail(f"A-PS-03 red: fixture directory missing: {FIXTURE_DIR.relative_to(ROOT)}")
    hits = sorted(p for p in FIXTURE_DIR.glob("*.json") if p.stem.lower().startswith("vti"))
    if not hits:
        pytest.fail(f"A-PS-03 red: no recorded fixture {FIXTURE_DIR.relative_to(ROOT)}/vti*.json")
    rows = sorted(json.loads(hits[0].read_text()), key=lambda r: r["date"])
    days = [r["date"][:10] for r in rows]
    assert CUT in days and SEAM in days, "VTI fixture must contain 2025-12-31 and 2026-01-02"
    assert days[-1] == LAST_DAY, f"VTI fixture ends {days[-1]}; the check expects {LAST_DAY}"
    assert days.index(CUT) >= 250, "VTI fixture must hold history before the cut"
    return rows


def _lake_frame(close, adj, days):
    pd = _need("pandas")
    np = _need("numpy")
    return pd.DataFrame(
        {
            "date": pd.to_datetime(days),
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "adj_close": adj,
            "volume": np.full(len(days), 1000, dtype="int64"),
        }
    )


def _write_lake(lake: Path, frame, vouched: str, generated_at: str) -> None:
    for folder in ("eod_history", "dividends", "splits"):
        (lake / folder).mkdir(parents=True, exist_ok=True)
    frame.to_parquet(lake / "eod_history" / "VTI.parquet", index=False)
    stamp = {"generated_at": generated_at}
    (lake / "_adjusted_through.json").write_text(
        json.dumps(stamp | {"method": "schwab+yfinance", "symbols": {"VTI": vouched}})
    )
    (lake / "_corporate_actions_state.json").write_text(json.dumps(stamp | {"symbols": {}}))


def _parquet_bytes(frame) -> bytes:
    buf = io.BytesIO()
    frame.to_parquet(buf, index=False)
    return buf.getvalue()


def _read_record(store, symbol: str):
    pd = _need("pandas")
    try:
        frame = pd.read_parquet(io.BytesIO(store.get(f"prices/{symbol}.parquet")))
    except KeyError:
        pytest.fail(f"A-PS-03 red: prices/{symbol}.parquet is absent from the store after the run")
    for column in RECORD_COLUMNS:
        assert column in frame.columns, f"canonical record lacks column {column}"
    return frame.sort_values("date").reset_index(drop=True)


def _manifest_symbols(store) -> dict:
    doc = json.loads(store.get("meta/manifest.json"))
    return doc["symbols"] if isinstance(doc.get("symbols"), dict) else doc


def _run(lake: Path, store, now: datetime) -> int:
    sync = _sync()
    try:
        result = sync.run_sync(lake=lake, store=store, now=now, force=True)
    except Exception as exc:
        pytest.fail(f"A-PS-03 red: run_sync raised {type(exc).__name__}: {exc}")
    return int(result.code)


if _OUTER:

    def test_a_ps_03_in_project_venv():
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
        assert proc.returncode == 0, "A-PS-03 is red inside the project virtualenv (output above)"

else:

    def test_the_lake_record_replaces_an_old_record_whole_with_no_seam(tmp_path):
        pd = _need("pandas")
        np = _need("numpy")
        store_mod = _need("portfoliosight.data.store")
        rows = _vti_rows()
        days = [r["date"][:10] for r in rows]
        close = np.array([float(r["close"]) for r in rows])
        adj = np.array([float(r["adjClose"]) for r in rows])
        div = np.array([float(r["divCash"]) for r in rows])
        split = np.array([float(r["splitFactor"]) for r in rows])
        i_cut = days.index(CUT)
        post = [i for i, d in enumerate(days) if d > CUT]
        assert days[post[0]] == SEAM and len(post) >= 100, "fixture must continue on 2026-01-02"

        # The old record: a seed-style one, an index scaled by 1.07 up to the cut (so any row of
        # it that survives is visible) and price-only rows after it, up to the end of February.
        n_old = sum(1 for d in days if d <= "2026-02-27")
        old_tr = 1.07 * adj[:n_old] / adj[0]
        old_tr[i_cut + 1 :] = np.nan
        old = pd.DataFrame(
            {
                "date": pd.to_datetime(days[:n_old]),
                "close": close[:n_old],
                "tr_index": old_tr,
                "div_cash": np.full(n_old, np.nan),
                "split_factor": np.full(n_old, np.nan),
            }
        )
        store = store_mod.LocalStore(tmp_path / "store")
        store.put("prices/VTI.parquet", _parquet_bytes(old))
        entry = {
            "name": "Vanguard Total Stock Market ETF",
            "kind": "etf",
            "tier": 1,
            "income": False,
            "source": "seed+tiingo",
            "first_date": days[0],
            "last_date": days[n_old - 1],
            "adjusted_through": CUT,
            "status": "stale",
            "reason": f"no data since {CUT}",
            "fetched_at": "2026-03-01T00:00:00+00:00",
        }
        store.put("meta/manifest.json", json.dumps({"symbols": {"VTI": entry}}).encode())

        lake = tmp_path / "lake"
        _write_lake(lake, _lake_frame(close, adj, days), LAST_DAY, "2026-10-13T01:00:00+00:00")
        code = _run(lake, store, datetime(2026, 10, 13, 14, 30, tzinfo=UTC))
        assert code == 0, f"the sync exited {code}"

        record = _read_record(store, "VTI")
        got_days = [d.strftime("%Y-%m-%d") for d in pd.to_datetime(record["date"])]
        assert got_days == days, (
            f"the record has {len(got_days)} rows from {got_days[0]} to {got_days[-1]}; "
            f"expected the lake's {len(days)} days from {days[0]} to {days[-1]}"
        )
        tr = record["tr_index"].to_numpy(dtype=float)
        assert np.isfinite(tr).all(), "price-only rows (NaN tr_index) remain after the sync"
        assert tr[0] == 1.0, "tr_index must be 1.0 on the first row"
        assert np.allclose(record["close"].to_numpy(dtype=float), close, rtol=1e-12, atol=0.0)

        # The whole record is the lake's: no row of the old (1.07-scaled) record is kept.
        whole = np.abs(tr / (adj / adj[0]) - 1.0)
        assert whole.max() <= 1e-12, f"a row differs from the lake's own index by {whole.max():.2e}"

        # Every day from 2026-01-02 on, against two references rebased to the cut: the lake's
        # adjusted close, and the section 4.1 formula recomputed here from close, dividend, split.
        both = [i for i in post if split[i] != 1.0 and div[i] > 0]
        assert not both, (
            "VTI tail has a split and a dividend on one day; the reference is ambiguous"
        )
        ref = np.ones(len(rows))
        for i in range(i_cut + 1, len(rows)):
            ref[i] = ref[i - 1] * (close[i] * split[i] + div[i]) / close[i - 1]
        for i in post:
            spliced = tr[i] / tr[i_cut]
            for name, want in (("lake", adj[i] / adj[i_cut]), ("formula", ref[i])):
                assert abs(spliced / want - 1.0) <= TOL, (
                    f"{days[i]}: the index is {spliced / want - 1.0:+.3e} off the {name} index"
                )

        # Must-not-contain: an invented one-day return where the old record ended.
        seam_return = tr[post[0]] / tr[i_cut] - 1.0
        true_return = adj[post[0]] / adj[i_cut] - 1.0
        assert not abs(seam_return - true_return) > TOL, (
            f"seam-day return {seam_return:+.6f} vs lake {true_return:+.6f}: an invented jump"
        )
        assert any(d > 0 for d in div[post]), "control: the tail holds no dividend, check is weak"

        now = _manifest_symbols(store)["VTI"]
        assert now["source"] == "lake", f"source {now['source']!r}"
        assert now["adjusted_through"] == LAST_DAY and now["last_date"] == LAST_DAY, now
        assert now["status"] == "ok", f"status {now['status']!r}"

    def test_a_rebased_history_is_rewritten_whole_with_no_seam(tmp_path):
        pd = _need("pandas")
        np = _need("numpy")
        store_mod = _need("portfoliosight.data.store")
        rows = _vti_rows()
        days = [r["date"][:10] for r in rows]
        close = np.array([float(r["close"]) for r in rows])
        adj = np.array([float(r["adjClose"]) for r in rows])
        store = store_mod.LocalStore(tmp_path / "store")
        lake = tmp_path / "lake"
        _write_lake(lake, _lake_frame(close, adj, days), LAST_DAY, "2026-10-13T01:00:00+00:00")
        assert _run(lake, store, datetime(2026, 10, 13, 14, 30, tzinfo=UTC)) == 0
        first = _read_record(store, "VTI")
        assert np.allclose(first["tr_index"].to_numpy(dtype=float), adj / adj[0], rtol=1e-12)

        # A new run: a dividend on the 20th row from the end lowers every adjusted close before
        # it by its factor, and two more sessions arrive (2026-10-13 and 2026-10-14).
        factor, k = 0.995, len(days) - 20
        new_days = [*days, "2026-10-13", "2026-10-14"]
        new_close = np.append(close, [close[-1] * 1.002, close[-1] * 1.004])
        scaled = adj * np.where(np.arange(len(days)) < k, factor, 1.0)
        new_adj = np.append(scaled, [scaled[-1] * 1.002, scaled[-1] * 1.004])
        _write_lake(
            lake,
            _lake_frame(new_close, new_adj, new_days),
            "2026-10-14",
            "2026-10-15T01:00:00+00:00",
        )
        assert _run(lake, store, datetime(2026, 10, 15, 14, 30, tzinfo=UTC)) == 0

        record = _read_record(store, "VTI")
        got_days = [d.strftime("%Y-%m-%d") for d in pd.to_datetime(record["date"])]
        assert got_days == new_days, "the rewritten record does not hold the lake's new history"
        tr = record["tr_index"].to_numpy(dtype=float)
        assert np.isfinite(tr).all() and tr[0] == 1.0
        whole = np.abs(tr / (new_adj / new_adj[0]) - 1.0)
        assert whole.max() <= 1e-12, f"a row keeps the old factor: max {whole.max():.2e} off"
        # Control: the dividend moved the index of the rows after it, so an index that only
        # appended the two new sessions to the old record would be visible above.
        old_last = first["tr_index"].to_numpy(dtype=float)[-1]
        assert abs(tr[len(days) - 1] / old_last - 1.0) > 1e-3, "control: the rebase moved nothing"
        # Must-not-contain: a jump where old-factor rows meet new-factor rows.
        step = tr[k] / tr[k - 1] - 1.0
        want = new_adj[k] / new_adj[k - 1] - 1.0
        assert abs(step - want) <= TOL, f"{new_days[k]}: step {step:+.6f} vs lake {want:+.6f}"
        entry = _manifest_symbols(store)["VTI"]
        assert entry["adjusted_through"] == "2026-10-14" and entry["last_date"] == "2026-10-14"
        assert entry["source"] == "lake" and entry["status"] == "ok"
