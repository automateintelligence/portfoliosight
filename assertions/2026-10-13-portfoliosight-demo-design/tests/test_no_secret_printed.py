"""The guard of the live checks: pytest prints no secret, whatever a check does.

Every check that reads a real secret names this file in `pytest_plugins` and in its manifest command.
All that pytest prints (messages, function arguments, compared values, captured output of other
programs such as Playwright, which lists request headers) passes one place, the terminal writer.
There, every piece of a secret of eight characters or more is replaced, so a value that pytest has
shortened is hidden too.

A setting is secret by its name: all names that begin or end as below, except those in PUBLIC. A new
setting is therefore hidden until someone lists it as public.

Limits: pieces under eight characters stay, and so does a secret that a program has encoded.
"""

from __future__ import annotations

import os
import re

pytest_plugins = ("test_no_secret_printed",)

PIECE = 8
HIDDEN = "<hidden>"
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


def secret_pieces(env) -> frozenset[str]:
    """Every run of PIECE characters of every secret setting in `env`."""
    pieces = set()
    for name, value in env.items():
        if SECRET_NAME.search(name) and name not in PUBLIC:
            value = value.strip().removeprefix("https://")  # an address stays readable
            pieces.update(value[i : i + PIECE] for i in range(len(value) - PIECE + 1))
    return frozenset(pieces)


def hide(text: str, pieces: frozenset[str]) -> str:
    """`text` with every stretch that is covered by pieces of a secret replaced by HIDDEN."""
    out, shown_to, end = [], 0, 0
    for i in range(len(text) - PIECE + 1):
        if text[i : i + PIECE] in pieces:
            if i >= end:  # a new stretch begins
                out.append(text[shown_to:i] if not end or i > end else "")
                out.append(HIDDEN)
            end = shown_to = i + PIECE
    return "".join(out) + text[shown_to:]


class _Guarded:
    """The file that pytest writes to; what is written passes through `hide` first."""

    def __init__(self, file):
        self.file = file
        self.pieces = secret_pieces(os.environ)

    def write(self, text: str) -> int:
        # a check may set a secret while it runs, so the settings are read again each time
        self.pieces |= secret_pieces(os.environ)
        self.file.write(hide(text, self.pieces))
        return len(text)

    def __getattr__(self, name: str):
        return getattr(self.file, name)


def pytest_configure(config) -> None:
    """Runs when a check loads this file; a pytest without this writer stops the run here."""
    writer = config.get_terminal_writer()
    if not isinstance(writer._file, _Guarded):
        writer._file = _Guarded(writer._file)


def test_what_pytest_prints_passes_the_guard(pytestconfig):
    assert isinstance(pytestconfig.get_terminal_writer()._file, _Guarded), (
        "the guard is not in place"
    )


def test_the_guard_hides_a_secret_and_nothing_else():
    made_up = "q7Zp-0123-WXYZ-made-up-value"
    env = {
        "PS_NEW_SETTING": made_up,
        "PS_BASE_URL": "https://portfoliosight.ai",
        "HOME": "/home/someone",
    }
    pieces = secret_pieces(env)
    for shown in (made_up, made_up[:11] + "..." + made_up[-9:], f'{{"x-ps-gate": "{made_up}"}}'):
        hidden = hide(f"status 302, expected 200: {shown} at https://portfoliosight.ai", pieces)
        left = [made_up[i : i + PIECE] for i in range(len(made_up) - PIECE + 1)]
        assert not any(piece in hidden for piece in left), "a piece of the secret is still there"
        assert hidden.startswith("status 302, expected 200: "), "the message itself was changed"
        assert hidden.endswith(" at https://portfoliosight.ai"), "a public setting was hidden"
    plain = "GET /api/presets: status 302, expected 200 (/home/someone)"
    assert hide(plain, pieces) == plain
