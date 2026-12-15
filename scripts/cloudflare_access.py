"""Create or update PortfolioSight's Access application and its two policies (spec 4.12).

    python scripts/cloudflare_access.py [--dry-run | --apply] [--api-base URL]

One Access application, ``PortfolioSight``, on the hostname ``portfoliosight.ai`` only, and the two
reusable policies it uses: ``Smoke tests`` (Service Auth, the smoke service token) and ``Testers``
(Allow, the tester domains and addresses). Without ``--apply`` nothing is written: the plan is
printed, one JSON line per resource. Running it again changes nothing.

Ownership is by recorded id, never by name. ``PS_ACCESS_APP_ID``, ``PS_ACCESS_SMOKE_POLICY_ID`` and
``PS_ACCESS_TESTERS_POLICY_ID`` hold the ids of what this script created (empty before the first
``--apply``). A resource is written only when its id is recorded, or when nothing of its name
exists yet. Every refusal happens before the first write, names what it found and instructs
nothing. No domain, address, Client ID or secret is printed.

Settings (environment): ``CLOUDFLARE_API_BASE`` (or ``--api-base``), ``CLOUDFLARE_API_TOKEN``,
``CLOUDFLARE_ACCOUNT_ID``, ``PS_ACCESS_DOMAINS`` and ``PS_ACCESS_EMAILS`` (comma-separated; one
may be empty, not both), ``PS_ACCESS_CLIENT_ID``, and optionally the three id lines above and
``PS_ACCESS_CLIENT_ID_NEXT`` (during a service-token rotation only).
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase
from typing import Any

HOSTNAME = "portfoliosight.ai"
SESSION = "720h"
APP_NAME = "PortfolioSight"
SMOKE_NAME = "Smoke tests"
TESTERS_NAME = "Testers"
ID_SETTINGS = {
    APP_NAME: "PS_ACCESS_APP_ID",
    SMOKE_NAME: "PS_ACCESS_SMOKE_POLICY_ID",
    TESTERS_NAME: "PS_ACCESS_TESTERS_POLICY_ID",
}
# Every hostname of the one-hostname rule: the apex, and the two names that must never carry an app.
FAMILY = (HOSTNAME, f"www.{HOSTNAME}", f"api.{HOSTNAME}")


@dataclass(frozen=True)
class Step:
    op: str  # "create" | "update" | "unchanged"
    name: str
    body: dict[str, Any]
    resource_id: str | None


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


# ---------------------------------------------------------------- the lists and the builders


def _split(raw: str) -> list[str]:
    entries: list[str] = []
    for entry in raw.split(","):
        entry = entry.strip()
        if entry and entry not in entries:
            entries.append(entry)
    return entries


def parse_lists(domains: str, emails: str) -> tuple[list[str], list[str]]:
    """The tester domains and addresses; a refusal names the entry's position, never its value."""
    domain_list, address_list = _split(domains), _split(emails)
    for position, domain in enumerate(domain_list, 1):
        if "@" in domain or any(char.isspace() for char in domain):
            raise ValueError(f"PS_ACCESS_DOMAINS entry {position} contains '@' or whitespace")
    for position, address in enumerate(address_list, 1):
        local, at, host = address.partition("@")
        if not (at and local and host) or "@" in host or any(c.isspace() for c in address):
            raise ValueError(
                f"PS_ACCESS_EMAILS entry {position} is not one local part, one '@' and one domain"
            )
    if not domain_list and not address_list:
        raise ValueError("PS_ACCESS_DOMAINS and PS_ACCESS_EMAILS are both empty")
    return domain_list, address_list


def build_testers_policy(domains: Sequence[str], addresses: Sequence[str]) -> dict[str, Any]:
    return {
        "name": TESTERS_NAME,
        "decision": "allow",
        "include": [{"email_domain": {"domain": domain}} for domain in domains]
        + [{"email": {"email": address}} for address in addresses],
        "require": [],
        "exclude": [],
    }


def smoke_token_ids(tokens: Sequence[Mapping[str, Any]], client_ids: Sequence[str]) -> list[str]:
    """The id of the one enabled token behind each Client ID. Names play no part."""
    if len(set(client_ids)) != len(client_ids):
        raise ValueError("PS_ACCESS_CLIENT_ID_NEXT is the same as PS_ACCESS_CLIENT_ID")
    ids: list[str] = []
    for position, client_id in enumerate(client_ids):
        label = "PS_ACCESS_CLIENT_ID" if position == 0 else "PS_ACCESS_CLIENT_ID_NEXT"
        matches = [token for token in tokens if token.get("client_id") == client_id]
        if len(matches) != 1:
            raise ValueError(
                f"{_plural(len(matches), 'service token')} carry {label}; exactly one is needed"
            )
        token = matches[0]
        if token.get("enabled") is False:
            raise ValueError(f"the service token behind {label} is disabled")
        if not token.get("id"):
            raise ValueError(f"the service token behind {label} answered without an id")
        ids.append(str(token["id"]))
    return ids


