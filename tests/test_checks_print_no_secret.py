"""The locked checks that read a real secret load the guard, and the guard hides it."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
GATE = ROOT / "assertions" / "2026-10-13-portfoliosight-demo-design"
GUARD = GATE / "tests" / "test_no_secret_printed.py"
# how a check reads a real setting: `_env`, `os.environ`, a list of names, or `process.env`
READS_SECRET = re.compile(
    r"""(_env\(|environ(\.get\(|\[))["'](PS_GATE_SECRET|PS_ACCESS_CLIENT|PS_ADMIN_SECRET|CLOUDFLARE_|TIINGO_)"""
    r"""|process\.env\.PS_GATE_SECRET|^SECRET_NAMES = """,
    re.MULTILINE,
)
MADE_UP = "q7Zp0123WXYZ9876made7up5value"

FAILING_CHECK = """
import os, subprocess, sys

pytest_plugins = ("test_no_secret_printed",)


def _ask(secret, headers):
    assert headers == {"x-ps-gate": "other"}, f"status 302, expected 200: {headers}"


def test_argument_and_message():
    _ask(os.environ["PS_GATE_SECRET"], {"x-ps-gate": os.environ["PS_GATE_SECRET"]})


def test_output_of_another_program():
    code = "import os; print('x-ps-gate:', os.environ['PS_GATE_SECRET'])"
    subprocess.run([sys.executable, "-c", code])
    raise RuntimeError("sent " + os.environ["PS_GATE_SECRET"])
"""


def _entries() -> list[dict]:
    loaded = yaml.safe_load((GATE / "manifest.yaml").read_text(encoding="utf-8"))
    return (
        loaded
        if isinstance(loaded, list)
        else next(v for v in loaded.values() if isinstance(v, list))
    )


def test_every_check_that_reads_a_secret_loads_the_guard():
    guarded = 0
    for entry in _entries():
        paths = [ROOT / token for token in entry["command"].split() if token.endswith(".py")]
        checks = [path for path in paths if path != GUARD]
        if not any(READS_SECRET.search(path.read_text(encoding="utf-8")) for path in checks):
            continue
        assert GUARD in paths, (
            f"{entry['id']}: its command does not name the guard, so it is not locked"
        )
        for path in checks:
            assert 'pytest_plugins = ("test_no_secret_printed",)' in path.read_text(
                encoding="utf-8"
            ), f"{entry['id']}: {path.name} does not load the guard"
        guarded += 1
    assert guarded >= 17, f"only {guarded} checks were recognized"


@pytest.mark.parametrize("style", ["auto", "long", "short", "native"])
def test_a_failed_check_prints_its_message_and_no_secret(tmp_path, style):
    (tmp_path / "test_failing.py").write_text(FAILING_CHECK, encoding="utf-8")
    env = dict(
        os.environ,
        PS_GATE_SECRET=MADE_UP,
        PYTHONPATH=str(GUARD.parent),
        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
    )
    argv = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "--noconftest",
        "-p",
        "no:cacheprovider",
        f"--tb={style}",
    ]
    done = subprocess.run(
        [*argv, "test_failing.py"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    output = done.stdout + done.stderr
    assert done.returncode == 1 and "2 failed" in output, (
        "the failures themselves must stay visible"
    )
    assert "status 302, expected 200" in output
    pieces = [MADE_UP[i : i + 8] for i in range(len(MADE_UP) - 7)]
    assert not any(piece in output for piece in pieces), "a piece of the secret was printed"
