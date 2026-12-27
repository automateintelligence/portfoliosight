import { createHmac, timingSafeEqual as nodeTimingSafeEqual } from "node:crypto";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const SECRET = "unit-test-gate-value";
const SITE = "https://portfoliosight.ai";
const PAGE = "<!doctype html><title>site</title>SITE-PAGE";

type Compare = { a: number; b: number };
let compares: Compare[] = [];
let logs: string[] = [];

// The Workers primitive is absent in Node: a recording stand-in with the same contract
// (it throws when the two inputs differ in length).
function installTimingSafeEqual() {
  const bytes = (v: ArrayBuffer | ArrayBufferView) =>
    v instanceof ArrayBuffer ? Buffer.from(v) : Buffer.from(v.buffer, v.byteOffset, v.byteLength);
  Object.defineProperty(crypto.subtle, "timingSafeEqual", {
    configurable: true,
    writable: true,
    value: (a: ArrayBuffer | ArrayBufferView, b: ArrayBuffer | ArrayBufferView) => {
      const x = bytes(a);
      const y = bytes(b);
      compares.push({ a: x.byteLength, b: y.byteLength });
      if (x.byteLength !== y.byteLength) throw new TypeError("Input buffers must have the same byte length");
      return nodeTimingSafeEqual(x, y);
    },
  });
}

function makeEnv(overrides: Record<string, unknown> = {}) {
  const assetCalls: string[] = [];
  const dataGets: string[] = [];
  const env = {
    PS_GATE_SECRET: SECRET,
    PS_PRIVATE_PREVIEW: "1",
    API_ORIGIN: "https://api.portfoliosight.ai",
    DATA: {
      get: async (key: string) => {
        dataGets.push(key);
        return null;
      },
    },
    ASSETS: {
      fetch: async (request: Request) => {
        assetCalls.push(new URL(request.url).pathname + new URL(request.url).search);
        return new Response(PAGE, { headers: { "content-type": "text/html" } });
      },
    },
    ...overrides,
  };
  return { env, assetCalls, dataGets };
}

type Worker = { fetch(request: Request, env: unknown, ctx: unknown): Promise<Response> };
async function loadWorker(): Promise<Worker> {
  vi.resetModules();
  const mod = (await import("../worker/index")) as unknown as { default: Worker };
  return mod.default;
}
const ctx = { waitUntil: () => undefined, passThroughOnException: () => undefined, props: {} };
const get = (worker: Worker, env: unknown, url: string, headers: Record<string, string> = {}, method = "GET") =>
  worker.fetch(new Request(url, { method, headers, redirect: "manual" }), env, ctx);
const expectedCookie = (secret: string) => createHmac("sha256", secret).update("ps_preview").digest("hex");

