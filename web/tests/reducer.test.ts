import fs from "node:fs";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { portfolioMath } from "../src/math/portfolio";
import { ceilingAt } from "../src/math/view";
import { parseTensor, postTensor } from "../src/api/client";
import { plain } from "../src/copy";
import { createStore, currentMix, type Store } from "../src/state/store";
import { decode } from "../src/state/url";

const RAW = JSON.parse(fs.readFileSync(path.resolve(process.cwd(), "fixtures/guide2017_5y.json"), "utf8"));
const TENSOR = parseTensor(structuredClone(RAW));
const G = RAW.generation as string;
const H1 = RAW.universe.hash as string;
const H2 = "00000000000000aa";
const H3 = "00000000000000bb";
const IDS: string[] = RAW.universe.funds.map((f: { id: string }) => f.id);
const LBS = ["1y", "2y", "3y", "5y", "10y", "ew"];
const DOMAIN = portfolioMath(TENSOR).riskSliderDomain();

type Call = { method: string; path: string; body: string | null };
let calls: Call[] = [];
let replaced: string[] = [];
let health: () => Response;
let tensorRoute: (call: Call) => Response | Promise<Response>;
let tierRoute: () => Response | Promise<Response>;
let tickerRoute: () => Response | Promise<Response>;
let presetsAsof = RAW.asof as string;

const json = (status: number, body: unknown, headers: Record<string, string> = {}) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json", ...headers } });
const lookbacks = (hash: string) => Object.fromEntries(LBS.map((lb) => [lb, { status: "ready", url: `/api/tensors/${G}/${hash}/${lb}` }]));
const allocation = Object.fromEntries(IDS.slice(0, 6).map((id, i) => [id, 1000 * (i + 1)]));
// A preset that declares its own limits (as fractions) and a starting mix in percent.
const limitedFunds = IDS.slice(0, 6);
const limitedCaps = limitedFunds.map((id, i) => ({ id, min: null, max: i < 4 ? 0.4 : 0.1 }));
const limitedMix = Object.fromEntries(limitedFunds.map((id, i) => [id, i < 4 ? 16.67 : 16.66]));
const presetsBody = () => ({
  generation: G,
  asof: presetsAsof,
  presets: [
    { id: "guide2017", name: "Example Portfolio", hash: H1, funds: RAW.universe.funds.map((f: { id: string; name: string }) => ({ id: f.id, name: f.name })), allocation, allocation_unit: "$", lookbacks: lookbacks(H1) },
    { id: "tsp", name: "TSP (G, F, C, S, I)", hash: H2, funds: RAW.universe.funds.slice(0, 5).map((f: { id: string; name: string }) => ({ id: f.id, name: f.name })), allocation: null, allocation_unit: null, lookbacks: lookbacks(H2) },
    { id: "research2003", name: "Example Portfolio 2", hash: H3, funds: limitedFunds.map((id) => ({ id, name: id })), caps: limitedCaps, allocation: limitedMix, allocation_unit: "%", lookbacks: lookbacks(H3) },
  ],
});
const tensorFor = (lookback: string, patch: (t: typeof RAW) => void = () => undefined) => {
  const t = structuredClone(RAW);
  t.lookback.id = lookback;
  patch(t);
  return t;
};

async function flush() {
  for (let i = 0; i < 12; i++) await new Promise((resolve) => setImmediate(resolve));
}
async function advance(ms: number) {
  for (let done = 0; done < ms; done += 250) {
    await vi.advanceTimersByTimeAsync(250);
    await flush();
  }
}
async function boot(search: string): Promise<Store> {
  const store = createStore({ search });
  store.dispatch({ type: "start" });
  await flush();
  await advance(500);
  return store;
}
const tensorCalls = () => calls.filter((c) => c.path.startsWith("/api/tensors"));

