"""scripts/cloudflare_access.py against a local stub of the Cloudflare Access API (spec 4.12).

No network: the HTTP layer is mocked with ``responses``. Every value below is made up.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HOSTNAME = "portfoliosight.ai"
CLIENT_ID = "cid-current-0001.access"
NEXT_CLIENT_ID = "cid-next-0002.access"
OTP_ID = "0b0b0b0b-0000-4000-8000-000000000001"
CREATED = "2026-12-01T10:00:00.123Z"
INSTRUCTION_WORDS = ("delete", "detach", "rename", "edit")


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


def test_app_body_is_exactly_the_spec_app():
    assert access_mod.build_app(OTP_ID, uid(1), uid(2)) == {
        "name": "PortfolioSight",
        "type": "self_hosted",
        "domain": HOSTNAME,
        "destinations": [{"type": "public", "uri": HOSTNAME}],
        "session_duration": "720h",
        "allowed_idps": [OTP_ID],
        "auto_redirect_to_identity": True,
        "app_launcher_visible": False,
        "policies": [{"id": uid(1), "precedence": 1}, {"id": uid(2), "precedence": 2}],
    }


def test_valid_lists_are_split_trimmed_and_deduplicated():
    assert access_mod.parse_lists(" example.org, example.net ,example.org,", "") == (
        ["example.org", "example.net"],
        [],
    )
    assert access_mod.parse_lists("", "a@example.com,b@example.com") == (
        [],
        ["a@example.com", "b@example.com"],
    )


@pytest.mark.parametrize(
    "domains, emails, leaked",
    [
        pytest.param("exa@mple.org", "", "exa@mple.org", id="domain-with-at"),
        pytest.param("exa mple.org", "", "exa mple.org", id="domain-with-space"),
        pytest.param("exa\tmple.org", "", "exa\tmple.org", id="domain-with-tab"),
        pytest.param("", "plainaddress", "plainaddress", id="address-without-at"),
        pytest.param("", "two@at@example.com", "two@at@example.com", id="address-with-two-ats"),
        pytest.param("", "@example.com", "@example.com", id="address-without-local-part"),
        pytest.param("", "user@", "user@", id="address-without-domain"),
        pytest.param("", "us er@example.com", "us er@example.com", id="address-with-space"),
        pytest.param("", "", None, id="both-empty"),
        pytest.param(" , ", " ,, ", None, id="both-blank"),
    ],
)
def test_bad_list_values_are_refused(domains, emails, leaked):
    with pytest.raises(ValueError) as caught:
        access_mod.parse_lists(domains, emails)
    if leaked is not None:
        assert leaked not in str(caught.value)


def test_a_bad_entry_does_not_leak_its_good_neighbours():
    with pytest.raises(ValueError) as caught:
        access_mod.parse_lists("example.org,bad@domain", "friend@example.com")
    for value in ("example.org", "bad@domain", "friend@example.com"):
        assert value not in str(caught.value)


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
