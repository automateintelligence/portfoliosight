"""The guard of the live checks: a check prints no secret, whatever it does.

Every check that reads a real secret names this file in `pytest_plugins` and first in its manifest
command. When pytest loads it, the guard starts the same pytest again as a child process, prints the
child's output through a filter, and ends with the child's exit code. So everything passes the
filter: messages, function arguments, the output of other programs (Playwright lists the headers of
a request), `-s`, exit handlers and crashes. This file holds no test, so a check that collects
nothing still fails.

In each line, every piece of a secret of eight characters or more is replaced, so a value that pytest
has shortened is hidden too. A setting is secret by its name: all names that begin or end as below,
except those in PUBLIC. A new setting is therefore hidden until someone lists it as public.

Limits: pieces under eight characters stay, and so does a secret that a program has encoded. Only
what is printed is filtered, not a file that a check writes; pytest's own report and log files are
refused. The child's error output comes out with its normal output. Programs that the check leaves
running are ended with it, unless one has started a session of its own. Linux only (the child and its
programs end with the guard, even when that is killed).

PYTEST_DONT_REWRITE: the child has loaded this file before pytest starts.
"""

from __future__ import annotations

import contextlib
import ctypes
import os
import re
import signal
import subprocess
import sys
import threading
from pathlib import Path

pytest_plugins = ("no_secret_printed",)

PIECE = 8
HIDDEN = "<hidden>"
DRAIN_S = 10  # how long the last output may take after the child and its programs have ended
GUARD_DIED = signal.SIGUSR1  # the kernel sends it to the child; the child then ends its group
FORWARDED = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
CHILD = "import sys; sys.path.insert(0, sys.argv.pop(1)); import no_secret_printed as g; g.child()"
SECRET_NAME = re.compile(
    r"^(PS|CLOUDFLARE|TIINGO|MAILCHANNELS|EODHD|AWS)_|(KEY|KEY_ID|SECRET|TOKEN|PASSWORD)$"
)
PUBLIC = frozenset(
    {
        "AWS_DEFAULT_REGION",
        "AWS_PROFILE",
        "CLOUDFLARE_API_BASE",
        "PS_API_SERVICE_URL",
        "PS_BASE_URL",
        "PS_CACHE_DIR",
        "PS_CACHE_MAX_MB",
        "PS_ENV_FILE",
        "PS_FIXTURE_DIR",
        "PS_GATE_ASOF",
        "PS_GATE_BASE_URL",
        "PS_GATE_EXPECT_ASOF",
        "PS_GATE_INNER",
        "PS_GATE_NODE",
        "PS_GATE_OUTPUT",
        "PS_GATE_PROJECTS",
        "PS_GATE_REPORT",
        "PS_GATE_ROOT",
        "PS_GATE_SHARE_SEND",
        "PS_GATE_SPEC",
        "PS_GATE_START_10Y",
        "PS_GATE_THRESHOLD_10Y",
        "PS_HEALTH_URL",
        "PS_KS001_SSH_HOST",
        "PS_LIVE_TESTS",
        "PS_NIGHTLY_PROVIDERS",
        "PS_PRIVATE_PREVIEW",
        "PS_R2_BUCKET",
        "PS_STORE",
    }
)


def is_secret(name: str) -> bool:
    return bool(SECRET_NAME.search(name)) and name not in PUBLIC


def secret_pieces(env) -> frozenset[str]:
    """Every run of PIECE characters of every secret setting in `env`."""
    pieces = set()
    for name, value in env.items():
        if is_secret(name):
            value = value.strip().removeprefix("https://")  # an address stays readable
            pieces.update(value[i : i + PIECE] for i in range(len(value) - PIECE + 1))
    return frozenset(pieces)


def hide(text: str, pieces: frozenset[str]) -> str:
    """`text` with every stretch that is covered by pieces of a secret replaced by HIDDEN."""
    out, shown_to = [], 0
    for i in range(len(text) - PIECE + 1):
        if text[i : i + PIECE] in pieces:
            if i > shown_to or not out:  # a new stretch begins; else it goes on or adjoins
                out += [text[shown_to:i], HIDDEN]
            shown_to = i + PIECE
    return "".join(out) + text[shown_to:]


_filtered = False  # true only in a child that `child` started; no setting can switch the guard off


def child() -> None:
    """The child's start: pytest with the arguments given, and no second guard."""
    global _filtered
    _filtered = True
    signal.signal(GUARD_DIED, lambda *_: os.killpg(0, signal.SIGKILL))
    import pytest

    sys.exit(pytest.main(sys.argv[1:]))


def _start(config) -> subprocess.Popen[bytes]:
    params = config.invocation_params
    libc = ctypes.CDLL(None)
    return subprocess.Popen(
        [sys.executable, "-c", CHILD, str(Path(__file__).parent), *map(str, params.args)],
        cwd=params.dir,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=True,  # its own group: a signal reaches it once, through the guard
        preexec_fn=lambda: libc.prctl(1, GUARD_DIED),  # PR_SET_PDEATHSIG
    )


def _print_filtered(process: subprocess.Popen[bytes], pieces: frozenset[str]) -> None:
    assert process.stdout is not None, "the child's output is not connected to the filter"
    try:
        for line in process.stdout:  # whole lines, however many writes a line took
            sys.stdout.write(hide(line.decode("utf-8", "replace"), pieces))
            sys.stdout.flush()
    except OSError:  # nobody reads the output any more
        process.terminate()


def _run_filtered(config) -> int:
    """The same pytest as a child, its output through the filter; its exit code."""
    process = _start(config)
    for number in FORWARDED:
        signal.signal(number, lambda received, _frame: process.send_signal(received))
    printer = threading.Thread(
        target=_print_filtered, args=(process, secret_pieces(os.environ)), daemon=True
    )
    printer.start()
    code = process.wait()
    with contextlib.suppress(
        ProcessLookupError
    ):  # what the check left running holds the output open
        os.killpg(process.pid, signal.SIGKILL)
    printer.join(DRAIN_S)
    return code


def pytest_configure(config) -> None:
    """Runs as soon as pytest loads this file, before any check runs."""
    if _filtered:
        return
    files = (config.getoption("xmlpath", None), config.getoption("log_file", None))
    assert not any((*files, config.getini("log_file"))), "a report file would not be filtered"
    with config.pluginmanager.getplugin("capturemanager").global_and_fixture_disabled():
        code = _run_filtered(config)
    if code < 0:  # the child died by a signal: end in the same way
        if -code != signal.SIGKILL:  # that one has no handler to reset
            signal.signal(-code, signal.SIG_DFL)
        os.kill(os.getpid(), -code)
    os._exit(code)
