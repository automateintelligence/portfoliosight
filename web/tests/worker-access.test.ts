import { createHmac, generateKeyPairSync, sign, timingSafeEqual as nodeTimingSafeEqual, type KeyObject } from "node:crypto";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

// Tester login (otp-login spec 4.5, 6.1): the Worker verifies Cloudflare Access assertions when
// PS_LOGIN is "access". Tokens are signed here with key pairs made in beforeAll; the certs
// endpoint is a fetch stub; time is injected. Made-up values only (spec 4.10).

const SECRET = "unit-test-gate-value";
const SITE = "https://portfoliosight.ai";
const ISSUER = "https://unit.cloudflareaccess.com";
const AUD = "aud-unit-0001";
const KID = "kid-unit-1";
const CERTS_URL = `${ISSUER}/cdn-cgi/access/certs`;
const EMAIL = "tester@example.org";
const SERVICE = "portfoliosight-smoke";
const PAGE = "<!doctype html><title>site</title>SITE-PAGE";
const ADMIN = "a".repeat(16) + "unit-test-admin-secret-value-0123456789";
const NOW_MS = Date.UTC(2026, 11, 15, 12, 0, 0);
const NOW = Math.floor(NOW_MS / 1000);

type Pair = { publicKey: KeyObject; privateKey: KeyObject };
let MAIN: Pair;
let OTHER: Pair;

let logs: string[] = [];
let fetchedUrls: string[] = [];
let certsResponse: () => Response | Promise<Response>;
let originResponse: ((request: Request) => Response | Promise<Response>) | null = null;
let originCalls: Request[] = [];
let issued: string[] = [];

// The Workers primitive is absent in Node: a stand-in with the same contract.
function installTimingSafeEqual() {
  const bytes = (v: ArrayBuffer | ArrayBufferView) =>
    v instanceof ArrayBuffer ? Buffer.from(v) : Buffer.from(v.buffer, v.byteOffset, v.byteLength);
  Object.defineProperty(crypto.subtle, "timingSafeEqual", {
    configurable: true,
    writable: true,
    value: (a: ArrayBuffer | ArrayBufferView, b: ArrayBuffer | ArrayBufferView) => {
      const x = bytes(a);
      const y = bytes(b);
      if (x.byteLength !== y.byteLength) throw new TypeError("Input buffers must have the same byte length");
      return nodeTimingSafeEqual(x, y);
    },
  });
}

function makeEnv(overrides: Record<string, unknown> = {}) {
  const assetCalls: string[] = [];
  const assetRequests: Request[] = [];
  const dataGets: string[] = [];
  const env = {
    PS_GATE_SECRET: SECRET,
    PS_ADMIN_SECRET: ADMIN,
    PS_PRIVATE_PREVIEW: "1",
    API_ORIGIN: "https://api.portfoliosight.ai",
    DATA: {
      get: async (key: string) => {
        dataGets.push(key);
        return null;
      },
      head: async () => null,
    },
    ASSETS: {
      fetch: async (request: Request) => {
        assetCalls.push(new URL(request.url).pathname + new URL(request.url).search);
        assetRequests.push(request);
        return new Response(PAGE, { headers: { "content-type": "text/html" } });
      },
    },
    ...overrides,
  };
  return { env, assetCalls, assetRequests, dataGets };
}

const loginEnv = (overrides: Record<string, unknown> = {}) => makeEnv({ PS_LOGIN: "access", PS_ACCESS_TEAM_DOMAIN: ISSUER, PS_ACCESS_AUD: AUD, ...overrides });

type Worker = { fetch(request: Request, env: unknown, ctx: unknown): Promise<Response> };
async function loadWorker(): Promise<Worker> {
  vi.resetModules();
  const mod = (await import("../worker/index")) as unknown as { default: Worker };
  return mod.default;
}
const ctx = { waitUntil: () => undefined, passThroughOnException: () => undefined, props: {} };
const get = (worker: Worker, env: unknown, url: string, headers: Record<string, string> = {}, method = "GET", body?: string) =>
  worker.fetch(new Request(url, { method, headers, body, redirect: "manual" }), env, ctx);

/** The two settings verifyAccess reads (spec 4.11), for calling it directly. */
const accessEnv = (overrides: Record<string, string | undefined> = {}) => ({ PS_ACCESS_TEAM_DOMAIN: ISSUER, PS_ACCESS_AUD: AUD, ...overrides });

const b64u = (value: string | Buffer) => Buffer.from(value).toString("base64url");
const jwk = (key: KeyObject, kid: string) => ({ ...key.export({ format: "jwk" }), kid, alg: "RS256", use: "sig" });
function certsBody(entries: Array<[string, KeyObject]> = [[KID, MAIN.publicKey]]) {
  return {
    keys: entries.map(([kid, key]) => jwk(key, kid)),
    public_cert: { kid: entries[0]?.[0] ?? "", cert: "unit-cert" },
    public_certs: entries.map(([kid]) => ({ kid, cert: "unit-cert" })),
  };
}
const certsJson = (entries?: Array<[string, KeyObject]>) => () => Response.json(certsBody(entries));

type TokenOptions = { kid?: string | null; alg?: string; key?: KeyObject };
function token(claims: Record<string, unknown>, { kid = KID, alg = "RS256", key = MAIN.privateKey }: TokenOptions = {}): string {
  const header: Record<string, unknown> = { alg, typ: "JWT" };
  if (kid !== null) header.kid = kid;
  const signingInput = `${b64u(JSON.stringify(header))}.${b64u(JSON.stringify(claims))}`;
  const assertion = `${signingInput}.${b64u(sign("sha256", Buffer.from(signingInput), key))}`;
  issued.push(assertion);
  return assertion;
}
const person = (extra: Record<string, unknown> = {}) => ({ iss: ISSUER, aud: AUD, exp: NOW + 60, email: EMAIL, sub: "u1", ...extra });
const service = (extra: Record<string, unknown> = {}) => ({ iss: ISSUER, aud: AUD, exp: NOW + 60, common_name: SERVICE, sub: "", ...extra });
const withAssertion = (assertion: string | null, url = `${SITE}/`) =>
  new Request(url, { headers: assertion === null ? {} : { "Cf-Access-Jwt-Assertion": assertion } });
const certsFetches = () => fetchedUrls.filter((url) => url === CERTS_URL).length;

