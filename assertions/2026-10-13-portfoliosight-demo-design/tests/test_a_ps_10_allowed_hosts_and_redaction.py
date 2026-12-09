"""A-PS-10 — runtime code reaches only tsp.gov, R2, MailChannels and FRED, never yfinance or
qse.env, and redacts secrets from logs.

Claim: no module under portfoliosight/data/, portfoliosight/engine/, portfoliosight/api/,
portfoliosight/jobs/ or scripts/ (excluding portfoliosight/frontier_cli.py and
scripts/make_fixtures.py) imports yfinance, references qse.env, or contains a URL host other than
www.tsp.gov, *.r2.cloudflarestorage.com, api.mailchannels.net and fred.stlouisfed.org; and no log
line emitted by the alert sender contains a key or an address it was given.

Changed 2026-12-09 (owner decision PS-Div-Q2; note
docs/reviews/2026-12-09_gate-change_a-ps-10-no-tiingo-host.md): api.tiingo.com leaves the allowed
hosts (the Tiingo adapter is retired, single price source spec 2026-11-16 section 9, P5), and the
log leg, which watched the Tiingo adapter's logs for its key, now watches the alert sender
(`portfoliosight/data/alerts.py`), the code that holds secrets today.

Pinned interface (the product must provide exactly this):
- Static leg. "Module" = every `*.py` and `*.sh` file, and every other file that starts with a
  `#!` line, under the five scoped directories (`__pycache__` skipped). In those files every
  `https?://...` literal, comments and docstrings included, must have one of the four allowed
  hosts (a templated account id in front of `.r2.cloudflarestorage.com` is fine). Scripts that
  must reach another host (localhost, portfoliosight.ai) take the base URL from the environment
  or an argument instead of spelling `http(s)://<host>` in the file. A Tiingo URL is refused.
- Log leg. `portfoliosight.data.alerts.send_alert(ok, title, message, *, env, post) -> list[str]`
  sends one ping per configured channel through `post(url, data=..., timeout=...)`, never raises,
  and logs through the standard `logging` module (records must reach the root logger). `env`
  names `PS_SYNC_HC_URL`, `PUSHOVER_TOKEN`, `PUSHOVER_USER` and `PS_PUSHOVER_URL`; a request that
  fails or is refused is logged (a line naming the channel and the failure, or the status). No log
  text, however the request fails (an exception whose message carries the address and the keys,
  an HTTP 500, an HTTP 200), contains any of those four values, and the word `Token` (or
  `api_token=` / `api_token:`) is only ever followed by a redaction marker: `***` (three or more
  asterisks), `[REDACTED]`, `<redacted>` or `REDACTED`.
"""

from __future__ import annotations

import importlib
import logging
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))


def _project_python() -> Path | None:
    """The project's virtualenv interpreter: this checkout's, else the main checkout's (worktree)."""
    roots = [ROOT]
    dot_git = ROOT / ".git"
    if dot_git.is_file():  # linked worktree: "gitdir: <main>/.git/worktrees/<name>"
        roots.append(Path(dot_git.read_text().split(":", 1)[1].strip()).parents[2])
    for root in roots:
        candidate = root / ".venv" / "bin" / "python"
        if candidate.exists():
            return candidate
    return None


_VENV_PY = _project_python()
_OUTER = (
    os.environ.get("PS_GATE_INNER") != "1"
    and _VENV_PY is not None
    and Path(sys.prefix).resolve() != _VENV_PY.parents[1].resolve()
)


def _need(module: str):
    """Import a product (or dev-dependency) module, failing the test cleanly when it is absent."""
    try:
        return importlib.import_module(module)
    except Exception as exc:  # ImportError, or an import-time crash in the product
        pytest.fail(f"A-PS-10 red: cannot import {module}: {type(exc).__name__}: {exc}")


SCOPED_DIRS = (
    "portfoliosight/data",
    "portfoliosight/engine",
    "portfoliosight/api",
    "portfoliosight/jobs",
    "scripts",
)
EXCLUDED_FILES = ("portfoliosight/frontier_cli.py", "scripts/make_fixtures.py")
ALLOWED_HOSTS = ("www.tsp.gov", "api.mailchannels.net", "fred.stlouisfed.org")
ALLOWED_SUFFIX = ".r2.cloudflarestorage.com"
URL_RE = re.compile(r"""https?://[^\s"']+""")
YFINANCE_RE = re.compile(r"\byfinance\b")
QSE_ENV_RE = re.compile(r"qse\.env")