describe("private preview gate", () => {
  beforeEach(() => {
    installTimingSafeEqual();
    compares = [];
    logs = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new Error("no network in unit tests");
      }),
    );
    for (const level of ["log", "info", "warn", "error", "debug"] as const) {
      vi.spyOn(console, level).mockImplementation((...args: unknown[]) => void logs.push(args.map(String).join(" ")));
    }
  });
  afterEach(() => {
    expect(logs.join("\n")).not.toContain(SECRET);
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("serves a self-contained 403 page with no data to a request without a credential", async () => {
    const worker = await loadWorker();
    for (const path of ["/", "/assets/app.js", "/api/presets", "/api/share"]) {
      const e = makeEnv();
      const res = await get(worker, e.env, SITE + path);
      const html = await res.text();
      expect(res.status, path).toBe(403);
      expect(res.headers.get("content-type"), path).toContain("text/html");
      expect(res.headers.get("cache-control"), path).toBe("no-store");
      expect(html).toContain("PortfolioSight is in private preview");
      // nothing is loaded from anywhere: no URL, no script, no stylesheet link, no image
      expect(html).not.toMatch(/https?:|\/\/|<script|<link|<img|src=|href=/i);
      expect(html).not.toContain("SITE-PAGE");
      expect(e.assetCalls).toEqual([]);
      expect(e.dataGets).toEqual([]);
    }
  });

  it("with PS_LOGIN off the key in the query is no credential: the preview page, no cookie, no redirect", async () => {
    const worker = await loadWorker();
    for (const url of [
      `${SITE}/?k=${SECRET}`,
      `${SITE}/?f=VTI:60,BND:40&k=${SECRET}&lb=5y`,
      `${SITE}/?%6B=${SECRET}&u=tsp`,
      `${SITE}/api/presets?k=${SECRET}`,
    ]) {
      const e = makeEnv({ PS_LOGIN: "off" });
      const res = await get(worker, e.env, url);
      const html = await res.text();
      expect(res.status, url).toBe(403);
      expect(html, url).toContain("PortfolioSight is in private preview");
      expect(html, url).not.toContain(SECRET);
      expect(res.headers.get("set-cookie"), url).toBeNull();
      expect(res.headers.get("location"), url).toBeNull();
      expect(e.assetCalls, url).toEqual([]);
      expect(e.dataGets, url).toEqual([]);
    }
  });

  it("with PS_LOGIN off a ps_preview cookie is no credential, not even one made for the current secret", async () => {
    const worker = await loadWorker();
    const cookie = expectedCookie(SECRET);
    for (const header of [`ps_preview=${cookie}`, `a=1; ps_preview=${cookie}; b=2`, `ps_preview=${SECRET}`]) {
      for (const path of ["/", "/?u=tsp", "/assets/app.js", "/api/presets", "/api/nope"]) {
        const e = makeEnv({ PS_LOGIN: "off" });
        const res = await get(worker, e.env, SITE + path, { cookie: header });
        expect(res.status, `${header} ${path}`).toBe(403);
        expect(await res.text()).toContain("PortfolioSight is in private preview");
        expect(res.headers.get("set-cookie"), `${header} ${path}`).toBeNull();
        expect(e.assetCalls, `${header} ${path}`).toEqual([]);
        expect(e.dataGets, `${header} ${path}`).toEqual([]);
      }
    }
  });

  it("a wrong key gets the 403 page and no cookie", async () => {
    const worker = await loadWorker();
    for (const k of ["wrong", "", `${SECRET}x`, SECRET.toUpperCase(), expectedCookie(SECRET)]) {
      const e = makeEnv();
      const res = await get(worker, e.env, `${SITE}/?k=${k}`);
      expect(res.status, k).toBe(403);
      expect(res.headers.get("set-cookie"), k).toBeNull();
      expect(res.headers.get("location"), k).toBeNull();
      expect(e.assetCalls).toEqual([]);
    }
  });

  it("the x-ps-gate header lets pages and API calls through, with PS_LOGIN off or unset", async () => {
    const worker = await loadWorker();
    for (const login of [undefined, "off"]) {
      const e = makeEnv({ PS_LOGIN: login });
      const page = await get(worker, e.env, `${SITE}/?u=tsp`, { "x-ps-gate": SECRET });
      expect(page.status, String(login)).toBe(200);
      expect(await page.text()).toBe(PAGE);
      expect(page.headers.get("set-cookie")).toBeNull();
      expect(e.assetCalls).toEqual(["/?u=tsp"]);
      const api = await get(worker, e.env, `${SITE}/api/nope`, { "x-ps-gate": SECRET });
      expect(api.status, String(login)).toBe(404);
    }
    // the key in the query changes nothing for a request that carries the header
    const e = makeEnv({ PS_LOGIN: "off" });
    const keyed = await get(worker, e.env, `${SITE}/?k=${SECRET}`, { "x-ps-gate": SECRET });
    expect(keyed.status).toBe(200);
    expect(keyed.headers.get("set-cookie")).toBeNull();
    expect(keyed.headers.get("location")).toBeNull();
    // the secret in a cookie value is no header, and the derived cookie value is no header value
    expect((await get(worker, e.env, `${SITE}/`, { "x-ps-gate": expectedCookie(SECRET) })).status).toBe(403);
    expect((await get(worker, e.env, `${SITE}/`, { "x-ps-gate": "" })).status).toBe(403);
  });

  it("a valid credential still passes when a wrong key is in the query", async () => {
    const worker = await loadWorker();
    const e = makeEnv();
    const res = await get(worker, e.env, `${SITE}/?k=wrong`, { "x-ps-gate": SECRET });
    expect(res.status).toBe(200);
    expect(res.headers.get("set-cookie")).toBeNull();
  });

  it("every comparison is constant-time over equal-length digests", async () => {
    const worker = await loadWorker();
    const attempts: Array<[string, Record<string, string>]> = [
      [`${SITE}/`, { "x-ps-gate": "w" }],
      [`${SITE}/`, { "x-ps-gate": "w".repeat(500) }],
      [`${SITE}/`, { "x-ps-gate": SECRET }],
    ];
    for (const [url, headers] of attempts) {
      const before = compares.length;
      await get(worker, makeEnv().env, url, headers);
      expect(compares.length, url).toBeGreaterThan(before);
    }
    // input length never reaches the primitive: both sides are always 32-byte digests
    for (const c of compares) expect(c).toEqual({ a: 32, b: 32 });
  });

  it("preview off passes every request through and ignores credentials", async () => {
    const worker = await loadWorker();
    const ignored: Array<Record<string, string>> = [{}, { "x-ps-gate": "wrong" }, { cookie: "ps_preview=wrong" }];
    for (const headers of ignored) {
      const e = makeEnv({ PS_PRIVATE_PREVIEW: "0" });
      const res = await get(worker, e.env, `${SITE}/`, headers);
      expect(res.status).toBe(200);
      expect(await res.text()).toBe(PAGE);
    }
    const e = makeEnv({ PS_PRIVATE_PREVIEW: "0" });
    const keyed = await get(worker, e.env, `${SITE}/?k=anything`);
    expect(keyed.status).toBe(200);
    expect(keyed.headers.get("set-cookie")).toBeNull();
  });

  it("fails closed: preview stays on unless the var is exactly 0, and an unset secret admits nobody", async () => {
    const worker = await loadWorker();
    for (const value of [undefined, "", "1", "true", "off", "00"]) {
      const e = makeEnv({ PS_PRIVATE_PREVIEW: value });
      expect((await get(worker, e.env, `${SITE}/`)).status, String(value)).toBe(403);
    }
    for (const secret of [undefined, ""]) {
      const e = makeEnv({ PS_GATE_SECRET: secret });
      const empty = createHmac("sha256", "").update("ps_preview").digest("hex");
      for (const [url, headers] of [
        [`${SITE}/`, { "x-ps-gate": "" }],
        [`${SITE}/?k=`, {}],
        [`${SITE}/?k=undefined`, {}],
        [`${SITE}/`, { "x-ps-gate": "undefined" }],
        [`${SITE}/`, { cookie: `ps_preview=${empty}` }],
        [`${SITE}/`, { cookie: "ps_preview=" }],
      ] as Array<[string, Record<string, string>]>) {
        const res = await get(worker, e.env, url, headers);
        expect(res.status, `${String(secret)} ${url}`).toBe(403);
        expect(res.headers.get("set-cookie")).toBeNull();
      }
      expect(e.assetCalls).toEqual([]);
    }
  });

  it("the gate applies to every method", async () => {
    const worker = await loadWorker();
    const e = makeEnv();
    for (const method of ["POST", "PUT", "DELETE", "HEAD", "OPTIONS"]) {
      const res = await get(worker, e.env, `${SITE}/api/tensors`, {}, method);
      expect(res.status, method).toBe(403);
    }
    expect(e.assetCalls).toEqual([]);
  });
});
