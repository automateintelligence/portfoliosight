// The gate header and the Access service token's headers stay on the site's own origin.
//
// e2e/helpers.ts puts x-ps-gate, CF-Access-Client-Id and CF-Access-Client-Secret on requests to the
// site's own hosts and nowhere else: in the browser through gateContext, and in the calls a test
// makes itself through Site.get and Site.post. The unit tests of authHeaders (web/tests/smoke-lib.test.ts)
// cover the builder only. These tests cover where the headers go: two loopback servers stand in for
// the site and for a foreign origin (another port, so another origin), and every assertion reads the
// headers a server actually received. The credentials are fakes; nothing leaves the machine.
import { expect, request as playwrightRequest, test, type APIRequestContext } from "@playwright/test";
import http, { type IncomingHttpHeaders } from "node:http";
import type { AddressInfo } from "node:net";
import { gateContext, makeSite, type Site } from "../helpers";

const FAKE = {
  PS_GATE_SECRET: "fake-gate-value-7c1f0a52",
  PS_ACCESS_CLIENT_ID: "fake-access-id-3e9d41b8.access",
  PS_ACCESS_CLIENT_SECRET: "fake-access-secret-b05a7716d2c4",
};
// The header names the site and Cloudflare Access read (spec 4.7); Node lower-cases them on receipt.
const CREDENTIAL_HEADERS = ["x-ps-gate", "cf-access-client-id", "cf-access-client-secret"];
const CARRIED = { "x-ps-gate": FAKE.PS_GATE_SECRET, "cf-access-client-id": FAKE.PS_ACCESS_CLIENT_ID, "cf-access-client-secret": FAKE.PS_ACCESS_CLIENT_SECRET };

type Seen = { method: string; path: string; headers: IncomingHttpHeaders };
type Stub = { origin: string; seen: Seen[]; close(): Promise<void> };