type AccessModule = typeof import("../worker/access");
async function loadAccess(): Promise<AccessModule> {
  vi.resetModules();
  return import("../worker/access");
}
const deps = (nowMs = NOW_MS) => ({ fetchCerts: (url: string, init: RequestInit) => fetch(url, init), nowMs: () => nowMs });

beforeAll(() => {
  MAIN = generateKeyPairSync("rsa", { modulusLength: 2048 });
  OTHER = generateKeyPairSync("rsa", { modulusLength: 2048 });
});

beforeEach(() => {
  installTimingSafeEqual();
  logs = [];
  fetchedUrls = [];
  originCalls = [];
  originResponse = null;
  issued = [];
  certsResponse = certsJson();
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string | Request, init?: RequestInit) => {
      const request = new Request(input, init);
      fetchedUrls.push(request.url);
      if (request.url === CERTS_URL) return certsResponse();
      if (originResponse !== null) {
        originCalls.push(request);
        return originResponse(request);
      }
      throw new Error("no network in unit tests");
    }),
  );
  for (const level of ["log", "info", "warn", "error", "debug"] as const) {
    vi.spyOn(console, level).mockImplementation((...args: unknown[]) => void logs.push(args.map(String).join(" ")));
  }
});

afterEach(() => {
  const all = logs.join("\n");
  for (const needle of [SECRET, ADMIN, "example.org", SERVICE, AUD, ...issued]) expect(all).not.toContain(needle);
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("verifyAccess", () => {
  it("passes_a_valid_person_token", async () => {
    const { verifyAccess, CERTS_PATH } = await loadAccess();
    const verdict = await verifyAccess(withAssertion(token(person())), accessEnv(), deps());
    expect(verdict).toEqual({ ok: true, subject: "email", email: EMAIL });
    expect(fetchedUrls).toEqual([`${ISSUER}${CERTS_PATH}`]);
  });

  it("passes_a_service_token", async () => {
    const { verifyAccess } = await loadAccess();
    expect(await verifyAccess(withAssertion(token(service())), accessEnv(), deps())).toEqual({ ok: true, subject: "common_name", email: null });
  });

  it("gives the address in lower case, from the verified token only", async () => {
    const { verifyAccess } = await loadAccess();
    const request = new Request(`${SITE}/`, {
      headers: { "Cf-Access-Jwt-Assertion": token(person({ email: "Tester@Example.ORG" })), "cf-access-authenticated-user-email": "other@example.org" },
    });
    expect(await verifyAccess(request, accessEnv(), deps())).toEqual({ ok: true, subject: "email", email: EMAIL });
    // only A to Z change: a letter outside ASCII never becomes a listed one
    const kelvin = `boo${String.fromCodePoint(0x212a)}@example.org`;
    expect(await verifyAccess(withAssertion(token(person({ email: kelvin }))), accessEnv(), deps())).toEqual({ ok: true, subject: "email", email: kelvin });
  });

  it("accepts_aud_as_a_list_containing_ours", async () => {
    const { verifyAccess } = await loadAccess();
    const env = accessEnv();
    expect(await verifyAccess(withAssertion(token(person({ aud: ["other", AUD] }))), env, deps())).toEqual({ ok: true, subject: "email", email: EMAIL });
    expect(await verifyAccess(withAssertion(token(person({ aud: ["other"] }))), env, deps())).toEqual({ ok: false, reason: "invalid" });
  });

  it("refuses_a_missing_header", async () => {
    const { verifyAccess, ACCESS_HEADER } = await loadAccess();
    expect(ACCESS_HEADER).toBe("Cf-Access-Jwt-Assertion");
    expect(await verifyAccess(withAssertion(null), accessEnv(), deps())).toEqual({ ok: false, reason: "missing" });
    expect(await verifyAccess(withAssertion(""), accessEnv(), deps())).toEqual({ ok: false, reason: "missing" });
    expect(certsFetches()).toBe(0);
  });

  // [name, token builder, whether the certs may be fetched at all]
  const bad: Array<[string, () => string, boolean]> = [
    ["two parts", () => "a.b", false],
    ["four parts", () => `${token(person())}.d`, false],
    ["a character outside base64url", () => token(person()).replace(".", "+."), false],
    ["alg none with an empty signature", () => `${token(person(), { alg: "none" }).split(".").slice(0, 2).join(".")}.`, false],
    [
      "alg HS256 signed with the AUD",
      () => {
        const input = `${b64u(JSON.stringify({ alg: "HS256", kid: KID }))}.${b64u(JSON.stringify(person()))}`;
        return `${input}.${createHmac("sha256", AUD).update(input).digest("base64url")}`;
      },
      false,
    ],
    ["alg RS512", () => token(person(), { alg: "RS512" }), false],
    ["kid missing", () => token(person(), { kid: null }), false],
    ["kid unknown", () => token(person(), { kid: "unknown" }), true],
    ["iss with a trailing slash", () => token(person({ iss: `${ISSUER}/` })), false],
    ["iss of another team", () => token(person({ iss: "https://other.cloudflareaccess.com" })), false],
    ["aud another tag", () => token(person({ aud: "aud-unit-0002" })), false],
    ["exp missing", () => token(person({ exp: undefined })), false],
    ["exp a string", () => token(person({ exp: "9999999999" })), false],
    ["exp in the past", () => token(person({ exp: NOW - 1 })), false],
    ["exp now", () => token(person({ exp: NOW })), false],
    ["nbf ahead", () => token(person({ nbf: NOW + 60 })), false],
    ["neither email nor common_name", () => token(person({ email: undefined })), false],
    ["signed with another key", () => token(person(), { key: OTHER.privateKey }), true],
    [
      "a tampered payload with the original signature",
      () => {
        const [header, , signature] = token(person()).split(".");
        return `${header}.${b64u(JSON.stringify(person({ email: "tester@example.orh" })))}.${signature}`;
      },
      true,
    ],
  ];

  it.each(bad)("refuses_each_bad_token: %s", async (_name, build, mayFetch) => {
    const { verifyAccess } = await loadAccess();
    expect(await verifyAccess(withAssertion(build()), accessEnv(), deps())).toEqual({ ok: false, reason: "invalid" });
    // the unknown-kid refetch is the most a refusal may cost; malformed tokens cost nothing
    expect(certsFetches()).toBeLessThanOrEqual(mayFetch ? 2 : 0);
  });

  const certsFailures: Array<[string, () => Response | Promise<Response>]> = [
    ["certs 500", () => new Response("oops", { status: 500 })],
    ["body not json", () => new Response("not json", { status: 200 })],
    ["keys not a list", () => Response.json({ keys: "x" })],
    ["a redirect", () => new Response(null, { status: 302, headers: { location: "https://elsewhere.example.org/" } })],
    [
      "fetch throws",
      () => {
        throw new Error("network down");
      },
    ],
  ];

  it.each(certsFailures)("refuses_when_certs_fail: %s", async (_name, response) => {
    const { verifyAccess } = await loadAccess();
    certsResponse = response;
    expect(await verifyAccess(withAssertion(token(person())), accessEnv(), deps())).toEqual({ ok: false, reason: "certs" });
  });

  it.each([
    ["team domain empty", { PS_ACCESS_TEAM_DOMAIN: "" }],
    ["team domain unset", { PS_ACCESS_TEAM_DOMAIN: undefined }],
    ["team domain not https", { PS_ACCESS_TEAM_DOMAIN: "http://unit.cloudflareaccess.com" }],
    ["team domain with a path", { PS_ACCESS_TEAM_DOMAIN: "https://unit.cloudflareaccess.com/x" }],
    ["aud empty", { PS_ACCESS_AUD: "" }],
    ["aud unset", { PS_ACCESS_AUD: undefined }],
  ])("refuses_when_not_configured: %s", async (_name, overrides) => {
    const { verifyAccess } = await loadAccess();
    expect(await verifyAccess(withAssertion(token(person())), accessEnv(overrides), deps())).toEqual({ ok: false, reason: "certs" });
    expect(fetchedUrls).toEqual([]);
  });

  it("accepts a team domain written with one trailing slash", async () => {
    const { verifyAccess } = await loadAccess();
    const env = accessEnv({ PS_ACCESS_TEAM_DOMAIN: `${ISSUER}/` });
    expect(await verifyAccess(withAssertion(token(person())), env, deps())).toEqual({ ok: true, subject: "email", email: EMAIL });
    expect(fetchedUrls).toEqual([CERTS_URL]);
  });
});

describe("the certs cache", () => {
  const later = (ms: number) => deps(NOW_MS + ms);
  const longLived = (extra: Record<string, unknown> = {}) => person({ exp: NOW + 3600, ...extra });

  it("two_requests_one_fetch", async () => {
    const { verifyAccess } = await loadAccess();
    expect(await verifyAccess(withAssertion(token(person())), accessEnv(), deps())).toEqual({ ok: true, subject: "email", email: EMAIL });
    expect(await verifyAccess(withAssertion(token(service())), accessEnv(), later(1000))).toEqual({ ok: true, subject: "common_name", email: null });
    expect(certsFetches()).toBe(1);
  });

  it("refetches_after_five_minutes", async () => {
    const { verifyAccess, CERTS_TTL_MS } = await loadAccess();
    expect(CERTS_TTL_MS).toBe(5 * 60_000);
    const t = withAssertion(token(longLived()));
    expect((await verifyAccess(t, accessEnv(), deps())).ok).toBe(true);
    expect((await verifyAccess(t, accessEnv(), later(CERTS_TTL_MS - 1))).ok).toBe(true);
    expect(certsFetches()).toBe(1);
    expect((await verifyAccess(t, accessEnv(), later(CERTS_TTL_MS + 1))).ok).toBe(true);
    expect(certsFetches()).toBe(2);
  });

  it("unknown_kid_refetches_once_then_refuses", async () => {
    const { verifyAccess } = await loadAccess();
    expect((await verifyAccess(withAssertion(token(person())), accessEnv(), deps())).ok).toBe(true);
    const rotated = withAssertion(token(person(), { kid: "kid-unit-2", key: OTHER.privateKey }));
    expect(await verifyAccess(rotated, accessEnv(), deps())).toEqual({ ok: false, reason: "invalid" });
    expect(certsFetches()).toBe(2);
    // Cloudflare starts serving the new key: the next request refetches once and passes
    certsResponse = certsJson([
      [KID, MAIN.publicKey],
      ["kid-unit-2", OTHER.publicKey],
    ]);
    expect(await verifyAccess(rotated, accessEnv(), deps())).toEqual({ ok: true, subject: "email", email: EMAIL });
    expect(certsFetches()).toBe(3);
    expect((await verifyAccess(withAssertion(token(person())), accessEnv(), deps())).ok).toBe(true);
    expect(certsFetches()).toBe(3);
  });

  it("a_rotated_out_key_is_not_served_from_cache_after_ttl", async () => {
    const { verifyAccess, CERTS_TTL_MS } = await loadAccess();
    const old = withAssertion(token(longLived()));
    expect((await verifyAccess(old, accessEnv(), deps())).ok).toBe(true);
    certsResponse = certsJson([["kid-unit-2", OTHER.publicKey]]);
    // within the TTL the cached key still verifies (Cloudflare keeps an old key for 7 days)
    expect((await verifyAccess(old, accessEnv(), later(CERTS_TTL_MS - 1))).ok).toBe(true);
    expect(await verifyAccess(old, accessEnv(), later(CERTS_TTL_MS + 1))).toEqual({ ok: false, reason: "invalid" });
  });

  it("a stale cache is never used when the certs cannot be read after the TTL", async () => {
    const { verifyAccess, CERTS_TTL_MS } = await loadAccess();
    const t = withAssertion(token(longLived()));
    expect((await verifyAccess(t, accessEnv(), deps())).ok).toBe(true);
    certsResponse = () => new Response("down", { status: 503 });
    expect(await verifyAccess(t, accessEnv(), later(CERTS_TTL_MS + 1))).toEqual({ ok: false, reason: "certs" });
    expect(await verifyAccess(t, accessEnv(), later(2 * CERTS_TTL_MS))).toEqual({ ok: false, reason: "certs" });
  });

  it("a failed refetch within the TTL replaces nothing", async () => {
    const { verifyAccess } = await loadAccess();
    const t = withAssertion(token(longLived()));
    expect((await verifyAccess(t, accessEnv(), deps())).ok).toBe(true);
    certsResponse = () => new Response("down", { status: 503 });
    const unknown = withAssertion(token(longLived(), { kid: "kid-unit-2", key: OTHER.privateKey }));
    expect(await verifyAccess(unknown, accessEnv(), later(1000))).toEqual({ ok: false, reason: "certs" });
    expect(await verifyAccess(t, accessEnv(), later(2000))).toEqual({ ok: true, subject: "email", email: EMAIL });
    expect(certsFetches()).toBe(2);
  });

  it("a certs answer that arrives after the TTL is not used", async () => {
    const { verifyAccess, CERTS_TTL_MS } = await loadAccess();
    let clock = NOW_MS;
    const slow = { fetchCerts: (url: string, init: RequestInit) => fetch(url, init), nowMs: () => clock };
    // the fetch stalls past the TTL: what it brings back may hold a key rotated out meanwhile
    certsResponse = () => {
      clock += CERTS_TTL_MS + 1;
      return Response.json(certsBody());
    };
    const t = withAssertion(token(person({ exp: NOW + 3600 })));
    expect(await verifyAccess(t, accessEnv(), slow)).toEqual({ ok: false, reason: "certs" });
    // nothing stale was cached: the next request reads again, and a prompt answer passes
    certsResponse = certsJson();
    expect(await verifyAccess(t, accessEnv(), slow)).toEqual({ ok: true, subject: "email", email: EMAIL });
    expect(certsFetches()).toBe(2);
  });

  it("a token that expires while the certs are read is refused", async () => {
    const { verifyAccess } = await loadAccess();
    let clock = NOW_MS;
    const slow = { fetchCerts: (url: string, init: RequestInit) => fetch(url, init), nowMs: () => clock };
    certsResponse = () => {
      clock += 61_000;
      return Response.json(certsBody());
    };
    expect(await verifyAccess(withAssertion(token(person({ exp: NOW + 60 }))), accessEnv(), slow)).toEqual({ ok: false, reason: "invalid" });
    // the keys it brought are good: a token still valid after the wait passes from the cache
    expect(await verifyAccess(withAssertion(token(person({ exp: NOW + 3600 }))), accessEnv(), slow)).toEqual({ ok: true, subject: "email", email: EMAIL });
  });

  it("a cached key that reaches its 5 minutes during the signature check is not used", async () => {
    const { verifyAccess, CERTS_TTL_MS } = await loadAccess();
    let clock = NOW_MS;
    const timed = { fetchCerts: (url: string, init: RequestInit) => fetch(url, init), nowMs: () => clock };
    const t = withAssertion(token(person({ exp: NOW + 3600 })));
    expect((await verifyAccess(t, accessEnv(), timed)).ok).toBe(true);
    // the next check starts 1 ms before the keys' 5 minutes end and its signature check takes 2 ms
    clock = NOW_MS + CERTS_TTL_MS - 1;
    const verify = crypto.subtle.verify.bind(crypto.subtle);
    vi.spyOn(crypto.subtle, "verify").mockImplementation(async (...args: Parameters<SubtleCrypto["verify"]>) => {
      clock += 2;
      return verify(...args);
    });
    expect(await verifyAccess(t, accessEnv(), timed)).toEqual({ ok: false, reason: "certs" });
    expect(certsFetches()).toBe(1);
  });

  it("keys read for one team are not used for another", async () => {
    const { verifyAccess } = await loadAccess();
    expect((await verifyAccess(withAssertion(token(person())), accessEnv(), deps())).ok).toBe(true);
    const otherTeam = "https://other.cloudflareaccess.com";
    // the other team's certs endpoint is not stubbed: the fetch throws
    const verdict = await verifyAccess(withAssertion(token(person({ iss: otherTeam }))), accessEnv({ PS_ACCESS_TEAM_DOMAIN: otherTeam }), deps());
    expect(verdict).toEqual({ ok: false, reason: "certs" });
    expect(fetchedUrls).toEqual([CERTS_URL, `${otherTeam}/cdn-cgi/access/certs`]);
  });
});

describe("PS_LOGIN access: the gate", () => {
  const adminCookie = `ps_admin=${createHmac("sha256", ADMIN).update("ps_admin").digest("hex")}`;
  const previewCookie = `ps_preview=${createHmac("sha256", SECRET).update("ps_preview").digest("hex")}`;
  const assertion = (claims: Record<string, unknown> = person()) => ({ "Cf-Access-Jwt-Assertion": token(claims) });

  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(NOW_MS);
  });

  const expectLoginPage = async (res: Response, status: number) => {
    expect(res.status).toBe(status);
    expect(res.headers.get("content-type")).toContain("text/html");
    expect(res.headers.get("cache-control")).toBe("no-store");
    expect(res.headers.get("x-robots-tag")).toBe("noindex");
    expect(res.headers.get("set-cookie")).toBeNull();
    const html = await res.text();
    expect(html).toContain("Sign in to PortfolioSight");
    expect(html).not.toMatch(/<script|<link|<img|src=|https?:/i);
    // one link, to the home page, which Cloudflare turns into its login page
    expect(html.match(/href="[^"]*"/g)).toEqual(['href="/"']);
    expect(html).not.toContain("example.org");
    expect(html).not.toContain("SITE-PAGE");
    return html;
  };

  /** The landing page: no app, no data, nothing set. */
  const expectLanding = async (res: Response) => {
    expect([res.status, res.headers.get("cache-control"), res.headers.get("set-cookie")]).toEqual([200, "no-store", null]);
    const html = await res.text();
    expect(html).toContain(">Sign In</a>");
    expect(html).not.toMatch(/<script|SITE-PAGE|example\.org/);
    return html;
  };

  it("without a login the home page is the landing page, and keeps a shared view for after the login", async () => {
    const worker = await loadWorker();
    for (const [headers, method] of [[{}, "GET"], [{ "Cf-Access-Jwt-Assertion": token(person({ exp: NOW - 1 })) }, "GET"], [{ cookie: "ps_login=x.y.z" }, "GET"], [{}, "HEAD"]] as [Record<string, string>, string][]) {
      const e = loginEnv();
      const html = await expectLanding(await get(worker, e.env, `${SITE}/?u=tsp&x="><b>`, headers, method));
      expect(html).toContain('href="/login?u=tsp&amp;x=%22%3E%3Cb%3E"');
      expect(html.match(/href="\/pricing">Sign Up/g)).toHaveLength(1);
      expect([e.assetCalls, e.dataGets]).toEqual([[], []]);
    }
    const e = loginEnv();
    await expectLoginPage(await get(worker, e.env, `${SITE}/`, {}, "POST"), 401);
    for (const path of ["/landing-chart.png", "/landing-chart-phone.png"]) expect((await get(worker, e.env, SITE + path)).status, path).toBe(200);
    expect(e.assetCalls).toHaveLength(2);
  });

  it("the login's cookie opens the app's pages and files, and never the API or the owner's list", async () => {
    const worker = await loadWorker();
    const cookie = { cookie: `a=b; ps_login=${token(person())}; c=d` };
    for (const path of ["/", "/?u=tsp", "/assets/app.js"]) expect(await (await get(worker, loginEnv().env, SITE + path, cookie)).text(), path).toContain("SITE-PAGE");
    for (const path of ["/api/presets", "/api/tier", "/admin/requests", "/admin/requests.csv"]) {
      const e = loginEnv();
      expect((await get(worker, e.env, SITE + path, cookie)).status, path).toBe(401);
      expect([e.assetCalls, e.dataGets], path).toEqual([[], []]);
    }
    for (const claims of [person({ exp: NOW - 1 }), person({ aud: "other" }), person({ iss: "https://other.cloudflareaccess.com" })]) {
      await expectLoginPage(await get(worker, loginEnv().env, `${SITE}/assets/app.js`, { cookie: `ps_login=${token(claims)}` }), 401);
    }
  });

  it("a login made before PS_LOGIN_NOT_BEFORE counts no more, by header or cookie", async () => {
    const worker = await loadWorker();
    const status = async (iat: unknown, limit: string) => {
      const env = loginEnv({ PS_LOGIN_NOT_BEFORE: limit }).env;
      const jwt = token(person({ iat }));
      return [(await get(worker, env, `${SITE}/index.html`, { "Cf-Access-Jwt-Assertion": jwt })).status, (await get(worker, env, `${SITE}/index.html`, { cookie: `ps_login=${jwt}` })).status];
    };
    expect(await status(1798619400, "1798619400")).toEqual([200, 200]);
    expect(await status(1798619399, "1798619400")).toEqual([401, 401]);
    expect(await status(undefined, "1798619400")).toEqual([401, 401]);
    // a limit that is not a moment lets nobody in
    for (const limit of ["", "soon", "17986194"]) expect(await status(1798619400, limit), limit).toEqual([401, 401]);
  });

  it("the login's address leads to the app, with the view, and only after the login", async () => {
    const worker = await loadWorker();
    const res = await get(worker, loginEnv().env, `${SITE}/login?u=tsp`, assertion());
    expect([res.status, res.headers.get("location")]).toEqual([302, "/?u=tsp"]);
    // the cookie it leaves opens the app, and signing out takes it away
    const cookie = res.headers.get("set-cookie")!;
    expect(cookie).toMatch(/^ps_login=[\w.-]+; Max-Age=2592000; Path=\/; Secure; HttpOnly; SameSite=Lax$/);
    expect(await (await get(worker, loginEnv().env, `${SITE}/`, { cookie: cookie.split(";")[0] })).text()).toContain("SITE-PAGE");
    const out = await get(worker, loginEnv().env, `${SITE}/logout`, { cookie });
    expect([out.status, out.headers.get("location"), out.headers.get("set-cookie")]).toEqual([302, "/cdn-cgi/access/logout", "ps_login=; Max-Age=0; Path=/; Secure; HttpOnly; SameSite=Lax"]);
    expect((await get(worker, loginEnv().env, `${SITE}/login?//evil.example`, assertion())).headers.get("location")).toBe("/?//evil.example");
    await expectLoginPage(await get(worker, loginEnv().env, `${SITE}/login`), 401);
  });

  it("login_on_page_without_assertion_is_a_401_page", async () => {
    const worker = await loadWorker();
    for (const path of ["/index.html", "/assets/app.js", "/login?u=tsp"]) {
      const e = loginEnv();
      const html = await expectLoginPage(await get(worker, e.env, SITE + path), 401);
      expect(html).toContain("This site is open to invited testers. ");
      expect(html.replace(/<[^>]+>/g, "")).toContain("This site is open to invited testers. Open the home page to sign in with your email address.");
      expect(e.assetCalls).toEqual([]);
      expect(e.dataGets).toEqual([]);
    }
    expect(certsFetches()).toBe(0);
  });

  it("login_on_api_without_assertion_is_json_401", async () => {
    const worker = await loadWorker();
    for (const [method, path] of [
      ["GET", "/api/presets"],
      ["GET", "/api/tier"],
      ["POST", "/api/share"],
      ["POST", "/api/tensors"],
    ]) {
      const e = loginEnv();
      const res = await get(worker, e.env, SITE + path, {}, method);
      expect(res.status, path).toBe(401);
      expect(res.headers.get("content-type")).toContain("application/json");
      expect(res.headers.get("cache-control")).toBe("no-store");
      expect(res.headers.get("x-ps-preview")).toBe("1");
      const body = (await res.json()) as { error: { code: string } };
      expect(body.error.code).toBe("login_required");
      expect(e.dataGets).toEqual([]);
      expect(e.assetCalls).toEqual([]);
    }
    expect(originCalls).toEqual([]);
  });

  it("every method is gated, and the login does not depend on the preview var", async () => {
    const worker = await loadWorker();
    for (const preview of ["1", "0"]) {
      for (const method of ["POST", "PUT", "DELETE", "HEAD", "OPTIONS"]) {
        const e = loginEnv({ PS_PRIVATE_PREVIEW: preview });
        expect((await get(worker, e.env, `${SITE}/index.html`, {}, method)).status, `${preview} ${method}`).toBe(401);
        expect((await get(worker, e.env, `${SITE}/api/tensors`, {}, method)).status, `${preview} ${method}`).toBe(401);
        expect(e.assetCalls).toEqual([]);
      }
    }
  });

  it("login_on_certs_down_is_503", async () => {
    certsResponse = () => new Response("down", { status: 500 });
    const worker = await loadWorker();
    const e = loginEnv();
    await expectLoginPage(await get(worker, e.env, `${SITE}/`, assertion()), 503);
    const api = await get(worker, e.env, `${SITE}/api/presets`, assertion());
    expect(api.status).toBe(503);
    expect(api.headers.get("cache-control")).toBe("no-store");
    expect(((await api.json()) as { error: { code: string } }).error.code).toBe("login_unavailable");
    expect(e.assetCalls).toEqual([]);
    expect(e.dataGets).toEqual([]);
  });

  it("a misconfigured login is 503 for everyone, never open", async () => {
    const worker = await loadWorker();
    for (const overrides of [{ PS_ACCESS_TEAM_DOMAIN: undefined }, { PS_ACCESS_AUD: "" }]) {
      const e = loginEnv(overrides);
      expect((await get(worker, e.env, `${SITE}/`, assertion())).status).toBe(503);
      expect((await get(worker, e.env, `${SITE}/`)).status).toBe(503);
      expect(e.assetCalls).toEqual([]);
    }
    expect(fetchedUrls).toEqual([]);
  });

  it("login_on_valid_token_serves_page_and_api", async () => {
    const worker = await loadWorker();
    const e = loginEnv();
    const page = await get(worker, e.env, `${SITE}/?u=tsp`, assertion());
    expect(page.status).toBe(200);
    expect(await page.text()).toBe(PAGE);
    expect(e.assetCalls).toEqual(["/?u=tsp"]);
    const api = await get(worker, e.env, `${SITE}/api/presets`, assertion(service()));
    expect(e.dataGets).toContain("meta/current.json");
    expect(api.headers.get("x-ps-preview")).toBe("1");
    expect(certsFetches()).toBe(1);
  });

  it("the static assets get only the headers a static file depends on: no assertion, no cookie, no identity", async () => {
    const worker = await loadWorker();
    const e = loginEnv();
    const kept = {
      accept: "text/html",
      "accept-encoding": "gzip, br",
      "accept-language": "en",
      "if-none-match": '"etag-1"',
      "if-modified-since": "Tue, 15 Dec 2026 12:00:00 GMT",
      range: "bytes=0-99",
      "if-range": '"etag-1"',
      "sec-fetch-mode": "navigate",
      "sec-fetch-dest": "document",
    };
    const visitor = {
      ...kept,
      ...assertion(),
      cookie: "CF_Authorization=unit-cookie; ps_admin=x",
      "cf-access-authenticated-user-email": EMAIL,
      "cf-access-client-id": "unit-client-id",
      authorization: "Bearer unit",
      "x-forwarded-email": EMAIL,
      "cf-connecting-ip": "203.0.113.9",
    };
    const res = await get(worker, e.env, `${SITE}/assets/app.js?v=1`, visitor);
    expect(res.status).toBe(200);
    expect(e.assetRequests.length).toBe(1);
    const sent = e.assetRequests[0];
    expect(sent.url).toBe(`${SITE}/assets/app.js?v=1`);
    expect(sent.method).toBe("GET");
    expect(Object.fromEntries(sent.headers.entries())).toEqual(kept);
    // a page POST keeps its method; a static file needs no body
    const post = await get(worker, e.env, `${SITE}/`, { ...assertion(), "content-type": "text/plain" }, "POST", "unit body");
    expect(post.status).toBe(200);
    expect(e.assetRequests[1].method).toBe("POST");
    expect(e.assetRequests[1].body).toBeNull();
  });

  it.each([
    ["the key in the query", `${SITE}/?k=${SECRET}`, {}],
    ["a correct ps_preview cookie", `${SITE}/`, { cookie: previewCookie }],
    ["the x-ps-gate header", `${SITE}/`, { "x-ps-gate": SECRET }],
    ["all three at once", `${SITE}/?k=${SECRET}`, { cookie: previewCookie, "x-ps-gate": SECRET }],
  ])("login_on_ignores_the_preview_credentials: %s", async (_name, url, headers) => {
    const worker = await loadWorker();
    const e = loginEnv();
    await expectLanding(await get(worker, e.env, url, headers));
    await expectLoginPage(await get(worker, e.env, url.replace(`${SITE}/`, `${SITE}/index.html`), headers), 401);
    const api = await get(worker, e.env, url.replace(`${SITE}/`, `${SITE}/api/presets`), headers);
    expect(api.status).toBe(401);
    expect(e.assetCalls).toEqual([]);
    expect(e.dataGets).toEqual([]);
  });

  it("with a valid token the preview key sets no cookie", async () => {
    const worker = await loadWorker();
    const e = loginEnv();
    const res = await get(worker, e.env, `${SITE}/?k=${SECRET}`, assertion());
    expect(res.status).toBe(200);
    expect(res.headers.get("set-cookie")).toBeNull();
  });

  it("login_on_admin_link_still_works_for_a_logged_in_browser", async () => {
    const worker = await loadWorker();
    const e = loginEnv();
    const res = await get(worker, e.env, `${SITE}/?admin=${ADMIN}&u=tsp`, assertion());
    expect(res.status).toBe(302);
    expect(res.headers.get("location")).toBe(`${SITE}/?u=tsp`);
    expect(res.headers.get("set-cookie")).toContain(`${adminCookie};`);
    // without the login, the admin link opens nothing: the landing page
    const anonymous = await get(worker, e.env, `${SITE}/?admin=${ADMIN}`);
    await expectLanding(anonymous.clone());
    expect(anonymous.headers.get("set-cookie")).toBeNull();
  });

  it("GET /api/tier tells the page the login is on, and nothing about who", async () => {
    const worker = await loadWorker();
    const e = loginEnv();
    const plain = await get(worker, e.env, `${SITE}/api/tier`, assertion());
    expect(await plain.json()).toEqual({ tier: "public", menu_max: 30, login: "access" });
    const admin = await get(worker, e.env, `${SITE}/api/tier`, { ...assertion(service()), cookie: adminCookie });
    const text = await admin.text();
    expect(JSON.parse(text)).toEqual({ tier: "admin", menu_max: 100, login: "access" });
    expect(text).not.toContain("example.org");
    expect(text).not.toContain(SERVICE);
  });

  it("host_checks_run_first", async () => {
    const worker = await loadWorker();
    const e = loginEnv();
    const www = await get(worker, e.env, "https://www.portfoliosight.ai/x?y=1");
    expect(www.status).toBe(301);
    expect(www.headers.get("location")).toBe(`${SITE}/x?y=1`);
    expect((await get(worker, e.env, "https://portfoliosight.example.org/", assertion())).status).toBe(404);
    expect((await get(worker, e.env, "https://www.portfoliosight.ai/", assertion())).status).toBe(301);
    expect(fetchedUrls).toEqual([]);
    expect(logs).toEqual([]);
  });

  it("login_on_forwards_no_claim_upstream", async () => {
    originResponse = () => new Response("{}", { status: 200, headers: { "content-type": "application/json" } });
    const worker = await loadWorker();
    const visitor = {
      ...assertion(),
      "content-type": "application/json",
      "CF-Connecting-IP": "203.0.113.9",
      cookie: "CF_Authorization=unit-cookie; other=1",
      authorization: "Bearer unit",
      "cf-access-authenticated-user-email": EMAIL,
      "x-ps-tier": "admin",
    };
    const e = loginEnv();
    expect((await get(worker, e.env, `${SITE}/api/tensors`, visitor, "POST", "{}")).status).toBe(200);
    expect((await get(worker, e.env, `${SITE}/api/tensors`, { ...visitor, cookie: adminCookie }, "POST", "{}")).status).toBe(200);
    expect(originCalls.map((r) => r.url)).toEqual(["https://api.portfoliosight.ai/v1/tensors", "https://api.portfoliosight.ai/v1/tensors"]);
    const names = originCalls.map((r) => [...r.headers.keys()].sort());
    expect(names[0]).toEqual(["accept", "cf-connecting-ip", "content-type", "x-ps-gate"]);
    expect(names[1]).toEqual(["accept", "cf-connecting-ip", "content-type", "x-ps-gate", "x-ps-tier"]);
    for (const request of originCalls) {
      const values = [...request.headers.values()].join("\n");
      expect(values).not.toContain("example.org");
      for (const t of issued) expect(values).not.toContain(t);
    }
  });

  it("nothing_logged_carries_the_address", async () => {
    const worker = await loadWorker();
    const e = loginEnv();
    await get(worker, e.env, `${SITE}/`, assertion());
    await get(worker, e.env, `${SITE}/api/presets`, assertion(service()));
    expect(logs).toEqual([]);
    await get(worker, e.env, `${SITE}/`);
    await get(worker, e.env, `${SITE}/`, assertion(person({ aud: "aud-unit-0002" })));
    await get(worker, e.env, `${SITE}/api/presets`, { "Cf-Access-Jwt-Assertion": token(person(), { key: OTHER.privateKey }) });
    certsResponse = () => new Response("down", { status: 500 });
    vi.setSystemTime(NOW_MS + 10 * 60_000);
    await get(worker, e.env, `${SITE}/`, assertion(person({ exp: NOW + 3600 })));
    expect(logs).toEqual(["access: missing", "access: invalid", "access: invalid", "access: certs"]);
  });
});

// Access levels (access levels spec 4, 7): the full level comes from the verified address and
// the Worker secret PS_FULL_EMAILS, and changes the menu limit only.
describe("access levels", () => {
  const FULL = "full@example.org";
  const adminCookie = `ps_admin=${createHmac("sha256", ADMIN).update("ps_admin").digest("hex")}`;
  const as = (email: string, headers: Record<string, string> = {}) => ({ "Cf-Access-Jwt-Assertion": token(person({ email })), ...headers });
  const TENSOR = `/api/tensors/2026-12-15-1.0/${"0".repeat(16)}/5y`;
  const PUBLIC_BODY = { tier: "public", menu_max: 30, login: "access" };
  const FULL_BODY = { tier: "full", menu_max: 100, login: "access" };
  const levelsEnv = (overrides: Record<string, unknown> = {}) =>
    loginEnv({
      PS_FULL_EMAILS: `second@example.org,${FULL}`,
      MAILCHANNELS_API_KEY: "test",
      SHARE_LIMITER: { idFromName: (name: string) => ({ name }), get: () => ({ fetch: async () => Response.json({ allowed: true }) }) },
      TICKER_REQUESTS: { idFromName: (name: string) => ({ name }), get: () => ({ fetch: async () => Response.json({ tickers: [] }) }) },
      ...overrides,
    });
  const tierBody = async (worker: Worker, env: unknown, headers: Record<string, string>) => (await get(worker, env, `${SITE}/api/tier`, headers)).json();
  const share = async (worker: Worker, env: unknown, headers: Record<string, string>, funds: number) => {
    const list = Array.from({ length: funds }, (_, i) => `F${i}`).join(",");
    const body = JSON.stringify({ to: "reader@example.net", url: `${SITE}/?f=${list}` });
    return (await get(worker, env, `${SITE}/api/share`, { ...headers, origin: SITE, "content-type": "application/json", "cf-connecting-ip": "203.0.113.9" }, "POST", body)).status;
  };
  /** The tier header the API gets on each kind of forwarded request. */
  const forwardedTiers = async (worker: Worker, env: unknown, headers: Record<string, string>) => {
    originCalls = [];
    await get(worker, env, `${SITE}/api/tensors`, { ...headers, "content-type": "application/json" }, "POST", "{}");
    await get(worker, env, `${SITE}/api/range`, { ...headers, "content-type": "application/json" }, "POST", "{}");
    await get(worker, env, `${SITE}/api/health`, headers);
    await get(worker, env, SITE + TENSOR, headers);
    await get(worker, env, SITE + TENSOR, headers, "HEAD");
    expect(originCalls.length).toBe(5);
    return originCalls.map((request) => request.headers.get("x-ps-tier"));
  };

  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(NOW_MS);
    originResponse = () => new Response("{}", { status: 200, headers: { "content-type": "application/json" } });
  });

  it("an address of the full list gets 100 funds everywhere the Worker applies the limit (S1)", async () => {
    const worker = await loadWorker();
    const e = levelsEnv();
    expect(await tierBody(worker, e.env, as(FULL))).toEqual(FULL_BODY);
    expect(await tierBody(worker, e.env, as("Full@Example.ORG"))).toEqual(FULL_BODY);
    expect(await forwardedTiers(worker, e.env, as(FULL))).toEqual(Array(5).fill("admin"));
    expect(await share(worker, e.env, as(FULL), 31)).toBe(202);
    expect(await share(worker, e.env, as(FULL), 100)).toBe(202);
    expect(await share(worker, e.env, as(FULL), 101)).toBe(400);
  });

  it("any other address stays at 30 (S2)", async () => {
    const worker = await loadWorker();
    const e = levelsEnv();
    expect(await tierBody(worker, e.env, as(EMAIL))).toEqual(PUBLIC_BODY);
    expect(await forwardedTiers(worker, e.env, as(EMAIL))).toEqual(Array(5).fill(null));
    expect(await share(worker, e.env, as(EMAIL), 30)).toBe(202);
    expect(await share(worker, e.env, as(EMAIL), 31)).toBe(400);
  });

  it("headers a visitor sends change nothing (F1)", async () => {
    const worker = await loadWorker();
    const e = levelsEnv();
    const forged = {
      "x-ps-tier": "full",
      "cf-access-authenticated-user-email": FULL,
      "x-forwarded-email": FULL,
      "x-ps-email": FULL,
      email: FULL,
      cookie: "ps_admin=full; ps_full=1",
    };
    for (const tier of ["full", "admin"]) {
      const headers = as(EMAIL, { ...forged, "x-ps-tier": tier });
      expect(await tierBody(worker, e.env, headers)).toEqual(PUBLIC_BODY);
      expect(await forwardedTiers(worker, e.env, headers)).toEqual(Array(5).fill(null));
      expect(await share(worker, e.env, headers, 31)).toBe(400);
    }
  });

  it("a token with a full address that does not verify gets nothing", async () => {
    const worker = await loadWorker();
    const e = levelsEnv();
    const bad = { "Cf-Access-Jwt-Assertion": token(person({ email: FULL }), { key: OTHER.privateKey }) };
    expect((await get(worker, e.env, `${SITE}/api/tier`, bad)).status).toBe(401);
    expect(await tierBody(worker, e.env, as(EMAIL))).toEqual(PUBLIC_BODY);
  });

  it.each([
    ["missing", undefined],
    ["empty", ""],
    ["the single comma of an empty list", ","],
    ["not a list of addresses", "yes"],
    ["another separator", `${FULL};second@example.org`],
  ])("with the secret %s everybody is at 30 and the site works (F2)", async (_name, value) => {
    const worker = await loadWorker();
    const e = levelsEnv({ PS_FULL_EMAILS: value });
    expect(await tierBody(worker, e.env, as(FULL))).toEqual(PUBLIC_BODY);
    expect(await forwardedTiers(worker, e.env, as(FULL))).toEqual(Array(5).fill(null));
    expect(await share(worker, e.env, as(FULL), 31)).toBe(400);
    expect((await get(worker, e.env, `${SITE}/`, as(FULL))).status).toBe(200);
  });

  it("the smoke service token is never full, whatever the secret holds", async () => {
    const worker = await loadWorker();
    const e = levelsEnv({ PS_FULL_EMAILS: `${FULL},robot@example.org` });
    for (const name of [SERVICE, FULL, "robot@example.org"]) {
      const headers = { "Cf-Access-Jwt-Assertion": token(service({ common_name: name })) };
      expect(await tierBody(worker, e.env, headers)).toEqual(PUBLIC_BODY);
      expect(await forwardedTiers(worker, e.env, headers)).toEqual(Array(5).fill(null));
    }
    const listed = levelsEnv({ PS_FULL_EMAILS: SERVICE });
    expect(await tierBody(worker, listed.env, { "Cf-Access-Jwt-Assertion": token(service()) })).toEqual(PUBLIC_BODY);
  });

  it("an admin cookie wins over the full level", async () => {
    const worker = await loadWorker();
    const e = levelsEnv();
    expect(await tierBody(worker, e.env, as(FULL, { cookie: adminCookie }))).toEqual({ tier: "admin", menu_max: 100, login: "access" });
  });

  it("the full level never opens the list of requested tickers (M2)", async () => {
    const worker = await loadWorker();
    const e = levelsEnv();
    const unknown = await get(worker, e.env, `${SITE}/api/no-such-path`, as(FULL));
    const list = await get(worker, e.env, `${SITE}/api/ticker-requests`, as(FULL, { "x-ps-tier": "admin" }));
    expect(list.status).toBe(404);
    expect(await list.text()).toBe(await unknown.text());
    expect((await get(worker, e.env, `${SITE}/api/ticker-requests`, as(FULL, { cookie: adminCookie }))).status).toBe(200);
  });

  it("no answer, upstream request or log line carries an address (M1)", async () => {
    const worker = await loadWorker();
    const e = levelsEnv();
    for (const [path, method] of [["/", "GET"], ["/api/tier", "GET"], ["/api/health", "GET"], ["/api/presets", "GET"], ["/api/ticker-requests", "GET"], ["/api/tensors", "POST"]]) {
      const res = await get(worker, e.env, SITE + path, as(FULL), method, method === "POST" ? "{}" : undefined);
      expect(`${[...res.headers].join()}${await res.text()}`, path).not.toMatch(/@|example\.org/);
    }
    expect(originCalls.length).toBe(2);
    for (const request of originCalls) expect([...request.headers].join()).not.toMatch(/@|example\.org/);
    expect(logs).toEqual([]);
  });

  it("while the login is off nobody is full, even with a valid token", async () => {
    const worker = await loadWorker();
    for (const login of ["off", undefined]) {
      const e = levelsEnv({ PS_LOGIN: login });
      const headers = as(FULL, { "x-ps-gate": SECRET });
      expect(await tierBody(worker, e.env, headers)).toEqual({ tier: "public", menu_max: 30 });
      expect(await forwardedTiers(worker, e.env, headers)).toEqual(Array(5).fill(null));
      expect(await share(worker, e.env, headers, 31)).toBe(400);
    }
  });
});