def build_smoke_policy(token_ids: Sequence[str]) -> dict[str, Any]:
    return {
        "name": SMOKE_NAME,
        "decision": "non_identity",
        "include": [{"service_token": {"token_id": token_id}} for token_id in token_ids],
        "require": [],
        "exclude": [],
    }


def build_app(otp_id: str, smoke_id: str, testers_id: str) -> dict[str, Any]:
    return {
        "name": APP_NAME,
        "type": "self_hosted",
        "domain": HOSTNAME,
        "destinations": [{"type": "public", "uri": HOSTNAME}],
        "session_duration": SESSION,
        "allowed_idps": [otp_id],
        "auto_redirect_to_identity": True,
        "app_launcher_visible": False,
        "policies": [{"id": smoke_id, "precedence": 1}, {"id": testers_id, "precedence": 2}],
    }


def otp_provider_id(providers: Sequence[Mapping[str, Any]]) -> str:
    found = [provider for provider in providers if provider.get("type") == "onetimepin"]
    if len(found) != 1 or not found[0].get("id"):
        raise ValueError(
            f"expected exactly one identity provider of type onetimepin, found {len(found)}"
        )
    return str(found[0]["id"])


# ---------------------------------------------------------------- comparing and planning


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True)


def _matches(existing: Any, desired: Any) -> bool:
    """True when every desired field has that value; fields the server adds are ignored."""
    if isinstance(desired, dict):
        return isinstance(existing, dict) and all(
            _matches(existing.get(key), value) for key, value in desired.items()
        )
    if isinstance(desired, list):
        existing = [] if existing is None else existing  # an empty list may come back as null
        return (
            isinstance(existing, list)
            and len(existing) == len(desired)
            and all(_matches(have, want) for have, want in zip(existing, desired, strict=True))
        )
    return existing == desired


def _normalized(resource: Mapping[str, Any]) -> dict[str, Any]:
    """Rule lists are an OR, so their order is not compared; app policies go by precedence."""
    out = dict(resource)
    for key in ("include", "require", "exclude"):
        if isinstance(out.get(key), list):
            out[key] = sorted(out[key], key=_canonical)
    if isinstance(out.get("policies"), list):
        out["policies"] = sorted(
            out["policies"],
            key=lambda link: (
                not isinstance(link, dict) or link.get("precedence") is None,
                link.get("precedence") if isinstance(link, dict) else 0,
            ),
        )
    return out


def _same(existing: Mapping[str, Any], desired: Mapping[str, Any]) -> bool:
    if any(
        isinstance(destination, dict) and destination.get("overrides")
        for destination in existing.get("destinations") or []
    ):
        return False  # a path made public by hand
    return _matches(_normalized(existing), _normalized(desired))


def _kind(name: str) -> str:
    return "application" if name == APP_NAME else "policy"


def _refuse_strays(resources: Sequence[Mapping[str, Any]], name: str, recorded_id: str) -> None:
    """Nothing is adopted by name: a resource of our name whose id is not the recorded one."""
    strays = [r for r in resources if r.get("name") == name and str(r.get("id")) != recorded_id]
    if not strays:
        return
    listed = "; ".join(
        f"id {stray.get('id')}, created_at {stray.get('created_at') or 'unknown'}"
        for stray in strays
    )
    kind = _kind(name)
    if recorded_id:
        raise ValueError(
            f"{_plural(len(strays), 'other ' + kind)} named '{name}' exist beside the recorded "
            f"one ({listed}); they are not ours; nothing done"
        )
    raise ValueError(
        f"a {kind} named '{name}' exists ({listed}) and {ID_SETTINGS[name]} has no recorded id; "
        "nothing is adopted by name; nothing done"
    )


def refuse_unrecorded_names(
    policies: Sequence[Mapping[str, Any]],
    apps: Sequence[Mapping[str, Any]],
    recorded_ids: Mapping[str, str],
) -> None:
    for name in (SMOKE_NAME, TESTERS_NAME):
        _refuse_strays(policies, name, recorded_ids.get(name, ""))
    _refuse_strays(apps, APP_NAME, recorded_ids.get(APP_NAME, ""))


