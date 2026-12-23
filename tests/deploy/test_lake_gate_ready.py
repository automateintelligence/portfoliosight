"""The deploy's lake check: a backend whose nightly publishes behind the lake gate (#224) is
deployed only when the live lake record carries the two values that gate reads, which only the
laptop's sync from #221 on writes (scripts/check_lake_gate_ready.py)."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from datetime import UTC, datetime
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
# Wednesday 2026-12-23, 10:00 in California: the latest closed session is Tuesday 2026-12-22.
NOW = datetime(2026, 12, 23, 18, 0, tzinfo=UTC)


def _store(tmp_path: Path, record: dict | None) -> LocalStore:
    store = LocalStore(tmp_path / "store")
    if record is not None:
        store_mod.put_json(store, lake_mod.LAKE_KEY, record)
    return store


def test_a_record_from_the_new_sync_is_ready(tmp_path):
    ok, reason = check.lake_gate_ready(_store(tmp_path, RECORD | NEW_SYNC), NOW)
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
        # A run that started before its own date's close: the gate refuses that date.
        RECORD | NEW_SYNC | {"started_at": "2026-12-22T20:30:00+00:00"},
        # A sync that stopped: six sessions behind 2026-12-22.
        RECORD | {"started_at": "2026-12-15T14:45:00+00:00", "vouched_through": "2026-12-14"},
    ],
    ids=[
        "missing",
        "old-sync",
        "no-start",
        "no-vouched",
        "naive-start",
        "bad-date",
        "before-close",
        "stale",
    ],
)
def test_a_record_the_gate_would_refuse_is_not_ready(tmp_path, record):
    ok, reason = check.lake_gate_ready(_store(tmp_path, record), NOW)
    assert not ok
    assert "#221" in reason


def test_a_record_four_sessions_behind_is_still_ready(tmp_path):
    record = RECORD | {"started_at": "2026-12-17T14:45:00+00:00", "vouched_through": "2026-12-16"}
    ok, reason = check.lake_gate_ready(_store(tmp_path, record), NOW)
    assert ok, reason


def test_the_script_reads_only_r2(tmp_path):
    store = _store(tmp_path, RECORD | NEW_SYNC)
    env = {"PS_STORE": "local", "PS_LOCAL_STORE_DIR": str(store.root), "PATH": "/usr/bin:/bin"}
    run = subprocess.run(
        [sys.executable, str(SCRIPT)], env=env, capture_output=True, text=True, check=False
    )
    assert run.returncode == 1
    assert "R2" in run.stderr


def _make_gate(tmp_path: Path, sha: str, check_exit: int) -> tuple[int, bool]:
    """``make check-lake-gate`` in a folder whose ``.venv/bin/python`` is a stand-in that records
    its call and exits *check_exit*; git answers from this repository. Returns make's exit code
    and whether the stand-in ran."""
    work = tmp_path / sha[:8]
    (work / ".venv" / "bin").mkdir(parents=True)
    called = work / "called"
    stand_in = work / ".venv" / "bin" / "python"
    stand_in.write_text(f"#!/bin/sh\ntouch {called}\nexit {check_exit}\n")
    stand_in.chmod(0o755)
    (work / "Makefile").write_bytes((ROOT / "Makefile").read_bytes())
    git_dir = subprocess.run(
        ["git", "rev-parse", "--absolute-git-dir"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    env = {**os.environ, "GIT_DIR": git_dir}
    run = subprocess.run(
        ["make", "-s", "check-lake-gate", f"SHA={sha}", "PS_ENV_FILE=/dev/null"],
        cwd=work,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    return run.returncode, called.exists()


def _sha(rev: str) -> str:
    return subprocess.run(
        ["git", "rev-parse", rev], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()


# The first commit with the publish gate (#224) and the one before it.
GATE_COMMIT = "6bfee39d"


def test_make_runs_the_check_for_a_commit_with_the_gate_and_stops_when_it_fails(tmp_path):
    sha = _sha(GATE_COMMIT)
    assert _make_gate(tmp_path / "pass", sha, 0) == (0, True)
    code, ran = _make_gate(tmp_path / "fail", sha, 1)
    assert ran and code != 0


def test_make_skips_the_check_for_a_rollback_before_the_gate(tmp_path):
    assert _make_gate(tmp_path, _sha(f"{GATE_COMMIT}^"), 1) == (0, False)


def test_deploy_backend_runs_the_check_before_the_deploy():
    out = subprocess.run(
        ["make", "-n", "deploy-backend", "SHA=HEAD", "PS_ENV_FILE=/dev/null"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    assert out.index("check_lake_gate_ready.py") < out.index("deploy_ks001.sh")
