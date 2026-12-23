"""A-PS-07 — served means current.

Claim: a symbol's manifest status is ok exactly when last_date >= D - 10 and adjusted_through >=
D - 10 trading days; a seed record follows the same date rule and is never pending; a served
symbol that falls behind becomes stale and recovers to ok when new data arrives through the lake
sync; meta/symbols.json lists ok symbols only with tiers_served derived from them; an unavailable
symbol stays unavailable, with no record invented for it, until the lake vouches it.

Changed 2026-12-09 twice. First (#221, owner decision PS-Div-Q2): 3 sessions became 10 and a seed
is never pending. Second (this change, same decision; note
docs/reviews/2026-12-09_gate-change_a-ps-07-lake-sequence.md): the downloader the day sequence
drove (`download.run`, a Tiingo walk) is retired (single price source spec 2026-11-16 section 9,
P5). The sequence now drives the lake sync (`run_sync`), the way fresh data arrives. The status
boundary leg is unchanged.

Pinned interface (the product must provide exactly this):
- `portfoliosight.data.manifest.status_for(entry, d_g) -> str`: a pure function over one manifest
  entry (ISO date strings) and `d_g` (`datetime.date`): `"ok"` when `last_date` and
  `adjusted_through` are both on or after the XNYS session ten sessions before `d_g`, else
  `"stale"`, whatever the entry's `source` (`"seed"` included); never `"pending"`.
- `scripts/sync_lake.py`, loaded by path: `run_sync(*, lake, store, now, force=False,
  dry_run=False, ...) -> SyncResult` with an integer `code`. The sync reads QSE's lake (as in
  A-PS-04), takes every symbol of the repository's universe (`data/universes/tiers.json`: VTI
  tier 1, SGOV tier 2, AAPL tier 3) that the lake vouches within ten sessions of its latest
  vouched session, writes its record and an entry `source: lake` whose status is the date rule
  against `D_G = portfoliosight.data.calendar.generation_date(now)`, keeps the entries of other
  symbols as they are (an `unavailable` one stays so), and rewrites `meta/manifest.json` and
  `meta/symbols.json`. A symbol taken earlier that the lake no longer vouches inside the window
  keeps its record and becomes `stale` by the date rule.
- The nightly's recompute, as the nightly calls it before a build: `manifest.load_manifest(store)`,
  `manifest.restatus(manifest, d_g)` (every entry's status by the date rule, `unavailable` kept),
  `manifest.write_catalog(store, manifest, catalog_at)` (writes `meta/manifest.json` and
  `meta/symbols.json`).
- `meta/symbols.json` = `{"catalog_at": iso, "tiers_served": [int...], "symbols": [{"id", "name",
  "kind", "tier", "first_date"}]}` listing exactly the manifest's `ok` ids.
- `portfoliosight.data.store.LocalStore`; the canonical record and the manifest (shared pins).
"""

from __future__ import annotations

import importlib
import io
import json
import math
import os
import subprocess
import sys
from datetime import date, datetime, time, timedelta, timezone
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
        pytest.fail(f"A-PS-07 red: cannot import {module}: {type(exc).__name__}: {exc}")


RECORD_START = date(2025, 11, 3)
SERVED_WITHIN = 10  # XNYS sessions (spec 2026-11-16 section 7.1)
NOT_SERVED = ("pending", "stale", "unavailable")
_SESSIONS: list[date] = []


def _sessions() -> list[date]:
    if not _SESSIONS:
        xc = _need("exchange_calendars")
        cal = xc.get_calendar("XNYS")
        _SESSIONS.extend(s.date() for s in cal.sessions_in_range("2025-10-01", "2026-12-31"))
    return _SESSIONS


def _back(day: date, n: int) -> date:
    """The XNYS session n sessions before `day` (itself a session)."""
    sessions = _sessions()
    return sessions[sessions.index(day) - n]


def _expected_dg(run_at: datetime) -> date:
    """Spec section 4.2, recomputed here: last XNYS close >= 6 h before 02:00 Los Angeles."""
    from zoneinfo import ZoneInfo

    pd = _need("pandas")
    xc = _need("exchange_calendars")
    la = ZoneInfo("America/Los_Angeles")
    la_day = run_at.astimezone(la).date()
    cutoff = pd.Timestamp(datetime.combine(la_day, time(2, 0), tzinfo=la) - timedelta(hours=6))
    cal = xc.get_calendar("XNYS")
    lo = pd.Timestamp(la_day - timedelta(days=15))
    for session in reversed(cal.sessions_in_range(lo, pd.Timestamp(la_day))):
        if cal.session_close(session) <= cutoff.tz_convert("UTC"):
            return session.date()
    pytest.fail("A-PS-07: no XNYS session found in the 15 days before the run date")


