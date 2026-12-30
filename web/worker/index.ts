// The PortfolioSight Worker (spec §9.3). Every request runs it, in this order:
//
//   1. host: `www` is redirected to the apex, any other host is a 404;
//   2. what is open to everyone: `GET /pricing`, `POST /request-access` (pricing.ts) and the landing
//      page's two pictures and `/logout` (landing.ts); while `PS_FREE_LOGIN` is "on" also the
//      sign-in with a mailed code (signIn.ts), whose session opens the app and `/free/api/*`, the
//      same API without the admin's level (free login spec 5);
//   3. the gate: while `PS_LOGIN` is "access", a valid Cloudflare Access assertion (access.ts,
//      otp-login spec 4.5) and nothing else; otherwise the private preview (spec §9.6): without
//      a credential, a static 403 page and nothing else. Cloudflare's login stands in front of
//      `/login`, `/api` and `/admin` only; the pages and files of the app are guarded here, by the
//      site's login cookie. Without a login `/` is the landing page; with one `/login` leads to the app;
//   4. `/api/*`: reads come straight from R2; `POST /api/tensors`, `POST /api/range`,
//      `GET /api/health` and a tensor that R2 does not hold are forwarded to the origin (with
//      `x-ps-tier: admin` only for a verified admin cookie, engines spec §6.2, or a verified
//      address of the full level, access levels spec 4);
//      `POST /api/share`, `GET /api/tier` and `/api/ticker-requests` (a POST records tickers
//      people asked for that the site does not serve; a GET lists them for an admin and is a
//      404 for anyone else) are handled here; every other `/api/` path or method is a 404;
//   5. a page request with `?admin=` sets or clears the admin cookie and redirects (admin.ts);
//   6. the owner's list of access requests under `/admin/requests` (requestsAdmin.ts);
//   7. everything else is a static asset.
//
// The host check comes first so that a foreign host learns nothing (not even that a preview
// exists) and the gate header is only ever honoured on the apex.
//
// This module must load in plain Node (unit tests): Workers types are ambient only and nothing
// is imported from `cloudflare:*`.

import { accessRefusal, forAssets, verifyAccess, type AccessEnv } from "./access";
import { adminLink, isFull, isListed, menuMax, serveTier, TIER_HEADER, tierOf, type AdminEnv, type Tier } from "./admin";
import { AccessRequests } from "./accessRequests";
import { clearCookies, endSession, FREE_API, FREE_COOKIE, freeLoginOn, markFree, SESSION_COOKIE, sessionOf, type FreeLoginEnv } from "./freeLogin";
import { isLandingPicture, landingPage, SIGN_IN_PATH, SIGN_OUT_PATH, signedIn, signedOut } from "./landing";
import { handleAccessRequest, isOpenRoute, PRICING_PATH, pricingPage } from "./pricing";
import { cookieValues, isPreviewOn, previewGate } from "./preview";
import { handleRequestsAdmin, isRequestsAdmin } from "./requestsAdmin";
import { handleShare, jsonError, readBodyLimited, ShareLimiter, type ShareEnv, type ShareLimiterFn } from "./share";
import { codeAfterRequest, handleSignIn, isSignInRoute } from "./signIn";
import { handleTickerRequest, listTickerRequests, TickerRequests, type ServedIdsFn, type TickerRecorderFn } from "./tickerRequests";

// wrangler binds SHARE_LIMITER, TICKER_REQUESTS and ACCESS_REQUESTS to these classes by name
export { AccessRequests, ShareLimiter, TickerRequests };

export interface Env extends ShareEnv, AdminEnv, AccessEnv, FreeLoginEnv {
  API_ORIGIN: string;
  PS_PRIVATE_PREVIEW?: string;
  /** "access" turns the tester login on; any other value, or none, leaves the preview gate. */
  PS_LOGIN?: string;
  DATA: R2Bucket;
  ASSETS: Fetcher;
  SHARE_LIMITER: DurableObjectNamespace;
  TICKER_REQUESTS: DurableObjectNamespace;
  ACCESS_REQUESTS: DurableObjectNamespace;
}

