"""scripts/cloudflare_access.py against a local stub of the Cloudflare Access API (spec 4.12).

No network: the HTTP layer is mocked with ``responses``. Every value below is made up.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest
import responses

ROOT = Path(__file__).resolve().parents[2]
HOSTNAME = "portfoliosight.ai"
CLIENT_ID = "cid-current-0001.access"
NEXT_CLIENT_ID = "cid-next-0002.access"
OTP_ID = "0b0b0b0b-0000-4000-8000-000000000001"
CREATED = "2026-12-01T10:00:00.123Z"
INSTRUCTION_WORDS = ("delete", "detach", "rename", "edit")
CREATED_AT_SHOWN = re.compile(r"created_at \S+")


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


access_mod = _load("cloudflare_access")


def uid(n: int) -> str:
    return f"00000000-0000-4000-8000-{n:012d}"


def policy(pid: str, name: str, **extra) -> dict:
    return {"id": pid, "name": name, "created_at": CREATED, **extra}


def app(aid: str, name: str, uris: list[str], **extra) -> dict:
    return {
        "id": aid,
        "name": name,
        "type": "self_hosted",
        "domain": uris[0] if uris else None,
        "destinations": [{"type": "public", "uri": uri} for uri in uris],
        "created_at": CREATED,
        **extra,
    }


TOKENS = [
    {"id": "tok-1", "name": "portfoliosight-smoke", "client_id": CLIENT_ID, "enabled": True},
    {
        "id": "tok-2",
        "name": "portfoliosight-smoke-2027",
        "client_id": NEXT_CLIENT_ID,
        "enabled": True,
    },
    {"id": "tok-3", "name": "other", "client_id": "cid-other-0003.access", "enabled": True},
]


# ---------------------------------------------------------------- task 6.1: builders


def test_tester_policy_is_exactly_the_spec_rules():
    built = access_mod.build_testers_policy(["example.org", "example.net"], ["friend@example.com"])
    assert built == {
        "name": "Testers",
        "decision": "allow",
        "include": [
            {"email_domain": {"domain": "example.org"}},
            {"email_domain": {"domain": "example.net"}},
            {"email": {"email": "friend@example.com"}},
        ],
        "require": [],
        "exclude": [],
    }
    assert "session_duration" not in built


def test_smoke_policy_admits_exactly_the_given_client_ids():
    one = access_mod.smoke_token_ids(TOKENS, [CLIENT_ID])
    assert one == ["tok-1"]  # the same-named token with another Client ID is not admitted
    assert access_mod.build_smoke_policy(one) == {
        "name": "Smoke tests",
        "decision": "non_identity",
        "include": [{"service_token": {"token_id": "tok-1"}}],
        "require": [],
        "exclude": [],
    }
    both = access_mod.smoke_token_ids(TOKENS, [CLIENT_ID, NEXT_CLIENT_ID])
    assert both == ["tok-1", "tok-2"]
    assert access_mod.build_smoke_policy(both)["include"] == [
        {"service_token": {"token_id": "tok-1"}},
        {"service_token": {"token_id": "tok-2"}},
    ]


@pytest.mark.parametrize(
    "tokens, client_ids",
    [
        pytest.param(TOKENS[1:], [CLIENT_ID], id="no-token-with-the-client-id"),
        pytest.param(
            [{**TOKENS[0], "enabled": False}, TOKENS[1]], [CLIENT_ID], id="matching-token-disabled"
        ),
        pytest.param(
            [TOKENS[0], {**TOKENS[0], "id": "tok-dup"}], [CLIENT_ID], id="two-tokens-one-client-id"
        ),
        pytest.param(TOKENS[:1], [CLIENT_ID, NEXT_CLIENT_ID], id="next-client-id-matches-nothing"),
        pytest.param(TOKENS, [CLIENT_ID, CLIENT_ID], id="next-equals-current"),
    ],
)
def test_smoke_token_refusals_never_carry_the_client_id(tokens, client_ids):
    with pytest.raises(ValueError) as caught:
        access_mod.smoke_token_ids(tokens, client_ids)
    assert CLIENT_ID not in str(caught.value) and NEXT_CLIENT_ID not in str(caught.value)


LOGIN_URIS = [f"{HOSTNAME}/login", f"{HOSTNAME}/api", f"{HOSTNAME}/admin"]


def test_the_login_covers_its_own_addresses_or_the_whole_site_and_nothing_else():
    """The landing page, 2026-12-29: Cloudflare's login stands in front of three addresses."""
    assert access_mod.build_app(OTP_ID, uid(1), uid(2), [HOSTNAME])["domain"] == HOSTNAME
    for uris in (LOGIN_URIS, [HOSTNAME]):
        ours = app(uid(3), "PortfolioSight", uris)
        access_mod.refuse_covering_apps([ours])
        access_mod.check_recorded("application", "PortfolioSight", uid(3), ours)
        with pytest.raises(ValueError, match="where only the one"):
            access_mod.refuse_covering_apps([ours, app(uid(4), "Facility", uris)])
    for uris in (LOGIN_URIS[:2], [*LOGIN_URIS, f"{HOSTNAME}/x"], [HOSTNAME, *LOGIN_URIS]):
        wrong = app(uid(3), "PortfolioSight", uris)
        with pytest.raises(ValueError, match="nothing done"):
            access_mod.refuse_covering_apps([wrong])
        with pytest.raises(ValueError, match="nothing done"):
            access_mod.check_recorded("application", "PortfolioSight", uid(3), wrong)


def test_app_body_is_exactly_the_spec_app():
    assert access_mod.build_app(OTP_ID, uid(1), uid(2)) == {
        "name": "PortfolioSight",
        "type": "self_hosted",
        "domain": LOGIN_URIS[0],
        "destinations": [{"type": "public", "uri": uri} for uri in LOGIN_URIS],
        "session_duration": "720h",
        "allowed_idps": [OTP_ID],
        "auto_redirect_to_identity": True,
        "app_launcher_visible": False,
        "policies": [{"id": uid(1), "precedence": 1}, {"id": uid(2), "precedence": 2}],
    }


def test_valid_domains_are_split_trimmed_and_deduplicated():
    assert access_mod.parse_domains(" example.org, example.net ,example.org,") == [
        "example.org",
        "example.net",
    ]
    assert access_mod.parse_domains(" , ") == []


@pytest.mark.parametrize(
    "domains",
    [
        pytest.param("exa@mple.org", id="domain-with-at"),
        pytest.param("exa mple.org", id="domain-with-space"),
        pytest.param("exa\tmple.org", id="domain-with-tab"),
    ],
)
def test_bad_domains_are_refused(domains):
    with pytest.raises(ValueError) as caught:
        access_mod.parse_domains(domains)
    assert domains not in str(caught.value)


def test_a_bad_entry_does_not_leak_its_good_neighbours():
    with pytest.raises(ValueError) as caught:
        access_mod.parse_domains("example.org,bad@domain")
    for value in ("example.org", "bad@domain"):
        assert value not in str(caught.value)


def test_a_matching_token_without_an_id_is_refused():
    with pytest.raises(ValueError, match="without an id"):
        access_mod.smoke_token_ids([{"client_id": CLIENT_ID, "enabled": True}], [CLIENT_ID])


def test_otp_provider_must_be_exactly_one():
    other = {"id": "idp-github", "type": "github", "name": "GitHub"}
    otp = {"id": OTP_ID, "type": "onetimepin", "name": "One-time PIN"}
    assert access_mod.otp_provider_id([other, otp]) == OTP_ID
    for providers in ([], [other], [otp, {**otp, "id": "idp-second"}]):
        with pytest.raises(ValueError, match="onetimepin"):
            access_mod.otp_provider_id(providers)


# ---------------------------------------------------------------- task 6.1: the plan

DESIRED_TESTERS = access_mod.build_testers_policy(["example.org"], ["friend@example.com"])
DESIRED_SMOKE = access_mod.build_smoke_policy(["tok-1"])


def test_plan_creates_updates_and_leaves_alone():
    unrelated = policy(uid(50), "Facility staff", decision="allow")
    steps = access_mod.plan([unrelated], [DESIRED_SMOKE, DESIRED_TESTERS], {})
    assert [(s.op, s.name, s.resource_id) for s in steps] == [
        ("create", "Smoke tests", None),
        ("create", "Testers", None),
    ]
    recorded = {"Smoke tests": uid(1), "Testers": uid(2)}
    same = {**DESIRED_SMOKE, "id": uid(1), "created_at": CREATED, "reusable": True}
    stale = {**DESIRED_TESTERS, "id": uid(2), "include": DESIRED_TESTERS["include"][:1]}
    steps = access_mod.plan([unrelated, same, stale], [DESIRED_SMOKE, DESIRED_TESTERS], recorded)
    assert [(s.op, s.name, s.resource_id) for s in steps] == [
        ("unchanged", "Smoke tests", uid(1)),
        ("update", "Testers", uid(2)),
    ]
    assert steps[1].body == DESIRED_TESTERS
    assert uid(50) not in {s.resource_id for s in steps}