def _as_date(value) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def _close(symbol: str, day: date) -> float:
    seed = sum(ord(c) for c in symbol)
    return (
        80.0 + seed % 40 + 0.02 * (day.toordinal() % 500) + math.sin(day.toordinal() * 0.7 + seed)
    )


SCRIPT = ROOT / "scripts" / "sync_lake.py"
FIXTURE_LAKE = ROOT / "tests" / "fixtures" / "lake"
LAKE_FILE = {"MSFT": "AAPL"}  # MSFT's lake file is AAPL's rows: the fixture lake has three files
_SYNC: list = []


def _sync():
    """The sync script, loaded by path (once)."""
    if not _SYNC:
        import importlib.util

        if not SCRIPT.is_file():
            pytest.fail(f"A-PS-07 red: {SCRIPT.relative_to(ROOT)} does not exist")
        spec = importlib.util.spec_from_file_location("sync_lake", SCRIPT)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules["sync_lake"] = module  # dataclasses resolve annotations through sys.modules
        try:
            spec.loader.exec_module(module)
        except Exception as exc:
            pytest.fail(f"A-PS-07 red: cannot load {SCRIPT.name}: {type(exc).__name__}: {exc}")
        _SYNC.append(module)
    return _SYNC[0]


def _write_lake(base: Path, name: str, day: date, vouched: dict[str, date]) -> Path:
    """The fixture lake in QSE's layout as it stands on `day`: each symbol's rows end on its
    vouched date, and QSE's run was stamped at 03:00 UTC that day."""
    pd = _need("pandas")
    lake = base / name
    for folder in ("eod_history", "dividends", "splits"):
        (lake / folder).mkdir(parents=True)
    for symbol, through in vouched.items():
        frame = pd.read_parquet(FIXTURE_LAKE / f"{LAKE_FILE.get(symbol, symbol)}.parquet")
        frame = frame[pd.to_datetime(frame["date"]) <= pd.Timestamp(through)]
        frame.to_parquet(lake / "eod_history" / f"{symbol}.parquet", index=False)
    stamp = {"generated_at": f"{day.isoformat()}T03:00:00+00:00"}
    (lake / "_adjusted_through.json").write_text(
        json.dumps(
            stamp
            | {
                "method": "schwab+yfinance",
                "symbols": {s: d.isoformat() for s, d in vouched.items()},
            }
        )
    )
    (lake / "_corporate_actions_state.json").write_text(json.dumps(stamp | {"symbols": {}}))
    return lake


def _put_record(store, symbol: str, prices_through: date, adjusted_through: date):
    pd = _need("pandas")
    np = _need("numpy")
    days = [d for d in _sessions() if RECORD_START <= d <= prices_through]
    closes = np.array([_close(symbol, d) for d in days])
    tr = closes / closes[0]
    tr[np.array([d > adjusted_through for d in days])] = np.nan  # price-only rows
    seeded = prices_through != adjusted_through
    frame = pd.DataFrame(
        {
            "date": pd.to_datetime(days),
            "close": closes,
            "tr_index": tr,
            "div_cash": np.full(len(days), np.nan if seeded else 0.0),
            "split_factor": np.full(len(days), np.nan if seeded else 1.0),
        }
    )
    buf = io.BytesIO()
    frame.to_parquet(buf, index=False)
    store.put(f"prices/{symbol}.parquet", buf.getvalue())


def _entry(name, kind, tier, source, status, last, adjusted, reason=None) -> dict:
    return {
        "name": name,
        "kind": kind,
        "tier": tier,
        "income": False,
        "source": source,
        "first_date": RECORD_START.isoformat() if last else None,
        "last_date": last.isoformat() if last else None,
        "adjusted_through": adjusted.isoformat() if adjusted else None,
        "status": status,
        "reason": reason,
        "fetched_at": "2026-02-21T10:00:00+00:00" if source != "seed" and last else None,
    }


def _manifest(store) -> dict:
    doc = json.loads(store.get("meta/manifest.json"))
    assert isinstance(doc.get("symbols"), dict), "meta/manifest.json must be {'symbols': {...}}"
    return doc["symbols"]


