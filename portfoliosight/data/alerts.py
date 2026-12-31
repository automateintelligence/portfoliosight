"""One alert sender for the laptop jobs, two channels (spec 2026-11-16 section 7.3).

healthchecks.io gets every ping: a success, or a failure at its address with ``/fail``; it also
alarms when the pings stop (the laptop is off). Pushover gets failures only, and only once all
three of its names are set, so it starts working the day the owner sets them, with no code
change. Every address and key comes from the environment: ``PS_SYNC_HC_URL`` (the lake sync),
``PS_BACKUP_HC_URL`` (the weekly backup check);
``PUSHOVER_TOKEN``, ``PUSHOVER_USER`` and ``PS_PUSHOVER_URL`` (the messages address). None of
them is ever logged, and a request that fails never stops or fails the job.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from typing import Any

from portfoliosight.data.secrets import install_redaction

HC_ENV = "PS_SYNC_HC_URL"
BACKUP_HC_ENV = "PS_BACKUP_HC_URL"
PUSHOVER_TOKEN_ENV = "PUSHOVER_TOKEN"
PUSHOVER_USER_ENV = "PUSHOVER_USER"
PUSHOVER_URL_ENV = "PS_PUSHOVER_URL"
ALERT_NAMES = (HC_ENV, PUSHOVER_TOKEN_ENV, PUSHOVER_USER_ENV, PUSHOVER_URL_ENV)
TIMEOUT = 10.0
MAX_MESSAGE_CHARS = 1000  # Pushover's limit is 1024

logger = logging.getLogger(__name__)
install_redaction([logger.name])
Post = Callable[..., Any]


def _setting(env: Mapping[str, str], name: str) -> str:
    return (env.get(name) or "").strip()


def _deliver(post: Post, channel: str, url: str, data: Any) -> bool:
    """One request; True when the channel accepted it. Only the error's type is logged: an
    HTTP library's error text carries the address."""
    try:
        answer = post(url, data=data, timeout=TIMEOUT)
    except Exception as exc:  # a failed alert never fails the sync
        logger.warning("%s request failed: %s", channel, type(exc).__name__)
        return False
    status = getattr(answer, "status_code", None)
    if not isinstance(status, int) or not 200 <= status < 300:
        logger.warning("%s answered %s", channel, status)
        return False
    return True


def send_alert(
    ok: bool,
    title: str,
    message: str,
    *,
    env: Mapping[str, str],
    post: Post,
    check_env: str = HC_ENV,
) -> list[str]:
    """Send one ping; the channels that accepted it (``"healthchecks"``, ``"pushover"``).

    A success goes to healthchecks.io only; a failure to healthchecks.io (``/fail``) and to
    Pushover when its three names are set. ``check_env`` names the job's own healthchecks.io
    address: one check per job, or one job's success would hide the other's failure. A channel whose
    names are not set gets no request.
    Never raises.
    """
    text = message[:MAX_MESSAGE_CHARS]
    accepted: list[str] = []
    configured = 0
    check = _setting(env, check_env)
    if check:
        configured += 1
        url = check.rstrip("/") + ("" if ok else "/fail")
        if _deliver(post, "healthchecks", url, text.encode("utf-8")):
            accepted.append("healthchecks")
    pushover = [
        _setting(env, name) for name in (PUSHOVER_TOKEN_ENV, PUSHOVER_USER_ENV, PUSHOVER_URL_ENV)
    ]
    if not ok and all(pushover):
        configured += 1
        token, user, url = pushover
        data = {"token": token, "user": user, "title": title[:250], "message": text}
        if _deliver(post, "pushover", url, data):
            accepted.append("pushover")
    if not ok and not accepted:
        why = "no channel configured" if configured == 0 else "every channel failed"
        logger.warning("alert not delivered: %s", why)
    return accepted