def test_plan_ignores_the_order_of_rules_and_fields_the_server_adds():
    reordered = {
        **DESIRED_TESTERS,
        "id": uid(2),
        "include": list(reversed(DESIRED_TESTERS["include"])),
        "app_count": 1,
        "created_at": CREATED,
        "session_duration": "24h",
    }
    steps = access_mod.plan([reordered], [DESIRED_TESTERS], {"Testers": uid(2)})
    assert [s.op for s in steps] == ["unchanged"]


def test_plan_sees_a_rule_changed_by_hand():
    for key, value in (
        ("decision", "bypass"),
        ("require", [{"email_domain": {"domain": "example.org"}}]),
        ("exclude", [{"email": {"email": "friend@example.com"}}]),
        ("include", DESIRED_TESTERS["include"] + [{"everyone": {}}]),
    ):
        edited = {**DESIRED_TESTERS, "id": uid(2), key: value}
        steps = access_mod.plan([edited], [DESIRED_TESTERS], {"Testers": uid(2)})
        assert [s.op for s in steps] == ["update"], key


def test_plan_app_compares_policies_by_precedence_and_sees_destination_overrides():
    desired = access_mod.build_app(OTP_ID, uid(1), uid(2))
    stored = {
        **desired,
        "id": uid(3),
        "aud": "x" * 64,
        "self_hosted_domains": [HOSTNAME],
        "policies": [
            {"id": uid(1), "precedence": 1, "name": "Smoke tests", "decision": "non_identity"},
            {"id": uid(2), "precedence": 2, "name": "Testers", "decision": "allow"},
        ],
    }
    recorded = {"PortfolioSight": uid(3)}
    assert [s.op for s in access_mod.plan([stored], [desired], recorded)] == ["unchanged"]
    listed_backwards = {**stored, "policies": list(reversed(stored["policies"]))}
    assert [s.op for s in access_mod.plan([listed_backwards], [desired], recorded)] == ["unchanged"]
    swapped = {
        **stored,
        "policies": [
            {**stored["policies"][0], "precedence": 2},
            {**stored["policies"][1], "precedence": 1},
        ],
    }
    assert [s.op for s in access_mod.plan([swapped], [desired], recorded)] == ["update"]
    overridden = {
        **stored,
        "destinations": [
            {"type": "public", "uri": HOSTNAME, "overrides": [{"behavior": "public"}]}
        ],
    }
    assert [s.op for s in access_mod.plan([overridden], [desired], recorded)] == ["update"]


@pytest.mark.parametrize(
    "policies, apps, name",
    [
        pytest.param(
            [
                {
                    **access_mod.build_testers_policy(["example.org"], ["friend@example.com"]),
                    "id": uid(7),
                    "created_at": CREATED,
                }
            ],
            [],
            "Testers",
            id="same-shaped-testers",
        ),
        pytest.param(
            [policy(uid(7), "Testers", decision="deny", include=[{"everyone": {}}])],
            [],
            "Testers",
            id="testers-that-denies",
        ),
        pytest.param(
            [policy(uid(8), "Smoke tests", decision="non_identity")], [], "Smoke tests", id="smoke"
        ),
        pytest.param(
            [],
            [app(uid(9), "PortfolioSight", [HOSTNAME], session_duration="720h")],
            "PortfolioSight",
            id="app-with-exactly-our-settings",
        ),
    ],
)
def test_nothing_is_adopted_by_name(policies, apps, name):
    found = (policies or apps)[0]
    with pytest.raises(ValueError) as caught:
        access_mod.refuse_unrecorded_names(policies, apps, {})
    message = str(caught.value)
    assert name in message and "no recorded id" in message
    # The refusal names the id and the creation time, so the owner can match them by hand.
    assert found["id"] in message and CREATED in message
    assert not any(word in message.lower() for word in INSTRUCTION_WORDS)
    desired = {"Testers": DESIRED_TESTERS, "Smoke tests": DESIRED_SMOKE}.get(name)
    if desired is not None:
        with pytest.raises(ValueError, match="no recorded id"):
            access_mod.plan(policies, [desired], {})


def test_a_second_resource_of_our_name_beside_the_recorded_one_is_refused():
    recorded = {"Testers": uid(2)}
    policies = [policy(uid(2), "Testers"), policy(uid(3), "Testers")]
    with pytest.raises(ValueError) as caught:
        access_mod.refuse_unrecorded_names(policies, [], recorded)
    assert uid(3) in str(caught.value) and uid(2) not in str(caught.value)
    assert not any(word in str(caught.value).lower() for word in INSTRUCTION_WORDS)


def test_the_recorded_resources_and_unrelated_ones_raise_no_refusal():
    policies = [policy(uid(1), "Smoke tests"), policy(uid(2), "Testers"), policy(uid(5), "Staff")]
    apps = [app(uid(3), "PortfolioSight", [HOSTNAME]), app(uid(6), "Facility", ["other.example"])]
    recorded = {"Smoke tests": uid(1), "Testers": uid(2), "PortfolioSight": uid(3)}
    access_mod.refuse_unrecorded_names(policies, apps, recorded)


@pytest.mark.parametrize(
    "kind, name, resource, fragment",
    [
        pytest.param(
            "policy",
            "Testers",
            policy(uid(2), "Facility staff"),
            "Facility staff",
            id="policy-name",
        ),
        pytest.param(
            "application",
            "PortfolioSight",
            app(uid(3), "PortfolioSight", ["staging.portfoliosight.ai"]),
            "staging.portfoliosight.ai",
            id="app-hostname",
        ),
        pytest.param(
            "application",
            "PortfolioSight",
            app(uid(3), "PortfolioSight", [HOSTNAME, "www.portfoliosight.ai"]),
            "2 destinations",
            id="app-two-destinations",
        ),
        pytest.param(
            "application",
            "PortfolioSight",
            {**app(uid(3), "PortfolioSight", [HOSTNAME]), "type": "saas"},
            "saas",
            id="app-type",
        ),
        pytest.param(
            "application",
            "PortfolioSight",
            app(uid(3), "Other", [HOSTNAME]),
            "Other",
            id="app-name",
        ),
        pytest.param(
            "application",
            "PortfolioSight",
            {
                **app(uid(3), "PortfolioSight", [HOSTNAME]),
                "destinations": [{"type": "private", "cidr": "10.0.0.0/8"}],
            },
            "destination",
            id="app-non-public-destination",
        ),
    ],
)
def test_a_recorded_id_must_still_be_ours(kind, name, resource, fragment):
    with pytest.raises(ValueError) as caught:
        access_mod.check_recorded(kind, name, resource["id"], resource)
    message = str(caught.value)
    assert resource["id"] in message and fragment in message
    assert not any(word in message.lower() for word in INSTRUCTION_WORDS)


def test_a_recorded_id_that_is_ours_passes():
    access_mod.check_recorded("policy", "Testers", uid(2), policy(uid(2), "Testers"))
    access_mod.check_recorded(
        "application", "PortfolioSight", uid(3), app(uid(3), "PortfolioSight", [HOSTNAME])
    )


@pytest.mark.parametrize(
    "apps, fragments",
    [
        pytest.param(
            [app(uid(9), "Wildcard app", ["*.portfoliosight.ai"])],
            ["Wildcard app", "*.portfoliosight.ai"],
            id="wildcard-subdomains",
        ),
        pytest.param(
            [app(uid(9), "Path app", ["portfoliosight.ai/app"])],
            ["Path app", "portfoliosight.ai/app"],
            id="path-form",
        ),
        pytest.param(
            [app(uid(9), "Www app", ["www.portfoliosight.ai"])],
            ["Www app", "www.portfoliosight.ai"],
            id="www",
        ),
        pytest.param(
            [app(uid(9), "Api app", ["api.portfoliosight.ai"])],
            ["Api app", "api.portfoliosight.ai"],
            id="api",
        ),
        pytest.param([app(uid(9), "Everything", ["*"])], ["Everything"], id="bare-wildcard"),
        pytest.param(
            [app(uid(9), "Parent wildcard", ["*.ai"])], ["Parent wildcard"], id="parent-wildcard"
        ),
        pytest.param(
            [{**app(uid(9), "Legacy", []), "self_hosted_domains": ["www.portfoliosight.ai"]}],
            ["Legacy"],
            id="legacy-self-hosted-domains",
        ),
        pytest.param(
            [app(uid(9), "Facility", [HOSTNAME])],
            ["Facility", "1 application"],
            id="one-other-app-on-the-apex",
        ),
        pytest.param(
            [app(uid(9), "PortfolioSight", [HOSTNAME]), app(uid(10), "Facility", [HOSTNAME])],
            ["Facility", "2 applications"],
            id="two-apps-on-the-apex",
        ),
    ],
)
def test_one_hostname_refusals(apps, fragments):
    with pytest.raises(ValueError) as caught:
        access_mod.refuse_covering_apps(apps)
    message = str(caught.value)
    for fragment in fragments:
        assert fragment in message
    assert not any(word in message.lower() for word in INSTRUCTION_WORDS)


