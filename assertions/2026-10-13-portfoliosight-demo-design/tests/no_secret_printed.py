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
refused. The child's error output comes out with its normal output.
"""

from __future__ import annotations

import os
import re
import signal
import subprocess
import sys

pytest_plugins = ("no_secret_printed",)

PIECE = 8
HIDDEN = "<hidden>"
CHILD_OF = "PS_PRINT_GUARD_PID"  # the child knows its guard by this process id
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


def _run_filtered(config) -> int:
    """The same pytest as a child; its output line by line through `hide`; its exit code."""
    params = config.invocation_params
    pieces = secret_pieces(os.environ)
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl-C ends the child, and the child ends this
    child = subprocess.Popen(
        [sys.executable, "-m", "pytest", *map(str, params.args)],
        cwd=params.dir,
        env={**os.environ, CHILD_OF: str(os.getpid())},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        preexec_fn=lambda: signal.signal(signal.SIGINT, signal.default_int_handler),
    )
    assert child.stdout is not None, "the child's output is not connected to the filter"
    for line in child.stdout:  # whole lines, however many writes a line took
        sys.stdout.write(hide(line.decode("utf-8", "replace"), pieces))
        sys.stdout.flush()
    return child.wait()


def pytest_configure(config) -> None:
    """Runs as soon as pytest loads this file, before any check runs."""
    if os.environ.get(CHILD_OF) == str(os.getppid()):
        return  # this is the child: its output is filtered already
    for option in ("xmlpath", "log_file"):
        assert not config.getoption(option, None), f"{option}: a report file would not be filtered"
    with config.pluginmanager.getplugin("capturemanager").global_and_fixture_disabled():
        code = _run_filtered(config)
    if code < 0:  # the child died by a signal: end in the same way
        signal.signal(-code, signal.SIG_DFL)
        os.kill(os.getpid(), -code)
    os._exit(code)