def _check_catalog(store, want_status: dict[str, str], step: str):
    """The manifest statuses, and symbols.json as exactly the ok ids with their tiers."""
    entries = _manifest(store)
    got_status = {symbol: entries.get(symbol, {}).get("status") for symbol in want_status}
    assert got_status == want_status, f"{step}: statuses {got_status}, expected {want_status}"
    try:
        catalog = json.loads(store.get("meta/symbols.json"))
    except KeyError:
        pytest.fail(f"A-PS-07 red: {step}: meta/symbols.json was not written")
    for key in ("catalog_at", "tiers_served", "symbols"):
        assert key in catalog, f"{step}: meta/symbols.json lacks {key!r}"
    listed = [s["id"] for s in catalog["symbols"]]
    assert len(listed) == len(set(listed)), f"{step}: duplicate ids in symbols.json"
    ok_ids = {s for s, status in want_status.items() if status == "ok"}
    assert set(listed) == ok_ids, (
        f"{step}: symbols.json lists {sorted(listed)}, ok ids are {sorted(ok_ids)}"
    )
    for symbol, status in want_status.items():
        if status in NOT_SERVED:
            assert symbol not in listed, f"{step}: {status} symbol {symbol} is in symbols.json"
    assert set(listed) == {s for s, e in entries.items() if e.get("status") == "ok"}, (
        f"{step}: symbols.json disagrees with the manifest it was derived from"
    )
    want_tiers = sorted({entries[s]["tier"] for s in ok_ids})
    assert catalog["tiers_served"] == want_tiers, (
        f"{step}: tiers_served {catalog['tiers_served']}, expected {want_tiers}"
    )
    for row in catalog["symbols"]:
        entry = entries[row["id"]]
        for key in ("name", "kind", "tier", "first_date"):
            assert row.get(key) == entry[key], (
                f"{step}: symbols.json {row['id']}.{key} = {row.get(key)!r}"
            )
    return entries


if _OUTER:

    def test_a_ps_07_in_project_venv():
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
        assert proc.returncode == 0, "A-PS-07 is red inside the project virtualenv (output above)"