beforeEach(() => {
  calls = [];
  replaced = [];
  presetsAsof = RAW.asof;
  health = () => json(200, { asof: RAW.asof, asof_trading_days_behind: 0 });
  tierRoute = () => json(404, {});
  tickerRoute = () => new Response(null, { status: 204 });
  tensorRoute = (call) => (call.method === "POST" ? json(200, { status: "ready", url: `/api/tensors/${G}/${H1}/${JSON.parse(call.body as string).lookback}` }) : json(200, tensorFor(call.path.split("/").pop() as string)));
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"] });
  vi.setSystemTime(new Date(`${RAW.asof}T20:00:00Z`));
  vi.stubGlobal("fetch", async (input: string, init?: RequestInit) => {
    const url = new URL(input, "https://portfoliosight.ai");
    const call = { method: (init?.method ?? "GET").toUpperCase(), path: url.pathname, body: typeof init?.body === "string" ? init.body : null };
    calls.push(call);
    if (url.pathname === "/api/presets") return json(200, presetsBody(), { "x-ps-preview": "1" });
    if (url.pathname === "/api/symbols") return json(200, { symbols: IDS.map((id) => ({ id, name: id })) });
    if (url.pathname === "/api/health") return health();
    if (url.pathname === "/api/tier") return tierRoute();
    if (url.pathname === "/api/ticker-requests") return tickerRoute();
    if (url.pathname.startsWith("/api/tensors")) return tensorRoute(call);
    return json(404, {});
  });
  vi.stubGlobal("history", { state: null, replaceState: (_s: unknown, _t: unknown, url: string) => void replaced.push(String(url)) });
  vi.stubGlobal("location", { pathname: "/", search: "", reload: vi.fn() });
  const memory = new Map<string, string>();
  vi.stubGlobal("localStorage", { getItem: (k: string) => memory.get(k) ?? null, setItem: (k: string, v: string) => void memory.set(k, v) });
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("store: default view", () => {
  it("with no query loads the first preset's declared 5y tensor and nothing else", async () => {
    const store = await boot("");
    const s = store.getState();
    expect(s.build.status).toBe("ready");
    expect(s.preset).toBe("guide2017");
    expect(s.unit).toBe("usd");
    expect(s.rows.length).toBe(IDS.length);
    expect(tensorCalls().map((c) => `${c.method} ${c.path}`)).toEqual([`GET /api/tensors/${G}/${H1}/5y`]);
    expect(s.previewOn).toBe(true);
  });

  it("starts where the ceiling equals the entered mix's risk, and a URL r wins over that", async () => {
    const store = await boot("");
    const s = store.getState();
    const mix = currentMix(s, TENSOR);
    expect(mix.weights).not.toBeNull();
    const sigma = portfolioMath(TENSOR).stats(mix.weights as number[]).sigma;
    const want = Math.min(DOMAIN.s_max, Math.max(DOMAIN.s_safe, s.s));
    expect(s.s).toBe(want);
    if (sigma > ceilingAt(TENSOR, DOMAIN.s_safe) && sigma < ceilingAt(TENSOR, DOMAIN.s_max)) expect(ceilingAt(TENSOR, s.s)).toBeCloseTo(sigma, 12);
    expect(s.t, "the page opens on the best-return mix (owner direction 2026-11-11)").toBe(0);

    const withR = await boot("?u=guide2017&r=30.5&d=0.25");
    expect(withR.getState().s).toBe(30.5);
    expect(withR.getState().t).toBe(0.25);
  });

  it("without an allocation starts at the middle of the domain", async () => {
    const store = await boot("?u=tsp");
    expect(store.getState().s).toBeCloseTo((DOMAIN.s_safe + DOMAIN.s_max) / 2, 12);
    expect(currentMix(store.getState(), TENSOR).status).toBe("empty");
  });

  it("writes the view to the address after it loads, with only spec 8.1 keys", async () => {
    await boot("");
    expect(replaced.length).toBeGreaterThanOrEqual(1);
    const last = new URL(replaced[replaced.length - 1], "https://portfoliosight.ai");
    const state = decode(last.search);
    expect(state.preset).toBe("guide2017");
    expect(state.unit).toBe("usd");
    expect(state.d).toBe(0);
    expect(state.theme).toBe("ks-dark");
    expect(typeof state.r).toBe("number");
  });
});

describe("store: transitions", () => {
  it("a position outside the tensor's domain is clamped and the diversification position returns to the best-return mix", async () => {
    expect(DOMAIN.s_safe).toBeGreaterThan(0.1);
    const outside = await boot("?u=guide2017&r=0.1&d=0.5");
    expect(outside.getState().s).toBe(DOMAIN.s_safe);
    expect(outside.getState().t).toBe(0);
    const above = await boot("?u=guide2017&r=99&d=0.5");
    expect(above.getState().s).toBe(DOMAIN.s_max);
    expect(above.getState().t).toBe(0);
    // inside the domain both are kept; a lookback switch keeps the risk and returns to the best-return mix
    const inside = await boot("?u=guide2017&r=20&d=0.5");
    expect(inside.getState().t).toBe(0.5);
    inside.dispatch({ type: "setLookback", lookback: "1y" });
    await flush();
    await advance(500);
    expect(inside.getState().lookback).toBe("1y");
    expect(inside.getState().tensor!.lookback.id).toBe("1y");
    expect(inside.getState().s).toBe(20);
    expect(inside.getState().t).toBe(0);
  });

  it("a link without d, or with the old d=auto, opens on the best-return mix; an explicit d is kept (owner direction 2026-11-11)", async () => {
    for (const search of ["?u=guide2017&r=30.5", "?u=guide2017&r=30.5&d=auto"]) {
      expect((await boot(search)).getState().t, search).toBe(0);
    }
    expect((await boot("?u=guide2017&r=30.5&d=0.25")).getState().t).toBe(0.25);
  });

  it("a new limit returns to the best-return mix (owner direction 2026-12-30)", async () => {
    const store = await boot("?u=guide2017&r=20&d=0.4");
    store.dispatch({ type: "setCaps", caps: [{ id: store.getState().rows[0].id, min: null, max: 30 }] });
    expect(store.getState().t, "the chart on screen keeps its mix while the new one loads").toBe(0.4);
    await flush();
    await advance(500);
    expect(store.getState().build.status).toBe("ready");
    expect(store.getState().t).toBe(0);
  });

  it("every move of the risk returns to the best-return mix; only the diversification slider leaves it (owner direction 2026-12-30)", async () => {
    const store = await boot("?u=guide2017&r=20&d=0.4");
    store.dispatch({ type: "riskSlider", s: 25 });
    expect(store.getState()).toMatchObject({ s: 25, t: 0 });
    store.dispatch({ type: "divSlider", t: 0.7 });
    expect(store.getState().t).toBe(0.7);
    store.dispatch({ type: "divSlider", t: 0 });
    expect(store.getState().t).toBe(0);
    // there is no separate "back to Optimized" action (owner direction 2026-11-11)
    store.dispatch({ type: "divSlider", t: 0.5 });
    store.dispatch({ type: "resetDiv" } as never);
    expect(store.getState().t, "an unknown action changes nothing").toBe(0.5);
  });

  it("choosing another portfolio starts again on the best-return mix", async () => {
    const store = await boot("?u=guide2017&r=20&d=0.4");
    store.dispatch({ type: "selectPreset", id: "tsp" });
    await flush();
    expect(store.getState().preset).toBe("tsp");
    expect(store.getState().t).toBe(0);
  });

  it("a 422 for one window marks only that window and keeps the view", async () => {
    const store = await boot("?f=" + IDS.slice(0, 3).join(","));
    const before = store.getState().tensor;
    tensorRoute = (call) =>
      call.method === "POST" && JSON.parse(call.body as string).lookback === "10y"
        ? json(422, { error: { code: "invalid_request", message: "x", details: { reason: "not enough shared history" } } })
        : call.method === "POST"
          ? json(200, { status: "ready", url: `/api/tensors/${G}/${H1}/${JSON.parse(call.body as string).lookback}` })
          : json(200, tensorFor(call.path.split("/").pop() as string));
    store.dispatch({ type: "setLookback", lookback: "10y" });
    await flush();
    let s = store.getState();
    expect(s.unavailable).toEqual({ "10y": "not enough shared history" });
    expect(s.lookback).toBe("5y");
    expect(s.tensor).toBe(before);
    expect(s.build.status).toBe("ready");
    const n = calls.length;
    store.dispatch({ type: "setLookback", lookback: "10y" });
    await flush();
    expect(calls.length, "an unavailable window is not requested again").toBe(n);
    store.dispatch({ type: "setLookback", lookback: "1y" });
    await flush();
    await advance(500);
    s = store.getState();
    expect(s.lookback).toBe("1y");
    expect(s.tensor!.lookback.id).toBe("1y");
  });

  it("generation_gone ends the build at once with the server's code", async () => {
    tensorRoute = () => json(409, { status: "failed", error: "generation_gone", attempts: 1, retry: false });
    const store = await boot("?f=" + IDS.slice(0, 2).join(","));
    expect(store.getState().build).toMatchObject({ status: "build-failed-final", error: "generation_gone" });
    const n = calls.length;
    store.dispatch({ type: "retryBuild" });
    await flush();
    expect(calls.length).toBe(n);
  });

  it("unknown symbols are named and nothing is drawn for them", async () => {
    tensorRoute = () => json(400, { error: { code: "unknown_symbols", message: "unknown", details: { symbols: ["QQQQ"] } } });
    const store = await boot("?f=" + IDS.slice(0, 2).join(","));
    expect(store.getState().menuError).toContain("QQQQ");
    expect(store.getState().tensor).toBeNull();
  });

  it("every fund of the menu is sent; the service decides which it cannot use", async () => {
    await boot("?f=" + [IDS[0], IDS[1], "FIENX"].join(","));
    const body = JSON.parse(calls.find((c) => c.method === "POST")!.body as string);
    expect(body.funds.map((f: { id: string }) => f.id)).toEqual([IDS[0], IDS[1], "FIENX"]);
  });

  it("a window the service reports as unavailable (409 on the poll) is disabled and the view carries on", async () => {
    const store = await boot("?f=" + IDS.slice(0, 3).join(","));
    const before = store.getState().tensor;
    const gone = { status: "failed", error: "window_unavailable", attempts: 1, retry: false, details: { lookback: "10y", reason: "not enough shared history", rows: 40 } };
    tensorRoute = (call) => {
      const lb = call.method === "POST" ? JSON.parse(call.body as string).lookback : (call.path.split("/").pop() as string);
      if (lb !== "10y") return call.method === "POST" ? json(200, { status: "ready", url: `/api/tensors/${G}/${H1}/${lb}` }) : json(200, tensorFor(lb));
      return call.method === "POST" ? json(202, { status: "queued", generation: G, hash: H1, position: 1, eta_s: 30 }) : json(409, gone);
    };
    store.dispatch({ type: "setLookback", lookback: "10y" });
    await flush();
    expect(store.getState().build.status).toBe("building");
    await advance(2500);
    const s = store.getState();
    expect(s.unavailable).toEqual({ "10y": "not enough shared history" });
    expect(s.lookback).toBe("5y");
    expect(s.tensor).toBe(before);
    expect(s.build.status).toBe("ready");
    expect(vi.getTimerCount(), "no poll is left running").toBe(0);
    store.dispatch({ type: "setLookback", lookback: "2y" });
    await flush();
    await advance(500);
    expect(store.getState().tensor!.lookback.id).toBe("2y");
  });

  it("limits that cannot be met keep the view and say so, without a retry prompt", async () => {
    const store = await boot("");
    const before = store.getState().tensor;
    tensorRoute = () => json(409, { status: "failed", error: "caps_infeasible", attempts: 1, retry: false, details: null });
    store.dispatch({ type: "setCaps", caps: [{ id: IDS[0], min: 90, max: null }] });
    await flush();
    await advance(500);
    expect(store.getState().build.status).toBe("ready");
    expect(store.getState().menuError).toContain("limits");
    expect(store.getState().tensor).toBe(before);
  });

  it("limits that cannot be met for a newly chosen window leave the shown window selected", async () => {
    const store = await boot("?f=" + IDS.slice(0, 3).join(",") + "&c=" + IDS[0] + "::50");
    tensorRoute = () => json(409, { status: "failed", error: "caps_infeasible", attempts: 1, retry: false, details: null });
    store.dispatch({ type: "setLookback", lookback: "10y" });
    await flush();
    await advance(500);
    expect(store.getState().lookback).toBe("5y");
    expect(store.getState().tensor!.lookback.id).toBe("5y");
    expect(decode(new URL(replaced[replaced.length - 1], "https://portfoliosight.ai").search).lookback).toBe("5y");
  });

  it("an explicit percent unit on a dollar preset reopens in percent", async () => {
    const store = await boot("?u=guide2017&unit=pct");
    expect(store.getState().unit).toBe("pct");
    const search = new URL(replaced[replaced.length - 1], "https://portfoliosight.ai").search;
    expect((await boot(search)).getState().unit).toBe("pct");
  });

  it("a challenge reported by another request writes the address once and reloads once", async () => {
    const store = await boot("");
    await advance(500);
    const writes = replaced.length;
    store.dispatch({ type: "challenged" });
    store.dispatch({ type: "challenged" });
    expect(replaced.length).toBe(writes + 1);
    expect((location.reload as ReturnType<typeof vi.fn>).mock.calls.length).toBe(1);
  });

  it("percentages at the edge of the 100% rule give a mix, as the Funds table says they do", () => {
    const rows = [
      { id: IDS[0], name: "a", amount: 49.98 },
      { id: IDS[1], name: "b", amount: 49.97 },
    ];
    expect(currentMix({ rows, unit: "pct" }, TENSOR).status).toBe("ok");
    expect(currentMix({ rows: [rows[0], { ...rows[1], amount: 49.9 }], unit: "pct" }, TENSOR).status).toBe("invalid_total");
  });

  it("a window the presets body declares unavailable settles the build status even mid-load", async () => {
    const body = presetsBody();
    (body.presets[0].lookbacks as Record<string, { status: string; url?: string }>)["10y"] = { status: "unavailable" };
    const realFetch = globalThis.fetch;
    vi.stubGlobal("fetch", async (input: string, init?: RequestInit) => (input === "/api/presets" ? json(200, body) : realFetch(input, init)));
    const store = await boot("");
    tensorRoute = (call) => (call.method === "GET" ? json(202, { status: "building", generation: G, hash: H1, position: 0, eta_s: 5 }) : json(500, {}));
    store.dispatch({ type: "setLookback", lookback: "1y" });
    await flush();
    expect(store.getState().build.status).toBe("building");
    store.dispatch({ type: "setLookback", lookback: "10y" });
    await flush();
    await advance(5000);
    expect(store.getState().build.status).toBe("ready");
    expect(store.getState().unavailable["10y"]).toBe("not enough shared history");
    expect(vi.getTimerCount()).toBe(0);
  });

  it("before the first generation the store reports that data is not loaded yet", async () => {
    vi.stubGlobal("fetch", async (input: string) =>
      input === "/api/health"
        ? json(200, { status: "initializing", generation: null, asof: null, asof_trading_days_behind: null })
        : json(503, { error: { code: "no_generation", message: "No generation has been published yet.", details: null } }),
    );
    const store = await boot("");
    expect(store.getState().loadError).toContain("not loaded yet");
    expect(store.getState().build.status).toBe("idle");
    expect(store.getState().staleness).toBeNull();
  });

  it("a cap edit posts the policy as fractions, and a reset posts the all-default policy", async () => {
    const store = await boot("");
    store.dispatch({ type: "setCaps", caps: [{ id: IDS[0], min: null, max: 10 }] });
    await flush();
    await advance(500);
    let post = JSON.parse(calls.filter((c) => c.method === "POST").pop()!.body as string);
    expect(post.funds.find((f: { id: string }) => f.id === IDS[0])).toEqual({ id: IDS[0], min: null, max: 0.1 });
    store.dispatch({ type: "setCaps", caps: [] });
    await flush();
    await advance(500);
    post = JSON.parse(calls.filter((c) => c.method === "POST").pop()!.body as string);
    expect(post.funds.every((f: { min: unknown; max: unknown }) => f.min === null && f.max === null)).toBe(true);
    expect(calls.filter((c) => c.method === "POST").length).toBe(2);
  });

  it("editing an amount turns a preset into a custom menu without a request", async () => {
    const store = await boot("");
    const n = calls.length;
    store.dispatch({ type: "setAmount", id: IDS[0], amount: 5 });
    await advance(500);
    expect(calls.length).toBe(n);
    expect(store.getState().preset).toBeNull();
    const state = decode(new URL(replaced[replaced.length - 1], "https://portfoliosight.ai").search);
    expect(state.funds.find((f) => f.id === IDS[0])?.amount).toBe(5);
  });

  it("ghosts load only when asked, toggle both ways, and the primary window is never its own ghost", async () => {
    const store = await boot("?u=guide2017&g=1y");
    expect(tensorCalls().length).toBe(1);
    store.dispatch({ type: "loadGhosts" });
    await flush();
    expect(Object.keys(store.getState().ghostTensors)).toEqual(["1y"]);
    store.dispatch({ type: "toggleGhost", lookback: "1y" });
    expect(store.getState().ghosts).toEqual([]);
    store.dispatch({ type: "toggleGhost", lookback: "5y" });
    expect(store.getState().ghosts).toEqual([]);
  });

  it("a ghost that is still building is polled until its tensor arrives", async () => {
    const store = await boot("?f=" + IDS.slice(0, 3).join(","));
    let polls = 0;
    tensorRoute = (call) => {
      if (call.method === "POST") return json(202, { status: "queued", generation: G, hash: H1, position: 1, eta_s: 4 });
      polls += 1;
      return polls < 2 ? json(202, { status: "building", generation: G, hash: H1, position: 0, eta_s: 2 }) : json(200, tensorFor("1y"));
    };
    store.dispatch({ type: "toggleGhost", lookback: "1y" });
    await flush();
    expect(store.getState().ghosts).toEqual(["1y"]);
    expect(store.getState().ghostTensors["1y"]).toBeUndefined();
    await advance(4500);
    expect(polls).toBe(2);
    expect(store.getState().ghostTensors["1y"]?.lookback.id).toBe("1y");
    expect(vi.getTimerCount()).toBe(0);
  });

  it("switching a dollar preset to percent stays percent after a reload of its address", async () => {
    const store = await boot("");
    store.dispatch({ type: "setUnit", unit: "pct" });
    await advance(500);
    const search = new URL(replaced[replaced.length - 1], "https://portfoliosight.ai").search;
    const again = await boot(search);
    expect(again.getState().unit).toBe("pct");
    expect(again.getState().rows.find((r) => r.id === IDS[0])?.amount).toBe(1000);
    // shares survive as a preset, because the address carries unit=shares
    const shares = await boot("");
    shares.dispatch({ type: "setUnit", unit: "shares" });
    expect(shares.getState().preset).toBe("guide2017");
  });

  it("the no-limits line is on by default and the address stays silent; turning it off writes nl=0, turning it on takes the key away, and a link with nl=0 opens with it off", async () => {
    const store = await boot("");
    expect(store.getState().noLimitsLine).toBe(true);
    store.dispatch({ type: "flushUrl" });
    expect(replaced[replaced.length - 1]).not.toMatch(/nl=/);
    const fetches = tensorCalls().length;
    store.dispatch({ type: "setNoLimitsLine", show: false });
    expect(store.getState().noLimitsLine).toBe(false);
    store.dispatch({ type: "flushUrl" });
    expect(new URLSearchParams(replaced[replaced.length - 1].split("?")[1]).get("nl")).toBe("0");
    expect(tensorCalls().length, "a drawing choice asks the service for nothing").toBe(fetches);
    store.dispatch({ type: "setNoLimitsLine", show: true });
    store.dispatch({ type: "flushUrl" });
    expect(replaced[replaced.length - 1]).not.toMatch(/nl=/);
    const again = await boot("?nl=0");
    expect(again.getState().noLimitsLine).toBe(false);
    // a choice made before a new menu is loaded survives it
    again.dispatch({ type: "selectPreset", id: "tsp" });
    await flush();
    await advance(500);
    expect(again.getState().noLimitsLine).toBe(false);
  });

  it("theme and details are kept and stored", async () => {
    const store = await boot("?t=hud&x=1");
    expect(store.getState().theme).toBe("hud");
    expect(store.getState().details).toBe(true);
    store.dispatch({ type: "setTheme", theme: "light" });
    expect(localStorage.getItem("ps.theme")).toBe("light");
    const again = createStore({ search: "" });
    expect(again.getState().theme).toBe("light");
  });
});

describe("store: a preset that declares its own limits", () => {
  const OWN = limitedCaps.map((c) => ({ id: c.id, min: null, max: c.max * 100 }));
  const lastSearch = () => new URL(replaced[replaced.length - 1], "https://portfoliosight.ai").search;
  const posts = () => tensorCalls().filter((c) => c.method === "POST");
  const settle = async () => {
    await flush();
    await advance(500);
  };

  it("opens with its limits in place and its starting mix in percent, loads its declared tensor and keeps the limits out of the address", async () => {
    const store = await boot("?u=research2003");
    const s = store.getState();
    expect(s.preset).toBe("research2003");
    expect(s.unit).toBe("pct");
    expect(s.rows.map((r) => r.amount)).toEqual(limitedFunds.map((id) => limitedMix[id]));
    expect(s.caps).toEqual(OWN);
    expect(tensorCalls().map((c) => `${c.method} ${c.path}`)).toEqual([`GET /api/tensors/${G}/${H3}/5y`]);
    const state = decode(lastSearch());
    expect(state.preset).toBe("research2003");
    expect(state.caps).toEqual([]);
    expect(state.funds).toEqual([]);
  });

  it("choosing it from the menu puts its limits in place, and choosing another preset takes them away", async () => {
    const store = await boot("");
    expect(store.getState().caps).toEqual([]);
    calls = [];
    store.dispatch({ type: "selectPreset", id: "research2003" });
    await settle();
    expect(store.getState().caps).toEqual(OWN);
    expect(tensorCalls().map((c) => `${c.method} ${c.path}`)).toEqual([`GET /api/tensors/${G}/${H3}/5y`]);
    store.dispatch({ type: "selectPreset", id: "tsp" });
    await settle();
    expect(store.getState().caps).toEqual([]);
    expect(posts()).toEqual([]);
  });

  it("an edited limit is posted with all of the menu's limits and travels in the address, and the address reopens it", async () => {
    const store = await boot("?u=research2003");
    const edited = [{ id: IDS[0], min: null, max: 30 }, ...OWN.slice(1)];
    store.dispatch({ type: "setCaps", caps: edited });
    await settle();
    const body = JSON.parse(posts().pop()!.body as string);
    expect(body.funds).toEqual(limitedFunds.map((id, i) => ({ id, min: null, max: i === 0 ? 0.3 : i < 4 ? 0.4 : 0.1 })));
    expect(store.getState().preset).toBe("research2003");
    const search = lastSearch();
    const state = decode(search);
    expect(state.preset).toBe("research2003");
    expect(state.caps).toEqual(edited);
    calls = [];
    const again = await boot(search);
    expect(again.getState().preset).toBe("research2003");
    expect(again.getState().caps).toEqual(edited);
    expect(JSON.parse(posts()[0].body as string).funds[0]).toEqual({ id: IDS[0], min: null, max: 0.3 });
  });

  it("limits put back to the preset's own are the preset again: a clean address and no limits in the link", async () => {
    const store = await boot("?u=research2003");
    store.dispatch({ type: "setCaps", caps: [{ id: IDS[0], min: null, max: 30 }, ...OWN.slice(1)] });
    await settle();
    store.dispatch({ type: "setCaps", caps: OWN });
    await settle();
    expect(store.getState().preset).toBe("research2003");
    expect(decode(lastSearch()).caps).toEqual([]);
    // the request it sent names the preset's own key: the same policy the nightly built
    const body = JSON.parse(posts().pop()!.body as string);
    expect(body.funds.map((f: { max: number }) => f.max)).toEqual(limitedCaps.map((c) => c.max));
  });

  it("the order of the limits does not make a menu another one", async () => {
    const store = await boot("?u=research2003");
    store.dispatch({ type: "setCaps", caps: [...OWN].reverse() });
    await settle();
    expect(store.getState().preset).toBe("research2003");
    expect(posts()).toEqual([]);
    expect(decode(lastSearch()).caps).toEqual([]);
  });

  it("every limit back at the default rule is a custom menu, because an address without limits would mean the preset's", async () => {
    const store = await boot("?u=research2003");
    store.dispatch({ type: "setCaps", caps: [] });
    await settle();
    const s = store.getState();
    expect(s.preset).toBeNull();
    expect(s.caps).toEqual([]);
    expect(s.rows.map((r) => r.id)).toEqual(limitedFunds);
    const state = decode(lastSearch());
    expect(state.preset).toBeNull();
    expect(state.funds.map((f) => f.id)).toEqual(limitedFunds);
    expect(state.caps).toEqual([]);
    expect(JSON.parse(posts().pop()!.body as string).funds.every((f: { min: unknown; max: unknown }) => f.min === null && f.max === null)).toBe(true);
  });

  it("a preset without limits still treats an empty set of limits as itself", async () => {
    const store = await boot("?u=tsp");
    store.dispatch({ type: "setCaps", caps: [{ id: IDS[0], min: null, max: 30 }] });
    await settle();
    store.dispatch({ type: "setCaps", caps: [] });
    await settle();
    expect(store.getState().preset).toBe("tsp");
    expect(decode(lastSearch()).preset).toBe("tsp");
  });
});

describe("store: menu size by access tier (engines spec 6.2)", () => {
  const link = (n: number) => `?f=${Array.from({ length: n }, (_, i) => `${IDS[i % IDS.length]}${i < IDS.length ? "" : `X${i}`}`).join(",")}&lb=5y&r=20&d=0.3`;
  const posted = () => tensorCalls().filter((c) => c.method === "POST").map((c) => (JSON.parse(c.body as string) as { funds: unknown[] }).funds.length);
  const admin = () => json(200, { tier: "admin", menu_max: 100 });

  it("is public with 30 funds until /api/tier says otherwise, and whenever it cannot answer", async () => {
    const store = await boot("");
    expect(store.getState().tier).toEqual({ tier: "public", menuMax: 30, login: "off" });
    tierRoute = () => json(200, { tier: "admin", menu_max: "lots" });
    expect((await boot("")).getState().tier).toEqual({ tier: "public", menuMax: 30, login: "off" });
    tierRoute = admin;
    expect((await boot("")).getState().tier).toEqual({ tier: "admin", menuMax: 100, login: "off" });
  });

  it("keeps the tester login's state that /api/tier reports (otp-login spec 4.8)", async () => {
    tierRoute = () => json(200, { tier: "public", menu_max: 30, login: "access" });
    expect((await boot("")).getState().tier).toEqual({ tier: "public", menuMax: 30, login: "access" });
  });

  it("a public visitor's link with 31 funds is refused whole: the default view and the message, no request for it", async () => {
    const store = await boot(link(31));
    const s = store.getState();
    expect(s.linkError).toBe("This portfolio has more funds than this site allows (30).");
    expect(posted()).toEqual([]);
    expect(s.preset).toBe("guide2017");
    expect(s.rows.length).toBe(IDS.length);
    expect(s.build.status).toBe("ready");
    expect(tensorCalls().map((c) => `${c.method} ${c.path}`)).toEqual([`GET /api/tensors/${G}/${H1}/5y`]);
    // the refused link's position is not carried over to the default view
    expect(s.t).toBe(0);
    // choosing a menu clears the message
    store.dispatch({ type: "selectPreset", id: "tsp" });
    await flush();
    expect(store.getState().linkError).toBeNull();
  });

  it("a link with 30 funds opens for a public visitor", async () => {
    const store = await boot(link(30));
    expect(store.getState().linkError).toBeNull();
    expect(posted()).toEqual([30]);
  });

  it("an admin opens a 31- and a 100-fund link, and a 101-fund link is refused with the admin limit", async () => {
    tierRoute = admin;
    expect((await boot(link(31))).getState().linkError).toBeNull();
    expect((await boot(link(100))).getState().linkError).toBeNull();
    expect(posted()).toEqual([31, 100]);
    const refused = await boot(link(101));
    expect(refused.getState().linkError).toBe("This portfolio has more funds than this site allows (100).");
    expect(posted()).toEqual([31, 100]);
  });

  it("a menu over the tier's limit is never sent, and is not cut down either", async () => {
    const store = await boot("");
    const rows = (n: number) => Array.from({ length: n }, (_, i) => ({ id: `F${i}`, name: `F${i}`, amount: null }));
    store.dispatch({ type: "useMenu", rows: rows(31) });
    await flush();
    expect(posted()).toEqual([]);
    store.dispatch({ type: "useMenu", rows: rows(30) });
    await flush();
    expect(posted()).toEqual([30]);
  });
});

describe("store: staleness (expectation F13)", () => {
  it("is set when health reports two or more trading days behind, and clear otherwise", async () => {
    health = () => json(200, { asof: "2026-10-07", asof_trading_days_behind: 3 });
    expect((await boot("")).getState().staleness).toEqual({ asof: "2026-10-07" });
    health = () => json(200, { asof: RAW.asof, asof_trading_days_behind: 1 });
    expect((await boot("")).getState().staleness).toBeNull();
  });

  it("falls back to the age of the presets date when health is unreachable", async () => {
    health = () => json(503, {});
    presetsAsof = "2026-10-01";
    expect((await boot("")).getState().staleness).toEqual({ asof: "2026-10-01" });
    presetsAsof = RAW.asof;
    expect((await boot("")).getState().staleness).toBeNull();
  });
});

describe("store: a fund list from a CSV file", () => {
  const FUNDS = TENSOR.universe.funds;
  const [A, B, C] = FUNDS;
  const row = (id: string, amount: number | null) => ({ id, name: id, amount });
  const report = (patch: Partial<NonNullable<ReturnType<Store["getState"]>["upload"]>> = {}) => ({ error: null, skipped: [], notes: [], pending: [], menu: [], ...patch });
  const posts = () => calls.filter((c) => c.method === "POST" && c.path.startsWith("/api/tensors"));

  it("carries the unit with the menu, in one step, and recalculates for a new fund list", async () => {
    const store = await boot("");
    expect(store.getState().unit).toBe("usd");
    store.dispatch({ type: "useMenu", rows: [row(A.id, 10), row(B.id, 5), row(C.id, null)], unit: "shares" });
    const s = store.getState();
    expect(s.unit).toBe("shares");
    expect(s.rows.map((r) => [r.id, r.amount])).toEqual([[A.id, 10], [B.id, 5], [C.id, null]]);
    expect(s.preset).toBeNull();
    expect(s.tensor).toBeNull();
    await flush();
    expect(posts().map((c) => JSON.parse(c.body as string).funds.map((f: { id: string }) => f.id))).toEqual([[A.id, B.id, C.id]]);
  });

  it("changes the unit and the amounts of the same funds together, without a request", async () => {
    const store = await boot("");
    const ids = store.getState().rows.map((r) => r.id);
    const before = calls.length;
    store.dispatch({ type: "useMenu", rows: ids.map((id, i) => row(id, i === 0 ? 40 : i === 1 ? 60 : null)), unit: "pct" });
    const s = store.getState();
    expect(s.unit).toBe("pct");
    expect(s.rows.filter((r) => r.amount !== null).map((r) => r.amount)).toEqual([40, 60]);
    expect(s.tensor).not.toBeNull();
    await flush();
    expect(calls.length).toBe(before);
  });

  it("leaves the unit alone when none is given, and when the list is refused", async () => {
    const store = await boot("");
    store.dispatch({ type: "useMenu", rows: [row(A.id, 1), row(B.id, 2)] });
    expect(store.getState().unit).toBe("usd");
    store.dispatch({ type: "useMenu", rows: [row(A.id, 1)], unit: "shares" });
    expect(store.getState().unit).toBe("usd");
    expect(store.getState().rows.map((r) => r.id)).toEqual([A.id, B.id]);
  });

  it("holds the report until dismissed, and replaces it with the next one", async () => {
    const store = await boot("");
    expect(store.getState().upload).toBeNull();
    store.dispatch({ type: "setUpload", report: report({ skipped: ["XYZ"] }) });
    expect(store.getState().upload?.skipped).toEqual(["XYZ"]);
    store.dispatch({ type: "setUpload", report: report({ error: "refused" }) });
    expect(store.getState().upload).toMatchObject({ error: "refused", skipped: [] });
    store.dispatch({ type: "dismissUpload" });
    expect(store.getState().upload).toBeNull();
  });

  it("never puts the report in the address", async () => {
    const store = await boot("");
    store.dispatch({ type: "setUpload", report: report({ skipped: ["ZZUNKNOWN"], notes: ["a note"], pending: [{ against: "dollars", entries: [{ id: A.id, shares: 7777, value: 8888 }] }], menu: [A.id, B.id] }) });
    store.dispatch({ type: "flushUrl" });
    await advance(500);
    const last = replaced[replaced.length - 1];
    for (const secret of ["ZZUNKNOWN", "note", "7777", "8888", "pending", "upload"]) expect(last).not.toContain(secret);
  });

  describe("checks that wait for prices", () => {
    // 10 shares at the latest close is worth `shares * last_close`; the file's dollars are 50% too high
    const off = (id: string, close: number | null) => ({ id, shares: 10, value: (close ?? 0) * 10 * 1.5 });
    const pendingFor = (...ids: string[]) => ({ against: "dollars" as const, entries: ids.map((id) => off(id, FUNDS.find((f) => f.id === id)?.last_close ?? null)) });

    it("are made once the new menu's tensor arrives, with its latest closes, and then dropped", async () => {
      const store = await boot("?f=" + [A.id, B.id].join(","));
      store.dispatch({ type: "setUpload", report: report({ pending: [pendingFor(A.id, B.id, C.id)], menu: [A.id, B.id, C.id] }) });
      expect(store.getState().upload?.notes).toEqual([]);
      store.dispatch({ type: "useMenu", rows: [row(A.id, 10), row(B.id, 10), row(C.id, 10)], unit: "shares" });
      expect(store.getState().upload?.notes).toEqual([]);
      await flush();
      await advance(500);
      expect(store.getState().tensor).not.toBeNull();
      expect(store.getState().upload).toMatchObject({ notes: ["Dollars didn't match shares at the latest price for 3 funds and were ignored."], pending: [] });
    });

    it("are made at once when the file's funds are the menu already on screen", async () => {
      const store = await boot("?f=" + [A.id, B.id].join(","));
      expect(store.getState().tensor).not.toBeNull();
      store.dispatch({ type: "useMenu", rows: [row(A.id, 10), row(B.id, 10)], unit: "shares" });
      store.dispatch({ type: "setUpload", report: report({ notes: ["first"], pending: [pendingFor(A.id, B.id)], menu: [A.id, B.id] }) });
      expect(store.getState().upload).toMatchObject({ notes: ["first", "Dollars didn't match shares at the latest price for 2 funds and were ignored."], pending: [] });
    });

    it("say nothing when the shares agree with the file's dollars", async () => {
      const store = await boot("?f=" + [A.id, B.id].join(","));
      const agree = { against: "dollars" as const, entries: [A, B].map((f) => ({ id: f.id, shares: 10, value: (f.last_close ?? 0) * 10 })) };
      store.dispatch({ type: "setUpload", report: report({ pending: [agree], menu: [A.id, B.id] }) });
      expect(store.getState().upload).toMatchObject({ notes: [], pending: [] });
    });

    it("wait while the menu on screen is not the file's menu", async () => {
      const store = await boot("?f=" + [A.id, B.id].join(","));
      store.dispatch({ type: "setUpload", report: report({ pending: [pendingFor(A.id, B.id, C.id)], menu: [A.id, B.id, C.id] }) });
      expect(store.getState().upload?.pending).toHaveLength(1);
      expect(store.getState().upload?.notes).toEqual([]);
    });
  });

  describe("tickers asked for", () => {
    const requests = () => calls.filter((c) => c.path === "/api/ticker-requests").map((c) => ({ method: c.method, body: JSON.parse(c.body as string) as unknown }));

    it("are posted with their source, once per ticker in a visit", async () => {
      const store = await boot("");
      store.dispatch({ type: "requestTickers", tickers: ["XYZ", "ABC"], source: "csv" });
      store.dispatch({ type: "requestTickers", tickers: ["XYZ", "NEW"], source: "picker" });
      store.dispatch({ type: "requestTickers", tickers: ["XYZ"], source: "csv" });
      await flush();
      expect(requests()).toEqual([
        { method: "POST", body: { tickers: ["XYZ", "ABC"], source: "csv" } },
        { method: "POST", body: { tickers: ["NEW"], source: "picker" } },
      ]);
    });

    it("send only what the server would accept, and at most 100", async () => {
      const store = await boot("");
      store.dispatch({ type: "requestTickers", tickers: ["bad one", "TOOLONGTICKER", "", "OK.B"], source: "csv" });
      store.dispatch({ type: "requestTickers", tickers: ["!!!"], source: "csv" });
      store.dispatch({ type: "requestTickers", tickers: Array.from({ length: 150 }, (_, i) => `T${i}`), source: "csv" });
      await flush();
      const sent = requests().map((r) => (r.body as { tickers: string[] }).tickers);
      expect(sent[0]).toEqual(["OK.B"]);
      expect(sent).toHaveLength(2);
      expect(sent[1]).toHaveLength(100);
    });

    it("fail silently: no error in the view, and the page goes on", async () => {
      const store = await boot("");
      const before = JSON.stringify({ ...store.getState(), upload: null });
      const routes: [string, () => Response | Promise<Response>][] = [["FAILA", () => new Response("nope", { status: 503 })], ["FAILB", () => Promise.reject(new Error("offline"))]];
      for (const [ticker, route] of routes) {
        tickerRoute = route;
        store.dispatch({ type: "requestTickers", tickers: [ticker], source: "picker" });
        await flush();
      }
      expect(requests()).toHaveLength(2);
      expect(JSON.stringify({ ...store.getState(), upload: null })).toBe(before);
      expect(store.getState().menuError).toBeNull();
      expect(store.getState().loadError).toBeNull();
    });
  });
});

describe("store: the file's prices in the address", () => {
  const [A, B, C] = IDS;
  // 10 shares of A at $200 and 10 shares of B at $50 are $2,000 and $500, whatever the service's closes are
  const LINK = `f=${A}:10,${B}:10&p=${A}:200,${B}:50&unit=shares`;
  const lastUrl = async (store: Store) => {
    store.dispatch({ type: "flushUrl" });
    await advance(500);
    return replaced[replaced.length - 1];
  };
  const priceOf = (store: Store) => store.getState().rows.map((r) => [r.id, r.price]);

  it("opens a link with prices on the same starting mix as the dollars they stand for", async () => {
    const withPrices = await boot(LINK);
    expect(priceOf(withPrices)).toEqual([[A, 200], [B, 50]]);
    const mix = currentMix(withPrices.getState(), withPrices.getState().tensor as NonNullable<ReturnType<Store["getState"]>["tensor"]>);
    expect(mix.status).toBe("ok");
    expect(mix.weights?.[IDS.indexOf(A)]).toBeCloseTo(0.8, 12);
    expect(mix.weights?.[IDS.indexOf(B)]).toBeCloseTo(0.2, 12);
    // the slider starts where the entered mix says, as it does for the same mix entered in dollars
    const inDollars = await boot(`f=${A}:2000,${B}:500&unit=usd`);
    expect(withPrices.getState().s).toBeCloseTo(inDollars.getState().s, 9);
  });

  it("writes the prices back, and a reload of that address gives the same rows", async () => {
    const store = await boot(LINK);
    const address = await lastUrl(store);
    expect(address).toContain(`f=${A}:10,${B}:10&p=${A}:200,${B}:50&unit=shares`);
    const again = await boot(address.slice(address.indexOf("?")));
    expect(again.getState().rows).toEqual(store.getState().rows);
  });

  it("keeps a price while its share count is edited, and in the address", async () => {
    const store = await boot(LINK);
    store.dispatch({ type: "setAmount", id: A, amount: 30 });
    store.dispatch({ type: "setAmount", id: B, amount: null });
    expect(priceOf(store)).toEqual([[A, 200], [B, 50]]);
    expect(await lastUrl(store)).toContain(`f=${A}:30,${B}&p=${A}:200,${B}:50&unit=shares`);
  });

  it("forgets the prices when the unit leaves shares, and shares are valued at the service's closes again", async () => {
    const store = await boot(LINK);
    store.dispatch({ type: "setUnit", unit: "usd" });
    expect(priceOf(store)).toEqual([[A, undefined], [B, undefined]]);
    expect(await lastUrl(store)).not.toContain("p=");
    store.dispatch({ type: "setUnit", unit: "shares" });
    expect(priceOf(store)).toEqual([[A, undefined], [B, undefined]]);
    expect(await lastUrl(store)).not.toContain("p=");
  });

  it("takes a file's prices with its list only in shares", async () => {
    const row = (id: string, amount: number | null, price?: number) => ({ id, name: id, amount, ...(price === undefined ? {} : { price }) });
    const store = await boot("");
    store.dispatch({ type: "useMenu", rows: [row(A, 10, 200), row(B, 5, 50), row(C, null)], unit: "shares" });
    expect(priceOf(store)).toEqual([[A, 200], [B, 50], [C, undefined]]);
    expect(await lastUrl(store)).toContain(`f=${A}:10,${B}:5,${C}&p=${A}:200,${B}:50&unit=shares`);
    // the same funds again in another unit, and the page's own unit when the list brings none
    store.dispatch({ type: "useMenu", rows: [row(A, 10, 200), row(B, 5, 50), row(C, null)], unit: "usd" });
    expect(priceOf(store)).toEqual([[A, undefined], [B, undefined], [C, undefined]]);
    store.dispatch({ type: "useMenu", rows: [row(A, 10, 200), row(B, 5, 50)] });
    expect(store.getState().unit).toBe("usd");
    expect(priceOf(store)).toEqual([[A, undefined], [B, undefined]]);
  });

  it("opens a link with prices but no shares unit as the link would have been without them", async () => {
    const store = await boot(`f=${A}:60,${B}:40&p=${A}:200,${B}:50`);
    expect(priceOf(store)).toEqual([[A, undefined], [B, undefined]]);
    expect(await lastUrl(store)).not.toContain("p=");
  });
});

describe("store: a build refused for too many requests (429)", () => {
  const MENU = "?f=" + IDS.slice(0, 2).join(",");
  const refusal = (retryAfter?: string) =>
    json(429, { error: { code: "rate_limited", message: "Too many requests; try again in a minute.", details: null } }, retryAfter === undefined ? {} : { "retry-after": retryAfter });
  const posts = () => calls.filter((c) => c.method === "POST");
  const waiting = (store: Store) => store.getState().build;
  let ok: typeof tensorRoute; // the harness's own answers, for what is not refused
  beforeEach(() => {
    ok = tensorRoute;
  });

  it("reads Retry-After as whole seconds, and as nothing when it is missing or not a count of seconds", async () => {
    const answerFor = async (header?: string) => {
      tensorRoute = () => refusal(header);
      const answer = await postTensor("{}", "5y");
      return answer.kind === "refused" ? answer.retryAfterS : "not refused";
    };
    expect(await answerFor("12")).toBe(12);
    expect(await answerFor(" 7 ")).toBe(7);
    for (const odd of [undefined, "0", "-3", "1.5", "soon", "", "Wed, 21 Oct 2026 07:28:00 GMT"]) expect(await answerFor(odd), String(odd)).toBeNull();
  });

  it("counts the wait down, then sends the same build again by itself, once", async () => {
    let refusedOnce = false;
    tensorRoute = (call) => {
      if (call.method === "POST" && !refusedOnce) {
        refusedOnce = true;
        return refusal("3");
      }
      return ok(call);
    };
    const store = await boot(MENU);
    expect(waiting(store)).toEqual({ status: "build-wait", error: null, position: null, waitS: 3 });
    expect(posts()).toHaveLength(1);
    await advance(1000);
    expect(waiting(store)).toMatchObject({ status: "build-wait", waitS: 2 });
    await advance(1000);
    expect(waiting(store)).toMatchObject({ status: "build-wait", waitS: 1 });
    expect(posts(), "nothing is sent while the wait runs").toHaveLength(1);
    await advance(1000);
    expect(posts()).toHaveLength(2);
    expect(posts()[1].body, "the identical body").toBe(posts()[0].body);
    expect(waiting(store).status).toBe("ready");
    expect(store.getState().tensor).not.toBeNull();
    await advance(120_000);
    expect(posts(), "a build that went through is not sent again").toHaveLength(2);
  });

  it("when the automatic retry is refused too, the Retry button comes and nothing more is sent by itself", async () => {
    tensorRoute = () => refusal("2");
    const store = await boot(MENU);
    expect(waiting(store)).toMatchObject({ status: "build-wait", waitS: 2 });
    await advance(2000);
    expect(posts()).toHaveLength(2);
    expect(waiting(store)).toMatchObject({ status: "build-retry", error: plain.rateLimited });
    await advance(300_000);
    expect(posts(), "no second automatic retry").toHaveLength(2);
    expect(waiting(store).status).toBe("build-retry");
  });

  it("a click on Retry starts a build of its own: refused again, it is counted down and sent once more", async () => {
    tensorRoute = () => refusal("1");
    const store = await boot(MENU);
    await advance(1000);
    expect(posts()).toHaveLength(2);
    expect(waiting(store).status).toBe("build-retry");
    let refusedOnce = false;
    tensorRoute = (call) => {
      if (call.method === "POST" && !refusedOnce) {
        refusedOnce = true;
        return refusal("1");
      }
      return ok(call);
    };
    store.dispatch({ type: "retryBuild" });
    await flush();
    expect(waiting(store)).toMatchObject({ status: "build-wait", waitS: 1 });
    await advance(1000);
    expect(posts()).toHaveLength(4);
    expect(waiting(store).status).toBe("ready");
  });

  it.each([undefined, "0", "soon", "Wed, 21 Oct 2026 07:28:00 GMT", "61", "86400"])("Retry-After %s: the Retry button at once, and nothing is sent by itself", async (header) => {
    tensorRoute = () => refusal(header);
    const store = await boot(MENU);
    expect(waiting(store)).toEqual({ status: "build-retry", error: plain.rateLimited, position: null });
    await advance(300_000);
    expect(posts()).toHaveLength(1);
    store.dispatch({ type: "retryBuild" });
    await flush();
    expect(posts(), "the button sends it again").toHaveLength(2);
  });

  it("a wait of the full minute is counted down", async () => {
    tensorRoute = () => refusal("60");
    const store = await boot(MENU);
    expect(waiting(store)).toMatchObject({ status: "build-wait", waitS: 60 });
    await advance(59_000);
    expect(waiting(store)).toMatchObject({ status: "build-wait", waitS: 1 });
    expect(posts()).toHaveLength(1);
  });

  const MENU_CHANGES: Array<[string, (store: Store) => void]> = [
    ["another history window", (store) => store.dispatch({ type: "setLookback", lookback: "3y" })],
    ["another set of funds", (store) => store.dispatch({ type: "useMenu", rows: IDS.slice(2, 5).map((id) => ({ id, name: id, amount: null })) })],
    ["a ready-made portfolio", (store) => store.dispatch({ type: "selectPreset", id: "tsp" })],
    ["a limit on a fund", (store) => store.dispatch({ type: "setCaps", caps: [{ id: IDS[0], min: null, max: 60 }] })],
  ];
  it.each(MENU_CHANGES)("%s cancels the countdown, and the old build is never sent again", async (_name, change) => {
    let refusedOnce = false;
    tensorRoute = (call) => {
      if (call.method === "POST" && !refusedOnce) {
        refusedOnce = true;
        return refusal("5");
      }
      return ok(call);
    };
    const store = await boot(MENU);
    const first = posts()[0].body;
    expect(waiting(store)).toMatchObject({ status: "build-wait", waitS: 5 });
    await advance(2000);
    change(store);
    await flush();
    await advance(500);
    expect(waiting(store).status, "the countdown is gone").not.toBe("build-wait");
    const sent = posts().length;
    await advance(120_000);
    expect(posts(), "nothing more is sent").toHaveLength(sent);
    expect(posts().slice(1).map((c) => c.body), "the old build is not among the later ones").not.toContain(first);
  });

  it("leaving the page cancels the countdown, and the Retry button is what is left", async () => {
    tensorRoute = () => refusal("5");
    const store = await boot(MENU);
    await advance(2000);
    store.dispatch({ type: "leave" });
    expect(waiting(store)).toEqual({ status: "build-retry", error: plain.rateLimited, position: null });
    await advance(120_000);
    expect(posts()).toHaveLength(1);
    // with nothing to cancel, leaving changes nothing
    tensorRoute = ok;
    const ready = await boot("");
    ready.dispatch({ type: "leave" });
    expect(ready.getState().build.status).toBe("ready");
  });

  it("a refusal never uses up the three-failure budget: the Retry button stays", async () => {
    tensorRoute = () => refusal();
    const store = await boot(MENU);
    for (let n = 0; n < 4; n++) {
      expect(waiting(store), `after refusal ${n + 1}`).toEqual({ status: "build-retry", error: plain.rateLimited, position: null });
      store.dispatch({ type: "retryBuild" });
      await flush();
    }
    expect(posts()).toHaveLength(5);
    // and a refusal after two builds that really failed is not the third failure
    const failed = () => json(409, { status: "failed", error: "build_failed", attempts: 1, retry: true });
    let step = 0;
    tensorRoute = () => (step++ < 2 ? failed() : refusal());
    const again = await boot(MENU);
    again.dispatch({ type: "retryBuild" });
    await flush();
    again.dispatch({ type: "retryBuild" });
    await flush();
    expect(again.getState().build).toEqual({ status: "build-retry", error: plain.rateLimited, position: null });
  });

  it("the automatic retry keeps the original request's forced POST: a refused limits reset is sent again, not answered from the cache", async () => {
    const store = await boot("");
    store.dispatch({ type: "setCaps", caps: [{ id: IDS[0], min: null, max: 60 }] });
    await flush();
    await advance(500);
    expect(posts()).toHaveLength(1);
    let refuseOnce = true;
    tensorRoute = (call) => {
      if (call.method === "POST" && refuseOnce) {
        refuseOnce = false;
        return refusal("1");
      }
      return ok(call);
    };
    store.dispatch({ type: "setCaps", caps: [] });
    await flush();
    expect(waiting(store)).toMatchObject({ status: "build-wait", waitS: 1 });
    await advance(1000);
    expect(posts(), "the reset was sent, refused, and sent again").toHaveLength(3);
    expect(waiting(store).status).toBe("ready");
  });

  it("a click on Retry after a refused limits reset repeats the forced POST too, not the cached preset", async () => {
    const store = await boot("");
    store.dispatch({ type: "setCaps", caps: [{ id: IDS[0], min: null, max: 60 }] });
    await flush();
    await advance(500);
    expect(posts()).toHaveLength(1);
    tensorRoute = () => refusal("1");
    store.dispatch({ type: "setCaps", caps: [] });
    await flush();
    await advance(1000);
    expect(waiting(store).status).toBe("build-retry");
    expect(posts(), "the reset and its automatic retry, both refused").toHaveLength(3);
    tensorRoute = ok;
    store.dispatch({ type: "retryBuild" });
    await flush();
    await advance(500);
    expect(posts()).toHaveLength(4);
    expect(posts()[3].body).toBe(posts()[1].body);
    expect(waiting(store).status).toBe("ready");
  });

  it("the retry repeats the request that was refused, even when an amount edit has since made the preset a custom menu", async () => {
    let refuseOnce = true;
    tensorRoute = (call) => {
      if (call.method === "GET" && refuseOnce) {
        refuseOnce = false;
        return refusal("2");
      }
      return ok(call);
    };
    const store = await boot("");
    const preset = `GET /api/tensors/${G}/${H1}/5y`;
    expect(waiting(store)).toMatchObject({ status: "build-wait", waitS: 2 });
    expect(tensorCalls().map((c) => `${c.method} ${c.path}`)).toEqual([preset]);
    store.dispatch({ type: "setAmount", id: IDS[0], amount: 500 });
    expect(store.getState().preset, "the edit made it a custom menu").toBeNull();
    await advance(2000);
    expect(tensorCalls().map((c) => `${c.method} ${c.path}`)).toEqual([preset, preset]);
    expect(waiting(store).status).toBe("ready");
  });

  it("start-up still waiting on the tier does not send a build the visitor's own action has already sent", async () => {
    let releaseTier: (answer: Response) => void = () => undefined;
    tierRoute = () => new Promise<Response>((resolve) => (releaseTier = resolve));
    tensorRoute = () => refusal("1");
    const store = await boot(MENU);
    store.dispatch({ type: "useMenu", rows: IDS.slice(2, 5).map((id) => ({ id, name: id, amount: null })) });
    await flush();
    await advance(1000);
    expect(posts(), "the recalculation and its one automatic retry").toHaveLength(2);
    expect(waiting(store).status).toBe("build-retry");
    releaseTier(json(404, {}));
    await flush();
    await advance(10_000);
    expect(posts(), "start-up adds nothing").toHaveLength(2);
    expect(waiting(store).status).toBe("build-retry");
  });

  describe("when the page is left while a request is out", () => {
    let release: (answer: Response) => void = () => undefined;
    const holdTheAnswer = () => {
      tensorRoute = () => new Promise<Response>((resolve) => (release = resolve));
    };

    it("its late 429 starts no countdown and sends nothing more", async () => {
      holdTheAnswer();
      const store = await boot(MENU);
      expect(waiting(store).status).toBe("building");
      store.dispatch({ type: "leave" });
      release(refusal("2"));
      await flush();
      expect(waiting(store)).toEqual({ status: "build-retry", error: plain.rateLimited, position: null });
      await advance(120_000);
      expect(posts()).toHaveLength(1);
    });

    it("start-up that was still waiting on the tier when the page was left sends no countdown afterwards", async () => {
      let releaseTier: (answer: Response) => void = () => undefined;
      tierRoute = () => new Promise<Response>((resolve) => (releaseTier = resolve));
      tensorRoute = () => refusal("2");
      const store = await boot(MENU);
      expect(posts()).toHaveLength(0);
      store.dispatch({ type: "leave" });
      releaseTier(json(404, {}));
      await flush();
      await advance(500);
      expect(posts()).toHaveLength(1);
      expect(waiting(store)).toEqual({ status: "build-retry", error: plain.rateLimited, position: null });
      await advance(120_000);
      expect(posts()).toHaveLength(1);
    });

    it("a remount that follows at once (React strict mode) is the same page, and the countdown works", async () => {
      holdTheAnswer();
      const store = await boot(MENU);
      store.dispatch({ type: "leave" });
      store.dispatch({ type: "start" });
      release(refusal("2"));
      await flush();
      expect(waiting(store)).toMatchObject({ status: "build-wait", waitS: 2 });
    });
  });

  it("a refusal while polling a build that is in the queue waits the same way, then asks again", async () => {
    let polled = 0;
    tensorRoute = (call) => {
      if (call.method === "POST") return json(202, { status: "queued", generation: G, hash: H2, position: 1, eta_s: 5 });
      if (polled++ === 0) return refusal("2");
      return ok({ ...call, path: `/api/tensors/${G}/${H1}/5y` });
    };
    const store = await boot(MENU);
    await advance(1500); // boot has run 500 ms; the first poll is two seconds after the POST
    expect(waiting(store)).toMatchObject({ status: "build-wait", waitS: 2 });
    await advance(2000);
    expect(posts(), "the same POST, which the service answers from its job table").toHaveLength(2);
  });
});