const APEX_HOST = "portfoliosight.ai";
const WWW_HOST = "www.portfoliosight.ai";
const CACHE_META = "public, max-age=300";
const CACHE_TENSOR = "public, max-age=86400, immutable";
const CURRENT_TTL_MS = 60_000;
// the origin accepts 16 KB (spec §6); a larger body is refused here rather than buffered
const MAX_FORWARD_BODY_BYTES = 16 * 1024;
// the POST routes passed to the origin's `/v1/<name>` with their body (spec §9.3)
const FORWARDED_POSTS: ReadonlySet<string> = new Set(["tensors", "range"]);
const GENERATION = /^\d{4}-\d{2}-\d{2}-[0-9.]+$/;
const TENSOR_HASH = /^[0-9a-f]{16}$/;
const LOOKBACKS: ReadonlySet<string> = new Set(["1y", "2y", "3y", "5y", "10y", "ew"]);
// the only upstream response headers passed on to the visitor
const UPSTREAM_HEADERS = ["content-type", "cache-control", "etag", "retry-after"];

// `meta/current.json` is held per isolate for 60 s (spec §9.3)
let currentGeneration: { generation: string; readAt: number } | null = null;
// the ids `meta/symbols.json` lists, held per isolate for the same 60 s
let servedIds: { ids: ReadonlySet<string>; readAt: number } | null = null;

const unavailable = () => jsonError(503, "unavailable", "The data is not available right now");
const notFound = () => jsonError(404, "not_found", "No such API path");

/** `object` with its body for GET; the result of `head()` (no body) for HEAD. */
function fromR2(object: R2Object | R2ObjectBody, cacheControl: string): Response {
  return new Response("body" in object ? object.body : null, {
    status: 200,
    headers: {
      "content-type": "application/json; charset=utf-8",
      "cache-control": cacheControl,
      etag: object.httpEtag,
      "x-ps-source": "r2",
    },
  });
}

async function readGeneration(env: Env): Promise<string | null> {
  const now = Date.now();
  if (currentGeneration !== null && now - currentGeneration.readAt < CURRENT_TTL_MS) return currentGeneration.generation;
  currentGeneration = null;
  const object = await env.DATA.get("meta/current.json");
  if (object === null) return null;
  let parsed: unknown;
  try {
    parsed = await object.json();
  } catch {
    return null;
  }
  const generation = typeof parsed === "object" && parsed !== null ? (parsed as { generation?: unknown }).generation : undefined;
  // the value becomes part of an R2 key, so it must have the generation shape
  if (typeof generation !== "string" || !GENERATION.test(generation)) return null;
  currentGeneration = { generation, readAt: now };
  return generation;
}

async function servePresets(env: Env): Promise<Response> {
  const generation = await readGeneration(env);
  if (generation === null) return unavailable();
  const object = await env.DATA.get(`meta/${generation}/presets.json`);
  if (object === null) {
    currentGeneration = null;
    return unavailable();
  }
  return fromR2(object, CACHE_META);
}

async function serveSymbols(env: Env): Promise<Response> {
  const object = await env.DATA.get("meta/symbols.json");
  return object === null ? unavailable() : fromR2(object, CACHE_META);
}

/** The ids the site serves (R2 `meta/symbols.json`), or `null` when they cannot be read. */
const servedIdsOf = (env: Env): ServedIdsFn => async () => {
  const now = Date.now();
  if (servedIds !== null && now - servedIds.readAt < CURRENT_TTL_MS) return servedIds.ids;
  servedIds = null;
  try {
    const object = await env.DATA.get("meta/symbols.json");
    if (object === null) return null;
    const parsed: unknown = await object.json();
    const list = typeof parsed === "object" && parsed !== null ? (parsed as { symbols?: unknown }).symbols : undefined;
    if (!Array.isArray(list)) return null;
    const ids = new Set<string>();
    for (const entry of list) {
      const id = typeof entry === "object" && entry !== null ? (entry as { id?: unknown }).id : undefined;
      if (typeof id === "string") ids.add(id.toUpperCase());
    }
    servedIds = { ids, readAt: now };
    return ids;
  } catch {
    return null;
  }
};

