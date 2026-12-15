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
const NOW_MS = Date.UTC(2026, 11, 15, 12, 0, 0);
const NOW = Math.floor(NOW_MS / 1000);

type Pair = { publicKey: KeyObject; privateKey: KeyObject };
let MAIN: Pair;
let OTHER: Pair;

let logs: string[] = [];
let fetchedUrls: string[] = [];
let certsResponse: () => Response | Promise<Response>;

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
  return `${signingInput}.${b64u(sign("sha256", Buffer.from(signingInput), key))}`;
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
  certsResponse = certsJson();
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string | Request, init?: RequestInit) => {
      const request = new Request(input, init);
      fetchedUrls.push(request.url);
      if (request.url === CERTS_URL) return certsResponse();
      throw new Error("no network in unit tests");
    }),
  );
  for (const level of ["log", "info", "warn", "error", "debug"] as const) {
    vi.spyOn(console, level).mockImplementation((...args: unknown[]) => void logs.push(args.map(String).join(" ")));
  }
});

afterEach(() => {
  const all = logs.join("\n");
  for (const needle of [SECRET, "example.org", SERVICE, AUD]) expect(all).not.toContain(needle);
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("verifyAccess", () => {
  it("passes_a_valid_person_token", async () => {
    const { verifyAccess, CERTS_PATH } = await loadAccess();
    const verdict = await verifyAccess(withAssertion(token(person())), accessEnv(), deps());
    expect(verdict).toEqual({ ok: true, subject: "email" });
    expect(fetchedUrls).toEqual([`${ISSUER}${CERTS_PATH}`]);
  });

  it("passes_a_service_token", async () => {
    const { verifyAccess } = await loadAccess();
    expect(await verifyAccess(withAssertion(token(service())), accessEnv(), deps())).toEqual({ ok: true, subject: "common_name" });
  });

  it("accepts_aud_as_a_list_containing_ours", async () => {
    const { verifyAccess } = await loadAccess();
    const env = accessEnv();
    expect(await verifyAccess(withAssertion(token(person({ aud: ["other", AUD] }))), env, deps())).toEqual({ ok: true, subject: "email" });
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
    expect(await verifyAccess(withAssertion(token(person())), env, deps())).toEqual({ ok: true, subject: "email" });
    expect(fetchedUrls).toEqual([CERTS_URL]);
  });
});

describe("the certs cache", () => {
  const later = (ms: number) => deps(NOW_MS + ms);
  const longLived = (extra: Record<string, unknown> = {}) => person({ exp: NOW + 3600, ...extra });

  it("two_requests_one_fetch", async () => {
    const { verifyAccess } = await loadAccess();
    expect(await verifyAccess(withAssertion(token(person())), accessEnv(), deps())).toEqual({ ok: true, subject: "email" });
    expect(await verifyAccess(withAssertion(token(service())), accessEnv(), later(1000))).toEqual({ ok: true, subject: "common_name" });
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
    expect(await verifyAccess(rotated, accessEnv(), deps())).toEqual({ ok: true, subject: "email" });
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
    expect(await verifyAccess(t, accessEnv(), later(2000))).toEqual({ ok: true, subject: "email" });
    expect(certsFetches()).toBe(2);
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
