"""The smoke runners read their settings from the env file and spell no host (run rules 4, 15)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SECRET = "0123456789abcdef0123456789abcdef0123456789abcdef"
TOKEN = {
    "PS_ACCESS_CLIENT_ID": "fake-client-id-0123456789.access",
    "PS_ACCESS_CLIENT_SECRET": "fake-client-secret-abcdef0123456789abcdef0123456789",
}
RUNNERS = {
    "smoke.sh": [
        "playwright",
        "test",
        "e2e/smoke.spec.ts",
        "--project",
        "chromium-desktop",
        "--project",
        "chromium-phone",
        "--workers",
        "1",
    ],
    "smoke_preview.sh": [
        "playwright",
        "test",
        "e2e/preview.spec.ts",
        "--project",
        "chromium-desktop",
        "--workers",
        "1",
    ],
}


def _run(script: str, tmp_path: Path, settings: str | None, *args: str, root: Path = ROOT):
    """Runs a runner with a fake ``npx`` first on PATH that records its arguments and settings.

    ``root`` is the tree the runner is run from (the repository, or a copy built by ``_tree``);
    the service token it saw goes to ``record.token`` as ``<id>|<secret>``, ``unset`` when absent.
    """
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    record = tmp_path / "record"
    fake = bin_dir / "npx"
    fake.write_text(
        "#!/bin/sh\n"
        f'{{ pwd; echo "$PS_SMOKE|${{PS_SMOKE_DRY_RUN-unset}}|$PS_BASE_URL"; '
        f'[ "$PS_GATE_SECRET" = "{SECRET}" ] && echo secret-exported; '
        f'for a in "$@"; do echo "$a"; done; }} > "{record}"\n'
        f'echo "${{PS_ACCESS_CLIENT_ID-unset}}|${{PS_ACCESS_CLIENT_SECRET-unset}}"'
        f' > "{record}.token"\n'
        f'echo "${{PS_ACCESS_LISTS_DIR-unset}}" > "{record}.lists"\n'
    )
    fake.chmod(0o755)
    env_file = tmp_path / "settings.env"
    if settings is not None:
        env_file.write_text(settings)
    env = {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "PS_ENV_FILE": str(env_file),
        "PS_SMOKE_DRY_RUN": "1",
    }
    proc = subprocess.run(
        [str(root / "scripts" / script), *args],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    return proc, record.read_text().splitlines() if record.exists() else None


@pytest.mark.parametrize("script", sorted(RUNNERS))
def test_runner_starts_playwright_from_web_with_the_settings(script, tmp_path):
    # web/wrangler.jsonc has PS_LOGIN "access", so the runner also needs the Access service token.
    settings = f"export PS_BASE_URL=http://site.test\nPS_GATE_SECRET={SECRET}\n" + "".join(
        f"{name}={value}\n" for name, value in TOKEN.items()
    )
    proc, seen = _run(script, tmp_path, settings, "-g", "DoD-0[1-3]")
    assert proc.returncode == 0, proc.stderr
    assert seen is not None
    assert seen[0] == str(ROOT / "web")
    # a production run: local servers off, and never the local dry run
    assert seen[1] == "1|unset|http://site.test"
    assert seen[2] == "secret-exported"
    assert seen[3:] == [*RUNNERS[script], "-g", "DoD-0[1-3]"]
    token = (tmp_path / "record.token").read_text().strip()
    assert token == "|".join(TOKEN.values())
    printed = proc.stdout + proc.stderr
    assert all(value not in printed for value in (SECRET, *TOKEN.values()))


@pytest.mark.parametrize("line", ["", "PS_ACCESS_LISTS_DIR=/made/up/folder\n"])
def test_the_preview_runner_says_where_the_level_files_are(line, tmp_path):
    """preview.spec.ts takes the expected rules of the Access policy from the two level files."""
    settings = f"PS_BASE_URL=http://site.test\nPS_GATE_SECRET={SECRET}\n" + "".join(
        f"{name}={value}\n" for name, value in TOKEN.items()
    )
    proc, seen = _run("smoke_preview.sh", tmp_path, settings + line)
    assert proc.returncode == 0, proc.stderr
    assert seen is not None
    folder = (tmp_path / "record.lists").read_text().strip()
    default = f"{tmp_path}/.secrets/portfoliosight-access"  # HOME is the test's own folder
    assert folder == ("/made/up/folder" if line else default)


@pytest.mark.parametrize("script", sorted(RUNNERS))
@pytest.mark.parametrize(
    ("settings", "named"),
    [
        (None, "settings.env"),
        (f"PS_GATE_SECRET={SECRET}\n", "PS_BASE_URL"),
        ("PS_BASE_URL=http://site.test\n", "PS_GATE_SECRET"),
    ],
)
def test_runner_stops_before_playwright_when_a_setting_is_missing(
    script, settings, named, tmp_path
):
    proc, seen = _run(script, tmp_path, settings)
    assert proc.returncode == 3
    assert seen is None, "Playwright was started without its settings"
    assert named in proc.stderr
    assert SECRET not in proc.stdout + proc.stderr


@pytest.mark.parametrize("script", sorted(RUNNERS))
def test_runner_spells_no_host(script):
    text = (ROOT / "scripts" / script).read_text()
    assert "://" not in text
    assert "portfoliosight.ai" not in text


def _tree(tmp_path: Path, script: str, login: str) -> Path:
    """A copy of one runner beside a copy of web/wrangler.jsonc whose PS_LOGIN is ``login``."""
    root = tmp_path / "tree"
    (root / "scripts").mkdir(parents=True)
    (root / "web").mkdir()
    shutil.copy2(ROOT / "scripts" / script, root / "scripts" / script)
    config, replaced = re.subn(
        r'("PS_LOGIN":\s*)"[^"]*"',
        rf'\1"{login}"',
        (ROOT / "web" / "wrangler.jsonc").read_text(),
    )
    assert replaced == 1, "web/wrangler.jsonc has exactly one PS_LOGIN line"
    (root / "web" / "wrangler.jsonc").write_text(config)
    return root


@pytest.mark.parametrize("script", sorted(RUNNERS))
@pytest.mark.parametrize("login", ["off", "access"])
@pytest.mark.parametrize(
    "present",
    [(), ("PS_ACCESS_CLIENT_ID",), ("PS_ACCESS_CLIENT_SECRET",), tuple(TOKEN)],
    ids=["no-token", "id-only", "secret-only", "both"],
)
def test_runner_requires_the_token_only_when_login_is_on(script, login, present, tmp_path):
    settings = f"PS_BASE_URL=http://site.test\nPS_GATE_SECRET={SECRET}\n" + "".join(
        f"{name}={TOKEN[name]}\n" for name in present
    )
    root = _tree(tmp_path, script, login)
    proc, seen = _run(script, tmp_path, settings, root=root)
    missing = [name for name in TOKEN if name not in present]
    if login == "access" and missing:
        assert proc.returncode == 3
        assert seen is None, "Playwright was started without the service token"
        assert missing[0] in proc.stderr
    else:
        assert proc.returncode == 0, proc.stderr
        assert seen is not None
        assert seen[0] == str(root / "web")
        token = (tmp_path / "record.token").read_text().strip()
        assert token == "|".join(TOKEN[name] if name in present else "unset" for name in TOKEN)
    printed = proc.stdout + proc.stderr
    assert all(value not in printed for value in (SECRET, *TOKEN.values()))


@pytest.mark.parametrize("script", sorted(RUNNERS))
@pytest.mark.parametrize(
    "layout",
    [
        '  "vars": { "OTHER": "1", "PS_LOGIN": "access" },\n',
        '  // "PS_LOGIN": "off",\n  "vars": {\n    "PS_LOGIN": "access"\n  },\n',
        '  "vars": {\n    "PS_LOGIN" : "access"\n  },\n',
    ],
    ids=["same-line", "commented-off-beside-access", "space-before-colon"],
)
def test_runner_requires_the_token_whatever_the_layout_unless_login_is_plainly_off(
    script, layout, tmp_path
):
    """Only one plain `"PS_LOGIN": "off"` lets a runner start without the token (fail closed)."""
    root = _tree(tmp_path, script, "off")
    (root / "web" / "wrangler.jsonc").write_text("{\n" + layout + "}\n")
    settings = f"PS_BASE_URL=http://site.test\nPS_GATE_SECRET={SECRET}\n"
    proc, seen = _run(script, tmp_path, settings, root=root)
    assert proc.returncode == 3, proc.stderr
    assert seen is None, "Playwright was started without the service token"
    assert "PS_ACCESS_CLIENT_ID" in proc.stderr