REDACTION_RE = re.compile(r"""^["'(\[<]*(\*{3,}|\[redacted\]|<redacted>|redacted)""", re.IGNORECASE)
TOKEN_VALUE_RE = re.compile(r"(?:\bToken\s+|api_token\s*[=:]\s*)(\S+)")
SECRETS = {
    "PS_SYNC_HC_URL": "https://hc.example.test/ping/ZZ-SENTINEL-CHECK-ZZ",
    "PUSHOVER_TOKEN": "ZZ-SENTINEL-TOKEN-ZZ",
    "PUSHOVER_USER": "ZZ-SENTINEL-USER-ZZ",
    "PS_PUSHOVER_URL": "https://push.example.test/ZZ-SENTINEL-MESSAGES-ZZ/messages",
}


def _host(url: str) -> str:
    rest = url.split("://", 1)[1]
    authority = re.split(r"[/?#]", rest, maxsplit=1)[0]
    authority = authority.rsplit("@", 1)[-1]
    authority = re.sub(r":\d+$", "", authority)
    return authority.rstrip(").,;>`]\\").lower()


def _allowed(host: str) -> bool:
    return host in ALLOWED_HOSTS or (
        host.endswith(ALLOWED_SUFFIX) and len(host) > len(ALLOWED_SUFFIX)
    )


def _scoped_files() -> list[Path]:
    files = []
    for rel in SCOPED_DIRS:
        base = ROOT / rel
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            if path.relative_to(ROOT).as_posix() in EXCLUDED_FILES:
                continue
            if path.suffix in (".py", ".sh"):
                files.append(path)
                continue
            with path.open("rb") as handle:
                if handle.read(2) == b"#!":
                    files.append(path)
    return files


class _Capture(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.DEBUG)
        self.lines: list[tuple[str, str]] = []
        self.setFormatter(logging.Formatter("%(levelname)s %(name)s %(message)s"))

    def emit(self, record):
        try:
            self.lines.append((record.name, self.format(record)))
        except Exception as exc:  # a broken log call must not hide the rest
            text = f"UNFORMATTABLE {record.name} {record.msg!r} {record.args!r} {exc!r}"
            self.lines.append((record.name, text))