/** A loopback HTTP server on a free port that records every request it receives and answers 200; with a redirect target, /leave answers 307 to it. */
async function startStub(redirectTo?: () => string): Promise<Stub> {
  const seen: Seen[] = [];
  const server = http.createServer((req, res) => {
    seen.push({ method: req.method ?? "", path: req.url ?? "", headers: req.headers });
    req.resume();
    req.on("end", () => {
      if (redirectTo && req.url === "/leave") {
        res.writeHead(307, { location: redirectTo() });
        res.end();
        return;
      }
      // Plain text: a cross-origin no-cors fetch of HTML is blocked in the page (ORB), though the request is sent.
      res.writeHead(200, { "content-type": "text/plain" });
      res.end("ok");
    });
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const origin = "http://127.0.0.1:" + (server.address() as AddressInfo).port;
  return {
    origin,
    seen,
    close: () =>
      new Promise<void>((resolve) => {
        server.closeAllConnections();
        server.close(() => resolve());
      }),
  };
}

/** Where a server received a credential header, or any header holding a fake value, as "METHOD /path: name". */
function leaks(seen: Seen[]): string[] {
  const values = Object.values(FAKE);
  return seen.flatMap((request) =>
    Object.entries(request.headers)
      .filter(([name, value]) => CREDENTIAL_HEADERS.includes(name) || values.some((fake) => [value].flat().join(",").includes(fake)))
      .map(([name]) => request.method + " " + request.path + ": " + name),
  );
}

/** The credential headers one request carried (undefined for each that is absent). */
const credentialsOf = (request: Seen | undefined) => Object.fromEntries(CREDENTIAL_HEADERS.map((name) => [name, request?.headers[name]]));
const find = (stub: Stub, method: string, path: string) => stub.seen.find((request) => request.method === method && request.path === path);

let own: Stub;
let foreign: Stub;
let saved: Record<string, string | undefined>;

test.beforeEach(async () => {
  foreign = await startStub();
  own = await startStub(() => foreign.origin + "/landing");
  saved = Object.fromEntries(Object.keys(FAKE).map((name) => [name, process.env[name]]));
  Object.assign(process.env, FAKE);
});

test.afterEach(async () => {
  for (const [name, value] of Object.entries(saved)) {
    if (value === undefined) delete process.env[name];
    else process.env[name] = value;
  }
  await Promise.all([own.close(), foreign.close()]);
});

test.describe("in the browser", () => {
  // A page the context fulfils from its route has no address of its own, so Chromium treats it as public and
  // blocks its subresource requests to loopback (Local Network Access). Both stand-in servers are on loopback.
  test.beforeEach(async ({ context }) => {
    await context.grantPermissions(["local-network-access"]);
  });

  test("a request the page makes to the site carries the gate header and the Access token", async ({ context, page }) => {
    await gateContext(context, own.origin);
    await page.goto(own.origin + "/");
    await page.evaluate(async () => {
      await fetch("/api/echo");
      await fetch("/api/echo", { method: "POST", body: "{}" });
    });
    expect(credentialsOf(find(own, "GET", "/")), "the page document").toEqual(CARRIED);
    expect(credentialsOf(find(own, "GET", "/api/echo")), "a fetch from the page").toEqual(CARRIED);
    expect(credentialsOf(find(own, "POST", "/api/echo")), "a POST from the page").toEqual(CARRIED);
  });

  test("a request the page makes to another origin carries none of them", async ({ context, page }) => {
    const contacted = await gateContext(context, own.origin);
    await page.goto(own.origin + "/");
    await page.evaluate((url) => fetch(url + "/pixel", { mode: "no-cors" }), foreign.origin);
    await page.goto(foreign.origin + "/top");
    expect(credentialsOf(find(own, "GET", "/")), "the same page reached the site with them").toEqual(CARRIED);
    expect(foreign.seen.map((request) => request.path), "the foreign server was reached").toEqual(expect.arrayContaining(["/pixel", "/top"]));
    expect(leaks(foreign.seen)).toEqual([]);
    expect([...contacted], "the origins the pages contacted besides the site").toEqual([foreign.origin]);
  });

  test("a cross-origin redirect from a site URL reaches the foreign host without them", async ({ context, page }) => {
    await gateContext(context, own.origin);
    await page.goto(own.origin + "/leave");
    expect(page.url(), "the browser followed the redirect").toBe(foreign.origin + "/landing");
    await page.evaluate((url) => fetch(url, { mode: "no-cors" }), own.origin + "/leave");
    expect(credentialsOf(find(own, "GET", "/leave")), "the redirecting site URL was asked with them").toEqual(CARRIED);
    expect(foreign.seen.filter((request) => request.path === "/landing"), "a navigation and a fetch followed the redirect").toHaveLength(2);
    expect(leaks(foreign.seen)).toEqual([]);
  });
});

test.describe("in Site.get and Site.post", () => {
  let ctx: APIRequestContext;
  let site: Site;

  test.beforeEach(async () => {
    ctx = await playwrightRequest.newContext();
    site = makeSite(ctx, own.origin);
  });

  test.afterEach(async () => {
    await ctx.dispose();
  });

  test("a call to the site carries the gate header and the Access token", async () => {
    await site.get("/api/echo");
    await site.post("/api/echo", { a: 1 });
    expect(credentialsOf(find(own, "GET", "/api/echo"))).toEqual(CARRIED);
    expect(credentialsOf(find(own, "POST", "/api/echo"))).toEqual(CARRIED);
  });

  test("a call to another origin sends nothing: it fails, or carries no credential", async () => {
    await expect((async () => site.get(foreign.origin + "/get"))()).rejects.toThrow();
    await expect((async () => site.post(foreign.origin + "/post", { a: 1 }))()).rejects.toThrow();
    expect(foreign.seen, "nothing reached the foreign server").toEqual([]);
    // The server is reachable, so the empty record above is not an accident of the setup.
    await site.get(foreign.origin + "/plain", { gate: false });
    expect(foreign.seen.map((request) => request.path)).toEqual(["/plain"]);
    expect(leaks(foreign.seen)).toEqual([]);
  });

  test("a cross-origin redirect from a site URL is not followed, so the foreign host is never asked", async () => {
    const get = await site.get("/leave");
    const post = await site.post("/leave", { a: 1 });
    expect([get.status(), post.status()]).toEqual([307, 307]);
    expect(get.headers().location).toBe(foreign.origin + "/landing");
    expect(credentialsOf(find(own, "GET", "/leave"))).toEqual(CARRIED);
    expect(credentialsOf(find(own, "POST", "/leave"))).toEqual(CARRIED);
    expect(foreign.seen).toEqual([]);
  });
});
