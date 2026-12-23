"""The deploy's lake check: a backend whose nightly publishes behind the lake gate (#224) is
deployed only when the live lake record carries the two values that gate reads, which only the
laptop's sync from #221 on writes (scripts/check_lake_gate_ready.py)."""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest

from portfoliosight.data import lake as lake_mod
from portfoliosight.data import store as store_mod
from portfoliosight.data.store import LocalStore

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "check_lake_gate_ready.py"
spec = importlib.util.spec_from_file_location("check_lake_gate_ready", SCRIPT)
assert spec is not None and spec.loader is not None
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)

RECORD = {
    "generated_at": "2026-12-23T15:11:40+00:00",
    "synced_at": "2026-12-23T15:20:04+00:00",
    "symbols": {},
}
NEW_SYNC = {"started_at": "2026-12-23T14:45:02+00:00", "vouched_through": "2026-12-22"}


def _store(tmp_path: Path, record: dict | None) -> LocalStore:
    store = LocalStore(tmp_path / "store")
    if record is not None:
        store_mod.put_json(store, lake_mod.LAKE_KEY, record)
    return store


def test_a_record_from_the_new_sync_is_ready(tmp_path):
    ok, reason = check.lake_gate_ready(_store(tmp_path, RECORD | NEW_SYNC))
    assert ok, reason


@pytest.mark.parametrize(
    "record",
    [
        None,
        RECORD,  # the sync before #221 writes neither value
        RECORD | {"vouched_through": "2026-12-22"},
        RECORD | {"started_at": "2026-12-23T14:45:02+00:00"},
        RECORD | NEW_SYNC | {"started_at": "2026-12-23T14:45:02"},  # no UTC offset
        RECORD | NEW_SYNC | {"vouched_through": "Dec 22"},
    ],
    ids=["missing", "old-sync", "no-start", "no-vouched", "naive-start", "bad-date"],
)
def test_a_record_the_gate_would_refuse_is_not_ready(tmp_path, record):
    ok, reason = check.lake_gate_ready(_store(tmp_path, record))
    assert not ok
    assert "#221" in reason


def _run(tmp_path: Path, record: dict | None) -> subprocess.CompletedProcess[str]:
    store = _store(tmp_path, record)
    env = {"PS_STORE": "local", "PS_LOCAL_STORE_DIR": str(store.root), "PATH": "/usr/bin:/bin"}
    python = ROOT / ".venv" / "bin" / "python"
    return subprocess.run(
        [str(python), str(SCRIPT)], env=env, capture_output=True, text=True, check=False
    )


def test_the_script_exits_0_when_ready_and_1_with_the_reason_when_not(tmp_path):
    assert _run(tmp_path / "a", RECORD | NEW_SYNC).returncode == 0
    refused = _run(tmp_path / "b", RECORD)
    assert refused.returncode == 1
    assert "started_at" in refused.stderr and "#221" in refused.stderr


def test_make_deploy_backend_runs_the_check_before_the_deploy():
    out = subprocess.run(
        ["make", "-n", "deploy-backend", "SHA=HEAD", "PS_ENV_FILE=/dev/null"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    assert out.index("check_lake_gate_ready.py") < out.index("deploy_ks001.sh")