describe("PS_LOGIN off", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(NOW_MS);
  });

  it.each(["off", undefined, "1", "ACCESS", "access ", "worker"])("the preview gate of today runs and access is never consulted: %s", async (value) => {
    const worker = await loadWorker();
    const access = await import("../worker/access");
    const spy = vi.spyOn(access, "verifyAccess");
    // full Access settings and a valid assertion are present, and still play no part
    const e = loginEnv({ PS_LOGIN: value });
    const valid = { "Cf-Access-Jwt-Assertion": token(person()) };

    const bare = await get(worker, e.env, `${SITE}/`, valid);
    expect(bare.status).toBe(403);
    expect(await bare.text()).toContain("PortfolioSight is in private preview");
    const api = await get(worker, e.env, `${SITE}/api/presets`, valid);
    expect(api.status).toBe(403);
    expect(api.headers.get("x-ps-preview")).toBe("1");

    // the `?k=` link and the `ps_preview` cookie are retired (otp-login spec 4.6, 7 step 9): the preview page, no cookie, no redirect
    const keyed = await get(worker, e.env, `${SITE}/?k=${SECRET}&u=tsp`);
    expect(keyed.status).toBe(403);
    expect(await keyed.text()).toContain("PortfolioSight is in private preview");
    expect(keyed.headers.get("set-cookie")).toBeNull();
    expect(keyed.headers.get("location")).toBeNull();

    const gated = await get(worker, e.env, `${SITE}/?u=tsp`, { "x-ps-gate": SECRET });
    expect(gated.status).toBe(200);
    expect(await gated.text()).toBe(PAGE);
    expect(e.assetCalls).toEqual(["/?u=tsp"]);
    // the assets get the visitor's request as they do today
    expect(e.assetRequests[0].headers.get("x-ps-gate")).toBe(SECRET);

    expect(spy).not.toHaveBeenCalled();
    expect(fetchedUrls).toEqual([]);
    expect(logs).toEqual([]);
  });
});
