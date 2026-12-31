"""One alert sender, two channels: healthchecks.io and Pushover (spec 2026-11-16 section 7.3)."""

from __future__ import annotations

import logging

import pytest

from portfoliosight.data.alerts import send_alert

HC = "https://hc.example/ping/0f9e8d7c-check"
PUSH = "https://push.example/1/messages.json"
BOTH = {
    "PS_SYNC_HC_URL": HC,
    "PUSHOVER_TOKEN": "tok-123456",
    "PUSHOVER_USER": "usr-654321",
    "PS_PUSHOVER_URL": PUSH,
}


class Answer:
    def __init__(self, status_code: int):
        self.status_code = status_code


class Post:
    """Records each request; answers ``status`` or raises ``fail``."""

    def __init__(self, status: int = 200, fail: Exception | None = None):
        self.calls: list[tuple[str, object]] = []
        self.status, self.fail = status, fail

    def __call__(self, url, data=None, timeout=None):
        self.calls.append((url, data))
        assert timeout is not None and timeout <= 30
        if self.fail is not None:
            raise self.fail
        return Answer(self.status)


def test_one_request_per_channel_that_is_set_and_none_without_an_address(caplog):
    post = Post()
    assert send_alert(False, "sync failed", "BND late", env=BOTH, post=post) == [
        "healthchecks",
        "pushover",
    ]
    assert [url for url, _ in post.calls] == [f"{HC}/fail", PUSH]
    pushed = post.calls[1][1]
    assert isinstance(pushed, dict)
    assert pushed["token"] == "tok-123456" and pushed["user"] == "usr-654321"
    assert pushed["title"] == "sync failed" and pushed["message"] == "BND late"

    no_push = {"PS_SYNC_HC_URL": HC, "PUSHOVER_TOKEN": "tok-123456", "PUSHOVER_USER": "u"}
    post = Post()
    assert send_alert(False, "t", "m", env=no_push, post=post) == ["healthchecks"]
    assert [url for url, _ in post.calls] == [f"{HC}/fail"]

    post = Post()
    with caplog.at_level(logging.WARNING):
        assert send_alert(False, "t", "m", env={}, post=post) == []
    assert post.calls == []
    assert "alert not delivered: no channel configured" in caplog.text


def test_another_job_pings_its_own_address():
    env = {**BOTH, "PS_BACKUP_HC_URL": "https://hc.example/ping/backup"}
    post = Post()
    assert send_alert(True, "t", "ok", env=env, post=post, check_env="PS_BACKUP_HC_URL")
    assert [url for url, _ in post.calls] == ["https://hc.example/ping/backup"]


def test_a_success_ping_goes_to_healthchecks_only():
    post = Post()
    assert send_alert(True, "synced", "ok", env=BOTH, post=post) == ["healthchecks"]
    assert post.calls == [(HC, b"ok")]


@pytest.mark.parametrize(
    "post",
    [Post(fail=ConnectionError(f"Max retries exceeded with url: {HC}")), Post(status=503)],
)
def test_a_failed_request_never_changes_the_exit_code(post, caplog):
    with caplog.at_level(logging.INFO):
        assert send_alert(False, "t", "m", env=BOTH, post=post) == []
    assert len(post.calls) == 2
    assert "alert not delivered" in caplog.text


def test_the_alert_address_never_reaches_the_log(caplog):
    post = Post(fail=ConnectionError(f"Max retries exceeded with url: {HC} and {PUSH}"))
    with caplog.at_level(logging.DEBUG):
        send_alert(False, "t", "m", env=BOTH, post=post)
        send_alert(True, "t", "m", env=BOTH, post=Post())
    for value in (HC, PUSH, "0f9e8d7c-check", "tok-123456", "usr-654321"):
        assert value not in caplog.text