def test_apps_that_do_not_touch_the_hostname_raise_no_refusal():
    access_mod.refuse_covering_apps(
        [
            app(uid(1), "PortfolioSight", [HOSTNAME]),
            app(uid(2), "Facility", ["facility.example"]),
            app(uid(3), "All facilities", ["*.example"]),
            app(uid(4), "Staging", ["staging.portfoliosight.ai"]),
            {"id": uid(5), "name": "Private", "destinations": [{"type": "private", "cidr": "x"}]},
            {"id": uid(6), "name": "Bookmark", "type": "bookmark"},
        ]
    )


def test_a_sibling_domain_is_not_mistaken_for_ours():
    access_mod.refuse_covering_apps([app(uid(1), "Lookalike", ["notportfoliosight.ai"])])


# ---------------------------------------------------------------- task 6.2: main, against a stub

BASE = "http://cloudflare.invalid/client/v4"
ACCOUNT_ID = "a" * 32
API = f"{BASE}/accounts/{ACCOUNT_ID}/access"
TOKEN = "stub-token-that-must-never-be-printed"
DOMAINS = "example.org,example.net"
TESTER = "friend@example.com"
FULL = "full@example.com"
AUD = "abcd" + "ef01" * 15  # 64 characters; only the first four may be printed
OTP_PROVIDER = {"id": OTP_ID, "type": "onetimepin", "name": "One-time PIN"}
SMOKE, TESTERS, APP = "Smoke tests", "Testers", "PortfolioSight"
SECRETS = (TOKEN, CLIENT_ID, NEXT_CLIENT_ID, "example.org", "example.net", TESTER, FULL)
NATURAL = object()  # the stub counts the applications that list the policy
MISSING = object()  # the stub answers without an app_count
ID_ENV = ("PS_ACCESS_APP_ID", "PS_ACCESS_SMOKE_POLICY_ID", "PS_ACCESS_TESTERS_POLICY_ID")
UNRELATED_POLICY = policy(
    uid(60),
    "Facility staff",
    decision="allow",
    include=[{"email_domain": {"domain": "facility.example"}}],
    require=[],
    exclude=[],
)
UNRELATED_APP = app(
    uid(70), "Facility app", ["facility.example"], policies=[{"id": uid(60), "precedence": 1}]
)


class Stub:
    """The Access API of one account, held in memory: lists, reads by id, creates and updates."""

    def __init__(
        self,
        mock: responses.RequestsMock,
        *,
        policies: list[dict] | None = None,
        apps: list[dict] | None = None,
        tokens: list[dict] | None = None,
    ):
        self.mock = mock
        self.providers = [dict(OTP_PROVIDER)]
        self.tokens = [dict(t) for t in (TOKENS if tokens is None else tokens)]
        self.policies = {p["id"]: dict(p) for p in (policies or [])}
        self.apps = {a["id"]: dict(a) for a in (apps or [])}
        self.paging: dict[str, str] = {}  # list name -> "truncated" | "none"
        self.failures: dict[tuple[str, str], tuple[int, str]] = {}
        self.app_count: dict[str, object] = {}
        self.quirks: set[str] = set()  # "null-read": a read by id answers null; "no-id": a create
        self._next = 0xA00  # ids the stub makes carry hex letters, like real ones
        lists = {
            "identity_providers": lambda: self.providers,
            "service_tokens": lambda: self.tokens,
            "policies": lambda: [self._view("policies", p) for p in self.policies.values()],
            "apps": lambda: list(self.apps.values()),
        }
        for key, items in lists.items():
            mock.add_callback(responses.GET, f"{API}/{key}", callback=self._list(key, items))
        for key in ("policies", "apps"):
            by_id = re.compile(re.escape(f"{API}/{key}") + r"/[\w-]+$")
            mock.add_callback(responses.POST, f"{API}/{key}", callback=self._create(key))
            mock.add_callback(responses.GET, by_id, callback=self._get(key))
            mock.add_callback(responses.PUT, by_id, callback=self._update(key))

    def _collection(self, key: str) -> dict[str, dict]:
        return self.policies if key == "policies" else self.apps

    def _answer(self, result, **extra) -> tuple[int, dict, str]:
        return 200, {}, json.dumps({"success": True, "errors": [], "result": result, **extra})

    def _error(self, status: int, message: str) -> tuple[int, dict, str]:
        body = {"success": False, "errors": [{"code": 1000, "message": message}]}
        return status, {}, json.dumps(body)

    def _view(self, key: str, item: dict) -> dict:
        view = dict(item)
        if key == "policies":
            override = self.app_count.get(item["id"], NATURAL)
            if override is NATURAL:
                view["app_count"] = sum(
                    1
                    for stored in self.apps.values()
                    if item["id"] in {link["id"] for link in stored.get("policies") or []}
                )
            elif override is not MISSING:
                view["app_count"] = override
        return view

    def _list(self, key: str, items):
        def callback(request):
            assert request.params.get("per_page") == "1000"
            if ("GET", key) in self.failures:
                return self._error(*self.failures[("GET", key)])
            info = {"page": 1, "per_page": 1000, "count": len(items()), "total_pages": 1}
            extra: dict = {"result_info": info}
            if self.paging.get(key) == "truncated":
                info["total_pages"] = 2
            if self.paging.get(key) == "none":
                extra = {}
            return self._answer(items(), **extra)

        return callback

    def _get(self, key: str):
        def callback(request):
            item_id = request.url.rsplit("/", 1)[1]
            if ("GET", f"{key}/{item_id}") in self.failures:
                return self._error(*self.failures[("GET", f"{key}/{item_id}")])
            item = self._collection(key).get(item_id)
            if item is None:
                return self._error(404, "not found")
            if "null-read" in self.quirks:
                return self._answer(None)
            return self._answer(self._view(key, item))

        return callback

    def _store(self, key: str, body: dict, item_id: str, previous: dict | None):
        stored = {**body, "id": item_id, "created_at": (previous or {}).get("created_at", CREATED)}
        if key == "policies":
            stored["reusable"] = True
            return stored
        links = []
        for link in body["policies"]:
            if link["id"] not in self.policies:
                return None
            linked = self.policies[link["id"]]
            links.append({**link, "name": linked["name"], "decision": linked["decision"]})
        stored.update(
            policies=links,
            aud=(previous or {}).get("aud", AUD),
            self_hosted_domains=[body["domain"]],
        )
        return stored

    def _create(self, key: str):
        def callback(request):
            if ("POST", key) in self.failures:
                return self._error(*self.failures[("POST", key)])
            self._next += 1
            stored = self._store(
                key, json.loads(request.body), f"00000000-0000-4000-8000-{self._next:012x}", None
            )
            if stored is None:
                return self._error(400, "a policy of the application does not exist")
            self._collection(key)[stored["id"]] = stored
            if "no-id" in self.quirks:
                return self._answer({"name": stored["name"]})
            return self._answer(self._view(key, stored))

        return callback

    def _update(self, key: str):
        def callback(request):
            item_id = request.url.rsplit("/", 1)[1]
            previous = self._collection(key).get(item_id)
            if previous is None:
                return self._error(404, "not found")
            stored = self._store(key, json.loads(request.body), item_id, previous)
            if stored is None:
                return self._error(400, "a policy of the application does not exist")
            self._collection(key)[item_id] = stored
            return self._answer(self._view(key, stored))

        return callback

    def calls(self, since: int = 0):
        return [
            (str(call.request.method), str(call.request.url).split("?")[0].removeprefix(API), call)
            for call in self.mock.calls[since:]
        ]

    def writes(self, since: int = 0) -> list[tuple[str, str]]:
        return [(method, path) for method, path, _ in self.calls(since) if method != "GET"]

    def reads(self, since: int = 0) -> list[str]:
        return [path for method, path, _ in self.calls(since) if method == "GET"]

    def sent(self, since: int = 0) -> list[tuple[str, str, dict]]:
        sent = []
        for method, path, call in self.calls(since):
            body = call.request.body
            if method != "GET":
                assert isinstance(body, str | bytes)
                sent.append((method, path, json.loads(body)))
        return sent


@dataclass(frozen=True)
class Lists:
    """The folder of the two level files; a made-up one in the test's own temporary folder."""

    folder: Path

    def write(self, *, testers: str | None = None, full: str | None = None) -> None:
        for name, text in (("testers.txt", testers), ("full.txt", full)):
            if text is not None:
                (self.folder / name).write_bytes(text.encode())