if _OUTER:

    def test_a_ps_10_in_project_venv():
        env = dict(os.environ, PS_GATE_INNER="1", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
        proc = subprocess.run(
            [
                str(_VENV_PY),
                "-m",
                "pytest",
                "-q",
                "--noconftest",
                "-p",
                "no:cacheprovider",
                __file__,
            ],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
        )
        print(proc.stdout[-8000:], proc.stderr[-2000:])
        assert proc.returncode == 0, "A-PS-10 is red inside the project virtualenv (output above)"

else:

    def test_host_parser_examples():
        """Guards the test's own URL handling."""
        assert _host("https://api.tiingo.com/tiingo/daily/{symbol}/prices?x=1") == "api.tiingo.com"
        assert _host("https://{account}.r2.cloudflarestorage.com") == (
            "{account}.r2.cloudflarestorage.com"
        )
        assert _allowed(_host("https://${CLOUDFLARE_ACCOUNT_ID}.r2.cloudflarestorage.com/b"))
        assert _allowed(_host("https://www.tsp.gov/data/fund-price-history.csv)."))
        assert _allowed(_host("https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}"))
        assert not _allowed(_host("https://api.tiingo.com/tiingo/daily/{symbol}/prices?x=1"))
        assert not _allowed(_host("https://query1.finance.yahoo.com/v8/x"))
        assert not _allowed(_host("http://localhost:8000/v1/health"))
        assert not _allowed(_host("https://r2.cloudflarestorage.com.evil.example/x"))
        assert not _allowed(_host("https://api.tiingo.com.evil.example/x"))
        assert not _allowed(_host("https://fred.stlouisfed.org.evil.example/x"))
        assert not _allowed(_host("https://research.stlouisfed.org/x"))
        assert not _allowed(_host("https://.r2.cloudflarestorage.com"))

    def test_static_scan_of_scoped_modules():
        files = _scoped_files()
        assert (ROOT / "portfoliosight" / "data").is_dir(), "portfoliosight/data/ does not exist"
        hits_by_host: dict[str, int] = {}
        forbidden: list[str] = []
        for path in files:
            rel = path.relative_to(ROOT).as_posix()
            text = path.read_text(encoding="utf-8", errors="replace")
            for number, line in enumerate(text.splitlines(), start=1):
                if YFINANCE_RE.search(line):
                    forbidden.append(f"{rel}:{number}: yfinance")
                if QSE_ENV_RE.search(line):
                    forbidden.append(f"{rel}:{number}: qse.env")
                for match in URL_RE.finditer(line):
                    host = _host(match.group(0))
                    hits_by_host[host] = hits_by_host.get(host, 0) + 1
                    if not _allowed(host):
                        forbidden.append(f"{rel}:{number}: host {host}")
        # Control hits: the scan must have read the real provider code.
        assert hits_by_host.get("www.tsp.gov", 0) >= 1, (
            f"no www.tsp.gov URL found in {len(files)} scoped files: the scan saw no TSP provider"
        )
        scanned = {p.relative_to(ROOT).as_posix() for p in files}
        assert "portfoliosight/data/providers/tsp.py" in scanned
        assert "portfoliosight/frontier_cli.py" not in scanned
        assert "scripts/make_fixtures.py" not in scanned
        assert not forbidden, "forbidden references in runtime code:\n" + "\n".join(forbidden[:40])

    def test_alert_sender_logs_never_carry_a_secret(capfd):
        alerts = _need("portfoliosight.data.alerts")
        send_alert = getattr(alerts, "send_alert", None)
        assert send_alert is not None, "portfoliosight.data.alerts.send_alert is missing"

        class _Answer:
            def __init__(self, status_code):
                self.status_code = status_code

        def raises(url, **kwargs):
            # an HTTP library's error text carries the address and whatever was sent
            raise RuntimeError(f"connection to {url} failed: {kwargs.get('data')!r}")

        scenarios = {
            "raises": raises,
            "refused": lambda url, **kwargs: _Answer(500),
            "accepted": lambda url, **kwargs: _Answer(200),
        }
        capture = _Capture()
        root = logging.getLogger()
        saved_root_level = root.level
        saved_disable = logging.root.manager.disable
        saved_levels = {}
        logging.disable(logging.NOTSET)
        root.addHandler(capture)
        root.setLevel(logging.DEBUG)
        for name, logger in list(logging.root.manager.loggerDict.items()):
            if isinstance(logger, logging.Logger) and name.split(".")[0] in (
                "portfoliosight",
                "urllib3",
                "requests",
            ):
                saved_levels[name] = (logger.level, logger.disabled)
                logger.setLevel(logging.DEBUG)
                logger.disabled = False
        accepted: dict[str, list[str]] = {}
        try:
            for label, post in scenarios.items():
                try:
                    accepted[label] = send_alert(
                        False, "sync failed", "a fund is late", env=dict(SECRETS), post=post
                    )
                except Exception as exc:  # it must never raise; the logs still count
                    logging.getLogger("a_ps_10.caller").exception("caller saw %s fail", label)
                    pytest.fail(f"send_alert raised in the {label} scenario: {exc!r}")
        finally:
            root.removeHandler(capture)
            root.setLevel(saved_root_level)
            logging.disable(saved_disable)
            for name, (level, disabled) in saved_levels.items():
                logging.getLogger(name).setLevel(level)
                logging.getLogger(name).disabled = disabled

        assert accepted["raises"] == [] and accepted["refused"] == []
        assert sorted(accepted["accepted"]) == ["healthchecks", "pushover"], accepted
        lines = [line for _, chunk in capture.lines for line in chunk.splitlines()]
        text = "\n".join(chunk for _, chunk in capture.lines)
        out, err = capfd.readouterr()
        everything = text + "\n" + out + "\n" + err
        # Must-not-contain: any value it was given, anywhere a line could carry it.
        for name, value in SECRETS.items():
            assert value not in everything, f"{name}'s value appears in the captured log text"
        assert "ZZ-SENTINEL" not in everything, "part of a secret value appears in the log text"
        for match in TOKEN_VALUE_RE.finditer(everything):
            assert REDACTION_RE.match(match.group(1)), (
                f"log text has a token value that is not a redaction marker: {match.group(0)[:40]!r}"
            )
        # The failures are logged: one line each for the exception and for the refusal.
        assert any(re.search(r"\b500\b", line) for line in lines), (
            f"no log line for the HTTP 500 (got {len(lines)} lines)"
        )
        assert any(re.search(r"RuntimeError|failed", line) for line in lines), (
            f"no log line for the failed request (got {len(lines)} lines)"
        )
