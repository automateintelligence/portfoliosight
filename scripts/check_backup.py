"""The weekly check of the laptop backup (spec 5.3): one fresh backup, then compare every file.

    python scripts/check_backup.py [FOLDER] [--state FILE]

A laptop cron job, Fridays at 14:15 and again at 16:15 (America/Los_Angeles), one line:

    15 14,16 * * 5 $HOME/programming/portfoliosight/.venv/bin/python \\
        $HOME/programming/portfoliosight/scripts/check_backup.py \\
        >> $HOME/.local/state/portfoliosight/check_backup.log 2>&1

It runs ``scripts/r2_backup.sh`` as the nightly backup does, then reads every file back from the
drive and from the store (``scripts/compare_backup.py``). Equal bytes prove that a restore would
bring back what the store holds; nothing is restored and the store is only read. A success pings
``PS_BACKUP_HC_URL``. A failure at 14:15 is only logged, because a file written to the store
between the backup and the comparison also shows as a difference; the run at 16:15 tries again and
reports a failure. After a reported success that run does nothing. It starts at a quarter past
because the server's nightly can write at a full hour.
"""

from __future__ import annotations

import argparse
import logging
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import requests

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from portfoliosight.data import store as store_mod  # noqa: E402
from portfoliosight.data.alerts import BACKUP_HC_ENV, Post, send_alert  # noqa: E402
from portfoliosight.data.secrets import install_redaction, redacted_traceback  # noqa: E402
from scripts import compare_backup  # noqa: E402

BACKUP = REPO_ROOT / "scripts" / "r2_backup.sh"
BACKUP_SECONDS = 40 * 60  # the backup takes about 4 minutes; a hung one must not reach the retry
RETRY_HOUR = 16
DEFAULT_STATE = "~/.local/state/portfoliosight/check_backup.ok"
ALERT_TITLE = "PortfolioSight weekly backup check"
SHOWN = 5  # differences named in the alert; the log has them all

logger = logging.getLogger("check_backup")
install_redaction([logger.name])


def check(folder: Path) -> tuple[bool, str]:
    """Back up, then compare: whether *folder* equals the store, and one text for the alert."""
    # timeout(1) ends the whole process group, so the AWS CLI does not run on.
    status = subprocess.run(["timeout", str(BACKUP_SECONDS), str(BACKUP)], check=False).returncode
    if status != 0:
        return False, f"the backup failed: exit status {status}"
    lines: list[str] = []
    different = compare_backup.compare(store_mod.store_from_env(), folder, emit=lines.append)
    for line in lines:
        logger.info("%s", line)
    return different == 0, "\n".join([lines[-1], *lines[:-1][:SHOWN]])


def main(
    argv: list[str] | None = None, now: datetime | None = None, post: Post = requests.post
) -> int:
    parser = argparse.ArgumentParser(description="Back up, compare with the store, report.")
    parser.add_argument("folder", nargs="?", default=compare_backup.DEFAULT_FOLDER, type=Path)
    parser.add_argument("--state", default=DEFAULT_STATE, help="holds the day of the last success")
    args = parser.parse_args(argv)
    if not logging.getLogger().handlers:
        logging.basicConfig(
            level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s"
        )
    moment = now or datetime.now()
    today = moment.date().isoformat()

    def report(good: bool, text: str) -> list[str]:
        return send_alert(
            good, ALERT_TITLE, text, env=os.environ, post=post, check_env=BACKUP_HC_ENV
        )

    state = Path(args.state).expanduser()
    if state.is_file() and state.read_text(encoding="utf-8").strip() == today:
        logger.info("already checked and reported today")
        return 0
    try:
        ok, message = check(args.folder)
    except Exception as exc:
        logger.error("%s", redacted_traceback(exc))
        ok, message = False, f"the check crashed: {type(exc).__name__}"
    if ok:
        logger.info("%s", message)
        if not report(True, message):
            logger.error("ALERT check_backup: the success was not reported")
            return 1
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text(today + "\n", encoding="utf-8")
        return 0
    logger.error("ALERT check_backup: %s", message)
    if moment.hour < RETRY_HOUR:
        logger.info("not reported yet: the run at %d:15 tries again", RETRY_HOUR)
    else:
        report(False, message)
    return 1


if __name__ == "__main__":
    from portfoliosight.data.secrets import load_env

    load_env()
    raise SystemExit(main())
