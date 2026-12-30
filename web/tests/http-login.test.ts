import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ChallengeError, fetchHealth, fetchPresets, fetchSymbols, fetchTier, getTensor, postShare, postTensor } from "../src/api/http";

// Tester login, the page side (otp-login spec 4.8, 6.2): an expired Access session answers a
// same-origin call with Cloudflare's 302 to its login. Sent with `redirect: "manual"`, that comes
// back as an `opaqueredirect` response, which the page treats like a challenge (reload at top
// level). A 401 `login_required` from the Worker is the same. A network failure stays one.

type Stub = () => Response | Promise<Response>;
let answer: Stub;
let inits: Array<RequestInit | undefined> = [];

const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
// What a browser hands back for a redirect under `redirect: "manual"`: type opaqueredirect, status 0.
function opaqueRedirect(): Response {
  const res = new Response(null, { status: 200 });
  Object.defineProperty(res, "type", { value: "opaqueredirect" });
  Object.defineProperty(res, "status", { value: 0 });
  Object.defineProperty(res, "ok", { value: false });
  return res;
}

beforeEach(() => {
  inits = [];
  answer = () => json(200, {});
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_input: string, init?: RequestInit) => {
      inits.push(init);
      return answer();
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

describe("the page and the login", () => {
  it("sends every API request with redirect: manual", async () => {
    const calls: Array<() => Promise<unknown>> = [
      () => fetchPresets(),
      () => fetchSymbols(),
      () => fetchTier(),
      () => fetchHealth(),
      () => postTensor("{}", "5y"),
      () => getTensor("/api/tensors/x", "5y"),
      () => postShare("a@b.c", "/"),
    ];
    for (const call of calls) await call().catch(() => undefined);
    expect(inits.length).toBe(calls.length);
    for (const init of inits) expect(init?.redirect).toBe("manual");
  });

  it("an opaque redirect is a challenge", async () => {
    answer = opaqueRedirect;
    await expect(fetchPresets()).rejects.toBeInstanceOf(ChallengeError);
    await expect(fetchTier()).rejects.toBeInstanceOf(ChallengeError);
    await expect(postShare("a@b.c", "/")).rejects.toBeInstanceOf(ChallengeError);
  });

  it("a 401 login_required is a challenge", async () => {
    answer = () => json(401, { error: { code: "login_required", message: "Sign in", details: null } });
    await expect(fetchPresets()).rejects.toBeInstanceOf(ChallengeError);
    await expect(fetchTier()).rejects.toBeInstanceOf(ChallengeError);
  });

  it.each([
    ["a 401 of another code", () => json(401, { error: { code: "unauthorized" } })],
    ["a 401 without a JSON body", () => new Response("no", { status: 401 })],
    ["a 503", () => json(503, { error: { code: "unavailable" } })],
    ["a 503 login_unavailable", () => json(503, { error: { code: "login_unavailable" } })],
  ])("%s is not a challenge", async (_name, stub) => {
    answer = stub;
    const err = await fetchPresets().catch((e: unknown) => e);
    expect(err).toBeInstanceOf(Error);
    expect(err).not.toBeInstanceOf(ChallengeError);
  });

  it("a rejected fetch stays a network failure: no reload", async () => {
    answer = () => {
      throw new TypeError("Failed to fetch");
    };
    const err = await fetchPresets().catch((e: unknown) => e);
    expect(err).toBeInstanceOf(TypeError);
    expect(err).not.toBeInstanceOf(ChallengeError);
  });

  it("fetchTier reads login, and an answer without it means off", async () => {
    answer = () => json(200, { tier: "public", menu_max: 30, login: "access" });
    expect(await fetchTier()).toEqual({ tier: "public", menuMax: 30, login: "access" });
    answer = () => json(200, { tier: "admin", menu_max: 100 });
    expect(await fetchTier()).toEqual({ tier: "admin", menuMax: 100, login: "off" });
    answer = () => json(200, { tier: "full", menu_max: 100, login: "access" });
    expect(await fetchTier()).toEqual({ tier: "full", menuMax: 100, login: "access" });
    answer = () => json(500, {});
    expect(await fetchTier()).toEqual({ tier: "public", menuMax: 30, login: "off" });
  });
});

describe("the page and a login with a mailed code (free login spec 5)", () => {
  const calls: [() => Promise<unknown>, string][] = [
    [() => fetchTier(), "/tier"],
    [() => postTensor("{}", "3y"), "/tensors"],
    [() => getTensor("/api/tensors/2026-12-29-1.0/0123456789abcdef/3y", "3y"), "/tensors/2026-12-29-1.0/0123456789abcdef/3y"],
    [() => postShare("ann@example.com", "https://portfoliosight.ai/"), "/share"],
  ];
  it.each([
    ["ps_free=1", "/free/api"],
    ["a=b; ps_free=1; c=d", "/free/api"],
    ["", "/api"],
    ["ps_free=", "/api"],
    ["ps_free=10; xps_free=1", "/api"],
  ])("with the cookies %j every call goes to %s", async (cookie, start) => {
    vi.stubGlobal("document", { cookie });
    for (const [call, path] of calls) {
      await call().catch(() => undefined);
      expect(vi.mocked(fetch).mock.lastCall?.[0]).toBe(start + path);
    }
  });
});
