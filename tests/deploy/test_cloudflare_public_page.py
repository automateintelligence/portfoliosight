"""scripts/cloudflare_public_page.py against an in-memory Access API. No network, made-up ids."""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest
import responses

ROOT = Path(__file__).resolve().parents[2]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


access = _load("cloudflare_access")  # the page's script imports it by this name
page = _load("cloudflare_public_page")

BASE = "http://cloudflare.invalid/client/v4"
ACCOUNT = "0123456789abcdef0123456789abcdef"
API = f"{BASE}/accounts/{ACCOUNT}/access"
LOGIN_ID, APP_ID, POLICY_ID = (f"00000000-0000-4000-8000-00000000000{n}" for n in (1, 2, 3))
PATHS = ["portfoliosight.ai/pricing", "portfoliosight.ai/api/access-requests"]


def app(app_id: str, name: str, uris: list[str], policy: str = "p-login") -> dict:
    return {
        "id": app_id,
        "name": name,
        "type": "self_hosted",
        "domain": uris[0],
        "self_hosted_domains": uris,
        "destinations": [{"type": "public", "uri": uri} for uri in uris],
        "app_launcher_visible": False,
        "policies": [{"id": policy, "precedence": 1}],
    }


LOGIN = app(LOGIN_ID, "PortfolioSight", ["portfoliosight.ai"])
OPEN = app(APP_ID, "PortfolioSight public", PATHS, POLICY_ID)
POLICY = {**page.build_policy(), "id": POLICY_ID}


class Account:
    def __init__(self, mock: responses.RequestsMock, apps: list[dict], policies: list[dict]):
        self.held = {"apps": list(apps), "policies": list(policies)}
        self.writes: list[tuple[str, str, dict | None]] = []
        ids = {"apps": APP_ID, "policies": POLICY_ID}

        def answer(result: object, **extra: object) -> tuple[int, dict, str]:
            return 200, {}, json.dumps({"success": True, "errors": [], "result": result, **extra})

        for key, held in self.held.items():

            def listing(_request, held=held):
                return answer(held, result_info={"total_pages": 1})

            def create(request, key=key, held=held):
                body = json.loads(request.body)
                self.writes.append(("POST", key, body))
                held.append({**body, "id": ids[key]})
                return answer(held[-1])

            def delete(request, key=key, held=held):
                gone = request.url.rsplit("/", 1)[1]
                self.writes.append(("DELETE", f"{key}/{gone}", None))
                held[:] = [item for item in held if item["id"] != gone]
                return answer({"id": gone})

            mock.add_callback(responses.GET, f"{API}/{key}", callback=listing)
            mock.add_callback(responses.POST, f"{API}/{key}", callback=create)
            one = re.compile(re.escape(f"{API}/{key}/") + r"[\w-]+$")
            mock.add_callback(responses.DELETE, one, callback=delete)


@pytest.fixture
def account(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_API_BASE", BASE)
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "made-up-token")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", ACCOUNT)
    monkeypatch.setenv("PS_ACCESS_APP_ID", LOGIN_ID)
    for name in ("PS_ACCESS_PUBLIC_APP_ID", "PS_ACCESS_PUBLIC_POLICY_ID"):
        monkeypatch.delenv(name, raising=False)
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        yield lambda apps=(LOGIN,), policies=(): Account(mock, list(apps), list(policies))


def record(monkeypatch) -> None:
    monkeypatch.setenv("PS_ACCESS_PUBLIC_APP_ID", APP_ID)
    monkeypatch.setenv("PS_ACCESS_PUBLIC_POLICY_ID", POLICY_ID)


def test_the_dry_run_writes_nothing(account, capsys):
    held = account()
    assert page.main([]) == 0
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [(line["op"], line["applied"], line["id"]) for line in lines] == [
        ("create", False, None),
        ("create", False, None),
    ]
    assert held.writes == []


def test_apply_opens_exactly_the_two_paths_and_a_second_run_changes_nothing(
    account, monkeypatch, capsys
):
    held = account()
    assert page.main(["--apply"]) == 0
    assert [(method, key) for method, key, _ in held.writes] == [
        ("POST", "policies"),
        ("POST", "apps"),
    ]
    policy, made = held.writes[0][2], held.writes[1][2]
    assert policy is not None and made is not None
    assert (policy["decision"], policy["include"]) == ("bypass", [{"everyone": {}}])
    assert [d["uri"] for d in made["destinations"]] == PATHS
    assert made["policies"] == [{"id": POLICY_ID, "precedence": 1}]
    assert APP_ID in capsys.readouterr().out
    record(monkeypatch)
    held.writes.clear()
    assert page.main(["--apply"]) == 0
    assert held.writes == []
    assert capsys.readouterr().out.count('"unchanged"') == 2


def test_close_deletes_only_the_recorded_application(account, monkeypatch, capsys):
    record(monkeypatch)
    held = account([LOGIN, OPEN], [POLICY])
    assert page.main(["--close"]) == 0
    assert held.writes == [("DELETE", f"apps/{APP_ID}", None)]
    held.writes.clear()
    assert page.main(["--close"]) == 0
    assert held.writes == []
    assert "not open" in capsys.readouterr().out


@pytest.mark.parametrize(
    "apps, policies, recorded",
    [
        pytest.param([], [], False, id="no-login"),
        pytest.param([LOGIN, OPEN], [POLICY], False, id="not-recorded"),
        pytest.param(
            [LOGIN, {**OPEN, "destinations": [{"type": "public", "uri": "portfoliosight.ai/*"}]}],
            [POLICY],
            True,
            id="another-path",
        ),
        pytest.param(
            [LOGIN, app("x", "Other", ["portfoliosight.ai/api"])], [], False, id="another-app"
        ),
        pytest.param([LOGIN], [{**POLICY, "decision": "allow"}], True, id="another-policy"),
        pytest.param(
            [app(LOGIN_ID, "PortfolioSight", ["portfoliosight.ai"], POLICY_ID)],
            [POLICY],
            True,
            id="login-uses-the-bypass",
        ),
    ],
)
def test_refusals_come_before_any_write(account, monkeypatch, capsys, apps, policies, recorded):
    if recorded:
        record(monkeypatch)
    held = account(apps, policies)
    assert page.main(["--apply"]) == 1
    assert held.writes == []
    assert "nothing done" in capsys.readouterr().err


def test_close_refuses_an_application_with_other_paths(account, monkeypatch):
    record(monkeypatch)
    held = account([LOGIN, app(APP_ID, "PortfolioSight public", ["portfoliosight.ai/other"])])
    assert page.main(["--close"]) == 1
    assert held.writes == []


def test_the_login_script_accepts_only_the_recorded_public_application():
    access.refuse_covering_apps([LOGIN, OPEN], APP_ID)
    for apps, recorded in (
        ([LOGIN, OPEN], ""),
        ([LOGIN, OPEN], LOGIN_ID),
        ([LOGIN, app(APP_ID, "PortfolioSight public", [*PATHS, "portfoliosight.ai/x"])], APP_ID),
        ([LOGIN, app(APP_ID, "PortfolioSight public", PATHS[:1])], APP_ID),
        ([LOGIN, app(APP_ID, "Another name", PATHS)], APP_ID),
    ):
        with pytest.raises(ValueError, match="nothing done"):
            access.refuse_covering_apps(apps, recorded)