@dataclass(frozen=True)
class Npx:
    """A stand-in ``npx``, first on PATH: it records its call and never reaches the network."""

    folder: Path

    def calls(self) -> int:
        record = self.folder / "calls"
        return len(record.read_text().splitlines()) if record.exists() else 0

    def seen(self, what: str) -> str:
        return (self.folder / what).read_text()

    def fail(self, code: int) -> None:
        (self.folder / "code").write_text(str(code))


@pytest.fixture
def lists(tmp_path, monkeypatch) -> Lists:
    folder = tmp_path / "lists"
    folder.mkdir()
    monkeypatch.setenv("PS_ACCESS_LISTS_DIR", str(folder))
    made = Lists(folder)
    made.write(testers=f"{TESTER}\n", full="")
    return made


@pytest.fixture
def npx(tmp_path, monkeypatch) -> Npx:
    folder = tmp_path / "npx"
    (folder / "bin").mkdir(parents=True)
    made = Npx(folder)
    made.fail(0)
    fake = folder / "bin" / "npx"
    # Like a talkative wrangler, it repeats the value it got on both of its outputs.
    fake.write_text(
        "#!/bin/sh\n"
        f'started_in=$(pwd); cd "{folder}" || exit 99\n'
        'echo call >> calls; echo "$started_in" > cwd\n'
        'for a in "$@"; do echo "$a"; done > args\n'
        'printf %s "$CLOUDFLARE_API_BASE_URL" > api_base\n'
        'cat > stdin; cp stdin "stdin-$4"; cat stdin; cat stdin >&2\n'
        'exit "$(cat code)"\n'
    )
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder / 'bin'}:{os.environ['PATH']}")
    return made


