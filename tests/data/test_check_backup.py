"""The weekly backup check: one fresh backup, the comparison, one ping (spec 5.3)."""

from __future__ import annotations

import logging
from datetime import datetime

import pytest

from portfoliosight.data.store import LocalStore
from scripts import check_backup

HC = "https://hc.example/ping/77aa-backup-check"
FILES = {"meta/current.json": b'{"v":"2026-12-31"}', "prices/VTI.parquet": b"price=100.00"}
FIRST, RETRY = datetime(2027, 1, 1, 14, 15), datetime(2027, 1, 1, 16, 15)
NEXT_WEEK = datetime(2027, 1, 8, 14, 15)


class Pings:
    """A ``post`` that records each request and answers ``status``."""

    def __init__(self, status: int = 200):
        self.calls: list[tuple[str, bytes]] = []
        self.status = status

    def __call__(self, url, data=b"", timeout=None):
        self.calls.append((url, data))
        return type("Answer", (), {"status_code": self.status})()


class Job:
    """The job on a local store, with a backup command that copies it like the real script."""

    def __init__(self, tmp_path, monkeypatch):
        self.bucket, self.folder = LocalStore(tmp_path / "bucket"), tmp_path / "copy"
        for key, data in FILES.items():
            self.bucket.put(key, data)
        self.state = tmp_path / "state" / "check_backup.ok"
        self.backup = tmp_path / "backup.sh"
        self.log = tmp_path / "backups.txt"
        self.backup_does("")
        monkeypatch.setattr(check_backup, "BACKUP", self.backup)
        monkeypatch.setattr(check_backup, "FOLDER", self.folder)
        monkeypatch.setenv("PS_STORE", "local")
        monkeypatch.setenv("PS_LOCAL_STORE_DIR", str(self.bucket.root))
        monkeypatch.setenv("PS_BACKUP_HC_URL", HC)
        monkeypatch.delenv("PS_SYNC_HC_URL", raising=False)
        for name in ("PUSHOVER_TOKEN", "PUSHOVER_USER", "PS_PUSHOVER_URL"):
            monkeypatch.delenv(name, raising=False)

    def backup_does(self, after: str) -> None:
        """The next backups copy the store and then run the shell line *after*."""
        self.backup.write_text(
            "#!/bin/bash\nset -e\n"
            f'echo run >> "{self.log}"\nmkdir -p "{self.folder}"\n'
            f'cp -r "{self.bucket.root}/." "{self.folder}/"\ncd "{self.folder}"\n{after}\n'
        )
        self.backup.chmod(0o755)

    def run(self, now: datetime, pings: Pings) -> int:
        return check_backup.main(["--state", str(self.state)], now=now, post=pings)

    def backups(self) -> int:
        return len(self.log.read_text().splitlines()) if self.log.exists() else 0


@pytest.fixture
def job(tmp_path, monkeypatch) -> Job:
    return Job(tmp_path, monkeypatch)


def test_a_good_backup_sends_one_success_and_the_retry_does_nothing(job):
    pings = Pings()
    assert job.run(FIRST, pings) == 0
    assert [url for url, _ in pings.calls] == [HC]
    assert b"all 2 files" in pings.calls[0][1]
    assert job.run(RETRY, pings) == 0
    assert len(pings.calls) == 1 and job.backups() == 1


def test_the_next_week_checks_again(job):
    pings = Pings()
    assert job.run(FIRST, pings) == 0 and job.run(NEXT_WEEK, pings) == 0
    assert len(pings.calls) == 2 and job.backups() == 2


@pytest.mark.parametrize(
    ("damage", "named"),
    [
        ("printf price=999.99 > prices/VTI.parquet", b"different content: prices/VTI.parquet"),
        ("rm prices/VTI.parquet", b"only in the store: prices/VTI.parquet"),
        ("exit 4", b"exit status 4"),
    ],
)
def test_a_bad_backup_waits_for_the_retry_and_then_turns_the_alert_red(job, damage, named):
    job.backup_does(damage)
    pings = Pings()
    assert job.run(FIRST, pings) == 1
    assert pings.calls == []
    assert job.run(RETRY, pings) == 1
    assert [url for url, _ in pings.calls] == [f"{HC}/fail"]
    assert named in pings.calls[0][1]


def test_a_retry_that_is_good_sends_the_success(job):
    job.backup_does("exit 2")
    pings = Pings()
    assert job.run(FIRST, pings) == 1
    job.backup_does("")
    assert job.run(RETRY, pings) == 0
    assert [url for url, _ in pings.calls] == [HC]


def test_a_success_that_did_not_arrive_is_sent_by_the_retry(job):
    assert job.run(FIRST, Pings(status=503)) == 1
    pings = Pings()
    assert job.run(RETRY, pings) == 0
    assert [url for url, _ in pings.calls] == [HC]


def test_a_crash_turns_the_alert_red_and_keeps_the_address_out_of_the_log(job, monkeypatch, caplog):
    def broken():
        raise RuntimeError(f"no route to {HC}")

    monkeypatch.setattr(check_backup.store_mod, "store_from_env", broken)
    pings = Pings()
    with caplog.at_level(logging.DEBUG):
        assert job.run(RETRY, pings) == 1
    assert [url for url, _ in pings.calls] == [f"{HC}/fail"]
    assert b"RuntimeError" in pings.calls[0][1]
    assert "77aa-backup-check" not in caplog.text


def test_the_folder_compared_is_the_one_the_backup_writes():
    mirror = check_backup.FOLDER
    script = check_backup.BACKUP.read_text()
    assert f'MOUNT="{mirror.parent}"\nMIRROR="${{MOUNT}}/{mirror.name}"' in script


def test_the_store_is_only_read(job):
    before = {key: job.bucket.get(key) for key in job.bucket.list()}
    job.backup_does("rm prices/VTI.parquet; echo extra > prices/EXTRA.parquet")
    assert job.run(RETRY, Pings()) == 1
    assert {key: job.bucket.get(key) for key in job.bucket.list()} == before
