"""How the live checks sign in: the site's key and the live checks' test login.

Since the tester login (2026-12-27) the key alone gets no data, and since 2026-12-30 `/` is the public
landing page for a visitor without a login. The checks that import this file name it in their
manifest command, so the gate locks it with them.
"""

from __future__ import annotations

import os

import pytest

# header -> the environment variable that holds its value (the caller loads the settings file)
LOGIN = {
    "x-ps-gate": "PS_GATE_SECRET",
    "CF-Access-Client-Id": "PS_ACCESS_CLIENT_ID",
    "CF-Access-Client-Secret": "PS_ACCESS_CLIENT_SECRET",
}


def headers() -> dict[str, str]:
    """The login's headers, for requests to the site itself; a missing setting is a failure."""
    found = {header: os.environ.get(name, "").strip() for header, name in LOGIN.items()}
    missing = [LOGIN[header] for header, value in found.items() if not value]
    if missing:
        pytest.fail(f"{', '.join(missing)} not set (the caller loads the settings)", pytrace=False)
    assert not any("\n" in value for value in found.values()), "a setting has more than one line"
    return found


# Goes into an embedded Playwright spec after its imports (`expect` and `test`). The app's pages want the
# cookie that `/login` gives. The browser holds neither the headers nor that cookie: the route adds them
# to each request to the site's own origin, and no answer can set a cookie in the browser. So no other
# address, port, redirect or socket can get them.
# No request is made in a way that puts them into an error text.
BROWSER_TS = r"""
import type { APIRequestContext } from "@playwright/test";

const SITE_ORIGIN = new URL(process.env.PS_GATE_BASE_URL!).origin;
const LOGIN: Record<string, string> = {
  "x-ps-gate": process.env.PS_GATE_SECRET ?? "",
  "CF-Access-Client-Id": process.env.PS_ACCESS_CLIENT_ID ?? "",
  "CF-Access-Client-Secret": process.env.PS_ACCESS_CLIENT_SECRET ?? "",
};

// A request of the test itself to the site, signed in.
function askSite(path: string, init: { method?: string; headers?: Record<string, string>; body?: string } = {}): Promise<Response> {
  if (!path.startsWith("/")) throw new Error("askSite takes a path of the site");
  return fetch(SITE_ORIGIN + path, { ...init, headers: { ...init.headers, ...LOGIN }, redirect: "manual" });
}

let outside: APIRequestContext; // has its own cookie store, apart from the browser's

test.beforeEach(async ({ context, playwright }) => {
  for (const [name, value] of Object.entries(LOGIN)) expect(value !== "", `the setting for ${name}`).toBe(true);
  const answer = await askSite("/login");
  const cookie = /(?:^|, |; )ps_login=([^;,]+)/.exec(answer.headers.get("set-cookie") ?? "")?.[1];
  expect(cookie !== undefined, `the test login is accepted (/login answered ${answer.status})`).toBe(true);
  outside = await playwright.request.newContext();
  // a returning visitor: the welcome of a first visit would cover the page
  await context.addInitScript((site) => {
    if (location.origin === site) localStorage.setItem("ps.intro", "done");
  }, SITE_ORIGIN);
  await context.route(
    (url) => url.origin === SITE_ORIGIN,
    async (route) => {
      const own = await route.request().allHeaders();
      const cookies = [own.cookie, `ps_login=${cookie}`].filter(Boolean).join("; ");
      try {
        const answer = await outside.fetch(route.request(), { headers: { ...own, ...LOGIN, cookie: cookies }, maxRedirects: 0 });
        const headers = answer.headers();
        delete headers["set-cookie"];
        await route.fulfill({ status: answer.status(), headers, body: await answer.body() });
      } catch {
        await route.abort().catch(() => undefined);
      }
    },
  );
});
test.afterEach(async ({ context }) => {
  await context.unrouteAll({ behavior: "ignoreErrors" });
  await outside?.dispose();
});
"""
