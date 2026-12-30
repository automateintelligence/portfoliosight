"""Apply who may log in to PortfolioSight, and at which level (login spec 4.12, access levels spec).

    python scripts/cloudflare_access.py [--dry-run | --apply] [--api-base URL]

One Access application, ``PortfolioSight``, on ``/login``, ``/api`` and ``/admin`` of
``portfoliosight.ai`` only: the landing page, the pricing page and the form are open to everyone,
and the Worker itself guards the rest. ``--whole-site`` puts the login in front of every page
again. Beside it, the two reusable policies it uses: ``Smoke tests`` (Service Auth, the smoke
service token) and ``Testers`` (Allow, the tester domains and the addresses of both level files).
Then two Worker secrets: ``PS_TESTER_EMAILS``, who else may use the site's own sign-in (the testers
and the domains, a domain as ``@example.org``), and ``PS_FULL_EMAILS``, who gets the full level.
Without ``--apply`` nothing is written: the plan is printed, one JSON line per resource. Running it
again changes nothing in Access; Cloudflare does not return a secret's value, so the secrets are
written on every ``--apply``.

The addresses are in two files, one address a line (blank lines and lines that start with ``#`` are
ignored): ``testers.txt`` and ``full.txt``, in ``~/.secrets/portfoliosight-access`` unless
``PS_ACCESS_LISTS_DIR`` names another folder. Both must exist; an address may be in one only.

Ownership is by recorded id, never by name. ``PS_ACCESS_APP_ID``, ``PS_ACCESS_SMOKE_POLICY_ID`` and
``PS_ACCESS_TESTERS_POLICY_ID`` hold the ids of what this script created (empty before the first
``--apply``). A resource is written only when its id is recorded, or when nothing of its name
exists yet. Every refusal happens before the first write, names what it found and instructs
nothing. No domain, address, Client ID or secret is printed.

Settings (environment): ``CLOUDFLARE_API_BASE`` (or ``--api-base``), ``CLOUDFLARE_API_TOKEN``,
``CLOUDFLARE_ACCOUNT_ID``, ``PS_ACCESS_DOMAINS`` (comma-separated; may be empty when a file lists
an address), ``PS_ACCESS_CLIENT_ID``, and optionally ``PS_ACCESS_LISTS_DIR``, the three id lines
above and ``PS_ACCESS_CLIENT_ID_NEXT`` (during a service-token rotation only).
``PS_ACCESS_EMAILS``, the setting before the files, is refused while it is set.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any, NoReturn

sys.path.insert(0, str(Path(__file__).resolve().parent))

import cloudflare_api as api  # noqa: E402

HOSTNAME = "portfoliosight.ai"
# What Cloudflare's login stands in front of. The first is where it sends people after the login.
LOGIN_URIS = (f"{HOSTNAME}/login", f"{HOSTNAME}/api", f"{HOSTNAME}/admin")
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
# The Cloudflare permission the docs list for each read, named when the token gets a 403.
READ_PERMISSIONS = {
    "identity_providers": "Access: Organizations, Identity Providers, and Groups Read",
    "service_tokens": "Access: Service Tokens Read",
    "policies": "Access: Apps and Policies Read",
    "apps": "Access: Apps and Policies Read",
}
# Anything shaped like an address is redacted from every output, whether or not it is in a list:
# names and API text of the account may carry other people's addresses.
ADDRESS_RE = re.compile(r"[^\s@\"'<>,;()\[\]{}]+@[^\s@\"'<>,;()\[\]{}]+")
# Any other domain-shaped text is redacted too; only portfoliosight.ai and names under it stay.
DOMAIN_RE = re.compile(r"(?<![\w@-])(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}(?![\w-])", re.I)
ID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
ACCOUNT_RE = re.compile(r"^[0-9a-f]{32}$", re.I)
TESTERS_FILE = "testers.txt"
FULL_FILE = "full.txt"
TESTER_SECRET = "PS_TESTER_EMAILS"
FULL_SECRET = "PS_FULL_EMAILS"
# One whole address, ASCII only. An allow-list: a comma would split an entry of the secret, and a
# letter outside ASCII may turn into a listed one in lower case. web/worker/admin.ts has the
# same rule.
LISTED_RE = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
WEB = Path(__file__).resolve().parents[1] / "web"
WRANGLER_TIMEOUT_S = 180
# In a dry run the ids of policies that --apply would create are not known yet.
PENDING_ID = "(new)"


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


def parse_domains(raw: str) -> list[str]:
    """The tester domains; a refusal names the entry's position, never its value."""
    domains = _split(raw)
    for position, domain in enumerate(domains, 1):
        if "@" in domain or any(char.isspace() for char in domain):
            raise ValueError(f"PS_ACCESS_DOMAINS entry {position} contains '@' or whitespace")
    return domains


