"""The locked checks that read a real secret load the guard, and the guard hides it."""

from __future__ import annotations

import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
GATES = sorted((ROOT / "assertions").glob("*/manifest.yaml"))
GUARD = ROOT / "assertions/2026-10-13-portfoliosight-demo-design/tests/no_secret_printed.py"
MADE_UP = "q7Zp0123WXYZ9876made7up5value"
PIECES = [MADE_UP[i : i + 8] for i in range(len(MADE_UP) - 7)]

_spec = importlib.util.spec_from_file_location("no_secret_printed_under_test", GUARD)
assert _spec is not None and _spec.loader is not None
guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(guard)

# These checks name a secret setting but give it a made-up value of their own, or only name it.
# A check that names one and is neither here nor guarded fails the test below.
READS_NO_REAL_SECRET = frozenset(
    """
    A-PS-10 A-PS-11 A-PS-26 A-PS-27 A-PS-28 A-PS-30 A-PS-31 A-PS-33 A-PS-38 A-PS-39
    A-PS-40 A-PS-65
    A-SE-02 A-SE-03 A-SE-07 A-SE-11 A-SE-12 A-SE-13 A-SE-14 A-SE-16 A-SE-19 A-SE-20
    A-SE-21 A-SE-22 A-SE-25 A-SE-26 A-SE-27 A-SE-28
    """.split()
)


def _entries() -> list[dict]:
    found = []
    for path in GATES:
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
        found += loaded if isinstance(loaded, list) else loaded["assertions"]
    return found


def test_every_check_that_names_a_secret_is_guarded_or_listed():
    unguarded = set()
    for entry in _entries():
        paths = [ROOT / token for token in entry["command"].split() if token.endswith(".py")]
        checks = [path for path in paths if path != GUARD]
        text = "\n".join(path.read_text(encoding="utf-8") for path in checks)
        if GUARD in paths:
            assert paths[0] == GUARD, f"{entry['id']}: the guard must come first in the command"
            assert 'pytest_plugins = ("no_secret_printed",)' in text, f"{entry['id']}: not loaded"
        elif any(guard.is_secret(name) for name in re.findall(r"\b[A-Z][A-Z0-9_]{3,}\b", text)):
            unguarded.add(entry["id"])
    assert unguarded == READS_NO_REAL_SECRET


def test_hide_replaces_a_secret_and_nothing_else():
    env = {"PS_NEW": MADE_UP, "PS_BASE_URL": "https://portfoliosight.ai", "HOME": "/home/someone"}
    pieces = guard.secret_pieces(env)
    shortened = f"{MADE_UP[:11]}...{MADE_UP[-9:]}"
    for shown, hidden in (
        (MADE_UP, "<hidden>"),
        (MADE_UP + MADE_UP, "<hidden>"),
        (shortened, "<hidden>...<hidden>"),
        (f"{MADE_UP} {MADE_UP}", "<hidden> <hidden>"),
    ):
        assert guard.hide(f"302: {shown} at https://portfoliosight.ai", pieces) == (
            f"302: {hidden} at https://portfoliosight.ai"
        )
        assert guard.hide(shown, pieces) == hidden
    plain = "GET /api/presets: status 302, expected 200 (/home/someone)"
    assert guard.hide(plain, pieces) == plain


HEAD = """
import atexit, faulthandler, os, signal, subprocess, sys
pytest_plugins = ("no_secret_printed",)
KEY = os.environ["PS_GATE_SECRET"]
"""
ASK = """
def _ask(secret, headers):
    assert headers == {"x": "other"}, f"status 302, expected 200: {headers}"
def test_it():
    _ask(KEY, {"x": KEY})
"""
PROGRAM = """
def test_it():
    code = "import os; print('status 302, expected 200', os.environ['PS_GATE_SECRET'])"
    subprocess.run([sys.executable, "-c", code])
    assert KEY == "status 302, expected 200"
"""
DISABLED = """
def test_it(capfd):
    with capfd.disabled():
        for char in "status 302, expected 200 " + KEY:
            os.write(1, char.encode())
    raise RuntimeError(KEY)
"""
AT_EXIT = """
def _late():
    raise RuntimeError("status 302, expected 200 " + KEY)
def test_it():
    atexit.register(_late)
    assert not KEY
"""
CRASH = """
def test_it():
    os.write(sys.__stderr__.fileno(), KEY.encode())
    print("status 302, expected 200", KEY, flush=True)
    os.kill(os.getpid(), signal.SIGSEGV)
"""
IMPORT = """
raise RuntimeError("status 302, expected 200 " + KEY)
"""


def _pytest(folder: Path, check: str, *options: str) -> subprocess.CompletedProcess[str]:
    (folder / "test_check.py").write_text(HEAD + check, encoding="utf-8")
    env = dict(os.environ, PS_GATE_SECRET=MADE_UP, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    argv = [sys.executable, "-m", "pytest", "-q", "--noconftest", "-p", "no:cacheprovider"]
    return subprocess.run(
        [*argv, *options, str(GUARD), "test_check.py"],
        cwd=folder,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


@pytest.mark.parametrize(
    ("check", "options", "code"),
    [
        (ASK, (), 1),
        (ASK, ("--tb=long",), 1),
        (ASK, ("--tb=native",), 1),
        (PROGRAM, (), 1),
        (PROGRAM, ("-s",), 1),
        (DISABLED, (), 1),
        (AT_EXIT, (), 1),
        (CRASH, ("-s",), -11),
        (IMPORT, (), 2),
    ],
    ids=[
        "args",
        "long",
        "native",
        "program",
        "no-capture",
        "by-char",
        "at-exit",
        "crash",
        "import",
    ],
)
def test_a_failure_keeps_its_message_and_code_and_prints_no_secret(tmp_path, check, options, code):
    done = _pytest(tmp_path, check, *options)
    output = done.stdout + done.stderr
    assert not any(piece in output for piece in PIECES), "a piece of the secret was printed"
    assert "status 302, expected 200" in output and "<hidden>" in output
    assert done.returncode == code


def test_a_pass_is_a_pass_and_no_check_at_all_is_not(tmp_path):
    assert _pytest(tmp_path, "def test_it(): assert KEY").returncode == 0
    assert _pytest(tmp_path, "").returncode == 5


@pytest.mark.parametrize("option", ["--junitxml=report.xml", "--log-file=report.log"])
def test_a_report_file_is_refused(tmp_path, option):
    done = _pytest(tmp_path, ASK, option)
    assert done.returncode not in (0, 1) and "would not be filtered" in done.stdout + done.stderr
    written = [path.read_text(encoding="utf-8") for path in tmp_path.glob("report.*")]
    assert not any(MADE_UP in text for text in written)