@pytest.fixture
def env(monkeypatch, lists, npx):
    monkeypatch.setenv("CLOUDFLARE_API_BASE", BASE)
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", TOKEN)
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", ACCOUNT_ID)
    monkeypatch.setenv("PS_ACCESS_DOMAINS", DOMAINS)
    monkeypatch.setenv("PS_ACCESS_CLIENT_ID", CLIENT_ID)
    for name in (*ID_ENV, "PS_ACCESS_CLIENT_ID_NEXT", "PS_ACCESS_EMAILS"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def mock():
    with responses.RequestsMock(assert_all_requests_are_fired=False) as requests_mock:
        yield requests_mock


def account(mock) -> Stub:
    return Stub(mock, policies=[UNRELATED_POLICY], apps=[UNRELATED_APP])


def lines_of(text: str) -> list[dict]:
    """The lines of the Access resources: every line but those of the Worker secrets."""
    lines = [json.loads(line) for line in text.splitlines()]
    return [line for line in lines if line["resource"] != "worker secret"]


def secret_line(text: str) -> dict:
    """The line of the full list, which is the last line printed, after that of the testers."""
    lines = [json.loads(line) for line in text.splitlines()]
    named = [line["name"] for line in lines if line["resource"] == "worker secret"]
    assert named == ["PS_TESTER_EMAILS", "PS_FULL_EMAILS"]
    assert lines[-1]["name"] == "PS_FULL_EMAILS"
    return lines[-1]


def record_ids(monkeypatch, out: str) -> dict[str, str]:
    ids = {line["name"]: line["id"] for line in lines_of(out)}
    for name, setting in access_mod.ID_SETTINGS.items():
        monkeypatch.setenv(setting, ids[name])
    return ids


def applied_account(mock, monkeypatch, capsys) -> tuple[Stub, dict[str, str]]:
    """An account after a first --apply, with the three ids recorded in the environment."""
    stub = account(mock)
    assert access_mod.main(["--apply"]) == 0
    return stub, record_ids(monkeypatch, capsys.readouterr().out)


def assert_no_secret(text: str) -> None:
    for secret in (*SECRETS, AUD, "tok-1", "tok-2"):
        assert secret not in text, secret


def test_dry_run_reads_only_and_prints_counts(env, mock, capsys):
    stub = account(mock)
    assert access_mod.main(["--dry-run"]) == 0
    out = capsys.readouterr()
    assert stub.writes() == []
    assert sorted(stub.reads()) == ["/apps", "/identity_providers", "/policies", "/service_tokens"]
    lines = lines_of(out.out)
    assert [
        (line["resource"], line["name"], line["op"], line["applied"], line["id"]) for line in lines
    ] == [
        ("policy", SMOKE, "create", False, None),
        ("policy", TESTERS, "create", False, None),
        ("application", APP, "create", False, None),
    ]
    assert (lines[0]["decision"], lines[0]["rules"]) == ("non_identity", {"service_token": 1})
    assert (lines[1]["decision"], lines[1]["rules"]) == (
        "allow",
        {"email_domain": 2, "email": 1},
    )
    assert (lines[2]["session_duration"], lines[2]["otp_id"], lines[2]["aud_start"]) == (
        "720h",
        OTP_ID,
        None,
    )
    assert_no_secret(out.out + out.err)


def test_dry_run_with_recorded_ids_reads_each_by_id_and_changes_nothing(
    env, mock, monkeypatch, capsys
):
    stub, ids = applied_account(mock, monkeypatch, capsys)
    before = len(mock.calls)
    assert access_mod.main(["--dry-run"]) == 0
    out = capsys.readouterr()
    assert stub.writes(before) == []
    assert sorted(stub.reads(before)) == sorted(
        ["/apps", "/identity_providers", "/policies", "/service_tokens"]
        + [f"/policies/{ids[SMOKE]}", f"/policies/{ids[TESTERS]}", f"/apps/{ids[APP]}"]
    )
    lines = lines_of(out.out)
    assert [(line["name"], line["op"], line["applied"], line["id"]) for line in lines] == [
        (SMOKE, "unchanged", False, ids[SMOKE]),
        (TESTERS, "unchanged", False, ids[TESTERS]),
        (APP, "unchanged", False, ids[APP]),
    ]
    assert lines[2]["aud_start"] == "abcd"  # the first four characters, never the whole tag
    assert_no_secret(out.out + out.err)


def test_no_flag_means_dry_run(env, mock):
    stub = account(mock)
    assert access_mod.main([]) == 0
    assert stub.writes() == []


@pytest.mark.parametrize("mode", ["truncated", "none"])
@pytest.mark.parametrize("name", ["identity_providers", "service_tokens", "policies", "apps"])
def test_a_truncated_list_stops_everything(env, mock, capsys, name, mode):
    stub = account(mock)
    stub.paging[name] = mode
    assert access_mod.main(["--apply"]) == 1
    out = capsys.readouterr()
    assert stub.writes() == [] and out.out == ""
    assert f"/{name}" in out.err and "nothing done" in out.err


def test_apply_writes_policies_then_the_app_in_order(env, mock, monkeypatch, capsys):
    stub = account(mock)
    assert access_mod.main(["--apply"]) == 0
    out = capsys.readouterr()
    assert stub.writes() == [("POST", "/policies"), ("POST", "/policies"), ("POST", "/apps")]
    (_, _, smoke), (_, _, testers), (_, _, app_body) = stub.sent()
    assert (smoke["name"], testers["name"], app_body["name"]) == (SMOKE, TESTERS, APP)
    lines = lines_of(out.out)
    assert [(line["name"], line["op"], line["applied"]) for line in lines] == [
        (SMOKE, "create", True),
        (TESTERS, "create", True),
        (APP, "create", True),
    ]
    ids = {line["name"]: line["id"] for line in lines}
    assert all(ids.values()) and len(set(ids.values())) == 3
    assert app_body["policies"] == [
        {"id": ids[SMOKE], "precedence": 1},
        {"id": ids[TESTERS], "precedence": 2},
    ]
    assert lines[2]["aud_start"] == "abcd" and lines[2]["otp_id"] == OTP_ID
    assert_no_secret(out.out + out.err)
    # Nothing else of the account was written: the unrelated policy and app are as they were.
    assert stub.policies[uid(60)] == UNRELATED_POLICY and stub.apps[uid(70)] == UNRELATED_APP


def test_a_second_run_with_the_ids_recorded_writes_nothing(env, mock, monkeypatch, capsys):
    stub, ids = applied_account(mock, monkeypatch, capsys)
    first = stub.writes()
    assert access_mod.main(["--apply"]) == 0
    assert stub.writes() == first
    lines = lines_of(capsys.readouterr().out)
    assert [(line["op"], line["applied"]) for line in lines] == [("unchanged", False)] * 3
    assert [line["id"] for line in lines] == [ids[SMOKE], ids[TESTERS], ids[APP]]


def test_a_second_run_without_the_ids_is_refused_and_adopts_nothing(env, mock, monkeypatch, capsys):
    stub = account(mock)
    assert access_mod.main(["--apply"]) == 0
    capsys.readouterr()
    first = stub.writes()
    assert access_mod.main(["--apply"]) == 1
    out = capsys.readouterr()
    assert stub.writes() == first and out.out == ""
    assert "no recorded id" in out.err and CREATED_AT_SHOWN.search(out.err)
    assert not any(word in out.err.lower() for word in INSTRUCTION_WORDS)


def test_apply_updates_in_place_by_id(env, mock, monkeypatch, capsys):
    stub, ids = applied_account(mock, monkeypatch, capsys)
    before = len(mock.calls)
    testers = stub.policies[ids[TESTERS]]
    testers["include"] = testers["include"][:-1]
    assert access_mod.main(["--apply"]) == 0
    assert stub.writes(before) == [("PUT", f"/policies/{ids[TESTERS]}")]
    (_, _, body) = stub.sent(before)[0]
    assert len(body["include"]) == 3  # put back
    lines = lines_of(capsys.readouterr().out)
    assert [(line["name"], line["op"], line["applied"]) for line in lines] == [
        (SMOKE, "unchanged", False),
        (TESTERS, "update", True),
        (APP, "unchanged", False),
    ]
    assert access_mod.main(["--apply"]) == 0  # and then it is idempotent
    assert len(stub.writes(before)) == 1


def test_apply_puts_back_an_app_changed_by_hand(env, mock, monkeypatch, capsys):
    stub, ids = applied_account(mock, monkeypatch, capsys)
    before = len(mock.calls)
    stub.apps[ids[APP]]["session_duration"] = "24h"
    assert access_mod.main(["--apply"]) == 0
    assert stub.writes(before) == [("PUT", f"/apps/{ids[APP]}")]
    assert stub.apps[ids[APP]]["session_duration"] == "720h"
    assert stub.apps[ids[APP]]["aud"] == AUD  # the same application, the same audience tag


def test_a_rotation_admits_both_tokens_then_one(env, mock, monkeypatch, capsys):
    stub, ids = applied_account(mock, monkeypatch, capsys)
    before = len(mock.calls)
    monkeypatch.setenv("PS_ACCESS_CLIENT_ID_NEXT", NEXT_CLIENT_ID)
    assert access_mod.main(["--apply"]) == 0
    assert stub.writes(before) == [("PUT", f"/policies/{ids[SMOKE]}")]
    assert [r["service_token"]["token_id"] for r in stub.policies[ids[SMOKE]]["include"]] == [
        "tok-1",
        "tok-2",
    ]
    capsys.readouterr()
    monkeypatch.delenv("PS_ACCESS_CLIENT_ID_NEXT")
    assert access_mod.main(["--apply"]) == 0
    assert [r["service_token"]["token_id"] for r in stub.policies[ids[SMOKE]]["include"]] == [
        "tok-1"
    ]
    assert_no_secret(capsys.readouterr().out)


def test_writes_only_ever_reach_the_recorded_resources(env, mock, monkeypatch, capsys):
    stub, ids = applied_account(mock, monkeypatch, capsys)
    stub.policies[ids[TESTERS]]["include"] = []
    stub.apps[ids[APP]]["session_duration"] = "1h"
    stub.policies[ids[SMOKE]]["decision"] = "allow"
    assert access_mod.main(["--apply"]) == 0
    allowed = {
        ("POST", "/policies"),
        ("POST", "/apps"),
        *(("PUT", f"/policies/{ids[n]}") for n in (SMOKE, TESTERS)),
        ("PUT", f"/apps/{ids[APP]}"),
    }
    assert set(stub.writes()) <= allowed
    for _, _, body in stub.sent():
        assert body["name"] in (SMOKE, TESTERS, APP)


@pytest.mark.parametrize("name", [SMOKE, TESTERS], ids=["smoke-policy", "testers-policy"])
@pytest.mark.parametrize("mode", ["--apply", "--dry-run"])
@pytest.mark.parametrize(
    "case, count, listed, proceeds, fragments",
    [
        pytest.param("a", 0, True, True, [], id="a-no-application-uses-it"),
        pytest.param("b", NATURAL, True, True, [], id="b-one-user-and-it-is-our-app"),
        pytest.param(
            "c", 1, False, False, ["1 application", "does not list"], id="c-one-user-not-ours"
        ),
        pytest.param("d", 2, True, False, ["2 applications"], id="d-two-users"),
        pytest.param("e", MISSING, True, False, ["without an application count"], id="e-no-count"),
        pytest.param("e2", "1", True, False, ["without an application count"], id="e2-count-text"),
        pytest.param("f", 1, None, False, ["1 application", "not there"], id="f-app-gone"),
    ],
)
def test_a_recorded_policy_is_updated_only_when_no_other_app_uses_it(
    env, mock, monkeypatch, capsys, name, mode, case, count, listed, proceeds, fragments
):
    stub, ids = applied_account(mock, monkeypatch, capsys)
    policy_id = ids[name]
    stub.policies[policy_id]["include"] = stub.policies[policy_id]["include"][:-1]
    if listed is False:
        links = stub.apps[ids[APP]]["policies"]
        stub.apps[ids[APP]]["policies"] = [link for link in links if link["id"] != policy_id]
    if listed is None:
        del stub.apps[ids[APP]]
    if count is not NATURAL:
        stub.app_count[policy_id] = count
    before = len(mock.calls)
    rc = access_mod.main([mode])
    out = capsys.readouterr()
    if proceeds:
        assert rc == 0
        expected = [("PUT", f"/policies/{policy_id}")] if mode == "--apply" else []
        assert [w for w in stub.writes(before) if w[0] == "PUT"] == expected
        assert [line["op"] for line in lines_of(out.out) if line["name"] == name] == ["update"]
        return
    assert rc == 1
    assert stub.writes(before) == [] and out.out == ""  # nothing written, nothing planned
    assert name in out.err
    for fragment in fragments:
        assert fragment in out.err
    assert not any(word in out.err.lower() for word in INSTRUCTION_WORDS)


def test_a_shared_policy_is_refused_even_when_nothing_would_change(env, mock, monkeypatch, capsys):
    stub, ids = applied_account(mock, monkeypatch, capsys)
    stub.app_count[ids[TESTERS]] = 2
    before = len(mock.calls)
    assert access_mod.main(["--apply"]) == 1
    assert stub.writes(before) == [] and "2 applications" in capsys.readouterr().err


def test_a_recorded_id_that_is_gone_means_create_and_the_new_id_is_printed(
    env, mock, monkeypatch, capsys
):
    stub, ids = applied_account(mock, monkeypatch, capsys)
    before = len(mock.calls)
    del stub.apps[ids[APP]]  # the owner deleted the app at a rollback
    assert access_mod.main(["--dry-run"]) == 0
    dry = lines_of(capsys.readouterr().out)
    assert [(line["name"], line["op"]) for line in dry] == [
        (SMOKE, "unchanged"),
        (TESTERS, "unchanged"),
        (APP, "create"),
    ]
    assert access_mod.main(["--apply"]) == 0
    lines = lines_of(capsys.readouterr().out)
    assert stub.writes(before) == [("POST", "/apps")]
    ((_, _, body),) = stub.sent(before)
    assert body["policies"] == [
        {"id": ids[SMOKE], "precedence": 1},
        {"id": ids[TESTERS], "precedence": 2},
    ]
    new_id = lines[2]["id"]
    assert new_id and new_id != ids[APP] and stub.apps[new_id]["name"] == APP


def test_a_gone_policy_with_nothing_of_its_name_is_created_and_the_app_follows(
    env, mock, monkeypatch, capsys
):
    stub, ids = applied_account(mock, monkeypatch, capsys)
    before = len(mock.calls)
    del stub.policies[ids[TESTERS]]
    assert access_mod.main(["--apply"]) == 0
    lines = lines_of(capsys.readouterr().out)
    assert [(line["name"], line["op"]) for line in lines] == [
        (SMOKE, "unchanged"),
        (TESTERS, "create"),
        (APP, "update"),
    ]
    assert stub.writes(before) == [("POST", "/policies"), ("PUT", f"/apps/{ids[APP]}")]
    assert stub.sent(before)[1][2]["policies"][1]["id"] == lines[1]["id"] != ids[TESTERS]


def test_an_apply_that_stops_part_way_has_shown_the_ids_and_the_next_run_finishes_the_set(
    env, mock, monkeypatch, capsys
):
    stub = account(mock)
    stub.failures[("POST", "apps")] = (500, "temporary")
    assert access_mod.main(["--apply"]) == 1
    first = capsys.readouterr()
    printed = lines_of(first.out)
    assert [(line["name"], line["op"], line["applied"]) for line in printed] == [
        (SMOKE, "create", True),
        (TESTERS, "create", True),
    ]
    monkeypatch.setenv("PS_ACCESS_SMOKE_POLICY_ID", printed[0]["id"])
    monkeypatch.setenv("PS_ACCESS_TESTERS_POLICY_ID", printed[1]["id"])
    del stub.failures[("POST", "apps")]
    before = len(mock.calls)
    assert access_mod.main(["--apply"]) == 0  # the unused policies are at app_count 0
    lines = lines_of(capsys.readouterr().out)
    assert [(line["name"], line["op"]) for line in lines] == [
        (SMOKE, "unchanged"),
        (TESTERS, "unchanged"),
        (APP, "create"),
    ]
    assert stub.writes(before) == [("POST", "/apps")]


@pytest.mark.parametrize(
    "seed, fragments",
    [
        pytest.param(
            {"policies": [policy(uid(81), TESTERS, decision="allow")]},
            ["Testers", uid(81), "no recorded id", "created_at"],
            id="a-testers-nobody-recorded",
        ),
        pytest.param(
            {"policies": [policy(uid(82), SMOKE, decision="non_identity")]},
            ["Smoke tests", uid(82), "no recorded id"],
            id="a-smoke-policy-nobody-recorded",
        ),
        pytest.param(
            {"apps": [app(uid(83), APP, [HOSTNAME])]},
            ["PortfolioSight", uid(83), "no recorded id"],
            id="an-app-of-our-name-nobody-recorded",
        ),
        pytest.param(
            {"apps": [app(uid(84), "Barker storage", [HOSTNAME])]},
            ["Barker storage", uid(84), "1 application"],
            id="another-app-on-the-apex",
        ),
        pytest.param(
            {"apps": [app(uid(85), "Everything", ["*.portfoliosight.ai"])]},
            ["Everything", "*.portfoliosight.ai"],
            id="wildcard-app",
        ),
        pytest.param(
            {"apps": [app(uid(86), "Api edge", ["api.portfoliosight.ai"])]},
            ["Api edge", "api.portfoliosight.ai"],
            id="api-app",
        ),
    ],
)
@pytest.mark.parametrize("mode", ["--apply", "--dry-run"])
def test_conflict_refusals_run_before_any_write_and_instruct_nothing(
    env, mock, capsys, seed, fragments, mode
):
    stub = Stub(
        mock,
        policies=[UNRELATED_POLICY, *seed.get("policies", [])],
        apps=[UNRELATED_APP, *seed.get("apps", [])],
    )
    assert access_mod.main([mode]) == 1
    out = capsys.readouterr()
    assert stub.writes() == [] and out.out == ""
    for fragment in fragments:
        assert fragment in out.err
    assert not any(word in out.err.lower() for word in INSTRUCTION_WORDS)
    assert_no_secret(out.err)


@pytest.mark.parametrize(
    "setting, resource, fragments",
    [
        pytest.param(
            "PS_ACCESS_TESTERS_POLICY_ID",
            UNRELATED_POLICY,
            [uid(60), "Facility staff"],
            id="policy-of-another-name",
        ),
        pytest.param(
            "PS_ACCESS_APP_ID",
            app(uid(87), APP, ["staging.portfoliosight.ai"]),
            [uid(87), "staging.portfoliosight.ai"],
            id="app-on-another-hostname",
        ),
        pytest.param(
            "PS_ACCESS_APP_ID",
            app(uid(88), APP, [HOSTNAME, "www.portfoliosight.ai"]),
            [uid(88), "www.portfoliosight.ai"],
            id="app-with-a-second-destination",
        ),
        pytest.param(
            "PS_ACCESS_APP_ID",
            {**app(uid(89), APP, [HOSTNAME]), "type": "saas"},
            [uid(89), "saas"],
            id="app-of-another-type",
        ),
    ],
)
def test_a_recorded_id_that_is_no_longer_ours_is_refused_without_a_write(
    env, mock, monkeypatch, capsys, setting, resource, fragments
):
    stub = Stub(mock, policies=[UNRELATED_POLICY], apps=[UNRELATED_APP, resource])
    monkeypatch.setenv(setting, resource["id"])
    assert access_mod.main(["--apply"]) == 1
    out = capsys.readouterr()
    assert stub.writes() == [] and out.out == ""
    for fragment in fragments:
        assert fragment in out.err
    assert not any(word in out.err.lower() for word in INSTRUCTION_WORDS)


def test_a_second_resource_of_our_name_beside_the_recorded_one_stops_the_run(
    env, mock, monkeypatch, capsys
):
    stub, ids = applied_account(mock, monkeypatch, capsys)
    stub.policies[uid(90)] = policy(uid(90), TESTERS, decision="allow")
    before = len(mock.calls)
    assert access_mod.main(["--apply"]) == 1
    assert stub.writes(before) == [] and uid(90) in capsys.readouterr().err


@pytest.mark.parametrize(
    "missing",
    [
        "CLOUDFLARE_API_BASE",
        "CLOUDFLARE_API_TOKEN",
        "CLOUDFLARE_ACCOUNT_ID",
        "PS_ACCESS_DOMAINS",
        "PS_ACCESS_CLIENT_ID",
    ],
)
def test_a_missing_setting_is_named_and_nothing_is_called(env, mock, monkeypatch, capsys, missing):
    monkeypatch.delenv(missing)
    assert access_mod.main(["--apply"]) == 3
    out = capsys.readouterr()
    assert missing in out.err and len(mock.calls) == 0
    assert_no_secret(out.out + out.err)


@pytest.mark.parametrize(
    "name, value",
    [
        ("PS_ACCESS_DOMAINS", "exa@mple.org"),
        ("PS_ACCESS_DOMAINS", "exa mple.org"),
        ("CLOUDFLARE_ACCOUNT_ID", "../../zones"),
        ("PS_ACCESS_APP_ID", "../apps/x"),
        ("PS_ACCESS_SMOKE_POLICY_ID", "not-an-id"),
        ("PS_ACCESS_TESTERS_POLICY_ID", uid(1) + "/extra"),
    ],
)
def test_a_malformed_setting_is_refused_before_any_call_without_echoing_it(
    env, mock, monkeypatch, capsys, name, value
):
    monkeypatch.setenv(name, value)
    assert access_mod.main(["--apply"]) == 3
    out = capsys.readouterr()
    assert name in out.err and len(mock.calls) == 0
    assert value not in out.out + out.err


def test_a_recorded_id_in_capitals_is_still_the_same_resource(env, mock, monkeypatch, capsys):
    stub, ids = applied_account(mock, monkeypatch, capsys)
    for name, setting in access_mod.ID_SETTINGS.items():
        monkeypatch.setenv(setting, ids[name].upper())
    before = len(mock.calls)
    assert access_mod.main(["--apply"]) == 0
    assert stub.writes(before) == []


def test_no_domain_and_no_address_at_all_is_refused_before_any_call(
    env, mock, lists, npx, monkeypatch, capsys
):
    monkeypatch.setenv("PS_ACCESS_DOMAINS", "")
    lists.write(testers="# nobody yet\n\n", full="")
    assert access_mod.main(["--apply"]) == 3
    assert len(mock.calls) == 0 and npx.calls() == 0
    err = capsys.readouterr().err
    for name in ("PS_ACCESS_DOMAINS", "testers.txt", "full.txt"):
        assert name in err


def test_addresses_alone_are_enough_and_a_domain_rule_is_not_invented(
    env, mock, monkeypatch, capsys
):
    monkeypatch.setenv("PS_ACCESS_DOMAINS", "")
    stub = account(mock)
    assert access_mod.main(["--apply"]) == 0
    testers = next(body for _, _, body in stub.sent() if body["name"] == TESTERS)
    assert testers["include"] == [{"email": {"email": "friend@example.com"}}]
    assert lines_of(capsys.readouterr().out)[1]["rules"] == {"email": 1}


# ---------------------------------------------------------------- the level files and the secret


def sent_rules(stub: Stub) -> list[dict]:
    return next(body for _, _, body in stub.sent() if body["name"] == TESTERS)["include"]


def test_the_policy_holds_the_domains_and_the_addresses_of_both_files(
    env, mock, lists, npx, capsys
):
    lists.write(
        testers="# the first testers\n\nFriend@Example.com\r\n  second@example.com  \n",
        full="\n   # chosen\nFULL@example.com",
    )
    stub = account(mock)
    assert access_mod.main(["--apply"]) == 0
    assert sent_rules(stub) == [
        {"email_domain": {"domain": "example.org"}},
        {"email_domain": {"domain": "example.net"}},
        {"email": {"email": "friend@example.com"}},
        {"email": {"email": "second@example.com"}},
        {"email": {"email": "full@example.com"}},
    ]
    assert npx.seen("stdin") == "full@example.com"
    assert lines_of(capsys.readouterr().out)[1]["rules"] == {"email_domain": 2, "email": 3}


def test_an_address_written_twice_in_one_file_counts_once(env, mock, lists, npx, capsys):
    lists.write(testers="", full="full@example.com\nFull@Example.com\n")
    stub = account(mock)
    assert access_mod.main(["--apply"]) == 0
    assert sent_rules(stub)[2:] == [{"email": {"email": FULL}}]
    assert npx.seen("stdin") == FULL
    assert secret_line(capsys.readouterr().out)["addresses"] == 1


@pytest.mark.parametrize("name", ["testers.txt", "full.txt"])
@pytest.mark.parametrize("mode", ["--apply", "--dry-run"])
def test_a_missing_file_is_refused_before_any_call(env, mock, lists, npx, capsys, name, mode):
    (lists.folder / name).unlink()
    assert access_mod.main([mode]) == 3
    out = capsys.readouterr()
    assert name in out.err and out.out == ""
    assert len(mock.calls) == 0 and npx.calls() == 0
    assert_no_secret(out.err)


@pytest.mark.parametrize("name", ["testers", "full"])
@pytest.mark.parametrize(
    "bad",
    [
        pytest.param("plainaddress", id="no-at"),
        pytest.param("two@at@example.com", id="two-ats"),
        pytest.param("@example.com", id="no-local-part"),
        pytest.param("user@", id="no-domain"),
        pytest.param("user@localhost", id="no-dot-in-the-domain"),
        pytest.param("us er@example.com", id="space"),
        pytest.param("one@example.com,two@example.com", id="two-on-a-line"),
        pytest.param("one@example.com # a note", id="note-after-the-address"),
        pytest.param("Some One <one@example.com>", id="name-and-address"),
        pytest.param("on\xe9@example.com", id="outside-ascii"),
        pytest.param(f"boo{chr(0x212A)}@example.com", id="kelvin-sign-that-lowers-to-k"),
        pytest.param("one@example.com\x00", id="control-character"),
    ],
)
def test_a_bad_line_is_refused_by_file_and_number_and_never_shown(
    env, mock, lists, npx, capsys, name, bad
):
    lists.write(**{name: f"# note\n\nother@example.com\n{bad}\n"})
    assert access_mod.main(["--apply"]) == 3
    out = capsys.readouterr()
    assert f"{name}.txt line 4" in out.err and out.out == ""
    assert len(mock.calls) == 0 and npx.calls() == 0
    for value in (bad, "one@example.com", "other@example.com", "example.com"):
        assert value not in out.err


def test_a_comment_may_hold_any_bytes(env, mock, lists):
    (lists.folder / "testers.txt").write_bytes(b"# Ren\xe9, a@b@c\nfriend@example.com\n")
    stub = account(mock)
    assert access_mod.main(["--apply"]) == 0
    assert sent_rules(stub)[2:] == [{"email": {"email": TESTER}}]


def test_an_address_in_both_files_is_refused_by_line_numbers(env, mock, lists, npx, capsys):
    lists.write(testers=f"# note\n{TESTER}\n", full="Friend@EXAMPLE.com\n")
    assert access_mod.main(["--apply"]) == 3
    out = capsys.readouterr()
    assert "testers.txt line 2" in out.err and "full.txt line 1" in out.err
    assert len(mock.calls) == 0 and npx.calls() == 0
    assert "example" not in out.err.lower() and out.out == ""


@pytest.mark.parametrize("value", [TESTER, "", "other@example.com"])
def test_the_old_address_setting_is_refused_while_it_is_set(
    env, mock, npx, monkeypatch, capsys, value
):
    monkeypatch.setenv("PS_ACCESS_EMAILS", value)
    assert access_mod.main(["--apply"]) == 3
    out = capsys.readouterr()
    assert "PS_ACCESS_EMAILS" in out.err and "testers.txt" in out.err
    assert len(mock.calls) == 0 and npx.calls() == 0
    assert "example.com" not in out.err


def test_the_full_list_goes_to_wrangler_on_stdin_only(env, mock, lists, npx, capfd):
    lists.write(full="full@example.com\nsecond-full@example.com\n")
    account(mock)
    assert access_mod.main(["--apply"]) == 0
    assert npx.calls() == 2
    assert npx.seen("args").splitlines() == ["wrangler", "secret", "put", "PS_FULL_EMAILS"]
    assert npx.seen("stdin") == "full@example.com,second-full@example.com"
    assert Path(npx.seen("cwd").strip()) == ROOT / "web"  # where the Worker's name is configured
    out = capfd.readouterr()  # what the child process prints would show here too
    line = secret_line(out.out)
    assert (line["name"], line["op"], line["applied"], line["addresses"]) == (
        "PS_FULL_EMAILS",
        "write",
        True,
        2,
    )
    assert "second-full" not in out.out + out.err
    assert_no_secret(out.out + out.err)


@pytest.mark.parametrize("override", [False, True])
def test_the_secret_goes_to_the_same_api_as_the_access_resources(
    env, mock, npx, monkeypatch, override
):
    # wrangler reads its own setting, and falls back to the real account without it
    monkeypatch.delenv("CLOUDFLARE_API_BASE_URL", raising=False)
    if override:
        monkeypatch.setenv("CLOUDFLARE_API_BASE", "http://wrong.invalid/v4")
        monkeypatch.setenv("CLOUDFLARE_API_BASE_URL", "http://wrong.invalid/v4")
    account(mock)
    assert access_mod.main(["--apply", *(["--api-base", BASE] if override else [])]) == 0
    assert npx.seen("api_base") == BASE


def test_the_tester_list_holds_the_testers_and_the_domains(env, mock, lists, npx, capsys):
    lists.write(testers="one@example.com\ntwo@example.com\n", full=f"{FULL}\n")
    account(mock)
    assert access_mod.main(["--apply"]) == 0
    domains = [f"@{domain}" for domain in access_mod.parse_domains(DOMAINS)]
    assert npx.seen("stdin-PS_TESTER_EMAILS").split(",") == [
        "one@example.com",
        "two@example.com",
        *domains,
    ]
    assert npx.seen("stdin-PS_FULL_EMAILS") == FULL
    assert_no_secret(capsys.readouterr().out)


def test_an_empty_full_file_writes_a_single_comma(env, mock, npx, capsys):
    account(mock)
    assert access_mod.main(["--apply"]) == 0
    assert npx.seen("stdin") == ","
    assert secret_line(capsys.readouterr().out)["addresses"] == 0


def test_the_secret_is_written_again_when_nothing_else_changes(
    env, mock, lists, npx, monkeypatch, capsys
):
    """Cloudflare does not return a secret, so the script cannot tell and always writes."""
    applied_account(mock, monkeypatch, capsys)
    lists.write(testers="", full=f"{TESTER}\n")  # one line moved: the login list is the same
    assert access_mod.main(["--apply"]) == 0
    assert npx.calls() == 4 and npx.seen("stdin") == TESTER
    assert [line["op"] for line in lines_of(capsys.readouterr().out)] == ["unchanged"] * 3


@pytest.mark.parametrize("argv", [["--dry-run"], []])
def test_a_dry_run_starts_no_wrangler_and_prints_the_count(env, mock, lists, npx, capsys, argv):
    lists.write(full="full@example.com\nsecond-full@example.com\n")
    stub = account(mock)
    assert access_mod.main(argv) == 0
    assert npx.calls() == 0 and stub.writes() == []
    out = capsys.readouterr()
    line = secret_line(out.out)
    assert (line["op"], line["applied"], line["addresses"]) == ("write", False, 2)
    assert_no_secret(out.out + out.err)


def assert_only_the_login_list_was_applied(stub: Stub, out) -> None:
    assert ("POST", "/apps") in stub.writes()
    assert "login list was applied" in out.err and "full list was not" in out.err
    assert all(line["applied"] for line in lines_of(out.out)) and len(out.out.splitlines()) == 3
    assert_no_secret(out.out + out.err)


def test_a_failed_secret_write_says_what_was_applied(env, mock, lists, npx, capfd):
    lists.write(full=f"{FULL}\n")
    npx.fail(7)
    stub = account(mock)
    assert access_mod.main(["--apply"]) == 1
    out = capfd.readouterr()
    assert_only_the_login_list_was_applied(stub, out)
    assert "7" in out.err


def test_a_wrangler_that_cannot_start_says_what_was_applied(
    env, mock, lists, tmp_path, monkeypatch, capfd
):
    lists.write(full=f"{FULL}\n")
    (tmp_path / "no-programs").mkdir()
    monkeypatch.setenv("PATH", str(tmp_path / "no-programs"))
    stub = account(mock)
    assert access_mod.main(["--apply"]) == 1
    assert_only_the_login_list_was_applied(stub, capfd.readouterr())


@pytest.mark.parametrize("key", ["policies", "apps"])
def test_a_failed_access_write_leaves_the_secret_alone(env, mock, npx, capsys, key):
    stub = account(mock)
    stub.failures[("POST", key)] = (500, "boom")
    assert access_mod.main(["--apply"]) == 1
    assert npx.calls() == 0
    assert "worker secret" not in capsys.readouterr().out


def test_an_api_error_echoing_an_address_is_redacted(env, mock, capsys):
    stub = account(mock)
    echo = f"bad rule friend@example.com example.org {TOKEN} {CLIENT_ID} example.net"
    stub.failures[("POST", "policies")] = (400, echo)
    assert access_mod.main(["--apply"]) == 1
    out = capsys.readouterr()
    assert out.err.count("[redacted]") >= 5 and "400" in out.err
    assert_no_secret(out.out + out.err)
    assert stub.writes() == [("POST", "/policies")]  # it stopped at the first refused write


def test_a_resource_name_from_the_account_is_redacted_in_a_refusal(env, mock, capsys):
    stub = Stub(
        mock,
        policies=[UNRELATED_POLICY],
        apps=[UNRELATED_APP, app(uid(84), "Team friend@example.com", [HOSTNAME])],
    )
    assert access_mod.main(["--apply"]) == 1
    out = capsys.readouterr()
    assert "Team [redacted]" in out.err
    assert_no_secret(out.out + out.err)
    assert stub.writes() == []


def test_a_value_the_api_echoes_into_an_output_line_is_redacted(env, mock, capsys):
    stub = account(mock)
    stub.providers[0]["id"] = "idp-friend@example.com"
    assert access_mod.main(["--dry-run"]) == 0
    out = capsys.readouterr()
    assert "idp-[redacted]" in out.out
    assert_no_secret(out.out + out.err)


def test_an_address_that_is_not_in_the_lists_is_redacted_too(env, mock, capsys):
    """Codex round 1, P1: names and API text from the account can carry other people's addresses."""
    stranger = "stranger@elsewhere.example"
    stub = Stub(
        mock,
        policies=[UNRELATED_POLICY],
        apps=[UNRELATED_APP, app(uid(84), f"Access for {stranger}", [HOSTNAME])],
    )
    assert access_mod.main(["--apply"]) == 1
    out = capsys.readouterr()
    assert stranger not in out.out + out.err and "Access for [redacted]" in out.err
    assert stub.writes() == []


def test_an_api_error_with_an_address_that_is_not_in_the_lists_is_redacted(env, mock, capsys):
    stub = account(mock)
    stub.failures[("POST", "policies")] = (409, "rule exists for stranger@elsewhere.example (dup)")
    assert access_mod.main(["--apply"]) == 1
    out = capsys.readouterr()
    assert "stranger@elsewhere.example" not in out.out + out.err and "409" in out.err


def test_a_value_the_api_echoes_into_a_line_is_redacted_even_when_it_is_not_in_the_lists(
    env, mock, capsys
):
    stub = account(mock)
    stub.providers[0]["id"] = "idp-stranger@elsewhere.example"
    assert access_mod.main(["--dry-run"]) == 0
    out = capsys.readouterr()
    assert "stranger@elsewhere.example" not in out.out + out.err and "[redacted]" in out.out


@pytest.mark.parametrize(
    "argv",
    [
        ["friend@example.com"],
        ["--ap=friend@example.com"],
        ["--apply", "--dry-run", "friend@example.com"],
        ["--api-base"],
        ["--nonsense=example.org"],
    ],
)
def test_a_bad_argument_is_refused_without_echoing_it(env, mock, capsys, argv):
    """Codex round 1, P2: argparse echoes what it could not parse; the script must not."""
    with pytest.raises(SystemExit) as stopped:
        access_mod.main(argv)
    out = capsys.readouterr()
    assert stopped.value.code == 64 and len(mock.calls) == 0
    for value in ("friend@example.com", "example.org"):
        assert value not in out.out + out.err
    assert "usage" in out.err


def test_a_domain_outside_the_site_is_redacted_from_a_refusal(env, mock, monkeypatch, capsys):
    """Codex round 2, P1: only portfoliosight.ai and the names under it may be relayed."""
    foreign = app(uid(87), APP, ["barker.securitysight.ai"])
    stub = Stub(mock, policies=[UNRELATED_POLICY], apps=[UNRELATED_APP, foreign])
    monkeypatch.setenv("PS_ACCESS_APP_ID", foreign["id"])
    assert access_mod.main(["--apply"]) == 1
    out = capsys.readouterr()
    assert uid(87) in out.err and "[redacted]" in out.err
    assert "securitysight" not in out.out + out.err
    assert stub.writes() == []


def test_a_domain_in_a_resource_name_or_an_api_message_is_redacted(env, mock, capsys):
    stub = Stub(
        mock,
        policies=[UNRELATED_POLICY],
        apps=[UNRELATED_APP, app(uid(84), "Team team.vendor-name.example", [HOSTNAME])],
    )
    assert access_mod.main(["--apply"]) == 1
    first = capsys.readouterr()
    assert "Team [redacted]" in first.err and "vendor-name" not in first.out + first.err
    stub = account(mock)
    stub.failures[("POST", "policies")] = (502, "gateway edge.other-vendor.net answered badly.")
    assert access_mod.main(["--apply"]) == 1
    second = capsys.readouterr()
    assert "502" in second.err and "other-vendor" not in second.out + second.err


def test_the_site_s_own_hostnames_stay_readable_in_a_refusal(env, mock, capsys):
    """Spec 4.12: a refusal names the hostname that makes it, so the owner can find the app."""
    stub = Stub(
        mock,
        policies=[UNRELATED_POLICY],
        apps=[
            UNRELATED_APP,
            app(uid(86), "Api edge", ["www.portfoliosight.ai", "*.portfoliosight.ai"]),
        ],
    )
    assert access_mod.main(["--dry-run"]) == 1
    err = capsys.readouterr().err
    assert "www.portfoliosight.ai" in err and "*.portfoliosight.ai" in err
    assert stub.writes() == []


def test_a_failed_read_echoing_an_address_is_redacted_in_a_dry_run(env, mock, capsys):
    stub = account(mock)
    stub.failures[("GET", "apps")] = (500, "boom friend@example.com example.org")
    assert access_mod.main(["--dry-run"]) == 1
    out = capsys.readouterr()
    assert out.err.count("[redacted]") >= 2
    assert_no_secret(out.out + out.err)


def test_an_unexpected_error_prints_its_class_only(env, mock, monkeypatch, capsys):
    stub = account(mock)

    def boom(*_args):
        raise RuntimeError("friend@example.com example.org " + TOKEN)

    monkeypatch.setattr(access_mod, "smoke_token_ids", boom)
    assert access_mod.main(["--apply"]) == 1
    out = capsys.readouterr()
    assert "RuntimeError" in out.err
    assert_no_secret(out.out + out.err)
    assert stub.writes() == []


@pytest.mark.parametrize(
    "key, permission",
    [
        ("identity_providers", "Access: Organizations, Identity Providers, and Groups Read"),
        ("service_tokens", "Access: Service Tokens Read"),
    ],
)
def test_a_403_on_a_read_names_the_permission(env, mock, capsys, key, permission):
    stub = account(mock)
    stub.failures[("GET", key)] = (403, "Authentication error")
    assert access_mod.main(["--apply"]) == 1
    out = capsys.readouterr()
    assert permission in out.err and "403" in out.err
    assert stub.writes() == [] and out.out == ""


def test_the_client_ids_are_redacted_when_a_token_is_not_found(env, mock, capsys):
    stub = Stub(mock, policies=[UNRELATED_POLICY], apps=[UNRELATED_APP], tokens=TOKENS[2:])
    assert access_mod.main(["--apply"]) == 1
    out = capsys.readouterr()
    assert "PS_ACCESS_CLIENT_ID" in out.err
    assert_no_secret(out.out + out.err)
    assert stub.writes() == []


def test_a_failed_read_of_a_recorded_id_stops_the_run_unless_it_is_a_404(
    env, mock, monkeypatch, capsys
):
    stub, ids = applied_account(mock, monkeypatch, capsys)
    before = len(mock.calls)
    stub.failures[("GET", f"policies/{ids[TESTERS]}")] = (500, "boom friend@example.com")
    assert access_mod.main(["--apply"]) == 1
    out = capsys.readouterr()
    assert "500" in out.err and stub.writes(before) == []
    assert_no_secret(out.out + out.err)


def test_a_read_by_id_that_answers_no_body_stops_the_run(env, mock, monkeypatch, capsys):
    stub, _ = applied_account(mock, monkeypatch, capsys)
    before = len(mock.calls)
    stub.quirks.add("null-read")
    assert access_mod.main(["--apply"]) == 1
    assert "without a body" in capsys.readouterr().err and stub.writes(before) == []


def test_a_create_that_answers_without_an_id_stops_before_the_app(env, mock, capsys):
    stub = account(mock)
    stub.quirks.add("no-id")
    assert access_mod.main(["--apply"]) == 1
    assert "without an id" in capsys.readouterr().err
    assert stub.writes() == [("POST", "/policies")]


def test_api_base_argument_wins_over_the_environment(env, mock, monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_API_BASE", "http://wrong.invalid/v4")
    stub = account(mock)
    assert access_mod.main(["--dry-run", "--api-base", BASE]) == 0
    assert stub.writes() == []


def test_the_scripts_spell_no_url():
    for name in ("cloudflare_access.py", "cloudflare_api.py"):
        text = (ROOT / "scripts" / name).read_text()
        assert not re.search(r"https?://", text), name