def read_addresses(path: Path) -> dict[str, int]:
    """The addresses of one level file, in lower case, each with the number of its first line.

    A refusal names the file and the line number, never the content.
    """
    try:
        raw = path.read_bytes()
    except OSError as error:
        raise ValueError(f"{path} cannot be read ({type(error).__name__})") from None
    found: dict[str, int] = {}
    for number, line in enumerate(raw.split(b"\n"), 1):
        entry = line.decode("utf-8", "replace").strip()
        if not entry or entry.startswith("#"):
            continue
        if not LISTED_RE.fullmatch(entry):
            raise ValueError(f"{path.name} line {number} is not one email address")
        found.setdefault(entry.lower(), number)
    return found


def read_levels(folder: Path) -> tuple[list[str], list[str]]:
    """The addresses of the tester level and of the full level; one in both files is refused."""
    testers, full = read_addresses(folder / TESTERS_FILE), read_addresses(folder / FULL_FILE)
    for address, number in full.items():
        if address in testers:
            raise ValueError(
                f"{TESTERS_FILE} line {testers[address]} and {FULL_FILE} line {number} are the "
                "same address; it may be in one file only"
            )
    return list(testers), list(full)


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


def build_app(
    otp_id: str, smoke_id: str, testers_id: str, uris: Sequence[str] = LOGIN_URIS
) -> dict[str, Any]:
    return {
        "name": APP_NAME,
        "type": "self_hosted",
        "domain": uris[0],
        "destinations": [{"type": "public", "uri": uri} for uri in uris],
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


def _is_login(app: Mapping[str, Any]) -> bool:
    """Exactly the addresses of the login, or exactly the whole hostname (``--whole-site``)."""
    return sorted(_app_uris(app)) in ([HOSTNAME], sorted(LOGIN_URIS))


def _label(app: Mapping[str, Any]) -> str:
    return f"'{app.get('name')}' (id {app.get('id')})"


def refuse_covering_apps(apps: Sequence[Mapping[str, Any]]) -> None:
    """The one-hostname rule: nothing else may govern portfoliosight.ai (2026-08-05 lockout)."""
    overlapping: list[str] = []
    on_apex: list[Mapping[str, Any]] = []
    for app in apps:
        if _is_login(app):
            on_apex.append(app)
            continue
        for uri in _app_uris(app):
            host, _path = _split_uri(uri)
            if host == HOSTNAME or any(fnmatchcase(member, host) for member in FAMILY):
                overlapping.append(f"{_label(app)} protects '{uri}'")
    if overlapping:
        raise ValueError(
            f"found {_plural(len(overlapping), 'application')} covering {HOSTNAME} beyond the "
            f"login's own addresses: {'; '.join(overlapping)}; nothing done"
        )
    others = [app for app in on_apex if app.get("name") != APP_NAME]
    if len(on_apex) > 1 or others:
        listed = "; ".join(_label(app) for app in on_apex)
        raise ValueError(
            f"found {_plural(len(on_apex), 'application')} on {HOSTNAME} where only the one "
            f"named {APP_NAME} may be: {listed}; nothing done"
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
    if _is_login(resource):
        return
    if len(destinations) != 1:
        raise ValueError(
            f"{where}: has {_plural(len(destinations), 'destination')}, expected one; nothing done"
        )
    raise ValueError(
        f"{where}: protects {', '.join(_app_uris(resource)) or 'nothing'}, expected only "
        f"{HOSTNAME}; nothing done"
    )


# ---------------------------------------------------------------- the policy ownership check


def _linked_ids(app: Mapping[str, Any]) -> set[str]:
    links = app.get("policies") or []
    return {str(link.get("id") if isinstance(link, dict) else link) for link in links}


def refuse_shared_policy(
    name: str,
    policy_id: str,
    policy: Mapping[str, Any],
    app: Mapping[str, Any] | None,
) -> None:
    """A recorded policy may change only if its users are nobody's or only our own application.

    Cloudflare applies an edit of a reusable policy to every application that uses it. So the
    count of users (``app_count``) must be 0, or 1 with our recorded application listing the
    policy. Anything else, an absent count included, refuses: a count alone never proves
    ownership.
    """
    count = policy.get("app_count")
    where = f"{name} ({policy_id})"
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        raise ValueError(
            f"{where}: the policy answered without an application count, so whether another "
            "application uses it is unknown; nothing done"
        )
    if count == 0:
        return
    if count == 1:
        if app is None:
            raise ValueError(
                f"{where}: 1 application uses this policy and the recorded {APP_NAME} "
                "application is not there, so the one user cannot be ours; nothing done"
            )
        if policy_id in _linked_ids(app):
            return
        raise ValueError(
            f"{where}: 1 application uses this policy and the recorded {APP_NAME} application "
            "does not list it, so the one user is not ours; nothing done"
        )
    raise ValueError(
        f"{where}: {count} applications use this policy, so a change would reach applications "
        "that are not ours; nothing done"
    )


# ---------------------------------------------------------------- settings and reads


@dataclass(frozen=True)
class Config:
    account_id: str
    domains: list[str]
    testers: list[str]
    full: list[str]
    client_ids: list[str]
    recorded: dict[str, str]  # resource name -> recorded id (only those that are set)


def _optional(name: str) -> str:
    return os.environ.get(name, "").strip()


def _listed_setting(name: str) -> str:
    value = os.environ.get(name)
    if value is None:
        raise api.SettingsError(f"{name} is not set")
    return value


def read_config() -> Config:
    """The settings from the environment. A refusal names the setting, never its value."""
    account_id = api.setting("CLOUDFLARE_ACCOUNT_ID").strip()
    if not ACCOUNT_RE.fullmatch(account_id):
        raise ValueError("CLOUDFLARE_ACCOUNT_ID is not a 32-character account id")
    if "PS_ACCESS_EMAILS" in os.environ:
        raise ValueError(
            f"PS_ACCESS_EMAILS is still set; the addresses are in {TESTERS_FILE} and {FULL_FILE}, "
            "so remove its line and start a new shell"
        )
    domains = parse_domains(_listed_setting("PS_ACCESS_DOMAINS"))
    folder = _optional("PS_ACCESS_LISTS_DIR")
    testers, full = read_levels(
        Path(folder) if folder else Path.home() / ".secrets" / "portfoliosight-access"
    )
    if not (domains or testers or full):
        raise ValueError(f"PS_ACCESS_DOMAINS, {TESTERS_FILE} and {FULL_FILE} are all empty")
    client_ids = [api.setting("PS_ACCESS_CLIENT_ID").strip()]
    if _optional("PS_ACCESS_CLIENT_ID_NEXT"):
        client_ids.append(_optional("PS_ACCESS_CLIENT_ID_NEXT"))
    recorded: dict[str, str] = {}
    for name, setting in ID_SETTINGS.items():
        value = _optional(setting)
        if value and not ID_RE.fullmatch(value):
            raise ValueError(f"{setting} is not an id (a UUID)")
        if value:
            recorded[name] = value.lower()  # the API answers lower-case ids
    return Config(account_id, domains, testers, full, client_ids, recorded)


def _read_list(client: api.Client, base: str, key: str) -> list[dict[str, Any]]:
    try:
        return client.call_list(f"{base}/{key}")
    except api.CloudflareError as error:
        if error.status != 403:
            raise
        raise api.CloudflareError(
            f"{error}; the token needs '{READ_PERMISSIONS[key]}' for this read; nothing written",
            403,
        ) from None


def _read_recorded(
    client: api.Client, base: str, recorded: Mapping[str, str]
) -> dict[str, dict[str, Any] | None]:
    """Each recorded resource, read by id: None when no id is recorded or the API says 404."""
    found: dict[str, dict[str, Any] | None] = {}
    for name in (SMOKE_NAME, TESTERS_NAME, APP_NAME):
        found[name] = None
        resource_id = recorded.get(name)
        if not resource_id:
            continue
        collection = "apps" if name == APP_NAME else "policies"
        try:
            resource = client.call("GET", f"{base}/{collection}/{resource_id}")
        except api.CloudflareError as error:
            if error.status == 404:
                continue
            raise
        if not isinstance(resource, dict):
            raise ValueError(f"{ID_SETTINGS[name]} {resource_id}: the read answered without a body")
        check_recorded(_kind(name), name, resource_id, resource)
        found[name] = resource
    return found


# ---------------------------------------------------------------- output and writes


def _keep_own_hostname(match: re.Match[str]) -> str:
    host = match.group(0).lower()
    return match.group(0) if host == HOSTNAME or host.endswith(f".{HOSTNAME}") else api.REDACTED


def _scrub(client: api.Client, text: str) -> str:
    """Everything printed passes here: the client's redaction of the token, the Client IDs and
    every listed domain and address, then any other address-shaped or domain-shaped text. Only
    the site's own hostnames stay, because a refusal names the hostname that makes it (spec 4.12).
    """
    text = ADDRESS_RE.sub(api.REDACTED, client.redact(text))
    return DOMAIN_RE.sub(_keep_own_hostname, text)


def _line(
    step: Step, applied: bool, resource_id: str | None, resource: Mapping[str, Any] | None
) -> dict[str, Any]:
    line: dict[str, Any] = {
        "resource": _kind(step.name),
        "op": step.op,
        "applied": applied,
        "name": step.name,
        "id": resource_id,
    }
    if step.name == APP_NAME:
        aud = (resource or {}).get("aud")
        line.update(
            session_duration=step.body["session_duration"],
            otp_id=step.body["allowed_idps"][0],
            aud_start=aud[:4] if isinstance(aud, str) else None,
        )
    else:
        line.update(
            decision=step.body["decision"],
            rules=dict(Counter(key for rule in step.body["include"] for key in rule)),
        )
    return line


def _execute(
    client: api.Client,
    base: str,
    step: Step,
    apply: bool,
    current: Mapping[str, Any] | None,
) -> str | None:
    """Run one step (a write only under ``apply``), print its line, return the resource's id."""
    path = f"{base}/{'apps' if step.name == APP_NAME else 'policies'}"
    resource: Mapping[str, Any] | None = current
    resource_id = step.resource_id
    if apply and step.op == "create":
        resource = client.call("POST", path, body=step.body)
    elif apply and step.op == "update":
        resource = client.call("PUT", f"{path}/{step.resource_id}", body=step.body)
    if step.op == "create" and apply:
        if not isinstance(resource, dict) or not resource.get("id"):
            raise ValueError(f"the create of '{step.name}' answered without an id")
        resource_id = str(resource["id"])
    applied = apply and step.op != "unchanged"
    print(_scrub(client, json.dumps(_line(step, applied, resource_id, resource))), flush=True)
    return resource_id


class SecretError(RuntimeError):
    """The Worker secret was not written, after the Access resources were."""


def write_list_secret(name: str, entries: Sequence[str], api_base: str) -> None:
    """Set one of the Worker's two list secrets, with the value on wrangler's stdin only.

    ``api_base`` is the API the Access resources were written to. wrangler reads it from its own
    setting and would use the real account without it.

    An empty list is written as a single comma, which names nobody. What wrangler prints is
    dropped, because it could repeat the value; its exit code is reported.
    """
    try:
        code = subprocess.run(
            ["npx", "wrangler", "secret", "put", name],
            input=",".join(entries) or ",",
            text=True,
            capture_output=True,
            cwd=WEB,
            env={**os.environ, "CLOUDFLARE_API_BASE_URL": api_base},
            timeout=WRANGLER_TIMEOUT_S,
            check=False,
        ).returncode
        reason = f"wrangler ended with code {code}" if code else ""
    except (OSError, subprocess.TimeoutExpired) as error:
        reason = f"wrangler did not run to its end ({type(error).__name__})"
    if reason:
        raise SecretError(
            f"the login list was applied and the full list was not: {reason}; {name} may "
            "still hold the earlier list; running this again is safe"
        )


def run(client: api.Client, config: Config, apply: bool, whole_site: bool = False) -> None:
    base = f"/accounts/{config.account_id}/access"
    providers = _read_list(client, base, "identity_providers")
    tokens = _read_list(client, base, "service_tokens")
    policies = _read_list(client, base, "policies")
    apps = _read_list(client, base, "apps")

    otp_id = otp_provider_id(providers)
    token_ids = smoke_token_ids(tokens, config.client_ids)
    refuse_covering_apps(apps)
    refuse_unrecorded_names(policies, apps, config.recorded)
    current = _read_recorded(client, base, config.recorded)
    for name in (SMOKE_NAME, TESTERS_NAME):
        policy = current[name]
        if policy is not None:
            refuse_shared_policy(name, config.recorded[name], policy, current[APP_NAME])

    desired = [
        build_smoke_policy(token_ids),
        build_testers_policy(config.domains, [*config.testers, *config.full]),
    ]
    existing = [resource for name in (SMOKE_NAME, TESTERS_NAME) if (resource := current[name])]
    ids: dict[str, str | None] = {}
    for step in plan(existing, desired, config.recorded):
        ids[step.name] = _execute(client, base, step, apply, current[step.name])

    app_body = build_app(
        otp_id,
        ids[SMOKE_NAME] or PENDING_ID,
        ids[TESTERS_NAME] or PENDING_ID,
        (HOSTNAME,) if whole_site else LOGIN_URIS,
    )
    recorded_app = current[APP_NAME]
    existing_app = [recorded_app] if recorded_app is not None else []
    (app_step,) = plan(existing_app, [app_body], config.recorded)
    _execute(client, base, app_step, apply, current[APP_NAME])
    # the full list last: a failure before it leaves everyone's level as it was
    testers = [*config.testers, *(f"@{domain}" for domain in config.domains)]
    for name, entries in ((TESTER_SECRET, testers), (FULL_SECRET, config.full)):
        if apply:
            write_list_secret(name, entries, client.base)
        line = {
            "resource": "worker secret",
            "op": "write",
            "applied": apply,
            "name": name,
            "addresses": len(entries),
        }
        print(_scrub(client, json.dumps(line)), flush=True)


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        # argparse would echo the argument it could not parse, which may be a value that must
        # not be printed.
        self.print_usage(sys.stderr)
        print("invalid arguments; nothing done", file=sys.stderr)
        raise SystemExit(api.EXIT_USAGE)


def main(argv: list[str] | None = None) -> int:
    parser = _Parser(description=(__doc__ or "").splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="print the plan only (the default)")
    mode.add_argument(
        "--apply", action="store_true", help="write the policies, the app and the secret"
    )
    parser.add_argument(
        "--whole-site",
        action="store_true",
        help="put the login in front of every page, the landing and pricing pages too",
    )
    parser.add_argument("--api-base", help="Cloudflare API base URL (else CLOUDFLARE_API_BASE)")
    args = parser.parse_args(argv)

    try:
        config = read_config()
        client = api.client_from_settings(
            args.api_base,
            secrets=(*config.domains, *config.testers, *config.full, *config.client_ids),
        )
    except (api.SettingsError, ValueError) as error:
        print(f"{error}; nothing done", file=sys.stderr)
        return api.EXIT_SETTINGS

    try:
        run(client, config, args.apply, args.whole_site)
    except (api.CloudflareError, SecretError, ValueError) as error:
        print(_scrub(client, str(error)), file=sys.stderr)
        return api.EXIT_API
    except Exception as error:  # noqa: BLE001 - nothing of an unforeseen error may reach the output
        print(f"unexpected {type(error).__name__}; stopped", file=sys.stderr)
        return api.EXIT_API
    return 0


if __name__ == "__main__":
    sys.exit(main())