def plan(
    existing: Sequence[Mapping[str, Any]],
    desired: Sequence[Mapping[str, Any]],
    recorded_ids: Mapping[str, str],
) -> list[Step]:
    """One step per desired resource, matched to ``existing`` by recorded id only.

    No id recorded, or the recorded id is not in ``existing`` (gone): create. Resources of
    ``existing`` that are not recorded are never steps.
    """
    steps = []
    for body in desired:
        name = str(body["name"])
        recorded_id = recorded_ids.get(name, "")
        _refuse_strays(existing, name, recorded_id)
        current = next(
            (r for r in existing if recorded_id and str(r.get("id")) == recorded_id), None
        )
        if current is None:
            steps.append(Step("create", name, dict(body), None))
        elif _same(current, body):
            steps.append(Step("unchanged", name, dict(body), recorded_id))
        else:
            steps.append(Step("update", name, dict(body), recorded_id))
    return steps


# ---------------------------------------------------------------- the refusals about hostnames


def _split_uri(uri: str) -> tuple[str, str]:
    text = uri.strip().lower().split("://", 1)[-1]
    host, slash, path = text.partition("/")
    return host, slash + path


def _app_uris(app: Mapping[str, Any]) -> list[str]:
    """Every public hostname or URI an app protects, lower-cased, once each."""
    found = [
        destination["uri"]
        for destination in app.get("destinations") or []
        if isinstance(destination, dict)
        and destination.get("type", "public") == "public"
        and isinstance(destination.get("uri"), str)
    ]
    found += [d for d in app.get("self_hosted_domains") or [] if isinstance(d, str)]
    if isinstance(app.get("domain"), str):
        found.append(app["domain"])
    uris: list[str] = []
    for uri in found:
        host, path = _split_uri(uri)
        if host and host + path not in uris:
            uris.append(host + path)
    return uris


def _label(app: Mapping[str, Any]) -> str:
    return f"'{app.get('name')}' (id {app.get('id')})"


def refuse_covering_apps(apps: Sequence[Mapping[str, Any]]) -> None:
    """The one-hostname rule: nothing else may govern portfoliosight.ai (2026-08-05 lockout)."""
    overlapping: list[str] = []
    on_apex: list[Mapping[str, Any]] = []
    for app in apps:
        for uri in _app_uris(app):
            host, path = _split_uri(uri)
            if host == HOSTNAME and not path:
                on_apex.append(app)
            elif host == HOSTNAME or any(fnmatchcase(member, host) for member in FAMILY):
                overlapping.append(f"{_label(app)} protects '{uri}'")
    if overlapping:
        raise ValueError(
            f"{_plural(len(overlapping), 'application')} cover {HOSTNAME} beyond its exact "
            f"hostname: {'; '.join(overlapping)}; nothing done"
        )
    others = [app for app in on_apex if app.get("name") != APP_NAME]
    if len(on_apex) > 1 or others:
        listed = "; ".join(_label(app) for app in on_apex)
        raise ValueError(
            f"{_plural(len(on_apex), 'application')} protect {HOSTNAME} where at most the one "
            f"named {APP_NAME} may: {listed}; nothing done"
        )


def check_recorded(kind: str, name: str, resource_id: str, resource: Mapping[str, Any]) -> None:
    """A recorded id must still point at a resource that carries our name (and our hostname)."""
    where = f"{ID_SETTINGS[name]} {resource_id}"
    if resource.get("name") != name:
        raise ValueError(
            f"{where}: expected a {kind} named '{name}', found one named "
            f"'{resource.get('name')}'; nothing done"
        )
    if kind != "application":
        return
    if resource.get("type") != "self_hosted":
        raise ValueError(
            f"{where}: expected a self_hosted application, found type "
            f"'{resource.get('type')}'; nothing done"
        )
    destinations = resource.get("destinations") or []
    private = [d for d in destinations if not isinstance(d, dict) or d.get("type") != "public"]
    if private:
        raise ValueError(f"{where}: has a destination that is not a public hostname; nothing done")
    if len(destinations) != 1:
        raise ValueError(
            f"{where}: has {_plural(len(destinations), 'destination')}, expected one; nothing done"
        )
    if _app_uris(resource) != [HOSTNAME]:
        raise ValueError(
            f"{where}: protects {', '.join(_app_uris(resource)) or 'nothing'}, expected only "
            f"{HOSTNAME}; nothing done"
        )