/**
 * Forwards to the origin's `/v1/<rest>` with exactly the headers of spec §9.3. Nothing else of
 * the visitor's request (cookies, query, other headers) goes upstream, and only the body,
 * status and a short list of headers come back. `tier`
 * is the level the entry decided.
 */
async function forward(request: Request, env: Env, tier: Tier, rest: string, body?: Uint8Array, method = request.method): Promise<Response> {
  if (!env.PS_GATE_SECRET) return unavailable();
  const headers = new Headers({ "x-ps-gate": env.PS_GATE_SECRET, accept: "application/json" });
  // the API trusts the tier only beside the gate secret; a visitor's own x-ps-tier never goes up
  if (tier !== "public") headers.set(TIER_HEADER, "admin");
  const ip = request.headers.get("CF-Connecting-IP");
  if (ip !== null) headers.set("CF-Connecting-IP", ip);
  const contentType = request.headers.get("content-type");
  if (body !== undefined && contentType !== null) headers.set("content-type", contentType);

  let upstream: Response;
  try {
    upstream = await fetch(`${env.API_ORIGIN}/v1/${rest}`, { method, headers, body, redirect: "manual" });
  } catch {
    console.error("origin: unreachable");
    return jsonError(502, "origin_unreachable", "The service is not reachable right now", { "x-ps-source": "origin" });
  }
  const out = new Headers({ "cache-control": "no-store", "x-ps-source": "origin" });
  for (const name of UPSTREAM_HEADERS) {
    const value = upstream.headers.get(name);
    if (value !== null) out.set(name, value);
  }
  return new Response(upstream.body, { status: upstream.status, headers: out });
}

async function serveTensor(request: Request, env: Env, tier: Tier, segments: string[]): Promise<Response> {
  if (segments.length !== 3) return notFound();
  const [generation, hash, lookback] = segments;
  // checked on the raw path segments, before any R2 read or origin call
  if (!GENERATION.test(generation) || !TENSOR_HASH.test(hash) || !LOOKBACKS.has(lookback)) {
    return jsonError(400, "invalid_request", "Malformed tensor path");
  }
  const rest = `tensors/${generation}/${hash}/${lookback}`;
  if (request.method === "HEAD") {
    // HEAD answers what GET would, without the body: the stored object is not read, and a
    // tensor that is not stored is asked for upstream with GET and only its status passed on
    const stored = await env.DATA.head(`${rest}.json`);
    if (stored !== null) return fromR2(stored, CACHE_TENSOR);
    const answer = await forward(request, env, tier, rest, undefined, "GET");
    await answer.body?.cancel().catch(() => undefined);
    return new Response(null, { status: answer.status, headers: answer.headers });
  }
  const object = await env.DATA.get(`${rest}.json`);
  return object === null ? forward(request, env, tier, rest) : fromR2(object, CACHE_TENSOR);
}

/** Asks the one global limiter object. Any failure to get a clear "allowed" refuses the send. */
function durableLimiter(env: Env): ShareLimiterFn {
  return async (ip, exempt) => {
    try {
      const stub = env.SHARE_LIMITER.get(env.SHARE_LIMITER.idFromName("global"));
      const res = await stub.fetch("https://share-limiter/check", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ ip, exempt }),
      });
      if (!res.ok) return false;
      const answer: unknown = await res.json();
      return typeof answer === "object" && answer !== null && (answer as { allowed?: unknown }).allowed === true;
    } catch {
      console.error("share: limiter unavailable");
      return false;
    }
  };
}

/** Hands the tickers to the one global store. Any failure is "not recorded". */
function durableRequests(env: Env): TickerRecorderFn {
  return async (ip, tickers, source) => {
    try {
      const stub = env.TICKER_REQUESTS.get(env.TICKER_REQUESTS.idFromName("global"));
      const res = await stub.fetch("https://ticker-requests/record", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ ip, tickers, source }),
      });
      await res.body?.cancel().catch(() => undefined);
      return res.ok;
    } catch {
      console.error("ticker requests: store unavailable");
      return false;
    }
  };
}

