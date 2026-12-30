"""Open or close the public pricing page at Cloudflare's login (pricing page spec 4).

    python scripts/cloudflare_public_page.py [--dry-run | --apply | --close] [--api-base URL]

``--apply`` makes one reusable policy, ``PortfolioSight public pages`` (bypass, everyone), and one
application, ``PortfolioSight public``, on exactly two paths: the pricing page and its form. The
login keeps every other path. ``--close`` deletes that application, so the login covers the two
paths again; the policy stays and does nothing. Without either, nothing is written.

It never changes a resource: what exists must be exactly what it would make, else it refuses.
Ownership is by recorded id, as in cloudflare_access.py: ``PS_ACCESS_PUBLIC_APP_ID`` and
``PS_ACCESS_PUBLIC_POLICY_ID`` hold the ids that ``--apply`` printed. The login's own application
must be there (``PS_ACCESS_APP_ID``). Every refusal happens before the first write.

Settings (environment): ``CLOUDFLARE_API_BASE`` (or ``--api-base``), ``CLOUDFLARE_API_TOKEN``,
``CLOUDFLARE_ACCOUNT_ID`` and the three ids.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import cloudflare_access as access  # noqa: E402
import cloudflare_api as api  # noqa: E402

POLICY_NAME = "PortfolioSight public pages"
POLICY_SETTING = "PS_ACCESS_PUBLIC_POLICY_ID"


def build_policy() -> dict[str, Any]:
    return {
        "name": POLICY_NAME,
        "decision": "bypass",
        "include": [{"everyone": {}}],
        "require": [],
        "exclude": [],
    }


def build_app(policy_id: str) -> dict[str, Any]:
    return {
        "name": access.PUBLIC_APP_NAME,
        "type": "self_hosted",
        "domain": access.PUBLIC_URIS[0],
        "destinations": [{"type": "public", "uri": uri} for uri in access.PUBLIC_URIS],
        "app_launcher_visible": False,
        "policies": [{"id": policy_id, "precedence": 1}],
    }


def _ours(
    resources: Sequence[Mapping[str, Any]], name: str, setting: str, recorded_id: str
) -> Mapping[str, Any] | None:
    """The recorded resource, or None when there is none; a stray of our name is refused."""
    strays = [r for r in resources if r.get("name") == name and str(r.get("id")) != recorded_id]
    if strays:
        raise ValueError(
            f"'{name}' exists (id {strays[0].get('id')}) and is not the one {setting} records; "
            "nothing done"
        )
    return next((r for r in resources if recorded_id and str(r.get("id")) == recorded_id), None)


def _refuse_changed(name: str, existing: Mapping[str, Any], desired: Mapping[str, Any]) -> None:
    if not access._same(existing, desired):
        raise ValueError(f"'{name}' is not as this script makes it; nothing done")


def _report(client: api.Client, op: str, applied: bool, name: str, resource_id: str | None) -> None:
    line = {"op": op, "applied": applied, "name": name, "id": resource_id}
    print(access._scrub(client, json.dumps(line)), flush=True)


def _create(client: api.Client, path: str, body: Mapping[str, Any]) -> str:
    made = client.call("POST", path, body=body)
    if not isinstance(made, dict) or not made.get("id"):
        raise ValueError(f"the create of '{body['name']}' answered without an id")
    return str(made["id"])


def run(client: api.Client, account_id: str, ids: Mapping[str, str], mode: str) -> None:
    base = f"/accounts/{account_id}/access"
    apps = client.call_list(f"{base}/apps")
    app = _ours(
        apps, access.PUBLIC_APP_NAME, access.PUBLIC_APP_SETTING, ids[access.PUBLIC_APP_SETTING]
    )
    if mode == "close":
        if app is None:
            print("the public pricing page is not open; nothing done")
            return
        if not access.is_public_page(app, ids[access.PUBLIC_APP_SETTING]):
            raise ValueError(f"'{access.PUBLIC_APP_NAME}' has other paths than ours; nothing done")
        client.call("DELETE", f"{base}/apps/{app['id']}")
        _report(client, "delete", True, access.PUBLIC_APP_NAME, str(app["id"]))
        print(f"now empty {access.PUBLIC_APP_SETTING} in the settings file; keep {POLICY_SETTING}")
        return

    login = next((a for a in apps if str(a.get("id")) == ids["PS_ACCESS_APP_ID"]), None)
    if login is None or access._app_uris(login) != [access.HOSTNAME]:
        raise ValueError(
            f"the login of {access.HOSTNAME} (PS_ACCESS_APP_ID) is not there; nothing done"
        )
    access.refuse_covering_apps(apps, ids[access.PUBLIC_APP_SETTING])
    policy = _ours(
        client.call_list(f"{base}/policies"), POLICY_NAME, POLICY_SETTING, ids[POLICY_SETTING]
    )
    if policy is not None:
        _refuse_changed(POLICY_NAME, policy, build_policy())
        if str(policy["id"]) in access._linked_ids(login):
            raise ValueError(
                f"the login uses '{POLICY_NAME}', so the whole site is open; nothing done"
            )
    if app is not None:
        _refuse_changed(access.PUBLIC_APP_NAME, app, build_app(ids[POLICY_SETTING]))

    apply = mode == "apply"
    policy_id = str(policy["id"]) if policy is not None else None
    if policy_id is None and apply:
        policy_id = _create(client, f"{base}/policies", build_policy())
    _report(
        client,
        "create" if policy is None else "unchanged",
        apply and policy is None,
        POLICY_NAME,
        policy_id,
    )
    app_id = str(app["id"]) if app is not None else None
    if app_id is None and apply:
        app_id = _create(client, f"{base}/apps", build_app(str(policy_id)))
    _report(
        client,
        "create" if app is None else "unchanged",
        apply and app is None,
        access.PUBLIC_APP_NAME,
        app_id,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--dry-run",
        dest="mode",
        action="store_const",
        const="dry-run",
        help="print the plan only (the default)",
    )
    group.add_argument(
        "--apply",
        dest="mode",
        action="store_const",
        const="apply",
        help="open the two paths to everyone",
    )
    group.add_argument(
        "--close",
        dest="mode",
        action="store_const",
        const="close",
        help="put the two paths behind the login again",
    )
    parser.add_argument("--api-base", help="Cloudflare API base URL (else CLOUDFLARE_API_BASE)")
    args = parser.parse_args(argv)
    try:
        account_id = api.setting("CLOUDFLARE_ACCOUNT_ID").strip()
        if not access.ACCOUNT_RE.fullmatch(account_id):
            raise ValueError("CLOUDFLARE_ACCOUNT_ID is not a 32-character account id")
        settings = ("PS_ACCESS_APP_ID", access.PUBLIC_APP_SETTING, POLICY_SETTING)
        ids = {name: access.recorded_id(name) for name in settings}
        client = api.client_from_settings(args.api_base)
    except (api.SettingsError, ValueError) as error:
        print(f"{error}; nothing done", file=sys.stderr)
        return api.EXIT_SETTINGS
    try:
        run(client, account_id, ids, args.mode or "dry-run")
    except (api.CloudflareError, ValueError) as error:
        print(access._scrub(client, str(error)), file=sys.stderr)
        return api.EXIT_API
    return 0


if __name__ == "__main__":
    sys.exit(main())