else:

    def test_status_rule_boundaries_on_the_xnys_calendar():
        manifest = _need("portfoliosight.data.manifest")
        sessions = _sessions()
        days = [d for d in sessions if date(2026, 1, 12) <= d <= date(2026, 12, 4)][::4]
        assert len(days) >= 50
        n = SERVED_WITHIN
        cases = 0
        for d_g in days:
            assert _back(d_g, n) < d_g and _back(d_g, n + 1) < _back(d_g, n)
            for a in range(0, n + 3):  # last_date is a sessions behind D
                for b in range(0, n + 3):  # adjusted_through is b sessions behind D
                    for source, prior in (
                        ("tiingo", "ok"),
                        ("seed+tiingo", "stale"),
                        ("seed", "pending"),
                    ):
                        entry = _entry("F", "etf", 2, source, prior, _back(d_g, a), _back(d_g, b))
                        want = "ok" if a <= n and b <= n else "stale"
                        try:
                            got = manifest.status_for(entry, d_g)
                        except Exception as exc:
                            pytest.fail(f"A-PS-07 red: status_for raised {exc!r}")
                        assert got == want, (
                            f"D={d_g} last_date=D-{a} adjusted_through=D-{b} ({source}): "
                            f"{got!r}, expected {want!r}"
                        )
                        cases += 1
            # The two boundary days by name.
            at10 = _entry("F", "etf", 2, "tiingo", "ok", d_g, _back(d_g, n))
            at11 = _entry("F", "etf", 2, "tiingo", "ok", d_g, _back(d_g, n + 1))
            assert manifest.status_for(at10, d_g) == "ok"
            assert manifest.status_for(at11, d_g) != "ok", (
                f"adjusted_through = D-11 served at D={d_g}"
            )
            late = _entry("F", "etf", 2, "tiingo", "ok", _back(d_g, n + 1), d_g)
            assert manifest.status_for(late, d_g) != "ok", f"last_date = D-11 served at D={d_g}"
            # A seed record follows the same date rule and is never pending.
            seed = _entry("F", "stock", 3, "seed", "pending", d_g, _back(d_g, 40))
            assert manifest.status_for(seed, d_g) == "stale", "an old seed record is not stale"
            fresh_seed = _entry("F", "stock", 3, "seed", "pending", d_g, d_g)
            assert manifest.status_for(fresh_seed, d_g) == "ok", "a current seed record not served"
            edge_seed = _entry("F", "stock", 3, "seed", "pending", _back(d_g, n), _back(d_g, n))
            assert manifest.status_for(edge_seed, d_g) == "ok"
        assert cases == len(days) * (n + 3) * (n + 3) * 3, f"{cases} boundary cases checked"
        # Trading days, not calendar days: across Thanksgiving week D-10 sessions is 15 calendar
        # days back (2026-11-26 is not a session).
        d_g = date(2026, 12, 2)
        assert _back(d_g, n) == date(2026, 11, 17) and _back(d_g, n + 1) == date(2026, 11, 16)
        edge = _entry("F", "etf", 1, "tiingo", "ok", date(2026, 11, 17), date(2026, 11, 17))
        assert manifest.status_for(edge, d_g) == "ok", "D-10 must count XNYS sessions"
        over = _entry("F", "etf", 1, "tiingo", "ok", date(2026, 11, 16), date(2026, 11, 16))
        assert manifest.status_for(over, d_g) == "stale", "D-11 must not be served"

    def test_statuses_and_catalog_over_a_sequence_of_days(tmp_path):
        manifest = _need("portfoliosight.data.manifest")
        store_mod = _need("portfoliosight.data.store")
        sync = _sync()
        store = store_mod.LocalStore(tmp_path / "store")
        feb4, feb11, feb20, feb23, feb26, feb27 = (
            date(2026, 2, d) for d in (4, 11, 20, 23, 26, 27)
        )
        # Independent calendar facts the sequence relies on (2026-02-16 is not a session).
        assert _back(feb20, 11) == feb4 and _back(feb23, 10) < feb11
        assert _back(feb26, 10) == feb11 and _back(feb27, 11) == feb11 and _back(feb27, 10) != feb11
        assert _back(feb20, 10) > date(2026, 1, 30)

        # OKA = VTI (current), STL = SGOV (stale, records at 02-04), SEED = AAPL (prices current,
        # adjustments old), SEED2 = a seed with both current, GONE = an unavailable symbol nobody vouches, MSFT = an unavailable symbol the lake vouches on 03-03. The
        # two seeds are stored "pending", as the old rule wrote them; a run recomputes them.
        _put_record(store, "VTI", feb20, feb20)
        _put_record(store, "SGOV", feb4, feb4)
        _put_record(store, "AAPL", feb20, date(2026, 1, 30))
        _put_record(store, "SEED2", feb20, feb20)
        entries = {
            "VTI": _entry("Oka ETF", "etf", 1, "tiingo", "ok", feb20, feb20),
            "SGOV": _entry("Stale Fund", "etf", 2, "tiingo", "stale", feb4, feb4),
            "AAPL": _entry("Seeded Co", "stock", 3, "seed", "pending", feb20, date(2026, 1, 30)),
            "SEED2": _entry("Seeded Two", "stock", 3, "seed", "pending", feb20, feb20),
            "GONE": _entry(
                "Gone Fund", "mutual_fund", 2, "tiingo", "unavailable", None, None, "no data"
            ),
            "MSFT": _entry(
                "Waiting Co", "stock", 1, "tiingo", "unavailable", None, None, "no data"
            ),
        }
        store.put("meta/manifest.json", json.dumps({"symbols": entries}).encode())
        before_gone = store.get("meta/manifest.json")

        def step(day: date, expect_dg: date, vouched: dict[str, date] | None):
            """One day: the lake as QSE left it (None = no new lake run), then the sync."""
            now = datetime.combine(day, time(12, 5), tzinfo=timezone.utc)
            assert _expected_dg(now) == expect_dg, "test calendar: unexpected D_G"
            if vouched is not None:
                lake = _write_lake(tmp_path, f"lake_{day.isoformat()}", day, vouched)
                try:
                    result = sync.run_sync(lake=lake, store=store, now=now, force=True)
                except Exception as exc:
                    pytest.fail(f"A-PS-07 red: run_sync on {day} raised {exc!r}")
                assert result.code == 0, f"the sync on {day} exited {result.code}"
            # The nightly's recompute (spec 2026-11-16 section 3.1): every entry's status against
            # D_G, whatever wrote it, and the catalog rewritten.
            catalog = manifest.load_manifest(store)
            manifest.restatus(catalog, expect_dg)
            manifest.write_catalog(store, catalog, now)

        # Monday 02-23 (D_G = Fri 02-20): the lake has VTI through 02-20 and SGOV only through
        # 02-04 (eleven sessions back). The seeds follow the date rule, never pending: AAPL's
        # adjustments end 01-30, more than ten sessions back, so it is stale; SEED2 is ok.
        step(date(2026, 2, 23), feb20, {"VTI": feb20, "SGOV": feb4})
        want = {
            "VTI": "ok",
            "SGOV": "stale",
            "AAPL": "stale",
            "SEED2": "ok",
            "GONE": "unavailable",
            "MSFT": "unavailable",
        }
        now = _check_catalog(store, want, "02-23")
        assert now["AAPL"]["last_date"] == feb20.isoformat(), "test setup: AAPL's prices current"
        assert now["SGOV"]["status"] == "stale" and now["SGOV"]["last_date"] == feb4.isoformat()

        # Tuesday 02-24 (D_G = 02-23): new data. VTI and AAPL are vouched through 02-23, SGOV
        # only through 02-11 (inside the ten sessions): stale -> ok for SGOV and for AAPL.
        step(date(2026, 2, 24), feb23, {"VTI": feb23, "SGOV": feb11, "AAPL": feb23})
        want = {
            "VTI": "ok",
            "SGOV": "ok",
            "AAPL": "ok",
            "SEED2": "ok",
            "GONE": "unavailable",
            "MSFT": "unavailable",
        }
        now = _check_catalog(store, want, "02-24")
        assert now["SGOV"]["last_date"] == feb11.isoformat()
        assert now["AAPL"]["source"] == "lake", f"AAPL source {now['AAPL']['source']!r}"
        assert now["AAPL"]["adjusted_through"] == feb23.isoformat()
        assert now["SEED2"]["source"] == "seed" and now["SEED2"]["adjusted_through"] == "2026-02-20"

        # Friday 02-27 (D_G = 02-26): SGOV stays at 02-11 = D-10 sessions: still ok.
        step(date(2026, 2, 27), feb26, {"VTI": feb26, "SGOV": feb11, "AAPL": feb26})
        now = _check_catalog(store, want, "02-27")
        assert now["SGOV"]["last_date"] == feb11.isoformat() == now["SGOV"]["adjusted_through"]

        # Saturday 02-28 (D_G = 02-27): SGOV is now eleven sessions behind: ok -> stale.
        step(date(2026, 2, 28), feb27, {"VTI": feb27, "SGOV": feb11, "AAPL": feb27})
        want = {
            "VTI": "ok",
            "SGOV": "stale",
            "AAPL": "ok",
            "SEED2": "ok",
            "GONE": "unavailable",
            "MSFT": "unavailable",
        }
        now = _check_catalog(store, want, "02-28")
        assert now["SGOV"]["status"] != "ok" and now["SGOV"]["last_date"] == feb11.isoformat()

        # Sunday 03-01 (D_G = 02-27, the 1st of the month): new data restores SGOV (stale -> ok).
        # The unavailable symbol is not touched: still unavailable, with its reason, no record.
        step(date(2026, 3, 1), feb27, {"VTI": feb27, "SGOV": feb27, "AAPL": feb27})
        want = {
            "VTI": "ok",
            "SGOV": "ok",
            "AAPL": "ok",
            "SEED2": "ok",
            "GONE": "unavailable",
            "MSFT": "unavailable",
        }
        now = _check_catalog(store, want, "03-01")
        assert now["SGOV"]["last_date"] == feb27.isoformat()
        assert now["GONE"]["reason"], "an unavailable symbol must carry a reason"
        assert now["GONE"]["last_date"] is None and not store.exists("prices/GONE.parquet")
        assert json.loads(before_gone)["symbols"]["GONE"] == {
            k: now["GONE"][k] for k in json.loads(before_gone)["symbols"]["GONE"]
        }, "the unavailable symbol's entry changed"

        # Monday 03-02 (D_G = 02-27): no lake run; the recompute alone; nothing moves.
        step(date(2026, 3, 2), feb27, None)
        _check_catalog(store, want, "03-02")
        assert not store.exists("prices/GONE.parquet"), "a record was invented for GONE"
        assert not store.exists("prices/MSFT.parquet"), "a record was invented for MSFT"

        # Tuesday 03-03 (D_G = 03-02): the lake vouches MSFT, which was unavailable all along:
        # it is served from the lake's record, `ok`, in the catalog. GONE, nobody vouches, stays.
        mar2 = date(2026, 3, 2)
        step(date(2026, 3, 3), mar2, {"VTI": mar2, "SGOV": mar2, "AAPL": mar2, "MSFT": mar2})
        want = {"VTI": "ok", "SGOV": "ok", "AAPL": "ok", "SEED2": "ok", "GONE": "unavailable"}
        want["MSFT"] = "ok"
        now = _check_catalog(store, want, "03-03")
        assert now["MSFT"]["source"] == "lake" and now["MSFT"]["adjusted_through"] == "2026-03-02"
        assert now["MSFT"]["reason"] is None and now["MSFT"]["tier"] == 1
        assert store.exists("prices/MSFT.parquet") and not store.exists("prices/GONE.parquet")
        assert now["GONE"]["status"] == "unavailable" and now["GONE"]["last_date"] is None