/** `tier` is what this request may do, decided once at the entry: nothing here looks at a cookie. */
async function handleApi(request: Request, env: Env, tier: Tier, pathname: string): Promise<Response> {
  const rest = pathname.slice("/api/".length);
  const route = `${request.method} ${rest}`;
  if (route === "GET presets") return servePresets(env);
  if (route === "GET symbols") return serveSymbols(env);
  if (route === "GET health") return forward(request, env, tier, "health");
  if (route === "GET tier") return serveTier(env, tier, env.PS_LOGIN === "access");
  if (request.method === "POST" && FORWARDED_POSTS.has(rest)) {
    const body = await readBodyLimited(request, MAX_FORWARD_BODY_BYTES);
    if (body === null) return jsonError(413, "payload_too_large", "The request body is over 16 KB");
    return forward(request, env, tier, rest, body);
  }
  if (route === "POST ticker-requests") return handleTickerRequest(request, durableRequests(env), servedIdsOf(env));
  // the list is the admin's: anyone else gets the answer of an unknown path
  if (route === "GET ticker-requests") return tier === "admin" ? listTickerRequests(env.TICKER_REQUESTS) : notFound();
  if (route === "POST share") return handleShare(request, env, durableLimiter(env), menuMax(env, tier));
  if ((request.method === "GET" || request.method === "HEAD") && rest.startsWith("tensors/")) {
    return serveTensor(request, env, tier, rest.split("/").slice(1));
  }
  return notFound();
}

/** A gate's answer: `refusal` is `null` when the request may pass; `email` is the verified login address, if any. */
type Gate = { refusal: Response | null; email: string | null };

/**
 * The tester login's gate (otp-login spec 4.5): no refusal when the Access assertion verifies. It replaces the preview gate: `x-ps-gate` is not a credential here.
 * The log line names the reason class only, never a claim (spec 4.10).
 */
async function accessGate(request: Request, env: Env, isApi: boolean, cookie: boolean): Promise<Gate> {
  const verdict = await verifyAccess(request, env, { fetchCerts: (url, init) => fetch(url, init), nowMs: () => Date.now() }, cookie);
  if (verdict.ok) return { refusal: null, email: verdict.email };
  console.warn(`access: ${verdict.reason}`);
  return { refusal: accessRefusal(verdict.reason, isApi), email: null };
}

/** A free login's verdict: who it is, `"none"` for no login, `"ended"` for a cookie that counts no more, `"failed"` when the store did not answer. */
async function freeLogin(request: Request, env: Env): Promise<{ email: string } | "none" | "ended" | "failed"> {
  const [session] = cookieValues(request.headers.get("cookie"), SESSION_COOKIE);
  if (session === undefined) return "none";
  const found = await sessionOf(env, session);
  if (found === "failed") return "failed";
  return found !== null && (found.requested || isListed(env, found.email)) ? { email: found.email } : "ended";
}

/** `/free/api/*`: the same API for a free login, and for nothing else; never the admin's level. */
async function freeApi(request: Request, env: Env, pathname: string): Promise<Response> {
  const who = await freeLogin(request, env);
  let response: Response;
  if (typeof who === "string") {
    response = accessRefusal(who === "failed" ? "certs" : "missing", true);
    if (who !== "failed") clearCookies(response.headers);
  } else {
    try {
      const answer = await handleApi(request, env, isFull(env, who.email) ? "full" : "public", `/api/${pathname.slice(FREE_API.length)}`);
      response = new Response(answer.body, answer);
    } catch {
      console.error("api: request failed");
      response = unavailable();
    }
  }
  // nothing of a login that may end is kept in a cache
  response.headers.set("cache-control", "private, no-store");
  response.headers.set("x-ps-preview", isPreviewOn(env) ? "1" : "0");
  return response;
}

/** The app's pages and files: a free login opens them, or the site's cookie of Cloudflare's login. The cookie that names the page's API is put right. */
async function serveApp(request: Request, env: Env, url: URL): Promise<Response> {
  const who = freeLoginOn(env) ? await freeLogin(request, env) : "none";
  if (who === "failed") return accessRefusal("certs", false);
  const signedInFree = typeof who !== "string";
  const response = signedInFree ? ((await adminLink(request, env)) ?? (await env.ASSETS.fetch(forAssets(request)))) : await behindLogin(request, env, url, false);
  const marked = cookieValues(request.headers.get("cookie"), FREE_COOKIE).length > 0;
  if (who !== "ended" && marked === signedInFree) return response;
  const out = new Response(response.body, response);
  if (who === "ended") clearCookies(out.headers);
  else markFree(out.headers, signedInFree);
  return out;
}

/** Everything behind Cloudflare's login (or the preview gate): the API, the app, `/login` and the owner's list. */
async function behindLogin(request: Request, env: Env, url: URL, isApi: boolean): Promise<Response> {
  const gate: Gate = env.PS_LOGIN === "access" ? await accessGate(request, env, isApi, !isApi && !isRequestsAdmin(url.pathname)) : { refusal: await previewGate(request, env), email: null };
  let response = gate.refusal;
  if (response?.status === 401 && url.pathname === "/" && (request.method === "GET" || request.method === "HEAD")) return landingPage(url.search, freeLoginOn(env));
  if (response === null) {
    if (!isApi) {
      if (url.pathname === SIGN_IN_PATH) {
        if (!(await endSession(env, cookieValues(request.headers.get("cookie"), SESSION_COOKIE)[0]))) return accessRefusal("certs", false);
        return signedIn(request, url.search);
      }
      const link = request.method === "GET" || request.method === "HEAD" ? await adminLink(request, env) : null;
      if (link === null && isRequestsAdmin(url.pathname)) return handleRequestsAdmin(request, env);
      return link ?? env.ASSETS.fetch(env.PS_LOGIN === "access" ? forAssets(request) : request);
    }
    try {
      response = await handleApi(request, env, await tierOf(request, env, gate.email), url.pathname);
    } catch {
      // no detail: an error message may quote a URL or a key
      console.error("api: request failed");
      response = unavailable();
    }
  }
  // plan decision: every /api/ response tells the page whether preview is on
  if (isApi) response.headers.set("x-ps-preview", isPreviewOn(env) ? "1" : "0");
  return response;
}

export default {
  async fetch(request: Request, env: Env, ctx: ExecutionContext): Promise<Response> {
    const url = new URL(request.url);
    if (url.hostname === WWW_HOST) {
      return new Response(null, { status: 301, headers: { location: `https://${APEX_HOST}${url.pathname}${url.search}` } });
    }
    if (url.hostname !== APEX_HOST) return new Response("Not found", { status: 404, headers: { "content-type": "text/plain; charset=utf-8" } });

    const free = freeLoginOn(env);
    if (isOpenRoute(request.method, url.pathname)) {
      return url.pathname === PRICING_PATH ? pricingPage(request, free) : handleAccessRequest(request, env, ctx, free ? codeAfterRequest(request, env, ctx) : undefined);
    }
    if (free && isSignInRoute(request.method, url.pathname)) return handleSignIn(request, env, ctx);
    if (request.method === "GET" && url.pathname === SIGN_OUT_PATH) {
      if (!(await endSession(env, cookieValues(request.headers.get("cookie"), SESSION_COOKIE)[0]))) return accessRefusal("certs", false);
      return signedOut(request);
    }
    if (isLandingPicture(request.method, url.pathname)) return env.ASSETS.fetch(forAssets(request));

    if (free && url.pathname.startsWith(FREE_API)) return freeApi(request, env, url.pathname);

    const isApi = url.pathname === "/api" || url.pathname.startsWith("/api/");
    if (!isApi && !isRequestsAdmin(url.pathname) && url.pathname !== SIGN_IN_PATH) return serveApp(request, env, url);
    return behindLogin(request, env, url, isApi);
  },
};
